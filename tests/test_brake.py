"""THE BRAKE, THE FENCE, THE EMPLOYER'S PAGE (2026-12-26). 23 applications died of one fault in a row; an old run could report into the new one; a job on a board
with a sign-up wall was given up although the employer's own page carries it. No network, invented people."""
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_brake_")
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, EVENTS_LOG=os.path.join(TMP, "e.jsonl"), JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), AUTOPILOT_DB=os.path.join(TMP, "a.sqlite"), ALERT_DELIVERY="0", JHW_EGRESS_LOOKUP="0")
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"), ROOT]
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:400]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


print("[1] what kind of failure")
import episodes as EP  # noqa: E402
for why, kind in (("not sent: its documents are not right ('X' ...)", "DOCUMENTS_REFUSED"), ("Waiting for your tick: jobs.lever.co shows a human check", "HUMAN_CHECK"), ("Could not be operated: dead end: 8 steps", "PAGE_NOT_UNDERSTOOD"),
                  ("Not sent: only listed on himalayas.app - x", "NO_EMPLOYER_PAGE"), ("Could not be operated: stuck on 'Choose Password:': refused 3 times", "ACCOUNT_OR_PASSWORD"), ("Stuck: no progress for 4 min", "TOO_SLOW"),
                  ("our side: net::ERR_TUNNEL_CONNECTION_FAILED", "OUR_NETWORK"), ("Submit was clicked but the site did not confirm", "NOT_CONFIRMED"), ("something new", "UNKNOWN")):
    ck(EP.kind_of(why) == kind, "%s <- %s" % (kind, why[:50]), EP.kind_of(why))
e = EP.build({"id": "it-1", "epoch": 4, "url": "https://jobs.lever.co/acme/1"}, "stuck", "dead end: 8", "[llm_driver] step  7/45 click\n[llm_driver] model jhw-driver failed: ReadTimeout\n[quick] 'Email' = eva@example.org",
             {"fields": [{"q": "Email", "filled": True}, {"q": "Visa?", "filled": False}]})
ck(e["trace"] == "it-1-4" and e["step"] == 7 and e["open"] == ["Visa?"] and e["slow_models"] == ["jhw-driver ReadTimeout"] and "eva@" not in json.dumps(e), "one record, no answers in it", e)
p = EP.write(e, TMP)
ck(os.path.exists(p) and EP.clusters(EP.read(TMP) + [dict(e, item="it-2"), dict(e, item="it-2")]) == [(2, "PAGE_NOT_UNDERSTOOD", "lever")], "clustered; one job counts once")

print("[2] the brake")
from app import autopilot as ap, notify  # noqa: E402
ME, OTHER = "owner@example.org", "other@example.org"
ap.USERS = {ME: 1, OTHER: 1} if isinstance(ap.USERS, dict) else type(ap.USERS)([ME, OTHER])
told = []
notify.telegram = lambda t, **k: told.append(t) or True
now = int(time.time())
with ap._lock, ap._con() as c:
    for o in (ME, OTHER):
        c.execute("INSERT INTO campaigns(id, owner, state, created, params) VALUES (?,?,'active',?,'{}')", ("c-" + o, o, now))
        for i in range(8):
            c.execute("INSERT INTO items(id, campaign, owner, url, title, company, ats, state, stage, job_id, created, updated) VALUES (?,?,?,?,'PM',?,'x','qualified','tailoring','j',?,?)",
                      ("%s-%d" % (o[:3], i), "c-" + o, o, "https://jobs.example.org/%s/%d" % (o, i), "Acme %s %d" % (o, i), now + i, now))


def send(owner, state, why, kind):
    it = ap.claim("twin", [owner]).get("item")
    if it:
        ap.report("twin", it["id"], state, "applying", why=why, epoch=it["epoch"], kind=kind)
    return it


for _ in range(2):
    send(ME, "hold", "not right", "DOCUMENTS_REFUSED")
ck(not told and send(ME, "hold", "not right", "DOCUMENTS_REFUSED"), "two in a row are not a pattern")
got = ap.claim("twin", [ME])
ck(got["item"] is None and "BRAKE" in got["idle"] and len(told) == 1, "the third pulls the brake: nothing more goes out, he is told once", (got, told))
ck(ap.claim("twin", [OTHER])["item"] is not None, "another account goes on")
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='qualified', worker='' WHERE owner=?", (OTHER,))
ck(ap.request_handoff(ME, "own-7", auto=True)["ok"] and ap.claim("twin", [ME])["item"]["phase"] == "handoff", "a job he starts himself still goes")
ck("BRAKE" in __import__("app.botcheck", fromlist=["x"]).report([], ap_n := __import__("app.botcheck", fromlist=["x"]).numbers(), [])[1] and ap_n["kinds"][0] == (3, "DOCUMENTS_REFUSED"), "the hourly mail says it, with the kinds", ap_n)
ap._BUILD["v"] = "the next release"
ck(send(ME, "applied", "ok", "") is not None, "the next release opens it")
for k in ("HUMAN_CHECK", "HUMAN_CHECK", "HUMAN_CHECK", "HUMAN_CHECK"):
    last = send(OTHER, "hold", "tick", k)
ck(last is not None and ap.claim("twin", [OTHER])["item"] is not None, "human checks are not our fault: no brake")

print("[3] the fence")
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='qualified', worker='', attempts=0 WHERE id='own-6'")
    c.execute("DELETE FROM items WHERE owner=? AND id<>'own-6'", (ME,))
a = ap.claim("twin", [ME])["item"]
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET lease_until=0 WHERE id=?", (a["id"],))
b = ap.claim("twin", [ME])["item"]
ck(b["id"] == a["id"] and b["epoch"] == a["epoch"] + 1, "the same job, claimed again: a new number", (a["epoch"], b["epoch"]))
r = ap.report("twin", a["id"], "applied", "applying", why="the old run says so", epoch=a["epoch"])
ck(not r["ok"] and r["stop"] == "not_holder", "the old run is refused, though the worker has the same name", r)
ck(ap.report("twin", b["id"], "working", "applying", epoch=b["epoch"])["ok"] and ap.report("twin", b["id"], "working", "applying")["ok"], "the holder reports; a worker of the last version too")

print("[4] the employer's own page")
from app import resolve as RS  # noqa: E402
ck(RS.slugs("Apex IT") == ["apexit", "apex-it"] and "pulse" not in RS.slugs("Pulse Labs AI, Inc."), "the whole name, never its first word", RS.slugs("Pulse Labs AI, Inc."))
JOBS = {"apexit": [("Project Manager", "Colombia", "https://b.example.org/1", None, 0), ("Project Manager", "US - Remote", "https://b.example.org/2", None, 0), ("Oracle PPM", "US - Remote", "https://b.example.org/3", None, 0)]}


def gh(s, o):
    if s not in JOBS:
        raise OSError("404")
    yield from JOBS[s]


rd = {"greenhouse": gh}
ck(RS.live("Project Manager", "Apex IT", "United States only", readers=rd)["url"].endswith("/2"), "his Apex IT job: the US one of two", RS.live("Project Manager", "Apex IT", "United States only", readers=rd))
ck(RS.live("Project Manager", "Apex IT", "", readers=rd)["url"].endswith("/2"), "the board says no country: Colombia is low pay by his rule, so the US one", RS.live("Project Manager", "Apex IT", "", readers=rd))
JOBS["two"] = [("PM", "Spain", "https://b.example.org/8", None, 0), ("PM", "US - Remote", "https://b.example.org/9", None, 0)]
ck(RS.live("PM", "Two", "", readers=rd)["url"] == "", "two countries and no word about it: no guess")
x = RS.live("Data Manager", "Apex IT", readers=rd)
ck(x["url"] == "" and "probably closed" in x["why"], "the page is there, the job is not: said", x)
ck(RS.live("Project Manager", "Nobody", readers=rd)["url"] == "", "no page: nothing")
ck(RS.employer_posting("Oracle PPM", "Apex IT", search=lambda **k: {"jobs": []}, ask=lambda t, c, l: RS.live(t, c, l, readers=rd))["url"].endswith("/3"), "asked when our index does not know the company")
import autopilot_worker as w  # noqa: E402
w.OUT, w.LOGS, seen = TMP, TMP, []
w.report = lambda *a, **k: seen.append((a, k)) or {"ok": True}
w.fetch_jd = lambda u, **k: "x" * (3000 if "b.example" in u else 100)
w.call = lambda *a, **k: {"url": "https://b.example.org/2", "why": "the employer's own job page, asked just now"}
got = w.n_fetch({"item": {"id": "i", "url": "https://himalayas.app/companies/apex-it/jobs/project-manager", "title": "Project Manager", "company": "Apex IT"}})
ck(got["apply_url"] == "https://b.example.org/2" and len(got["jd"]) == 3000, "found when the job is read, not when it is sent - and the posting is read there", (got["apply_url"], len(got["jd"])))

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
