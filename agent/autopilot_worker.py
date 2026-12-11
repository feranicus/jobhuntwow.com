#!/usr/bin/env python3
"""THE 24/7 WORKER - "Start Qualifying & Applying" (2026-12-11), a LangGraph state machine.

THE GRAPH (one thread per job, checkpointed to OUT/autopilot_graph.sqlite after EVERY node):
    fetch -> qualify -> tailor -> browser_ok -> apply --(stalled/failed, tries left)--> reset_browser -> browser_ok
      `-> finish   `-> finish                       `-> finish
  * every network node has a RetryPolicy (3 tries, exponential backoff) - a flaky API is not a failed job;
  * a worker that dies mid-job RESUMES at the node it was in (LangGraph checkpoint), and the
    website's lease hands the job back if the whole droplet went away (autopilot.py) - two layers;
  * THE STALL WATCHDOG: the engine is a subprocess whose every output line is a heartbeat. Silence
    for STALL_S (7 min - longer than the 3-minute Telegram window) or the APPLY_TIMEOUT_S wall =
    killed, the browser is RESET (CDP Browser.close; supervisord restarts Chrome) and the apply is
    retried in a clean browser - a stuck Stagehand/Playwright step can no longer freeze the run.

Runs beside the browser on the staging twin. One job at a time, forever:

    claim -> fetch the posting -> qualify (decided by jobhw.org, qualify.py)
          -> tailor (jobhw.org's own Tailor, his documents, his Pipeline row)
          -> apply (THE EXISTING ENGINE: `agent.py apply <url>`, every ATS driver we built -
             Workday, Phenom/NTT, Ashby, BambooHR, Greenhouse ... - unchanged)
          -> report -> next

WHY IT DOES NOT STOP: every failure is caught per JOB, reported with its reason and the run moves
on; the job itself is retried by the website (lease expiry, MAX_ATTEMPTS). The state lives on
jobhw.org (autopilot.py), not here - a crash, a `docker restart`, or the release gate rebooting this
droplet costs at most one lease, and the next claim resumes. The only thing that pauses the loop is
him (Pause/Stop on the page) or a website it cannot reach (it backs off and keeps trying).

QUESTIONS: the engine runs with JHW_AUTOPILOT=1, so a question nobody answered before goes to his
Telegram first and, after 3 minutes of silence, is answered from his resume (answer_ladder.py) -
except self-declarations and salary, which only he (or candidate.md) answers.

Env: JHW_AUTOPILOT_API (https://jobhw.org), AUTOPILOT_TOKEN, AUTOPILOT_WORKER (name),
     JHW_PROFILE (candidate.md), JHW_OUT (/agent/out), AUTOPILOT_APPLY_TIMEOUT_S (1800)."""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

API = os.getenv("JHW_AUTOPILOT_API", "https://jobhw.org").rstrip("/")
TOKEN = os.getenv("AUTOPILOT_TOKEN", "")
NAME = os.getenv("AUTOPILOT_WORKER", "twin")
PROFILE = os.getenv("JHW_PROFILE", "/agent/userdata/candidate.md")
OUT = os.getenv("JHW_OUT", "/agent/out")
AGENT = os.getenv("JHW_AGENT_PY", "/agent/agent.py")
APPLY_TIMEOUT_S = int(os.getenv("AUTOPILOT_APPLY_TIMEOUT_S", "1800"))
STALL_S = int(os.getenv("AUTOPILOT_STALL_S", "420"))
APPLY_TRIES = int(os.getenv("AUTOPILOT_APPLY_TRIES", "2"))
CDP = os.getenv("JHW_CDP_URL", "http://127.0.0.1:9222")
GRAPH_DB = os.getenv("AUTOPILOT_GRAPH_DB", os.path.join(OUT, "autopilot_graph.sqlite"))
# A LONG-LIVED CHROME LEAKS (the architecture doc's main cause of 600-job runs dying). Every
# RECYCLE_EVERY jobs the browser is restarted clean BETWEEN jobs, and stray tabs are closed before
# each job - not only after a failure.
RECYCLE_EVERY = int(os.getenv("AUTOPILOT_RECYCLE_EVERY", "10"))
_JOBS_DONE = [0]
IDLE_S = int(os.getenv("AUTOPILOT_IDLE_S", "60"))
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def call(path: str, body: dict | None = None, timeout: int = 60, raw: bool = False, opener=None):
    """POST (body) or GET to jobhw.org with the worker token. Raises on HTTP errors - the caller decides."""
    req = urllib.request.Request(API + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"},
                                 method="GET" if body is None else "POST")
    with (opener or urllib.request.urlopen)(req, timeout=timeout) as r:
        data = r.read()
    return data if raw else json.loads(data or b"{}")


def report(item: str, state: str = "working", stage: str = "", why: str = "", **k):
    try:
        return call("/api/autopilot/worker/report", dict(worker=NAME, item=item, state=state, stage=stage, why=why, **k))
    except Exception as e:
        log("[warn] report failed:", type(e).__name__, str(e)[:120])
        return {}


def tell(text: str) -> None:
    """One Telegram line per finished job (applied / needs you). Best-effort: never stops the run."""
    try:
        import asyncio
        import ask
        asyncio.run(ask.notify(text[:900]))
    except Exception as e:
        log("[i] telegram notify skipped:", type(e).__name__)


def page_text(html_text: str) -> str:
    t = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html_text or "")
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def fetch_jd(url: str, opener=None) -> str:
    """The posting's text. Plain HTTP first (fast, no browser); a page that is empty without
    JavaScript is rendered in the real browser (CDP), which every ATS driver here already uses."""
    text = ""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
        with (opener or urllib.request.urlopen)(req, timeout=30) as r:
            text = page_text(r.read(3_000_000).decode("utf-8", "replace"))
    except Exception as e:
        log("[i] plain fetch failed:", type(e).__name__)
    if len(text) >= 600:
        return text[:20000]
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.connect_over_cdp(os.getenv("JHW_CDP_URL", "http://127.0.0.1:9222"))
            ctx = b.contexts[0] if b.contexts else b.new_context()
            pg = ctx.new_page()
            try:
                pg.goto(url, timeout=45000, wait_until="domcontentloaded")
                pg.wait_for_timeout(3000)
                text = re.sub(r"\s+", " ", pg.inner_text("body") or "")
            finally:
                pg.close()
    except Exception as e:
        log("[i] browser fetch failed:", type(e).__name__, str(e)[:100])
    return text[:20000]


def place_documents(item: dict, files: list, opener=None) -> bool:
    """Download the tailored PDFs into OUT under the names the engine reads, and stamp them as
    tailored FOR THIS URL so agent.py reuses them instead of building its own (_ensure_fresh_docs)."""
    want = {"resume.pdf": [f for f in files if f.startswith("resume") and f.endswith(".pdf")],
            "cover_letter.pdf": [f for f in files if f.startswith("cover") and f.endswith(".pdf")]}
    if not all(want.values()):
        return False
    os.makedirs(OUT, exist_ok=True)
    for dst, src in want.items():
        data = call("/api/autopilot/worker/artifact/%s/%s" % (item["id"], src[0]), raw=True, opener=opener)
        tmp = os.path.join(OUT, dst + ".part")
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, os.path.join(OUT, dst))
    with open(os.path.join(OUT, ".tailored_for"), "w", encoding="utf-8") as fh:
        fh.write(hashlib.sha1(item["url"].encode()).hexdigest()[:16])
    return True


def verdict_of(output: str) -> tuple:
    """The engine's own words -> (state, why). ONLY the site's confirmation counts as applied."""
    o = output or ""
    if "Application SUBMITTED" in o or "APPLICATION SUBMITTED" in o:
        return "applied", "the site confirmed the submission"
    if "Filled to Review" in o or "stage=review" in o:
        return "needs_human", "filled to the Review page; the site did not confirm a submission"
    tail = " | ".join(l.strip() for l in o.strip().splitlines()[-3:])[:300]
    return "failed_attempt", tail or "the engine produced no output"


_INTERESTING = re.compile(r"^\s*(\[(i|OK|ok|warn|WARN|ERR|ACTION|ask_human[^\]]*)\]|PROGRESS|==)")


def apply(item: dict) -> tuple:
    """The engine, under a WATCHDOG. Its output is streamed to the website's log as it happens
    (the CLI window on Job Scout) and doubles as a heartbeat: silence for STALL_S = stuck = killed."""
    env = dict(os.environ, JHW_AUTOPILOT="1", JHW_ASK_TIMEOUT=os.getenv("JHW_ASK_TIMEOUT", "180"),
               JHW_ELECTRONIC_EMAIL="", PYTHONUNBUFFERED="1")   # the website records the application
    lines, last = [], [time.time()]
    p = subprocess.Popen([sys.executable, AGENT, "apply", item["url"]], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env)

    def reader():
        for ln in p.stdout:
            lines.append(ln.rstrip("\n"))
            last[0] = time.time()
    threading.Thread(target=reader, daemon=True).start()
    t0, sent, beat, why_killed = time.time(), 0, time.time(), ""
    while p.poll() is None:
        time.sleep(2)
        now = time.time()
        if now - last[0] > STALL_S:
            why_killed = "STALLED: no output for %ds (last: %s)" % (STALL_S, (lines[-1] if lines else "-")[:140])
        elif now - t0 > APPLY_TIMEOUT_S:
            why_killed = "ran past the %ds wall" % APPLY_TIMEOUT_S
        if why_killed:
            p.kill()
            break
        if now - beat >= 20:                     # stream + keep the lease alive
            new = [ln for ln in lines[sent:] if _INTERESTING.match(ln)][-6:]
            sent, beat = len(lines), now
            report(item["id"], "working", "applying",
                   line=("engine: " + " | ".join(x.strip()[:150] for x in new)) if new else "engine: working (%ds)" % int(now - t0))
    p.wait(timeout=30)
    out = "\n".join(lines)
    try:
        with open(os.path.join(OUT, "autopilot-%s.log" % item["id"]), "a", encoding="utf-8") as fh:
            fh.write(out + "\n")
    except OSError:
        pass
    if why_killed:
        return "failed_attempt", why_killed
    return verdict_of(out)


def browser_alive(opener=None) -> bool:
    try:
        with (opener or urllib.request.urlopen)(CDP + "/json/version", timeout=10) as r:
            return b"Browser" in r.read()
    except Exception:
        return False


def tidy_tabs() -> None:
    """Before a job: keep ONE tab. Twenty forgotten ATS tabs are how Chrome reaches 1.5 GB."""
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.connect_over_cdp(CDP)
            pages = [p for c in b.contexts for p in c.pages]
            for p in pages[1:]:
                p.close()
    except Exception as e:
        log("[i] tab tidy:", type(e).__name__)


def screenshot() -> bytes:
    """The screen the engine finished on (the site's confirmation, or where it stopped)."""
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.connect_over_cdp(CDP)
            pages = [p for c in b.contexts for p in c.pages]
            return pages[-1].screenshot(full_page=False) if pages else b""
    except Exception as e:
        log("[i] screenshot:", type(e).__name__)
        return b""


def attach(item: dict, name: str, blob: bytes, label: str) -> None:
    """Put the proof ON HIS PIPELINE CARD (best-effort, never fails the job)."""
    if not blob:
        return
    try:
        import base64
        call("/api/autopilot/worker/attach", dict(worker=NAME, item=item["id"], name=name,
                                                   b64=base64.b64encode(blob).decode(), label=label), timeout=120)
    except Exception as e:
        log("[i] attach skipped:", type(e).__name__, str(e)[:80])


def reset_browser() -> None:
    """Close Chrome through CDP; supervisord (autorestart=true) starts a clean one. Best-effort."""
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.connect_over_cdp(CDP)
            b.new_browser_cdp_session().send("Browser.close")
    except Exception as e:
        log("[i] browser reset:", type(e).__name__, str(e)[:80])


# ------------------------------------------------------------------------------- the graph
def n_fetch(s):
    it = s["item"]
    report(it["id"], "working", "fetching")
    jd = fetch_jd(it["url"])
    if len(jd) < 200:
        return {"outcome": "needs_human", "outcome_why": "could not read the posting (%d chars) - open it yourself" % len(jd)}
    return {"jd": jd}


def n_qualify(s):
    it = s["item"]
    report(it["id"], "working", "qualifying")
    q = call("/api/autopilot/worker/qualify", dict(worker=NAME, item=it["id"], jd_text=s["jd"], profile=s["profile"]), timeout=240)
    score = {"votes": q.get("votes"), "domain": q.get("domain")}
    if q.get("verdict") != "qualified":
        return {"outcome": "rejected" if q.get("verdict") == "rejected" else "hold", "outcome_why": q.get("why", ""), "score": score}
    report(it["id"], "working", "tailoring", q.get("why", ""), score=score)
    return {"score": score, "why": q.get("why", "")}


def n_tailor(s):
    it = s["item"]
    t = call("/api/autopilot/worker/tailor", dict(worker=NAME, item=it["id"], jd_text=s["jd"], profile=s["profile"]), timeout=600)
    if not t.get("job_id"):
        return {"outcome": "hold", "outcome_why": "the Tailor returned no documents"}
    report(it["id"], "working", "tailoring", job_id=t["job_id"], line="tailored: %s" % ", ".join(t.get("files") or []))
    if not place_documents(it, t.get("files") or []):
        return {"outcome": "hold", "outcome_why": "the tailored PDFs were not found", "job_id": t["job_id"]}
    return {"job_id": t["job_id"]}


def n_browser_ok(s):
    for _ in range(4):
        if browser_alive():
            tidy_tabs()
            return {}
        log("[i] browser not answering on CDP - waiting for supervisord to bring it back")
        time.sleep(30)
    return {"outcome": "failed_attempt", "outcome_why": "the browser did not come back on CDP"}


def n_apply(s):
    it = s["item"]
    report(it["id"], "working", "applying", line="applying (try %d of %d)" % (s.get("apply_tries", 0) + 1, APPLY_TRIES))
    state, why = apply(it)
    return {"outcome": state, "outcome_why": why, "apply_tries": s.get("apply_tries", 0) + 1}


def n_reset(s):
    report(s["item"]["id"], "working", "applying", line="resetting the browser after: %s" % s.get("outcome_why", "")[:200])
    reset_browser()
    time.sleep(20)
    return {"outcome": ""}


def n_finish(s):
    it, out, why = s["item"], s.get("outcome") or "failed_attempt", s.get("outcome_why", "")
    if out == "failed_attempt":
        # NOT final: the website hands it out again after the lease, up to MAX_ATTEMPTS.
        report(it["id"], "working", "applying", why, line="attempt failed: %s" % why)
        return {}
    report(it["id"], out, "applying" if out in ("applied", "needs_human") else "qualifying", why,
           score=s.get("score"), job_id=s.get("job_id", ""))
    if out in ("applied", "needs_human") and s.get("job_id"):
        # THE PROOF ON THE CARD: the last screen, and everything the engine typed and answered
        attach(it, "final-screen.png", screenshot(), "autopilot: the screen it finished on")
        try:
            with open(os.path.join(OUT, "autopilot-%s.log" % it["id"]), "rb") as fh:
                attach(it, "autopilot-run.log", fh.read()[-400000:], "autopilot: the full engine log")
        except OSError:
            pass
    if out == "applied":
        tell("APPLIED: %s - %s\n%s\nIt is in your Pipeline as Applied." % (it["title"], it["company"], it["url"]))
    elif out == "needs_human":
        tell("NEEDS YOU: %s - %s\n%s\n%s" % (it["title"], it["company"], it["url"], why))
    return {}


def _route(nxt):
    return lambda s: "finish" if s.get("outcome") else nxt


def _after_apply(s):
    if s.get("outcome") == "failed_attempt" and s.get("apply_tries", 0) < APPLY_TRIES:
        return "reset_browser"
    return "finish"


_GRAPH = {}


def graph():
    """Built once per process; the checkpointer is a file on the OUT volume, so it outlives the container."""
    if "app" in _GRAPH:
        return _GRAPH["app"]
    import sqlite3
    from typing import TypedDict
    from langgraph.checkpoint.sqlite import SqliteSaver
    from langgraph.graph import END, StateGraph
    from langgraph.types import RetryPolicy

    class S(TypedDict, total=False):
        item: dict
        profile: str
        jd: str
        why: str
        score: dict
        job_id: str
        outcome: str
        outcome_why: str
        apply_tries: int

    net = RetryPolicy(max_attempts=3, initial_interval=5.0, backoff_factor=3.0, max_interval=120.0,
                      retry_on=(urllib.error.URLError, ConnectionError, TimeoutError, OSError))
    g = StateGraph(S)
    g.add_node("fetch", n_fetch, retry_policy=net)
    g.add_node("qualify", n_qualify, retry_policy=net)
    g.add_node("tailor", n_tailor, retry_policy=net)
    g.add_node("browser_ok", n_browser_ok)
    g.add_node("apply", n_apply)
    g.add_node("reset_browser", n_reset)
    g.add_node("finish", n_finish, retry_policy=net)
    g.set_entry_point("fetch")
    g.add_conditional_edges("fetch", _route("qualify"), {"qualify": "qualify", "finish": "finish"})
    g.add_conditional_edges("qualify", _route("tailor"), {"tailor": "tailor", "finish": "finish"})
    g.add_conditional_edges("tailor", _route("browser_ok"), {"browser_ok": "browser_ok", "finish": "finish"})
    g.add_conditional_edges("browser_ok", _route("apply"), {"apply": "apply", "finish": "finish"})
    g.add_conditional_edges("apply", _after_apply, {"reset_browser": "reset_browser", "finish": "finish"})
    g.add_edge("reset_browser", "browser_ok")
    g.add_edge("finish", END)
    os.makedirs(os.path.dirname(GRAPH_DB) or ".", exist_ok=True)
    _GRAPH["app"] = g.compile(checkpointer=SqliteSaver(sqlite3.connect(GRAPH_DB, check_same_thread=False)))
    return _GRAPH["app"]


def one(item: dict, profile: str) -> None:
    """Run - or RESUME - this job's graph. A thread interrupted mid-way (crash, reboot) continues at
    the node it was in; a finished thread starts again from the top (a re-claimed failed attempt)."""
    app = graph()
    cfg = {"configurable": {"thread_id": item["id"]}, "recursion_limit": 40}
    log("[job]", item["title"], "-", item["company"], item["url"])
    st = app.get_state(cfg)
    if st and st.next:
        report(item["id"], "working", "", line="resuming the graph at node %s" % ",".join(st.next))
        app.invoke(None, cfg)
    else:
        app.invoke({"item": item, "profile": profile, "apply_tries": 0, "outcome": ""}, cfg)


def loop() -> None:
    if not TOKEN:
        sys.exit("[ERR] AUTOPILOT_TOKEN is not set - the worker cannot talk to jobhw.org")
    backoff = IDLE_S
    while True:
        try:
            profile = open(PROFILE, encoding="utf-8").read()
        except OSError as e:
            log("[ERR] cannot read the profile", PROFILE, type(e).__name__)
            time.sleep(300)
            continue
        try:
            got = call("/api/autopilot/worker/claim", {"worker": NAME})
            backoff = IDLE_S
        except Exception as e:
            log("[warn] jobhw.org unreachable:", type(e).__name__, str(e)[:100], "- retrying in", backoff, "s")
            time.sleep(backoff)
            backoff = min(backoff * 2, 900)
            continue
        item = got.get("item")
        if not item:
            try:
                call("/api/autopilot/worker/heartbeat", {"worker": NAME, "note": "idle"})
            except Exception:
                pass
            time.sleep(IDLE_S)
            continue
        try:
            one(item, profile)
            _JOBS_DONE[0] += 1
            if RECYCLE_EVERY and _JOBS_DONE[0] % RECYCLE_EVERY == 0:
                log("[i] recycling Chrome after %d jobs (leak hygiene)" % _JOBS_DONE[0])
                reset_browser()
        except Exception as e:                    # ONE JOB'S FAILURE NEVER STOPS THE WORKER
            why = "%s: %s" % (type(e).__name__, str(e)[:200])
            log("[ERR] job failed:", why)
            report(item["id"], "working", "", why, line="error, will be retried: %s" % why)


if __name__ == "__main__":
    loop()
