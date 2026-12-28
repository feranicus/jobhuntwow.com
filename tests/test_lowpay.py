"""HIS LOW PAY / HYBRID RULES (2026-12-20, his account only): the qualifier applies them to every job it scores,
and the "Low Pay Reject" button applies them to what is already queued and on his board. Temp DBs, stub models."""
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
from app import autopilot as ap, tracker, qualify as Q  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


r = __import__("subprocess").run([sys.executable, os.path.join(ROOT, "backend", "app", "lowpay.py")],
                                 capture_output=True, encoding="utf-8", errors="replace", timeout=60)
ck(r.returncode == 0 and "0 failure(s)" in r.stdout, "lowpay.py selftest (regions, salaries, hybrid, precision)",
   "\n".join(l for l in r.stdout.splitlines() if "FAIL" in l)[:500])
ck(ap.is_main(HIM) and not ap.is_main("other@x.org"), "fixture: he is the main account, the other user is not")

# --- 1. the qualifier, his account only ---------------------------------------------------------------
calls = []


async def ask(role, msgs):
    calls.append(role)
    return json.dumps({"score": 9, "why": "Cloud PM"})

JD = "We migrate our cloud platform to AWS; network, security and SaaS integration. Fully remote. "
for title, loc, jd, want in (("Senior Solution Consultant", "Remote", JD, "Low pay: consultant"),
                             ("IT Project Manager", "Warsaw, Poland", JD, "Low pay: Eastern Europe"),
                             ("IT Project Manager", "São Paulo, Brazil", JD, "Low pay: LATAM"),
                             ("IT Project Manager", "Remote", JD + "Salary: $95,000 - $110,000 per year.", "Low pay: salary"),
                             ("IT Project Manager", "Munich, Germany (Hybrid)", JD.replace("Fully remote. ", ""), "Hybrid:")):
    calls.clear()
    r = asyncio.run(Q.qualify(title, "Acme", jd, "cv", ask=ask, location=loc, owner_rules=True))
    ck(r["verdict"] == "rejected" and r["why"].startswith(want) and not calls, "%s / %s -> %s, no model called" % (title, loc, want), r["why"])
calls.clear()
r = asyncio.run(Q.qualify("IT Project Manager", "Acme", JD + "Salary: $140,000 - $170,000.", "cv", ask=ask, location="Remote", owner_rules=True))
ck(r["verdict"] == "qualified" and calls, "a well-paid remote job goes on to the models", r["verdict"])
calls.clear()
r = asyncio.run(Q.qualify("IT Project Manager", "Acme", JD, "cv", ask=ask, location="Warsaw, Poland", owner_rules=False))
ck(r["verdict"] == "qualified", "ANOTHER user's Warsaw job is not touched by his rules", r["verdict"])
main = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
ck('owner_rules=_ap.is_main(it.get("owner", ""))' in main.split("async def autopilot_qualify")[1][:2500],
   "the qualify route turns the rules on for HIS account only")

# --- 2. the button ---------------------------------------------------------------------------------
st = ap.start(HIM, [{"url": "https://ex.org/%d" % i, "role": t, "company": "C%d" % i, "location": l} for i, (t, l) in enumerate((
    ("Solution Consultant", "Remote"),                 # 0 consultant
    ("IT Project Manager", "Kyiv, Ukraine"),           # 1 Eastern Europe
    ("IT Project Manager", "Remote - LATAM"),          # 2 LATAM
    ("IT Project Manager", "Remote"),                  # 3 stored posting: salary 100k -> low pay
    ("IT Project Manager", "Munich, Germany"),         # 4 stored posting: hybrid
    ("IT Project Manager", "Remote"),                  # 5 stored posting: fine
    ("IT Project Manager", "Remote"),                  # 6 never read -> re-score
    ("IT Project Manager", "Warsaw, Poland"),          # 7 APPLIED - never touched
    ("Solution Consultant", "Remote"),                 # 8 his Skip - never touched
    ("IT Project Manager", "Remote"),                  # 9 Submit clicked - never touched
))], query="pm")
cid0 = st["campaign"]
SET = {0: ("hold", "x", ""), 1: ("qualified", "qualified", ""), 2: ("needs_human", "waiting for 1 answer(s) from you", ""),
       3: ("qualified", "qualified", "job-3"), 4: ("hold", "stuck", "job-4"), 5: ("qualified", "qualified", "job-5"),
       6: ("hold", "Models disagree - kept on hold", ""), 7: ("applied", "site confirmed", "job-7"),
       8: ("hold", "Skipped by you", ""), 9: ("needs_human", "Submit was clicked but the site did not confirm", "job-9")}
with sqlite3.connect(os.environ["AUTOPILOT_DB"]) as c:
    for i, (s_, w, j) in SET.items():
        c.execute("UPDATE items SET state=?, why=?, job_id=?, score=? WHERE url=?",
                  (s_, w, j, json.dumps({"verdict": "qualified", "why": "Fits", "qv": 3}), "https://ex.org/%d" % i))
    c.execute("UPDATE campaigns SET state='stopped' WHERE id=?", (cid0,))
    ids = {i: c.execute("SELECT id FROM items WHERE url=?", ("https://ex.org/%d" % i,)).fetchone()[0] for i in SET}
POST = {"job-3": JD + "Salary: $100,000 per year.", "job-4": "Cloud migration. Workplace type: Hybrid. 3 days in the office.",
        "job-5": JD + "Base salary $150,000.", "job-7": "x", "job-9": JD + "Salary $90,000 per year."}
for jid, txt in POST.items():
    tracker.record_tailored({"job_id": jid, "email": HIM, "jd": {"url": "https://ex.org/" + jid, "title": "IT Project Manager",
                             "company": "C", "text": txt}, "files": ["resume_c_pm.pdf"]}, jd_text=txt)
tracker.record_tailored({"job_id": "job-manual", "email": HIM, "jd": {"url": "https://m.example.org/1", "title": "SAP Consultant",
                         "company": "M", "location": "Berlin", "text": JD}, "files": ["resume_m.pdf"]}, jd_text=JD)

ck(ap.lowpay_reject("other@x.org").get("ok") is False, "another account cannot run his rule set")
p = ap.lowpay_reject(HIM, dry_run=True)
ck(p["rejected"] == 5 and p["cards"] == 1 and p["rescore"] == 1 and p["campaign"] == "",
   "preview: 5 queue jobs + 1 Tailor-page card rejected, 1 never-read job to re-score; nothing changed", p)
ck(p["low_pay"] == 5 and p["hybrid"] == 1, "split by reason: low pay vs hybrid", (p["low_pay"], p["hybrid"]))
r = ap.lowpay_reject(HIM)
with sqlite3.connect(os.environ["AUTOPILOT_DB"]) as c:
    c.row_factory = sqlite3.Row
    got = {i: dict(c.execute("SELECT * FROM items WHERE id=?", (ids[i],)).fetchone()) for i in SET}
for i, want in ((0, "Low pay: consultant"), (1, "Low pay: Eastern Europe"), (2, "Low pay: LATAM"), (3, "Low pay: salary"),
                (4, "Hybrid:")):
    ck(got[i]["state"] == "rejected" and got[i]["why"].startswith(want), "job %d rejected: %s" % (i, want), got[i]["why"])
ck(json.loads(got[3]["score"])["verdict"] == "rejected" and ap.fit_of(got[3]["score"], "rejected", got[3]["why"])["why"].startswith("Low pay"),
   "the FIT column says why (Low pay ...)")
ck(got[5]["state"] == "qualified", "a well-paid remote job stays", got[5]["state"])
ck(got[6]["state"] == "queued" and got[6]["campaign"] == r["campaign"] and r["campaign"], "the never-read job is re-scored in a parked run")
for i in (7, 8, 9):
    ck(got[i]["state"] == SET[i][0], "job %d (%s) is NOT touched" % (i, SET[i][1][:28]))
ck(tracker.get("job-3")["stage"] == "rejected" and tracker.get("job-manual")["stage"] == "rejected"
   and tracker.get("job-5")["stage"] == "tailored" and tracker.get("job-7")["stage"] != "rejected",
   "Pipeline cards: the rejected ones move to Rejected (Tailor-page card too), the rest stay")
ck(any(cp["id"] == r["campaign"] and cp["parked"] for cp in ap.status(HIM)["campaigns"]), "the re-score run sends nothing")
jsx = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck("/api/autopilot/lowpay?dry_run=true" in jsx and "s && s.full && <button" in jsx and '"Low Pay Reject" : "Reject by my rules"' in jsx,
   "the 'Low Pay Reject' button: him and the members (each by own rules, 28 Dec 2026), previewed and confirmed")
print("test_lowpay: %d failure(s)" % len(FAILS))
sys.exit(1 if FAILS else 0)
