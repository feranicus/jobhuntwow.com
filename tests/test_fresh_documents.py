"""NO DOCUMENT WITHOUT HIS NAME LEAVES (2026-12-25). A CV headed "AWS Certified Cloud Practitioner" was uploaded to Planet six days after that
fault was "fixed": the fix was in how documents are WRITTEN, and nothing looked at the file that was SENT. Invented people, no network."""
import asyncio
import json
import os
import sys
import tempfile
import time
import types
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_fresh_")
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, EVENTS_LOG=os.path.join(TMP, "e.jsonl"), JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), AUTOPILOT_USERS="owner@example.org")
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"), ROOT]
try:
    import playwright.async_api  # noqa: F401
except Exception:
    a_, b_ = types.ModuleType("playwright"), types.ModuleType("playwright.async_api")
    b_.async_playwright, b_.TimeoutError, a_.async_api = None, TimeoutError, b_
    sys.modules.update({"playwright": a_, "playwright.async_api": b_})
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:300]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


from reportlab.pdfgen import canvas  # noqa: E402
from app import autopilot as ap, electronic as EL, rebuild as RB, tracker as TR  # noqa: E402
ME, NAME, WRONG = "owner@example.org", "Eva Example", "AWS Certified Cloud Practitioner"
RB.profile_for = lambda o: "- full_name: Eva Example\n- email: eva@example.org\n"
CARDS = {}
TR.get = lambda jid: CARDS.get(jid)
TR.rows = lambda **k: list(CARDS.values())


def pdf(path, head):
    c = canvas.Canvas(path)
    c.drawString(72, 780, head)
    c.drawString(72, 760, "PROFESSIONAL SUMMARY of " + (NAME if head == WRONG else "a project manager"))
    c.save()


def good(name=NAME):
    return {"header": {"name": name}, "cover_format": "top5", "cover_layout": EL.COVER_LAYOUT, "cover_shape": "ok"}


def card(jid, head, manifest, sent=0, stage="tailored"):
    d = EL.job_dir(ME, jid)
    os.makedirs(d, exist_ok=True)
    for f in ("resume_acme_pm.pdf", "cover_letter_acme_pm.pdf"):
        pdf(os.path.join(d, f), head)
    json.dump(manifest, open(os.path.join(d, "job.json"), "w"))
    CARDS[jid] = {"job_id": jid, "title": "PM " + jid, "employer": "Acme " + jid, "jd_text": "x" * 500, "jd_url": "", "sent_ts": sent, "stage": stage, "location": "Berlin, Germany"}
    return d


made = []


async def generate(g, _user=""):
    made.append(g.job_id)
    d = EL.job_dir(ME, g.job_id)
    for f in ("resume_acme_pm.pdf", "cover_letter_acme_pm.pdf"):
        pdf(os.path.join(d, f), generate.head)
    json.dump(good(), open(os.path.join(d, "job.json"), "w"))
    return {"files": ["resume_acme_pm.pdf"]}


generate.head = NAME


def fresh(jid):
    return asyncio.run(RB.fresh(ME, {"id": "it-" + jid, "job_id": jid, "title": "PM", "company": "Acme"}, generate=generate))


print("[1] right before a job is sent")
card("ok", NAME, good())
r = fresh("ok")
ck(r["ok"] and not made and "resume_acme_pm.pdf" in r["files"], "today's documents with his name go out as they are", r)
d = card("old", WRONG, {"files": []})
r = fresh("old")
ck(r["ok"] and made == ["old"] and RB.wrong_heading(ME, "old") == "", "Planet's case: the old ones are redone first", r)
ck(sorted(os.listdir(os.path.join(d, "before"))) == ["cover_letter_acme_pm.pdf", "job.json", "resume_acme_pm.pdf"], "what may have been sent before is kept")
card("lie", WRONG, good())
ck(RB.wrong_heading(ME, "lie").startswith("'%s" % WRONG) and "is not headed" in RB.wrong_heading(ME, "lie"), "the FILE is read, not the record beside it", RB.wrong_heading(ME, "lie"))
ck(fresh("lie")["ok"] and made[-1] == "lie", "...and it is redone")
generate.head = WRONG
card("bad", WRONG, {"files": []})
r = fresh("bad")
ck(not r["ok"] and r["files"] == [], "still without his name: nothing may be uploaded", r)
generate.head = NAME
keep, RB.profile_for = RB.profile_for, lambda o: ""
ck(not fresh("ok")["ok"], "no name known = not checked = not sent")
RB.profile_for = keep
card("sent", WRONG, {"files": []}, sent=int(time.time()), stage="applied")

from app import documents as DO  # noqa: E402
d = EL.job_dir(ME, "real")
os.makedirs(d, exist_ok=True)
res = {"name": NAME, "headline": "Senior Project Manager", "contact": {"email": "eva@example.org"}, "email": "eva@example.org", "application": "Application for PM at Acme", "summary": "Twenty years.", "experience": []}
cov = {"name": NAME, "headline": "Senior Project Manager", "email": "eva@example.org", "application": "Application for PM at Acme", "opening": "Hello.", "reasons": [{"title": "One", "proof": "P"}], "close": "Bye."}
out = DO.write_all(res, cov, d, company="Acme", title="PM")
ck(not out["errors"] and RB.wrong_heading(ME, "real") == "", "our own renderer's real files pass", (out["errors"], RB.wrong_heading(ME, "real")))
LONG = "Senior Project and Programme Manager | Cloud, SDLC & AI | Enterprise Systems and SAP Delivery"
for doc in (res, cov):
    doc["headline"] = LONG
out = DO.write_all(res, cov, d, company="Acme", title="PM")
ck(not out["errors"] and RB.wrong_heading(ME, "real") == "", "...also with a long headline", (out["errors"], RB.wrong_heading(ME, "real")))
ck(RB.headed(NAME + LONG + "\nAcme LLC, 1 Main Street", NAME), "the Tessera case: name and headline read as one line")
ck(not RB.headed("Certified Practitioner\n" + NAME + " has twenty years of experience in programmes and projects", NAME) and not RB.headed(WRONG + LONG, NAME)
   and not RB.headed("", NAME), "a sentence about him, another heading or an empty page is still refused")

print("[1b] the same person, written another way (26 Dec: 23 applications refused)")
for jid, head in (("rev", "Example Eva"), ("upper", "EVA MARIA EXAMPLE")):
    card(jid, head, good())
    ck(RB.wrong_heading(ME, jid) == "", "%s is his name" % head, RB.wrong_heading(ME, jid))
card("cv", "Ewa Przyklad", good("Ewa Przyklad"))
ck(RB.wrong_heading(ME, "cv") == "", "the name of his own CV counts when his profile spells it differently", RB.wrong_heading(ME, "cv"))
for bad in ("Core Expertise", "Senior Project Manager", WRONG):
    card("no", bad, good(bad))
    ck(RB.wrong_heading(ME, "no") != "", "%r on the card and in the file is still no name" % bad)
d = card("two", NAME, dict(good(), files=["resume_acme_pm.pdf", "cover_letter_acme_pm.pdf"]))
pdf(os.path.join(d, "resume_aaa_old.pdf"), WRONG)
ck(RB.wrong_heading(ME, "two") == "" and "resume_aaa_old.pdf" not in RB._files(ME, "two"), "an old copy beside the card's files is neither checked nor sent")
now = int(time.time())
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO campaigns(id, owner, state, created) VALUES ('r', ?, 'active', ?)", (ME, now))
    for iid, jid, why in (("it-r1", "rev", "not sent: its documents are not right (x.pdf is not headed with his name but w"), ("it-r2", "no", "not sent: its documents are not right ('X' is where his name belongs: x.pdf is not headed with his name)"),
                          ("it-r3", "upper", "Low pay")):
        c.execute("INSERT INTO items(id, campaign, owner, url, title, company, ats, state, stage, why, job_id, created, updated) VALUES (?,'r',?,?,'PM',?,'x','hold','tailoring',?,?,?,?)",
                  (iid, ME, "https://jobs.example.org/" + iid, "Acme " + iid, why, jid, now, now))
ck(RB.release_refused() == 1 and RB.release_refused() == 0, "a job stopped by the wrong check goes on by itself, once")
with ap._lock, ap._con() as c:
    got = {r["id"]: r["state"] for r in c.execute("SELECT id, state FROM items WHERE campaign='r'").fetchall()}
    c.execute("DELETE FROM items WHERE campaign='r'")
ck(got == {"it-r1": "qualified", "it-r2": "hold", "it-r3": "hold"}, "...a really wrong one and a rejected one stay", got)

print("[2] the half-hourly rebuild")
card("sent-fine", NAME, {"files": []}, sent=5, stage="applied")          # old, no record, but the file carries his name
now = int(time.time())
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO campaigns(id, owner, state, created) VALUES ('c', ?, 'active', ?)", (ME, now))
    for jid in ("clicked", "clicked2"):
        c.execute("INSERT INTO items(id, campaign, owner, url, title, company, ats, state, stage, why, job_id, created, updated) VALUES (?,'c',?,?,?,?,'lever','hold','applying','Submit was clicked, no answer',?,?,?)",
                  ("it-" + jid, ME, "https://jobs.example.org/" + jid, "PM", "Acme", jid, now, now))
card("clicked", WRONG, {"files": []})
card("clicked2", NAME, dict(good(), cover_format="letter"))
todo = {p["job_id"] for p in RB.plan(ME)}
ck("clicked" in todo and "clicked2" not in todo and "sent" not in todo, "a card without his name is redone even after a Submit click; other clicked cards and sent ones stay", todo)
mails = []
got = RB.report_nameless(ME, mail=lambda s, b: mails.append((s, b)) or True)
ck([g["job_id"] for g in got] == ["sent"] and "Acme sent" in mails[0][1], "what went out without his name is listed for him", mails)
ck(RB.report_nameless(ME, mail=lambda s, b: mails.append(1)) == [] and len(mails) == 1, "once")

print("[3] the agent")
import autopilot_worker as w  # noqa: E402
w.OUT, calls, placed, told, runs = TMP, [], [], [], []
IT = {"id": "i", "title": "PM", "company": "Acme", "url": "https://jobs.lever.co/acme/1", "session": True, "auto": True}
w.report, w.tell, w.is_board = (lambda *a, **k: {"ok": True}), told.append, (lambda u: False)
w.graph = lambda: types.SimpleNamespace(get_state=lambda c: types.SimpleNamespace(values={"files": ["resume_old.pdf", "cover_old.pdf"]}))
w.place_documents = lambda it, files, opener=None: placed.append(list(files)) or True
run = lambda j: runs.append(j) or ("applied", "ok")  # noqa: E731
answer = {}


def call(path, body=None, timeout=0, raw=False, opener=None):
    calls.append(path)
    if isinstance(answer["x"], Exception):
        raise answer["x"]
    return answer["x"]


w.call = call
answer["x"] = {"ok": True, "files": ["resume_new.pdf", "cover_letter_new.pdf"], "region": "US", "why": "old"}
w.handoff(dict(IT), run=run)
ck(placed == [["resume_new.pdf", "cover_letter_new.pdf"]] and runs[0]["region"] == "US", "the button uploads the card's documents of NOW, not the names it remembered", (placed, runs))
for x in ({"ok": False, "files": [], "why": "not headed with his name"}, OSError("down")):
    answer["x"] = x
    st, why = w.handoff(dict(IT), run=run)
    ck(st == "hold" and len(runs) == 1 and len(placed) == 1 and "documents are not right" in told[-1], "wrong or unchecked documents: nothing is opened, nothing is sent (%s)" % type(x).__name__, (st, why))
    o = w.n_tailor({"item": dict(IT, phase="apply"), "cached": {"job_id": "j", "files": ["resume_old.pdf", "cover_old.pdf"]}, "jd": "", "profile": ""})
    ck(o.get("outcome") == "hold" and len(placed) == 1, "...the same for a job of the queue")
answer["x"] = urllib.error.HTTPError("u", 404, "no", {}, None)
ck(w.fresh_documents(IT, ["a"])["ok"], "a website that does not know the question yet stops nothing")

print("[4] the lists that stayed on 'Select ...'")
import known as K  # noqa: E402
os.environ.pop("JHW_JOB_REGION", None)
K.load = lambda *a: (K.FACTS, [])
Q = [{"i": 0, "question": "Gender", "options": ["Male", "Female", "Decline to self-identify"]}, {"i": 1, "question": "Race", "options": ["White (Not Hispanic or Latino)", "Asian (Not Hispanic or Latino)"]},
     {"i": 2, "question": "Favourite colour", "options": ["Red", "Blue"]}]


class Page:
    def __init__(self, script=True, keys=True):
        self.script, self.keys, self.at, self.val = script, keys, None, {}
        self.keyboard = self

    async def evaluate(self, js, a=None):
        if js == K.SELECTS_JS:
            return [q for q in Q if q["i"] not in self.val]
        if not self.script:
            raise RuntimeError("Protocol error: details")
        self.val[a["i"]] = a["text"]
        return a["text"]

    def locator(self, s):
        return self

    def nth(self, i):
        self.at = i
        return self

    async def focus(self):
        pass

    async def type(self, t, delay=0):
        if self.keys:
            self.val[self.at] = t

    async def press(self, k):
        pass


for s, k, n in ((True, True, 2), (False, True, 2), (False, False, 0)):
    p, log = Page(s, k), []
    ck(asyncio.run(K.fill_selects(p, log=log.append)) == n and 2 not in p.val, "script %s, keyboard %s: %d set, the unknown one left alone" % (s, k, n), p.val)
ck(any("Protocol error: details" in x for x in log) and not any("White" in x for x in log), "a failure carries its full reason, never his answer", log)
src = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
sub = src[src.index("async def _submit(page, r: dict)"):]
ck(sub.index("KN.fill_selects(") < sub.index("if not AUTOSUBMIT"), "before Submit, and also when he finishes it himself")

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
