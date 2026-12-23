"""NOBODY THERE = DO NOT WAIT (2026-12-23). In that day's apply phase 89 of 91 minutes were spent waiting for him: 53 on
captcha pages held for a tap, 36 on forms holding a question. One application went through, in 43 seconds.

RUN here, with a real SQLite and stubs for the network:
  1  the worker holds a human check only while he is at his phone; otherwise it parks it and lists it ONCE;
  2  'ticks' queues every parked captcha, one after another; when he leaves, the rest go back to waiting;
  3  a site that ended at a captcha every time is sent AFTER the ones that can go out alone, and comes back after one success;
  4  the fast reviewer is a first try: no usable review means the old reviewer, never an unreviewed resume.
Nothing here ticks, solves or avoids a captcha: that stays his.
"""
import asyncio
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_ticks_")
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, JHW_OUT_DIR=TMP, AUTOPILOT_USERS="me@example.org", EVENTS_LOG=os.path.join(TMP, "e.jsonl"))
for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "JHW_SLOT", "JHW_TAILOR_MODELS", "JHW_TAILOR_AUDITOR"):
    os.environ.pop(k, None)
sys.path[:0] = [os.path.join(ROOT, "backend"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "agent", "flows")]
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:220]) if d != "" else ""))
    if not c:
        FAILS.append(m)


print("[1] the worker")
import autopilot_worker as w  # noqa: E402
w.OUT = TMP
w.HERE_FILE, w.TICKS_FILE = os.path.join(TMP, ".he_is_here"), os.path.join(TMP, "ticks.json")
ck(w.check_wait() == w.CHECK_AWAY_S < 60, "nobody there: a captcha page is held %d s, not 5 minutes" % w.CHECK_AWAY_S)
open(w.HERE_FILE, "w").close()
ck(w.check_wait() == w.CHECK_WAIT_S == 300, "he wrote to the bot a moment ago: held for him as before")
os.utime(w.HERE_FILE, (time.time() - 3600,) * 2)
ck(w.check_wait() == w.CHECK_AWAY_S, "an hour later he is not there")
sent, now = [], time.time()
for n in range(5):
    w.tick_digest({"id": "it-%d" % n, "title": "PM %d" % n, "company": "Acme"}, now=now + n * 60, send=sent.append)
ck(len(sent) == 1 and "1 application is" not in sent[0] and "PM 0 - Acme" in sent[0] and "'ticks'" in sent[0], "five parked captchas in five minutes = ONE message", sent)
w.tick_digest({"id": "it-9", "title": "PM 9", "company": "Acme"}, now=now + w.DIGEST_S + 1, send=sent.append)
ck(len(sent) == 2 and sent[1].startswith("6 applications"), "three hours later one more, with all of them")
w.tick_done("it-0")
ck("it-0" not in json.load(open(w.TICKS_FILE))["waiting"], "a finished job leaves the list")

print("[2] the tick session")
from app import autopilot as ap  # noqa: E402
OW = "me@example.org"


def job(i, host, state, why="", score=8, stage="applying", handoff=0, ago=100):
    t = int(time.time()) - ago
    with ap._lock, ap._con() as c:
        c.execute("INSERT OR REPLACE INTO campaigns(id, owner, state, created) VALUES ('c1', ?, 'active', ?)", (OW, t))
        cols = {r[1] for r in c.execute("PRAGMA table_info(items)")}
        row = dict(id=i, campaign="c1", owner=OW, url="https://%s/%s" % (host, i), title="PM " + i, company="Acme", ats="", state=state, stage=stage, why=why,
                   score=json.dumps({"votes": [["m", score, ""]], "verdict": "qualified"}), job_id="job-" + i, attempts=0, lease_until=0, worker="", created=t,
                   updated=t, handoff=handoff)
        row = {k: v for k, v in row.items() if k in cols}
        c.execute("INSERT INTO items(%s) VALUES (%s)" % (",".join(row), ",".join("?" * len(row))), list(row.values()))


def state(i):
    with ap._lock, ap._con() as c:
        r = c.execute("SELECT state, handoff, why FROM items WHERE id=?", (i,)).fetchone()
        return r["state"], int(r["handoff"] or 0), r["why"]


T = ap.TICK_WHY + ": jobs.lever.co shows a human check - press Start to resume it"
for n in range(3):
    job("cap%d" % n, "jobs.lever.co", "hold", T, ago=300 - n)
job("other", "x.greenhouse.io", "hold", "Stuck: no progress for 4 min")
ck(ap.start_ticks(OW) == 3 and state("other")[0] == "hold", "'ticks' queues the three captchas and nothing else")
ck(ap.start_ticks(OW) == 0, "a second 'ticks' does not queue them twice")
ck(ap.start_ticks("someone@else.org") == 0, "another account never touches them")
it = ap.claim("w1")["item"]
ck(it["phase"] == "handoff" and it["session"] is True, "the first opens in the live browser", it["id"])
ap.report("w1", it["id"], "applied", "applying", "the site confirmed it")
it2 = ap.claim("w1")["item"]
ck(it2["phase"] == "handoff" and it2["id"] != it["id"], "done -> the next one opens by itself")
ap.report("w1", it2["id"], "needs_human", "applying", ap.TICK_WHY + ": jobs.lever.co shows a human check - press Start to resume it")
left = [i for i in ("cap0", "cap1", "cap2") if i not in (it["id"], it2["id"])][0]
ck(state(left)[0] == "hold" and state(left)[1] == 0 and state(left)[2].startswith(ap.TICK_WHY), "he left: the rest wait again, and the queue goes on", state(left))
ck(state(it2["id"])[0] == "hold" and ap.start_ticks(OW) == 2, "...and so does the one he did not tick: the next 'ticks' opens both", state(it2["id"]))
with ap._lock, ap._con() as c:
    c.execute("DELETE FROM items")

print("[3] what can go out alone goes first")
for n in range(3):
    job("lev%d" % n, "jobs.lever.co", "hold", T, ago=900 - n)
job("best", "jobs.lever.co", "qualified", score=10, stage="tailoring")
job("easy", "jobs.ashbyhq.com", "qualified", score=7, stage="tailoring")
ck(ap.claim("w1")["item"]["id"] == "easy", "Ashby (score 7) before Lever (score 10) after three captchas in a row")
job("levok", "jobs.lever.co", "applied", "the site confirmed it", ago=1)
with ap._lock, ap._con() as c:
    ck(ap.captcha_hosts(c) == set(), "one application that went through takes the site off the list")
ck(ap._host_of("https://acme.bamboohr.com/careers/3") == "bamboohr.com" == ap._host_of("https://x.bamboohr.com"), "one ATS is one name")

print("[4] the reviewer")
from app import resume_consensus as RC  # noqa: E402
calls = []
good = {"resume": {"headline": "x"}, "cover": {"opening": "y"}, "authors": {"resume": RC.CHAIN[0], "cover": RC.CHAIN[0]}, "attempts": [], "errors": {}}


async def draft(*a, **k):
    return json.loads(json.dumps(good))


def auditor(broken):
    async def once(resume, cover, prof, jd, model, *, poster=None, timeout=None):
        calls.append((model, timeout))
        return {"_error": "timeout"} if model in broken else {"scores": {}, "issues": [], "verdict": "ok"}
    return once


RC.draft = draft
for broken, want, m in (((), ["nemotron-3.5-super-vl"], "the fast reviewer reviews, the slow one is not called"),
                        (("nemotron-3.5-super-vl",), ["nemotron-3.5-super-vl", "mistral-3-14B"], "no review from it -> the old reviewer, in the same run")):
    calls.clear()
    RC.audit_once = auditor(broken)
    try:
        r = asyncio.run(RC.tailor("profile", {"title": "t", "text": "x"}, rounds=1))
        ok = [c[0] for c in calls] == want and r["audit"]["auditor"] == want[-1]
    except Exception as e:
        ok, r = False, "%s: %s" % (type(e).__name__, e)
    ck(ok, m, (calls, r if isinstance(r, str) else r["audit"]["auditor"]))
ck(calls[0][1] <= 35, "it gets 35 seconds, not the long timeout", calls)
ck(RC.vendor(RC.FAST_AUDITOR) not in {RC.vendor(RC.CHAIN[0])}, "and it is never the author's vendor")

print("\n%s" % ("FAILED: %s" % FAILS if FAILS else "ALL OK"))
sys.exit(1 if FAILS else 0)
