"""WHERE IS THIS EMPLOYER? (2026-12-29, his words: "Really its impossible to find wix.com?"). The cases are the companies of that morning's log. The real finder of the worker talks to the real functions
of the server; the platform's search and the internet are injected. No model is asked, nothing is mailed."""
import asyncio
import json
import os
import sys
import tempfile
import time
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_es_")
ME = "owner@example.org"
os.environ.update(DATA_DIR=TMP, JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), JHW_LESSONS_DB=os.path.join(TMP, "l.sqlite"), AUTOPILOT_DB=os.path.join(TMP, "ap.sqlite"), AUTOPILOT_USERS=ME, EVENTS_LOG=os.path.join(TMP, "e.jsonl"),
                  JHW_EGRESS_LOOKUP="0", ALERT_DELIVERY="0", JHW_AUTOPILOT="1", GMAIL_SENDER=ME, GMAIL_SA_B64="x", LLM_METER_DB=os.path.join(TMP, "m.sqlite"), JHW_METER_DB=os.path.join(TMP, "m.sqlite"), JHW_TEST="1")
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"), ROOT]
import employer_mail as EM  # noqa: E402
from app import autopilot as ap, linkedin as LI, llm, mailapply as MA, mailrun as MR, people_search as PS, rebuild as RB, resolve as RS, tracker as T  # noqa: E402
FAILS = []
PS.WAYS_FILE = os.path.join(TMP, "ways.json")
json.dump([[llm.model_for(r_), "chat"] for r_ in PS.ROLES], open(PS.WAYS_FILE, "w"))


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:900]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


GOOD = json.dumps({"verdict": "qualified", "yes": 3, "votes": [{"model": m, "verdict": "qualified", "why": "fits"} for m in "abc"]})
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO campaigns(id, owner, state, params) VALUES ('c1', ?, 'active', '{}')", (ME,))
    MA._table(c)
    MR._table(c)
    LI._table(c)


def job(i, title="Program Manager", company="Wix", state="hold", why="stuck", score=GOOD, result=None, done=0.0):
    with ap._lock, ap._con() as c:
        c.execute("INSERT INTO items(id, campaign, owner, url, url_key, title, company, location, state, stage, why, score, job_id, worker, handoff, updated, created) VALUES (?, 'c1', ?, ?, ?, ?, ?, 'Berlin', ?, '', ?, ?, ?, '', 0, 1, 1)",
                  (i, ME, "https://x.test/" + i, i, title, company, state, why, score, "j-" + i))
        if result is not None:
            c.execute("INSERT INTO mail_run VALUES (?,?,'mr-1',1,'done','twin',0,1,?,?)", (i, ME, result, done or time.time()))


def reply(website="", company="", results=(), text=None):
    """An answer of the platform with its raw search results, as read in the logs of 27 December."""
    return 200, json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": text if text is not None else json.dumps({"company": company, "website": website, "people": []}), "annotations": [
        {"type": "tool_use", "tool_use": {"name": "web_search", "arguments": "{}", "output": json.dumps({"query": "q", "results": [{"url": u, "title": t, "text": x} for u, t, x in results]})}}]}}], "usage": {"prompt_tokens": 10, "completion_tokens": 10}})


script, asked, pages = [], [], {}


async def platform(payload):
    asked.append(payload["model"])
    return script.pop(0) if script else (500, "nothing prepared")


def api(path, body):
    name = path.rsplit("/", 1)[1]
    if name == "people-search":
        return asyncio.run(PS.ask(dict({"item": "t"}, **body), post=platform))
    if name == "people-cache":
        return PS.cache_get(body["key"])
    PS.finished("t", body["key"], body["result"], body["by"], body["lines"])
    return {"ok": True}


MX = '{"Answer":[{"type":15,"data":"10 mx.acme.test."}]}'


def get(u):
    if u.startswith("https://dns.google"):
        return "{}" if "nomail" in u else MX
    if u in pages:
        if isinstance(pages[u], Exception):
            raise pages[u]
        return pages[u]
    raise OSError("no page " + u)


def find(company, jd, *answers, door=api, **k):
    script[:], asked[:] = list(answers), []
    return EM.find(company, jd, k.pop("page", ""), k.pop("url", "https://boards.greenhouse.io/x/jobs/1"), get=get, api=door, title="Program Manager", **k)


BUILD = "Create a professional website with our builder: templates, ecommerce, hosting, domains, analytics, marketing, payments, booking, designers, developers, freelancers and online stores. "
JOBTEXT = "Our website builder serves millions of designers, developers and freelancers who create online stores. You lead programs for ecommerce, hosting, analytics, templates, payments and booking. "
print("[1] the companies of 29 December")
r = find("Wix", JOBTEXT, reply("https://www.wix.com/", "Wix", [("https://www.wix.com/about", "Wix.com", "Wix " + BUILD), ("https://www.linkedin.com/company/x", "Wix", "x")]))
ck(r["to"] == ["jobs@wix.com", "info@wix.com"] and len(asked) == 1 and "web search" in r["why"], "three letters: Wix is found, with one search", r)
r = find("Wix", JOBTEXT)
ck(r["to"] == [] and "did not answer" in r["why"], "the search is down: no guess, and the reason says who did not answer", r)
r = find("Humana", JOBTEXT, reply("https://www.humana.com", "Humana", []), reply("humana.com", "Humana"))
ck(r["to"] == ["jobs@humana.com", "info@humana.com"] and len(asked) == 2 and asked[0] != asked[1], "a site nobody may read: two models of different vendors have to name it", (r, asked))
r = find("Assurant", JOBTEXT, reply("https://www.assurant.com", "Assurant", []), reply("assurant.de", "Assurant"))
ck(r["to"] == [] and "second web search" in r["why"], "two models that disagree are no proof", r)
r = find("OpenFn", JOBTEXT, reply("", "", [("https://www.openfn.org/", "OpenFn", "OpenFn " + BUILD)]))
ck(r["to"][:1] == ["jobs@openfn.org"], "an unusual ending: the results themselves prove it, also when the model names nothing", r)
r = find("BT Group", JOBTEXT, reply("https://www.bt.com", "BT", [("https://www.bt.com/", "BT", "BT " + BUILD)]))
ck(r["to"][:1] == ["jobs@bt.com"], "two letters", r)
k = len(asked)
r = find("Humana", JOBTEXT)
ck(r["to"][:1] == ["jobs@humana.com"] and not asked, "the next job of the same company costs nothing", (r, asked))
pages["https://cr\u00e9ditacme.com/"] = "x"
ck("creditacme.com" in EM.guesses("Cr\u00e9dit Acme") and not any("\u00e9" in g for g in EM.guesses("Cr\u00e9dit Acme")), "an accent is not part of a web address", EM.guesses("Cr\u00e9dit Acme"))

print("[2] a stranger still gets nothing")
WED = "Freie Rednerinnen und Redner: Trauungen, Hochzeit, Zeremonie. "
pages["https://omilia.de/"] = "<title>Omilia</title>" + WED
r = find("Omilia", JOBTEXT, reply("https://omilia.de", "Omilia", [("https://omilia.de/", "Omilia", "Omilia " + WED)]), reply("https://omilia.com", "Omilia"))
ck(r["to"] == [], "the wedding agency of 26 December, also when the first model names it", r)
r = find("Vio", JOBTEXT, reply("https://techpaper.test/vio", "Vio", [("https://techpaper.test/vio", "Vio raises money", "Vio " + BUILD)]), reply("https://vio.com", "Vio"))
ck(r["to"] == [], "a news page about the company is not the company", r)
r = find("GDT", JOBTEXT, reply("https://gdtnomail.test", "GDT", [("https://gdtnomail.test/", "GDT", "GDT " + BUILD)]))
ck(r["to"] == [] and "accepts no mail" in r["why"], "no MX record, no mail", r)
pages["https://qzx.com/"] = "<title>QZX</title> QZX " + BUILD
r = find("QZX", JOBTEXT)
ck(r["to"] == [], "three letters and a website that happens to exist: without the search nobody is written to", r)
r = find("JLL", JOBTEXT, reply("https://www.linkedin.com/company/jll", "JLL"))
ck(r["to"] == [], "LinkedIn is nobody's website", r)
r = find("CSL", JOBTEXT, reply("http://127.0.0.1/", "CSL"))
ck(r["to"] == [], "an address inside our own network is no website", r)
ck([EM.own_label(*x) for x in (("wix.com", "Wix"), ("subtle.com", "BT Group"), ("cslbehring.com", "CSL"), ("unixwix.test", "Wix"), ("mutualofomaha.com", "Mutual of Omaha"))] == [True, False, True, False, True], "whose name a domain carries")
for n in ("Jobicy", "jobgether", "Himalayas"):
    ck(find(n, JOBTEXT) == {"to": [], "guessed": True, "hidden": True, "why": "the employer's name is hidden"} and not asked, "%s is a job board: not looked for, nothing paid" % n)
ck(not MA.usable("jobs@jobicy.com", True) and not MA.usable("info@jobicy.com", True) and MA.usable("jobs@wix.com", True), "the server refuses a job board's address too")

print("[3] the employer stands in the title")
ck(RS.true_employer("Director of Research, Text-to-Speech at Deepgram - Jobicy", "Jobicy") == ("Director of Research, Text-to-Speech", "Deepgram") and
   RS.true_employer("Applied Researcher at Scale at Prime Intellect", "jobicy.com") == ("Applied Researcher at Scale", "Prime Intellect"), "Deepgram and Prime Intellect", RS.true_employer("Director of Research, Text-to-Speech at Deepgram - Jobicy", "Jobicy"))
same = [("Head of Sales at Scale", "Acme"), ("Program Manager", "Jobicy"), ("Engineer at heart", "Jobicy"), ("Consultant at LinkedIn", "LinkedIn"), ("", "")]
ck(all(RS.true_employer(*x) == x for x in same), "everything else stays as it is", [RS.true_employer(*x) for x in same])
ck(RS.BOARD_NAME.pattern == EM.BOARD_NAME.pattern, "worker and server know the same boards")
ap.start(ME, [{"url": "https://jobicy.test/9", "role": "Head of Voice at Deepgram - Jobicy", "company": "Jobicy"}], "q", {})
with ap._con() as c:
    ck(tuple(c.execute("SELECT title, company FROM items WHERE url='https://jobicy.test/9'").fetchone()) == ("Head of Voice", "Deepgram"), "a new job enters the list with its real employer")
ck("job board" in " ".join(RB.stale_reasons({"jd": {"company": "Jobicy"}}, {"employer": "Deepgram"})) and "job board" not in " ".join(RB.stale_reasons({"jd": {"company": "Jobicy"}}, {"employer": "Jobicy"}))
   and "job board" not in " ".join(RB.stale_reasons({"jd": {"company": "Acme"}}, {"employer": "Deepgram"})), "a letter to the board is old, others are not touched")

print("[4] the employer behind jobgether")
TEXT = ("You will own the delivery roadmap for our satellite ground stations in Portugal and coordinate nine engineering squads across three continents every quarter. You report to the chief operating officer and "
        "present the risk register to the board of the orbital division twice a year. We build antennas that track six hundred small satellites and sell the capacity to weather services and shipping companies. ")
hit = reply("https://jobs.lever.co/acmeorbit/77", "Acme Orbit", [("https://jobs.lever.co/acmeorbit/77", "Program Manager", "Acme Orbit " + TEXT)])
script[:] = [hit]
r = EM.uncover("Program Manager", TEXT, api, get)
ck(r == {"company": "Acme Orbit", "url": "https://jobs.lever.co/acmeorbit/77"}, "the same sentences on the employer's own page", r)
for what, ans in (("another text", reply("https://jobs.lever.co/acmeorbit/77", "Acme Orbit", [("https://jobs.lever.co/acmeorbit/77", "Program Manager", "Acme Orbit " + BUILD * 3)])),
                  ("a copy on a job board", reply("https://remoteok.com/acmeorbit", "Acme Orbit", [("https://remoteok.com/acmeorbit", "PM", "Acme Orbit " + TEXT)])),
                  ("jobgether's own copy", reply("https://acmeorbit.test/1", "Acme Orbit", [("https://acmeorbit.test/1", "PM", "Acme Orbit via Jobgether. " + TEXT)])),
                  ("a page that does not name the company", reply("https://acmeorbit.test/1", "Acme Orbit", [("https://acmeorbit.test/1", "PM", TEXT)]))):
    script[:] = [ans]
    pages["https://jobs.lever.co/acmeorbit/77"] = "Acme Orbit " + BUILD * 3
    ck(EM.uncover("Program Manager", TEXT, api, get).get("company") is None, "%s proves nothing" % what)
law = "We are an equal opportunity employer and do not discriminate on the basis of race, religion, gender or orientation of any kind. "
ck(not EM.runs(law), "legal sentences that stand everywhere are not counted")

print("[5] one more turn for the jobs that got nothing")
NO = "no address found, the company name 'Wix' is too short to find its website safely"
job("wix", result=NO)
job("qual", company="Humana", state="qualified", why="", result="no address found, humana.com could not be read")
job("had", company="Vio", result="no address found, the web search found no website that can be proven")
job("quiet", company="CSL", result="no address found, the web search did not answer (off); x", done=time.time() - 80000)
job("quiet2", company="GDT", result="no address found, the web search did not answer (off); x")
job("his", company="JLL", why="Skipped by you: no", result=NO)
job("sentform", company="Acme", why="Submit was clicked, no confirmation", result=NO)
job("rej", company="Acme2", state="rejected", result=NO)
job("bad", company="Acme3", score=json.dumps({"verdict": "rejected", "yes": 0, "votes": []}), result=NO)
job("ok", company="Acme4", result="sent")
job("deep", title="Director of Research at Deepgram - Jobicy", company="Jobicy", state="qualified", why="", result="sent")
job("deep2", title="Researcher at Prime Intellect - Jobicy", company="Jobicy", state="qualified", why="Skipped by you: no", result="sent")
with ap._lock, ap._con() as c:
    for i in ("deep", "deep2"):
        c.execute("INSERT INTO mail_apply VALUES (?,?,'jobs@jobicy.com, info@jobicy.com','jobicy.com',1,'m','sent')", (i, time.time() - 9))
    c.execute("INSERT INTO mail_people VALUES ('deep','HR','Eva Example','Head of HR','','[]',0,'eva@jobicy.com',1,'sent','','','')")
    T.record_tailored({"job_id": "j-deep", "email": ME, "jd": {"title": "Director of Research at Deepgram - Jobicy", "company": "Jobicy"}, "files": []})
    n = MR.again(c, [ME], time.time())
    w = {r["item"] for r in c.execute("SELECT item FROM mail_run WHERE state='waiting'")}
    ck(n == 4 and w == {"wix", "qual", "quiet", "deep"}, "wix, humana, the search that was down yesterday, and Deepgram; not his own no, not a pressed Submit, not a rejected one, not one that had the search", (n, w))
    ck(MR.again(c, [ME], time.time()) == 0 and MR.again(c, None, time.time()) == 0, "not at every claim, and never without an account")
    ck(tuple(c.execute("SELECT title, company FROM items WHERE id='deep'").fetchone()) == ("Director of Research", "Deepgram") and (T.get("j-deep") or {}).get("employer") == "Deepgram", "the job and its card have the real employer", T.get("j-deep"))
    ck(not c.execute("SELECT 1 FROM mail_people WHERE item='deep'").fetchone() and c.execute("SELECT state FROM mail_apply WHERE item='deep'").fetchone()[0] == "failed", "the letters to the board do not count for Deepgram")
    MR._AGAIN.clear()
    c.execute("UPDATE mail_run SET state='done', result='no address found, the web search found no website that can be proven; x', done=? WHERE item='wix'", (time.time(),))
    ck(MR.again(c, [ME], time.time()) == 0, "one more turn, not a turn for ever")
    PS.off, MR.GAP_S = (lambda *a, **k: ""), 0
    c.execute("UPDATE mail_run SET state='waiting' WHERE item='wix'")
    got = []
    for _ in range(6):
        x = MR.take(c, "twin", [ME], time.time())
        got += [x["id"]] if x.get("phase") == "mail" else []
        c.execute("UPDATE mail_run SET state='done', done=1 WHERE state='running'")
    ck(sorted(got) == ["deep", "qual", "quiet", "wix"], "and the worker really gets them, also the ones on hold", got)

print("[6] the worker")
import autopilot_worker as w  # noqa: E402
calls = []


def call(path, body=None, **k):
    calls.append((path.rsplit("/", 1)[1], body))
    return {"ok": True}


w.report = lambda *a, **k: calls.append(("line", k.get("line")))
EM_uncover, EM.uncover = EM.uncover, lambda *a, **k: {"company": "Acme Orbit", "url": "https://jobs.lever.co/acmeorbit/77"}
it = {"id": "x", "company": "jobgether", "title": "PM", "jd": TEXT}
ck(w.uncovered(it, post=call) == "" and it["company"] == "Acme Orbit" and calls[0] == ("employer", {"worker": w.NAME, "item": "x", "why": "Acme Orbit"}), "the job takes the real name before its papers are checked", calls)
EM.uncover = lambda *a, **k: {"why": "the web search did not find the original posting"}
it = {"id": "x", "company": "jobgether", "title": "PM", "jd": TEXT}
ck("did not find" in w.uncovered(it, post=call) and it["company"] == "jobgether" and w.uncovered({"id": "y", "company": "Acme"}, post=lambda *a, **k: 1 / 0) == "", "not found is said, a normal employer is not looked for")
import people_graph as PG  # noqa: E402
import known as KN  # noqa: E402
KN.load = lambda p="": ({"full_name": "Me Myself", "phone": ""}, [])
EM.fetch, w.call, looked = (lambda u, o=None: ""), call, []
w.to_people = lambda *a, **k: looked.append(a) or 0
calls.clear()
w.by_email(dict(it, not_uncovered="the web search did not find the original posting"), "nothing", "", TEXT)
ck(not looked and any(c_[0] == "line" and "the web search did not find" in str(c_[1]) for c_ in calls), "jobgether's own staff is not searched and not paid for, and the reason is in the log", calls)


def refuse(u):
    raise urllib.error.HTTPError(u, 403, "Forbidden", {}, None)


PG.safe_fetch, w.HOME_PROXY, EM.fetch = refuse, "http://home.test:1", (lambda u, o=None: "HOME" if o else "x")
w.home_state = lambda *a, **k: {"state": "on"}
ck(w.read_site("https://www.humana.com/") == "HOME", "a site that refuses the server is read through his home address")
w.home_state = lambda *a, **k: {"state": "down"}
try:
    w.read_site("https://www.humana.com/")
    ck(False, "his home address is down: said, not hidden")
except urllib.error.HTTPError:
    ck(True, "his home address is down: said, not hidden")

print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
