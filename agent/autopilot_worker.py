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
# A STANDBY SLOT (2026-12-13, pool.py): this worker runs for ANOTHER user. It has none of his things - no
# Telegram, no log uploads into his store, no candidate.md of his. His home address and letters only for a member he named: the website says so in the kit. It writes its leaseholder's
# facts (the kit) into its own, wiped-after-use folders. '' = his own worker, exactly as before.
SLOT = os.getenv("JHW_SLOT", "").strip()
PROFILE = os.getenv("JHW_PROFILE", "/agent/userdata/candidate.md")
PORTFOLIO = os.getenv("JHW_PORTFOLIO", os.path.join(os.path.dirname(PROFILE), "project_portfolio.md"))
OUT = os.getenv("JHW_OUT", "/agent/out")
AGENT = os.getenv("JHW_AGENT_PY", "/agent/agent.py")
APPLY_TIMEOUT_S = int(os.getenv("AUTOPILOT_APPLY_TIMEOUT_S", "1800"))
STALL_S = int(os.getenv("AUTOPILOT_STALL_S", "420"))
APPLY_TRIES = int(os.getenv("AUTOPILOT_APPLY_TRIES", "2"))
MAX_ATTEMPTS = int(os.getenv("AUTOPILOT_MAX_ATTEMPTS", "3"))      # the website fails a job after this many (backend/app/autopilot.py)
CDP = os.getenv("JHW_CDP_URL", "http://127.0.0.1:9222")
GRAPH_DB = os.getenv("AUTOPILOT_GRAPH_DB", os.path.join(OUT, "autopilot_graph.sqlite"))
# A LONG-LIVED CHROME LEAKS (the architecture doc's main cause of 600-job runs dying). Every
# RECYCLE_EVERY jobs the browser is restarted clean BETWEEN jobs, and stray tabs are closed before
# each job - not only after a failure.
RECYCLE_EVERY = int(os.getenv("AUTOPILOT_RECYCLE_EVERY", "10"))
_JOBS_DONE = [0]
# 60 s idle meant his Start waited up to a minute for the first claim (2026-12-11: 56 s measured).
# A claim is one tiny authenticated POST; 10 s costs nothing.
IDLE_S = int(os.getenv("AUTOPILOT_IDLE_S", "10"))
BACKOFF_MAX_S = int(os.getenv("AUTOPILOT_BACKOFF_MAX_S", "60"))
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


_EPOCH = {}                     # item -> the number of the claim this worker holds (autopilot.report refuses an older one)
_KIND = {}                      # item -> the kind of failure of its last run (flows/episodes.py)


def _kind_of(why: str) -> str:
    try:
        _flows()
        import episodes as EP
        return EP.kind_of(why)
    except Exception as e:
        log("[warn] kind of failure: %s" % type(e).__name__)
        return ""


def report(item: str, state: str = "working", stage: str = "", why: str = "", **k):
    try:
        if state in ("hold", "failed", "needs_human") and (stage in ("applying", "tailoring") or _KIND.get(item)):
            k.setdefault("kind", _KIND.pop(item, "") or _kind_of(why))
        return call("/api/autopilot/worker/report", dict(worker=NAME, item=item, state=state, stage=stage, why=why, epoch=_EPOCH.get(item, 0), **k))
    except Exception as e:
        log("[warn] report failed:", type(e).__name__, str(e)[:120])
        return {}


def call_quiet(path: str, body: dict) -> dict:
    try:
        return call(path, body)
    except Exception as e:
        log("[warn]", path, "failed:", type(e).__name__, str(e)[:120])
        return {}


TOLD_FILE = os.path.join(OUT, ".told.json")
TOLD_S = 24 * 3600


def said_before(text: str, now=None) -> bool:
    """The same words within a day are not a message. Numbers and dates are ignored: "retry 3" is not news either."""
    now = now or time.time()
    key = hashlib.sha1(re.sub(r"\d+", "#", str(text or "").lower()).encode()).hexdigest()[:20]
    if re.match(r"(?i)back to work|i am waiting", str(text or "")):
        return False                             # a state that changed is news every time
    try:
        with open(TOLD_FILE, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        d = {}
    d = {k: v for k, v in d.items() if now - float(v) < TOLD_S}
    hit = key in d
    d.setdefault(key, now)
    try:
        with open(TOLD_FILE + ".part", "w", encoding="utf-8") as fh:
            json.dump(d, fh)
        os.replace(TOLD_FILE + ".part", TOLD_FILE)
    except OSError:
        pass
    return hit


def tell(text: str) -> None:
    """One Telegram line per finished job (applied / needs you). Best-effort: never stops the run."""
    if said_before(text):
        log("[i] not sent twice: %s" % str(text)[:100].replace("\n", " / "))
        return
    if SLOT:                                     # HIS Telegram: never a pool user's job. That user reads it in the chat on the site
        call_quiet("/api/electronic-chat/worker/say", {"text": text[:3000], "uid": "%d" % time.time_ns()})
        return
    try:
        import asyncio
        import ask
        asyncio.run(ask.notify(text[:3000]))
    except Exception as e:
        log("[i] telegram notify skipped:", type(e).__name__)


def own_data(raw: str) -> str:
    """Comeet writes the job as data into its page and draws it with JavaScript: read as HTML, EVERY job there was the same 1,032 characters with "No open positions"
    (1 Jan 2027, eight of eight; Comeet is the most used system in Israel). -> the job's text, '' for another page."""
    i = (raw or "").find("POSITION_DATA = {")
    if i < 0:
        return ""
    try:
        d, _ = json.JSONDecoder().raw_decode(raw[i + len("POSITION_DATA = "):])
        loc = d.get("location") or {}
        parts = [str(d.get("name") or ""), str(d.get("company_name") or ""), ", ".join(str(loc.get(k)) for k in ("city", "state", "country") if loc.get(k))]
        parts += [str(d.get(k) or "") for k in ("employment_type", "experience_level", "workplace_type", "department")]
        for x in sorted((d.get("custom_fields") or {}).get("details") or [], key=lambda x: int(x.get("order") or 0)):
            parts.append("%s: %s" % (x.get("name") or "", x.get("value") or ""))
        return page_text(" . ".join(p for p in parts if p))
    except (ValueError, TypeError, AttributeError):
        return ""


def page_text(html_text: str) -> str:
    t = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html_text or "")
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


# Job BOARDS that list a posting but do not take the application themselves. Their page carries
# an outbound "Apply" link to the employer's ATS - THAT is what the engine must open, or it lands
# in the generic driver on a page that has no form (2026-12-11: Himalayas / Welcome to the Jungle).
BOARD_HOSTS = ("himalayas.app", "jobicy.com", "jooble.", "adzuna.", "talent.com", "welcometothejungle.com", "remoteok.com", "weworkremotely.com",
               "remotive.com", "jobgether.com", "builtin.com", "wellfound.com", "otta.com",
               "workingnomads.com", "indeed.com", "glassdoor.", "stepstone.", "xing.com",
               # MEASURED 2026-12-12 (the night run): jobsbylevel.com held SEVEN jobs for 4-16 min each
               # ("Stuck: no progress"), arbeitsagentur.de put up a human check twice, and a LinkedIn
               # job page failed six times on "LinkedIn logged out". All three LIST jobs; none is
               # where the employer takes the application.
               "jobsbylevel.com", "arbeitsagentur.de") + (
               () if os.getenv("AUTOPILOT_LINKEDIN_APPLY", "0") == "1" else ("linkedin.com",))
ATS_HOSTS = ("greenhouse.io", "lever.co", "ashbyhq.com", "myworkdayjobs.com", "workable.com",
             "smartrecruiters.com", "personio.", "recruitee.com", "teamtailor.com", "bamboohr.com",
             "breezy.hr", "icims.com", "successfactors", "jobvite.com", "pinpointhq.com",
             "rippling.com", "comeet.com", "phenom", "taleo.net", "oraclecloud.com")
_APPLY_TARGET = {}            # url -> the ATS link found on its page (read by n_fetch)
_VIA_HOME = {}                # url -> True when only the HOME BRIDGE could read it (apply goes the same way)
# A SITE THAT REFUSES THIS SERVER'S ADDRESS (2026-12-11: Breezy and Welcome to the Jungle answered the
# twin with CloudFront "403 ERROR - Request blocked" while the same page opens from his PC in Israel).
# That is the site's firewall judging a datacenter IP - no browser setting changes it. The job is still
# qualified and tailored (his documents land on the card) and then PARKED with the reason, instead of
# the model "applying" to an error page and declaring itself done with nothing filled.
BLOCK_RX = re.compile(r"generated by cloudfront|request blocked\. we can.t connect|403 error\s+the request could not be satisfied|"
                      r"attention required! \| cloudflare|sorry, you have been blocked|access denied.{0,80}(reference|edgesuite|akamai)|"
                      r"you don.t have permission to access .{0,80} on this server", re.I)
_BLOCKED = {}                 # url -> host that refused us (read by n_fetch)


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


def is_board(url: str) -> bool:
    return any(b in urllib.parse.urlparse(url or "").netloc.lower() for b in BOARD_HOSTS)


_URL_IN_LINE = re.compile(r"https?://([A-Za-z0-9.-]+)")


def board_redirect(line: str, job_url: str) -> str:
    """The BOARD host an engine line shows the application landed on, when the job itself is NOT on that
    board, else ''. MEASURED 2026-12-14: 87secondsgroup.hire.trakstar.com's 'Apply' went to
    ?apply_with_indeed=true -> secure.indeed.com/auth, and the engine typed his e-mail into Indeed's sign-in
    (then held him 45 min on it). An employer that only takes Indeed Apply is a board-only job. PURE."""
    if "navigated to" not in line and '"url":' not in line and "ATS = " not in line:
        return ""
    if is_board(job_url):
        return ""
    for h in _URL_IN_LINE.findall(line or ""):
        if is_board("https://" + h) and h.lower() not in (urllib.parse.urlparse(job_url).netloc or "").lower():
            return h.lower()
    m = re.search(r"ATS = '(indeed|glassdoor|stepstone|xing)'", line or "")
    return (m.group(1) + ".com") if m else ""


def _words(t: str) -> list:
    t = re.sub(r"\((?:m/w/d|w/m/d|f/h|h/f|h/f/x|m/f/d|all genders)\)", " ", str(t or "").lower())
    return re.findall(r"[a-z0-9\u00c0-\u024f]{2,}", t)


def xray_candidates(html_text: str) -> list:
    """PURE. DuckDuckGo's HTML results -> the ATS posting URLs they point at, in order."""
    out = []
    for m in re.finditer(r'href="([^"]+)"', html_text or ""):
        href = html.unescape(m.group(1))
        q = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
        u = (q.get("uddg") or [href])[0]
        if u.startswith("//"):
            u = "https:" + u
        if (u.startswith("http") and any(a in urllib.parse.urlparse(u).netloc.lower() for a in ATS_HOSTS)
                and not _ASSET.search(u) and len([x for x in urllib.parse.urlparse(u).path.split("/") if x]) >= 2
                and u not in out):
            out.append(u)
    return out[:6]


def confirms(page_text: str, title: str, company: str) -> bool:
    """PURE. The page names the company and EVERY word of the title - evidence, not a hunch."""
    t = " ".join(_words(page_text))
    co = [w for w in _words(company) if w not in ("inc", "ltd", "llc", "gmbh", "ag", "sa", "plc", "co", "corp", "group")]
    return bool(co) and all(w in t for w in co[:2]) and all(w in t.split() for w in _words(title))


def xray(title: str, company: str, opener=None) -> str:
    """HIS IDEA (2026-12-11): an X-ray search for the employer's own posting - restricted to the ATS
    hosts, every candidate OPENED and checked to name the company and the whole title. '' = none."""
    sites = " OR ".join("site:" + h.strip(".") for h in ATS_HOSTS[:14])
    q = '"%s" "%s" (%s)' % (company, title, sites)
    try:
        req = urllib.request.Request("https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": q}),
                                     headers={"User-Agent": UA})
        with (opener or urllib.request.urlopen)(req, timeout=20) as r:
            body = r.read(1_500_000).decode("utf-8", "replace")
    except Exception as e:
        log("[xray] search failed:", type(e).__name__)
        return ""
    for u in xray_candidates(body):
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA})
            with (opener or urllib.request.urlopen)(req, timeout=20) as r:
                txt = page_text(r.read(2_000_000).decode("utf-8", "replace"))
        except Exception:
            continue
        if confirms(txt, title, company):
            return u
    return ""


# Boards that want an account before they show the employer: their Apply button is never pressed (his rule of 11 Dec)
WALLED = ("linkedin.", "indeed.", "glassdoor.", "stepstone.", "xing.", "jobicy.com", "arbeitsagentur.de", "wellfound.", "welcometothejungle.", "otta.")
BOARD_APPLY_JS = r"""() => { const v = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none' && !e.closest('[inert]'); };
  const a = [...document.querySelectorAll('a[href],button')].filter(e => v(e) && !/sponsored/.test(e.rel || '') && !/partner|affiliate/i.test(e.getAttribute('href') || ''))
    .find(e => /^(apply|bewerben|jetzt bewerben|view (the )?(job|original)|go to (job|application))\b/i.test((e.innerText || '').trim()) && !/with ai|auto.?apply|with (indeed|linkedin)/i.test(e.innerText));
  if (!a) return ''; a.setAttribute('data-jhw-exit', '1'); return (a.innerText || '').trim().slice(0, 60); }"""


def board_exit(item: dict, board: str = "", open_=None) -> tuple:
    """-> (url, why). THE BOARD'S OWN "APPLY" LINK, pressed once in the live browser like a person does; where it lands is the employer's
    posting (2026-12-25, Open Cosmos: the engine pressed it ten times and never looked at the tab it opened). The landing page must
    name this company and this title. Every tab opened here is closed here. Never raises."""
    board = board or item.get("url", "")
    host = urllib.parse.urlparse(board).netloc.lower()
    if not is_board(board) or any(x in host for x in WALLED):
        return "", "%s shows the employer only after a sign-in" % host
    try:
        url, text = open_(board, bool(item.get("via_home"))) if open_ else _press_apply(board, bool(item.get("via_home")), keep_sign_in=bool(item.get("session")))
    except Exception as e:
        return "", "the Apply link on %s could not be opened (%s)" % (host, type(e).__name__)
    if url and is_board(url) and SIGN_IN.search(url):
        return "", "sign in to %s once in the live browser (https://jobhw.org/novnc/live), then press the button again: its Apply button works only for people who are signed in" % host
    if not url or is_board(url):
        return "", "%s has no Apply link that leaves the board" % host
    if not confirms(text, item.get("title", ""), item.get("company", "")):
        return "", "the Apply link leads to %s, which does not show this job (probably closed)" % urllib.parse.urlparse(url).netloc
    return url.split("#")[0], "the board's own Apply link"


# Boards where he has an account: signed in ONCE in the live browser, their Apply button leads to the employer (his way through Himalayas, 26 Dec 2026)
SIGNED_IN = ("himalayas.app",)
ONLY_HE = re.compile(r"sign in to \S+ once")
SIGN_IN = re.compile(r"/(sign-?up|sign-?in|log-?in|register|auth)\b", re.I)
NEXT_JS = r"""(done) => { const v = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none' && !e.closest('[inert]'); };
  const T = e => (e.innerText || '').replace(/\s+/g, ' ').trim(); const box = [...document.querySelectorAll('[role=dialog],[aria-modal=true],dialog[open]')].filter(v).pop();
  const a = [...(box || document).querySelectorAll('a[href],button')].filter(e => v(e) && !/sponsored/.test(e.rel || '') && !done.includes(T(e)))
    .find(e => /^(i.?m ready to apply|ready to apply|continue( to .{3,40})?|apply (now|on|at|externally)\b.{0,40}|go to (the )?(application|company|employer).{0,20}|proceed.{0,30}|visit .{2,40}site)$/i.test(T(e)) && !/\bai\b|generate|upgrade|premium|auto.?apply|with (indeed|linkedin)/i.test(T(e)));
  document.querySelectorAll('[data-jhw-exit]').forEach(e => e.removeAttribute('data-jhw-exit')); if (!a) return ''; a.setAttribute('data-jhw-exit', '1'); return T(a).slice(0, 60); }"""


def press_through(ctx, board: str, presses: int = 3, keep_sign_in: bool = False) -> tuple:
    """-> (where the board's Apply leads, its text). Pressed like a person does: Apply now, then the button of the pop-up that opens, until the board is left.
    Tabs opened here are closed here - except the board's sign-in page when he is the one who has to use it."""
    old, done, to = list(ctx.pages), [], None
    try:
        to = pg = ctx.new_page()
        pg.goto(board, timeout=45000, wait_until="domcontentloaded")
        pg.wait_for_timeout(2500)
        for n in range(presses):
            name = to.evaluate(BOARD_APPLY_JS) if n == 0 else to.evaluate(NEXT_JS, done)
            if not name:
                break
            done.append(name)
            had, was = list(ctx.pages), to.url
            to.click("[data-jhw-exit]", timeout=8000)
            for k in range(24):
                new = [x for x in ctx.pages if x not in had]
                to = new[-1] if new else to
                if to.url.startswith("http") and (not is_board(to.url) or SIGN_IN.search(to.url)):
                    break
                if k >= 5 and not new and to.url == was and to.evaluate(NEXT_JS, done):
                    break                                  # a pop-up is waiting with the next button
                to.wait_for_timeout(500)
            log("[board] pressed %r -> %s" % (name, to.url[:120]))
            if not is_board(to.url) or SIGN_IN.search(to.url):
                break
        to.wait_for_load_state("domcontentloaded", timeout=20000)
        text = ""
        for _ in range(8 if not is_board(to.url) else 1):
            text = to.inner_text("body") or ""
            if len(text) >= 600:
                break
            to.wait_for_timeout(1000)
        return to.url, to.title() + " " + urllib.parse.urlparse(to.url).netloc.replace("-", " ").replace(".", " ") + " " + text
    finally:
        stay = to if keep_sign_in and to is not None and is_board(to.url) and SIGN_IN.search(to.url) else None
        for x in [x for x in ctx.pages if x not in old and x is not stay]:
            try:
                x.close()
            except Exception:
                log("[board] a tab could not be closed")


def _press_apply(board: str, via_home: bool, keep_sign_in: bool = False) -> tuple:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        # his sign-in lives in the live browser's own profile, never in a private window
        own = route_home(via_home) and not chrome_is_home() and not any(h in board for h in SIGNED_IN)
        ctx = b.new_context(proxy={"server": HOME_PROXY}) if own else (b.contexts[0] if b.contexts else b.new_context())
        try:
            return press_through(ctx, board, keep_sign_in=keep_sign_in)
        finally:
            if own:
                ctx.close()


def employer_posting(item: dict, press: bool = True) -> tuple:
    """-> (url, how). Our own ATS index first (jobhw.org), then the board's own Apply link, then the web X-ray. ('', why) = none."""
    try:
        r = call("/api/autopilot/worker/resolve", {"worker": NAME, "item": item["id"]}, timeout=60)
        if r.get("url"):
            return r["url"], "our ATS index" if "index" in str(r.get("why") or "index") else str(r["why"])
        why = r.get("why", "")
    except Exception as e:
        why = "index lookup failed (%s)" % type(e).__name__
    if press and is_board(item.get("url", "")):
        u, said = board_exit(item)
        log("[board] %s -> %s" % (item.get("url", "")[:90], u or said))
        if u:
            return u, said
        why = "; ".join(x for x in (why, said) if x)
    u = xray(item.get("title", ""), item.get("company", ""))
    return (u, "web X-ray search") if u else ("", why or "not found")


def _adblock():
    """flows/adblock.py is the ONE home for the ad list; None if it cannot be imported."""
    try:
        d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "flows")
        if d not in sys.path:
            sys.path.append(d)
        import adblock
        return adblock
    except Exception as e:
        log("[warn] adblock unavailable: %s: %s" % (type(e).__name__, str(e)[:100]))
        return None


# ---------------------------------------------------------------------------- THE HOME BRIDGE
# (2026-12-12, his idea) A site that refuses the twin's DATACENTER address (CloudFront "Request
# blocked", Cloudflare) serves his own browser at home. JHW_HOME_PROXY is the HTTP proxy of the
# Tailscale node beside this worker, whose traffic leaves through HIS PC (the exit node). It is
# MEASURED, never assumed: an IP echo fetched directly and through the bridge must DIFFER, or the
# bridge is not carrying traffic home (a userspace node can silently ignore its exit node).
HOME_PROXY = "" if SLOT else os.getenv("JHW_HOME_PROXY", "")   # a slot starts without it; member() switches it on
SLOT_HOME_PROXY = os.getenv("JHW_SLOT_HOME_PROXY", "") if SLOT else ""
_MAY = {"home": False, "mail": False, "people": False}         # what the website allows THIS slot's user (members.py), asked again before every job


def member(k: dict) -> None:
    """A slot works for a named member: his home address (28 Dec 2026, his order) and letters from the member's own mailbox. Anybody else: neither."""
    global HOME_PROXY
    _MAY.update({x: bool((k or {}).get(x)) and bool((k or {}).get("owner")) for x in _MAY})
    want = SLOT_HOME_PROXY if _MAY["home"] else ""
    if want != HOME_PROXY:
        HOME_PROXY = want
        _HOME.update(ts=0.0, state={})
        log("[i] home address: %s" % ("allowed for this user" if want else "off"))


HOME_CHECK_S = int(os.getenv("JHW_HOME_CHECK_S", "300"))
IP_ECHO = os.getenv("JHW_IP_ECHO", "https://api.ipify.org")
_HOME = {"ts": 0.0, "state": {}}


def _opener(proxy: str = ""):
    if not proxy:
        return urllib.request.build_opener()
    return urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))


def bridge_probe(proxy=None, fetch=None, connect=None) -> dict:
    """THE HOME BRIDGE, STEP BY STEP (2026-12-13: Job Scout said "down" and nothing more, while the Tailscale
    console showed both machines online). Three different faults look identical from one failed fetch:
      1. the worker cannot reach the jhw-tailscale container at all   (container / network / profile)
      2. the proxy answers but nothing comes back through it          (exit node: perseus1 off, not approved)
      3. traffic comes back from the TWIN's own address               (no exit node in use)
    Each step is measured and the first that fails is NAMED with its repair. Never raises."""
    proxy = HOME_PROXY if proxy is None else proxy
    out = {"proxy": proxy or "", "tcp": "", "direct": "", "via": "", "verdict": "", "diagnosis": ""}
    if not proxy:
        out.update(verdict="off", diagnosis="no TS_AUTHKEY in agent/.env - the home bridge is not configured")
        return out
    if connect is not None or fetch is None:
        import socket as _sock
        u = urllib.parse.urlparse(proxy)
        conn = connect or (lambda h, p: _sock.create_connection((h, p), timeout=5).close())
        try:
            conn(u.hostname, u.port or 1055)
            out["tcp"] = "open"
        except Exception as e:
            out["tcp"] = "%s: %s" % (type(e).__name__, str(e)[:80])
            out.update(verdict="down", diagnosis="step 1 failed: the worker cannot open %s:%s (%s) - the jhw-ap-tailscale "
                       "container is not running or not on the worker's network; check the 'home' profile / ap_tailscale_up"
                       % (u.hostname, u.port or 1055, out["tcp"]))
            return out

    def _echo(px):
        req = urllib.request.Request(IP_ECHO, headers={"User-Agent": UA})
        with _opener(px).open(req, timeout=20) as r:
            return r.read(200).decode("ascii", "replace").strip()
    fetch = fetch or _echo
    try:
        out["direct"] = fetch("")
    except Exception as e:
        out["direct"] = "unknown (%s)" % type(e).__name__
    try:
        out["via"] = fetch(proxy)
    except Exception as e:
        out["via"] = "%s: %s" % (type(e).__name__, str(e)[:100])
        out.update(verdict="down", diagnosis="step 2 failed: the proxy answers but nothing comes back through it (%s) - is "
                   "perseus1 on and in Tailscale, is 'Use as exit node' APPROVED for it in the Tailscale admin, and is "
                   "JHW_EXIT_NODE set in agent/.env?" % out["via"])
        return out
    if out["via"] and out["via"] != out["direct"]:
        out.update(verdict="on", diagnosis="traffic for blocked sites leaves through your PC (%s)" % out["via"])
    else:
        out.update(verdict="not_home", diagnosis="step 3: the bridge answers but leaves from the twin's own address (%s) - "
                   "no exit node in use: set JHW_EXIT_NODE=100.101.229.78 (perseus1) in agent/.env and approve it as an "
                   "exit node in the Tailscale admin" % out["via"])
    return out


def _bridge_log(p: dict) -> None:
    """One line per check into logs/tailscale.log - the Job Scout 'Tailscale' button."""
    try:
        os.makedirs(LOGS, exist_ok=True)
        with open(os.path.join(LOGS, "tailscale.log"), "a", encoding="utf-8") as fh:
            fh.write("%s  %-8s tcp=%s direct=%s via=%s | %s\n" % (
                time.strftime("%Y-%m-%d %H:%M:%S"), p.get("verdict"), p.get("tcp") or "-", p.get("direct") or "-",
                p.get("via") or "-", p.get("diagnosis")))
    except OSError:
        pass


def home_due() -> bool:
    """Time to look at the bridge again? "down" after 30 s, not after 5 min (28 Dec 2026: while Tailscale restarted, one failed look stayed red on the page)."""
    return time.time() - _HOME["ts"] >= (HOME_CHECK_S if (_HOME["state"] or {}).get("state") == "on" else min(30, HOME_CHECK_S))


def home_state(force: bool = False, fetch=None) -> dict:
    """{state: on|off|down|not_home, ip, direct, why}. Never raises; cached HOME_CHECK_S.
    `fetch(proxy) -> ip text` is the seam the tests use."""
    if not HOME_PROXY:
        return {"state": "off", "why": "no TS_AUTHKEY in agent/.env - the home bridge is not configured"}
    if not force and _HOME["state"] and not home_due():
        return _HOME["state"]

    p = bridge_probe(HOME_PROXY, fetch=fetch)
    _bridge_log(p)
    st = {"state": p["verdict"], "direct": p["direct"], "why": p["diagnosis"]}
    if p["verdict"] in ("on", "not_home"):
        st["ip"] = p["via"]
    _HOME.update(ts=time.time(), state=st)
    return st


def report_home() -> None:
    if SLOT:
        return
    st = home_state()
    call_quiet("/api/autopilot/worker/home", {"worker": NAME, "home": st})


_SEEN, _TITLE, _GONE = {}, {}, {}      # url -> what the site answered / the job's title / why there is no job


def _gone():
    """flows/gone.py is the ONE home for "there is no job behind this link"."""
    _flows()
    import gone
    return gone


def no_job(url: str, title: str) -> str:
    """'' or why. One quick request before something expensive (tailoring, a form). A fault here never stops a job."""
    if os.getenv("JHW_GONE_LOOK", "1") != "1" or not str(url).startswith("http"):
        return ""
    try:
        G = _gone()
        return G.himalayas(url, title, "")[1] if "himalayas.app/" in url else G.look(url, title)
    except Exception as e:
        log("[warn] is the job still there: %s: %s" % (type(e).__name__, str(e)[:80]))
        return ""


def close_job(item: dict, why: str, job_id: str = "", post=None) -> str:
    """The job does not exist: no form, no model. jobhw.org decides: papers there and it fits = the letters go out, else it is rejected. -> 'letters' / 'rejected'."""
    r = (post or call_quiet)("/api/autopilot/worker/gone", {"worker": NAME, "item": item["id"], "why": why, "job_id": job_id or ""}) or {}
    log("[gone] %s - %s: %s -> %s" % (item.get("title", ""), item.get("company", ""), why, r.get("did") or "not recorded"))
    return str(r.get("did") or "")


def render_posting(url: str, wait_s: int = 20) -> tuple:
    """The real browser (CDP), waiting until the page has actually rendered its text - a fixed 3 s
    after DOMContentLoaded returned 0 characters for Workday, Workable, Ashby and Welcome to the
    Jungle. -> (text, html)."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        ctx = b.contexts[0] if b.contexts else b.new_context()
        ab = _adblock()
        if ab:
            ab.install_sync(ctx)
        pg = ctx.new_page()
        try:
            r = pg.goto(url, timeout=45000, wait_until="domcontentloaded")
            text, t0 = "", time.time()
            while time.time() - t0 < wait_s:
                try:
                    text = re.sub(r"\s+", " ", pg.inner_text("body") or "")
                except Exception:
                    text = ""
                _SEEN[url] = {"status": int(r.status) if r else 0, "final": pg.url}
                if len(text) >= 1200 or BLOCK_RX.search(text) or (len(text) > 60 and time.time() - t0 > 2 and _gone().verdict(_SEEN[url]["status"], pg.url, text, _TITLE.get(url, ""))):
                    break           # a WAF page, or one that says there is no job, never grows into a posting - 20 s of waiting for nothing
                pg.wait_for_timeout(1500)
            return text, pg.content()
        finally:
            pg.close()


def ask_baseline_once(item: dict, say=None) -> bool:
    """A NEW SEARCH ASKS FOR ITS BASELINE (2026-12-13, his order): once per campaign, on Telegram. The bot
    routes the next resume / cover letter files he sends to that search (OUT/baseline_ask.json)."""
    cid = str(item.get("campaign") or "")
    if not cid or SLOT:
        return False                             # a pool user uploads on their own Job Scout page
    path = os.path.join(OUT, "baseline_ask.json")
    try:
        st = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    if cid in (st.get("asked") or []):
        return False
    st.setdefault("asked", []).append(cid)
    st.update(open=cid, ts=int(time.time()))
    try:
        with open(path + ".part", "w", encoding="utf-8") as fh:
            json.dump(st, fh)
        os.replace(path + ".part", path)
    except OSError:
        return False
    (say or tell)("NEW SEARCH - which baseline resume and cover letter should it use?\n"
                  "Send me the two files here (PDF or DOCX; a file with 'cover', 'letter' or 'Anschreiben' in its name "
                  "is the cover letter), or upload them on Job Scout under this search. Every resume and cover letter "
                  "of this search is then tailored FROM them. Until they arrive I use your profile.")
    return True


_ROUTE = {"mode": "auto"}      # auto | home | server - his switch on Job Scout, carried by every claimed job


CHROME_PROXY_FILE = os.path.join(OUT, "route", "chrome_proxy")   # read by run-chrome.sh at every launch


def chrome_proxy_wanted() -> str:
    """'home' = EVERY page in the live browser leaves through his PC, the tabs he opens in noVNC too
    (2026-12-13: he set 'home for every site', opened whatismyip in noVNC and saw the twin's address -
    only the engine's own job windows were proxied). auto/server = Chrome goes out directly."""
    return HOME_PROXY if (_ROUTE.get("mode") == "home" and HOME_PROXY) else ""


def chrome_is_home() -> bool:
    """Is the live Chrome ITSELF started behind the home bridge? Read from the file it was started with."""
    try:
        return bool(HOME_PROXY) and open(CHROME_PROXY_FILE, encoding="utf-8").read().strip() == HOME_PROXY
    except OSError:
        return False


TRACE = "https://www.cloudflare.com/cdn-cgi/trace"            # "loc=DE": the country a site sees for this address
CLOCK = {"DE": "Europe/Berlin", "IL": "Asia/Jerusalem"}        # the two places he works from; elsewhere Chrome keeps its clock
_COUNTRY = {}
_BOOT = {"id": ""}


def country(via_home: bool, fetch=None) -> str:
    """'DE' or '' when it cannot be measured. Cached 30 min per way out."""
    hit = _COUNTRY.get(bool(via_home))
    if hit and time.time() - hit[1] < 1800:
        return hit[0]
    try:
        if fetch is None:
            if os.getenv("JHW_EGRESS_LOOKUP", "1") != "1":
                return ""
            with _opener(HOME_PROXY if via_home else "").open(urllib.request.Request(TRACE, headers={"User-Agent": UA}), timeout=15) as r:
                text = r.read(2000).decode("ascii", "replace")
        else:
            text = fetch(via_home)
        m = re.search(r"(?m)^loc=([A-Z]{2})\s*$", text)
    except Exception as e:
        log("[warn] the country of our address could not be measured: %s" % type(e).__name__)
        return ""
    if not m:
        return ""
    _COUNTRY[bool(via_home)] = (m.group(1), time.time())
    return m.group(1)


def _keep():
    _flows()
    import canary
    import session_keep
    return canary, session_keep


def live_files(cc=None) -> dict:
    """What run-chrome.sh reads besides the proxy, while the kept sessions are on: the profile folder and the clock. The profile
    that exists today belongs to the country it is first used in; in another country Chrome gets a folder of its own."""
    CAN, SK = _keep()
    if not CAN.on(OUT):
        return {"chrome_profile": "", "chrome_tz": ""}
    cc = country(bool(chrome_proxy_wanted())) if cc is None else cc
    p = os.path.join(OUT, "browser_profiles", "live.json")
    home = SK._read(p).get("country") or ""
    if not cc:
        return {}                                              # not measured: nothing is changed on a guess
    if not home:
        os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
        SK._write(p, {"country": cc})
        home = cc
    return {"chrome_profile": "" if cc == home else "country-" + cc.lower(), "chrome_tz": CLOCK.get(cc, "")}


def keep_start(via_home: bool) -> tuple:
    """-> (arm, folder). Before a job: which session folder it uses, and after a restart of Chrome the dropped cookies go back."""
    try:
        CAN, SK = _keep()
        if not CAN.on(OUT):
            return "baseline", ""
        boot, chrome = "", ""
        try:
            with urllib.request.urlopen(CDP + "/json/version", timeout=5) as r:
                v = json.loads(r.read().decode("utf-8", "replace"))
            boot, chrome = str(v.get("webSocketDebuggerUrl") or ""), str(v.get("Browser") or "")
        except Exception as e:
            log("[warn] Chrome's version not read: %s" % type(e).__name__)
        d, why = SK.profile(OUT, SLOT or "main", country(via_home), chrome)
        if not d:
            log("[session] not kept for this job: %s" % why)
            return "baseline", ""
        if (not via_home or chrome_is_home()) and boot != _BOOT["id"]:
            _BOOT["id"] = boot
            log("[session] %s restarted: %d session cookie(s) put back" % (chrome or "Chrome", SK.restore_live(CDP, d)))
        return "canary", d
    except Exception as e:
        log("[warn] sessions: %s: %s" % (type(e).__name__, str(e)[:100]))
        return "baseline", ""


def apply_chrome_route(close=None) -> str:
    """Write what Chrome must use; when it CHANGED, close Chrome over CDP - supervisord starts it again
    and run-chrome.sh reads the file. Called only between jobs, never inside one. -> what was done."""
    want, changed = chrome_proxy_wanted(), []
    try:
        extra = live_files()
    except Exception as e:
        log("[warn] sessions: %s: %s" % (type(e).__name__, str(e)[:100]))
        extra = {}
    for name, val in [(os.path.basename(CHROME_PROXY_FILE), want)] + sorted(extra.items()):
        path = os.path.join(os.path.dirname(CHROME_PROXY_FILE), name)
        try:
            with open(path, encoding="utf-8") as fh:
                have = fh.read().strip()
        except OSError:
            have = ""
        if val == have:
            continue
        changed.append(name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "w", encoding="utf-8") as fh:
            fh.write(val)
        os.replace(path + ".part", path)
    if not changed:
        return "unchanged"
    try:
        (close or _close_chrome)()
    except Exception as e:
        log("[warn] could not restart the live browser for the new route: %s: %s" % (type(e).__name__, str(e)[:100]))
        return "written, restart failed"
    log("[i] live browser restarted: %s" % ("another session folder or clock" if os.path.basename(CHROME_PROXY_FILE) not in changed else "EVERY tab now leaves through your home IP (Tailscale)" if want
                                           else "it goes out from the server's address again"))
    return "restarted"


def _close_chrome(wait_s=60):
    """Browser.close over CDP, then wait until CDP answers again (supervisord relaunches Chrome)."""
    import urllib.request
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        try:
            b.new_browser_cdp_session().send("Browser.close")
        except Exception:
            pass                                 # the socket drops as Chrome exits - that is the success
    t0 = time.time()
    time.sleep(3)
    while time.time() - t0 < wait_s:
        try:
            urllib.request.urlopen(CDP + "/json/version", timeout=5).read()
            return
        except Exception:
            time.sleep(2)
    raise TimeoutError("Chrome did not come back within %ds" % wait_s)


def route_home(blocked: bool) -> bool:
    """Does this request leave through his PC? 'home' always, 'server' never, 'auto' only for a refusal."""
    m = _ROUTE.get("mode") or "auto"
    if not HOME_PROXY or m == "server":
        return False
    return m == "home" or bool(blocked)


def fetch_jd(url: str, opener=None) -> str:
    """The posting's text (never raises; '' when nothing could be read). Plain HTTP first, then the
    real browser. Also records the ATS link a job BOARD page points at, in _APPLY_TARGET[url]."""
    text, raw, how = "", "", []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
        with (opener or urllib.request.urlopen)(req, timeout=30) as r:
            raw = r.read(3_000_000).decode("utf-8", "replace")
            text = own_data(raw) or page_text(raw)
        how.append("http %d chars" % len(text))
        _SEEN[url] = {"status": 200, "final": url}
    except Exception as e:
        code = e.code if isinstance(e, urllib.error.HTTPError) else 0
        how.append("http failed (%s%s)" % (type(e).__name__, " %d" % code if code else ""))
        _SEEN[url] = {"status": code, "final": url}      # the 404 was thrown away here (27 Dec 2026, Delinea)
    host = urllib.parse.urlparse(url).netloc.lower()
    board = any(b in host for b in BOARD_HOSTS)
    target = ats_link_in(raw, url)
    waf = bool(BLOCK_RX.search(raw or ""))
    if waf:
        how.append("http body is a WAF block page - browser render skipped (same address, same answer)")
    if not waf and not own_data(raw) and (len(text) < 1200 or (board and not target)):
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
    if route_home(bool(BLOCK_RX.search(text or "") or BLOCK_RX.search(raw or ""))) and home_state().get("state") == "on":
        # THE SITE REFUSED THE TWIN: read it again through his PC
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
            with _opener(HOME_PROXY).open(req, timeout=30) as r:
                raw_h = r.read(3_000_000).decode("utf-8", "replace")
            if not BLOCK_RX.search(raw_h):
                text_h = own_data(raw_h) or page_text(raw_h)
                # THE LONGER TEXT STAYS (1 Jan 2027): this reader does not run JavaScript. It put the empty shell of a page over the full text our own browser had read.
                if len(text_h) >= len(text) or BLOCK_RX.search(text or "") or BLOCK_RX.search(raw or ""):
                    text = text_h
                raw = raw_h
                target = target or ats_link_in(raw_h, url)
                if target:
                    _APPLY_TARGET[url] = target
                _VIA_HOME[url] = True
                how.append("home bridge %d chars, kept %d" % (len(text_h), len(text)))
            else:
                how.append("home bridge: refused there too")
        except Exception as e:
            how.append("home bridge failed (%s)" % type(e).__name__)
    if not _VIA_HOME.get(url) and (BLOCK_RX.search(text or "") or BLOCK_RX.search(raw or "")):
        _BLOCKED[url] = urllib.parse.urlparse(url).netloc
    _GONE.pop(url, None)
    G, title = _gone(), _TITLE.get(url, "")
    if "himalayas.app/" in url and len(text) < 1200 and os.getenv("JHW_GONE_LOOK", "1") == "1":       # it refuses this server's reader, not its own public search
        t3, no = G.himalayas(url, title, "")
        text, how = t3 or text, how + ["its own search: %s" % (no or "%d chars" % len(t3))]
    else:
        seen = _SEEN.get(url) or {}
        no = "" if _BLOCKED.get(url) else G.verdict(int(seen.get("status") or 0), seen.get("final") or url, text, title)
    if no:
        _GONE[url] = no
    if len(text) < 400:
        how.append("the page says: %r" % text[:160])
    log("[fetch]", url[:110], "->", ", ".join(how), "| apply target:", target or "this page")
    return text[:20000]


def _region(now: dict, before) -> str:
    """TODAY'S ANSWER, not last week's: a job once called American kept its US phone number for good."""
    return str((before if now.get("region") is None else now.get("region")) or "")


def fresh_documents(item: dict, files: list) -> dict:
    """NOTHING OLD IS UPLOADED (2026-12-25: a CV headed "AWS Certified Cloud Practitioner" went into Planet's form, from a card nobody had
    redone). jobhw.org reads both PDFs and redoes them if needed. -> {'ok', 'files', 'region', 'why'}."""
    try:
        got = call("/api/autopilot/worker/fresh-docs", {"worker": NAME, "item": item["id"]}, timeout=900)
    except urllib.error.HTTPError as e:
        if e.code == 404:                          # an older website, for the minutes between the two halves of a release
            return {"ok": True, "files": files, "region": None, "why": "the website cannot check documents yet"}
        return {"ok": False, "files": [], "region": "", "why": "the documents could not be checked (HTTP %d)" % e.code}
    except Exception as e:
        return {"ok": False, "files": [], "region": "", "why": "the documents could not be checked (%s)" % type(e).__name__}
    if not isinstance(got, dict) or "ok" not in got:
        return {"ok": True, "files": files, "region": "", "why": ""}
    if got["ok"] and got.get("why") and got.get("files"):
        report(item["id"], "working", "tailoring", line="the documents were old and are redone: %s" % str(got["why"])[:200])
    return dict(got, files=list(got.get("files") or []) or (files if got["ok"] else []))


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
    # ONE FILE WITH BOTH, for forms with one upload box. Without it the CV goes in alone, as before.
    one = os.path.join(OUT, "application.pdf")
    for old in (one, one + ".of"):
        if os.path.exists(old):
            os.remove(old)
    try:
        data = call("/api/autopilot/worker/artifact/%s/application.pdf" % item["id"], raw=True, opener=opener)
        if bytes(data or b"")[:5] == b"%PDF-":
            _flows()
            import onefile as ONE
            with open(one, "wb") as fh:
                fh.write(data)
            with open(one + ".of", "w", encoding="utf-8") as fh:
                fh.write(ONE.mark(os.path.join(OUT, "resume.pdf"), os.path.join(OUT, "cover_letter.pdf")))
    except Exception as e:
        log("[warn] letter and CV as one file: %s: %s" % (type(e).__name__, str(e)[:100]))
    with open(os.path.join(OUT, ".tailored_for"), "w", encoding="utf-8") as fh:
        fh.write(hashlib.sha1(item["url"].encode()).hexdigest()[:16])
    return True


def verdict_of(output: str) -> tuple:
    """The engine's own words -> (state, why). ONLY the site's confirmation counts as applied."""
    o = output or ""
    if "Application SUBMITTED" in o or "APPLICATION SUBMITTED" in o:
        return "applied", "the site confirmed the submission"
    if "NOT ELIGIBLE:" in o:
        line = next((l for l in o.splitlines() if "NOT ELIGIBLE:" in l), "")
        return "not_eligible", "Not eligible: " + line.split("NOT ELIGIBLE:", 1)[1].strip()[:200]
    if "Submit stays locked until the human check is ticked" in o:
        return "captcha", "Waiting for your tick: the form is filled in, Submit opens when the site's human check is ticked - press Start to resume it"
    if "GAVE UP:" in o:
        line = next((l for l in reversed(o.splitlines()) if "GAVE UP:" in l), "")
        return "stuck", "Could not be operated: " + line.split("GAVE UP:", 1)[1].strip()[:200]
    if "Filled to Review" in o or "stage=review" in o:
        return "needs_human", "filled to the Review page; the site did not confirm a submission"
    tail = " | ".join(l.strip() for l in o.strip().splitlines()[-3:])[:300]
    return "failed_attempt", tail or "the engine produced no output"


_INTERESTING = re.compile(r"^\s*(\[(i|OK|ok|warn|WARN|ERR|ACTION|ask_human[^\]]*)\]|PROGRESS|==)")

# WHAT COUNTS AS PROGRESS (2026-12-11). The engine spent 17 minutes on Jobicy - a sign-up form, a
# CAPTCHA, then searching the site for "Solutions Architect" - and every line it printed reset the
# silence watchdog. Output is not progress. A field filled, a page advanced, a file attached is.
PROGRESS = re.compile(r"-> ok\b|\[quick\] '|--- new page|\[ladder\] '|attached |uploaded|\[OK\]|SUBMITTED|navigated to", re.I)
NO_PROGRESS_S = int(os.getenv("AUTOPILOT_NO_PROGRESS_S", "240"))
# A HUMAN CHECK (Cloudflare's tick box, a CAPTCHA) is ticked by HIM, never by code (2026-12-11, his ask:
# "at night we need not skip but a solve mechanism"). The run does not stop for it: one Telegram line
# with the live-browser link, the engine HOLDS the page for CHECK_WAIT_S, and if nobody ticked it the
# job is PARKED On hold ("waiting for your tick") - the next Start resumes it - and the run moves on.
# Only the engine's own ask/blocked lines count: "protected by reCAPTCHA" in a footer is not a wall.
CAPTCHA = re.compile(r"(\bask\b|ask_human|BLOCKED|blocked|disabled).*(captcha|human check|human verification|turnstile|are you a robot)"
                     r"|(captcha|human check|turnstile).*(cannot solve|can't solve|not solv|blocked|disabled)", re.I)
# Things a model must NEVER see or keep in a log: what was typed into a password box.
_PW = re.compile(r"((?:pass(?:word|wort|e)?|mot de passe|kennwort|contrase\w+|pin|secret)[^'\n]{0,40}'\s*=\s*')[^']*(')", re.I)
CHECK_WAIT_S = int(os.getenv("AUTOPILOT_CHECK_WAIT_S", "300"))
# NOBODY THERE = DO NOT WAIT (2026-12-23). MEASURED that day: 53 of 91 apply minutes went by holding seven captcha pages
# for a tap nobody was there to give. If he wrote to the bot in the last 15 minutes the page is held as before; if not,
# it is saved and parked after a short look, the next job starts, and ONE message lists what waits. He answers 'ticks'
# and they open one after another. Ticking stays his: no solver, no bypass.
CHECK_AWAY_S = int(os.getenv("AUTOPILOT_CHECK_AWAY_S", "25"))
HERE_S = int(os.getenv("AUTOPILOT_HERE_S", "900"))
HERE_FILE = os.path.join(OUT, ".he_is_here")           # touched by jhw_bot on every message from him
TICKS_FILE = os.path.join(OUT, "ticks.json")
DIGEST_S = int(os.getenv("AUTOPILOT_TICK_DIGEST_S", "10800"))
LIVE_URL = os.getenv("JHW_LIVE_URL", "https://jobhw.org/novnc/live")
CONTROL = os.path.join(OUT, "autopilot.control")      # written by jhw_bot when he types next / stop
BEAT_S = int(os.getenv("AUTOPILOT_BEAT_S", "20"))     # how often the page hears from it, and it from the page
CURRENT = os.path.join(OUT, "autopilot.current.json")  # what is being applied to NOW - jhw_bot reads it


def he_is_here(now=None) -> bool:
    try:
        return (now or time.time()) - os.path.getmtime(HERE_FILE) < HERE_S
    except OSError:
        return False


def check_wait() -> int:
    """How long a human check is held right now."""
    return CHECK_WAIT_S if he_is_here() else CHECK_AWAY_S


SESSION_HOLD_S = 240


def hold_s(item: dict) -> int:
    """How long THIS job's human check is held: in a tick session he said he is there."""
    return SESSION_HOLD_S if (item or {}).get("session") else check_wait()


def tick_digest(item: dict, now=None, send=None) -> int:
    """A parked captcha joins the list; ONE message per DIGEST_S names them all. -> how many wait. Never raises."""
    now = now or time.time()
    try:
        try:
            with open(TICKS_FILE, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            d = {}
        waiting = {k: v for k, v in (d.get("waiting") or {}).items() if now - float(v.get("ts") or 0) < 14 * 86400}
        waiting[item["id"]] = {"t": "%s - %s" % (item.get("title", ""), item.get("company", "")), "ts": now}
        told = float(d.get("told") or 0)
        if now - told >= DIGEST_S:
            told = now
            names = [v["t"] for v in waiting.values()]
            (send or tell)("%d application%s filled in and wait%s only for your captcha tick:\n%s%s\n\nReply 'ticks' when you have a minute: "
                           "I open them one after another in the live browser." % (
                               len(names), "" if len(names) == 1 else "s", "s" if len(names) == 1 else "",
                               "\n".join("- " + n for n in names[-8:]), "\n(+%d more)" % (len(names) - 8) if len(names) > 8 else ""))
        tmp = TICKS_FILE + ".part"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"waiting": waiting, "told": told}, fh)
        os.replace(tmp, TICKS_FILE)
        return len(waiting)
    except Exception as e:
        log("[warn] tick list: %s: %s" % (type(e).__name__, str(e)[:80]))
        return 0


def tick_done(item_id: str) -> None:
    """The job left the captcha queue (applied, given up): off the list."""
    try:
        with open(TICKS_FILE, encoding="utf-8") as fh:
            d = json.load(fh)
        if (d.get("waiting") or {}).pop(item_id, None):
            with open(TICKS_FILE + ".part", "w", encoding="utf-8") as fh:
                json.dump(d, fh)
            os.replace(TICKS_FILE + ".part", TICKS_FILE)
    except (OSError, ValueError):
        pass


def publish_current(item: dict, lines: list) -> None:
    """The job on screen and its last engine lines, so jhw_bot can answer his questions about it and
    route his instructions to it. Best-effort; never raises (a bookkeeping write never stops a run)."""
    try:
        tmp = CURRENT + ".part"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"ts": time.time(), "item": item.get("id", ""), "title": item.get("title", ""), "company": item.get("company", ""),
                       "url": item.get("url", ""), "lines": [redact(x)[:300] for x in lines[-40:]]}, fh)
        os.replace(tmp, CURRENT)
    except Exception as e:
        log("[warn] publish_current:", type(e).__name__)


def clear_current() -> None:
    try:
        os.remove(CURRENT)
    except OSError:
        pass


def redact(text: str) -> str:
    """Every value typed into a password-like field becomes ***, in every line we stream or store."""
    return _PW.sub(r"\1***\2", text or "")


def control() -> str:
    """'skip' / 'pause' when he typed it in Telegram in the last 15 minutes, else ''. Read, then removed."""
    try:
        with open(CONTROL, encoding="utf-8") as fh:
            d = json.load(fh)
        os.remove(CONTROL)
    except (OSError, ValueError):
        return ""
    return d.get("action", "") if time.time() - float(d.get("ts", 0)) < 900 else ""


def _kill(p) -> None:
    """The engine AND everything it started (node, playwright drivers) - a bare kill left children."""
    import signal
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except Exception:
        try:
            p.kill()
        except Exception:
            pass


def apply(item: dict) -> tuple:
    """The engine, under a WATCHDOG. Its output is streamed to the website's log as it happens
    (the CLI window on Job Scout). It is stopped - the whole process group - when:
      * he presses Pause or Skip on the page, or types next/skip/stop in Telegram   -> paused / skipped
      * the site wants a human check (CAPTCHA)                                      -> captcha
      * NO_PROGRESS_S without a field filled or a page advanced                     -> stuck
      * STALL_S of total silence, or the APPLY_TIMEOUT_S wall                       -> failed_attempt"""
    _RUN_T0[str(item.get("id") or "")] = time.time()
    env = dict(os.environ, JHW_AUTOPILOT="1", JHW_ENGINE_RUN="1", JHW_ATTEMPT_ID="%s-%d" % (item.get("id") or "", int(time.time())),
               JHW_JOB_NAME=("%s at %s" % (item.get("title", ""), item.get("company", "")))[:160], JHW_ASK_TIMEOUT=os.getenv("JHW_ASK_TIMEOUT", "90"),
               JHW_JOB_TITLE=str(item.get("title") or "")[:160],   # flows/tabs.py: never into another job of the same company
               JHW_SUBMIT_WAIT_S=str(hold_s(item)),                # a captcha after Submit is held as long as he is here
               JHW_ITEM_ID=str(item.get("id") or ""),              # the engine saves its own page under this job (snapshot.take_live)
               JHW_JOB_REGION=str(item.get("region") or ""),       # "US" -> his US company's contact details
               # "authorised to work in the country of this job?" needs the country (known.py)
               JHW_JOB_LOCATION=("%s %s %s" % (item.get("location") or "", item.get("title") or "",
                                               re.sub(r"[-_/]", " ", urllib.parse.urlparse(item.get("url") or "").path)))[:300],
               # a site that only answers through his PC: the engine opens its OWN browser context behind the bridge
               # - unless the whole live Chrome already leaves through his PC: then the job runs in ITS window, which stays
               # open for him; a private window closes with the engine (Playwright: disposeOnDetach)
               JHW_BROWSER_PROXY=HOME_PROXY if route_home(bool(item.get("via_home"))) and not chrome_is_home() else "",
               # CONTINUATION: carry on on the open form instead of reloading it
               JHW_RESUME_TAB="1" if item.get("resume_tab") else "",
               # PHASE 3: the fix plan for this round (flows/fixplan.py) - seeded into the ladder's table
               JHW_FILL_PLAN=str(item.get("fill_plan") or ""),
               JHW_ELECTRONIC_EMAIL="", PYTHONUNBUFFERED="1")   # the website records the application
    arm, keep = keep_start(route_home(bool(item.get("via_home"))))
    env["JHW_KEEP_DIR"] = keep if env["JHW_BROWSER_PROXY"] else ""       # a private window saves itself; the live one is saved below
    if item.get("autosubmit") == "0":
        env["JHW_AUTOSUBMIT"] = "0"           # FINISH-IT-YOURSELF: fill everything, NEVER press Submit
    lines, last, prog = [], [time.time()], [time.time()]
    host = urllib.parse.urlparse(item["url"]).netloc or item["url"][:60]
    p = subprocess.Popen([sys.executable, AGENT, "apply", item["url"]], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env,
                         start_new_session=True)
    flags = {}

    def reader():
        for ln in p.stdout:
            ln = redact(ln.rstrip("\n"))
            lines.append(ln)
            last[0] = time.time()
            if PROGRESS.search(ln):
                prog[0] = last[0]
                if flags.pop("captcha_at", None):       # he ticked it: the form moved on
                    flags["tick_s"] = round(last[0] - flags.get("check_t", last[0]))
            if CAPTCHA.search(ln):
                flags.setdefault("captcha_at", last[0])
                flags.setdefault("check_t", last[0])
            b = board_redirect(ln, item["url"])
            if b:
                flags.setdefault("board", b)
    threading.Thread(target=reader, daemon=True).start()
    t0, sent, beat, out_state, why_killed = time.time(), 0, time.time(), "", ""
    while p.poll() is None:
        time.sleep(2)
        now = time.time()
        publish_current(item, lines)
        try:   # the in-site Electronic chat: the same questions Telegram gets, for users without Telegram
            _fd = os.path.join(os.path.dirname(os.path.abspath(__file__)), "flows")
            if _fd not in sys.path:
                sys.path.append(_fd)
            import web_ask   # agent/flows/web_ask.py - flows/ is shipped AND mounted into every worker
            web_ask.pump(call, item.get("id", ""), job="%s at %s" % (item.get("title", ""), item.get("company", "")), log=log)
        except Exception as e:
            log("[warn] web_ask: %s: %s" % (type(e).__name__, e))
        c = control()
        if c in ("skip", "pause"):
            out_state, why_killed = ("skipped", "Skipped by you (Telegram)") if c == "skip" else ("paused", "Paused by you (Telegram)")
        elif flags.get("board"):
            out_state, why_killed = "board_only", ("Skipped: %s sends applicants to %s to sign in - Electronic never signs "
                                                   "in to a job board" % (host, flags["board"]))
        elif flags.get("captcha_at"):
            if not flags.get("told") and (item.get("session") or he_is_here()):
                flags["told"] = True
                tell("TICK NEEDED: %s - %s\n%s shows a human check. Tick it in the live browser:\n%s\n"
                     "I hold the page for %d min, then park this job and go on with the next one."
                     % (item.get("title", ""), item.get("company", ""), host, LIVE_URL, hold_s(item) // 60))
            if now - max(flags["captcha_at"], prog[0]) > hold_s(item):
                out_state, why_killed = "captcha", "Waiting for your tick: %s shows a human check - press Start to resume it" % host
        elif now - prog[0] > NO_PROGRESS_S:
            out_state, why_killed = "stuck", "Stuck: no progress for %d min on %s - moved on" % (NO_PROGRESS_S // 60, host)
        elif now - last[0] > STALL_S:
            out_state, why_killed = "failed_attempt", "STALLED: no output for %ds (last: %s)" % (STALL_S, (lines[-1] if lines else "-")[:140])
        elif now - t0 > APPLY_TIMEOUT_S:
            out_state, why_killed = "failed_attempt", "ran past the %ds wall" % APPLY_TIMEOUT_S
        if not why_killed and now - beat >= BEAT_S:   # stream + keep the lease alive + "keep going?"
            new = [ln for ln in lines[sent:] if ln.strip()][-12:]
            sent, beat = len(lines), now
            r = report(item["id"], "working", "applying",
                       line=("engine:\n  " + "\n  ".join(x.strip()[:200] for x in new)) if new
                       else "engine: no output for %ds (it is killed at %ds of silence)" % (int(now - last[0]), STALL_S))
            if r and (r.get("go") is False or r.get("ok") is False):
                stop = r.get("stop") or "lease"
                out_state, why_killed = ("skipped", "Skipped by you") if stop == "skipped" else \
                    ("paused", "Paused by you") if stop == "paused" else ("lost", "the item is no longer ours (%s)" % r.get("why", stop))
        if why_killed:
            _kill(p)
            break
    try:
        p.wait(timeout=30)
    except Exception:
        pass
    clear_current()
    close_asks(item.get("id") or "")
    out = "\n".join(lines)
    try:
        with open(os.path.join(OUT, "autopilot-%s.log" % item["id"]), "a", encoding="utf-8") as fh:
            fh.write(out + "\n")
    except OSError:
        pass
    _append("engine.log", "\n===== %s  %s - %s\n===== %s\n%s\n===== exit %s%s\n" % (
        time.strftime("%Y-%m-%d %H:%M:%S"), item.get("title", ""), item.get("company", ""), item["url"],
        out, p.returncode, ("  STOPPED: " + why_killed) if why_killed else ""))
    res = (out_state, why_killed) if why_killed else verdict_of(out)
    if res[0] not in ("applied", "skipped", "paused", "lost") and INFRA.search(out):
        res = ("infra", "our side, not the job: %s" % INFRA.search(out).group(0)[:80])
    try:
        CAN, SK = _keep()
        if keep and not env["JHW_KEEP_DIR"] and res[0] != "infra":
            SK.save_live(CDP, keep)
        CAN.record(item, res[0], res[1], out, time.time() - t0, arm, OUT, tick_s=flags.get("tick_s"), check="check_t" in flags,
                   route="home" if route_home(bool(item.get("via_home"))) else "server")
    except Exception as e:
        log("[warn] run not measured: %s: %s" % (type(e).__name__, str(e)[:100]))
    try:
        _flows()
        import failures as FAIL
        FAIL.add(item, res[0], res[1], redact(out), OUT, LOGS, since=t0)
        if res[0] not in ("applied", "skipped", "paused", "lost"):
            import episodes as EP
            ep = EP.build(item, res[0], res[1], redact(out), FAIL.form_of(str(item.get("id") or ""), OUT, t0))
            EP.write(ep, OUT)
            _KIND[str(item.get("id") or "")] = ep["kind"]
    except Exception as e:
        log("[warn] failed-forms file: %s" % type(e).__name__)
    _improve(item, "run", state=res[0], why=res[1], tools=_tally(out), **{"continue": bool(item.get("resume_tab"))})
    return res


def _improve(item, step, **kw):
    """One row in the self-improvement ledger (flows/improve.py). Never raises."""
    try:
        _flows()
        import improve as IMP
        IMP.record(item, step, OUT, **kw)
    except Exception as e:
        print("[warn] improve ledger: %s" % type(e).__name__, flush=True)


def _tally(text):
    try:
        _flows()
        import improve as IMP
        return IMP.tally(text)
    except Exception:
        return {}


def browser_alive(opener=None) -> bool:
    try:
        with (opener or urllib.request.urlopen)(CDP + "/json/version", timeout=10) as r:
            return b"Browser" in r.read()
    except Exception:
        return False


# OUR SIDE, NOT THE JOB'S (2026-12-24): 48 of 222 messages in one day were "ERR_TUNNEL_CONNECTION_FAILED". His PC was off, so
# the home bridge was dead, and four jobs were burnt against it all night, two messages each time.
INFRA = re.compile(r"net::ERR_(?:TUNNEL_CONNECTION_FAILED|PROXY_CONNECTION_FAILED|INTERNET_DISCONNECTED|NAME_NOT_RESOLVED|NETWORK_CHANGED)|chrome-error://\w+"
                   r"|connect_over_cdp[^\n]{0,80}(?:Timeout|ECONNREFUSED)|BROWSER_DOWN|Executable doesn't exist")
_INFRA_N = {}                   # item id -> how often it met our own fault in a row
INFRA_MAX = 3
_PF = {"why": "", "since": 0.0, "told": False, "n": 0}
PF_TELL_S = int(os.getenv("AUTOPILOT_PREFLIGHT_TELL_S", "600"))


def preflight(now=None, browser=None, home=None, reset=None) -> str:
    """Before every claim: '' when a job can be opened, else the reason. Chrome is restarted when it does not answer; the
    home bridge is measured (two addresses, not a setting) whenever every site has to leave through his PC."""
    now = now or time.time()
    why = ""
    if not (browser or browser_alive)():
        (reset or reset_browser)()
        if not (browser or browser_alive)():
            why = "the browser does not answer"
    if not why and _ROUTE.get("mode") == "home" and HOME_PROXY:
        st = home() if home else home_state(force=bool(_PF["why"]))
        if st.get("state") != "on":
            why = "your PC (home connection) is not reachable"
    if why:
        if _PF["why"] != why:
            log("[preflight] waiting: %s" % why)
            _PF.update(why=why, since=now, told=False, n=0)
        _PF["n"] += 1
        if not _PF["told"] and now - _PF["since"] >= PF_TELL_S:
            _PF["told"] = True
            tell("I am waiting: %s. No job is lost; I go on by myself when it is back.%s" % (
                why, " Switch the PC on, or set the route on Job Scout to 'server'." if "PC" in why else ""))
    elif _PF["why"]:
        log("[preflight] back after %d min: %s" % ((now - _PF["since"]) // 60, _PF["why"]))
        if _PF["told"]:
            tell("Back to work after %d min." % ((now - _PF["since"]) // 60))
        _PF.update(why="", since=0.0, told=False, n=0)
    return why


def preflight_wait() -> int:
    """30 s, 60 s, then every minute for the browser (he may be waiting for his job to open), every 5 min for his PC."""
    return min(300 if "PC" in _PF["why"] else 60, 30 * 2 ** max(0, min(_PF["n"], 6) - 1))


HOLD = os.path.join(OUT, "release_running")
HOLD_S = 15 * 60          # the host renews it every minute while the release holds this server's lock


def release_running(now=None) -> bool:
    """NO JOB IS OPENED INTO A REBOOT (2026-12-25). The release writes this file; an old one means nobody renews it."""
    try:
        return (now or time.time()) - os.path.getmtime(HOLD) < HOLD_S
    except OSError:
        return False


_SCREEN = {"t": 0.0}


def say_on_screen(text: str, connect=None, now=None) -> bool:
    """AN EMPTY WHITE PAGE EXPLAINS NOTHING: the empty tab says why it is empty. Only a tab that shows about:blank is
    written to, once a minute at most. Never raises."""
    now = now or time.time()
    if now - _SCREEN["t"] < 60:
        return False
    _SCREEN["t"] = now
    js = ("(t) => { document.title = 'Electronic'; document.body.style.cssText = 'font:20px system-ui;margin:15vh auto;max-width:34em;"
          "color:#222'; document.body.textContent = t; }")
    try:
        def write(b):
            pages = [p for c in b.contexts for p in c.pages]
            if len(pages) == 1 and pages[0].url == "about:blank":
                pages[0].evaluate(js, text)
                return True
            return False
        if connect:
            return write(connect(CDP))
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            return write(pw.chromium.connect_over_cdp(CDP, timeout=8000))
    except Exception as e:
        log("[i] screen note:", type(e).__name__)
        return False


def close_asks(item_id: str) -> int:
    """The engine of this job has ended: its open questions end with it, so none is shown over the next job."""
    n = 0
    try:
        for f in os.listdir(ASK_DIR):
            if not f.endswith(".json") or f.startswith(("_", "followup_")):
                continue
            p = os.path.join(ASK_DIR, f)
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
            if isinstance(d, dict) and not d.get("answered") and str(d.get("item") or "") == str(item_id):
                os.remove(p)
                n += 1
    except (OSError, ValueError) as e:
        if not isinstance(e, FileNotFoundError):
            log("[warn] open questions not closed: %s" % type(e).__name__)
    return n


def tidy_tabs() -> None:
    """Before a job: keep ONE tab. Twenty forgotten ATS tabs are how Chrome reaches 1.5 GB."""
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.connect_over_cdp(CDP)
            pages = [p for c in b.contexts for p in c.pages]
            for p in pages[1:]:
                p.close()
            if pages and pages[0].url not in ("", "about:blank"):
                pages[0].goto("about:blank", timeout=10000)       # the last job's form is never the next job's page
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


def site_down(e) -> bool:
    """jobhw.org itself answered 502/503/504 - it is being deployed or restarted, the JOB is fine."""
    return isinstance(e, urllib.error.HTTPError) and getattr(e, "code", 0) in (502, 503, 504)


def wait_site(timeout_s: float = 240, opener=None, sleep=None, clock=None) -> bool:
    """A DEPLOY IS NOT A REASON TO BURN THE QUEUE (2026-12-15, evgeny@s4biz.io's slot): while jobhw.org was
    being redeployed the worker claimed eight jobs in a row and failed each one on '502 Bad Gateway' -
    eight attempts spent in three minutes. After a 5xx it waits for /api/health before the next claim."""
    sleep, clock = sleep or time.sleep, clock or time.time
    t0 = clock()
    log("[i] jobhw.org answered 5xx (a deploy or a restart) - waiting for it before the next job")
    while clock() - t0 < timeout_s:
        try:
            with (opener or urllib.request.urlopen)(API + "/api/health", timeout=10) as r:
                if r.status == 200:
                    log("[i] jobhw.org is back after %ds" % int(clock() - t0))
                    return True
        except Exception:
            pass
        sleep(10)
    return False


def wait_cdp(timeout_s: float = 30, opener=None, sleep=None, clock=None) -> bool:
    """True once Chrome answers /json/version again. (2026-12-15, evgeny@s4biz.io's slot: every recycle was
    followed within 1 s by a fetch that met 'connect ECONNREFUSED 127.0.0.1:9222' - supervisord had not
    started the new Chrome yet - and a posting whose plain HTTP read also failed was lost.)"""
    sleep, clock = sleep or time.sleep, clock or time.time
    t0 = clock()
    while True:
        try:
            with (opener or urllib.request.urlopen)(CDP + "/json/version", timeout=5) as r:
                r.read()
            return True
        except Exception:
            if clock() - t0 >= timeout_s:
                return False
            sleep(1)


def reset_browser(wait=None) -> None:
    """Close Chrome through CDP; supervisord (autorestart=true) starts a clean one, and we WAIT for it
    to answer before the next job uses it. Best-effort."""
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.connect_over_cdp(CDP)
            b.new_browser_cdp_session().send("Browser.close")
    except Exception as e:
        log("[i] browser reset:", type(e).__name__, str(e)[:80])
    time.sleep(2)                                  # the old one must be GONE before 'answers' means the new one
    if not (wait or wait_cdp)():
        log("[warn] browser reset: Chrome did not answer CDP within 30 s - the next fetch reads plain HTTP only")


# ------------------------------------------------------------------------------- the graph
def n_fetch(s):
    it = s["item"]
    c = s.get("cached") or {}
    if len(c.get("jd") or "") >= 400:         # 40 characters is a page title, not a posting: read it again
        report(it["id"], "working", "fetching", line="reusing the posting read on the previous attempt (%d chars)" % len(c["jd"]))
        no = no_job(c.get("apply_url") or it["url"], it.get("title", ""))
        if no:
            return {"jd": c["jd"], "outcome": "gone", "outcome_why": no, "job_id": c.get("job_id", "")}
        return {"jd": c["jd"], "apply_url": c.get("apply_url", ""), "blocked": c.get("blocked", ""), "via_home": c.get("via_home", "")}
    report(it["id"], "working", "fetching")
    _TITLE[it["url"]] = it.get("title", "")
    jd = str(it.get("posting") or "")                 # a daily watch brings the text with it (backend/app/watch.py)
    if len(jd) < 600:
        jd = fetch_jd(it["url"])
    no = _GONE.pop(it["url"], "")
    target = _APPLY_TARGET.get(it["url"], "")
    if not target and is_board(it["url"]):
        # A BOARD IS NOT WHERE HE APPLIES: find the employer's posting NOW, before anything is written for it - and read the job there when the board is thin
        u, how = employer_posting(it, press=False)
        if u:
            target = _APPLY_TARGET[it["url"]] = u
            report(it["id"], "working", "fetching", line="the employer's own posting (%s): %s" % (how, u[:160]))
            if len(jd) < 1200:
                _TITLE[u] = it.get("title", "")
                own = fetch_jd(u)
                no = _GONE.pop(u, "")                    # the employer's own page decides, not the board's
                jd = own if len(own) > len(jd) else jd
            else:
                no = ""
        else:
            report(it["id"], "working", "fetching", line="only on %s so far: %s" % (urllib.parse.urlparse(it["url"]).netloc, how))
    # AN UNREADABLE PAGE IS NOT A JOB FOR HIM (2026-12-11, his words: "I don't want to be bothered").
    # It goes on with whatever text there is: the qualifier judges a thin posting on its title, and
    # the ENGINE opens the page itself - it never needed our scrape to fill the form.
    report(it["id"], "working", "fetching",
           line="read %d chars%s" % (len(jd), ("; apply target " + target[:120]) if target else ""))
    if not no and len(jd) < 900 and it["url"] not in _BLOCKED and os.getenv("JHW_GONE_LOOK", "1") == "1":
        no = _gone().ask_model(jd, it.get("title", ""), it.get("company", ""), lambda q: panel_ask("jhw-fast2", q))      # another language, another site: a model reads it, its quote must stand there
    if no:
        return {"jd": c.get("jd") or "", "outcome": "gone", "outcome_why": no, "job_id": c.get("job_id", "")}
    blocked = _BLOCKED.pop(it["url"], "")
    via_home = bool(_VIA_HOME.pop(it["url"], False))
    if via_home:
        report(it["id"], "working", "fetching", line="the site refuses this server - read through your PC (home bridge); it will apply the same way")
    if blocked:
        report(it["id"], "working", "fetching", line="%s refuses this server's address (CloudFront/WAF 403) - "
               "it will be tailored and parked for you to apply from your own browser" % blocked)
    return {"jd": jd, "apply_url": target, "blocked": blocked, "via_home": "1" if via_home else ""}


def _language_veto(title: str, jd: str) -> str:
    """'' or 'Requires French' - HIS languages (candidate.md) + his standing rules (out/rules.json).
    Never raises: a broken reader must not stop a job (it then goes to the models as before)."""
    try:
        _flows()
        import standing as ST
        return ST.language_veto(title, jd)
    except Exception as e:
        log("[i] language check unavailable: %s" % type(e).__name__)
        return ""


def n_qualify(s):
    it = s["item"]
    c = s.get("cached") or {}
    # HIS LANGUAGES DECIDE FIRST, deterministically, and also for a job scored BEFORE the rule existed
    # (2026-12-14: 'Project Manager (French language required)' came back with TICK NEEDED 11 times
    # after he wrote four times not to apply to French jobs). Rejected = no Pipeline card, no documents.
    lv = _language_veto(it.get("title", ""), s.get("jd", ""))
    if lv:
        report(it["id"], "working", "qualifying", line="%s - he does not speak it (candidate.md / his rule)" % lv)
        return {"outcome": "rejected", "outcome_why": lv,
                "score": {"verdict": "rejected", "why": lv, "rule": "language: %s" % lv, "votes": [], "domain": [],
                          "qv": 99}}       # a language rule is not a model verdict: never "older qualifier"
    if (c.get("job_id") or c.get("screened")) and c.get("score"):
        if it.get("phase") == "screen":
            # re-queued but already scored (and maybe tailored): parked as qualified, it waits its turn -
            # SCREEN never sends, whatever the cache holds
            return {"outcome": "screened", "outcome_why": c.get("why", ""), "score": c["score"], "why": c.get("why", "")}
        report(it["id"], "working", "tailoring", c.get("why", ""), score=c["score"], line="already scored: %s" % c.get("why", ""))
        return {"score": c["score"], "why": c.get("why", "")}
    report(it["id"], "working", "qualifying")
    q = call("/api/autopilot/worker/qualify", dict(worker=NAME, item=it["id"], jd_text=s["jd"], profile=s["profile"]), timeout=240)
    # verdict + why travel IN the score: the item's `why` is overwritten by every later step, and Job
    # Scout's FIT column must still say why it qualified after the apply said "not confirmed" (2026-12-13)
    score = {"votes": q.get("votes"), "domain": q.get("domain"), "rule": q.get("rule", ""), "qv": q.get("qv", 1),
             "verdict": q.get("verdict", ""), "why": q.get("why", "")}
    # THE TRACK IT WAS SCORED ON (2026-12-18): contract or permanent, and the engagement code read from the
    # posting - Job Scout's results filter and FIT badge read these keys from the stored score.
    for k in ("track", "engagement", "ev", "region"):
        if q.get(k) is not None:
            score[k] = q.get(k)
    if q.get("verdict") != "qualified":
        return {"outcome": "rejected" if q.get("verdict") == "rejected" else "hold", "outcome_why": q.get("why", ""), "score": score}
    if it.get("phase") == "screen":
        # SCREEN FIRST: scored and parked; it is tailored and applied only after every job of the run is scored
        return {"outcome": "screened", "outcome_why": q.get("why", ""), "score": score, "why": q.get("why", "")}
    report(it["id"], "working", "tailoring", q.get("why", ""), score=score)
    return {"score": score, "why": q.get("why", "")}


def n_tailor(s):
    it = s["item"]
    c = s.get("cached") or {}
    if it.get("phase") == "tailor" and c.get("job_id") and c.get("files"):
        return {"job_id": c["job_id"], "region": c.get("region", ""), "files": c["files"],
                "outcome": "tailored", "outcome_why": c.get("why", "")}
    if c.get("job_id") and c.get("files"):
        now = fresh_documents(it, c["files"])
        if now["ok"] and place_documents(it, now["files"]):
            report(it["id"], "working", "tailoring", job_id=c["job_id"], line="reusing the documents of this job's card")
            return {"job_id": c["job_id"], "region": _region(now, c.get("region")), "files": now["files"]}
        if not now["ok"]:                          # never the old ones, and never a tailoring that fails the same way
            return {"outcome": "hold", "outcome_why": "not sent: its documents are not right (%s)" % now["why"][:200], "job_id": c["job_id"]}
    t = call("/api/autopilot/worker/tailor", dict(worker=NAME, item=it["id"], jd_text=s["jd"], profile=s["profile"]), timeout=600)
    if not t.get("job_id"):
        return {"outcome": "hold", "outcome_why": "the Tailor returned no documents"}
    report(it["id"], "working", "tailoring", job_id=t["job_id"], line="tailored: %s" % ", ".join(t.get("files") or []))
    if it.get("phase") == "tailor":
        # TAILOR-ALL (his order, 2026-12-14): the documents and the Pipeline card exist now; nothing is
        # sent until every qualified job of the run has them. The files are placed when it is applied.
        return {"job_id": t["job_id"], "region": t.get("region", ""), "files": list(t.get("files") or []),
                "outcome": "tailored", "outcome_why": s.get("why", "")}
    if not place_documents(it, t.get("files") or []):
        return {"outcome": "hold", "outcome_why": "the tailored PDFs were not found", "job_id": t["job_id"]}
    return {"job_id": t["job_id"], "region": t.get("region", ""), "files": list(t.get("files") or [])}


def n_browser_ok(s):
    for _ in range(4):
        if browser_alive():
            it = s.get("item") or {}
            if route_home(bool(s.get("via_home"))) and home_state().get("state") != "on" and home_state(force=True).get("state") != "on":
                return {"outcome": "infra", "outcome_why": "our side, not the job: the home connection is down"}
            tidy_tabs()
            return {}
        log("[i] browser not answering on CDP - waiting for supervisord to bring it back")
        time.sleep(30)
    return {"outcome": "failed_attempt", "outcome_why": "the browser did not come back on CDP"}


def n_apply(s):
    it = s["item"]
    r = report(it["id"], "working", "applying", line="applying (try %d of %d)" % (s.get("apply_tries", 0) + 1, APPLY_TRIES))
    c = control()
    if c in ("skip", "pause") or (r and r.get("go") is False):
        stop = {"skip": "skipped", "pause": "paused"}.get(c) or r.get("stop") or "paused"
        return {"outcome": stop if stop in ("skipped", "paused") else "paused",
                "outcome_why": "Skipped by you" if stop == "skipped" else "Paused by you"}
    if s.get("blocked"):
        st_, why_ = by_email(it, "blocked", "Blocked: %s refuses this server's address (403) - your documents are on the card, "
                             "apply from your own browser" % s["blocked"], s.get("jd", ""), s.get("apply_url") or it["url"])
        return {"outcome": st_, "apply_tries": s.get("apply_tries", 0) + 1, "outcome_why": why_}
    target = s.get("apply_url") or it["url"]
    # NEVER APPLY ON A JOB BOARD (2026-12-11, his rule after 17 minutes on Jobicy's sign-up wall):
    # a board page is where the job was LISTED. The engine goes to the employer's own posting, or
    # the job is skipped - it never registers an account on an aggregator.
    if is_board(target):
        u, how = employer_posting(dict(it, via_home=s.get("via_home", "")))
        remember_job(it, u)                      # his own click on that page is recognised as this job
        if not u:
            host = urllib.parse.urlparse(target).netloc
            if ONLY_HE.search(how):                    # the form is one sign-in away: no mail to a guessed address instead
                return {"outcome": "board_only", "apply_tries": s.get("apply_tries", 0) + 1, "outcome_why": "Waiting for you: " + how}
            st_, why_ = by_email(it, "board_only", "Skipped: only listed on %s - the employer's own posting was not found (%s)" % (host, how),
                                 s.get("jd", ""), target)
            return {"outcome": st_, "apply_tries": s.get("apply_tries", 0) + 1, "outcome_why": why_}
        report(it["id"], "working", "applying", line="employer's own posting (%s): %s" % (how, u[:160]))
        target = u
    no = no_job(target, it.get("title", ""))
    if no:                                       # tailored hours ago, closed since
        return {"outcome": "gone", "outcome_why": no}
    job = dict(it, url=target, region=s.get("region", ""), via_home=s.get("via_home", ""),
               resume_tab=bool(it.get("resume_tab")))
    state, why = apply(job)
    if state in PLAN_B_STATES:
        job, state, why = own_site(it, job, state, why)
    if state in FOLLOWUP_STATES:
        state, why = save_learn_continue(job, state, why)
    elif state in SAVE_ONLY_STATES:
        save_state(job, state, why)
    if state == "applied" and job.get("fill_plan"):
        learn_from_plan(job)
    if state in MAIL_STATES and last_try(it, state, s.get("apply_tries", 0) + 1):
        state, why = by_email(it, state, why, s.get("jd", ""), target)
    return {"outcome": state, "outcome_why": why, "apply_tries": s.get("apply_tries", 0) + 1}


# --------------------------------------------------------------- WHEN THE FORM DOES NOT TAKE IT (2026-12-24, his order)
# 1 the same job on the employer's own site, 2 a mail to the employer. A form that was SUBMITTED but not confirmed gets
# neither: it may have arrived, and two applications are worse than one.
PLAN_B_STATES = ("captcha", "stuck", "board_only")
# A MAIL FOR EVERY FORM THAT CANNOT BE SENT (26 Dec 2026): it was reached on the automatic road only, and he presses "Finish it automatically": in two days
# not one mail left. by_email itself refuses when Submit was pressed, and says so.
MAIL_STATES = PLAN_B_STATES + ("blocked", "needs_human", "failed_attempt")


def last_try(it: dict, state: str, tries: int) -> bool:
    """A failed attempt gets its mail only when no other attempt follows."""
    return state != "failed_attempt" or (tries >= APPLY_TRIES and int(it.get("attempts") or 0) >= MAX_ATTEMPTS)


def _pressed_submit(item_id: str) -> bool:
    """Did the engine press Submit in the last run of this job and get neither a captcha nor a refusal? From its own log."""
    try:
        with open(os.path.join(OUT, "autopilot-%s.log" % item_id), encoding="utf-8", errors="replace") as fh:
            t = fh.read()[-60000:]
    except OSError:
        return False
    i = t.rfind("[llm_driver] clicking '")
    return i >= 0 and "BLOCKED: the site shows a captcha" not in t[i:] and "the site REFUSED" not in t[i:]


def own_site(it: dict, job: dict, state: str, why: str, find=None, run=None) -> tuple:
    """(job, state, why). Only another HOST than the one that failed; tried once per run."""
    try:
        if _pressed_submit(it["id"]):
            return job, state, why
        u, how = (find or employer_posting)(it)

        def host(x):
            return urllib.parse.urlparse(x or "").netloc.lower()
        if not u or host(u) == host(job["url"]) or is_board(u):
            return job, state, why
        report(it["id"], "working", "applying", line="%s - trying the employer's own posting (%s): %s" % (state, how, u[:160]))
        j2 = dict(job, url=u, resume_tab=False)
        s2, w2 = (run or apply)(j2)
        return (job, state, why) if s2 in ("infra", "failed_attempt") else (j2, s2, w2)
    except Exception as e:
        log("[warn] own site: %s: %s" % (type(e).__name__, str(e)[:100]))
        return job, state, why


def to_people(it: dict, domain: str, jd: str, facts: dict, find=None, post=None) -> int:
    """THREE LETTERS MORE: VP or Head, Head of HR, the manager. After the general mail, never instead of it. A fault here costs nothing."""
    if os.getenv("AUTOPILOT_EMAIL_PEOPLE", "1") != "1":
        return 0
    try:
        where = str(it.get("location") or "")
        country = re.sub(r"(?i)\b(remote|hybrid|on-?site|anywhere|worldwide)\b|[()]", " ", where).split(",")[-1].strip(" -/")
        ask_ = lambda q: panel_ask("jhw-answer", q)  # noqa: E731
        if find is not None:
            got = find(it.get("company", ""), domain, it.get("title", ""), country, ask=ask_, log=log)
        else:                                            # 27 Dec 2026: the AI search with proof and retries; DuckDuckGo's page never answered this server
            import people_graph as PG
            got = PG.find(it.get("company", ""), domain, it.get("title", ""), country, jd=jd or "", item=it["id"], api=lambda p, b: call(p, b, timeout=150), ask=ask_, log=log)
        r = (post or call)("/api/autopilot/worker/email-people", {"worker": NAME, "item": it["id"], "people": got.get("people") or [], "nobody": got.get("why") or {}, "profiles": got.get("profiles") or [],
                                                                "name": str(facts.get("full_name") or ""), "phone": str(facts.get("phone") or ""), "gone": bool(it.get("gone"))}) or {}
        if r.get("why") and domain:
            report(it["id"], "working", "applying", line="ALT EMAIL not sent to people: %s" % r["why"])
        return int(r.get("sent") or 0)
    except Exception as e:
        log("[warn] letters to people: %s: %s" % (type(e).__name__, str(e)[:120]))
        report(it["id"], "working", "applying", line="ALT EMAIL not sent to people: %s" % type(e).__name__)
        return 0


def read_site(url: str) -> str:
    """A company's page for the address finder. A site that refuses the server's address is read through his home address, like a posting (29 Dec 2026: Humana, Coinbase, Assurant, Aya "could not be read")."""
    import people_graph as PG
    try:
        return PG.safe_fetch(url)
    except Exception as e:
        no = isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 406, 429, 503) or isinstance(e, TimeoutError)
        if not no or not HOME_PROXY or (home_state() or {}).get("state") != "on":
            raise
        import employer_mail as EM
        return EM.fetch(url, _opener(HOME_PROXY).open)


def search_door(it: dict, post=None):
    """The website's paid search for ONE job, as employer_mail asks for it."""
    return lambda path, body: (post or call)(path, dict(body, item=it["id"]), **({} if post else {"timeout": 150}))


def uncovered(it: dict, post=None, get=None) -> str:
    """'' or why the employer behind an agency's posting is still unknown. Found: the job, its card and its papers get the real name before anything is mailed."""
    import employer_mail as EM
    if not EM.hidden(it.get("company", "")):
        return ""
    got = EM.uncover(it.get("title", ""), str(it.get("jd") or ""), search_door(it, post), get or read_site)
    if not got.get("company"):
        return got.get("why") or "not found"
    if ((post or call)("/api/autopilot/worker/employer", {"worker": NAME, "item": it["id"], "why": got["company"]}) or {}).get("ok"):
        report(it["id"], "working", "applying", line="the employer behind %s is %s: %s" % (it["company"], got["company"], got["url"][:160]))
        it["company"] = got["company"]
        return ""
    return "the web search found %s, but the job could not take the name" % got["company"]


def by_email(it: dict, state: str, why: str, jd: str, target: str = "", find=None, post=None, people=None) -> tuple:
    """-> (state, why): 'applied' for an address the posting gives, 'emailed' for a guessed one, else unchanged."""
    if (SLOT and not _MAY["mail"]) or os.getenv("AUTOPILOT_EMAIL_APPLY", "1") != "1":
        return state, why

    def no(reason):                                      # every "no" is a line in the live window and in the "Alt email sent" log
        report(it["id"], "working", "applying", line="ALT EMAIL not sent: %s" % reason)
        return state, why
    if it.get("mailed"):                                 # the letters went out before the form (his order, 27 Dec 2026): nothing is sent twice
        return "emailed", "Emailed to %s before the form. The form: %s" % (it["mailed"], why[:200])
    if _pressed_submit(it["id"]) and not it.get("his"):      # his own button "Send alt emails": he knows that the form was submitted
        return no("Submit was pressed on the form, so it may have arrived; two applications are worse than one")
    try:
        _flows()
        import employer_mail as EM
        import known as KN
        page, url = "", target or it.get("url", "")
        if find is None:
            try:
                page = EM.fetch(url)
            except Exception as e:
                log("[i] posting not read again for an address: %s" % type(e).__name__)
        got = find(it.get("company", ""), jd or "", page, url) if find else EM.find(it.get("company", ""), jd or "", page, url, get=read_site, api=search_door(it), title=it.get("title", ""), place=it.get("location", ""))
        if not got.get("to"):
            if not it.get("gone") and not got.get("hidden"):     # the people of an agency or a job board are not the people of the employer
                to_people(it, "", jd, KN.load()[0], people, post)      # no address to write to: the people are still found, for LinkedIn (28 Dec 2026)
            return no("no address found, %s%s" % (it["not_uncovered"] + "; " if got.get("hidden") and it.get("not_uncovered") else "", got.get("why", "")))
        facts = KN.load()[0]
        r = (post or call)("/api/autopilot/worker/email", {"worker": NAME, "item": it["id"], "to": got["to"], "guessed": bool(got.get("guessed")),
                                                         "name": str(facts.get("full_name") or ""), "phone": str(facts.get("phone") or ""), "gone": bool(it.get("gone"))}) or {}
        if r.get("ok") or str(r.get("why") or "").startswith("already emailed"):
            n = to_people(it, str(got.get("domain") or ""), jd, facts, people, post)
            if n and not r.get("ok"):
                return "emailed", "Emailed to %d more people of %s; the general address had it before. The form: %s" % (n, it.get("company", ""), why[:160])
        if not r.get("ok"):
            return no(r.get("why", "no answer from jobhw.org"))
        to = ", ".join(r.get("to") or got["to"])
        if r.get("yours"):                               # "I send it myself" (mailconnect.py): written, nothing left. After a form it changes nothing about the form
            if state != "nothing":
                return state, "%s The letters are written: open the job and press Send in your own email" % why
            return "ready", "The letters are written. Open the job on jobhw.org, Job Scout, and press Send in your own email"
        if got.get("guessed"):
            return "emailed", "Emailed to %s (guessed from the company's website, delivery not confirmed). The form: %s" % (to, why[:160])
        return "applied", "Sent by email to %s, the address in the posting (Gmail took it, id %s)" % (to, r.get("id", ""))
    except Exception as e:
        log("[warn] by email: %s: %s" % (type(e).__name__, str(e)[:120]))
        report(it["id"], "working", "applying", line="ALT EMAIL not known if sent: %s" % type(e).__name__)
        return state, why


def letters_news(item: dict, state: str, why: str, mails) -> str:
    """PURE. One message per job: to whom its letters went."""
    out = [m for m in mails or [] if isinstance(m, dict) and m.get("state") == ("yours" if state == "ready" else "sent")]
    who = ["- %s%s" % (("%s, " % m["name"]) if m.get("name") else "", m.get("to", "")) for m in out]
    return "%s: %s - %s\n%s" % ("SENT BY EMAIL" if state == "applied" else "READY, YOU PRESS SEND" if state == "ready" else "EMAILED", item.get("title", ""), item.get("company", ""),
                               "\n".join(who + ["The form comes later." if item.get("state") == "qualified" and state != "applied" else ""]).strip() if who else why)


def letters(item: dict, post=None) -> str:
    """The step with its own name in the LangGraph log, so its cost has a name too (31 Dec 2026: letters stood under "fetch" in the cost report, $3.47 of $9.03)."""
    line = lambda w, x: _append("graph.log", "%s  %-13s %s  %s  %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), "letters", w, item.get("id", "?"), x))  # noqa: E731
    line("ENTER", "%s - %s" % (str(item.get("title", ""))[:60], str(item.get("company", ""))[:40]))
    st = "raised"
    try:
        st = _letters(item, post)
        return st
    finally:
        line("LEFT ", st)


def _letters(item: dict, post=None) -> str:
    """ONE JOB OF HIS "RESTART ALT EMAIL": no form, no browser, only the letters. The server keeps the job's own state."""
    if item.get("people_only"):                              # his button "Find them on LinkedIn": the people only, no mail
        try:
            _flows()
            import known as KN
            to_people(item, "", str(item.get("jd") or ""), KN.load()[0])
        finally:
            (post or call_quiet)("/api/autopilot/worker/mail-done", {"worker": NAME, "item": item["id"], "state": "nothing", "why": "people only"})
        return "nothing"
    try:
        if str(item.get("why") or "").startswith(_gone().PREFIX) or no_job(item.get("url", ""), item.get("title", "")):
            item["gone"] = True                              # the letter says so: he knows it, and asks for this or a similar job
        _flows()
        item["not_uncovered"] = uncovered(item)              # before the papers are checked: a letter to jobgether is then written again, to the employer
        now = fresh_documents(item, []) if item.get("job_id") else {"ok": True}
        if not now["ok"]:                                    # an old CV is never mailed (27 Dec 2026): redone first, or not sent
            report(item["id"], "working", "applying", line="ALT EMAIL not sent: its documents are old and could not be redone (%s)" % str(now["why"])[:160])
        st, why = ("nothing", "") if not now["ok"] else by_email(item, "nothing", "", str(item.get("jd") or ""), item.get("url", ""))
        why = re.sub(r" ?The form: ?$", "", why)
    except Exception as e:
        st, why = "nothing", type(e).__name__
    got = (post or call_quiet)("/api/autopilot/worker/mail-done", {"worker": NAME, "item": item["id"], "state": st, "why": why}) or {}
    if st in ("emailed", "applied", "ready"):                         # 29 Dec 2026, "I see emails going out but no messages on telegram": the letters moved before the form on 27 Dec, the message stayed with the form
        try:
            tell(letters_news(item, st, why, got.get("mails")))
        except Exception as e:                               # the mails are out: a message that fails changes nothing
            log("[warn] the message about the letters: %s" % type(e).__name__)
    log("[letters] %s: %s %s" % (item["id"], st, why))
    return st


# ------------------------------------------------------------------- SAVE -> LEARN -> CONTINUE
# (2026-12-12, his order: store the bad form, learn what is missing, continue it - fully automated.)
FOLLOWUP_STATES = ("needs_human", "failed_attempt", "stuck")
ASK_DIR = os.getenv("JHW_ASK_DIR", os.path.join(OUT, "asks"))


def _flows():
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "flows")
    if d not in sys.path:
        sys.path.append(d)


def _router():
    """intents.route bound to HIS answers (candidate.md + memory), through jobhw.org's metered Jev door."""
    _flows()
    import intents as INT
    import formschema as FSC
    try:
        import workday_wd as WD
        defaults = WD.candidate_answers() or {}
    except Exception:
        defaults = {}
    ask = INT.proxy_ask(os.getenv("JHW_PROXY_BASE", "https://jobhw.org/v1"), os.getenv("AGENT_PROXY_TOKEN", ""))
    return lambda fields: INT.route(fields, defaults, ask, pick=FSC.pick_option, log=log)


# A JOB LEFT FOR HIM KEEPS ITS PAGE (2026-12-14): a captcha, his 'next' or a pause leave a half-filled form;
# its snapshot (URL, values, the site's own session) is what 'Finish it myself' reopens. The rest of the
# states already save through save_learn_continue.
SAVE_ONLY_STATES = ("captcha", "skipped", "paused")


_RUN_T0 = {}                    # item id -> when its last engine run started


def take_page(cdp, out, item_id, reason, host="") -> dict:
    """The page as the ENGINE saved it in this run; else the live browser's page of the SAME site; else {}."""
    import fixplan as FP
    import snapshot as SN
    s = FP.latest_snapshot(item_id, out)
    if s.get("by") == "engine" and float(s.get("ts") or 0) >= _RUN_T0.get(str(item_id), float("inf")):
        return s
    return SN.take(cdp, out, item_id, reason, host)


def save_state(job: dict, state: str, why: str, take=None) -> dict:
    """SAVE only (no learning, no continue). Never raises."""
    try:
        _flows()
        host = urllib.parse.urlparse(job.get("url") or "").netloc
        facts = (take or take_page)(CDP, OUT, job["id"], "%s: %s" % (state, why), host) or {}
        if facts:
            report(job["id"], "working", "applying", line="saved the page for 'Finish it myself': %s, %d value(s), %s"
                   % (str(facts.get("url") or "")[:120], len(facts.get("filled") or []), facts.get("session", "")))
        return facts
    except Exception as e:
        log("[warn] save_state: %s" % type(e).__name__)
        return {}


def resume_saved(item: dict, restore=None, latest=None) -> dict:
    """FINISH IT YOURSELF FROM WHERE IT STOPPED: the newest snapshot of this job is put back into the live
    Chrome - its site session, its URL, its values. -> snapshot.restore()'s result ({'ok': False, 'why'}
    when there is nothing to restore). No model call. Never raises."""
    try:
        _flows()
        import fixplan as FP
        import snapshot as SN
        snap = (latest or FP.latest_snapshot)(item["id"], OUT)
        if not snap.get("url"):
            return {"ok": False, "why": "no saved page for this job yet"}
        fill_js = select_js = ""
        try:
            import llm_driver as LD
            fill_js, select_js = LD.FILL_JS, LD.SELECT_JS
        except Exception as e:
            log("[warn] resume_saved: the fill helpers are unavailable (%s)" % type(e).__name__)
        docs = {k: p for k, p in (("resume", os.path.join(OUT, "resume.pdf")), ("cover", os.path.join(OUT, "cover_letter.pdf"))) if os.path.isfile(p)}
        return (restore or SN.restore)(CDP, snap, fill_js, select_js, docs=docs)
    except Exception as e:
        return {"ok": False, "why": "%s: %s" % (type(e).__name__, str(e)[:80])}


def _book(missing: list, labels: list) -> dict:
    """answerbook.resolve for these labels, in its own thread (this worker may already be inside an event loop)."""
    if os.getenv("JHW_ANSWERBOOK", "1") != "1":
        return {}
    try:
        _flows()
        import asyncio
        import answerbook as AB
        by = {str(m.get("label") or ""): m for m in missing or [] if isinstance(m, dict)}
        out = {}
        t = threading.Thread(target=lambda: out.update(asyncio.run(AB.resolve([by.get(x) or {"label": x} for x in labels], log=log))), daemon=True)
        t.start()
        t.join(240)
        return dict(out)
    except Exception as e:
        log("[warn] answer book unavailable: %s: %s" % (type(e).__name__, str(e)[:100]))
        return {}


def save_learn_continue(job: dict, state: str, why: str, take=None, router=None, rerun=None, book=None) -> tuple:
    """1 SAVE the form as it stands (HTML, screenshot, what is missing, what was picked) onto the card.
    2 LEARN: the missing questions go to Jev against HIS stored answers.
    3a every missing field is covered by his answers -> CONTINUE now, on the open form (once).
    3b some are not -> ONE numbered Telegram question; the job is parked and continues by itself when he
       answers (process_followups). Never raises: a bookkeeping step must never cost the application."""
    try:
        _flows()
        import snapshot as SN
        host = urllib.parse.urlparse(job.get("url") or "").netloc
        facts = (take or take_page)(CDP, OUT, job["id"], "%s: %s" % (state, why), host)
        if not facts:
            return state, why
        # THE POSTMORTEM READS THE PAGE FIRST (2026-12-12, his words: "those will clearly be seen as
        # submit"). Personio's thank-you page was on screen when this snapshot was taken and the card
        # still said 'not submitted'. The SITE's own words on the saved page decide - never a guess.
        hit, ev = snapshot_confirmed(facts.get("dir", ""))
        if hit:
            _improve(job, "confirmed", evidence=ev)
            return "applied", "the site confirmed it - seen on the saved page: %s" % ev[:120]
        for name in ("form.json", "screen.png", "page.html"):
            try:
                with open(os.path.join(facts["dir"], name), "rb") as fh:
                    attach(job, "unfinished-" + name, fh.read(), "autopilot: the form as it was left (%s)" % name)
            except OSError:
                pass
        _improve(job, "save", state=state, why=why, missing=[str(m.get("label") if isinstance(m, dict) else m)[:60]
                                                              for m in (facts.get("missing") or [])][:20])
        p = SN.plan(facts, router if router is not None else _router())
        _improve(job, "learn", covered=len(p["answerable"]), ask=len(p["ask"]))
        report(job["id"], "working", "applying", line="snapshot: %d required field(s) left empty, %d covered by your answers, "
               "%d to ask" % (len(facts.get("missing") or []), len(p["answerable"]), len(p["ask"])))
        early = job.get("phase") == "improve" and int(job.get("improve") or 0) < int(os.getenv("AUTOPILOT_IMPROVE_ROUNDS", "3"))
        import fixplan as FP                      # ONE home for "what a model may never answer"
        if p["ask"] and early and not any(FP.SENSITIVE.search(x) for x in p["ask"]):
            # PHASE 3 ESCALATION: before the last round the 3-vendor panel gets a go at these - he is not asked yet
            return state, why
        if p["ask"]:
            # HIS DOCUMENTS ANSWER FIRST (2026-12-23): what they cover becomes a plan the engine types on the open form
            got = (book or _book)(facts.get("missing"), p["ask"])
            if got:
                p["answerable"].update(got)
                p["ask"] = [x for x in p["ask"] if x not in got]
                job = dict(job, fill_plan=FP.save({"round": 0, "url": facts.get("url", ""), "fields": [
                    {"label": k, "value": v, "source": "his documents"} for k, v in p["answerable"].items()], "ts": int(time.time())}, job["id"], OUT))
                report(job["id"], "working", "applying", line="answered from your documents: %s" % "; ".join(k[:40] for k in got))
        if p["ask"]:
            _improve(job, "ask", ask=len(p["ask"]))
            write_followup(job, p["ask"], SN.question_text("%s at %s" % (job.get("title", ""), job.get("company", "")), p["ask"]))
            return "hold", "Waiting for %d answer(s) from you on Telegram - it continues by itself: %s" % (
                len(p["ask"]), "; ".join(a[:40] for a in p["ask"][:3]))
        if p["answerable"] and not job.get("resume_tab"):
            report(job["id"], "working", "applying", line="continuing on the open form with your stored answers")
            _improve(job, "continue")
            return (rerun or apply)(dict(job, resume_tab=True))
    except Exception as e:
        log("[warn] save/learn/continue failed: %s: %s" % (type(e).__name__, str(e)[:120]))
    return state, why


def snapshot_confirmed(d: str) -> tuple:
    """(confirmed, evidence) for a saved snapshot dir (page.html + form.json's url). Never raises."""
    try:
        _flows()
        import confirm as CF
        with open(os.path.join(d, "page.html"), encoding="utf-8", errors="replace") as fh:
            html = fh.read()
        url = ""
        try:
            with open(os.path.join(d, "form.json"), encoding="utf-8") as fh:
                url = (json.load(fh) or {}).get("url", "")
        except (OSError, ValueError):
            pass
        return CF.page_confirmed(html, url)
    except Exception as e:
        log("[warn] snapshot confirmation unreadable (%s): %s" % (d, type(e).__name__))
        return False, ""


POSTMORTEM_S = int(os.getenv("JHW_POSTMORTEM_S", "20"))   # one pass never holds the loop longer than this


_PM_TRIES = {}


def postmortem(confirm=None) -> int:
    """EVERY saved snapshot is re-read once for the site's own confirmation; a hit moves that card to
    APPLIED on jobhw.org (only from needs_human / hold / failed - the server decides). -> cards moved."""
    root = os.path.join(OUT, "snapshots")
    seen_p = os.path.join(OUT, "postmortem_seen.json")
    try:
        seen = set(json.load(open(seen_p, encoding="utf-8")))
    except (OSError, ValueError):
        seen = set()
    moved = 0
    try:
        items = sorted(os.listdir(root))
    except OSError:
        return 0
    t0 = time.time()
    for it in items:
        if time.time() - t0 > POSTMORTEM_S:
            break                                   # the rest waits for the next pass - the claim must not
        try:
            stamps = sorted(os.listdir(os.path.join(root, it)), reverse=True)
        except OSError:
            continue
        for stamp in stamps:
            d = os.path.join(root, it, stamp)
            if d in seen:
                continue
            hit, ev = snapshot_confirmed(d)
            if not hit:
                seen.add(d)
            if hit:
                ok = (confirm or (lambda item, why: call_quiet("/api/autopilot/worker/confirm",
                                                               {"worker": NAME, "item": item, "why": why}).get("ok")))(
                    it, "the site confirmed it - seen afterwards on the saved page (%s): %s" % (stamp, ev[:100]))
                log("[postmortem] %s %s: the saved page shows the site's confirmation (%s) -> %s" % (
                    it, stamp, ev[:80], "APPLIED" if ok else "not moved (the server refused - already final?)"))
                _PM_TRIES[d] = _PM_TRIES.get(d, 0) + 1
                if not ok and _PM_TRIES[d] >= 3:
                    seen.add(d)              # 2026-12-13: ATOSS was re-reported every pass - it was already applied
                if ok:
                    # SEEN ONLY WHEN THE SERVER TOOK IT (2026-12-12): during the gate production was the OLD
                    # release, had no /worker/confirm, and the page was marked seen anyway - never retried.
                    seen.add(d)
                    _improve({"id": it}, "confirmed", evidence=ev, afterwards=True)
                    moved += 1
                break
    try:
        with open(seen_p + ".part", "w", encoding="utf-8") as fh:
            json.dump(sorted(seen), fh)
        os.replace(seen_p + ".part", seen_p)
    except OSError as e:
        log("[warn] postmortem bookkeeping: %s" % type(e).__name__)
    return moved


def panel_ask(model: str, prompt: str) -> str:
    """One call to a role alias (jhw-answer / -answer2 / -answer3) through jobhw.org's metered proxy."""
    import urllib.request
    base = os.getenv("JHW_PROXY_BASE", "https://jobhw.org/v1").rstrip("/")
    req = urllib.request.Request(base + "/chat/completions", method="POST",
                                 data=json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}]}).encode(),
                                 headers={"Authorization": "Bearer " + os.getenv("AGENT_PROXY_TOKEN", ""),
                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        d = json.load(r)
    return d["choices"][0]["message"]["content"]


def prepare_improve(item: dict, profile: str = "", router=None, ask=None) -> bool:
    """PHASE 3, one round for one job (flows/fixplan.py). Reads the newest saved page of this job, builds
    the plan for this round, and either hands it to the engine (-> True, item['fill_plan'] set) or - when
    what is still open can only come from HIM (a salary, a self-declaration) or the last round is used up -
    asks him ONCE on Telegram and parks the job (-> False). Never raises: on a fault the run goes ahead plain."""
    try:
        _flows()
        import fixplan as FP
        rnd = int(item.get("improve") or 1)
        facts = FP.latest_snapshot(item["id"], OUT)
        facts["url"] = facts.get("url") or item.get("url", "")
        plan = FP.build(facts, rnd, route=router if router is not None else _router(),
                        ask=ask if ask is not None else panel_ask, facts_text=profile)
        src = {}
        for f in plan["fields"]:
            k = f["source"].split(":")[0]
            src[k] = src.get(k, 0) + 1
        last = rnd >= FP.ROUNDS
        if plan["unresolved"]:
            got = _book([m for m in facts.get("missing") or [] if isinstance(m, dict)], plan["unresolved"])
            plan["fields"] += [{"label": k, "value": v, "source": "his documents"} for k, v in got.items()]
            plan["unresolved"] = [x for x in plan["unresolved"] if x not in got]
            plan["sensitive"] = [x for x in plan["sensitive"] if x not in got]
        asked = plan["unresolved"] if (plan["sensitive"] or (last and plan["unresolved"])) else []
        _improve(item, "round", round=rnd, of=FP.ROUNDS, planned=len(plan["fields"]), sources=src,
                 open=len(plan["unresolved"]), asked=asked)
        if asked:
            write_followup(item, asked, _snapshot_question(item, asked))
            report(item["id"], "hold", "applying", "Waiting for %d answer(s) from you on Telegram - it continues by itself: %s" % (
                len(asked), "; ".join(a[:40] for a in asked[:3])),
                   line="improve round %d: only you can answer %s" % (rnd, "; ".join(a[:40] for a in asked[:5])))
            return False
        item["fill_plan"] = FP.save(plan, item["id"], OUT)
        report(item["id"], "working", "applying", line="improve round %d of %d: plan of %d field(s) (%s)%s" % (
            rnd, FP.ROUNDS, len(plan["fields"]), ", ".join("%s %d" % kv for kv in sorted(src.items())) or "nothing new",
            (", still open: %s" % "; ".join(u[:30] for u in plan["unresolved"][:4])) if plan["unresolved"] else ""))
        return True
    except Exception as e:
        log("[warn] improve round could not be planned (%s: %s) - running it plain" % (type(e).__name__, str(e)[:120]))
        return True


def _snapshot_question(item, labels):
    _flows()
    import snapshot as SN
    return SN.question_text("%s at %s" % (item.get("title", ""), item.get("company", "")), labels)


def learn_from_plan(job: dict) -> int:
    """A SITE-CONFIRMED submission that ran on a plan teaches that host's playbook. Never raises."""
    try:
        _flows()
        import fixplan as FP
        plan = FP.load(job.get("fill_plan", ""))
        n = FP.learn_playbook(FP.host_of(job.get("url", "")), plan, OUT)
        _improve(job, "playbook", host=FP.host_of(job.get("url", "")), added=n)
        return n
    except Exception as e:
        log("[warn] playbook not updated: %s" % type(e).__name__)
        return 0


ASK_S = int(os.getenv("AUTOPILOT_ASK_S", "1800"))      # a question nobody ever asked him reaches him within half an hour
SOURCES = "your resume, LinkedIn, candidate.md, project portfolio and documents"


def _docs_since(ts: float) -> bool:
    """Did his files change after this question was parked? Then they are asked before he is."""
    base = os.path.dirname(PROFILE)
    try:
        return any(os.path.getmtime(os.path.join(base, f)) > ts for f in os.listdir(base) if f.endswith(".md"))
    except OSError:
        return False


def ask_batch(now=None, book=None) -> int:
    """ONE LIST, NOT ONE MESSAGE PER FORM (2026-12-24). The open questions of all parked jobs, each asked once, however many
    jobs need it. 25 Dec 2026, his order: a NEW question does come to him, after his own files were read. -> questions sent."""
    now = now or time.time()
    if SLOT:
        return 0                                 # a pool user is asked on the site, by web_ask
    try:
        names = sorted(f for f in os.listdir(ASK_DIR) if f.startswith("followup_") and f.endswith(".json"))
    except OSError:
        return 0
    wait, open_ = [], []
    for f in names:
        p = os.path.join(ASK_DIR, f)
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        if d.get("answered"):
            continue
        (wait if d.get("later") else open_).append((p, d))
    if not wait:
        return 0
    last = max([float(d.get("ts") or 0) for _, d in open_ if d.get("items")] or [0])
    if now - last < ASK_S and not (he_is_here() and now - last > 900):
        return 0
    stale = [d for _, d in wait if _docs_since(float(d.get("ts") or 0))]
    if stale:
        got = (book or _book)([], list(dict.fromkeys(l for d in stale for l in d.get("labels") or [])))
        for p, d in list(wait):
            mine = {l: got[l] for l in d.get("labels") or [] if l in got}
            if not mine or len(mine) < len(d["labels"]):
                continue                             # one of them still needs him: the whole form waits for that one
            log("[i] answered from his files after all: %s" % "; ".join(l[:40] for l in mine))
            if call_quiet("/api/autopilot/worker/requeue", {"worker": NAME, "item": d.get("item"), "why": "your files answer it now"}).get("ok"):
                os.remove(p)
                wait.remove((p, d))
        if not wait:
            return 0
    asked = {}
    for p, d in open_:                                      # a question he already has open is not asked again
        for l in d.get("labels") or []:
            asked[_qkey(l)] = (p, d)
    labels, items = [], []
    for p, d in wait:
        mine = []
        for l in d.get("labels") or []:
            hit = next((x for x in labels if _qkey(x) == _qkey(l)), None)
            if _qkey(l) in asked and not hit:
                op, od = asked[_qkey(l)]
                od.setdefault("items", [{"item": od.get("item"), "labels": od.get("labels") or [], "job": od.get("job", "")}])
                od["items"].append({"item": d.get("item"), "labels": [next(x for x in od["labels"] if _qkey(x) == _qkey(l))], "job": d.get("job", "")})
                with open(op, "w", encoding="utf-8") as fh:
                    json.dump(od, fh)
                continue
            if not hit:
                labels.append(l)
            mine.append(hit or l)
        if mine:
            items.append({"item": d.get("item"), "labels": mine, "job": d.get("job", "")})
        os.remove(p)
    if not labels:
        return 0
    jobs = [i["job"] for i in items]
    q = ("%d question%s for %d application%s. I looked in " + SOURCES + ". %s not there:\n\n%s\n\nReply like this:  1: your answer, 2: your answer\nI ask each one once and remember it.\n\nFor: %s") % (
        len(labels), "" if len(labels) == 1 else "s", len(items), "" if len(items) == 1 else "s", "It is" if len(labels) == 1 else "They are",
        "\n".join("%d. %s" % (n + 1, l[:200]) for n, l in enumerate(labels)), "; ".join(jobs[:6]) + (" and %d more" % (len(jobs) - 6) if len(jobs) > 6 else ""))
    path = os.path.join(ASK_DIR, "followup_list_%d.json" % int(now))
    with open(path + ".part", "w", encoding="utf-8") as fh:
        json.dump({"q": q, "ts": int(now), "sent": False, "answered": False, "plain": True, "labels": labels, "items": items,
                   "item": items[0]["item"], "job": "%d applications" % len(items)}, fh)
    os.replace(path + ".part", path)
    log("[i] question list: %d question(s) for %d job(s)" % (len(labels), len(items)))
    return len(labels)


def _qkey(label: str) -> str:
    return re.sub(r"[^a-z0-9\u00c0-\u024f]+", " ", str(label or "").lower()).strip()


def write_followup(job: dict, labels: list, question: str) -> str:
    os.makedirs(ASK_DIR, exist_ok=True)
    path = os.path.join(ASK_DIR, "followup_%s.json" % re.sub(r"[^\w-]", "_", job["id"]))
    with open(path + ".part", "w", encoding="utf-8") as fh:
        json.dump({"q": question, "ts": int(time.time()), "sent": False, "answered": False, "later": not SLOT,
                   "item": job["id"], "labels": labels, "job": "%s at %s" % (job.get("title", ""), job.get("company", ""))}, fh)
    os.replace(path + ".part", path)
    return path


def process_followups(remember=None, requeue=None) -> int:
    """His answers to a follow-up -> stored for EVERY future form -> the parked job continues. -> jobs resumed."""
    n = 0
    try:
        names = [f for f in os.listdir(ASK_DIR) if f.startswith("followup_") and f.endswith(".json")]
    except OSError:
        return 0
    for f in names:
        path = os.path.join(ASK_DIR, f)
        try:
            with open(path, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        if not d.get("answered") or d.get("learned"):
            continue
        _flows()
        import snapshot as SN
        if remember is None:
            import memory as MEM
            remember = lambda q, a: MEM.remember(q, a, source="human", confirmed=True)  # noqa: E731
        got = SN.parse_answers(d.get("answer", ""), d.get("labels") or [])
        stored = SN.learn(got, remember)
        left = [l for l in (d.get("labels") or []) if l not in got]
        d.update(learned=True, stored=stored, left=left)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
        _improve({"id": d.get("item"), "title": d.get("job", "")}, "answered", stored=stored, left=left)
        again = requeue or (lambda item, why: call_quiet("/api/autopilot/worker/requeue",
                                                         {"worker": NAME, "item": item, "why": why}).get("ok"))
        # a list belongs to several jobs: each one goes on as soon as ITS questions are answered
        ready = [i["item"] for i in d.get("items") or [{"item": d.get("item"), "labels": list(got)}] if any(l in got for l in i["labels"]) or not i["labels"]]
        ok = [again(i, "learned %d answer(s) from you" % stored) for i in ready or [d.get("item")]]
        ok = any(ok)
        _improve({"id": d.get("item"), "title": d.get("job", "")}, "requeued", ok=bool(ok))
        tell("Learned %d answer(s) for %s - I will use them on every future form.%s %s" % (
            stored, d.get("job", "the application"),
            (" Not understood: %s." % "; ".join(l[:40] for l in left)) if left else "",
            "Continuing it now." if ok else "It could not be re-queued - press Start on Job Scout."))
        n += 1 if ok else 0
    return n


def n_reset(s):
    report(s["item"]["id"], "working", "applying", line="resetting the browser after: %s" % s.get("outcome_why", "")[:200])
    reset_browser()
    time.sleep(20)
    return {"outcome": ""}


_EGRESS = {}


def egress_ip(via_home: bool, fetch=None) -> str:
    """The address the job site saw (cached 30 min). Home = the Tailscale exit IP the bridge measured;
    server = the twin's own public address. '' when it cannot be measured - never a guess."""
    key = "home" if via_home else "server"
    hit = _EGRESS.get(key)
    if hit and time.time() - hit[1] < 1800 and fetch is None:
        return hit[0]
    ip = ""
    try:
        if via_home:
            ip = str(home_state().get("ip") or "") if fetch is None else fetch(HOME_PROXY)
        elif fetch is not None:
            ip = fetch("")
        elif re.fullmatch(r"[0-9a-fA-F:.]{3,45}", str((_HOME.get("state") or {}).get("direct") or "")):
            ip = str(_HOME["state"]["direct"])             # the bridge check already measured it - no new request
        elif os.getenv("JHW_EGRESS_LOOKUP", "1") == "1":
            req = urllib.request.Request(IP_ECHO, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=10) as r:
                ip = r.read(64).decode("ascii", "replace").strip()
    except Exception as e:
        log("[warn] could not measure the sending IP: %s" % type(e).__name__)
    if re.fullmatch(r"[0-9a-fA-F:.]{3,45}", ip or ""):
        _EGRESS[key] = (ip, time.time())
        return ip
    return ""


def sent_from(via_home: bool, fetch=None) -> str:
    """'sent from IP 91.221.191.28 (your home IP via Tailscale)' - on the card, in the log, on Telegram."""
    ip = egress_ip(via_home, fetch)
    return "sent from IP %s (%s)" % (ip or "unknown - could not be measured",
                                    "your home IP via Tailscale" if via_home else "the server's IP, Germany")


def n_finish(s):
    it, out, why = s["item"], s.get("outcome") or "failed_attempt", s.get("outcome_why", "")
    # WHICH ADDRESS THE SITE SAW (2026-12-13, his ask): every submitted / filled application names it.
    if out in ("applied", "needs_human"):
        why = "%s | %s" % (why, sent_from(route_home(bool(s.get("via_home")))))
    # WHAT HE (OR THE SITE) DECIDED - never retried in a fresh browser, never a Telegram message
    if out == "paused":
        call_quiet("/api/autopilot/worker/pause", {"worker": NAME, "item": it["id"], "why": why})
        return {}
    if out == "lost":
        return {}
    if out == "gone":
        close_job(it, why, s.get("job_id", ""))
        return {}
    if out == "tailored":
        report(it["id"], "qualified", "tailoring", why, score=s.get("score"), job_id=s.get("job_id", ""),
               line="TAILORED - resume and cover letter on its Pipeline card (sending starts when every qualified "
                    "job has its documents): %s - %s" % (it.get("title", ""), it.get("company", "")))
        return {}
    if out == "screened":
        report(it["id"], "qualified", "qualifying", why, score=s.get("score"),
               line="QUALIFIED (waiting until every job is scored): %s - %s (%s)" % (it.get("title", ""), it.get("company", ""), why))
        return {}
    if out in ("skipped", "not_eligible"):
        report(it["id"], "rejected", "applying", why, score=s.get("score"), job_id=s.get("job_id", ""))
        return {}
    if out in ("stuck", "board_only", "captcha", "blocked"):
        report(it["id"], "hold", "applying", why, score=s.get("score"), job_id=s.get("job_id", ""))
        if out == "captcha" and not SLOT:
            tick_digest(it)
        return {}
    if out == "infra":
        # NOT ITS FAULT: back in the queue, no attempt used; the pre-flight check waits for the bridge / the browser.
        n = _INFRA_N[it["id"]] = _INFRA_N.get(it["id"], 0) + 1
        _HOME["ts"] = 0.0                                 # measure the bridge again before the next claim
        if n < INFRA_MAX:
            report(it["id"], "qualified" if s.get("job_id") else "queued", "", why, line="put back, no attempt used - %s" % why)
            return {}
        _INFRA_N.pop(it["id"], None)
        report(it["id"], "hold", "applying", "Could not be opened %d times (%s)" % (n, why[:120]), score=s.get("score"), job_id=s.get("job_id", ""))
        return {}
    _INFRA_N.pop(it["id"], None)
    if out == "emailed":
        report(it["id"], "hold", "applying", why, score=s.get("score"), job_id=s.get("job_id", ""), line="EMAILED: %s" % why)
        tick_done(it["id"])
        tell("EMAILED: %s - %s\n%s" % (it["title"], it["company"], why))
        return {}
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
        tick_done(it["id"])
        tell("APPLIED: %s - %s\n%s\n%s\nIt is in your Pipeline as Applied." % (
            it["title"], it["company"], it["url"], why.split(" | ")[-1].capitalize()))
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
        blocked: str         # the host that refused the twin's address, '' when it did not
        region: str          # 'US' -> his US company's contact details (usjob.py decides, on jobhw.org)
        via_home: str        # '1' -> this site only answers through his PC: the engine's browser goes the same way
        why: str
        score: dict
        job_id: str
        outcome: str
        outcome_why: str
        apply_tries: int
        files: list          # the tailored file names on jobhw.org (so a re-claim re-places, never re-tailors)
        cached: dict         # what a PREVIOUS run of this job already paid for (see one())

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


_RECENT = {}                  # url prefix -> (item id, when the worker last ran it)
LIVE_EVERY_S = int(os.getenv("JHW_LIVE_CONFIRM_S", "20"))
_LIVE = {"ts": 0.0, "done": set()}


def remember_job(item: dict, *urls) -> None:
    """This job ran here: its posting URL (and apply target) map back to it for the live confirmation."""
    now = time.time()
    for u in (item.get("url"),) + urls:
        u = str(u or "").split("#")[0].split("?")[0].rstrip("/")
        if u.startswith("http"):
            _RECENT[u] = (item["id"], now)
    for k in [k for k, (_, t) in _RECENT.items() if now - t > 6 * 3600]:
        _RECENT.pop(k, None)


def _item_for(url: str) -> str:
    """The job a browser URL belongs to: the LONGEST recent posting URL it equals or extends."""
    u = str(url or "").split("#")[0].split("?")[0].rstrip("/")
    best, hit = "", ""
    for pre, (iid, _) in _RECENT.items():
        if (u == pre or u.startswith(pre + "/")) and len(pre) > len(best):
            best, hit = pre, iid
    return hit


def _live_pages() -> list:
    """[(url, html)] of the pages open in the shared browser - only those that belong to a recent job."""
    with urllib.request.urlopen(CDP + "/json/list", timeout=5) as r:
        tabs = json.loads(r.read().decode("utf-8", "replace"))
    want = [t.get("url", "") for t in tabs if t.get("type") == "page" and _item_for(t.get("url", ""))]
    if not want:
        return []
    from playwright.sync_api import sync_playwright
    out = []
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        for ctx in b.contexts:
            for pg in ctx.pages:
                if pg.url in want:
                    try:
                        out.append((pg.url, pg.content()))
                    except Exception:
                        pass
    return out


def live_confirm(pages=None, confirm=None) -> int:
    """HE FINISHED IT BY HAND (2026-12-13, Primus): the engine gave up after a model timeout, he ticked the
    captcha and pressed send in noVNC, the site said "Vielen Dank" - and the card never moved, because the
    postmortem reads SAVED pages and nobody looked at the live one. Every ~20 s the open tabs that belong
    to a job this worker ran are read; the SITE's thank-you (confirm.py, form gone) moves that card to
    APPLIED on jobhw.org. -> cards moved. Never raises."""
    if pages is None and time.time() - _LIVE["ts"] < LIVE_EVERY_S:
        return 0
    _LIVE["ts"] = time.time()
    try:
        pages = _live_pages() if pages is None else pages
    except Exception as e:
        log("[warn] live confirmation: %s" % type(e).__name__)
        return 0
    moved = 0
    _flows()
    import confirm as CF
    for url, html in pages:
        iid = _item_for(url)
        if not iid or iid in _LIVE["done"]:
            continue
        hit, ev = CF.page_confirmed(html, url)
        if not hit:
            continue
        ok = (confirm or (lambda item, why: call_quiet("/api/autopilot/worker/confirm",
                                                       {"worker": NAME, "item": item, "why": why}).get("ok")))(
            iid, "the site confirmed it on the live page (you finished it in the browser): %s" % ev[:100])
        if not ok:
            _LIVE["done"].add(iid) if hasattr(_LIVE["done"], "add") else None      # said once: it stood 285 times in the log
        log("[live] %s: the open page shows the site's confirmation (%s) -> %s" % (
            iid, ev[:80], "APPLIED" if ok else "not moved (the server refused - already final?)"))
        if ok:
            _LIVE["done"].add(iid)
            _improve({"id": iid}, "confirmed", evidence=ev, afterwards=True)
            moved += 1
    return moved


# 2026-12-14: 45 min of "waiting for you in the live browser" held the whole worker - it kept counting after he
# pressed Stop, and the next job he handed off sat "Queued" behind it. 15 min, never more.
HANDOFF_WAIT_MAX_S = 15 * 60
HANDOFF_WAIT_S = min(int(os.getenv("AUTOPILOT_HANDOFF_WAIT_S", str(HANDOFF_WAIT_MAX_S))), HANDOFF_WAIT_MAX_S)


def handoff(item: dict, wait_s: int = 0, sleep=None, pages=None, run=None, resume=None) -> tuple:
    """FINISH IT YOURSELF (2026-12-13, his words: "open inside the docker chrome with the state of what was
    filled ... then explicitly wait for me till I confirm that I applied and finished captcha").
      1 the documents tailored for this job are put back (never re-tailored if they exist),
      2 the engine fills EVERYTHING it knows - and never presses Submit (JHW_AUTOSUBMIT=0),
      3 the page STAYS OPEN in the live browser; he gets one Telegram line with the link,
      4 the worker WAITS - no other job touches the browser - until he presses 'I submitted it' or
        'Give up' on the job screen, the site's own thank-you appears on that tab, or wait_s passes.
    -> (state, why) as reported. Never raises past the loop's own guard."""
    wait_s, sleep = wait_s or HANDOFF_WAIT_S, sleep or time.sleep
    # HIS STANDING RULES HOLD HERE TOO (2026-12-14: the French Tomco job was handed off and refilled - the
    # language veto only ran in qualify). A job that breaks one is rejected, not opened.
    lv = _language_veto(item.get("title", ""), "")
    if lv:
        why = "%s - not opened (your standing rule)" % lv
        report(item["id"], "rejected", "qualifying", why=why)
        tell("Not opening %s - %s: %s." % (item.get("title", ""), item.get("company", ""), why))
        log("[handoff] %s: %s" % (item["id"], why))
        return "rejected", why
    st = None
    try:
        st = graph().get_state({"configurable": {"thread_id": item["id"]}})
    except Exception as e:
        log("[warn] handoff: no earlier state for this job (%s)" % type(e).__name__)
    v = dict(getattr(st, "values", None) or {}) if st else {}
    def shut(no):
        did = close_job(item, no)
        tell("NO LONGER ONLINE: %s - %s\n%s.%s" % (item.get("title", ""), item.get("company", ""), no, " The company gets your letters instead." if did == "letters" else ""))
        return "gone", no

    first = v.get("apply_url") or item["url"]
    no = no_job(first, item.get("title", ""))            # before any document is written again
    if no:
        return shut(no)
    report(item["id"], "working", "applying", line="FINISH-IT-YOURSELF: putting this job's documents back and refilling the form")
    now = fresh_documents(item, v.get("files") or [])
    if not now["ok"]:
        why = "not opened: its documents are not right (%s)" % now["why"][:200]
        report(item["id"], "hold", "tailoring", why=why)
        tell("%s - %s: %s" % (item.get("title", ""), item.get("company", ""), why))
        log("[handoff] %s: %s" % (item["id"], why))
        return "hold", why
    if now["files"]:
        place_documents(item, now["files"])
        v["region"] = _region(now, v.get("region"))
    target = v.get("apply_url") or item["url"]
    if is_board(target):
        u, _how = employer_posting(dict(item, via_home=v.get("via_home", "")))
        if not u and item.get("session"):        # his button: say it now, do not wander about on a board for eight minutes
            why = "Not sent: only listed on %s - %s" % (urllib.parse.urlparse(target).netloc, _how)
            st_, why = ("board_only", why) if ONLY_HE.search(_how) else by_email(item, "board_only", why, str(v.get("jd") or ""), target)       # his order of 24 Dec: no form = a mail to the employer
            report(item["id"], "applied" if st_ == "applied" else "hold", "applying", why=why)
            tell("%s: %s - %s\n%s" % ({"applied": "SENT BY EMAIL", "emailed": "EMAILED"}.get(st_, "NOT SENT"), item.get("title", ""), item.get("company", ""), why))
            if st_ == "applied":
                return "applied", why
            log("[handoff] %s: %s" % (item["id"], why))
            return "board_only", why
        if u:
            report(item["id"], "working", "applying", line="employer's own posting (%s): %s" % (_how, u[:160]))
        target = u or target
    no = no_job(target, item.get("title", "")) if target != first else ""
    if no:
        return shut(no)
    remember_job(item, target)
    if item.get("session"):
        # A TICK SESSION IS A NORMAL RUN WITH HIM WATCHING (2026-12-23): the engine fills the form again with everything
        # it knows (his CV included - a saved page cannot give a file back), presses Submit, holds the captcha for his
        # tick and reads the site's answer. He ticks; nothing else.
        state, why = (run or apply)(dict(item, url=target, region=v.get("region", ""), via_home=v.get("via_home", ""), session=True))
        if state in MAIL_STATES:     # his button too, and a human check nobody ticked (his order, 26 Dec): what cannot be sent goes out as a mail
            state, why = by_email(item, state, why, str(v.get("jd") or ""), target)
        log("[%s] %s: %s - %s" % ("auto" if item.get("auto") else "ticks", item["id"], state, why))
        if item.get("auto"):                     # his button: he pressed it, so he hears how it ended
            tell("%s: %s - %s\n%s" % ({"applied": "SENT BY EMAIL" if why.startswith("Sent by email") else "SENT", "emailed": "EMAILED", "captcha": "NOT SENT, the human check was not ticked"}.get(state, "NOT SENT"),
                                      item.get("title", ""), item.get("company", ""), why))
        if state == "applied":
            report(item["id"], "applied", "applying", why=why)
        elif state == "captcha":                 # not ticked: the server puts it and the rest of the session back
            state = "needs_human"
            report(item["id"], "needs_human", "applying", why=why)
        else:
            state = {"skipped": "rejected", "paused": "qualified"}.get(state, "hold")
            report(item["id"], state, "applying", why=why)
        return state, why
    # 1 THE SAVED STATE FIRST (2026-12-14, his words: "the same state that it left the webpage ... not begin
    # from nothing"): the site session, the URL and the values of the page it stopped on.
    rs = (resume or resume_saved)(item)
    if rs.get("ok"):
        remember_job(item, rs.get("url", ""))
        how = "reopened where it stopped (%d value(s) put back%s)" % (
            rs.get("refilled", 0), ("; not found on the page now: " + ", ".join(rs["missed"][:4])) if rs.get("missed") else "")
        report(item["id"], "working", "applying", line="FINISH-IT-YOURSELF: " + how)
    else:
        # 2 nothing saved, or the site would not take the session back -> the engine refills it (no Submit)
        report(item["id"], "working", "applying", line="FINISH-IT-YOURSELF: the saved page could not be reopened (%s) - "
               "refilling the form from the start" % rs.get("why", "unknown"))
        job = dict(item, url=target, region=v.get("region", ""), via_home=v.get("via_home", ""), autosubmit="0")
        state, why = (run or apply)(job)
        if state == "applied":                   # the site confirmed while filling (he ticked + sent meanwhile)
            report(item["id"], "applied", "applying", why=why)
            return "applied", why
        if state in ("board_only", "skipped", "paused"):
            # nothing for him to finish: a board's sign-in (Indeed Apply) or he said skip/stop meanwhile
            report(item["id"], "hold" if state == "board_only" else "rejected" if state == "skipped" else "qualified",
                   "applying", why=why)
            tell("Not holding the live browser for %s - %s: %s" % (item.get("title", ""), item.get("company", ""), why))
            log("[handoff] %s: ended before the wait - %s" % (item["id"], why))
            return state, why
        how = "the saved page could not be reopened (%s), so everything we know was filled in again" % rs.get("why", "unknown")
    tell("READY FOR YOU: %s - %s\n%s. Finish it (captcha, anything missing, Submit) in the live "
         "browser:\nhttps://jobhw.org/novnc/live\nThen press 'I submitted it' on the job's screen. I wait %d min and touch "
         "nothing else meanwhile." % (item.get("title", ""), item.get("company", ""), how[0].upper() + how[1:], wait_s // 60))
    _flows()
    import confirm as CF
    t0, outcome, ended = time.time(), "", ""
    last_ask = -1e9
    while time.time() - t0 < wait_s:
        r = {}
        if time.time() - last_ask >= 20:          # his buttons are read every 20 s
            last_ask = time.time()
            publish_current(item, [])             # the bot knows the job on screen ("reject this job")
            r = report(item["id"], "working", "applying", line="waiting for you in the live browser (%d min left)"
                       % max(0, (wait_s - (time.time() - t0)) // 60))
        stop = str((r or {}).get("stop") or "")
        # EVERY WAY OUT, said in the log (2026-12-14: the wait ignored Stop and a newer hand-off)
        if stop.startswith("handoff:"):
            outcome = stop.split(":", 1)[1]
            ended = {"submitted": "you pressed 'I submitted it'", "gave_up": "you pressed 'Stop waiting'",
                     "superseded": "you handed off another job", "stopped": "you stopped the search"}.get(outcome, stop)
            break
        if stop in ("skipped", "stopped"):
            outcome, ended = "gave_up", ("you skipped it" if stop == "skipped" else "you stopped the search")
            break
        if r and r.get("ok") is False:
            outcome, ended = "gave_up", "the job is no longer this worker's (%s)" % str(r.get("why", ""))[:80]
            break
        c = control()
        if c in ("skip", "pause"):
            outcome, ended = "gave_up", ("you said skip on Telegram" if c == "skip" else "you said stop on Telegram")
            break
        try:
            for url, html in (pages() if pages else _live_pages()):
                if _item_for(url) == item["id"]:
                    hit, ev = CF.page_confirmed(html, url)
                    if hit:
                        outcome, why = "site", "the site confirmed it on the live page: %s" % ev[:100]
                        break
        except Exception as e:
            log("[warn] handoff: could not read the live page (%s)" % type(e).__name__)
        if outcome:
            break
        sleep(10)
    clear_current()
    if outcome in ("submitted", "site"):
        why = why if outcome == "site" else "you submitted it yourself in the live browser"
        report(item["id"], "applied", "applying", why=why)
        log("[handoff] %s: APPLIED (%s)" % (item["id"], why))
        return "applied", why
    if outcome == "gave_up" and not ended:
        ended = "you pressed 'Stop waiting'"
    why = ("stopped waiting: %s" % ended) if outcome and outcome != "site" else \
        "nobody finished it in the live browser within %d min - the filled form was left open" % (wait_s // 60)
    report(item["id"], "needs_human", "applying", why=why)
    log("[handoff] %s: %s" % (item["id"], why))
    return "needs_human", why


def one(item: dict, profile: str) -> None:
    """Run - or RESUME - this job's graph. A thread interrupted mid-way (crash, reboot) continues at
    the node it was in; a finished thread starts again from the top (a re-claimed failed attempt)."""
    remember_job(item, _APPLY_TARGET.get(item.get("url", ""), ""))
    app = graph()
    cfg = {"configurable": {"thread_id": item["id"]}, "recursion_limit": 40}
    log("[job]", item["title"], "-", item["company"], item["url"])
    st = app.get_state(cfg)
    if st and st.next:
        report(item["id"], "working", "", line="resuming the graph at node %s" % ",".join(st.next))
        app.invoke(None, cfg)
    else:
        app.invoke({"item": item, "profile": profile, "apply_tries": 0, "outcome": "", "cached": reusable(st, item)}, cfg)


CACHE_KEYS = ("jd", "apply_url", "blocked", "score", "why", "job_id", "files", "region", "via_home")


def reusable(st, item=None) -> dict:
    """PURE-ish. A job re-claimed after a hold (captcha, a question, a pause) already paid for its fetch,
    its qualifier verdict and its tailored documents; re-doing them cost minutes per re-claim (2026-12-11).
    Reused ONLY when the previous run got as far as TAILORED documents - a run that stopped earlier
    (e.g. a rejection re-queued for a newer qualifier) starts from the top."""
    v = dict(getattr(st, "values", None) or {}) if st else {}
    if (item or {}).get("retailor"):
        # THE REPAIR (2026-12-19): its documents are the bad ones and its verdict is from an older qualifier -
        # fetched again, scored again, tailored again. Nothing from the previous run is reused.
        return {}
    if (item or {}).get("phase") in ("apply", "tailor") and v.get("jd") and v.get("score") and v.get("outcome") == "screened":
        # SCREENED EARLIER IN THIS RUN: its posting and its score are reused - never fetched or scored twice
        # (and documents it already had are kept: re-queued after a hold, it must not be tailored twice)
        keys = ("jd", "apply_url", "blocked", "score", "why", "via_home", "job_id", "files", "region")
        return dict({k: v[k] for k in keys if k in v}, screened=True)
    if not (v.get("job_id") and v.get("files") and v.get("jd")):
        return {}
    return {k: v[k] for k in CACHE_KEYS if k in v}


UPLOAD_KINDS = ("worker", "graph", "engine", "events", "chromium", "stagehand", "telegram", "all", "answers", "answers_json",
                "improve", "improve_jobs", "tailscale", "candidate", "failures")
# where each one lives inside this container (the host watchdog writes chromium/stagehand/telegram/all)
_LOG_PATH = {"events": lambda: os.getenv("EVENTS_LOG", os.path.join(OUT, "events.jsonl")),
             # the candidate.md the engine answers every form from, as it is on the twin RIGHT NOW
             "candidate": lambda: PROFILE}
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


def answers_text(db: str = "") -> str:
    """WHAT THE AUTOPILOT HAS LEARNED (2026-12-12, his question: "is this file updated all the time or is it
    a dumb static file?"). candidate.md is HIS file and is never rewritten by a program; every answer he
    gives on Telegram (and every one a site accepted) goes to memory.sqlite. This prints that store, so he
    can read it on Job Scout like any other log. Passwords are never in it (learned.is_secret refuses them)."""
    import sqlite3
    db = db or os.getenv("JHW_MEMORY", os.path.join(OUT, "memory.sqlite"))
    out = ["# Answers the autopilot has LEARNED (memory.sqlite) - used on every form, after candidate.md",
           "# question | answer | source | confirmed by a site | times used | last used (UTC) | scope"]
    try:
        c = sqlite3.connect(db, timeout=5)
        try:
            rows = c.execute("SELECT question, answer, source, confirmed, uses, last_ts, scope FROM answers "
                             "ORDER BY last_ts DESC LIMIT 500").fetchall()
        finally:
            c.close()
    except Exception as e:
        return "\n".join(out + ["# the store could not be read: %s - NOT 'no answers'" % type(e).__name__]) + "\n"
    for q, a, src, conf, uses, ts, scope in rows:
        out.append("%s | %s | %s | %s | %s | %s | %s" % (
            str(q)[:160], redact(str(a))[:300], src, "yes" if conf else "no", uses,
            time.strftime("%Y-%m-%d %H:%M", time.gmtime(ts or 0)), scope))
    out.append("# %d answer(s)" % len(rows))
    return "\n".join(out) + "\n"


def answers_json(db: str = "") -> str:
    """The same store as answers_text, as JSON for `python ship.py` (learned_sync.py), which merges it
    into candidate.md `## learned_answers`. His answers and site-confirmed ones only; never a secret."""
    import sqlite3
    db = db or os.getenv("JHW_MEMORY", os.path.join(OUT, "memory.sqlite"))
    try:
        c = sqlite3.connect(db, timeout=5)
        try:
            rows = c.execute("SELECT question, answer, source, confirmed, last_ts FROM answers "
                             "WHERE source='human' OR confirmed=1 ORDER BY last_ts").fetchall()
        finally:
            c.close()
    except Exception as e:
        return json.dumps({"ok": False, "why": type(e).__name__, "answers": []})
    return json.dumps({"ok": True, "answers": [{"question": q, "answer": a, "source": src, "confirmed": bool(cf),
                                                "ts": ts} for q, a, src, cf, ts in rows if redact(str(a)) == str(a)]})


def _uploader():
    while True:
        if HOME_PROXY and home_due():          # also while a long form is being filled (28 Dec 2026)
            try:
                report_home()
            except Exception as e:
                log("[warn] home bridge report failed: %s" % type(e).__name__)
        time.sleep(UPLOAD_EVERY_S)
        try:
            os.makedirs(LOGS, exist_ok=True)
            with open(os.path.join(LOGS, "answers.log"), "w", encoding="utf-8") as fh:
                fh.write(answers_text())
            with open(os.path.join(LOGS, "answers_json.log"), "w", encoding="utf-8") as fh:
                fh.write(answers_json())
            _flows()
            import improve as IMP
            _rows = IMP.load(OUT)
            with open(os.path.join(LOGS, "improve.log"), "w", encoding="utf-8") as fh:
                fh.write(IMP.ledger_text(_rows))
            with open(os.path.join(LOGS, "improve_jobs.log"), "w", encoding="utf-8") as fh:
                fh.write(IMP.jobs_text(_rows))
        except Exception as e:
            print("[warn] answers export: %s" % type(e).__name__, flush=True)
        try:
            upload_logs()
        except Exception as e:
            print("[warn] log uploader: %s" % type(e).__name__, flush=True)


def scrub_logs() -> int:
    """Passwords typed before redact() existed are still in the logs on this disk - and each upload
    sends them to jobhw.org again. Rewrite them once, in place, at start. -> files changed."""
    import glob
    n = 0
    for f in glob.glob(os.path.join(LOGS, "*.log")) + glob.glob(os.path.join(OUT, "autopilot-*.log")):
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                old = fh.read()
            new = redact(old)
            if new != old:
                with open(f, "w", encoding="utf-8") as fh:
                    fh.write(new)
                n += 1
        except OSError:
            continue
    return n


LOOP_STALL_S = int(os.getenv("JHW_LOOP_STALL_S", "600"))   # the claim loop must tick at least this often
_TICK = {"t": time.time(), "in_job": False}


def _dump_stacks() -> str:
    """Every thread's stack, as text - what a stuck process is actually waiting on."""
    import traceback
    names = {t.ident: t.name for t in threading.enumerate()}
    out = []
    for tid, fr in sys._current_frames().items():
        out.append("--- thread %s (%s)" % (names.get(tid, "?"), tid))
        out.extend(l.rstrip() for l in traceback.format_stack(fr)[-8:])
    return "\n".join(out)


def _loop_watchdog(stall_s=None, now=None, exit_=None, sleep=None) -> None:
    """THE LOOP MUST TICK (2026-12-12: he pressed Resume, nothing was claimed, and the worker's log said
    nothing for 14 minutes - stuck and idle looked the same). Outside a job the loop ticks every ~10 s;
    if it has not ticked for LOOP_STALL_S, the stacks of EVERY thread go to the log (what it was waiting
    on) and the process exits - docker's restart policy brings a fresh worker in seconds. A job has its
    own no-progress watchdog, so a long application is never killed by this one."""
    stall_s, now = stall_s or LOOP_STALL_S, now or time.time
    exit_, sleep = exit_ or os._exit, sleep or time.sleep
    while True:
        sleep(30)
        age = now() - _TICK["t"]
        if not _TICK["in_job"] and age > stall_s:
            log("[ERR] the claim loop has not ticked for %ds - every thread's stack follows, then a restart" % age)
            for ln in _dump_stacks().splitlines():
                log("  " + ln)
            exit_(3)
            return


KIT_OWNER = os.path.join(OUT, "kit_owner")


def write_kit(k: dict, out=None, userdata=None, templates=None) -> str:
    """A slot's leaseholder facts -> candidate.md + resume_data.json in the slot's OWN folders. ONE person
    per container life: a kit for a different owner than the one already written REFUSES (the host
    agent wipes the slot between leases, so a second owner here means the wipe did not happen).
    -> 'written' | 'same' | 'none' | 'refused'."""
    out = out or OUT
    userdata = userdata or os.path.dirname(PROFILE)
    templates = templates or os.path.dirname(os.getenv("JHW_DATA", "/agent/templates/resume_data.json"))
    owner = str((k or {}).get("owner") or "")
    if not owner:
        return "none"
    mark = os.path.join(out, "kit_owner")
    try:
        prev = open(mark, encoding="utf-8").read().strip()
    except OSError:
        prev = ""
    if prev and prev != owner:
        return "refused"
    cand = os.path.join(userdata, "candidate.md")

    def _body() -> str:
        # THEIR whole profile from jobhw.org (profiles.render_candidate_md: onboarding + every learned answer
        # + standing rules), then their own baseline resume/cover. Without it the slot knew a name and an email.
        md = str(k.get("candidate_md") or "").strip()
        head = (md + "\n\n") if md else ("# Candidate profile - written by the standby pool from THIS user's own upload\n\n"
                                         "## contact\n- email: %s\n\n" % k.get("email", ""))
        body = head + "## baseline_resume\n%s\n" % k.get("resume", "")
        if k.get("cover"):
            body += "\n## baseline_cover_letter\n%s\n" % k["cover"]
        return body
    if prev == owner and os.path.isfile(cand):
        # SAME person: their profile may have grown since (onboarding, an answer in the site chat) - refresh it
        new = _body()
        try:
            same = open(cand, encoding="utf-8").read() == new
        except OSError:
            same = False
        if same or not k.get("candidate_md"):
            return "same"
        with open(cand, "w", encoding="utf-8") as fh:
            fh.write(new)
        return "updated"
    name = str(k.get("name") or "").strip()
    first, _, last = name.partition(" ")
    os.makedirs(userdata, exist_ok=True)
    os.makedirs(templates, exist_ok=True)
    with open(cand, "w", encoding="utf-8") as fh:
        fh.write(_body())
    data = {"meta": {"source": "standby pool kit"},
            "basics": {"name": name, "legal_name": name, "first": first, "last": last, "email": k.get("email", "")},
            "summary": "", "skills": [], "experience": [], "education": [], "certifications": []}
    with open(os.path.join(templates, "resume_data.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    with open(mark, "w", encoding="utf-8") as fh:
        fh.write(owner)
    return "written"


def learn_sync(force: bool = False) -> bool:
    """EVERY ANSWER, EVERYWHERE (2026-12-14): push what a person answered / a site confirmed to the owner's
    profile on jobhw.org, pull what they answered anywhere else (site chat, onboarding, another slot) into
    memory.sqlite + rules.json. flows/learnsync.py; at most once a minute; never raises."""
    try:
        _flows()
        import learnsync
        return learnsync.tick(call, log=lambda *a: log(" ".join(str(x) for x in a)), force=force)
    except Exception as e:
        log("[warn] learn sync: %s: %s" % (type(e).__name__, str(e)[:120]))
        return False


def sync_kit(fetch=None) -> str:
    """Slots only: fetch the leaseholder's kit and write it. A refused kit stops this process - docker
    does not get to reuse it for someone else; the host agent wipes it."""
    if not SLOT:
        return "main"
    k = (fetch or (lambda: call("/api/autopilot/worker/kit")))()
    r = write_kit(k)
    if r != "refused":
        member(k)
    if r == "refused":
        log("[ERR] this slot already worked for another user and was not wiped - refusing to continue")
        os._exit(5)
    if r == "written":
        log("[i] standby slot %s: working for a new user (their own resume, nothing of anyone else's)" % SLOT)
    return r


def loop() -> None:
    if not TOKEN:
        sys.exit("[ERR] AUTOPILOT_TOKEN is not set - the worker cannot talk to jobhw.org")
    t_start = time.time()
    threading.Thread(target=_loop_watchdog, daemon=True, name="loop-watchdog").start()
    last_idle = None

    def _scrub():
        # HOUSEKEEPING NEVER DELAYS THE FIRST CLAIM (2026-12-12): this reads EVERY log in full, and
        # engine.log only grows - on the release check the restarted worker did not reach jobhw.org for
        # 240 s. It runs beside the loop now and says how long it took.
        t = time.time()
        log("[i] scrubbed passwords out of %d existing log file(s) in %.0fs" % (scrub_logs(), time.time() - t))
    threading.Thread(target=_scrub, daemon=True).start()
    try:
        report_home()                         # once at start, so Job Scout can say "not configured" too
    except Exception as e:
        log("[warn] home bridge report failed: %s" % type(e).__name__)
    if not SLOT:                                  # a slot never writes into HIS log store
        threading.Thread(target=_uploader, daemon=True).start()
    backoff = IDLE_S
    while True:
        _TICK["t"] = time.time()
        # A SLOT BOOTS WITH NO candidate.md (2026-12-15: "worker: never seen", the slot stuck in 'starting',
        # 92 jobs at 0%). The kit IS where its profile comes from, but sync_kit ran only AFTER the profile was
        # read - so a fresh slot failed the read, slept 300 s, and never once asked for its kit. Kit FIRST.
        if SLOT:
            try:
                sync_kit()
            except Exception as e:
                log("[warn] standby slot %s: kit not fetched yet (%s: %s) - retrying in 15 s"
                    % (SLOT, type(e).__name__, str(e)[:100]))
                time.sleep(15)
                continue
        try:
            profile = open(PROFILE, encoding="utf-8").read()
            try:
                # HIS PROJECT LIST goes FIRST (the qualifier reads the first 14k chars): it is what proves
                # a banking-IT or payments role is his field (2026-12-11)
                with open(PORTFOLIO, encoding="utf-8") as fh:
                    profile = fh.read() + "\n\n" + profile
            except OSError:
                pass
        except OSError as e:
            # a slot whose lease has no owner yet has no profile either: ask again soon, never 5 minutes later
            log("[ERR] cannot read the profile", PROFILE, type(e).__name__,
                "- a standby slot waits for its kit" if SLOT else "")
            time.sleep(15 if SLOT else 300)
            continue
        learn_sync()                              # his/their answers <-> jobhw.org (also in a slot)
        try:
            if process_followups():
                log("[i] answers arrived for a parked job - it is back in the queue")
        except Exception as e:
            log("[warn] follow-ups: %s: %s" % (type(e).__name__, str(e)[:100]))
        try:
            n_live = live_confirm()           # a form he finished himself in noVNC (the live page's thank-you)
            if n_live:
                log("[i] live: %d card(s) moved to APPLIED - you finished them in the browser" % n_live)
        except Exception as e:
            log("[warn] live confirmation: %s: %s" % (type(e).__name__, str(e)[:100]))
        try:
            n_pm = postmortem()               # every saved page re-read once for the site's thank-you
            if n_pm:
                log("[i] postmortem: %d card(s) moved to APPLIED from the saved page" % n_pm)
        except Exception as e:
            log("[warn] postmortem: %s: %s" % (type(e).__name__, str(e)[:100]))
        if HOME_PROXY and home_due():
            try:
                report_home()                 # Job Scout shows whether the bridge carries traffic home
            except Exception as e:
                log("[warn] home bridge report failed: %s" % type(e).__name__)
        if release_running() and not _PF["why"]:
            _TICK["t"] = time.time()
            say_on_screen("A new version is being tested on this server. Electronic opens the next job when that is over (about 10 minutes).")
            call_quiet("/api/autopilot/worker/heartbeat", {"worker": NAME, "note": "waiting: a new version is being tested on the server (about 10 min)"})
            time.sleep(20)
            continue
        if preflight():
            _TICK["t"] = time.time()
            call_quiet("/api/autopilot/worker/heartbeat", {"worker": NAME, "note": "waiting: " + _PF["why"]})
            time.sleep(preflight_wait())
            continue
        try:
            _done = _keep()[0].finish(OUT)
            if _done:
                log(_done)
                tell(_done)
        except Exception as e:
            log("[warn] canary: %s: %s" % (type(e).__name__, str(e)[:100]))
        try:
            ask_batch()
        except Exception as e:
            log("[warn] the question list: %s: %s" % (type(e).__name__, str(e)[:100]))
        try:
            got = call("/api/autopilot/worker/claim", {"worker": NAME, "fresh": bool(t_start), "note": "letters", "why": "web search"})
            backoff = IDLE_S
            if t_start:
                log("[i] first claim reached jobhw.org %.0fs after the worker started" % (time.time() - t_start))
                t_start = 0
        except Exception as e:
            log("[warn] jobhw.org unreachable:", type(e).__name__, str(e)[:100], "- retrying in", backoff, "s")
            time.sleep(backoff)
            # CAPPED AT 60 s (2026-12-13): it grew to 900, so a worker that met ONE outage could sleep
            # through the whole 240 s release check - which is why that check used to `docker restart` it.
            backoff = min(backoff * 2, BACKOFF_MAX_S)
            continue
        item = got.get("item")
        if item:
            _EPOCH[item["id"]] = int(item.get("epoch") or 0)
        if item and item.get("phase") != "mail":
            ask_baseline_once(item)
        _rt = (item or got).get("route")
        if _rt in ("auto", "home", "server") and _rt != _ROUTE["mode"]:
            _ROUTE["mode"] = _rt
            log("[i] route: %s (Job Scout switch)" % {"auto": "server address, your home IP only for sites that refuse it",
                                                      "home": "your home IP (Tailscale) for every site",
                                                      "server": "the server's address only"}[_rt])
        try:
            apply_chrome_route()             # BETWEEN jobs only: a route change restarts the live browser
        except Exception as e:
            log("[warn] live browser route: %s: %s" % (type(e).__name__, str(e)[:100]))
        if not item:
            idle = str(got.get("idle") or "the server gave no reason (an older jobhw.org)")
            m = re.search(r"WAITING FOR YOUR SEND: (\d+)", idle)
            if m and idle != last_idle:           # said when it changes; tell() keeps it to once a day. It was logged every 10 seconds
                tell("%s repaired applications are ready and wait for your word. Reply 'send' and they go out, best score first." % m.group(1))
            if idle != last_idle:                 # logged on CHANGE: a measured idle, never 6 lines a minute
                log("[i] nothing to claim: %s" % idle)
                last_idle = idle
            try:
                call("/api/autopilot/worker/heartbeat", {"worker": NAME, "note": "idle"})
            except Exception:
                pass
            say_on_screen("Nothing is open right now. Electronic is waiting for the next job: " + re.sub(r"\s+", " ", idle)[:300])
            time.sleep(IDLE_S)
            continue
        if item.get("phase") == "improve" and not prepare_improve(item, profile):
            continue                              # parked: waiting for HIS answers (Telegram)
        last_idle = None
        _TICK["in_job"] = True
        try:
            if item.get("phase") == "mail":
                letters(item)
                continue
            if item.get("phase") == "handoff":
                if handoff(item)[0] != "needs_human" or not item.get("session"):   # his own finish, or his tick
                    tick_done(item["id"])
                continue
            one(item, profile)
            _JOBS_DONE[0] += 1
            if RECYCLE_EVERY and _JOBS_DONE[0] % RECYCLE_EVERY == 0:
                log("[i] recycling Chrome after %d jobs (leak hygiene)" % _JOBS_DONE[0])
                reset_browser()
        except Exception as e:                    # ONE JOB'S FAILURE NEVER STOPS THE WORKER
            why = "%s: %s" % (type(e).__name__, str(e)[:200])
            log("[ERR] job failed:", why)
            report(item["id"], "working", "", why, line="error, will be retried: %s" % why)
            if site_down(e):
                wait_site()
        finally:
            _TICK["in_job"] = False
            _TICK["t"] = time.time()


if __name__ == "__main__":
    loop()
