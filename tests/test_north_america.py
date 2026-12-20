"""US AND CANADIAN JOBS (2026-12-19, his order): every cover letter for a US or Canadian job carries HIS paragraph -
CyberGod LLC in Delaware, the US companies he worked for (AWS, Red Hat, NetApp), based in Germany, B2B freelancer
since 2019, US/Canadian hours, no visa needed - printed by CODE, word for word. The qualifier classifies the
job as North American, refuses what a remote B2B freelancer cannot give, and scores the rest on that basis."""
import asyncio
import json
import os
import re
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_TMP = tempfile.mkdtemp()
os.environ.update({"DATA_DIR": _TMP, "SESSION_SECRET": "t" * 40, "ALERTS_ENABLED": "0", "JHW_EGRESS_LOOKUP": "0",
                   "JHW_TRACKER_DB": os.path.join(_TMP, "tracker.sqlite"), "JHW_JEVSTEP": "0"})
from app import electronic as E, resume_consensus as RC, qualify as Q, usjob  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


NOTE = ("I have a US-based company, CyberGod LLC, registered in Delaware (16192 Coastal Highway, Lewes, DE 19958), and "
        "I have worked for many US companies before, among them AWS, Red Hat and NetApp. I am based in Germany and work "
        "as a freelancer on a B2B contract basis. I can easily work US or Canadian hours. I do not need a US visa.")
PROFILE = ("## identity\n- full_name: Jane Roe\n\n## contact\n- email: j@x.org\n- city: Friedberg\n- country: Germany\n\n"
           "## us_presence\n- us_company: CyberGod LLC\n- us_cover_letter_note: \"%s\"   # her words\n\n"
           "## work_experience\n- work_1:\n    company: Amazon Web Services\n" % NOTE) + "experience " * 30
seen = []


async def fake(ptxt, jd, **kw):
    seen.append(RC.cover_user(ptxt, jd, kw.get("cover_format")))
    return {"resume": {"headline": "H", "summary": "s" * 400, "highlights": ["h"], "skills": ["a"],
                       "experience": [{"title": "PM", "company": "Amazon Web Services", "bullets": ["b" * 200]}],
                       "earlier": [], "all_employers": ["Amazon Web Services"]},
            "cover": RC.normalise_cover({"salutation": "Hiring Team", "opening": "o",
                                         "reasons": [{"headline": "Reason %d." % i, "why": "w" * 80} for i in range(1, 6)],
                                         "close": "THE CLOSE LINE.", "closing": "Kind regards,"}),
            "authors": {"resume": "m", "cover": "m"}, "attempts": [], "audit": {}, "audit_rounds": 0,
            "audit_refused": False, "quality": {}, "errors": {}, "elapsed_ms": 1}


E.RC.tailor = fake
TXT = "We are hiring a remote Director of Engineering to own the SDLC and scale our cloud platform. " * 4


def letter(location):
    m = asyncio.run(E.generate(E.GenerateReq(jd={"title": "Director", "company": "Acme", "location": location,
                                                 "text": TXT}, profile=PROFILE), _user="na@x.org"))
    d = E.job_dir("na@x.org", m["job_id"])
    f = [x for x in m["files"] if x.startswith("cover_letter_") and x.endswith(".docx")][0]
    with zipfile.ZipFile(os.path.join(d, f)) as z:
        t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", z.read("word/document.xml").decode("utf-8")))
    return m, t


for loc, want in (("Austin, TX", "US"), ("Remote - United States", "US"), ("Toronto, ON", "CA"), ("Vancouver, Canada", "CA")):
    m, t = letter(loc)
    ck(m["region"] == want and m["region_note_used"], "%s is a %s job and the paragraph is used" % (loc, want), m["region"])
    ck(NOTE in t, "%s: HER paragraph is in the letter, word for word" % loc)
    ck(t.index("Reason 5.") < t.index("CyberGod LLC") < t.index("THE CLOSE LINE."), "%s: after the five reasons, before the close" % loc)
    ck("NORTH AMERICAN EMPLOYER" in seen[-1], "%s: the writer is told not to write its own version" % loc)
m, t = letter("Berlin, Germany")
ck(m["region"] == "" and "CyberGod" not in t and "NORTH AMERICAN" not in seen[-1], "a European job gets no US paragraph")

ck(usjob.north_america("Remote (Canada)", "You must be authorized to work in the United States or Canada.") == "CA",
   "a Canadian LOCATION wins over a posting that also names the US")
# --- the qualifier ------------------------------------------------------------------------------
calls = []


def asker(scores):
    it = iter(scores)

    async def ask(role, msgs):
        calls.append(msgs)
        return json.dumps({"score": next(it), "why": "Cloud PM - his field"})
    return ask


JD_OK = "Fully remote. We migrate our cloud platform to AWS; network, security and SaaS integration. Contractors welcome."
for jd, loc, why in (("Candidates must reside in the United States. " + JD_OK, "Austin, TX", "Must live in the US/Canada"),
                     ("Must be a US citizen. " + JD_OK, "Remote - United States", "Citizens only"),
                     ("W2 only. Cloud platform migration to AWS, network and security.", "New York, NY", "Employees only"),
                     ("On-site in our Toronto office, cloud platform migration to AWS and security.", "Toronto, ON", "On-site")):
    calls.clear()
    r = asyncio.run(Q.qualify("IT Project Manager", "Acme", jd, "cv", ask=asker([9, 9]), location=loc))
    ck(r["verdict"] == "rejected" and r["why"].startswith(why) and "Germany" in r["why"] and not calls,
       "%s: refused by CODE, no model called" % why, r["why"])
calls.clear()
r = asyncio.run(Q.qualify("IT Project Manager", "Acme", JD_OK, "cv", ask=asker([8, 8]), location="Remote - United States"))
ck(r["verdict"] == "qualified" and r["region"] == "US" and "THIS IS A US JOB" in calls[0][0]["content"],
   "a remote US job is scored WITH his B2B-from-Germany basis, and classified US", r.get("region"))
calls.clear()
r = asyncio.run(Q.qualify("IT Project Manager", "Acme", JD_OK, "cv", ask=asker([8, 8]), location="Calgary, AB"))
ck(r["region"] == "CA" and "THIS IS A Canadian JOB" in calls[0][0]["content"], "a Canadian job likewise", r.get("region"))
calls.clear()
r = asyncio.run(Q.qualify("IT Project Manager", "Acme", JD_OK, "cv", ask=asker([8, 8]), location="Munich, Germany"))
ck(r["region"] == "" and "JOB. He lives in Germany" not in calls[0][0]["content"], "a European job is not")

main = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
aq = main.split("async def autopilot_qualify")[1][:2500]
at = main.split("async def autopilot_tailor")[1][:3500]
ck('location=it.get("location", "")' in aq, "the queue's job location reaches the qualifier")
ck('jd["location"] = it["location"]' in at and "MUST include this" not in at,
   "the Tailor gets the location; the paragraph is no longer handed to a model to paraphrase")
wk = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
ck('("track", "engagement", "ev", "region")' in wk, "the worker stores the region in the score")
print("test_north_america: %d failure(s)" % len(FAILS))
sys.exit(1 if FAILS else 0)
