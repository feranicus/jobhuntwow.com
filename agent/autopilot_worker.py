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
import urllib.parse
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


LOGS = os.path.join(OUT, "logs")


def _append(name: str, text: str) -> None:
    """A bookkeeping write never stops a job (class 39) - but it says so once."""
    try:
        os.makedirs(LOGS, exist_ok=True)
        with open(os.path.join(LOGS, name), "a", encoding="utf-8") as fh:
            fh.write(text if text.endswith("\n") else text + "\n")
    except OSError as e:
        if not _append.__dict__.get("warned"):
            _append.warned = True
            print("[warn] log file %s not writable: %s" % (name, e), flush=True)


def log(*a):
    line = " ".join(str(x) for x in a)
    print(time.strftime("%H:%M:%S"), line, flush=True)
    _append("worker.log", time.strftime("%Y-%m-%d %H:%M:%S ") + line)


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


# Job BOARDS that list a posting but do not take the application themselves. Their page carries
# an outbound "Apply" link to the employer's ATS - THAT is what the engine must open, or it lands
# in the generic driver on a page that has no form (2026-12-11: Himalayas / Welcome to the Jungle).
BOARD_HOSTS = ("himalayas.app", "jobicy.com", "jooble.", "adzuna.", "talent.com", "welcometothejungle.com", "remoteok.com", "weworkremotely.com",
               "remotive.com", "jobgether.com", "builtin.com", "wellfound.com", "otta.com",
               "workingnomads.com", "indeed.com", "glassdoor.", "stepstone.", "xing.com")
ATS_HOSTS = ("greenhouse.io", "lever.co", "ashbyhq.com", "myworkdayjobs.com", "workable.com",
             "smartrecruiters.com", "personio.", "recruitee.com", "teamtailor.com", "bamboohr.com",
             "breezy.hr", "icims.com", "successfactors", "jobvite.com", "pinpointhq.com",
             "rippling.com", "comeet.com", "phenom", "taleo.net", "oraclecloud.com")
_APPLY_TARGET = {}            # url -> the ATS link found on its page (read by n_fetch)


_ASSET = re.compile(r"\.(ico|png|jpe?g|gif|svg|webp|css|js|woff2?|ttf|map|json|xml)(\?|$)|/(_next|static|assets|api/images|"
                    r"cdn-cgi|images?)/|cookie|privacy|terms|legal|impressum|/favicon", re.I)


def ats_link_in(html_text: str, base: str = "") -> str:
    """The employer's ATS link on a job BOARD page. '' when there is none - never a guess.

    MEASURED 2026-12-11, the first version took ANY href to an ATS host, and the engine was then sent
    to apply on `staticfe.bamboohr.com/.../favicon.ico`, `workable.com/cookies`, a Rippling CSS file
    and an Ashby logo. Now: <a> links only, no assets/legal pages, a real path - and NOT on a page that
    already IS an ATS (there the page itself is where he applies)."""
    if any(a in urllib.parse.urlparse(base).netloc.lower() for a in ATS_HOSTS):
        return ""
    for m in re.finditer(r'<a\b[^>]*?\bhref=["\']([^"\']+)["\']', html_text or "", re.I):
        href = html.unescape(m.group(1)).strip()
        if href.startswith("//"):
            href = "https:" + href
        if not href.startswith("http"):
            continue
        u = urllib.parse.urlparse(href)
        if not any(a in u.netloc.lower() for a in ATS_HOSTS) or _ASSET.search(href):
            continue
        if len([seg for seg in u.path.split("/") if seg]) < 2 and "gh_jid" not in u.query:
            continue                      # a bare company/root page is not a posting
        return href
    return ""


def render_posting(url: str, wait_s: int = 20) -> tuple:
    """The real browser (CDP), waiting until the page has actually rendered its text - a fixed 3 s
    after DOMContentLoaded returned 0 characters for Workday, Workable, Ashby and Welcome to the
    Jungle. -> (text, html)."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        ctx = b.contexts[0] if b.contexts else b.new_context()
        pg = ctx.new_page()
        try:
            pg.goto(url, timeout=45000, wait_until="domcontentloaded")
            text, t0 = "", time.time()
            while time.time() - t0 < wait_s:
                try:
                    text = re.sub(r"\s+", " ", pg.inner_text("body") or "")
                except Exception:
                    text = ""
                if len(text) >= 1200:
                    break
                pg.wait_for_timeout(1500)
            return text, pg.content()
        finally:
            pg.close()


def fetch_jd(url: str, opener=None) -> str:
    """The posting's text (never raises; '' when nothing could be read). Plain HTTP first, then the
    real browser. Also records the ATS link a job BOARD page points at, in _APPLY_TARGET[url]."""
    text, raw, how = "", "", []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
        with (opener or urllib.request.urlopen)(req, timeout=30) as r:
            raw = r.read(3_000_000).decode("utf-8", "replace")
            text = page_text(raw)
        how.append("http %d chars" % len(text))
    except Exception as e:
        how.append("http failed (%s)" % type(e).__name__)
    host = urllib.parse.urlparse(url).netloc.lower()
    board = any(b in host for b in BOARD_HOSTS)
    target = ats_link_in(raw, url)
    if len(text) < 1200 or (board and not target):
        try:
            t2, raw2 = render_posting(url)
            how.append("browser %d chars" % len(t2))
            if len(t2) > len(text):
                text = t2
            target = target or ats_link_in(raw2, url)
        except Exception as e:
            how.append("browser failed (%s: %s)" % (type(e).__name__, str(e)[:80]))
    if target:
        _APPLY_TARGET[url] = target
    log("[fetch]", url[:110], "->", ", ".join(how), "| apply target:", target or "this page")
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
            # EVERY engine line, not a filtered few (2026-12-11: the web log showed "applying (try 1
            # of 2)" and then nothing for seven minutes, so nobody could see where it stood)
            new = [ln for ln in lines[sent:] if ln.strip()][-12:]
            sent, beat = len(lines), now
            report(item["id"], "working", "applying",
                   line=("engine:\n  " + "\n  ".join(x.strip()[:200] for x in new)) if new
                   else "engine: no output for %ds (it is killed at %ds of silence)" % (int(now - last[0]), STALL_S))
    p.wait(timeout=30)
    out = "\n".join(lines)
    try:
        with open(os.path.join(OUT, "autopilot-%s.log" % item["id"]), "a", encoding="utf-8") as fh:
            fh.write(out + "\n")
    except OSError:
        pass
    _append("engine.log", "\n===== %s  %s - %s\n===== %s\n%s\n===== exit %s%s\n" % (
        time.strftime("%Y-%m-%d %H:%M:%S"), item.get("title", ""), item.get("company", ""), item["url"],
        out, p.returncode, ("  KILLED: " + why_killed) if why_killed else ""))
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
    target = _APPLY_TARGET.get(it["url"], "")
    # AN UNREADABLE PAGE IS NOT A JOB FOR HIM (2026-12-11, his words: "I don't want to be bothered").
    # It goes on with whatever text there is: the qualifier judges a thin posting on its title, and
    # the ENGINE opens the page itself - it never needed our scrape to fill the form.
    report(it["id"], "working", "fetching",
           line="read %d chars%s" % (len(jd), ("; apply target " + target[:120]) if target else ""))
    return {"jd": jd, "apply_url": target}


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
    state, why = apply(dict(it, url=s.get("apply_url") or it["url"]))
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
    # NO "NEEDS YOU" MESSAGES (2026-12-11, his words: "bothered like a parrot"). Those land on the
    # card and in the log; Telegram carries only what he asked for - a submitted application.
    return {}


def _route(nxt):
    return lambda s: "finish" if s.get("outcome") else nxt


def _after_apply(s):
    if s.get("outcome") == "failed_attempt" and s.get("apply_tries", 0) < APPLY_TRIES:
        return "reset_browser"
    return "finish"


_GRAPH = {}


def traced(name, fn):
    """THE LANGGRAPH LOG (2026-12-11, his ask: "LangGraph logs how it's working or not working").
    Every node: entered (with the job), left (with what it decided and how long it took), or RAISED -
    a raise is what the RetryPolicy retries, so each retry shows up as one more 'enter' line."""
    def run(s):
        it = (s or {}).get("item") or {}
        t0 = time.time()
        _append("graph.log", "%s  %-13s ENTER  %s  %s - %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), name,
                it.get("id", "?"), str(it.get("title", ""))[:60], str(it.get("company", ""))[:40]))
        try:
            out = fn(s) or {}
        except Exception as e:
            _append("graph.log", "%s  %-13s RAISED %s  %s: %s  (%dms) - the retry policy decides what happens next"
                    % (time.strftime("%Y-%m-%d %H:%M:%S"), name, it.get("id", "?"), type(e).__name__, str(e)[:200],
                       int((time.time() - t0) * 1000)))
            raise
        _append("graph.log", "%s  %-13s LEFT   %s  %s  (%dms)" % (
            time.strftime("%Y-%m-%d %H:%M:%S"), name, it.get("id", "?"),
            ("outcome=%s why=%s" % (out.get("outcome"), str(out.get("outcome_why", ""))[:160])) if out.get("outcome")
            else "-> next (%s)" % ",".join(sorted(k for k in out if k not in ("jd", "profile"))) or "-",
            int((time.time() - t0) * 1000)))
        return out
    return run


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
        apply_url: str
        why: str
        score: dict
        job_id: str
        outcome: str
        outcome_why: str
        apply_tries: int

    net = RetryPolicy(max_attempts=3, initial_interval=5.0, backoff_factor=3.0, max_interval=120.0,
                      retry_on=(urllib.error.URLError, ConnectionError, TimeoutError, OSError))
    g = StateGraph(S)
    g.add_node("fetch", traced("fetch", n_fetch), retry_policy=net)
    g.add_node("qualify", traced("qualify", n_qualify), retry_policy=net)
    g.add_node("tailor", traced("tailor", n_tailor), retry_policy=net)
    g.add_node("browser_ok", traced("browser_ok", n_browser_ok))
    g.add_node("apply", traced("apply", n_apply))
    g.add_node("reset_browser", traced("reset_browser", n_reset))
    g.add_node("finish", traced("finish", n_finish), retry_policy=net)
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


UPLOAD_KINDS = ("worker", "graph", "engine", "events", "chromium", "stagehand", "telegram", "all")
# where each one lives inside this container (the host watchdog writes chromium/stagehand/telegram/all)
_LOG_PATH = {"events": lambda: os.getenv("EVENTS_LOG", os.path.join(OUT, "events.jsonl"))}
UPLOAD_EVERY_S = int(os.getenv("AUTOPILOT_LOG_UPLOAD_S", "60"))
UPLOAD_TAIL = 2 * 1024 * 1024


def upload_logs(opener=None) -> dict:
    """The tail of each log file -> jobhw.org, where Job Scout's buttons serve it. chromium.log and
    stagehand.log are written by the HOST watchdog (it can read docker logs; this container cannot)."""
    import base64
    sent = {}
    for kind in UPLOAD_KINDS:
        path = _LOG_PATH[kind]() if kind in _LOG_PATH else os.path.join(LOGS, kind + ".log")
        try:
            with open(path, "rb") as fh:
                fh.seek(0, 2)
                size = fh.tell()
                fh.seek(max(0, size - UPLOAD_TAIL))
                data = fh.read()
        except OSError:
            continue
        try:
            call("/api/autopilot/worker/logs", {"worker": NAME, "kind": kind,
                                                "b64": base64.b64encode(data).decode()}, timeout=60, opener=opener)
            sent[kind] = len(data)
        except Exception as e:
            print("[warn] log upload %s failed: %s" % (kind, type(e).__name__), flush=True)
    return sent


def _uploader():
    while True:
        time.sleep(UPLOAD_EVERY_S)
        try:
            upload_logs()
        except Exception as e:
            print("[warn] log uploader: %s" % type(e).__name__, flush=True)


def loop() -> None:
    if not TOKEN:
        sys.exit("[ERR] AUTOPILOT_TOKEN is not set - the worker cannot talk to jobhw.org")
    threading.Thread(target=_uploader, daemon=True).start()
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
