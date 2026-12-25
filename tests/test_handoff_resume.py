"""HIS OWN JOB, OPENED AND KEPT OPEN (2026-12-25). He pressed 'Finish it myself' on an Ashby job, read "within a minute" for half
an hour while the browser was down, then saw an empty page: the release had rebooted the server 40 s after the form was
opened, and the job stayed booked on the dead worker. RUN here with fakes (no browser, no network, no ssh).
"""
import asyncio
import os
import re
import sys
import tempfile
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_resume_")
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, JHW_OUT_DIR=TMP, EVENTS_LOG=os.path.join(TMP, "e.jsonl"), JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"),
                  AUTOPILOT_USERS="owner@example.org")
for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "JHW_SLOT", "JHW_ITEM_ID", "JHW_JOB_REGION"):
    os.environ.pop(k, None)
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"),
                os.path.join(ROOT, "deploy", "stagegate"), ROOT]
try:
    import playwright.async_api  # noqa: F401
except Exception:
    a_, b_ = types.ModuleType("playwright"), types.ModuleType("playwright.async_api")
    b_.async_playwright, b_.TimeoutError, a_.async_api = None, TimeoutError, b_
    sys.modules.update({"playwright": a_, "playwright.async_api": b_})
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:260]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


print("[1] the server: a restarted agent gets his job back at once")
from app import autopilot as ap  # noqa: E402
ME = "owner@example.org"
ap.USERS = {ME: 1} if isinstance(ap.USERS, dict) else type(ap.USERS)([ME])
NOW = int(time.time())


def job(i, state="qualified", handoff=0, worker="", lease=0, attempts=0):
    with ap._lock, ap._con() as c:
        c.execute("INSERT OR IGNORE INTO campaigns(id, owner, state, created) VALUES ('c1', ?, 'active', ?)", (ME, NOW))
        row = dict(id=i, campaign="c1", owner=ME, url="https://jobs.example.org/" + i, title="PM " + i, company="Acme " + i, ats="ashby", state=state, stage="tailoring",
                   job_id="j-" + i, handoff=handoff, worker=worker, lease_until=lease, attempts=attempts, created=NOW, updated=NOW)
        have = {r[1] for r in c.execute("PRAGMA table_info(items)")}
        row = {k: v for k, v in row.items() if k in have}
        c.execute("INSERT INTO items(%s) VALUES (%s)" % (",".join(row), ",".join("?" * len(row))), list(row.values()))


def get(i):
    with ap._lock, ap._con() as c:
        return dict(c.execute("SELECT * FROM items WHERE id=?", (i,)).fetchone())


job("mine", "working", 1, "twin", NOW + 1800)
job("run", "working", 0, "twin", NOW + 1800, 2)
job("other", "working", 0, "slot1:twin", NOW + 1800, 1)
ck((ap.claim("twin", [ME])["item"] or {}).get("id") != "mine", "the fault itself: a restarted agent is not given the job booked on its old self")
ck(ap.release_own("twin") == 2 and get("mine")["state"] == "qualified" and get("mine")["handoff"] == 1, "a restart hands both of its jobs back")
ck(get("run")["attempts"] == 1 and get("run")["lease_until"] == 0, "the restart does not cost the other job an attempt")
ck(get("other")["lease_until"] > NOW, "another worker's job is untouched")
d = ap.claim("twin", [ME])["item"]
ck(d and d["id"] == "mine" and d["phase"] == "handoff", "the job HE is finishing is the first one handed out", d)
with ap._lock, ap._con() as c:
    c.execute("INSERT OR REPLACE INTO handoffs VALUES ('mine','submitted',?)", (time.time(),))
ap.release_own("twin")
ck(get("mine")["state"] == "applied", "'I submitted it', pressed while the agent was down, counts: nothing is opened again", get("mine")["state"])
job("stop", "working", 1, "twin", NOW + 1800)
with ap._lock, ap._con() as c:
    c.execute("INSERT OR REPLACE INTO handoffs VALUES ('stop','gave_up',?)", (time.time(),))
ap.release_own("twin")
ck(get("stop")["state"] == "needs_human" and not get("stop")["handoff"], "'Stop waiting' counts too")

print("[2] the page says why it is not open yet")
job("q", "qualified", 1)


def note():
    return ap.item_detail(ME, "q")["handoff_note"]


with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='hold', lease_until=0 WHERE id='run'")
ap.heartbeat("twin", note="waiting: the browser does not answer")
ck("NOT open yet: the browser does not answer" in note(), "browser down: it says so", note())
ap.heartbeat("twin", note="idle")
ck("within a minute" in note(), "'within a minute' only when nothing is in the way", note())
job("busy", "working", 0, "twin", NOW + 1800)
ck("finishing PM busy" in note(), "another application is on the screen: it names it", note())
with ap._lock, ap._con() as c:
    c.execute("UPDATE workers SET seen=? WHERE name='twin'", (time.time() - 1300,))
ap.heartbeat("slot2:twin", note="idle")
ck("silent for 21 min" in note(), "a silent agent is named, and a standby worker does not hide it", note())
jsx = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck("refills it within a minute" not in jsx and "d.handoff_note" in jsx, "the page itself promises nothing")

print("[3] the worker")
import autopilot_worker as w  # noqa: E402
w.OUT = TMP
w.HOLD = os.path.join(TMP, "release_running")
ck(not w.release_running(), "no release: go")
open(w.HOLD, "w").close()
ck(w.release_running() and not w.release_running(now=time.time() + 3600), "a release holds new jobs; a file nobody renews does not")
src = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
lp = src[src.index("\ndef loop()"):]
ck(lp.index("release_running()") < lp.index("/worker/claim") and '"fresh": bool(t_start)' in lp, "the hold is read before a job is taken; the first claim says it is the first")


class Tab:
    def __init__(self, url):
        self.url, self.said = url, []

    def evaluate(self, js, a=None):
        self.said.append(a)


for urls, want in ((["about:blank"], True), (["https://jobs.example.org/1"], False), (["about:blank", "https://jobs.example.org/1"], False)):
    w._SCREEN["t"] = 0
    tabs = [Tab(u) for u in urls]
    got = w.say_on_screen("why", connect=lambda _c: types.SimpleNamespace(contexts=[types.SimpleNamespace(pages=tabs)]))
    ck(got is want and bool(tabs[0].said) is want, "the empty tab explains itself, a form is never written over (%s)" % len(urls))
w.report = lambda *a, **k: {"ok": True}
w.fetch_jd = lambda u: "the whole posting " * 50
ck(len(w.n_fetch({"item": {"id": "i", "url": "u"}, "cached": {"jd": "x" * 40}})["jd"]) > 400, "40 characters are not a posting: it is read again")

print("[4] the saved form")
import snapshot as SN  # noqa: E402
ID = "afe60ef7-3db9-44cd-b07e-ca3b346e891a"
ck(SN.form_url("https://jobs.ashbyhq.com/acme/%s?src=a" % ID) == "https://jobs.ashbyhq.com/acme/%s/application?src=a" % ID
   and SN.form_url("https://jobs.lever.co/acme/" + ID).endswith("/apply") and SN.form_url("https://x.example/1") == "https://x.example/1"
   and SN.form_url("https://jobs.ashbyhq.com/acme/%s/application" % ID).endswith(ID + "/application"), "the page with the form is opened, not the advert")


class Up:
    def __init__(self, kind):
        self.kind, self.files = kind, []

    def evaluate(self, js):
        return self.kind

    def set_input_files(self, p):
        self.files.append(p)


class Page:
    url = "about:blank"

    def __init__(self, works):
        self.works, self.n, self.closed, self.ups = works, 0, False, [Up(""), Up("resume"), Up("resume"), Up("cover")]

    def goto(self, u, **k):
        self.url = u

    def wait_for_timeout(self, ms):
        pass

    def close(self):
        self.closed = True

    def query_selector_all(self, s):
        return self.ups

    def evaluate(self, js, a=None):
        if js == SN.FIELDS_JS:
            self.n += 1
            return 0 if self.n < 3 else 5
        return {"ok": self.works}


SNAP = {"url": "https://jobs.ashbyhq.com/acme/" + ID, "filled": [{"label": "Name", "type": "text", "value": "Ann Example"}]}
for works in (True, False):
    pg = Page(works)
    br = types.SimpleNamespace(contexts=[types.SimpleNamespace(new_page=lambda: pg, add_cookies=lambda c: None)])
    r = SN.restore("cdp", SNAP, "F", "S", connect=lambda c: br, docs={"resume": "/r.pdf", "cover": "/c.pdf"})
    if works:
        ck(r["ok"] and pg.n == 3 and pg.url.endswith("/application"), "it waits until the boxes are drawn, then fills them", r)
        ck([u.files for u in pg.ups] == [[], ["/r.pdf"], [], ["/c.pdf"]], "resume and letter are put back once each, never into 'autofill from resume'")
    else:
        ck(not r["ok"] and pg.closed and "none of the 1" in r["why"], "nothing put back = not reopened: the engine fills it again", r)

print("[5] Ashby: the answer goes to its own question")
import ashby as ASH  # noqa: E402


class Box:
    """One text box, or none."""
    def __init__(self, label="", tag="INPUT"):
        self.label, self.tag, self.value = label, tag, ""
        self.first = self

    async def count(self):
        return 1 if self.label else 0

    async def is_visible(self):
        return True

    async def evaluate(self, js):
        return [self.tag == "INPUT", self.label]

    async def fill(self, v, timeout=0):
        self.value = v

    async def blur(self):
        pass

    async def input_value(self):
        return self.value


class Form:
    def __init__(self, box):
        self.box, self.js = box, []

    def get_by_role(self, role, name=None, exact=False):
        return self.box if role == "textbox" and name.search(self.box.label or "\0") else Box()

    def get_by_text(self, rx):
        return Box()

    async def evaluate(self, js, a=None):
        self.js.append(js)
        return {"ok": False, "why": "no-yesno-under-question"}


Q = "Will you now or in the future require visa sponsorship? This includes initiating, continuing or transferring your visa."
RX = r"require sponsorship|visa sponsorship|sponsor.*work"
for label, tag, want in ((Q, "INPUT", "No"), ("Describe your visa sponsorship history", "INPUT", ""), (Q, "TEXTAREA", "")):
    f, r = Form(Box(label, tag)), {"filled": []}
    got = asyncio.run(ASH._answer_yes_no_near(f, RX, False, "sponsorship", r))
    ck(got is bool(want) and f.box.value == want and bool(r["filled"]) is bool(want), "%s / %s -> %r, and only what was written is reported" % (label[:28], tag, want), f.box.value)
asrc = open(os.path.join(ROOT, "agent", "flows", "ashby.py"), encoding="utf-8").read()
yn = asrc[asrc.index("async def _answer_yes_no_near"):asrc.index("def region_defaults")]
ck("following::*" not in yn and "question-title],legend').length > 1) break" in yn, "a 'No' outside the question's own block is never pressed")
ck('r"^Yes$"' not in asrc[asrc.index("async def _apply_screening_radios"):asrc.index("async def _fill_role")], "a bare 'Yes' somewhere on the page is never the work permission")
rx = re.search(r'_fill_by_label\(page, r"(first and last name[^"]+)"', asrc).group(1)
ck(re.search(rx, "Name*", re.I) and re.search(rx, "Name", re.I) and not re.search(rx, "Name of your school", re.I), "'Name' with the star drawn by the page is found")
US = {"us_phone_national": "3025550100", "us_requires_visa_sponsorship": "No", "us_authorized_to_work_in_us": "No"}
base = {"phone_national": "1512345678", "legally authorised to work": "Yes"}
ck(ASH.region_defaults(base, US) == base, "a job in Europe keeps his European answers")
os.environ["JHW_JOB_REGION"] = "US"
got = ASH.region_defaults(base, US)
ck(got["phone_national"] == "3025550100" and got["legally authorised to work"] == "No" and got["require sponsorship"] == "No", "a US job gets his written US answers", got)
os.environ.pop("JHW_JOB_REGION")
ld = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
ck("closest('[class*=autofill]')" in ld[ld.index("async def _upload_files"):], "the general engine skips 'autofill from resume' too")
ck(ld.index('r.get("_review_blank", 0) < 3') < ld.index("done_ok = await _submit(page, r)"), "required boxes still empty: they are filled again before Submit is thought of")

print("[6] the release")
import gate  # noqa: E402
said = []
gate.ssh_script = lambda sh, **k: (said.append(sh), ("no application is running (waited 0s)\n", "", 0))[1]
gate.wait_for_application("h", said.append)
ck("release_running" in said[0] and "no application is running" in said[1], "the gate holds new jobs and waits for the one on the screen")
gate.ssh_script = lambda *a, **k: 1 / 0
gate.wait_for_application("h", said.append)
ck("could not ask" in said[-1], "...and never fails a release over it")
g = open(os.path.join(ROOT, "deploy", "stagegate", "gate.py"), encoding="utf-8").read()
ck(g.index("        wait_for_application(host)") < g.index("        ssh_script(REBOOT"), "before the reboot, not after")
dep = open(os.path.join(ROOT, "autopilot_deploy.py"), encoding="utf-8").read()
ck(dep.index("g.wait_for_application(") < dep.index("if deploy() != 0"), "before the agent is replaced too")
probe = dep[dep.index("def worker_reached_production"):]
ck("name NOT LIKE" in probe[:probe.index("AP_SEEN ")], "his own worker is what the release looks for, not a standby one")
yml = open(os.path.join(ROOT, ".github", "workflows", "pipeline.yml"), encoding="utf-8").read()
ck(0 < yml.index("backend/app/BUILD_STAMP") < yml.index("- name: Build jhw-web"), "the image carries its build stamp")

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
