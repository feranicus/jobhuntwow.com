"""FOUR LETTERS INSTEAD OF A FORM (2026-12-26, his order), and none of them to a stranger. Runs the real server functions on a throwaway database; the search, the
model and the mail are injected. Invented people."""
import email
import email.policy
import os
import sys
import tempfile
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_four_")
ME = "owner@example.org"
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, JHW_OUT_DIR=TMP, JHW_ASK_DIR=os.path.join(TMP, "asks"), JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), JHW_LESSONS_DB=os.path.join(TMP, "l.sqlite"), AUTOPILOT_USERS=ME,
                  AUTOPILOT_DB=os.path.join(TMP, "ap.sqlite"), EVENTS_LOG=os.path.join(TMP, "e.jsonl"), GMAIL_SENDER="owner@example.org", JHW_EGRESS_LOOKUP="0", ALERT_DELIVERY="0", JHW_AUTOPILOT="1")
for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "JHW_SLOT", "GMAIL_SA_B64", "BRAVE_SEARCH_KEY"):
    os.environ.pop(k, None)
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"), ROOT]
try:
    import playwright.async_api  # noqa: F401
except Exception:
    a_, b_ = types.ModuleType("playwright"), types.ModuleType("playwright.async_api")
    b_.async_playwright, b_.TimeoutError, a_.async_api = None, TimeoutError, b_
    sys.modules.update({"playwright": a_, "playwright.async_api": b_})
from app import autopilot as ap, mailapply as MA  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:700]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


ap.is_main = lambda o: o == ME
box = []
mail = lambda raw: box.append(email.message_from_bytes(raw, policy=email.policy.default)) or "gm-%d" % len(box)  # noqa: E731
docs = lambda o, j: ([("resume_a.pdf", b"%PDF-1"), ("cover_letter_a.pdf", b"%PDF-2")], {"language": "de" if j == "jde" else "en", "jd": {"company": "Acme"}})  # noqa: E731


def job(i, title="Program Manager", state="working", loc="Berlin, Germany", jid="j", handoff=0):
    with ap._lock, ap._con() as c:
        c.execute("INSERT OR IGNORE INTO campaigns(id, owner, state, params) VALUES ('c1', ?, 'active', '{}')", (ME,))
        c.execute("INSERT OR REPLACE INTO items(id, campaign, owner, url, title, company, location, state, stage, why, score, job_id, worker, handoff, updated, created) VALUES (?, 'c1', ?, ?, ?, 'Acme', ?, ?, 'applying', 'x', '{\"verdict\": \"qualified\", \"why\": \"his field\"}', ?, 'twin', ?, 1, 1)",
                  (i, ME, "https://jobs.acme.test/" + i, title, loc, state, jid, handoff))
    return ap.item_owner(i)


def P(slot, name, role, *a):
    return {"slot": slot, "name": name, "role": role, "source": "https://www.linkedin.com/in/x", "addresses": list(a)}


def st(i):
    with ap._con() as c:
        return {m["label"]: m["state"] for m in MA.status_of(c, i)["mails"]}


print("[1] four letters")
it = job("a")
three = [P("VP", "Eva Example", "VP Delivery", "eva.example@acme.test", "eexample@acme.test", "eva@acme.test"), P("HR", "Ina Sample", "Head of People", "ina.sample@acme.test"), P("MANAGER", "Ole Muster", "Director Operations", "ole.muster@acme.test")]
r = MA.send_people(it, three, {}, name="Me Myself", mail=mail, docs=docs)
ck(r["sent"] == 0 and not box and "general mail" in r["why"], "nobody is written to before the company's own address is proven", r)
MA.send(it, ["jobs@acme.test", "info@acme.test"], True, name="Me Myself", mail=mail, docs=docs)
r = MA.send_people(it, three, {}, name="Me Myself", mail=mail, docs=docs)
ck(r["sent"] == 3 and [m["To"] for m in box] == ["jobs@acme.test, info@acme.test", "eva.example@acme.test", "ina.sample@acme.test", "ole.muster@acme.test"], "one to the company, three to people", [m["To"] for m in box])
txt = [m.get_body(("plain",)).get_content() for m in box]
ck("Dear Eva Example," in txt[1] and "As VP Delivery" in txt[1] and "look after hiring" in txt[2] and all(len(list(m.iter_attachments())) == 2 for m in box) and len({m["Subject"] for m in box}) == 1, "by name, with the reason, both documents, the same subject", txt[1])
ck(st("a") == {"jobs email": "sent", "info email": "sent", "email2VP": "sent", "email2HR": "sent", "email2Manager": "sent"}, "each with its own status", st("a"))
ck(MA.send_people(it, three, {}, name="Me", mail=mail, docs=docs)["sent"] == 0 and len(box) == 4, "never twice for one job")
print("[2] a guess that comes back")
back = lambda a: {"from": "Mail Delivery Subsystem <mailer-daemon@googlemail.com>", "subject": "Delivery Status Notification (Failure)", "body": a + " could not be found"}  # noqa: E731
MA.bounce(back("eva.example@acme.test"), mail, docs)
ck(box[-1]["To"] == "eexample@acme.test" and st("a")["email2VP"] == "sent", "the next spelling gets the letter", (box[-1]["To"], st("a")))
MA.bounce(back("eexample@acme.test"), mail, docs)
MA.bounce(back("eva@acme.test"), mail, docs)
n = len(box)
ck(st("a")["email2VP"] == "bounced" and n == 6, "after three spellings it is over, and said", (st("a"), n))
MA.bounce(back("jobs@acme.test"), mail, docs)
ck(st("a")["jobs email"] == "bounced" and st("a")["info email"] == "sent" and ap.item_owner("a")["state"] == "working", "jobs@ is red, info@ stays green", st("a"))
print("[3] who gets nothing")
b = job("b")
MA.send(b, ["jobs@acme.test"], True, name="Me", mail=mail, docs=docs)
MA.send_people(b, [P("HR", "Ina Sample", "Head of People", "ina.sample@acme.test"), P("VP", "Tom Test", "Head of PMO", "tom.test@other.test"), P("BOSS", "Ann Other", "CEO", "ann@acme.test")], {"MANAGER": "nobody found in public search results"}, name="Me", mail=mail, docs=docs)
ck(st("b") == {"jobs email": "sent", "email2HR": "skipped", "email2Manager": "nobody"}, "one letter a week to one person, none to another domain, none to an unknown role, and 'nobody found' is shown", st("b"))
for i, title, loc in (("c", "Senior DevOps Engineer", ""), ("d", "Cheffe/Chef de projets senior", "Nice, France"), ("e", "Project Manager", "Bogota, Colombia")):
    r = MA.send(job(i, title, loc=loc), ["jobs@acme.test"], True, name="Me", mail=mail, docs=docs)
    ck(not r["ok"] and r["why"].startswith("your own rule"), "%s: his own rule stops the mail" % title, r)
ck(MA.send(job("f", "Senior DevOps Engineer", handoff=1), ["jobs@acme.test"], True, name="Me", mail=mail, docs=docs)["ok"], "a job he started himself goes out")
ck(not MA.usable("jane@yourcompany.com") and not MA.usable("max.mustermann@acme.test"), "a sample address is nobody")
g = job("g")
MA.send(g, ["jobs@acme.de"], True, name="Me", mail=mail, docs=docs)
ck(MA.send(g, ["jobs@acme.test"], True, name="Me", mail=mail, docs=docs)["ok"] and not MA.send(g, ["info@acme.test"], True, name="Me", mail=mail, docs=docs)["ok"], "sent to the wrong company before: the right one still gets it, once")
print("[4] a German job")
h = job("h", "Projektleiter (m/w/d)", jid="jde")
MA.send(h, ["jobs@acme.test"], True, name="Me Myself", mail=mail, docs=docs)
MA.send_people(h, [P("VP", "Uwe Probe", "Bereichsleiter IT", "uwe.probe@acme.test")], {}, name="Me Myself", mail=mail, docs=docs)
ck(box[-2]["Subject"].startswith("Bewerbung als Projektleiter") and "Guten Tag Uwe Probe," in box[-1].get_body(("plain",)).get_content() and "email2Head" in st("h"), "a German text, and a Head is called a Head", (box[-2]["Subject"], st("h")))
print("[5] Google's limit and the brake")
with ap._lock, ap._con() as c:
    MA._table(c)
    now = time.time()
    ck(MA._room(c, now), "room today")
    MA.DAY_MAX, keep = 5, MA.DAY_MAX
    ck(not MA._room(c, now), "general mails, people and second spellings count together")
    MA.DAY_MAX = keep
    for k in range(9):
        c.execute("INSERT INTO mail_people VALUES (?, 'VP', 'x', 'y', '', '[]', 0, 'x', ?, 'bounced', '', '', '')", ("z%d" % k, now))
k_ = job("k")
MA.send(k_, ["jobs@acme.test"], True, name="Me", mail=mail, docs=docs)
r = MA.send_people(k_, three, {}, name="Me", mail=mail, docs=docs)
ck(r["sent"] == 0 and "came back" in r["why"], "too many wrong guesses: the guessing stops before Google locks the mailbox", r)
print("[6] what he sees")
with ap._lock, ap._con() as c:
    c.execute("DELETE FROM mail_people WHERE item LIKE 'z%'")
    c.execute("UPDATE items SET state='hold', why='filled to the Review page; the site did not confirm a submission' WHERE id='a'")
row = next(r for r in ap.status(ME, state="alt_email")["recent"] if r["id"] == "a")
ck(row["result"]["short"] == "Emailed 3 of 4" and len(row["alt_email"]["mails"]) == 5, "'Emailed 3 of 4' instead of 'Not confirmed'", row["result"])
ck([m["label"] for m in ap.item_detail(ME, "a")["mails"]] == ["info email", "jobs email", "email2VP", "email2HR", "email2Manager"], "and on the job's own screen", ap.item_detail(ME, "a")["mails"])
t = ap.read_log("alt_email").decode()
ck(all(x in t for x in ("email2VP sent", "email2HR sent", "Ina Sample, Head of People, ina.sample@acme.test", "came back: jobs@acme.test", "NOBODY FOUND", "had a letter from you")), "the log has every person, address and reason", t[:2500])
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='hold' WHERE state='working'")
job("q1", "Site Reliability Engineer", state="qualified")
ap.claim("twin")
ck(ap.item_owner("q1")["state"] == "rejected" and "Too technical" in ap.item_owner("q1")["why"], "a job his rules refuse today is not even started", ap.item_owner("q1"))
print("[7] the worker")
import autopilot_worker as w  # noqa: E402
import employer_mail as EM  # noqa: E402
import known as KN  # noqa: E402
KN.load = lambda p="": ({"full_name": "Me Myself", "phone": ""}, [])
calls, said = [], []
w.report = lambda *a, **k: said.append(k.get("line", "")) or {}
IT = {"id": "w1", "title": "PM", "company": "Acme", "url": "https://jobs.acme.test/1", "location": "Remote, Germany"}
find = lambda *a, **k: {"people": three, "why": {}}  # noqa: E731
seen = []


def ppl(co, dom, title, country, ask=None, log=None):
    seen.append((co, dom, country))
    return find()


def post(path, body):
    calls.append(path.rsplit("/", 1)[1])
    return {"ok": True, "to": body.get("to"), "id": "m", "sent": 3}


r = w.by_email(IT, "stuck", "s", "jd", find=lambda *a: {"to": ["jobs@acme.test"], "guessed": True, "domain": "acme.test"}, post=post, people=ppl)
ck(r[0] == "emailed" and calls == ["email", "email-people"] and seen == [("Acme", "acme.test", "Germany")], "first the company, then the people, in the country of the job", (r, calls, seen))
calls.clear()
r = w.by_email(IT, "stuck", "s", "jd", find=lambda *a: {"to": [], "why": "omilia.de has the name, but nothing ties it to this job"}, post=post, people=ppl)
ck(r == ("stuck", "s") and "email" not in calls and "nothing ties it" in said[-1], "no proven company, no letter to anybody", (r, said[-1:]))
r = w.by_email(IT, "stuck", "s", "jd", find=lambda *a: {"to": ["jobs@acme.test"], "guessed": True, "domain": "acme.test"}, post=post, people=lambda *a, **k: 1 / 0)
ck(r[0] == "emailed", "a fault in the search costs nothing")
sc = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck("<Mails list={r.alt_email.mails}" in sc and "<Mails list={d.mails} full" in sc, "both screens show them")
print("[8] the reader of the mailbox really reaches the bounce (29 Dec 2026: tracker.recent() did not exist, every pass stopped before the first mail)")
import base64  # noqa: E402
from app import gmail_read as GR, mailwatch as MW  # noqa: E402
job("w8")
MA.send(ap.item_owner("w8"), ["jobs@bounce.test"], True, name="Me", mail=mail, docs=docs)
MA.send_people(ap.item_owner("w8"), [P("VP", "Vera Probe", "VP Delivery", "vera.probe@bounce.test"), P("HR", "Udo Voll", "Head of People", "udo.voll@bounce.test")], {}, name="Me", mail=mail, docs=docs)
GR.BOXES = [ME]


def came(i, who, words):
    page = base64.urlsafe_b64encode(("<p>Your message to %s %s</p>" % (who, words)).encode()).decode()
    return {"id": i, "threadId": i, "internalDate": str(int(time.time() * 1000)), "payload": {"mimeType": "multipart/report", "headers": [{"name": "From", "value": "postmaster@bounce.test"}, {"name": "Subject", "value": "Undeliverable: Application"}],
                                                                                           "parts": [{"mimeType": "text/html", "body": {"data": page}}]}}


inbox = {"b1": came("b1", "vera.probe@bounce.test", "couldn't be delivered."), "b2": came("b2", "udo.voll@bounce.test", "failed: the recipient's mailbox is full")}
out = MW.run_once(fetch=lambda u, headers=None, params=None, timeout=0: (200, {"messages": [{"id": k} for k in inbox]} if u.endswith("/messages") else inbox[u.rsplit("/", 1)[1]]), tell=lambda *a: None)
ck(out["read"] == 2 and out.get("bounced") == 1 and st("w8")["email2VP"] == "bounced", "a mail that came back is counted, through the real reader", (out, st("w8")))
ck(st("w8")["email2HR"] == "sent", "a full mailbox is not a wrong address", st("w8"))

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
