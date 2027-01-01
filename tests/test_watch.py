"""THE DAILY WATCH (1 Jan 2027). Real server functions on a throwaway database; LinkedIn, the index, the web search, mails and messages are injected. Invented companies, no network."""
import asyncio
import json
import os
import sys
import tempfile
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP, ME, NICK = tempfile.mkdtemp(prefix="jhw_watch_"), "owner@example.org", "nick@s4biz.io"
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), JHW_LESSONS_DB=os.path.join(TMP, "l.sqlite"), AUTOPILOT_USERS=ME, AUTOPILOT_DB=os.path.join(TMP, "ap.sqlite"), EVENTS_LOG=os.path.join(TMP, "e.jsonl"),
                  GMAIL_SENDER="owner@s4biz.io", GMAIL_SA_B64="x", JHW_EGRESS_LOOKUP="0", ALERT_DELIVERY="0", JHW_TEST="1", EVER_JOBS_API_KEY="k", SESSION_SECRET="t" * 40, AUTOPILOT_TOKEN="w" * 40)
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"), ROOT]
try:
    import playwright.async_api  # noqa: F401
except Exception:
    a_, b_ = types.ModuleType("playwright"), types.ModuleType("playwright.async_api")
    b_.async_playwright, b_.TimeoutError, a_.async_api = None, TimeoutError, b_
    sys.modules.update({"playwright": a_, "playwright.async_api": b_})
from app import autopilot as ap, mailapply as MA, members as MB, people_search as PS, pool, watch as W  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:900]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


NOW = time.time()
day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(NOW - n * 86400))  # noqa: E731
LONG = "We build software for hospitals in Israel. You lead projects with customers, plan the work, manage risks and report to the management. " * 8
ASKED = []


def li(i, title="Technical Project Manager", co="Acme", place="Haifa, Haifa District, Israel", ago=0, **k):
    return dict({"site": "linkedin", "title": title, "companyName": co, "jobUrl": "https://www.linkedin.com/jobs/view/%d" % i, "location": place, "datePosted": day(ago), "description": LONG}, **k)


POSTS = [li(4507000000 + n, co="Firm %d" % n, ago=n % 2) for n in range(9)] + [li(4490000000, co="Again Ltd"), li(4507000050, title="Nurse"), li(4507000051, place="London, United Kingdom"), li(4507000052, co="Old One", ago=20), li(4507000053, co="Direct Ltd", jobUrlDirect="https://direct.test/jobs/1")]


def post(url, body, headers, timeout):
    ASKED.append(body)
    return {"jobs": POSTS, "problemSources": [{"site": "linkedin", "reason": "partial"}]}


def index(t, p, days):
    return [{"role": "Project Manager", "company": "Comeet Co", "location": "Tel Aviv, Israel", "remote": False, "url": "https://www.comeet.com/jobs/co/1", "posted": day(1), "ats": "comeet", "found": "job index"},
            W.clean({"role": "Technical Project Manager", "company": "Firm 1", "location": "Haifa, Israel", "remote": False, "url": "https://il.linkedin.com/jobs/view/technical-project-manager-at-firm-1-4507000001?utm_source=x", "posted": day(1), "ats": "linkedin", "found": "job index"})]


HEAD = "%s hiring Technical Project Manager in Haifa, Haifa District, Israel | LinkedIn"
SEEN = [{"url": "https://il.linkedin.com/jobs/view/technical-project-manager-at-fresh-4507000900", "title": HEAD % "Fresh Ltd", "text": LONG}, {"url": "https://www.linkedin.com/jobs/view/4300000000", "title": HEAD % "Ancient Ltd", "text": LONG},
        {"url": "https://www.linkedin.com/jobs/view/4507000901", "title": HEAD % "Closed Ltd", "text": "No longer accepting applications. " + LONG}, {"url": "https://www.linkedin.com/jobs/technical-project-manager-jobs", "title": "500 Technical Project Manager jobs in Israel", "text": LONG},
        {"url": "https://www.linkedin.com/jobs/view/4507000902", "title": "Other Ltd hiring Nurse in Haifa, Israel | LinkedIn", "text": LONG}, {"url": "https://www.linkedin.com/in/somebody", "title": "Somebody", "text": ""}]
QS = []


async def ask(req):
    QS.append(req)
    return {"ok": True, "seen": SEEN}


print("[1] who has it, and what a watch is")
ck(W.allowed(ME) and W.allowed(NICK) and not W.allowed("evgeny@s4biz.io") and not W.allowed("other@example.org"), "the main account and nick@s4biz.io, nobody else")
ck(not W.save(ME, "", "Israel")["ok"] and not W.save(ME, "project manager", " , ")["ok"], "titles and a place are needed")
wid = W.save(ME, "technical project manager, , Technical Project Manager", "Israel", 99)["id"]
v = W.view(ME)["watches"][0]
ck(v["every_h"] == 24 and v["state"] == "on" and v["places"] == ["Israel"] and W.view("other@example.org") == {"allowed": False, "watches": []}, "every 24 hours when nothing sensible is asked", v)
ck(v["xray"][0]["url"].startswith("https://www.google.com/search?q=site%3Alinkedin.com%2Fjobs%2Fview") and "tbs=qdr%3Ad" in v["xray"][0]["url"], "a Google X-ray of the last 24 hours, for him to open")
ck(not W.act("other@example.org", wid, "delete")["ok"] and not W.act(ME, wid, "explode")["ok"], "nobody else can touch it")

print("[2] one pass")
told = []
w = W.due(NOW)[0]
run = lambda w_, **k: asyncio.run(W.run(w_, **dict(dict(post=post, ask=ask, index=index, mail=lambda *a: ([], "no job alert"), tell=lambda *a: told.append(a), pause=0), **k)))  # noqa: E731
ap_brake = ap._log
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO brake VALUES (?,?,?,?)", (ME, NOW, "three forms failed", "b"))
out = run(dict(w, titles=json.dumps(["technical project manager"])))
b = ASKED[0]
ck(b["siteType"] == ["linkedin"] and b["linkedinFetchDescription"] is False and b["resultsWanted"] <= 20 and b["hoursOld"] == 7 * 24 and b["location"] == "Israel", "LinkedIn is asked for the short list only (with every text it said 429 and ten found jobs were lost), the first time a week back", b)
with ap._con() as c:
    items = {r["company"]: dict(r) for r in c.execute("SELECT * FROM items")}
    camp = c.execute("SELECT * FROM campaigns").fetchall()
ck(set(items) == {"Firm %d" % n for n in range(9)} | {"Again Ltd", "Direct Ltd", "Comeet Co", "Fresh Ltd"}, "kept: title and place fit, new, each once. Not: nurse, London, 20 days old, closed, a list page, an old number", sorted(items))
ck(items["Fresh Ltd"]["url"] == "https://www.linkedin.com/jobs/view/4507000900" and items["Firm 1"]["url"].endswith("/4507000001") and items["Direct Ltd"]["url"].endswith("/4507000053"), "one address for one LinkedIn job, whatever source showed it")
ck(out["new"] == 13 and out["per"] == {"LinkedIn": 11, "LinkedIn mail": 0, "job index": 2, "X-ray": 2} and "partial" in out["note"] and len(camp) == 1 and "watch" in camp[0]["params"], "the numbers, and a source that gave only a part is named", out)
ck(len(told) == 1 and "13 new job(s)" in told[0][1] and "https://www.linkedin.com/jobs/view/" in told[0][1], "he is told once, with the links", told)
with ap._con() as c:
    ck(c.execute("SELECT 1 FROM brake WHERE owner=?", (ME,)).fetchone() is not None, "a brake on his forms stays: only his own Start opens it")
    c.execute("DELETE FROM brake")
ck(QS[0]["kind"] == "jobs" and QS[0]["uses"] == 2 and "site:linkedin.com/jobs/view" in QS[0]["prompt"], "the X-ray is one paid question", QS[0])

print("[2b] the log says what each source gave, and why not")
lg = W.log(ME)
text = "\n".join(x["line"] for x in lg["lines"])
for want in ("SEARCH STARTED: technical project manager in Israel", "LinkedIn: 11 job(s). partial", "1 with another title", "1 in another place", "1 too old", "job index: 2 job(s)", "X-ray: 2 job(s)", "left out (closed):", "left out (not the page of one LinkedIn job):", "left out (with another title):", "SEARCH DONE: 15 found, 13 new", "new: Technical Project Manager - Fresh Ltd"):
    ck(want in text, "in the log: " + want, text)
ck(W.log(ME, lg["lines"][-1]["ts"])["lines"] == [] and W.log("other@example.org")["lines"] == [] and "ALL JOBS OF THE WATCH (0)" in W.log_text("other@example.org"), "each look brings only what is new, and nobody reads another's log")
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO events VALUES (?,?,?,?)", (items["Firm 1"]["id"], camp[0]["id"], time.time(), "rejected: too junior"))
ck(W.log(ME)["lines"][-1]["line"].endswith("Firm 1: rejected: too junior"), "what happens to its jobs later stands in the same log")
ck("ALL JOBS OF THE WATCH (13)" in W.log_text(ME) and "linkedin.com/jobs/view/4507000900" in W.log_text(ME), "and the file lists every job with its state")
j, why = W.from_linkedin("pm", "Israel", 2, lambda *a: {"jobs": [], "complete": False})
ck(j == [] and "cut off" in why and "no job" in W.from_linkedin("pm", "Israel", 2, lambda *a: {"jobs": []})[1], "a search that was cut off is never shown as 'no jobs'", why)

print("[2c] LinkedIn's own job alerts, read in the mailbox")
import base64  # noqa: E402
from app import gmail_read as GM  # noqa: E402
LINE = "-" * 57
MAIL = """Your job alert for project manager in Israel
30+ new jobs match your preferences.

Technical Project Manager
Priority Example
Haifa (Hybrid)

This company is actively hiring
View job: https://www.linkedin.com/comm/jobs/view/4508000001/?trackingId=abc%3D%3D&refId=x
""" + LINE + """
Senior Project Manager
Commit Example \u00b7 Petah Tikva (Hybrid)
Petah Tikva
1 connection
View job: https://www.linkedin.com/comm/jobs/view/4508000002/?trackingId=abc
""" + LINE + """
Nurse
Hospital
Haifa, Israel
View job: https://www.linkedin.com/comm/jobs/view/4508000003/?x=1
""" + LINE + """
See all jobs on LinkedIn: https://www.linkedin.com/comm/jobs/search?geoId=1
"""
enc = lambda s: base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")  # noqa: E731


def gmail(url, headers=None, params=None, timeout=20, sender="LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>"):
    if url.endswith("/messages"):
        return (200, {"messages": [{"id": "m1"}]}) if "linkedin.com" in params["q"] else (200, {})
    return 200, {"id": "m1", "internalDate": str(int(NOW * 1000)), "payload": {"mimeType": "multipart/alternative", "headers": [{"name": "From", "value": sender}, {"name": "Subject", "value": "30+ new jobs in Israel"}],
                 "parts": [{"mimeType": "text/plain", "body": {"data": enc(MAIL + "x" * 5000)}}, {"mimeType": "text/html", "body": {"data": enc("<p>y</p>" * 2000)}}]}}
GM.BOXES[:] = [ME]
js, why = W.from_mail(ME, ["project manager"], ["Israel"], 2, gmail)
ck([(j["role"], j["company"], j["li"], j["posted"]) for j in js] == [("Technical Project Manager", "Priority Example", 4508000001, day(0)), ("Senior Project Manager", "Commit Example", 4508000002, day(0))], "title, company, place and number of each job; a clean address without tracking", js)
ck(js[0]["url"] == "https://www.linkedin.com/jobs/view/4508000001" and "1 with another title" in why, "and what was left out is said", why)
ck(W.from_mail(ME, ["project manager"], ["Germany"], 2, gmail)[0] == [], "another country is not taken")
ck(W.read_alert({"from": "x@linkedin.com.evil.example", "plain": MAIL}, ["project manager"], ["Israel"])[0] == [], "only LinkedIn's own address counts")
ck("Switch it on" in W.from_mail(ME, ["pm"], ["Israel"], 2, lambda *a, **k: (200, {}))[1] and W.from_mail("other@example.org", ["pm"], ["Israel"], 2, gmail)[0] == [], "no alert yet: it says what to do; nobody's mailbox is read for another account")
ck(W.view(ME)["watches"][0]["alerts"][0]["url"].startswith("https://www.linkedin.com/jobs/search/?keywords=technical+project+manager&location=Israel"), "the card links to the page with the button")

print("[3] the next day")
ck(W.due(NOW + 3600) == [], "not again within 24 hours")
w2 = W.due(NOW + 25 * 3600)
ck(len(w2) == 1, "and again after 24")
POSTS.append(li(4507000999, co="Tomorrow Ltd"))
SLUG = "https://il.linkedin.com/jobs/view/technical-project-manager-at-firm-3-4507000003?trk=x"  # as a hand-made search had stored it
with ap._lock, ap._con() as c:
    ck(ap.url_key(SLUG) != ap.url_key("https://www.linkedin.com/jobs/view/4507000003"), "the fixture: the same job under an address the address check alone does not know")
    ck(c.execute("UPDATE items SET url=?, url_key=? WHERE company='Firm 3'", (SLUG, ap.url_key(SLUG))).rowcount == 1, "the fixture is stored")
out = run(w2[0], now=NOW + 25 * 3600)
with ap._con() as c:
    n, cs = c.execute("SELECT COUNT(*) FROM items").fetchone()[0], c.execute("SELECT COUNT(*) FROM campaigns").fetchone()[0]
ck(out["new"] == 1 and out["known"] >= 12 and n == 14 and cs == 1 and ASKED[-1]["hoursOld"] == 3 * 24, "only the new one is added, to the same search; what he had is not touched", (out, n, cs))
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='hold', why='stuck on a page' WHERE company='Firm 2'")
W.act(ME, wid, "run")
out = run(W.due(NOW + 26 * 3600)[0], now=NOW + 26 * 3600)
ck(out["new"] == 0 and len(told) == 2 and ap.item_owner(items["Firm 2"]["id"])["state"] == "hold", "a job on hold is not started again every day, and no news is no message", (out, len(told)))
ck(W.from_linkedin("x", "y", 2, post=lambda *a: 1 / 0) == ([], "no answer (ZeroDivisionError)"), "LinkedIn refuses: said, and the other sources go on")


async def broke(req):
    from app import llm_meter as LM
    raise LM.BudgetExceeded("spent")
ck(asyncio.run(W.from_xray("x", "y", broke))[1].startswith("today's budget"), "no money left for searches: said")
with ap._lock, ap._con() as c:
    c.execute("DELETE FROM li_ids")
    ck(W.sift(c, "z@example.org", [{"url": "https://www.linkedin.com/jobs/view/4509999999", "li": 4509999999, "posted": "", "role": "x", "company": "y"}], 2, NOW)[0] == [], "an undated page is not called new as long as too few numbers are known")

print("[4] first come, first served")
GOOD = json.dumps({"rule": "quorum: 2 of 2 models scored >= 5", "votes": [{"model": "a", "score": 8, "why": "his field"}]})
from app import mailrun as MR  # noqa: E402
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='rejected' WHERE company NOT IN ('Firm 3', 'Firm 4')")
    c.execute("INSERT INTO campaigns VALUES ('big', ?, 1, 'project manager', '{}', 'active')", (ME,))
    for k in range(3):
        c.execute("INSERT INTO items(id, campaign, owner, url, url_key, title, company, location, state, stage, created, updated) VALUES (?, 'big', ?, ?, ?, 'PM', ?, 'Berlin', 'queued', '', 1, 1)", ("b%d" % k, ME, "https://b%d.test" % k, "b%d" % k, "Big %d" % k))
MA.documents = lambda o, j: ([("resume_a.pdf", b"%PDF"), ("cover_letter_a.pdf", b"%PDF")], {"language": "en"})
claim = lambda: ap.claim("twin", owners=[ME], mail=True).get("item") or {}  # noqa: E731
MR.GAP_S = 0
a = claim()
ck(a["company"] == "Firm 3" and len(a["posting"]) >= 600, "a new job goes before an old search of thousands, and brings its text", (a.get("company"), len(a.get("posting") or "")))


def put(i, **k):
    with ap._lock, ap._con() as c:
        c.execute("UPDATE items SET %s, worker='', lease_until=0, attempts=0 WHERE id=?" % ", ".join("%s=?" % x for x in k), list(k.values()) + [i])


put(a["id"], state="qualified", score=GOOD)
b = claim()
ck(b["company"] == "Firm 4" and b["phase"] == "screen", "all new ones are scored first", (b.get("company"), b.get("phase")))
put(b["id"], state="rejected")
x = claim()
ck(x["id"] == a["id"] and x["phase"] == "tailor", "then papers, although the old search still waits to be scored", (x.get("company"), x.get("phase")))
put(a["id"], state="qualified", job_id="j1", stage="")
x = claim()
ck(x["id"] == a["id"] and x["phase"] == "mail", "then its emails at once", (x.get("company"), x.get("phase")))
MR.finish("twin", a["id"], "nothing", "")
ck(claim().get("company") == "Big 0", "and only then the old search goes on")
import autopilot_worker as wk  # noqa: E402
seen = []
wk.report, wk.fetch_jd = (lambda *a_, **k: None), (lambda u: seen.append(u) or "")
wk.employer_posting, wk._APPLY_TARGET = (lambda it, press=False: ("", "only there")), {}
os.environ["JHW_GONE_LOOK"] = "0"
r = wk.n_fetch({"item": {"id": "i", "url": "https://www.linkedin.com/jobs/view/4507000003", "title": "PM", "company": "Firm 3", "posting": LONG}})
ck(r["jd"] == LONG and seen == [], "the worker does not open LinkedIn when the text is there", (len(r["jd"]), seen))
wk.n_fetch({"item": {"id": "i", "url": "https://www.linkedin.com/jobs/view/4507000003", "title": "PM", "company": "Firm 3", "posting": ""}})
ck(len(seen) == 1, "without a text it reads the page as before")

print("[5] off means off")
W.act(ME, wid, "off")
with ap._con() as c:
    ck(c.execute("SELECT state FROM campaigns WHERE id=?", (camp[0]["id"],)).fetchone()[0] == "paused" and W.due(NOW + 90 * 3600) == [], "its search is paused and nothing is looked for")
W.act(ME, wid, "on")
ap.set_campaign_state(ME, camp[0]["id"], "paused")
ck(W.due(NOW + 90 * 3600) == [] and W.view(ME)["watches"][0]["state"] == "off", "pausing the search in Job Scout switches the watch off too")
W.act(ME, wid, "on")
ck(len(W.due(NOW + 90 * 3600)) == 1, "and Switch on starts both")


async def late(req):
    with ap._lock, ap._con() as c:
        c.execute("UPDATE watches SET state='off'")
    return {"ok": True, "seen": []}
POSTS.append(li(4507001999, co="Too Late Ltd"))
ck(run(W.due(NOW + 90 * 3600)[0], ask=late)["new"] == 0, "switched off while it searches: nothing is handed over")
W.act(ME, wid, "on")
keep, W.run = W.run, lambda *a_, **k: 1 / 0
asyncio.run(W.tick(NOW + 90 * 3600))
W.run = keep
ck("failed" in W.view(ME)["watches"][0]["last"]["note"] and W.due(time.time()) == [] and len(W.due(time.time() + 3700)) == 1, "a pass that breaks is said and tried again in an hour")

print("[6] nick: his own browser, also when he is signed out")
MB.answers = lambda o: {"mail_consent": MB.YES_SEND}
W.save(NICK, "technical project manager", "Israel")
wn = [x for x in W.due(NOW) if x["owner"] == NICK][0]
run(wn)
with pool._con() as c:
    s = c.execute("SELECT owner FROM slots WHERE owner<>''").fetchall()
ck([r["owner"] for r in s] == [NICK], "his jobs get a private browser", [dict(r) for r in s])
with ap._lock, pool._con() as c:
    c.execute("UPDATE slots SET owner='', state='free'")
ck(W.wake(NOW) == 1 and W.wake(NOW) == 0, "it was wiped when he signed out: it starts again while the watch has jobs, once")
with ap._con() as c:
    ck(c.execute("SELECT COUNT(DISTINCT owner) FROM items WHERE company='Firm 3'").fetchone()[0] == 2, "his jobs are his own, not the main account's")

print("[7] the doors")
from fastapi.testclient import TestClient  # noqa: E402
from app import main as M  # noqa: E402
from app.auth import require_user  # noqa: E402
who = ["other@example.org"]
M.app.dependency_overrides[require_user] = lambda: who[0]
cl = TestClient(M.app)
ck(cl.get("/api/watch").json()["allowed"] is False and cl.post("/api/watch", json={"titles": "pm", "places": "x"}).status_code == 403 and cl.post("/api/watch/%s/off" % wid).status_code == 403, "another account has neither the card nor the doors")
who[0] = ME
ck(cl.get("/api/watch").json()["watches"][0]["id"] == wid and cl.post("/api/watch/%s/off" % wid).json()["ok"], "his has")
who[0] = NICK
from app import profiles  # noqa: E402
profiles.complete = lambda u: False
ck("profile" in cl.post("/api/watch", json={"titles": "pm", "places": "x"}).json()["why"], "a member without a finished profile is told what is missing")
M.app.dependency_overrides.clear()
card = PS.card({"url": SEEN[0]["url"], "title": SEEN[0]["title"], "text": "x" * 9000})
ck(len(card["text"]) == 8000 and "text" not in PS.card({"url": "https://www.linkedin.com/company/acme", "title": "t", "text": "x"}), "the search keeps the text of a job page, and of no other LinkedIn page")
src = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
px = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck("_watch.scheduler()" in src and "<DailyWatch query=" in px and "REAL EMAILS" in px, "it is started with the site, and the card says that real emails go out")
print("test_watch: " + ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
