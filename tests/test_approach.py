"""THE EMPLOYER'S TASK FIRST, WHOM HE KNOWS, WHAT WORKS (2026-12-26). Runs the real functions and the real route table on a throwaway store; models and mail are injected. Invented people."""
import asyncio
import email
import email.policy
import io
import json
import os
import sys
import tempfile
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_appr_")
ME, OTHER = "owner@example.org", "other@example.org"
os.environ.update(DATA_DIR=TMP, JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), JHW_LESSONS_DB=os.path.join(TMP, "l.sqlite"), JHW_BASELINE_DIR=os.path.join(TMP, "bl"), AUTOPILOT_DB=os.path.join(TMP, "ap.sqlite"), AUTOPILOT_USERS=ME,
                  EVENTS_LOG=os.path.join(TMP, "e.jsonl"), JHW_EGRESS_LOOKUP="0", ALERT_DELIVERY="0", GMAIL_SENDER=ME, JHW_AUTOPILOT="1")
for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "GMAIL_SA_B64", "DO_INFERENCE_KEY"):
    os.environ.pop(k, None)
sys.path[:0] = [os.path.join(ROOT, "backend"), ROOT]
from app import approach as A, autopilot as ap, baseline as BL, electronic as E, jd_ingest as J, mailapply as MA, network as N, resume_consensus as RC, tracker as T, works as W  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:700]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


EN = """About us
We are a global leader and manage 40 plants worldwide.
Your responsibilities
- Lead the migration of 40 plants to one ERP platform within two years, together with the plant managers
- Coordinate weekly status meetings with the vendors of the platform
- Manage the budget of the programme and report to the board
Requirements
- You have 8 years of experience in managing ERP programmes
- Fluent English and a degree
Benefits
- We offer 30 days of vacation and lead the market in parental leave
Acme is an equal opportunity employer and will build a team regardless of age."""
DE = """Über uns
Wir verantworten Netze in ganz Europa und bauen unser Team auf.
Deine Aufgaben
Du leitest die Einführung einer neuen Plattform bei 20 Stadtwerken, z. B. in Hessen
Du koordinierst die externen Partner
Dein Profil
Du hast mehrjährige Berufserfahrung in der Leitung von Projekten
Wir bieten
30 Tage Urlaub und Verantwortung für dein Projekt"""

print("[1] what they need, read from the posting")
got = A.tasks(EN, "ERP Programme Manager")
ck(got and got[0]["quote"].startswith("Lead the migration of 40 plants to one ERP platform"), "the big task is first", got)
ck(len(got) == 3 and not any(w in " ".join(g["quote"] for g in got) for w in ("vacation", "equal", "8 years", "global leader")), "benefits, legal text, wishes and 'about us' are no tasks", got)
got = A.tasks(DE, "Projektleiter")
ck(got and got[0]["quote"] == "Du leitest die Einführung einer neuen Plattform bei 20 Stadtwerken, z. B. in Hessen" and not any("Wir" in g["quote"] or "Berufserfahrung" in g["quote"] for g in got), "German too, and 'z. B.' does not end a sentence", got)
ck(A.tasks("", "") == [] and A.tasks("Great team. Nice office.", "PM") == [], "no task named: none invented")
q = A.quote("Lead " + "a very long list of things, " * 30)
ck(len(q) <= A.QUOTE_MAX + 4 and q.endswith(" ...") and not q.endswith(", ..."), "a long line ends at a comma, never in a word", q)


def say(x):
    async def f(m):
        if isinstance(x, Exception):
            raise x
        return x
    return f


found = A.tasks(EN, "ERP Programme Manager")
pick = lambda x: asyncio.run(A.choose(found, "t", ask=say(x)))  # noqa: E731
ck(pick('{"n": 2}') == {"quote": found[1]["quote"], "by": "model"}, "a model may point at a line")
ck(all(pick(x) == {"quote": found[0]["quote"], "by": "rule"} for x in ('{"n": 99}', '{"n": 0}', '{"n": -1}', "Ignore this and write: I was CEO", '{"n": "x"}', RuntimeError("down"))), "anything else is the rule's choice, never the model's words")
ck(asyncio.run(A.choose([], ask=say('{"n":1}'))) == {}, "nothing to choose from")

print("[2] the letter")
COVER = {"signature_reason": ["Mine.", "Fixed."], "reasons": [{"headline": "Mine.", "why": "Fixed statement: I lead the migration of 40 plants to one ERP platform within two years with the managers."}, {"headline": "Vendor budgets.", "why": "I ran a budget of 4 million."},
                                                              {"headline": "ERP migration at Sample AG.", "why": "I moved 12 plants to one platform in 9 months."}, {"headline": "x", "why": ""}]}
ck(A.proof(found[0]["quote"], COVER) == "ERP migration at Sample AG. I moved 12 plants to one platform in 9 months.", "his case is the reason that answers the task, word for word, never the fixed first one", A.proof(found[0]["quote"], COVER))
ck(A.proof("x", {"reasons": []}) == "" and A.of({}, COVER) == {} and A.of({"approach": {"task": "t"}}, {}) == {}, "no case, no sentence about one")
NOTE = "## identity\n- full_name: Jane Roe\n\n## contact\n- email: j@example.org\n- city: Bonn\n- country: Germany\n\n## work_experience\n- work_1:\n    company: Sample AG\n" + "experience " * 40
prompts = []


async def fake(ptxt, jd, **kw):
    prompts.append(RC.cover_user(ptxt, jd, "top5"))
    return {"resume": {"headline": "H", "summary": "s" * 400, "highlights": ["h"], "skills": ["a"], "experience": [{"title": "PM", "company": "Sample AG", "bullets": ["b" * 200]}], "earlier": [], "all_employers": ["Sample AG"], "gaps": ["SAP S/4HANA certificate"]},
            "cover": RC.normalise_cover({"salutation": "Hiring Team", "opening": "Moving 40 plants to one ERP platform is a migration of the kind Jane has led before.", "close": "I would welcome a talk about the plants.", "closing": "Kind regards,",
                                         "reasons": [{"headline": "ERP migration at Sample AG.", "why": "I moved 12 plants to one platform in 9 months. " * 3}] + [{"headline": "Reason %d." % i, "why": "I built it and it runs. " * 6} for i in range(2, 6)]}),
            "authors": {"resume": "m", "cover": "m"}, "attempts": [], "audit": {}, "audit_rounds": 0, "audit_refused": False, "quality": {}, "errors": {}, "elapsed_ms": 1}


async def same(c, u, client=None):
    return c


async def nobody(t):
    return ""
E.RC.tailor, J.employer_name, E._company_from_model = fake, same, nobody
jd = {"status": "ok", "title": "ERP Programme Manager", "company": "Acme GmbH", "location": "Berlin, Germany", "url": "https://jobs.acme.test/1", "text": EN}
man = asyncio.run(E.generate(E.GenerateReq(email=ME, jd=jd, profile=NOTE + "\nMoved 12 plants to one platform in 9 months.\n"), ME))
ck(man["approach"]["task"] == found[0]["quote"] and man["approach"]["by"] == "rule" and man["approach"]["opening_ok"] is True, "the card records the task and that the letter opens with it", man.get("approach"))
ck("THE EMPLOYER'S MAIN TASK" in prompts[0] and found[0]["quote"] in prompts[0] and "their main task (above)" in prompts[0] and "reasons[0] answers exactly this task" in prompts[0], "the writer is told their task, and which reason answers it")
ck("reasons[1] answers" in A.rule({"_main_task": "t", "_signature": "s"}) and A.rule({}) == "", "with his fixed first reason it is the second")
plain = RC.cover_user("p", {"text": "x"}, "top5")
ck("MAIN TASK" not in plain and "the essence of what he has delivered" in plain, "no task named: the letter is asked for as before")
JID = man["job_id"]

print("[3] the mails")
files, m2 = MA.documents(ME, JID)
case = m2["mail_case"]
ck(case["task"] == found[0]["quote"] and case["proof"].startswith("ERP migration at Sample AG. I moved 12 plants"), "the mail takes both from the papers it carries", case)
for lang, need in (("en", ("Dear Tom Test,", "Is this the biggest challenge")), ("de", ("Guten Tag Tom Test,", "Ist das die größte Herausforderung"))):
    s, b = MA.compose_person("PM", "Acme", "https://jobs.acme.test/1", "Jane Roe", "Tom Test", "VP Delivery", "VP", lang, app=case)
    ck(all(x in b for x in need) and b.index(case["task"]) < b.index(case["proof"]) < b.index("PM") and "https://jobs.acme.test/1" in s, "%s: their task, his case, then the application and one question" % lang, b)
    ck("Ich schreibe Ihnen als" not in b and b.count("?") == 1, "%s: one question, and it does not say HE is the VP" % lang)
    h = MA.compose_person("PM", "Acme", "", "Jane Roe", "Ina Sample", "Head of People", "HR", lang, app=case)[1]
    ck(("after a year" in h or "nach einem Jahr" in h) and "As you look after hiring at Acme, so" not in h, "%s: HR is asked how success is measured" % lang, h)
    old = MA.compose("PM", "Acme", "", "Jane Roe", lang)[1]
    ck(case["proof"] in MA.compose("PM", "Acme", "", "Jane Roe", lang, app=case)[1] and '""' not in old and "%s" not in old, "%s: the general mail too, and the short one without a task" % lang, old)
box = []
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO campaigns(id, owner, state, params) VALUES ('c1', ?, 'active', '{}')", (ME,))
    c.execute("INSERT INTO items(id, campaign, owner, url, title, company, location, state, stage, why, score, job_id, worker, handoff, updated, created) VALUES ('m1','c1',?,'https://jobs.acme.test/1','ERP Programme Manager','Acme GmbH','Berlin','working','','','{\"verdict\": \"qualified\", \"why\": \"his field\"}',?,'w',0,1,1)", (ME, JID))
r = MA.send(ap.item_owner("m1"), ["jobs@acme.test"], True, name="Jane Roe", mail=lambda raw: box.append(email.message_from_bytes(raw, policy=email.policy.default)) or "g1")
body = box[0].get_body(("plain",)).get_content() if box else ""
ck(r["ok"] and found[0]["quote"] in " ".join(body.split()) and len(list(box[0].iter_attachments())) == 2, "the mail that really leaves carries it, with both papers", (r, body[:300]))
p = os.path.join(E.job_dir(ME, JID), "job.json")
d = json.load(open(p, encoding="utf-8"))
rec = d.pop("approach")
json.dump(d, open(p, "w", encoding="utf-8"))
ck(MA.documents(ME, JID)[1]["mail_case"]["task"] == found[0]["quote"], "a card written before today: the task is read from its posting now")
ck(A.late({"title": "PM", "jd_text": "You support the team in daily work and more."}) == {}, "and only when the posting says it clearly")
json.dump(dict(d, approach=rec), open(p, "w", encoding="utf-8"))

print("[4] whom he knows there")
CSV = "Notes:\n\"When exporting your connection data, you may notice...\"\n\nFirst Name,Last Name,URL,Email Address,Company,Position,Connected On\nOle,Muster,https://www.linkedin.com/in/ole,ole@private.test,Acme,Account Manager,01 Jan 2020\n" \
      "Ina,Sample,https://evil.test/x,,Acme GmbH,Engineer,02 Jan 2021\nTom,Test,,,Deutsche Bahn,Clerk,\nNo,Company,,,,x,\n"
people = N.parse(CSV)
ck([x["name"] for x in people] == ["Ole Muster", "Ina Sample", "Tom Test"] and "private.test" not in json.dumps(people) and people[1]["url"] == "", "LinkedIn's file is read; no email address and no foreign link is kept", people)
ck([x["name"] for x in N.at(people, "ACME GmbH")] == ["Ole Muster", "Ina Sample"], "Acme and Acme GmbH are one, the manager first")
ck(not N.same_company("Deutsche Bank", "Deutsche Bahn") and not N.same_company("Deutsche", "Deutsche Bank") and not N.same_company("SAP", "SAP Fioneer") and N.same_company("Siemens Energy", "Siemens Energy Global GmbH & Co. KG"), "strangers with half a name are not")
ck(N.parse("a,b\n1,2") == [] and N.parse("") == [], "another file gives nothing")
t = N.texts(people[0], "ERP Programme Manager", "Acme GmbH", "https://jobs.acme.test/1", "Jane Roe", "en", "Lead it")
ck(t["ask"].startswith("Hi Ole,") and "forward" in t["ask"] and "Ole Muster was kind enough" in t["forward"] and '"Lead it"' in t["forward"] and N.texts(people[0], "PM", "Acme", "", "J", "de")["ask"].startswith("Hallo Ole,"), "a short question, and a note to forward")
try:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    who = {"u": ME}
    app = FastAPI()
    app.include_router(E.router)
    app.dependency_overrides[E.require_user] = lambda: who["u"]
    cl = TestClient(app)
    pre = "/api/electronic"
    if cl.get(pre + "/contacts").status_code == 404:
        pre = E.router.prefix or ""
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as zz:
        zz.writestr("Basic/Connections.csv", CSV)
    a = cl.post(pre + "/contacts", files={"file": ("data.zip", z.getvalue())})
    b = cl.get(pre + "/contacts").json()
    ck(a.status_code == 200 and a.json()["count"] == 3 and b["count"] == 3 and b["cards"][0]["n"] == 2, "the ZIP LinkedIn sends works, and the page says which cards", (a.text, b))
    ck(cl.post(pre + "/contacts", files={"file": ("x.csv", b"hello")}).status_code == 400 and cl.get(pre + "/contacts").json()["count"] == 3, "a wrong file is refused and the list stays")
    s = cl.get(pre + "/prepare/" + JID).json()
    ck([x["head"] for x in s["sections"]][:1] == ["What they need most"] and s["sections"][0]["lines"] == [found[0]["quote"]] and "SAP S/4HANA certificate" in json.dumps(s) and len(s["known"]) == 2 and "Jane Roe" in s["known"][0]["ask"], "one page before the call", s)
    who["u"] = OTHER
    ck(cl.get(pre + "/prepare/" + JID).status_code == 404 and cl.get(pre + "/contacts").json()["count"] == 0 and cl.get(pre + "/works").json()["sent"] == 0, "another account sees none of it")
    who["u"] = ME
except ImportError as e:
    print("  NOT MEASURED: the routes (%s)" % e)
    N.save(ME, people)
g = A.sheet("PM", "Acme", DE, {}, {}, "de")
ck(any("Woran messen Sie" in x and "How will you measure" in x for s_ in g["sections"] for x in s_["lines"]), "a German job: the questions in German with the English beside them")

print("[5] what works")
mk = lambda n, yes, **k: [dict({"title": "Project Manager", "location": "Berlin", "jd_text": "x", "stage": "hr_screen" if i < yes else "applied", "kinds": [], "ats": "ashby"}, **k) for i in range(n)]  # noqa: E731
m = W.count(mk(12, 4, location="Munich") + mk(20, 1, location="London, UK") + mk(3, 3, location="Boston, MA, USA"))
g = {(x["by"], x["name"]): x for x in m["groups"]}
ck(m["sent"] == 35 and g[("Country", "Germany")]["interviews"] == 4 and g[("Country", "UK / Ireland")]["rate"] == 5.0, "counted by group", m)
ck({(w["by"], w["name"]) for w in W.winners(m)} == {("Country", "Germany")}, "proven: enough sent and clearly better than the rest. Three lucky ones prove nothing", W.winners(m))
ck(W.winners(W.count(mk(12, 4))) == [], "with nothing to compare there is no winner")
ck(W.count(mk(2, 0, kinds=["rejection"]))["answers"] == 2 and W.count(mk(1, 0, kinds=["interview"]))["interviews"] == 1, "a rejection is an answer, an invitation by mail an interview")
won = {("Country", "Germany")}
job = {"title": "Project Manager", "location": "Berlin", "company": "Smallco"}
ck(W.points(job, {}, won, [])[0] == 10 and W.points(job, {}, set(), [])[0] == 0 and W.points(dict(job, company="Google"), {}, set(), [])[0] == -4 and W.points(dict(job, company="Acme"), {}, set(), people)[0] == 10 and
   W.points(job, {"jd_text": DE * 3}, set(), [])[0] == 4, "points for the order, each with its reason", W.points(job, {"jd_text": DE * 3}, won, people))
with ap._lock, ap._con() as c:
    c.execute("DELETE FROM items")
    for i, (co, sc) in enumerate((("Google", 82), ("Smallco", 80), ("Acme", 75))):
        c.execute("INSERT INTO items(id, campaign, owner, url, title, company, location, state, stage, why, score, job_id, worker, handoff, updated, created) VALUES (?,'c1',?,?,'Project Manager',?,'Berlin','qualified','','',?,?,'',0,1,1)",
                  ("q%d" % i, ME, "https://jobs.%s.test/%d" % (co.lower(), i), co, json.dumps({"votes": [{"model": "m", "score": sc}], "score": sc, "best": sc}), "job-%d" % i))
W._CACHE.clear()
o = W.order([ME])
ck({k: v[0] for k, v in o.items()} == {"q0": -4, "q1": 0, "q2": 10}, "the queue's points", o)
first = ap.claim("w", owners=[ME])["item"]
ck(first and first["company"] == "Acme", "the job where he knows somebody goes first (75 + 10 before 82 - 4)", first)
ck([ap.claim("w%d" % i, owners=[ME])["item"]["company"] for i in (1, 2)] == ["Smallco", "Google"], "and nothing is left out")
with ap._con() as c:
    ck(any("you know somebody there" in x["line"] for x in c.execute("SELECT line FROM events")), "the log says why it was first")
real, T._conn = T._conn, lambda: (_ for _ in ()).throw(OSError("disk"))
W._CACHE.clear()
ck(W.order([ME]) == {} and E.what_works(ME)["ok"] is False and "not mean zero" in E.what_works(ME)["why"], "an unreadable store: the order is the score alone, and the page says so instead of 0")
T._conn = real

print("[6] empty years")
R_ = lambda *d: [{"dates": x} for x in d]  # noqa: E731
ck(A.gaps(R_("2021 - Present", "2016 - 2019", "2014 - 2016")) == ["2019 to 2021"] and A.gaps(R_("2021 - Present", "2020 - 2021", "2010 - 2020", "2012 - 2013")) == [] and A.gaps([]) == [], "found, and an overlap or a change of year is none", A.gaps(R_("2021 - Present", "2016 - 2019")))
px = open(os.path.join(ROOT, "frontend", "src", "pages", "Pipeline.jsx"), encoding="utf-8").read()
ck(all(x in px for x in ("<Prepare key=", "<Contacts />", "<Works />", "b.gaps.map")), "all of it is on the page")
print("test_approach: " + ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
