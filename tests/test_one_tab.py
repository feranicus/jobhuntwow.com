"""ONE JOB, ONE TAB (2026-12-25, Open Cosmos). "Apply" opened the employer's page in a new tab; the engine never looked there, pressed ten times and
drifted to another job of the same company. And the hourly mail said nothing about failures that were still open. No network, no browser."""
import asyncio
import os
import sys
import tempfile
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_tab_")
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, EVENTS_LOG=os.path.join(TMP, "e.jsonl"), JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), JHW_ASK_DIR=os.path.join(TMP, "asks"),
                  JHW_JOB_TITLE="Project Manager, Software Engineering")
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"), ROOT]
try:
    import playwright.async_api  # noqa: F401
except Exception:
    a_, b_ = types.ModuleType("playwright"), types.ModuleType("playwright.async_api")
    b_.async_playwright, b_.TimeoutError, a_.async_api = None, TimeoutError, b_
    sys.modules.update({"playwright": a_, "playwright.async_api": b_})
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:400]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


import tabs as T  # noqa: E402
PM = "Project Manager, Software Engineering"
BOARD = "https://jobsbylevel.com/jobs/project-manager-at-acme"
FORM = "https://acme.pinpointhq.example/en/postings/1"

print("[1] another job is recognised by its headline")
ck(T.other_job(PM, ["Head of Product, Satellite Imagery"]) != "", "another title of the same company")
ck(T.other_job("PM", ["Project Manager"]) == "", "a one-word title is no evidence against a page")
for h in ([PM], ["Project Manager Software Engineering (m/w/d)"], ["Apply now"], ["Acme Space"], [], ["Software Project Manager"]):
    ck(T.other_job(PM, h) == "", "not another job: %s" % h)


class Page:
    def __init__(self, ctx, url, heads=()):
        self.ctx, self.url, self.heads, self.closed, self.context = ctx, url, list(heads), False, ctx
        ctx.pages.append(self)

    async def evaluate(self, js, *a):
        return self.heads if js == T.HEAD_JS else None

    async def wait_for_timeout(self, ms):
        pass

    async def wait_for_load_state(self, *a, **k):
        pass

    async def bring_to_front(self):
        pass

    def set_default_timeout(self, ms):
        pass

    def is_closed(self):
        return self.closed

    async def close(self):
        self.closed = True
        self.ctx.pages.remove(self)


def press(url, heads=(), label="Apply on Acme", filled=False, n=1, on=PM):
    ctx = types.SimpleNamespace(pages=[])
    old = Page(ctx, BOARD, [on])
    before = list(ctx.pages)
    for _ in range(n):
        Page(ctx, url, heads)
    got, say = asyncio.run(T.follow(ctx, old, before, label, PM, filled, log=lambda *_: None))
    return ctx, old, got, say


print("[2] the click is followed")
ctx, old, got, say = press(FORM, [PM], n=3)
ck(got.url == FORM and len(ctx.pages) == 1 and old.closed, "the engine goes on in the new tab and exactly one tab is left", [p.url for p in ctx.pages])
ctx, old, got, say = press("https://acme.pinpointhq.example/en/postings/2", ["Head of Product, Satellite Imagery"], on="Head of Product, Satellite Imagery")
ck(got is old and len(ctx.pages) == 1 and "ANOTHER JOB" in say, "a tab with another job is closed and the engine is told", say)
ctx, old, got, say = press(FORM, ["Softwareentwicklung Projektleiter"])
ck(got.url == FORM, "the Apply link of his own posting is followed even when the employer names the job in another language", say)
ctx, old, got, say = press("https://acme.example/how-we-hire", ["How we hire"], label="How we hire", filled=True)
ck(got is old and len(ctx.pages) == 1 and not old.closed, "a link beside a half-filled form never takes him away from it", say)
ctx, old, got, say = press(FORM, [PM], label="Apply on Acme", filled=True)
ck(got.url == FORM and not old.closed, "a tab in which something was typed is never closed")
ctx, old, got, say = press("https://acme.example/privacy", [], label="Privacy")
ck(got is old and len(ctx.pages) == 1, "a privacy page is closed")
ctx, old, got, say = press(FORM, n=0)
ck(got is old and say == "", "no new tab: nothing changes")

print("[3] the driver itself, with a click that opens a tab")
import llm_driver as D  # noqa: E402


class Live(Page):
    """The board page and the employer's page; `run()` sees them through its own calls."""
    clicks = 0
    shots = []

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.main_frame, self.frames = self, []

    async def goto(self, url, **k):
        self.url = url

    async def click(self, sel, **k):
        Live.clicks += 1
        Live(self.ctx, FORM, [PM])

    async def evaluate(self, js, *a):
        if js == D.ENUM_JS:
            Live.shots.append(self.url)
            return {"url": self.url, "errors": [], "missing": [], "review": False,
                    "els": [{"i": i, "tag": "a", "label": "Apply on Acme" if i == 0 else "link %d" % i, "text": "", "css": ""} for i in range(9)]}
        return await super().evaluate(js, *a)

    def locator(self, sel):
        async def zero():
            return 0

        async def no():
            return False
        x = types.SimpleNamespace(count=zero, is_visible=no)
        x.first = x
        return x


async def go():
    c = types.SimpleNamespace(pages=[])
    pg = Live(c, "about:blank")

    async def connect(pw):
        async def close():
            pass
        return types.SimpleNamespace(close=close), c, pg

    class PW:
        async def start(self):
            return self

        async def stop(self):
            pass
    D.async_playwright, D._connect, D.FA, D.SNAP = PW, connect, None, None
    n = [0]

    async def jev(*a, **k):
        n[0] += 1
        return {"action": "click", "i": 0} if Live.shots[-1] == BOARD else {"action": "stop_here"}

    async def nothing(*a, **k):
        return 0
    D._jev_next, D._schema_prefill, D.confirm_now = jev, nothing, nothing
    if D.KN is not None:
        D.KN.fill_radios = nothing
    r = await D.run("facts", max_steps=3, url=BOARD)
    return c, r


c, r = asyncio.run(go())
ck(Live.clicks == 1 and Live.shots[:2] == [BOARD, FORM] and [p.url for p in c.pages] == [FORM], "one press, then the form in the new tab, one tab open", (Live.clicks, Live.shots, r["note"]))

print("[4] the board's own Apply link is the first way out")
import autopilot_worker as w  # noqa: E402
w.log = lambda *a: None
IT = {"id": "i", "url": BOARD, "title": PM, "company": "Acme"}
ck(w.board_exit(IT, open_=lambda u, h: (FORM + "#x", "Acme is hiring a Project Manager, Software Engineering")) == (FORM, "the board's own Apply link"), "where it lands is where he applies")
u, why = w.board_exit(IT, open_=lambda u, h: (FORM, "Acme. This position is closed"))
ck(u == "" and "does not show this job" in why, "a landing page without this job is not used", why)
pressed = []
ck(w.board_exit(dict(IT, url="https://www.linkedin.com/jobs/view/1"), open_=lambda u, h: pressed.append(u))[0] == "" and not pressed, "a board with a sign-in wall is never pressed")


def boom(u, h):
    raise RuntimeError("x")


ck(w.board_exit(IT, open_=boom)[0] == "", "a broken page is no answer, never an exception")
w.call = lambda *a, **k: {"url": "", "why": "not in our ATS index"}
w._press_apply, w.xray = (lambda u, h, **k: (FORM, "Acme " + PM)), (lambda *a, **k: "wrong")
ck(w.employer_posting(IT)[0] == FORM, "tried before the web search")
w.employer_posting, w._language_veto = (lambda it: ("", "nothing found")), (lambda *a: "")
rep, ran = [], []
w.report = lambda *a, **k: rep.append((a, k)) or {}
w.tell = lambda *a, **k: None
w.graph = boom
w.fresh_documents = lambda it, f: {"ok": True, "files": [], "why": ""}
w.handoff(dict(IT, session=True, auto=True), run=lambda j: ran.append(j) or ("applied", ""))
ck(not ran and rep[-1][0][1] == "hold" and "only listed on" in rep[-1][1]["why"], "his button: no employer page = said at once, no wandering on the board", rep[-1:])

print("[5] the hourly mail knows what is still open")
from app import autopilot as ap, botcheck as bc  # noqa: E402
now = time.time()
st = lambda s: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - s))  # noqa: E731
LOG = "".join("##### %s | %s | PM - Acme | run 1\nended: stuck\n\n" % (st(s), i) for i, s in (("open1", 7200), ("sent1", 7300), ("old1", 200000)))
with ap._lock, ap._con() as cx:
    cx.execute("INSERT INTO campaigns(id, owner, state, created) VALUES ('c', 'o@example.org', 'stopped', ?)", (int(now),))
    for i, s in (("open1", "hold"), ("sent1", "applied"), ("old1", "hold")):
        cx.execute("INSERT INTO items(id, campaign, owner, url, title, company, ats, state, stage, created, updated) VALUES (?,'c','o@example.org',?,'PM',?,'x',?,'applying',?,?)",
                   (i, "https://jobs.example.org/" + i, "Acme " + i, s, int(now), int(now)))
ap.save_log("failures", LOG.encode())
mails = []
send = lambda s, b: mails.append((s, b)) or True  # noqa: E731
ck(bc.check(now=now, mail=send)["mailed"] and "1 failed form(s) open" in mails[-1][0] and "open1" in mails[-1][1] and "sent1" not in mails[-1][1], "only what is still open", mails[-1:])
ck(bc.check(now=now + 3600, mail=send)["quiet"], "an hour later: not the same mail again")
ck(bc.check(now=now + 7300, mail=send)["mailed"] and "open, 0 new" in mails[-1][0], "two hours later it is still open, so it is said again", mails[-1][0])
with ap._lock, ap._con() as cx:
    cx.execute("UPDATE items SET state='applied' WHERE id='open1'")
ck(bc.check(now=now + 15000, mail=send)["quiet"], "sent: silence")

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
