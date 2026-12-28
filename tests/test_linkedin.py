"""28 Dec 2026: the wrong resume on the site (Ashdod in papers for the EU), letters that said "he", and the LinkedIn messages. Real functions on a throwaway store, invented people, no network."""
import asyncio
import json
import os
import re
import sys
import tempfile
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP, ME = tempfile.mkdtemp(prefix="jhw_li_"), "owner@example.org"
os.environ.update(DATA_DIR=TMP, JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), AUTOPILOT_DB=os.path.join(TMP, "ap.sqlite"), JHW_LESSONS_DB=os.path.join(TMP, "l.sqlite"), EVENTS_LOG=os.path.join(TMP, "e.jsonl"), AUTOPILOT_USERS=ME, JHW_AUTOPILOT="1",
                  SESSION_SECRET="t" * 40, ALERTS_ENABLED="0", ALERT_DELIVERY="0", JHW_EGRESS_LOOKUP="0", JHW_JEVSTEP="0")
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "backend"), ROOT]
import learned_sync as LS  # noqa: E402
from app import autopilot as AP, baseline as B, coverguard as CG, electronic as E, firsthand as FH, linkedin as LI, mailapply as MA, mailrun as MR, network as N, resume_consensus as RC, tracker as T, wanted as W  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (str(d)[:600],)) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


NAME = "Eva Example"
print("[1] a letter says I")
for t, want in (("Acme needs a lead, and Eva Example has handled this kind of work.", "Acme needs a lead, and I have handled this kind of work."), ("As manager at Bluebird, he moved 400 applications.", "As manager at Bluebird, I moved 400 applications."),
                ("He would welcome talking about how his work helps.", "I would welcome talking about how my work helps."), ("He also led it, he runs it himself and he carries the budget.", "I also led it, I run it myself and I carry the budget."), ("Eva Example's teams deliver.", "My teams deliver."),
                ("The theme of the shell is good, this team has it.", "The theme of the shell is good, this team has it."), ("I lead teams.", "I lead teams.")):
    ck(FH.i_say(t, NAME) == want, want, FH.i_say(t, NAME))
ck(FH.third("He built it.") and FH.third("Eva Example has built it.", NAME) and not FH.third("I built it with the head of IT."), "a finished letter is asked the same question")
ck("the letter speaks about him as he" in CG.defects(["Dear Acme,", "2. Built. As manager he ran a portfolio."]), "an unsent letter that says he is written again")

print("[2] the right home")
for t, eu, il in (("I am based in Ashdod, Israel, hold a Latvian (EU) passport and work remotely.", "I am based in Friedberg, Germany and work remotely.", "I am based in Ashdod, Israel and work remotely."),
                  ("I hold a Latvian (EU) passport and work remotely across time zones.", "I work remotely across time zones.", "I work remotely across time zones."),
                  ("I would like to talk. Reach me on WhatsApp at +972 52 000 0000, as I travel.", "I would like to talk. Reach me on WhatsApp at +49 1, as I travel.", "I would like to talk. Reach me on WhatsApp at +972 52 000 0000, as I travel."),
                  ("I returned to Israel after 16 years in Germany. I lead teams.", "I lead teams.", "I returned to Israel after 16 years in Germany. I lead teams."), ("I led projects for clients in Israel.",) * 3, ("Degree of the ORT Ashdod Technological School.",) * 3):
    ck(FH.at_home(t, "", "Friedberg, Germany", "+49 1") == eu and FH.at_home(t, "IL") == il, "EU: " + eu, (FH.at_home(t, "", "Friedberg, Germany", "+49 1"), FH.at_home(t, "IL")))
ck(FH.wrong_home("x +972 52 000 0000", "") and not FH.wrong_home("x +972 52 000 0000", "IL") and not FH.wrong_home("ORT Ashdod Technological School", ""), "the finished file is checked; his school stays")
ck(not FH.wrong_home("Eva\nEXPERIENCE\nx\nEDUCATION\nNaval school\nAshdod, Israel", "") and FH.wrong_home("Eva\nAshdod, Israel\nEXPERIENCE\nx\nEDUCATION\ny", ""), "the town of his school in Education is no address, the one under his name is")

print("[3] the delivered files")
PROFILE = ("## identity\n- full_name: Eva Example\n\n## contact\n- email: eva@example.org\n- phone: \"+49150000000\"\n- address_line: Musterweg 1\n- city: Friedberg\n- country: Germany\n- postal_code: \"61169\"\n\n## us_presence\n- us_company: Example LLC\n- us_address_line: 1 Example Road\n- us_city: Lewes\n- us_state_code: DE\n"
           "- us_postal_code: \"19958\"\n- us_phone: \"+13025550100\"\n- us_cover_letter_note: \"I work through Example LLC on a B2B basis.\"\n\n## il_presence\n- il_city: Ashdod\n- il_country: Israel\n- il_phone: \"+972520000000\"\n- il_cover_letter_note: \"I returned to Israel.\"\n\n") + "experience " * 60


async def fake(ptxt, jd, **kw):
    return {"resume": {"headline": "Project Manager", "summary": "Based in Ashdod, Israel. " + "She leads programmes. " * 20, "highlights": ["Reach me at +972 52 000 0000"], "skills": ["a"], "experience": [{"title": "PM", "company": "Acme", "bullets": ["b" * 200]}], "earlier": [], "all_employers": ["Acme"]},
            "cover": RC.normalise_cover({"salutation": "Hiring Team", "opening": "Acme needs a lead, and Eva Example has handled this kind of work.", "reasons": [{"headline": "Reason %d." % i, "why": "As manager he moved %d00 applications to the cloud and he runs the platform. I hold a Latvian (EU) passport." % i} for i in range(1, 6)],
                                         "close": "I am based in Ashdod, Israel and hold a Latvian (EU) passport.", "closing": "Kind regards,"}),
            "authors": {"resume": "m", "cover": "m"}, "attempts": [], "audit": {}, "audit_rounds": 0, "audit_refused": False, "quality": {}, "errors": {}, "elapsed_ms": 1}


E.RC.tailor = fake
TXT = "We are hiring a remote project manager to own the delivery of our cloud platform and to lead the team. " * 4


def write(loc, company="Acme Works"):
    m = asyncio.run(E.generate(E.GenerateReq(jd={"title": "Project Manager", "company": company, "location": loc, "text": TXT, "url": "https://jobs.example.org/1?trk=x"}, profile=PROFILE), _user=ME))
    d, out = E.job_dir(ME, m["job_id"]), {}
    for f in m["files"]:
        if f.endswith(".docx"):
            with zipfile.ZipFile(os.path.join(d, f)) as z:
                out["cover" if f.startswith("cover") else "resume"] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", z.read("word/document.xml").decode("utf-8")))
    return m, out


m, d = write("Berlin, Germany")
both = d["cover"] + d["resume"]
ck("Musterweg 1, 61169 Friedberg, Germany" in d["cover"] and "Musterweg 1, 61169 Friedberg, Germany" in d["resume"], "Germany and EU: his full Friedberg address on both", d["cover"][:260])
ck("Ashdod" not in both and "972" not in both and "passport" not in d["cover"].lower() and m["region_check"] != "FAILED", "no Ashdod, no Israeli phone, no passport line", d["cover"][-500:])
ck("I have handled" in d["cover"] and " he " not in d["cover"] and m["cover_shape"] == "ok", "the letter says I, and its shape is right the first time (8 of 11 had failed on the passport line)", (m["cover_shape"], m.get("cover_shape_problems")))
m, d = write("Austin, TX")
ck("1 Example Road" in d["cover"] and "Ashdod" not in d["cover"] + d["resume"] and "Musterweg" not in d["cover"], "US: the US address only")
m, d = write("Tel Aviv, Israel")
ck("Ashdod, Israel" in d["resume"] and "+972" in d["cover"] and "Musterweg" not in d["cover"], "Israel: Ashdod")

from app import rebuild as RB  # noqa: E402
from docx import Document  # noqa: E402
dj = E.job_dir(ME, "j-he")
os.makedirs(dj, exist_ok=True)
doc = Document()
doc.add_paragraph("2. Built. As manager he ran a portfolio.")
doc.save(os.path.join(dj, "cover_letter_x.docx"))
ck(RB.letter_defects(ME, "j-he", {"files": ["cover_letter_x.docx"], "cover_clean": 1}, []) and not RB.letter_defects(ME, "j-he", {"files": ["cover_letter_x.docx"], "cover_clean": CG.CLEAN_V}, []), "a letter checked by the older rules is read again, one checked by today's is not")

print("[4] how the wrong resume got there")
try:
    B.save(ME, "baseline_resume_IL.pdf", "x" * 900)
    ck(False, "the Israeli file can not become the main one")
except ValueError:
    ck(True, "the Israeli file can not become the main one")
tmp = tempfile.mkdtemp()
LS.BASELINE_GLOB, LS.HERE = os.path.join(tmp, "baseline_resume.*"), tmp
for f in ("baseline_resume.pdf", "baseline_resume_IL.pdf"):
    open(os.path.join(tmp, f), "wb").write(f.encode())
sent, OLD = [], [True]


class R:
    def __init__(self, b):
        self.b = b

    def read(self):
        return self.b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def server(req, timeout=0):
    b = json.loads(req.data)
    sent.append((b["name"], b["country"]))
    return R(json.dumps({ME: dict({"roles": 6}, **({} if OLD[0] else {"country": b["country"]}))}).encode())


push = lambda: LS.push_baseline(say=lambda x: None, poster=server, base="https://x.test", token="t")  # noqa: E731
push()
ck(sent[-1] == ("baseline_resume.pdf", ""), "the main resume is sent last: also on an old server it wins", sent)
sent.clear()
OLD[0] = False
push()
ck(sent == [("baseline_resume_IL.pdf", "IL")], "a server that did not know the country gets the Israeli one again, the main one is there", sent)
sent.clear()
push()
ck(not sent, "nothing is sent twice")
os.environ["JHW_TEST"] = "1"
ck(LS._push_baseline(say=lambda x: None) == "none" and LS.fetch.__module__ == "learned_sync", "a test never sends his resume to the real site")
os.environ.pop("JHW_TEST")
sh = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
ck('JHW_TEST="1"' in sh and sh.index("        his_resumes_first()\n") < sh.index("and not search_works()") < sh.index("elif not (do_tests()"), "WIRED: tests are marked as tests, and a release puts the right resume there before the first test")

print("[4b] a test never asks a real model")
from app import approach, llm, qwen  # noqa: E402,F401
os.environ["JHW_TEST"], keep_key, llm.DO_KEY = "1", llm.DO_KEY, "not-a-key"
for nm, co in (("complete", lambda: llm.complete("answer", [{"role": "user", "content": "x"}])), ("chat", lambda: llm.chat({"model": "deepseek-v4.1-flash-1214", "messages": []}))):
    t0 = time.time()
    try:
        asyncio.run(co())
        ck(False, "llm.%s refuses" % nm)
    except Exception as e:
        ck("test" in str(e) and time.time() - t0 < 1, "llm.%s refuses at once" % nm, e)
os.environ.pop("JHW_TEST")
llm.DO_KEY = keep_key
asked = {}


async def spy(role, messages, **k):
    asked.update(k)
    return "{\"n\": 2}"


keep, llm.complete = llm.complete, spy
two = [{"quote": "Lead the migration of the platform", "score": 5}, {"quote": "Own the budget of the programme", "score": 4}]
ck(asyncio.run(approach.choose(two, "PM"))["by"] == "model" and asked["max_tokens"] >= 300 and asked["quiet"], "the model that picks the employer's main task has room to answer (it had 60 tokens and never did)", asked)
llm.complete = keep

print("[5] who can open the door")
N.save(ME, [{"name": "Ida Friend", "company": "Bluebird", "position": "Director Cloud", "url": "https://www.linkedin.com/in/ida-friend?trk=1"}, {"name": "Tom Other", "company": "Greyfox", "position": "HR", "url": ""}])
m, _ = write("Berlin, Germany", "Bluebird GmbH")
JID = m["job_id"]
with AP._lock, AP._con() as c:
    c.execute("INSERT INTO campaigns(id, owner, state, params) VALUES ('c1', ?, 'active', '{}')", (ME,))
    c.execute("INSERT INTO items(id, campaign, owner, url, title, company, state, job_id, created, updated) VALUES ('i1', 'c1', ?, 'https://jobs.example.org/1', 'Project Manager', 'Bluebird GmbH', 'qualified', ?, 1, 1)", (ME, JID))
it = AP.item_owner("i1")
ck(LI.record(it, [{"slot": "MANAGER", "name": "Max Boss", "role": "Head of Delivery", "source": "https://de.linkedin.com/in/max-boss/?x=1"}, {"slot": "HR", "name": "No Link", "role": "HR", "source": "https://bluebird.test/team"}, {"slot": "VP", "name": "Bad Link", "role": "VP", "source": "https://evil.test/in/x"}]) == 1, "only people with a real profile link are kept")
ck(LI.record(dict(it, owner="other@example.org"), [{"name": "Max Boss", "role": "x", "source": "https://www.linkedin.com/in/a"}]) == 0, "for his account only")
with AP._lock, AP._con() as c:                         # found for a letter before this existed: name, role, link and the email are on file
    MA._table(c)
    c.execute("INSERT INTO mail_people VALUES ('i1','VP','Vera Chief','VP Delivery','https://www.linkedin.com/in/vera-chief','[\"vera@bluebird.test\"]',0,'vera@bluebird.test',?,'sent','m','','{}')", (time.time(),))
    c.execute("INSERT INTO mail_people VALUES ('i1','MANAGER','Max Boss','Head of Delivery','','[\"max@bluebird.test\"]',0,'max@bluebird.test',?,'failed','','x','{\"name\": \"Eva Example\"}')", (time.time(),))
ps = LI.for_job(ME, T.get(JID))
ck([(p["name"], p["slot"]) for p in ps] == [("Ida Friend", ""), ("Vera Chief", "VP"), ("Max Boss", "MANAGER")] and ps[0]["url"] == "https://www.linkedin.com/in/ida-friend" and ps[2]["url"] == "https://www.linkedin.com/in/max-boss", "the person he knows first, then VP, HR, manager, clean links; people of older letters are there too", ps)
ck(ps[1]["mail"]["state"] == "sent" and ps[2]["mail"]["state"] == "failed", "what became of the email stands beside it", (ps[1]["mail"], ps[2]["mail"]))
t = ps[0]["text"]
ck(t.startswith("Hi Ida,") and "refer me internally, or introduce me to the person in charge (maybe Max Boss)" in t and "https://jobs.example.org/1\n" in t and t.endswith("Eva") and " he " not in t, "a friend: refer or introduce, with the job", t)
CO = {"reasons": [{"headline": "What sets me apart.", "why": "Always the same."}, {"headline": "A EUR 200M+ migration in Germany.", "why": "As manager he moved 400 applications to the cloud. Two integrators worked to one plan."}, {"headline": "Risk registers people read.", "why": "I ran the risk register and the dependency map for 26 programmes."}, {"headline": "Hands on.", "why": "I still write code."}]}
pt = LI.pitch(CO, "Own the risk register and the dependency map", NAME)
ck(pt["vp"].startswith("A EUR 200M+ migration") and pt["manager"].startswith("Risk registers") and len(pt["three"]) == 3 and "sets me apart" not in str(pt) and " he " not in str(pt), "the pitch: the result for the VP, their own task for the manager, three reasons for HR, all from his letter", pt)
texts = {sl: LI.message("job", {"name": "Max Boss", "role": "Head of Delivery"}, "Project Manager", "Bluebird", "https://jobs.example.org/1?x=1", NAME, "en", pt, "", sl) for sl in ("VP", "HR", "MANAGER")}
ck(len({x["text"] for x in texts.values()}) == 3 and "ten minutes" in texts["VP"]["text"] and "3 reasons why" in texts["HR"]["text"] and '"Own the risk register and the dependency map"' in texts["MANAGER"]["text"] and "biggest challenge" in texts["MANAGER"]["text"], "three people, three different texts", texts["MANAGER"]["text"])
for l in ("en", "de"):
    for ti in ("Project Manager", "Principal Technical Program Manager for Microsoft Security and Cloud Platforms " * 3):
        for sl in ("VP", "HR", "MANAGER"):
            x = LI.message("job", {"name": "Maximilian Bossmann", "role": "Head of Delivery"}, ti, "Bluebird Security and Cloud Services", "https://jobs.example.org/1", NAME, l, pt, "", sl)
            ck(len(x["note"]) <= 200 and x["note"].endswith(NAME) and len(x["text"]) <= 1300 and "%s" not in x["text"] + x["note"] + x["follow"], "%s %s: the invitation fits into 200 characters, the message into 1300" % (l, sl), (len(x["note"]), x["note"]))
v = LI.view(ME, T.get(JID))
ck([m_["slot"] for m_ in v["missing"]] == ["HR"] and v["missing"][0]["url"].startswith("https://www.linkedin.com/search/results/people/?keywords=") and v["can_search"], "who is still missing, with a search he can open himself", v["missing"])
td = LI.todo(ME)
ck(td["left"] == 3 and td["jobs"][0]["job_id"] == JID, "the list of all open cards", td["left"])
ck(LI.todo("other@example.org")["jobs"] == [], "another account sees nothing")
IDA = ps[0]["who"]
LI.mark(ME, JID, IDA)
ck(LI.for_job(ME, T.get(JID))[0]["sent"] and LI.todo(ME)["left"] == 2, "sent is remembered")
m2, _ = write("Berlin, Germany", "Bluebird")
ck("you wrote to Ida" in LI.for_job(ME, T.get(m2["job_id"]))[0]["wait"] and all(p["name"] != "Ida Friend" for j in LI.todo(ME)["jobs"] for p in j["people"]), "one person is not asked again for the next job within three weeks")
later = time.time() + 22 * 86400
ck(LI.for_job(ME, T.get(m2["job_id"]), now=later)[0]["wait"] == "", "...after that, yes")
wk = time.time() + 7 * 86400
ck(LI.for_job(ME, T.get(JID), now=wk)[0]["due"] and LI.todo(ME, now=wk)["jobs"][0]["people"][0]["name"] == "Ida Friend" and "follow-up" in LI.for_job(ME, T.get(JID))[0]["follow"], "no answer after 6 days: a short reminder is ready, first in the list")
LI.mark(ME, JID, IDA, "follow")
ck(not LI.for_job(ME, T.get(JID), now=wk)[0]["due"], "one reminder, not two")
LI.mark(ME, JID, IDA, "replied")
ck((LI.todo(ME)["sent"], LI.todo(ME)["replied"]) == (1, 1) and LI.for_job(ME, T.get(JID))[0]["outcome"] == "replied", "answers are counted")
LI.mark(ME, JID, IDA, "no")
ck("said no" in LI.for_job(ME, T.get(m2["job_id"]), now=later)[0]["wait"], "who said no is never asked again")
LI.mark(ME, JID, IDA, "undo")
ck(not LI.for_job(ME, T.get(JID))[0]["sent"] and not LI.mark(ME, JID, IDA, "drop table"), "undo; an unknown word is refused")

print("[5b] his button Find them, and Send email to")
ck(LI.search(ME, JID)["ok"] and "already" in LI.search(ME, JID)["why"] and not LI.search("other@example.org", JID)["ok"], "asked once")
got = AP.claim("twin", owners=[ME], mail=True)["item"]
ck(got["id"] == "i1" and got["phase"] == "mail" and got["people_only"] and AP.item_owner("i1")["state"] == "qualified", "it is the next thing the worker does; the job itself is not touched", got.get("phase"))
with AP._con() as c:
    ck(not c.execute("SELECT 1 FROM mail_run WHERE item='i1'").fetchone(), "its letters still wait for their own turn")
ck(LI.only_search("twin", "i1") and not LI.only_search("other", "i1") and MR.is_mine("twin", "i1"), "the worker holds it")
ck(LI.finish("twin", "i1") and "of 3 people found" in LI.view(ME, T.get(JID))["search"]["result"] and not LI.finish("twin", "i1"), "done, and the page says how many")
box = []
MA._gmail_send = lambda raw: box.append(raw) or "gm-1"
MA.documents = lambda o, j: ([("resume_x.pdf", b"%PDF-1"), ("cover_letter_x.pdf", b"%PDF-2")], {"language": "en", "jd": {"company": "Bluebird"}})
os.environ.update(GMAIL_SENDER=ME, GMAIL_SA_B64="x")
with AP._lock, AP._con() as c:
    c.execute("UPDATE items SET score=? WHERE id='i1'", (json.dumps({"verdict": "qualified", "votes": [{"model": "a", "score": 8, "why": "x"}]}),))
from app import rebuild as RB2  # noqa: E402
RB2.old_papers = lambda o, j: []
r = LI.email(ME, JID, "MANAGER")
ck(r["ok"] and len(box) == 1 and b"max@bluebird.test" in box[0], "the email to the hiring manager alone, from his mailbox", r)
ck(not LI.email(ME, JID, "MANAGER")["ok"] and not LI.email(ME, JID, "VP")["ok"] and len(box) == 1, "nobody gets it twice", LI.email(ME, JID, "VP"))
ck(not LI.email("other@example.org", JID, "HR")["ok"], "only from his own account")
with AP._lock, AP._con() as c:
    c.execute("UPDATE mail_people SET state='failed' WHERE item='i1' AND slot='MANAGER'")
    c.execute("UPDATE items SET state='rejected' WHERE id='i1'")
ck("rejected" in LI.email(ME, JID, "MANAGER")["why"] and len(box) == 1, "a rejected job writes to nobody")
ws = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
ck(ws.index('if item.get("people_only"):') < ws.index('item["gone"] = True', ws.index("def letters(item")), "WIRED: the worker looks for people only, before any letter")
for u, w in (("javascript:alert(1)", ""), ("https://linkedin.com.evil.test/in/x", ""), ("https://www.linkedin.com/company/x", ""), ("https://linkedin.com/in/a-b/", "https://www.linkedin.com/in/a-b")):
    ck(LI.clean(u) == w, "link: %s" % u, LI.clean(u))
from fastapi import HTTPException  # noqa: E402
for call in (lambda: E.linkedin_job(JID, _user="other@example.org"), lambda: E.linkedin_sent(E.LinkedInSent(job_id=JID, who="x"), _user="other@example.org"), lambda: E.linkedin_find(E.LinkedInSent(job_id=JID), _user="other@example.org"), lambda: E.linkedin_email(E.LinkedInSent(job_id=JID, slot="HR"), _user="other@example.org")):
    try:
        call()
        ck(False, "only his own cards")
    except HTTPException as e:
        ck(e.status_code == 404, "only his own cards")

print("[6] the people are found without an email domain too")
import people_graph as PG  # noqa: E402
doors = []


def api(path, body):
    doors.append((path.rsplit("/", 1)[1], body))
    if path.endswith("people-cache"):
        return {"people": [{"slot": "HR", "name": "Rita Recruiter", "role": "Head of HR", "source": "https://www.linkedin.com/in/rita"}]} if body["key"].startswith("-bluebird") else {}
    return {"ok": False, "why": "off"}


got = PG.find("Bluebird GmbH", "", "Project Manager", "Germany", item="i1", api=api, ask=lambda q: "{}", fetch=lambda u: 1 / 0, log=lambda x: None)
ck(got["people"] == [] and [p["name"] for p in got["profiles"]] == ["Rita Recruiter"], "no domain: nobody is mailed, the profile is kept for LinkedIn", got)

print("[7] AI is his field")
for t, w in (("AI Program Manager", "ai"), ("Head of AI", "ai"), ("AI Transformation Lead", "ai"), ("GenAI Product Manager", "ai"), ("KI Projektleiter", "ai"), ("AI Sales Representative", ""), ("Maintenance Manager", "")):
    ck(W.kind(t) == w, "%s -> %s" % (t, w or "the models judge"), W.kind(t))
real = open(os.path.join(ROOT, "agent", "userdata", "candidate.md"), encoding="utf-8").read()
k, block = W.focus("AI Program Manager", "", real)
ck(k == "ai" and all(x in block for x in ("LangGraph", "Exa.ai", "herkos.net", "jobhw.org")), "his AI products and tools, Exa.ai too, lead the papers", block[:300])
ck("herkos.net" in W.focus("Head of IT", "", real)[1], "directors' papers name the AI products as well")
print("test_linkedin: " + ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
