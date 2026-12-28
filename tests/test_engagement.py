"""CONTRACT / FREELANCE SEARCH AND THE SEPARATE CONTRACT TRACK (2026-12-18).

End to end, offline: the classifier (engagement.py selftest), the live listing -> Scout row, the search's
engagement filter on BOTH the index and the live boards, the board's own 'Contract' filter, the qualifier's
code gates (his rate floor / minimum duration / the search's mode) and its separate rubric and bar, the
profile bank -> candidate.md -> preferences round trip, the stored track and the results filter by track,
and the worker carrying the track into the score. Models, the sidecar and the index are stubs."""
import ast
import asyncio
import io
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_TMP = tempfile.mkdtemp()
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "autopilot.sqlite"),
                   "JHW_TRACKER_DB": os.path.join(_TMP, "tracker.sqlite"), "ALERTS_ENABLED": "0",
                   "SESSION_SECRET": "test-secret-not-used-in-prod", "AUTOPILOT_USERS": "me@x.org",
                   "EVER_JOBS_API_KEY": "k-test", "JHW_INTENTS": "0", "JHW_JEVSTEP": "0",
                   "JHW_EGRESS_LOOKUP": "0", "JEV_URL": ""})

from app import engagement as E, ever_jobs, scout_run, qualify as q, profiles as P, autopilot as ap  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


run = lambda co: asyncio.new_event_loop().run_until_complete(co)  # noqa: E731
today = time.strftime("%Y-%m-%d")

# --- 1. the classifier's own contract -------------------------------------------------------------
r = subprocess.run([sys.executable, os.path.join(ROOT, "backend", "app", "engagement.py")], capture_output=True,
                   encoding="utf-8", errors="replace", timeout=60)
ck(r.returncode == 0 and "0 failure(s)" in r.stdout, "engagement.py selftest passes (vocabulary, precision, rates, prefs)",
   "\n".join(l for l in r.stdout.splitlines() if "FAIL" in l)[:600])

# --- 2. a live listing -> a Scout row that carries its engagement ---------------------------------
job, why = ever_jobs.to_job({"site": "linkedin", "title": "IT Project Manager", "companyName": "Acme",
                             "jobUrl": "https://example.org/c/1", "datePosted": today, "jobType": ["contract"],
                             "description": "Initial 6 month contract. Rate: 700 EUR per day. Remote."}, "2000-01-01")
eng = (job or {}).get("engagement") or {}
ck(eng.get("kind") == "contract" and eng.get("duration_months") == 6 and (eng.get("rate") or {}).get("min") == 700,
   "to_job reads jobType + description: contract, 6 months, EUR 700/day", eng)
ck(len(json.dumps(eng)) < 700, "the row carries a SMALL engagement dict, never the description", len(json.dumps(eng)))

# --- 3. the search: index AND live filtered by engagement, the board's Contract filter asked -------
asked = []


class FakeResp(io.BytesIO):
    def close(self):
        pass


LIVE = [("Senior Project Manager", "Permanent position with pension scheme.", None, "https://example.org/l/perm"),
        ("Project Manager", "Freiberuflich. Laufzeit: 6 Monate. Tagessatz: 800 EUR", None, "https://example.org/l/free"),
        ("Project Manager", "We build great products.", None, "https://example.org/l/plain")]


def opener(req, timeout=None):
    body = json.loads(req.data)
    asked.append(body)
    lines = []
    if "linkedin" in body["siteType"]:
        lines = [{"type": "job", "data": {"site": "linkedin", "title": t, "companyName": "Co", "jobUrl": u,
                  "datePosted": today, "description": d, "location": {"country": "Germany"}}} for t, d, _, u in LIVE]
    lines.append({"type": "end", "complete": True})
    return FakeResp(("\n".join(json.dumps(x) for x in lines) + "\n").encode())


INDEX = [{"id": "i1", "url": "https://example.org/i/1", "role": "Interim Project Manager", "company": "A", "posted": today},
         {"id": "i2", "url": "https://example.org/i/2", "role": "Project Manager", "company": "B", "posted": today},
         {"id": "i3", "url": "https://example.org/i/3", "role": "Project Manager - Permanent", "company": "C", "posted": today}]
scout_run.ats_feed.search = lambda *a, **k: {"jobs": [dict(j) for j in INDEX], "total": len(INDEX), "note": "stub index"}


def search(params):
    asked.clear()
    rid = scout_run.start("me@x.org", dict({"query": "project manager", "live": True}, **params), opener=opener, wait=True)
    res = scout_run.results(rid, "me@x.org")
    return {j["url"].rsplit("/", 1)[-1]: j for j in res["jobs"]}, scout_run.state(rid, "me@x.org"), res


got, st, res = search({"engagement": "freelance"})
ck(set(got) == {"1", "free"}, "freelance search keeps the interim title and the freiberuflich posting, nothing else", sorted(got))
ck(st["dropped"].get("engagement", 0) >= 3, "the dropped ones are COUNTED as 'engagement'", st["dropped"])
ck("[engagement]" in "\n".join(st["lines"]), "the log says what the engagement filter did")
ck(asked and all(b.get("jobType") == "contract" for b in asked), "the boards are asked for their own Contract job type")
got, st, res = search({"engagement": "freelance", "engagement_unknown": True})
ck({"1", "free", "2", "plain"} <= set(got) and "perm" not in got and "3" not in got,
   "'keep jobs that don't say' keeps the unstated ones and still drops a stated permanent", sorted(got))
got, st, res = search({"engagement": "permanent"})
ck(set(got) == {"2", "3", "perm", "plain"} and not any(b.get("jobType") for b in asked),
   "permanent search keeps stated + unstated, drops contracts, never asks for a job type", sorted(got))
got, st, res = search({})
ck(len(got) == 6 and all(isinstance(j.get("engagement"), dict) for j in got.values()),
   "'any' filters nothing, and every row still carries its badge", sorted(got))
ck(res.get("engagement_counts", {}).get("interim") == 1 and res["engagement_counts"].get("freelance") == 1,
   "results count each engagement kind", res.get("engagement_counts"))

# --- 4. the qualifier: code gates first, then the contract rubric and bar --------------------------
calls = []


def asker(scores):
    it = iter(scores)

    async def ask(role, msgs):
        calls.append(msgs)
        return json.dumps({"score": next(it), "why": "Cloud migration PM"})
    return ask


PROF = ("# me\n## contract_preferences\n- open_to_contract: Yes - contract and permanent\n- min_day_rate: 700\n"
        "- day_rate_currency: EUR\n- min_contract_months: 6\n")
TECH = " cloud migration, AWS, network and security workstreams, SaaS integration."
calls.clear()
r = run(q.qualify("IT Project Manager", "Acme", "6 month contract, 500 EUR per day." + TECH, PROF, ask=asker([9, 9]),
                  jev_vote=None))
ck(r["verdict"] == "rejected" and "below your EUR 700" in r["why"] and not calls,
   "a stated rate under his floor is refused by CODE, no model called", (r["why"], len(calls)))
calls.clear()
r = run(q.qualify("IT Project Manager", "Acme", "3 month contract, 900 EUR per day." + TECH, PROF, ask=asker([9, 9])))
ck(r["verdict"] == "rejected" and "3-month" in r["why"] and not calls, "too short a contract is refused by code", r["why"])
calls.clear()
r = run(q.qualify("IT Project Manager", "Acme", "Permanent position, pension scheme." + TECH, PROF, ask=asker([9, 9]),
                  engagement_mode="freelance"))
ck(r["verdict"] == "rejected" and r["why"].startswith("Permanent role - this search") and not calls,
   "a contract search refuses a posting that SAYS permanent", r["why"])
calls.clear()
r = run(q.qualify("IT Project Manager", "Acme", "12 month contract, 800 EUR per day." + TECH, PROF, ask=asker([6, 6])))
sysmsg = " ".join(m_["content"] for m_ in calls[0]) if calls else ""
ck(r["verdict"] == "qualified" and r["track"] == "contract" and "contract track" in r["rule"],
   "a fitting contract is scored on the CONTRACT track", (r["verdict"], r["rule"]))
ck("contract desk" in sysmsg and "DAY ONE" in sysmsg and "ENGAGEMENT (read by code" in calls[0][1]["content"],
   "the models get the contract desk's rubric and the engagement line")
calls.clear()
r = run(q.qualify("IT Project Manager", "Acme", "12 month contract, 800 EUR per day." + TECH, PROF, ask=asker([5, 5, 5])))
ck(r["verdict"] == "rejected", "the contract bar is CONTRACT_MIN_SCORE, not the lower technical-title bar",
   (r["verdict"], r["rule"]))
calls.clear()
r = run(q.qualify("IT Project Manager", "Acme", "Permanent role." + TECH, PROF, ask=asker([5, 5])))
ck(r["verdict"] == "qualified" and r["track"] == "permanent" and "contract desk" not in " ".join(m_["content"] for m_ in calls[0]),
   "a permanent job keeps the permanent rubric and bar (5 on a technical title)", (r["verdict"], r["track"]))
r = run(q.qualify("Junior Project Manager", "Acme", "contract", PROF, ask=asker([9, 9])))
ck("track" in r and "engagement" in r, "every verdict carries the track, the title-veto one too")

# --- 5. the profile bank -> candidate.md -> the preferences the gate reads -------------------------
for k, v in [("open_to_contract", "Only contract / freelance"), ("min_day_rate", "750"), ("day_rate_currency", "EUR"),
             ("min_contract_months", "3")]:
    ok, why = P.answer_bank("u@x.org", k, v)
    ck(ok, "bank answer %s accepted" % k, why)
md = P.render_candidate_md("u@x.org", "u@x.org")
pr = E.prefs_from_text(md)
ck(pr.get("min_day_rate") == "750" and pr.get("open_to_contract") == "Only contract / freelance",
   "the rendered candidate.md carries ## contract_preferences the gate parses", pr)
ck("- day_rate: " in md, "a form's day-rate question is answered from HIS figure (screening_defaults)")
sec = P.contract_section("u@x.org")
ck(sec.startswith("\n## contract_preferences") and E.prefs_from_text("# hand-written\n" + sec) == pr,
   "contract_section() (appended to a hand-written profile) parses to the same preferences")
ck(all(not b.get("required") for b in P.BANK if b["key"] in P.CONTRACT_KEYS), "every contract question is OPTIONAL")
ck(all(b.get("sensitive") for b in P.BANK if b["key"] in ("min_day_rate", "day_rate_currency")), "the rate is sensitive")

# --- 6. the stored track and the results filter by track -------------------------------------------
out = ap.start("me@x.org", [{"url": "https://example.org/t/%d" % i, "role": "PM %d" % i} for i in range(3)], query="pm",
               params={"engagement": "contract"})
ck(out.get("ok") and ap.campaign_params(out.get("campaign") or out.get("id") or "").get("engagement") == "contract",
   "the campaign keeps the search's engagement for the qualifier", out)
import sqlite3  # noqa: E402
with sqlite3.connect(os.environ["AUTOPILOT_DB"]) as c:
    ids = [r[0] for r in c.execute("SELECT id FROM items WHERE owner='me@x.org' ORDER BY url")]
    for i, tr in zip(ids, ["contract", "permanent", "contract"]):
        c.execute("UPDATE items SET state='rejected', score=? WHERE id=?",
                  (json.dumps({"verdict": "rejected", "why": "x", "track": tr,
                               "engagement": {"kind": tr, "label": tr.title()}}), i))
s_all = ap.status("me@x.org", page=0, state="")
s_con = ap.status("me@x.org", page=0, state="", track="contract")
ck(s_all["track_counts"] == {"contract": 2, "permanent": 1, "unstated": 0}, "track counts", s_all.get("track_counts"))
ck(len(s_con["recent"]) == 2 and all(x["fit"].get("track") == "contract" for x in s_con["recent"]),
   "the contract filter shows only the contract track, each FIT carrying its track", [x["fit"] for x in s_con["recent"]])
ck(len(ap.status("me@x.org", track="nonsense")["recent"]) == 3, "an unknown track filters nothing")
ck(ap.campaign_params("no-such") == {}, "an unknown campaign has no params, never raises")

# --- 7. WIRING: the route passes the campaign's mode and the bank's section; the worker keeps the track --
def src(path):
    return open(os.path.join(ROOT, path), encoding="utf-8").read()


def fn(path, name):
    t = ast.parse(src(path))
    for n in ast.walk(t):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name:
            return ast.get_source_segment(src(path), n)
    return ""


aq = fn("backend/app/main.py", "autopilot_qualify")
ck("engagement_mode=mode" in aq and "campaign_params" in aq and "contract_section" in aq,
   "autopilot_qualify passes the campaign's engagement and appends the bank's contract terms")
nq = fn("agent/autopilot_worker.py", "n_qualify")
ck('"track"' in nq and '"engagement"' in nq, "the worker carries track + engagement into the stored score")
sr = fn("backend/app/main.py", "scout_run_start")
ck('"engagement"' in sr and '"engagement_unknown"' in sr, "the run route passes engagement + engagement_unknown")
ck("engagement_drop(job, p)" in fn("backend/app/scout_run.py", "_run_chunk")
   and "engagement_drop(j, p)" in fn("backend/app/scout_run.py", "_work"),
   "BOTH the live chunk and the index merge apply the engagement filter")
jsx = src("frontend/src/pages/Scout.jsx")
ck("engagement: f.engagement" in jsx and "track=${encodeURIComponent(trackRef.current)}" in jsx
   and "/api/profile/contract" in jsx, "Scout sends the engagement, filters the results by track, edits the terms")

print("test_engagement: %d failure(s)" % len(FAILS))
sys.exit(1 if FAILS else 0)
