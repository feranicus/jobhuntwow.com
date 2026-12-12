"""Job Scout as a RUN: live log, chunks kept on Stop, a 3-minute budget, Continue, owner-checked.
The sidecar is a FAKE NDJSON stream here - no network."""
import io
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_TMP = tempfile.mkdtemp()
os.environ["DATA_DIR"] = _TMP
os.environ.setdefault("SESSION_SECRET", "test-secret")
os.environ["EVER_JOBS_API_KEY"] = "k-test"

from app import scout_run, runlog, ever_jobs  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


today = time.strftime("%Y-%m-%d")
asked = []


class FakeResp(io.BytesIO):
    def close(self):
        pass


def opener(req, timeout=None):
    body = json.loads(req.data)
    asked.append(body)
    boards = body["siteType"]
    lines = [{"type": "progress", "sourcesDone": 0, "sourcesTotal": len(boards), "jobs": 0}]
    if "linkedin" in boards:
        lines += [{"type": "job", "data": {"site": "linkedin", "title": "Senior Project Manager",
                   "companyName": "Siemens", "jobUrl": "https://example.org/li/1",
                   "location": {"country": "Germany"}, "datePosted": today, "isRemote": True}},
                  {"type": "job", "data": {"site": "linkedin", "title": "Sales Executive",
                   "companyName": "X", "jobUrl": "https://example.org/li/2",
                   "location": {"country": "Germany"}, "datePosted": today, "isRemote": True}}]
    lines.append({"type": "end", "total": 2, "complete": True,
                  "problemSources": [{"site": "indeed", "reason": "blocked"}] if "indeed" in boards else []})
    return FakeResp(("\n".join(json.dumps(x) for x in lines) + "\n").encode())


P = {"query": "project manager", "location": "Germany", "remote_only": True, "live": True}
rid = scout_run.start("me@x.org", P, opener=opener, wait=True)
st = scout_run.state(rid, "me@x.org")
res = scout_run.results(rid, "me@x.org")
log = "\n".join(st["lines"])
ck(res["count"] == 1 and res["jobs"][0]["company"] == "Siemens",
   "a live job that matches the title is kept, one that does not is dropped", [j["role"] for j in res["jobs"]])
ck(st["boards_done"] == st["boards_total"] == len(ever_jobs.SITES_SEARCH) + len(ever_jobs.SITES_COMPANY),
   "with no company, every job board and company site is searched - and no ATS board",
   (st["boards_done"], st["boards_total"]))
ck(all(b["resultsWanted"] == 1000 for b in asked), "each board is asked for 1000 results")
ck(all(len(b["siteType"]) <= scout_run.CHUNK for b in asked), "boards are searched in chunks, so Stop keeps the finished ones")
ck("linkedin" in log and "1 kept" in log and "blocked" in log,
   "the log names each board, what it found, what was kept, and why a board gave nothing")
ck(st["done"] and "finished" in st["msg"], "the run says when it is finished", st["msg"])

asked.clear()
rid2 = scout_run.start("me@x.org", dict(P, company="Siemens"), opener=opener, wait=True)
ck(any(b.get("companySlug") == "siemens" for b in asked)
   and scout_run.state(rid2, "me@x.org")["boards_total"] > scout_run.state(rid, "me@x.org")["boards_total"],
   "with a company, the 39 ATS boards are added and asked with companySlug")

# THE BUDGET: nothing new starts after it, and Continue picks up exactly what is left
scout_run.BUDGET_S = 0
rid3 = scout_run.start("me@x.org", P, opener=opener, wait=True)
s3 = scout_run.state(rid3, "me@x.org")
ck(s3["boards_left"] > 0 and "Continue" in "\n".join(s3["lines"]),
   "when the budget is spent, the boards left are counted and Continue is offered", s3["boards_left"])
scout_run.BUDGET_S = 180
ck(scout_run.resume(rid3, "me@x.org", opener=opener, wait=True)
   and scout_run.state(rid3, "me@x.org")["boards_left"] == 0,
   "Continue searches the remaining boards")

# STOP: a chunk cut in flight is not lost - it waits for Continue; what finished is kept
holder = {}
calls = {"n": 0}


def stopping_opener(req, timeout=None):
    calls["n"] += 1
    if calls["n"] == 3:
        scout_run.stop(holder["rid"], "me@x.org")
    return opener(req, timeout)


scout_run.PARALLEL = 1
orig_start = scout_run.threading.Thread.start
rid4 = scout_run.start("me@x.org", P, opener=stopping_opener)
holder["rid"] = rid4
# Wait on the RUN, not on a guess: the old fixed 5.0 s window raced a run that measured 5.0-6.1 s
# (2026-12-12: 1 failure in 5 on any machine). The window is generous; the LATENCY is asserted below.
_t4 = time.monotonic()
while scout_run._runs[rid4]["running"] and time.monotonic() - _t4 < 60:
    time.sleep(0.02)
stop_s = time.monotonic() - _t4
s4 = scout_run.state(rid4, "me@x.org")
if s4["boards_left"] <= 0 or s4["jobs"] < 1 or "stopped by you" not in s4["msg"]:
    print("  -- the stopped run's own log (last 15 lines):")
    for _l in s4["lines"][-15:]:
        print("     " + _l)
ck(stop_s < 1.0, "Stop is RESPONSIVE: the run ends within 1 s (measured 0.02 s; the 1 s nap per tick took 2-6 s)", "%.2fs" % stop_s)
ck(s4["boards_left"] > 0 and s4["jobs"] >= 1 and "stopped by you" in s4["msg"],
   "Stop ends the run, keeps the jobs already found, and leaves the rest for Continue", (s4["boards_left"], s4["jobs"], s4["msg"]))
ck(any("kept for Continue" in l for l in s4["lines"]), "the chunk cut in flight is put back, not lost")
scout_run.PARALLEL = 2

ck(scout_run.state(rid, "someone@else.org")["known"] is False
   and scout_run.results(rid, "someone@else.org")["jobs"] == []
   and not scout_run.stop(rid, "someone@else.org"),
   "another account can neither read nor stop the run")

# NO TITLE, ONLY AN INCLUDE WORD: the boards are asked FOR it, not listed and then filtered away
asked.clear()
rid5 = scout_run.start("me@x.org", {"query": "", "include": "cloud", "live": True}, opener=opener, wait=True)
ck(asked and all(b["searchTerm"] == "cloud" for b in asked),
   "an include word with no title becomes the search term (list mode found 2,620 and kept 145)",
   asked[0].get("searchTerm") if asked else None)
log5 = "\n".join(scout_run.state(rid5, "me@x.org")["lines"])
ck("dropped:" in log5 and "no include word in the title" in log5 and "[summary]" in log5,
   "the log says per board WHY found jobs were not kept, and sums it up at the end")
ck(log5.count("PROGRESS:") < 40, "progress is logged on change, not once a second", log5.count("PROGRESS:"))

src = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
for route in ("/api/scout/run", "/api/scout/run/{run_id}", "/api/scout/run/{run_id}/results",
              "/api/scout/run/{run_id}/stop", "/api/scout/run/{run_id}/continue"):
    ck(('"%s"' % route) in src, "route %s exists" % route)
print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
