"""OLD DOCUMENTS ARE REBUILT BY THE SERVER (2026-12-20). His words: "why this resume and cover letter is not redone?
... this is old shit with AWS Practicioner ... make an automated script now to go over all those resumes and cover
letters". rebuild.py finds every unsent Pipeline card whose documents predate the fixes and rebuilds them in place
through electronic.generate - no twin, no worker claim. Temp stores, a stub generator, no network."""
import asyncio
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_TMP = tempfile.mkdtemp()
HIM = "owner@example.org"
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "autopilot.sqlite"),
                   "JHW_TRACKER_DB": os.path.join(_TMP, "tracker.sqlite"), "ALERTS_ENABLED": "0",
                   "SESSION_SECRET": "t" * 40, "AUTOPILOT_USERS": HIM, "JHW_EGRESS_LOOKUP": "0", "JHW_JEVSTEP": "0"})
from app import rebuild as RB, tracker, electronic as E, autopilot as ap  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


GOOD = {"header": {"name": "Evgeny Vainshtein", "application": "Application for X at Y"}, "cover_format": "top5",
        "region_check": "n/a", "cover_layout": "example-2026-12-20", "cover_shape": "ok"}
OLD = {"cover_format": "letter"}                                         # before the header fix: no header at all
JD = "We are hiring a Director of Engineering to own the SDLC of our fintech platform. " * 5


def card(jid, title, company, location, manifest, stage="tailored"):
    tracker.record_tailored({"job_id": jid, "email": HIM, "jd": {"url": "https://x.org/" + jid, "title": title,
                             "company": company, "location": location, "text": JD}, "files": ["resume_a.pdf"]}, jd_text=JD)
    d = E.job_dir(HIM, jid)
    os.makedirs(d, exist_ok=True)
    json.dump(manifest, open(os.path.join(d, "job.json"), "w"))
    if stage != "tailored":
        tracker.set_stage(jid, stage)


# --- 1. what counts as old --------------------------------------------------------------------------------------
ck(RB.stale_reasons(OLD, {}) and RB.stale_reasons({}, {}), "no header record / no manifest = old")
ck(any("Certified" in w for w in RB.stale_reasons(dict(GOOD, header={"name": "AWS Certified Cloud Practitioner",
                                                                     "application": "A"}), {})),
   "the 'AWS Certified Cloud Practitioner' name in the header is old")
ck(RB.stale_reasons(dict(GOOD, cover_format="letter"), {}) == ["the cover letter is not the top-5 format"], "a prose letter is old")
ck(RB.stale_reasons(GOOD, {"location": "Palo Alto, CA"}) == ["a US job without his US paragraph and US address"],
   "his Mudflap card (Palo Alto, CA) without the US paragraph/address is old")
ck(RB.stale_reasons(GOOD, {"title": "Technical Project Manager - New York", "location": ""})
   == ["a US job without his US paragraph and US address"], "his Quantexa card (no location, '- New York' in the title) is old")
ck(RB.stale_reasons(GOOD, {"title": "Senior Technical Product/Project Manager", "location": "Remote",
                           "jd_text": "Remote - Engineering - Full time. New York, New York, United States. About Bask..."})
   == ["a US job without his US paragraph and US address"], "his Bask Health card (Remote, 'New York, United States' in the posting) is old")
ck(RB.stale_reasons(dict(GOOD, region_check="ok"), {"location": "Palo Alto, CA"}) == [] and
   RB.stale_reasons(GOOD, {"location": "Berlin, Germany"}) == [], "current documents are left alone")

ck(RB.stale_reasons(dict(GOOD, header={"name": "Evgeny Vainshtein", "application": ""}), {}) == [],
   "his 'API' card: a posting with NO role has an empty 'Application for' line by design - rebuilt, it is CURRENT "
   "(it was 'rebuilt but still: made before the header fix', forever)")

# --- 2. which cards ---------------------------------------------------------------------------------------------
card("j-mudflap", "Director of Engineering", "mudflap", "Palo Alto, CA", dict(GOOD))
card("j-old", "IT Project Manager", "Acme", "Remote", OLD)
card("j-good", "Cloud PM", "Good", "Berlin, Germany", GOOD)
card("j-moved", "PM", "Moved", "Remote", OLD, stage="hr_screen")
card("j-sent", "PM", "Sent", "Remote", OLD)
tracker.record_sent("j-sent") if hasattr(tracker, "record_sent") else None
with __import__("sqlite3").connect(os.environ["JHW_TRACKER_DB"]) as c:
    c.execute("UPDATE applications SET sent_ts=? WHERE job_id='j-sent'", (1700000000,))
p = RB.plan(HIM)
ids = [x["job_id"] for x in p]
ck(set(ids) == {"j-mudflap", "j-old"}, "only the unsent, unmoved, OLD cards are planned", ids)
ck(ids[0] == "j-mudflap", "US jobs first")
ck(RB.plan("other@x.org") == [], "another account's plan never sees his cards")

# --- 3. the run: the same generate, in place, re-checked afterwards ---------------------------------------------
calls = []


async def fake_gen(g, _user=""):
    calls.append((g.job_id, _user, g.cover_format, g.jd.get("location"), g.profile[:20]))
    m = dict(GOOD, region_check="ok" if g.jd.get("location") == "Palo Alto, CA" else "n/a")
    json.dump(m, open(os.path.join(E.job_dir(_user, g.job_id), "job.json"), "w"))
    return {"job_id": g.job_id, "files": ["resume_x.pdf", "cover_letter_x.pdf"]}

os.makedirs(ap.logs_dir(), exist_ok=True)
open(os.path.join(ap.logs_dir(), "candidate.log"), "w").write("# candidate.md\n## identity\n- full_name: Evgeny\n" + "x" * 500)
r = asyncio.run(RB.run(HIM, generate=fake_gen))
ck(r["state"] == "done" and r["done"] == 2 and r["failed"] == 0, "both old cards rebuilt", {k: r[k] for k in ("state", "done", "failed")})
ck([c[0] for c in calls] == ["j-mudflap", "j-old"] and all(c[1] == HIM and c[2] == "top5" for c in calls),
   "IN PLACE (the card's own job_id), for him, top-5", calls)
ck(calls[0][3] == "Palo Alto, CA", "the card's location goes with it, so the US rules apply")
ck(all(c[4].startswith("# candidate.md") for c in calls), "with the candidate.md the TWIN uses (uploaded), not a guess")
ck(RB.plan(HIM) == [], "afterwards nothing is old - a second round does nothing")


async def lying_gen(g, _user=""):
    return {"job_id": g.job_id, "files": []}          # writes nothing new: the manifest stays old

card("j-old2", "Data PM", "Beta", "Remote", OLD)
r = asyncio.run(RB.run(HIM, generate=lying_gen))
ck(r["failed"] == 1 and "still" in r["items"][-1]["why"], "a 'rebuild' that left the documents old is a FAILURE, said so", r["items"][-1])

calls.clear()
asyncio.run(RB.run(HIM, generate=fake_gen))
ck("j-old2" not in [c[0] for c in calls], "...and it is NOT re-tailored (and paid for) again every round")
RB.request(HIM)
asyncio.run(RB.run(HIM, generate=fake_gen))
ck("j-old2" in [c[0] for c in calls], "...until he presses the button, which tries it again")

# --- 3b. THE REAL generate (stub models), with his real candidate.md: a US card comes back CURRENT --------------
from app import resume_consensus as RC  # noqa: E402
_real_tailor = E.RC.tailor


async def stub_tailor(ptxt, jd, **kw):
    return {"resume": {"headline": "Engineering leader", "summary": "s" * 400, "highlights": ["h"], "skills": ["a"],
                       "experience": [{"title": "PM", "company": "Amazon Web Services", "bullets": ["b" * 200]}],
                       "earlier": [], "all_employers": ["Amazon Web Services"]},
            "cover": RC.normalise_cover({"salutation": "Hiring Team", "opening": "o",
                                         "reasons": [{"headline": "Reason %d." % i, "why": "w" * 80} for i in range(1, 6)],
                                         "close": "c", "closing": "Kind regards,"}),
            "authors": {"resume": "m", "cover": "m"}, "attempts": [], "audit": {}, "audit_rounds": 0,
            "audit_refused": False, "quality": {}, "errors": {}, "elapsed_ms": 1}
cand = os.path.join(ROOT, "agent", "userdata", "candidate.md")
if os.path.exists(cand):
    E.RC.tailor = stub_tailor
    open(os.path.join(ap.logs_dir(), "candidate.log"), "w", encoding="utf-8").write(open(cand, encoding="utf-8").read())
    card("j-us-real", "Director of Engineering", "mudflap2", "Palo Alto, CA", dict(GOOD))
    r = asyncio.run(RB.run(HIM, limit=1))
    it = r["items"][-1]
    ck(it["job_id"] == "j-us-real" and it["ok"], "the REAL generate rebuilds his US card and it comes back current", it)
    m = json.load(open(os.path.join(E.job_dir(HIM, "j-us-real"), "job.json")))
    ck(m.get("region") == "US" and m.get("region_check") == "ok" and "Coastal Highway" in m.get("region_contact", ""),
       "...with his US paragraph and his US address, checked on the DOCX", {k: m.get(k) for k in ("region", "region_check", "region_contact")})
    E.RC.tailor = _real_tailor
else:
    print("  SKIP the real-generate rebuild (agent/userdata/candidate.md not in this checkout)")

card("j-old3", "Ops PM", "Gamma", "Remote", OLD)


class HTTPExc(Exception):
    detail = {"error": "no model in the chain produced a usable document", "per_document": {"resume": "BudgetExceeded: spent"}}


async def broke_gen(g, _user=""):
    raise HTTPExc()

r = asyncio.run(RB.run(HIM, generate=broke_gen))
ck(r["state"] == "paused" and r["failed"] == 1 and "allowance" in r["note"],
   "a spent allowance PAUSES the run after the first refusal and says it continues by itself", r.get("note"))

# --- 3c. one card that crashes does not end the run; every step is in the LIVE log ------------------------------
card("j-crash", "Crash PM", "Boom", "Remote", OLD)
card("j-after", "After PM", "Fine", "Remote", OLD)
seen = []


async def crashing_gen(g, _user=""):
    seen.append(g.job_id)
    if g.job_id == "j-crash":
        raise ValueError("the renderer fell over")
    return await fake_gen(g, _user)

_real_one = RB.rebuild_one


async def crashing_one(owner, job, profile, generate=None):       # a crash OUTSIDE generate (rebuild_one's own code)
    if job["job_id"] == "j-crash":
        seen.append("j-crash")
        raise ValueError("the renderer fell over")
    return await _real_one(owner, job, profile, generate=generate)

RB.rebuild_one = crashing_one
RB.request(HIM)
r = asyncio.run(RB.run(HIM, generate=crashing_gen))
RB.rebuild_one = _real_one
ck("j-crash" in seen and "j-after" in seen and r["state"] == "done", "a card that CRASHES is logged and the run goes on to the next", seen)
lg = RB.read_log(HIM)
ck("=== rebuild started" in lg and "FAILED" in lg and "the renderer fell over" in lg and "REBUILT" in lg
   and "=== rebuild done" in lg, "the live log names every card, why it was old, what happened and how it ended", lg[-400:])
st = RB.status(HIM)
ck("REBUILT" in st["log"] and st["running"] is False, "...and /rebuild carries its last lines for the page")


async def _starts():
    ok = RB.start("tasks@x.org", generate=fake_gen)
    held = len(RB._tasks)
    await asyncio.sleep(0.05)
    return ok, held
ok, held = asyncio.run(_starts())
ck(ok and held >= 1, "start() keeps a STRONG reference to its task (a bare create_task can be garbage-collected mid-run)")

# --- 3d. HIS 16:36 RUN: 45 of 45 'the posting text was never stored on this card' - read it again from the link ---
import sqlite3 as _sq  # noqa: E402
card("j-nolink-text", "Cloud PM", "Acme", "Remote", OLD)
card("j-thin", "Senior Solution Architect", "dynata", "Remote", OLD)
card("j-bare", "", "", "", OLD)
with _sq.connect(os.environ["JHW_TRACKER_DB"]) as c:
    c.execute("UPDATE applications SET jd_text='' WHERE job_id IN ('j-nolink-text','j-thin','j-bare')")
    c.execute("UPDATE applications SET jd_url='' WHERE job_id IN ('j-thin','j-bare')")
fetched = []


async def fake_fetch(url):
    fetched.append(url)
    return {"status": "ok", "text": "We are hiring a Cloud PM to run AWS migrations for banks. " * 20,
            "location": "Berlin, Germany"}

RB._FETCH = fake_fetch
got = []


async def rec_gen(g, _user=""):
    got.append((g.job_id, len(g.jd.get("text") or ""), g.jd.get("location")))
    return await fake_gen(g, _user)

RB.request(HIM)
r = asyncio.run(RB.run(HIM, generate=rec_gen))
RB._FETCH = None
by = {j: (n, loc) for j, n, loc in got}
res = {it["job_id"]: it for it in r["items"]}
ck(fetched == ["https://x.org/j-nolink-text"] and by.get("j-nolink-text", (0,))[0] > 1000,
   "a card with NO stored text is read again from its LINK and rebuilt (it was 'never stored', 45 of 45)", by.get("j-nolink-text"))
ck(res.get("j-thin", {}).get("ok") and by.get("j-thin", (0,))[0] >= 40,
   "a card with no text and no link is rebuilt from its own title and employer, like the worker pads a thin scrape",
   res.get("j-thin"))
ck(res.get("j-bare") and not res["j-bare"]["ok"] and "no title" in res["j-bare"]["why"],
   "only a card with no text, no title and no link is refused - and says so", res.get("j-bare"))
ck("read again from the posting" in RB.read_log(HIM), "the log says WHERE the posting came from")

# --- 3e. HIS BASK HEALTH CARD (17:55): "rebuilt", still Friedberg. The card said 'Remote'; the posting's HEADER says
#          'New York, New York, United States' and no description carries it. Workable's own job JSON does.
from app import jd_ingest as JI, usjob as US  # noqa: E402
WK = {"title": "Senior Technical Product/Project Manager", "remote": True, "workplace": "remote",
      "location": {"city": "New York", "country": "United States", "countryCode": "US", "region": "New York"}}
ck(JI.workable_location(WK) == "Remote - New York, New York, United States"
   and US.north_america(JI.workable_location(WK), "", "") == "US",
   "Workable's job JSON gives the posting's own location, and it reads as the US", JI.workable_location(WK))
ck(JI._RE_WORKABLE.search("https://apply.workable.com/bask-health-1/j/FFF8DD3AD1/").group("sc") == "FFF8DD3AD1",
   "a Workable link is recognised (his Bask URL)")
import inspect as _insp  # noqa: E402
ck("_workable" in _insp.getsource(JI.from_url).split("for parser in")[1].split(":")[0],
   "WIRED: from_url (the Tailor page's link reader, and the posting-location lookup) tries the Workable reader")
BZ = {"id": "e32f8e535613", "name": "Technical Project Manager (Agile Delivery)", "salary": "$110,000 - $150,000 / year",
      "location": {"country": {"name": "United States", "id": "US"}, "state": {"id": "TX", "name": "Texas"},
                   "city": "Dallas", "is_remote": True, "name": "Dallas, TX"}}
ck(JI.breezy_location(BZ) == "Remote - Dallas, TX, United States" and US.north_america(JI.breezy_location(BZ), "", "") == "US",
   "his URRLY card: Breezy's public feed gives 'Dallas, TX' - read as the US", JI.breezy_location(BZ))
ck(JI.breezy_location({"location": {"country": {"name": "Philippines"}, "name": "Manila, undefined", "is_remote": True}})
   == "Remote - Manila, Philippines", "...and Breezy's 'undefined' never reaches a document")
ck(JI._RE_BREEZY.search("https://urrly.breezy.hr/p/e32f8e535613-technical-project-manager-agile-delivery").group("pid")
   == "e32f8e535613" and "_breezy" in _insp.getsource(JI.from_url).split("for parser in")[1].split(":")[0],
   "a Breezy link is recognised and WIRED into the link reader")
ck(asyncio.run(JI.posting_location("Remote", "https://apply.workable.com/x/j/ABC")) == "Remote",
   "under the test suites' no-network flag the lookup is NOT made (tests never reach the internet)")
card("j-bask", "Senior Technical Product/Project Manager", "Bask Health", "Remote",
     dict(GOOD, region_check="n/a"))
with _sq.connect(os.environ["JHW_TRACKER_DB"]) as c:
    c.execute("UPDATE applications SET jd_text=?, jd_url=? WHERE job_id='j-bask'",
              ("About Bask: a SaaS platform for digital health. You must know how to code. " * 8,
               "https://apply.workable.com/bask-health-1/j/FFF8DD3AD1/"))
ck("j-bask" not in [x["job_id"] for x in RB.plan(HIM)], "fixture: as the card stood, it looked CURRENT - the defect")
asked = []


async def fake_locate(url):
    asked.append(url)
    return "Remote - New York, New York, United States"

RB._LOCATE = fake_locate
got.clear()
RB.request(HIM)
r = asyncio.run(RB.run(HIM, generate=rec_gen))
RB._LOCATE = None
ck(asked == ["https://apply.workable.com/bask-health-1/j/FFF8DD3AD1/"], "the posting's location is asked ONCE, for the 'Remote' card", asked)
ck("j-bask" in [j for j, n, loc in got] and dict((j, loc) for j, n, loc in got)["j-bask"] == "Remote - New York, New York, United States",
   "...the card is now a US job, is REBUILT, and the tailor gets the posting's location", got)
ck((tracker.get("j-bask") or {}).get("location") == "Remote - New York, New York, United States", "...and the card keeps it")
ck("location of j-bask read from the posting" in RB.read_log(HIM), "the log says where the location came from")
main_src = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
ck("_ji.posting_location(jd.get(\"location\") or \"\", it.get(\"url\", \"\")" in main_src,
   "WIRED: the worker's tailor asks the posting's location too, so a NEW 'Remote' US job is right the first time")

# --- 4. wired --------------------------------------------------------------------------------------------------
main = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
ck("def electronic_rebuild_status(user: str = Depends(require_user))" in main
   and "async def electronic_rebuild_start(user: str = Depends(require_user))" in main, "the routes are per signed-in account")
ck("_rebuild.scheduler()" in main and "_rebuild._tasks.add(_t)" in main, "it runs by itself: the scheduler starts with the app, held")
ck('@app.get("/api/electronic/rebuild/log")' in main and "_rb.start(user)" in main, "the log downloads; the button starts a held task")
pj = open(os.path.join(ROOT, "frontend", "src", "pages", "Pipeline.jsx"), encoding="utf-8").read()
ck("<Rebuild />" in pj and "/api/electronic/rebuild" in pj and "/api/electronic/rebuild/log" in pj and "s.log" in pj,
   "the Pipeline shows how many cards are old, the button, progress, the LIVE log and its download")
src = open(os.path.join(ROOT, "backend", "app", "rebuild.py"), encoding="utf-8").read()
ck('os.environ.get("JHW_BOARDS_SWEEP") == "0"' in src, "never on the staging twin (no synthetic rebuilds paid for)")
# --- a card he opens himself (27 Dec 2026: a rejected card of 12 Dec showed an old CV and said nothing) ----------
card("j-rej", "Senior IT Project Manager", "Planet Example", "Berlin", OLD, stage="rejected")
E_DIR = E.job_dir(HIM, "j-rej")
open(os.path.join(E_DIR, "resume_a.pdf"), "wb").write(b"%PDF-1")
_files, RB._files = RB._files, lambda o, j: ["resume_a.pdf"]
ck("j-rej" not in [x["job_id"] for x in RB.plan(HIM)], "a rejected card is not redone by itself")
d_ = tracker.detail("j-rej")
ck(d_["old_papers"]["why"] and not d_["old_papers"]["sent"], "but it says that its papers are old", d_.get("old_papers"))
ck(RB.old_papers(HIM, "j-rej") != [], "and they are never mailed")


async def press(who, gen):
    ok = RB.redo(who, "j-rej", generate=gen)
    for t in list(RB._tasks):
        await t
    return ok
ck(asyncio.run(press("other@x.org", fake_gen)) is False, "only his own card")
ck(asyncio.run(press(HIM, fake_gen)) is True and tracker.detail("j-rej")["old_papers"] == {} and tracker.get("j-rej")["stage"] == "rejected", "his button writes them again, the card stays rejected", tracker.detail("j-rej").get("old_papers"))
tracker.record_sent("j-rej", email=HIM)
ck(asyncio.run(press(HIM, fake_gen)) is False, "what an employer got is never replaced")
RB._files = _files
print("test_rebuild: %d failure(s)" % len(FAILS))
sys.exit(1 if FAILS else 0)
