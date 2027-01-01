"""ASHBY, THE WHOLE FORM (2026-12-25, Mudflap: filled three times and never sent). The page here behaves like the measured one: a
Yes/No answer is a button, and a second click on it takes the answer away. No browser, no network."""
import asyncio
import json
import os
import re
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_ashby_")
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, EVENTS_LOG=os.path.join(TMP, "e.jsonl"), JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), JHW_JOB_REGION="US",
                  AUTOPILOT_USERS="owner@example.org")
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"), os.path.join(ROOT, "deploy", "pipeline"), ROOT]
import ashby_form as F  # noqa: E402
import failures as FL  # noqa: E402
import known as K  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:300]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


class Loc:
    def __init__(self, page, f=None, sel="", n=0):
        self.p, self.f, self.sel, self.n = page, f, sel, n
        self.first = self

    def locator(self, sel):
        return Loc(self.p, self.f, sel)

    def nth(self, n):
        return Loc(self.p, self.f, self.sel, n)

    async def click(self, timeout=0):
        self.p.clicks.append(self.f["q"])
        if self.f["kind"] == "yesno":
            o = self.f["options"][self.n]
            self.f["value"] = "" if self.f["value"] == o else o          # THE TOGGLE

    async def is_checked(self):
        return self.f["options"][self.n] in self.f["value"]

    async def check(self, timeout=0, force=False):
        self.f["value"] = self.f["options"][self.n]

    async def fill(self, v, timeout=0):
        self.f["value"] = v

    async def blur(self):
        pass

    async def select_option(self, label="", timeout=0):
        self.f["value"] = label


class Page:
    def __init__(self, fields):
        self.fields, self.clicks = [dict(dict(i=i, note="", options=[], value="", required=True), **f) for i, f in enumerate(fields)], []

    async def evaluate(self, js, a=None):
        return json.loads(json.dumps(self.fields))

    def locator(self, sel):
        m = re.match(r'\[data-jhw-q="(\d+)"\]', sel)
        return Loc(self, self.fields[int(m.group(1))])

    async def wait_for_timeout(self, ms):
        pass


YN = ["Yes", "No"]
Q_LIVE, Q_AUTH, Q_VISA = "Do you currently reside in the U.S.?", "Are you legally authorized to work in the United States for any employer?", \
    "Will you now or in the future require sponsorship for employment visa status?"
READ = "Yes, I have read and understand the requirements for the interview process."
FORM = [{"q": "Name", "kind": "text", "value": "Eva Example"}, {"q": "Phone Number", "kind": "text"}, {"q": "Resume", "kind": "file", "value": "resume.pdf"},
        {"q": Q_LIVE, "kind": "yesno", "options": YN}, {"q": Q_AUTH, "kind": "yesno", "options": YN, "value": "Yes"},
        {"q": Q_VISA, "kind": "yesno", "options": YN, "value": "No"},
        {"q": "As part of our hiring process, we require the following steps:", "kind": "checks", "options": [READ]},
        {"q": "Who referred you?", "kind": "text", "required": False}]


def facts(q, o):
    return K.answer(q, o, employer="acme", facts=K.FACTS, employers=[])


asked = []


async def ladder(q, o):
    asked.append(q)
    return "UNKNOWN"


print("[1] the Mudflap form")
p = Page(FORM)
left = asyncio.run(F.settle(p, facts, ladder))
v = {f["q"]: f["value"] for f in p.fields}
ck(left == [], "every required question is answered", left)
ck(v[Q_LIVE] == "No" and v[Q_VISA] == "No", "where he lives and the visa question: from his file")
ck(v[Q_AUTH] == "No", "a wrong 'Yes' to the US work permit is corrected to what his file says", v[Q_AUTH])
ck(Q_VISA not in p.clicks, "the right answer is not clicked again (the click would delete it)", p.clicks)
ck(v["As part of our hiring process, we require the following steps:"] == READ, "'I have read and understand' is ticked")
ck(v["Who referred you?"] == "" and v["Name"] == "Eva Example" and not asked, "optional stays empty, typed stays typed, no model was asked", asked)
n = len(p.clicks)
ck(asyncio.run(F.settle(p, facts, ladder)) == [] and len(p.clicks) == n, "a second pass clicks nothing")

print("[2] never a guess")
p = Page([{"q": "Do you have five years of Rust experience?", "kind": "yesno", "options": YN}, {"q": "What is your gender?", "kind": "radio", "options": ["Woman", "Man"]},
          {"q": "Subscribe to our newsletter", "kind": "checks", "options": ["Send me offers"]}])
asked.clear()
left = asyncio.run(F.settle(p, lambda q, o: ("", ""), ladder))
ck(len(left) == 3 and not p.clicks, "UNKNOWN stays open and is named", left)
ck(asked and all("Rust" in q for q in asked), "a model is never asked for a declaration about himself", asked)
ck(F.fits({"options": ["Yes, now", "Yes, later", "No"]}, "Yes") == "" and F.fits({"options": ["Yes, now", "No"]}, "yes") == "Yes, now", "an answer that means two options means none")


class Bad(Page):
    async def evaluate(self, js, a=None):
        raise RuntimeError("gone")


ck(asyncio.run(F.settle(Bad([]), facts, ladder)) is None, "a page that cannot be read is not 'complete'")
src = open(os.path.join(ROOT, "agent", "flows", "ashby.py"), encoding="utf-8").read()
drv = src[src.index("async def drive("):]
ck(drv.index("await _settle()") < drv.index("await _submit(page, r)") and "if left == []:" in drv, "the driver settles the form before Submit and after a refusal")
ck("aria-pressed') === 'true' || el.checked) return {ok:true, why:'already'" in src, "the older pass does not click a chosen answer either")

print("[3] the recording and the failed-forms file")
os.environ["JHW_ITEM_ID"] = "it-1"
path = F.save("https://jobs.ashbyhq.com/acme/1", Page(FORM).fields, "blocked", "refused")
rec = json.load(open(path, encoding="utf-8"))
ck("Eva Example" not in json.dumps(rec) and Q_LIVE in rec["script"] and "EMPTY when the run ended" in rec["script"], "what the form asks and what stayed empty, without his answers")
logs = os.path.join(TMP, "logs")
JOB = {"id": "it-1", "title": "Director", "company": "Acme", "url": "https://jobs.ashbyhq.com/acme/1"}
ck(FL.add(JOB, "needs_human", "not confirmed", "[ashby]   'Phone' = '3025550100'\nfailed for eva@example.org\n[creds] secret", TMP, logs, now=1000) == 1, "a run that was not sent is written down")
txt = open(os.path.join(logs, "failures.log"), encoding="utf-8").read()
ck("[ ] " + Q_LIVE in txt and "[x] Name" in txt and "3025550100" not in txt and "eva@" not in txt and "[creds]" not in txt, "readable, and without values", txt[:300])
FL.add(dict(JOB, id="it-2"), "stuck", "x", "", TMP, logs, now=5000)
from app import botcheck as bc  # noqa: E402
txt = open(os.path.join(logs, "failures.log"), encoding="utf-8").read()
two, newest = bc.failed_forms(txt)
ck(len(two) == 2 and len(bc.failed_forms(txt, "1970-01-01T00:20:00Z")[0]) == 1 and bc.failed_forms(txt, newest)[0] == [], "the hourly mail carries only what is new")
s, b = bc.report([], {"confirmed": 0, "stopped": 1, "waiting_for_send": 0, "why": []}, two)
ck("2 failed form(s) open, 2 new" in s and "recording:" in b, "the mail contains the recordings", s)
ck(FL.add(JOB, "applied", "", "", TMP, logs) == 1 and "it-1 |" not in open(os.path.join(logs, "failures.log"), encoding="utf-8").read(), "a job that was sent leaves the file")

print("[4] the button 'Finish it automatically'")
from app import autopilot as ap  # noqa: E402
ME = "owner@example.org"
ap.USERS = {ME: 1} if isinstance(ap.USERS, dict) else type(ap.USERS)([ME])
now = int(time.time())
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO campaigns(id, owner, state, created) VALUES ('c', ?, 'stopped', ?)", (ME, now))
    for i, st in (("a", "hold"), ("b", "applied"), ("m", "hold")):
        c.execute("INSERT INTO items(id, campaign, owner, url, title, company, ats, state, stage, created, updated) VALUES (?,'c',?,?,?,?,'ashby',?,'applying',?,?)",
                  (i, ME, "https://jobs.example.org/" + i, "PM", "Acme " + i, st, now, now))
ck(not ap.request_handoff(ME, "b", auto=True)["ok"], "a job that was sent is not sent again")
ck(ap.request_handoff(ME, "a", auto=True)["ok"], "one press")
it = ap.claim("twin", [ME])["item"]
ck(it["id"] == "a" and it["phase"] == "handoff" and it["session"] and it["auto"], "the agent gets it first, to fill AND send", it)
ck("sends it now" in ap.item_detail(ME, "a")["handoff_note"], "the page says that it is working, not waiting")
ap.release_own("twin")
ck(ap.claim("twin", [ME])["item"]["auto"], "after a restart it is still automatic")
ck(ap.end_handoff(ME, "a", "gave_up") and ap.report("twin", "a", "working", "applying").get("stop") == "handoff:gave_up", "he can stop it")
ap.report("twin", "a", "hold", "applying", why="x")
ap.request_handoff(ME, "m")
it = ap.claim("twin", [ME])["item"]
ck(it["id"] == "m" and not it["session"] and not it["auto"], "'Finish it myself' still never presses Submit")
import autopilot_worker as w  # noqa: E402
w.OUT, said, runs = TMP, [], []
w.tell, w.report, w.graph, w.place_documents, w.is_board = said.append, (lambda *a, **k: {"ok": True}), (lambda: 1 / 0), (lambda *a, **k: True), (lambda u: False)
w.fresh_documents = lambda it, files: {"ok": True, "files": files, "region": "", "why": ""}
st, _ = w.handoff(dict(JOB, session=True, auto=True), run=lambda j: runs.append(j) or ("applied", "the site confirmed it"))
ck(st == "applied" and runs and runs[0].get("autosubmit") != "0" and said and said[-1].startswith("SENT"), "it runs the engine with Submit and tells him the result", (st, said))
jsx = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck('handoff("auto")' in jsx and 'what === "auto"' not in jsx and '"failures"' in jsx, "the button and the log button are on the page")

print("[5] the release window says why")
import shipflow as S  # noqa: E402
log = "2026-12-25T10:02:33.1Z HALTED BY THE PANEL: 2 of 4\n2026-12-25T10:02:33.1Z GATE: GO   (61 of 61 expected checks reported, 0 failed)\nx kimi NO-GO\n"
got = S.why_failed(1, log)
ck(any("61 of 61" in x for x in got) and "--override-panel" in got[-1], "61 of 61 passed, reviewers stopped it, and the way on", got)
ck(S.why_failed(1, "a\nZ ap_x FAIL no answer\nb") == ["Z ap_x FAIL no answer"], "a real failure is named, without that offer")
got = S.why_failed(1, "".join("2027-01-01T10:15:39.1Z " + x + "\n" for x in ("Finding:     return {...", "Secret:      REDACTED", "RuleID:      linkedin-client-id", "Entropy:     3.37", "File:        tests/test_watch.py", "Line:        46", "##[error]Process completed with exit code 1.")))
ck(got == ["the secret scan stopped it: tests/test_watch.py line 46 looks like a linkedin-client-id"], "the secret scanner's finding is named with file and line", got)
Z = "2026-12-26T18:41:09.1Z "
log = "".join(Z + x + "\n" for x in ("HALTED BY THE PANEL: 2 of 4", "GATE: GO   (61 of 61 expected checks reported, 0 failed)", "  [soldier] aaa GO", "        . fine", "  [soldier] bbb      NO-GO", "        . one note beside ok", "        . second", "        . third",
                                  "        ! risk: r", "  [auditor] ccc UNSURE", "        . no proxy on the twin", "PANEL RULE: 2 dissent", "GATE: NO-GO"))
got = S.why_failed(1, log)
ck("bbb said NO-GO:" in got and "    one note beside ok" in got and "ccc said UNSURE:" in got and "    no proxy on the twin" in got and not any("fine" in x or "third" in x for x in got) and "--override-panel" in got[-1], "the window says WHAT the reviewers objected to", got)

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
