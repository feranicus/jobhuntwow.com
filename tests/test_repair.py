"""THE REPAIR (2026-12-19): every unsent job whose documents predate the header fix is re-scored and
re-tailored IN PLACE, every job with no verdict (Models disagree / unavailable) is re-scored, and NOTHING is
sent until he presses Send. Drives the real queue (autopilot.py) on a temp DB; models and the worker are stubs."""
import asyncio
import json
import os
import sqlite3
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_TMP = tempfile.mkdtemp()
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "autopilot.sqlite"),
                   "JHW_TRACKER_DB": os.path.join(_TMP, "tracker.sqlite"), "ALERTS_ENABLED": "0",
                   "SESSION_SECRET": "t" * 40, "AUTOPILOT_USERS": "me@x.org", "JHW_EGRESS_LOOKUP": "0",
                   "JHW_INTENTS": "0", "JHW_JEVSTEP": "0"})
from app import autopilot as ap, tracker, electronic as E, resume_consensus as RC  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


ME = "me@x.org"
Q = {"verdict": "qualified", "why": "Fits: cloud PM", "rule": "quorum", "qv": 3, "votes": []}
H = {"verdict": "hold", "why": "Models disagree - kept on hold", "rule": "no quorum", "qv": 3, "votes": []}
U = {"verdict": "hold", "why": "Models unavailable - will retry", "rule": "only 1", "qv": 3, "votes": []}
R = {"verdict": "rejected", "why": "Construction PM, not tech", "rule": "2 below", "qv": 3, "votes": []}
now = int(time.time())
start = ap.start(ME, [{"url": "https://ex.org/%d" % i, "role": "PM %d" % i, "company": "C%d" % i} for i in range(13)],
                 query="pm", params={})
cid0 = start["campaign"]
SPEC = {  # url index -> (state, why, score, job_id)
    0: ("qualified", "qualified - waiting", Q, "job-a"),                       # Squarely, docs, waiting
    1: ("needs_human", "waiting for 2 answer(s) from you", Q, "job-b"),        # Squarely, Your answer
    2: ("hold", "stuck: no progress on the form", Q, "job-c"),                 # Squarely, Stuck
    3: ("hold", "Models disagree - kept on hold", H, ""),                      # Models disagree
    4: ("hold", "Models unavailable - will retry", U, ""),                     # Models unavailable
    5: ("applied", "site confirmed the submission", Q, "job-f"),               # applied: never touched
    6: ("rejected", "Construction PM, not tech", R, ""),                       # models' rejection: never
    7: ("rejected", "Rejected by you: not my field", dict(R, by="him"), "job-h"),  # his: never
    8: ("needs_human", "Submit was clicked but the site did not confirm", Q, "job-i"),  # maybe sent: never
    9: ("failed", "failed after 3 attempt(s)", Q, "job-j"),                     # Squarely, gave up
    10: ("hold", "Skipped by you", Q, "job-k"),                               # his skip: never
    11: ("qualified", "qualified - waiting", Q, "job-l"),                      # card he MOVED past Tailored
    12: ("hold", "the posting could not be read", R, ""),                     # the MODELS said no: stays no
}
with sqlite3.connect(os.environ["AUTOPILOT_DB"]) as c:
    for i, (st, why, sc, jid) in SPEC.items():
        c.execute("UPDATE items SET state=?, why=?, score=?, job_id=? WHERE url=?",
                  (st, why, json.dumps(sc), jid, "https://ex.org/%d" % i))
    c.execute("UPDATE campaigns SET state='stopped' WHERE id=?", (cid0,))
ids = {}
with sqlite3.connect(os.environ["AUTOPILOT_DB"]) as c:
    for i in SPEC:
        ids[i] = c.execute("SELECT id FROM items WHERE url=?", ("https://ex.org/%d" % i,)).fetchone()[0]
# his pipeline: job-l moved to HR screen; one card he tailored on the Tailor page; one with no link
for jid in ("job-a", "job-b", "job-c", "job-j", "job-l"):
    tracker.record_tailored({"job_id": jid, "email": ME, "jd": {"url": "https://ex.org/" + jid, "company": "C", "title": "PM"},
                             "files": ["resume_c_pm.pdf"]})
tracker.set_stage("job-l", "hr_screen")
tracker.record_tailored({"job_id": "job-manual", "email": ME, "jd": {"url": "https://manual.example.org/pm",
                         "company": "Manual GmbH", "title": "Programme Manager"}, "files": ["resume_manual_pm.pdf"]})
# a Pipeline card for a posting the queue already holds (job 6) must not become a second job for it
tracker.record_tailored({"job_id": "job-dup", "email": ME, "jd": {"url": "https://ex.org/6", "company": "C6", "title": "PM 6"},
                         "files": ["resume_c6_pm.pdf"]})
tracker.record_tailored({"job_id": "job-paste", "email": ME, "jd": {"url": "", "company": "Paste AG", "title": "PM",
                         "text": "pasted text"}, "files": ["resume_paste_pm.pdf"]})

# --- 1. the plan -----------------------------------------------------------------------------------
d = ap.repair(ME, dry_run=True)
ck(d["retailor"] == 5 and d["requalify"] == 2, "dry run: 4 Squarely jobs + 1 Tailor-page card to re-tailor, 2 to re-score", d)
ck(d["maybe_sent"] == 1 and d["no_link"] == 1 and d["from_pipeline"] == 1,
   "a 'Submit was clicked' job is left alone (maybe sent); a card with no link is counted, not guessed", d)
ck(d["campaign"] == "", "a dry run changes nothing")
r = ap.repair(ME)
cid = r["campaign"]
ck(r["ok"] and cid and r["retailor"] == 5, "the repair starts one campaign", r)
with sqlite3.connect(os.environ["AUTOPILOT_DB"]) as c:
    c.row_factory = sqlite3.Row
    got = {i: dict(c.execute("SELECT * FROM items WHERE id=?", (ids[i],)).fetchone()) for i in SPEC}
    new = [dict(x) for x in c.execute("SELECT * FROM items WHERE job_id='job-manual'")]
for i in (0, 1, 2, 9):
    ck(got[i]["campaign"] == cid and got[i]["state"] == "qualified" and got[i]["stage"] == "retailor"
       and got[i]["job_id"] == SPEC[i][3], "Squarely job %d: re-tailor IN PLACE (same job_id, same card)" % i, got[i]["stage"])
for i in (3, 4):
    ck(got[i]["campaign"] == cid and got[i]["state"] == "queued", "no-verdict job %d is re-scored" % i, got[i]["state"])
for i in (5, 6, 7, 8, 10, 11, 12):
    ck(got[i]["campaign"] == cid0 and got[i]["state"] == SPEC[i][0], "job %d (%s) is NOT touched" % (i, SPEC[i][1][:30]))
ck(len(new) == 1 and new[0]["stage"] == "retailor" and new[0]["campaign"] == cid,
   "the Tailor-page card with a link became a re-tailor job on its own card", new)
ck(ap.baseline_campaign(cid, ids[0]) == cid0, "each repaired job keeps its own search's baseline documents")
st = ap.status(ME)
ck(any(cp["id"] == cid and cp["parked"] for cp in st["campaigns"]), "the page sees the run as PARKED (Send button)")

# --- 2. the queue: score, re-tailor, park - never send ------------------------------------------------
seen = []
for _ in range(12):
    cl = ap.claim("twin", [ME]).get("item")
    if not cl:
        break
    seen.append((cl["id"], cl["phase"], cl.get("retailor")))
    if cl["phase"] == "screen":
        ap.report("twin", cl["id"], "qualified", "qualifying", "Fits", score=dict(Q, track="permanent"))
    elif cl["phase"] == "tailor":
        ap.report("twin", cl["id"], "qualified", "tailoring", "TAILORED", score=dict(Q, track="permanent"),
                  job_id=cl.get("job_id") or ("job-new-" + cl["id"][-4:]))
    else:
        ap.report("twin", cl["id"], "applied", "applying", "SENT")
phases = {p for _, p, _ in seen}
ck(any(p == "tailor" and rt for _, p, rt in seen), "a re-tailor job is claimed in the TAILOR phase, flagged retailor", seen[:3])
ck("apply" not in phases, "NOTHING is sent while the run is parked", phases)
ck(ap.claim("twin", [ME]).get("item") is None, "when everything is re-tailored the worker idles - it does not apply")
# --- 3. Send ----------------------------------------------------------------------------------------
ck(ap.send_repaired(ME, cid), "Send flips the run")
ck(not ap.send_repaired("other@x.org", cid), "another account cannot send his run")
nxt = ap.claim("twin", [ME]).get("item")
ck(nxt and nxt["phase"] == "apply", "after Send the repaired jobs are applied", nxt and nxt["phase"])

# --- 4. the worker drops its cache for a re-tailor; the server rebuilds the folder in place ----------
sys.path.insert(0, os.path.join(ROOT, "agent"))
import ast  # noqa: E402
src = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
fn = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef) and n.name == "reusable")
ns = {"CACHE_KEYS": ("jd", "apply_url", "blocked", "score", "why", "job_id", "files", "region", "via_home")}
exec(compile(ast.Module(body=[fn], type_ignores=[]), "reusable", "exec"), ns)


class St:
    values = {"jd": "x" * 500, "score": Q, "job_id": "job-a", "files": ["resume_old.pdf"], "outcome": "tailored"}


ck(ns["reusable"](St(), {"phase": "tailor", "retailor": True}) == {}, "the worker reuses NOTHING for a re-tailor")
ck(ns["reusable"](St(), {"phase": "apply"}).get("job_id") == "job-a", "while an ordinary re-claim still reuses its documents")


async def fake(ptxt, jd, **kw):
    return {"resume": {"headline": "H", "summary": "s" * 400, "highlights": ["h"], "skills": ["a"],
                       "experience": [{"title": "PM", "company": "Colt", "bullets": ["b" * 200]}], "earlier": [],
                       "all_employers": ["Colt"]},
            "cover": RC.normalise_cover({"salutation": "Hiring Team", "opening": "o",
                                         "reasons": [{"headline": "R%d." % i, "why": "w" * 80} for i in range(5)],
                                         "close": "c", "closing": "Kind regards,"}),
            "authors": {"resume": "m", "cover": "m"}, "attempts": [], "audit": {}, "audit_rounds": 0,
            "audit_refused": False, "quality": {}, "errors": {}, "elapsed_ms": 1}


E.RC.tailor = fake
PROF = "## identity\n- full_name: Jane Roe\n\n## contact\n- email: j@x.org\n" + "experience " * 20
JD = {"title": "PM", "company": "OldName", "text": "We need a project manager for cloud migration. " * 10}
m1 = asyncio.run(E.generate(E.GenerateReq(jd=JD, profile=PROF), _user=ME))
folder = E.job_dir(ME, m1["job_id"])
old_files = sorted(f for f in os.listdir(folder) if f.startswith(("resume_", "cover_letter_")))
m2 = asyncio.run(E.generate(E.GenerateReq(jd=dict(JD, company="NewName"), profile=PROF, job_id=m1["job_id"]), _user=ME))
now_files = sorted(f for f in os.listdir(folder) if f.startswith(("resume_", "cover_letter_")))
ck(m2["job_id"] == m1["job_id"], "re-tailored into the SAME job folder (same Pipeline card)")
ck(old_files and not (set(old_files) & set(now_files)) and len(now_files) == 4,
   "the old documents are GONE from the card, only the four new ones remain", (old_files, now_files))
main = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
ck("job_id=_jid" in main and "baseline_campaign(" in main and '"/api/autopilot/repair"' in main and 'action == "send"' in main,
   "the routes: repair, send, re-tailor in place with the search's own baseline")
jsx = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck("/api/autopilot/repair?dry_run=true" in jsx and 'act(camp.id, "send")' in jsx,
   "the page previews the repair, asks, and offers Send on the parked run")

print("test_repair: %d failure(s)" % len(FAILS))
sys.exit(1 if FAILS else 0)
