"""THE CAPTCHA, END TO END (2026-12-23). What the logs showed, and what is RUN here with fakes (no browser, no network):
  1  the saved page is THIS job's page or nothing - four jobs in a row had been saved with an old form;
  2  a check with nothing on the screen to tick never rings him; a real one is held, and after his tick Submit is pressed
     once more by the engine;
  3  a tick session is a normal run with him watching: the engine fills, submits and holds; he only ticks;
  4  'Finish it myself': no model may press Submit.
Nothing here solves, skips or fakes a human check, and no test may start to.
"""
import asyncio
import json
import os
import sys
import tempfile
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_captcha_")
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, JHW_OUT_DIR=TMP, JHW_HOME_PROXY="http://bridge:1055", EVENTS_LOG=os.path.join(TMP, "e.jsonl"))
for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "JHW_SLOT", "JHW_AUTOSUBMIT", "JHW_ITEM_ID"):
    os.environ.pop(k, None)
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent")]
try:
    import playwright.async_api  # noqa: F401
except Exception:
    a_, b_ = types.ModuleType("playwright"), types.ModuleType("playwright.async_api")
    b_.async_playwright, b_.TimeoutError, a_.async_api = None, TimeoutError, b_
    sys.modules.update({"playwright": a_, "playwright.async_api": b_})
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:260]) if d != "" else ""))
    if not c:
        FAILS.append(m)


print("[1] the saved page")
import snapshot as SN  # noqa: E402
P = lambda u: types.SimpleNamespace(url=u)  # noqa: E731
old, mine = P("https://jobs.ashbyhq.com/blp-digital/1/application"), P("https://apply.workable.com/turing/j/5/apply/")
ck(SN.right_page([mine, old], "apply.workable.com") is mine, "the page of this job's site, not the newest tab")
ck(SN.right_page([old, P("about:blank")], "apply.workable.com") is None, "ANOTHER JOB'S FORM IS NEVER SAVED IN ITS PLACE")
ck(SN.right_page([P("https://careers.acme.co.uk/x")], "jobs.acme.co.uk") is not None and SN.right_page([old]) is old, "same employer site on another sub-domain; no hint = the last page")


class Ctx:
    async def storage_state(self):
        return {"cookies": [{"name": "s", "domain": ".workable.com"}, {"name": "x", "domain": ".other.com"}], "origins": []}


class Live:
    url, context = mine.url, Ctx()

    async def evaluate(self, js, a=None):
        return {"url": self.url, "missing": [], "errors": [], "filled": [{"label": "Email", "type": "email", "value": "a@b.c"}]}

    async def screenshot(self, **k):
        return b"png"

    async def content(self):
        return "<html>mine</html>"


ck(asyncio.run(SN.take_live(Live(), "x")) == {}, "no job id: nothing is written")
os.environ["JHW_ITEM_ID"] = "it-1"
f = asyncio.run(SN.take_live(Live(), "captcha after Submit"))
os.environ.pop("JHW_ITEM_ID")
ck(f.get("by") == "engine" and sorted(os.listdir(f["dir"])) == ["form.json", "page.html", "screen.png", "session.json"], "the engine saves its own page", f.get("dir"))
ck([c["name"] for c in json.load(open(os.path.join(f["dir"], "session.json")))["cookies"]] == ["s"], "only that site's cookies are kept")
import autopilot_worker as w  # noqa: E402
w.OUT = TMP
asked = []
SN.take = lambda *a, **k: asked.append(a[4]) or {}
w._RUN_T0["it-1"] = time.time() - 60
ck(w.take_page("cdp", TMP, "it-1", "r", "apply.workable.com").get("url") == mine.url and not asked, "the worker uses what the engine saved in THIS run")
w._RUN_T0["it-1"] = time.time() + 60
ck(w.take_page("cdp", TMP, "it-1", "r", "apply.workable.com") == {} and asked == ["apply.workable.com"], "a page saved by an earlier run is not this run's page")

print("[2] Submit and the check")
import llm_driver as LD  # noqa: E402
LD.SNAP = None


class Site:
    """after Submit: answers[n] is what the page shows on the n-th look; the last one stays."""
    url = "https://jobs.lever.co/a/1/apply"

    def __init__(self, answers, bot=""):
        self.a, self.n, self.bot, self.presses, self.clock = answers, 0, bot, 0, 0.0

    async def evaluate(self, js, arg=None):
        if js == LD.SUBMIT_JS:
            self.presses += 1
            return {"ok": True, "label": "Submit application"}
        if js == LD.AFTER_SUBMIT_JS:
            v = self.a[min(self.n, len(self.a) - 1)]
            self.n += 1
            return dict({"body": "Apply", "open": True, "refused": [], "captcha": False, "ticked": False, "url": self.url}, **v)
        if js == LD.SILENT_BOT_JS:
            return {"why": self.bot, "said": ""}
        return ""

    async def wait_for_load_state(self, *a, **k):
        return None

    async def wait_for_timeout(self, ms):
        self.clock += ms / 1000.0


def press(site, wait=300):
    out, r, real, rt = [], {"actions": []}, print, LD.time
    LD.SUBMIT_WAIT_S = wait
    LD.time = types.SimpleNamespace(time=lambda: site.clock, sleep=lambda s: None, strftime=time.strftime)
    LD.print = lambda *a, **k: out.append(" ".join(str(x) for x in a))
    try:
        ok = asyncio.run(LD._submit(site, r))
    finally:
        LD.time, LD.print = rt, real
    return ok, "\n".join(out)


THANKS = {"body": "Thank you for applying!", "open": False}
s = Site([{"captcha": True}, {"captcha": True}, {"captcha": True, "ticked": True}, {"captcha": False, "ticked": True}, THANKS])
ok, log = press(s)
ck(ok and s.presses == 2 and "pressing Submit again" in log, "he ticks: the engine presses Submit once more and reads the thank-you", (s.presses, ok))
s = Site([{"captcha": True}, {"captcha": True, "ticked": True}, THANKS])
ok, log = press(s)
ck(ok and s.presses == 1, "the site goes on by itself after the tick: Submit is not pressed twice", s.presses)
s = Site([{"captcha": True}])
ok, log = press(s, 25)
ck(not ok and s.presses == 1 and s.clock < 40 and w.CAPTCHA.search(log), "nobody ticks: held for the time given, never pressed again, and the worker recognises it", (s.clock, s.presses))
s = Site([{}], "a turnstile check is loaded")
ok, log = press(s)
ck(not ok and s.clock < 45 and not any(w.CAPTCHA.search(x) for x in log.splitlines()), "a check is loaded but NOTHING is on the screen: 30 s for the site, his phone does not ring", s.clock)
s = Site([{}, {}, THANKS], "a turnstile check is loaded")
ck(press(s)[0], "...and a late thank-you is seen")
s = Site([{}, {}, {"captcha": True}, THANKS], "a recaptcha check is loaded")
ck(press(s)[0], "...and a challenge that does come up is held for him")
s = Site([{}], "the page says: are you a robot")
ck("BLOCKED" in press(s, 10)[1], "the site's own words 'are you a robot' are still his to answer")
ck("size=invisible|checkbox-invisible" in LD.AFTER_SUBMIT_JS and "fs.find(seen)" in LD.PRESENT_CAPTCHA_JS, "the badge of an invisible check is not a captcha; the VISIBLE frame is brought to the middle")
src = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
ck(src.index("if a == \"click\" and not AUTOSUBMIT and CF is not None and CF.SUBMIT_RX.search") < src.index("await page.click(sel)"), "'Finish it myself': a model's click on Submit is refused before any click")

print("[3] the tick session")
eng = os.path.join(TMP, "eng.py")
w.AGENT, w._chat_pump = eng, None
reps, told = [], []
w.report = lambda i, st="working", stage="", why="", **k: reps.append((st, why)) or {"ok": True, "go": True}
w.tell, w.publish_current, w.clear_current, w.control = told.append, (lambda *a: None), (lambda: None), (lambda: "")
w.call = lambda *a, **k: {}
IT = {"id": "it-s", "url": "https://jobs.lever.co/a/1", "title": "PM", "company": "Acme"}


def engine(body):
    open(eng, "w", encoding="utf-8").write("import os, time\nprint('ENV', os.environ.get('JHW_SUBMIT_WAIT_S'), os.environ.get('JHW_ITEM_ID'), "
                                           "repr(os.environ.get('JHW_BROWSER_PROXY')), os.environ.get('JHW_AUTOSUBMIT'), flush=True)\n" + body)


w.CHECK_AWAY_S = 2
w.he_is_here = lambda now=None: False
engine("print('BLOCKED: the site shows a captcha / human check after Submit', flush=True)\ntime.sleep(7)\nprint('[OK] Application SUBMITTED', flush=True)\n")
st, why = w.apply(dict(IT))
ck(st == "captcha" and not told, "nobody there: parked after CHECK_AWAY_S, no message", (st, told))
st, why = w.apply(dict(IT, session=True))
ck(st == "applied" and len(told) == 1 and "TICK NEEDED" in told[0] and "4 min" in told[0], "in a session the same page is held for him, and his tick finishes it", (st, told))
elog = open(os.path.join(TMP, "autopilot-it-s.log"), encoding="utf-8").read()
ck("ENV 2 it-s" in elog and "ENV 240 it-s" in elog, "the engine gets the same waiting time and the job's id", elog[:120])
w._ROUTE["mode"] = "home"
engine("print('[OK] Application SUBMITTED', flush=True)\n")
w.apply(dict(IT, id="it-h1"))
os.makedirs(os.path.dirname(w.CHROME_PROXY_FILE), exist_ok=True)
w.CHROME_PROXY_FILE = os.path.join(TMP, "chrome_proxy")
open(w.CHROME_PROXY_FILE, "w").write(w.HOME_PROXY)
w.apply(dict(IT, id="it-h2"))
rd = lambda i: open(os.path.join(TMP, "autopilot-%s.log" % i), encoding="utf-8").read()  # noqa: E731
ck("'http://bridge:1055'" in rd("it-h1") and "''" in rd("it-h2"), "Chrome already leaves through his PC: the job runs in the window that stays open", (rd("it-h1")[:60], rd("it-h2")[:60]))
w._ROUTE["mode"] = "auto"

runs = []
w.graph = lambda: types.SimpleNamespace(get_state=lambda c: types.SimpleNamespace(values={"region": "US"}))
w._language_veto, w.is_board = (lambda *a: ""), (lambda u: False)
w.by_email = lambda it, state, why, *a, **k: (state, why)      # the mail has its own test: test_plan_b [6]
for out, want in ((("applied", "the site confirmed it"), "applied"), (("captcha", "Waiting for your tick: x"), "needs_human"), (("stuck", "s"), "hold"), (("skipped", "s"), "rejected")):
    reps.clear()
    r = w.handoff(dict(IT, session=True), run=lambda j: runs.append(j) or out, resume=lambda i: 1 / 0)
    ck(r[0] == want and reps[-1] == (want, out[1]), "session: engine says %s -> %s" % (out[0], want), (r, reps[-1:]))
ck(all(j["session"] and "autosubmit" not in j and j["region"] == "US" for j in runs), "the engine itself submits; nothing is reopened from a saved page (it has no CV in it)")

print("\n%s" % ("FAILED: %s" % FAILS if FAILS else "ALL OK"))
sys.exit(1 if FAILS else 0)
