"""ELECTRONIC LEARNS FROM HIS REJECTIONS (2026-12-20). His words: "jobhw.org needs to learn based on rejection
reasons and not to classify those kind of jobs next time as suitable - I do not know SAP". Every rejection WITH
a reason, from every door, is stored per account (lessons.py); a skill he says he lacks rejects new titles by
CODE, and every reason is shown to the scoring models. Temp DBs, stub models, no network."""
import asyncio
import json
import os
import sqlite3
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_TMP = tempfile.mkdtemp()
HIM = "owner@example.org"
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "autopilot.sqlite"),
                   "JHW_TRACKER_DB": os.path.join(_TMP, "tracker.sqlite"), "ALERTS_ENABLED": "0",
                   "SESSION_SECRET": "t" * 40, "AUTOPILOT_USERS": HIM, "JHW_EGRESS_LOOKUP": "0",
                   "JHW_INTENTS": "0", "JHW_JEVSTEP": "0"})
os.environ.pop("JHW_LESSONS_DB", None)
from app import autopilot as ap, tracker, qualify as Q, lessons as L  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


r = __import__("subprocess").run([sys.executable, "-m", "app.lessons"], cwd=os.path.join(ROOT, "backend"),
                                 capture_output=True, encoding="utf-8", errors="replace", timeout=60)
ck(r.returncode == 0 and "0 failure(s)" in r.stdout, "lessons.py selftest (terms, employer's no, per account, forget)",
   ("\n".join(l for l in r.stdout.splitlines() if "FAIL" in l) + "\n" + (r.stderr or "")[-800:])[:1200])
ck(L.db_path().startswith(_TMP), "the lesson store lives beside the queue (the tests' temp dir, never his)", L.db_path())

# --- 1. HIS NAGARRO CARD: Pipeline -> Rejected with his reason, a card from the Tailor page (no queue item) ---
NAG = "Managing Consultant SAP S/4HANA Utilities (IS-U) (m/f/d)"
tracker.record_tailored({"job_id": "job-nag", "email": HIM, "jd": {"url": "https://himalayas.app/x/nagarro", "title": NAG,
                         "company": "Nagarro", "text": "SAP IS-U consulting for utilities."}, "files": ["resume_n.pdf"]},
                        jd_text="SAP IS-U consulting for utilities.")
ap.sync_from_pipeline("job-nag", "rejected", reason="Too Technical position and I do not know SAP")
les = L.list_for(HIM)
ck(len(les) == 1 and les[0]["terms"] == ["sap"] and les[0]["via"] == "Pipeline",
   "his Pipeline rejection of a Tailor-page card is LEARNED, avoid term SAP", les)

# --- 2. the qualifier: code first, then the models see his words ----------------------------------------
calls, prompts = [], []


async def ask(role, msgs):
    calls.append(role)
    prompts.append(msgs[0]["content"])
    return json.dumps({"score": 8, "why": "IT PM"})

calls.clear()
v = asyncio.run(Q.qualify("SAP S/4HANA Programme Manager", "Acme", "Lead the SAP rollout. Cloud, data, network.", "cv",
                          ask=ask, lessons=L.for_owner(HIM)))
ck(v["verdict"] == "rejected" and v["why"].startswith("Like a job you rejected (SAP)") and not calls,
   "a new SAP title is rejected BY CODE in his words - no model is paid for it", v["why"])
calls.clear()
prompts.clear()
v = asyncio.run(Q.qualify("Cloud Migration Programme Manager", "Acme", "Migrate to AWS; network and security.", "cv",
                          ask=ask, lessons=L.for_owner(HIM)))
ck(v["verdict"] == "qualified" and calls, "a cloud PM job is NOT touched by the SAP lesson", v["verdict"])
ck(prompts and "I do not know SAP" in prompts[0] and "OVERRIDE" in prompts[0],
   "...and the scoring models read his rejection, in his words, as overriding the calibration")
prompts.clear()
asyncio.run(Q.qualify("Cloud Migration Programme Manager", "Acme", "Migrate to AWS; network.", "cv", ask=ask,
                      lessons=L.for_owner("other@x.org")))
ck(prompts and "I do not know SAP" not in prompts[0], "another account's qualifier never sees HIS lessons")
main = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
ck("lessons=_focus(prof, _lessons_for(it.get(\"owner\", \"\")))" in main.split("async def autopilot_qualify")[1][:2500],
   "WIRED: the worker's qualify route passes the ITEM OWNER's lessons")
ck("def autopilot_lessons(user: str = Depends(require_user))" in main
   and "def autopilot_lessons_forget(req: LessonForgetReq, user: str = Depends(require_user))" in main,
   "the lessons list and Forget are per signed-in account")

# --- 3. every reject door records; an applied job's 'no' and a reasonless reject do not -------------------
st = ap.start(HIM, [{"url": "https://ex.org/%d" % i, "role": t, "company": "C%d" % i, "location": "Remote"}
                    for i, t in enumerate(("Salesforce Delivery Lead", "IT Programme Manager", "Cloud PM", "Data PM"))],
              query="pm")
with sqlite3.connect(os.environ["AUTOPILOT_DB"]) as c:
    c.row_factory = sqlite3.Row
    ids = [r["id"] for r in c.execute("SELECT id FROM items WHERE owner=? ORDER BY url", (HIM,))]
    c.execute("UPDATE items SET state='applied' WHERE id=?", (ids[2],))
ap.reject_item(HIM, ids[0], reason="no Salesforce experience", via="chat")
ck(any(x["terms"] == ["salesforce"] and x["via"] == "chat" for x in L.list_for(HIM)), "a chat/Telegram rejection is learned")
n = len(L.list_for(HIM))
ap.reject_item(HIM, ids[1], reason="", via="chat")
ck(len(L.list_for(HIM)) == n, "a rejection with NO reason teaches nothing")
ap.reject_by_him(HIM, ids[2], "The employer rejected me")
ap.reject_item(HIM, ids[3], reason="no answer for a month", via="Pipeline", after_applied=True)
ck(len(L.list_for(HIM)) == n, "the EMPLOYER's no (after applying, or in his words) teaches nothing about fit")
ap.reject_by_him(HIM, ids[2], "I do not know Salesforce CPQ - not my field")
ck(len(L.list_for(HIM)) == n + 1, "...while a FIT reason given after applying is still learned (the filter is the reason, not the state)")

# --- 4. Low Pay Reject also applies what it learned to the backlog ----------------------------------------
st2 = ap.start(HIM, [{"url": "https://ex.org/sap2", "role": "SAP Programme Lead", "company": "Z", "location": "Remote"},
                     {"url": "https://ex.org/ok2", "role": "Network Programme Manager", "company": "Y", "location": "Remote"}],
               query="pm2")
p = ap.lowpay_reject(HIM, dry_run=True)
ck(p.get("learned", 0) >= 1 and any(e["why"].startswith("Like a job you rejected") for e in p.get("examples", [])),
   "the button names 'like a job you rejected' separately from low pay / hybrid", p)
ap.lowpay_reject(HIM)
with sqlite3.connect(os.environ["AUTOPILOT_DB"]) as c:
    got = dict(c.execute("SELECT url, state FROM items WHERE url LIKE 'https://ex.org/%2'").fetchall())
ck(got.get("https://ex.org/sap2") == "rejected" and got.get("https://ex.org/ok2") != "rejected",
   "the queued SAP job is rejected, the network PM job stays", got)

jsx = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck("/api/autopilot/lessons" in jsx and "/api/autopilot/lessons/forget" in jsx and "What Electronic learned" in jsx,
   "Job Scout shows what was learned, with Forget")
print("test_lessons: %d failure(s)" % len(FAILS))
sys.exit(1 if FAILS else 0)
