"""RESTART ALT EMAIL (2026-12-27, his order). Real server functions and the real worker function on a throwaway database; mail, search and model are injected. Invented people."""
import email
import email.policy
import json
import os
import sys
import tempfile
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_run_")
ME = "owner@example.org"
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, JHW_OUT_DIR=TMP, JHW_ASK_DIR=os.path.join(TMP, "asks"), JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), JHW_LESSONS_DB=os.path.join(TMP, "l.sqlite"), AUTOPILOT_USERS=ME,
                  AUTOPILOT_DB=os.path.join(TMP, "ap.sqlite"), EVENTS_LOG=os.path.join(TMP, "e.jsonl"), GMAIL_SENDER=ME, GMAIL_SA_B64="x", JHW_EGRESS_LOOKUP="0", ALERT_DELIVERY="0", JHW_AUTOPILOT="1")
for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "JHW_SLOT", "BRAVE_SEARCH_KEY"):
    os.environ.pop(k, None)
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"), ROOT]
try:
    import playwright.async_api  # noqa: F401
except Exception:
    a_, b_ = types.ModuleType("playwright"), types.ModuleType("playwright.async_api")
    b_.async_playwright, b_.TimeoutError, a_.async_api = None, TimeoutError, b_
    sys.modules.update({"playwright": a_, "playwright.async_api": b_})
from app import autopilot as ap, mailapply as MA, mailrun as MR  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:700]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


ap.is_main = lambda o: str(o).lower() == ME
box = []
mail = lambda raw: box.append(email.message_from_bytes(raw, policy=email.policy.default)) or "gm-%d" % len(box)  # noqa: E731


def docs(owner, jid):
    if not jid.startswith("j"):
        raise FileNotFoundError("no papers")
    return [("resume_a.pdf", b"%PDF-1" * 400), ("cover_letter_a.pdf", b"%PDF-2" * 300)], {"language": "en", "jd": {"company": "Acme"}}


MA.documents, MA._gmail_send = docs, mail
GOOD = json.dumps({"rule": "quorum: 2 of 2 models scored >= 5", "votes": [{"model": "a", "score": 8, "why": "his field"}]})
NONE = json.dumps({"verdict": "hold", "why": "Models unavailable", "votes": []})
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO campaigns(id, owner, state, params) VALUES ('c1', ?, 'stopped', '{}')", (ME,))


def job(i, state="hold", why="stuck on a page", score=GOOD, jid="j", owner=ME, title="Program Manager"):
    with ap._lock, ap._con() as c:
        c.execute("INSERT OR REPLACE INTO items(id, campaign, owner, url, title, company, location, state, stage, why, score, job_id, worker, handoff, updated, created, attempts) VALUES (?, 'c1', ?, ?, ?, ?, 'Berlin, Germany', ?, 'applying', ?, ?, ?, '', 0, ?, 1, 3)",
                  (i, owner, "https://jobs.%s.test/1" % i, title, i.title(), state, why, score, jid, int(time.time())))


def mailed(i, dom=None):
    with ap._lock, ap._con() as c:
        MA._table(c)
        c.execute("INSERT INTO mail_apply VALUES (?,?,?,?,1,'old-1','sent')", (i, time.time() - 99, "jobs@%s.test, info@%s.test" % (i, i), dom or i + ".test"))


print("[1] which jobs")
job("stuck")
job("failed", "failed", "failed after 3 attempts")
job("gone", "hold", "Emailed to jobs@gone.test, info@gone.test (guessed from the company's website, delivery not confirmed). The form: stuck")
mailed("gone")
job("sentby", "applied", "Sent by email to jobs@sentby.test, the address in the posting (Gmail took it, id x)")
mailed("sentby")
job("form", "applied", "the site confirmed it")
job("nomodel", "failed", "Models unavailable", NONE, "")
job("nopapers", "hold", "stuck", GOOD, "")
job("his", "hold", "Skipped by you: no")
job("maybe", "hold", "Submit was clicked, no confirmation")
job("closed", "hold", "the posting is closed")
job("rej", "rejected", "Low pay")
job("other", "hold", owner="other@example.org")
p = MR.start(ME, dry=True)
ck((p["letters"], p["again"], p["left"]) == (5, 2, 2) and p["dry"], "failed, on hold, a closed posting (27 Dec: the company may have a similar job) and 'only jobs@/info@' get letters; no verdict or no papers is scored again; his own no and a pressed Submit are left alone", p)
with ap._con() as c:
    MR._table(c)
    ck(not c.execute("SELECT 1 FROM mail_run").fetchone() and ap.item_owner("nomodel")["state"] == "failed", "the preview changes nothing")
ck(not MR.start("other@example.org")["ok"], "nobody else can send from his mailbox")
r = MR.start(ME)
ck(r["ok"] and MR.start(ME, dry=True)["busy"] == 5 and MR.start(ME, dry=True)["letters"] == 0, "a second press adds nothing twice", MR.start(ME, dry=True))
n, q = ap.item_owner("nomodel"), ap.item_owner("nopapers")
ck(n["state"] == "queued" and n["attempts"] == 0 and n["campaign"] != "c1" and q["state"] == "qualified", "Models down: scored again from zero, in a run that is active although the old one is stopped", (n, q))
with ap._con() as c:
    ck(c.execute("SELECT state FROM campaigns WHERE id=?", (n["campaign"],)).fetchone()[0] == "active", "...and that run is really active")
with ap._lock, ap._con() as c:
    c.execute("UPDATE campaigns SET state='paused' WHERE id=?", (n["campaign"],))      # only the letters now

print("[2] the worker")
import autopilot_worker as w  # noqa: E402
import employer_mail as EM  # noqa: E402
import known as KN  # noqa: E402
import people_graph as PM  # noqa: E402
KN.load = lambda p="": ({"full_name": "Me Myself", "phone": ""}, [])
EM.fetch = lambda u: ""
EM.find = lambda co, jd, page, url: {"to": [], "why": "nothing ties a website to this job"} if co == "Failed" else {"to": ["jobs@%s.test" % co.lower(), "info@%s.test" % co.lower()], "guessed": True, "domain": co.lower() + ".test"}
PM.find = lambda co, dom, title, country, **k: {"people": [{"slot": "VP", "name": "Eva Example", "role": "Head of PMO", "source": "x", "addresses": ["eva.example@" + dom]}, {"slot": "HR", "name": "Ina Sample", "role": "Head of People", "source": "x", "addresses": ["ina.sample@" + dom, "ina@" + dom]}],
                                                              "why": {"MANAGER": "nobody found in public search results"}}
state_seen, fresh_ = {}, []


def call(path, body=None, **k):
    i, v = body.get("item"), path.rsplit("/", 1)[1]
    ck_held = MR.is_mine(body["worker"], i)
    state_seen[i] = ap.item_owner(i)["state"]
    if v == "report":
        return ap.report(body["worker"], i, body["state"], body["stage"], body["why"], line=body.get("line", ""))
    if v == "fresh-docs":
        fresh_.append(i)
        return {"ok": i != "closed", "why": "old CV", "files": ["resume_a.pdf"]}
    if v == "mail-done":
        return {"ok": MR.finish(body["worker"], i, body["state"], body["why"])}
    assert ck_held, "not held"
    return MA.send(ap.item_owner(i), body["to"], body["guessed"], name=body["name"]) if v == "email" else MA.send_people(ap.item_owner(i), body["people"], body["nobody"], name=body["name"])


w.call = call
ck(ap.claim("twin", owners=[ME]).get("item") is None, "an older worker is never given a letters job: it would open the form")
MR.GAP_S = 0
order = []
for _ in range(9):
    it = ap.claim("twin", owners=[ME], mail=True).get("item")
    if not it:
        break
    ck(it["phase"] == "mail" and ap.item_owner(it["id"])["state"] != "working", "%s: handed out, its own state untouched" % it["id"])
    ck(ap.claim("twin2", owners=[ME], mail=True).get("item") is None, "one at a time")
    order.append(it["id"])
    w.letters(it)
ck(sorted(order) == ["closed", "failed", "gone", "sentby", "stuck"], "each once", order)
to = [m["To"] for m in box]
ck(to.count("jobs@stuck.test, info@stuck.test") == 1 and "eva.example@stuck.test" in to and "ina.sample@stuck.test" in to, "the company and its people", to)
ck("jobs@gone.test, info@gone.test" not in to and "eva.example@gone.test" in to and "eva.example@sentby.test" in to, "who had jobs@/info@ before gets only the people", to)
ck(ap.item_owner("sentby")["state"] == "applied" and ap.item_owner("sentby")["why"].startswith("Sent by email"), "an applied job stays applied")
ck(ap.item_owner("stuck")["state"] == "hold" and ap.item_owner("stuck")["why"].startswith("Emailed to") and ap.item_owner("failed")["state"] == "failed", "sent: 'Emailed'; nothing sent: as it was", ap.item_owner("stuck")["why"])
ck(MR.start(ME, dry=True)["letters"] == 2, "pressed again: only the two jobs that got nothing", MR.start(ME, dry=True))

ck(sorted(fresh_) == sorted(order), "before a letter leaves, the job's papers are checked and redone when they show an old CV", fresh_)
ck("jobs@closed.test, info@closed.test" not in to, "papers that could not be redone are not mailed", to)
print("[3] inside the job")
d = ap.item_detail(ME, "stuck")
L = d["letters"]
ck([x["label"] for x in L] == ["general address", "email2Head", "email2HR"] and all(x["state"] == "sent" for x in L), "every mail in order", L)
ck(L[1]["body"] == box[to.index("eva.example@stuck.test")].get_body(("plain",)).get_content().rstrip("\n") or L[1]["body"].split() == box[to.index("eva.example@stuck.test")].get_body(("plain",)).get_content().split(), "the text is the one that left", L[1]["body"][:200])
ck(L[1]["subject"].startswith("Application to position") and L[1]["files"] == ["resume_a.pdf (2 kB)", "cover_letter_a.pdf (2 kB)"] and L[1]["link"].startswith("https://mail.google.com/mail/?authuser=") and L[1]["link"].endswith("#all/" + L[1]["id"]), "subject, papers and the link to Gmail", L[1])
ck(any(m["state"] == "nobody" and "nobody found" in m["why"] for m in d["mails"]), "and who got none, with the reason")
old = ap.item_detail(ME, "gone")["letters"][0]
ck(old["to"].startswith("jobs@gone.test") and old["body"] == "" and "Gmail has it" in old["why"] and old["link"].endswith("old-1"), "a mail from before: its address, and Gmail for the text", old)
f = ap.item_detail(ME, "failed")
ck(f["letters"] == [] and "nothing ties a website" in f["mail_run"]["result"], "nothing sent: the reason stands in the job", f["mail_run"])
back = lambda a: {"from": "mailer-daemon@googlemail.com", "subject": "Delivery Status Notification (Failure)", "body": a + " could not be found"}  # noqa: E731
MA.bounce(back("ina.sample@stuck.test"))
MA.bounce(back("jobs@stuck.test"))
L = {x["to"]: x for x in ap.item_detail(ME, "stuck")["letters"]}
ck(L["ina.sample@stuck.test"]["state"] == "bounced" and L["ina@stuck.test"]["state"] == "sent" and L["jobs@stuck.test, info@stuck.test"]["state"] == "sent" and L["jobs@stuck.test, info@stuck.test"]["back"] == "jobs@stuck.test", "what came back is red, the second spelling is there too", L.keys())
ck(ap.item_detail("other@example.org", "stuck") == {"known": False}, "nobody else sees it")
v = ap.status(ME)["mail_run"]
ck((v["left"], v["done"], v["sent"], v["nothing"]) == (0, 5, 3, 2), "the numbers beside the button", v)

print("[4] it waits, it survives, it stops")
job("late")
job("late2")
MR.start(ME)
keep, MA.DAY_MAX = MA.DAY_MAX, 1
ck(ap.claim("twin", owners=[ME], mail=True).get("item") is None and "limit" in ap.status(ME)["mail_run"]["waits"], "Google's limit: it waits, and the page says so")
MA.DAY_MAX = keep
a = ap.claim("twin", owners=[ME], mail=True)["item"]
ap.release_own("twin")
b = ap.claim("twin", owners=[ME], mail=True)["item"]
ck(a["id"] == b["id"], "the server restarted in the middle: the same job again", (a["id"], b["id"]))
ck(not MR.finish("somebody", b["id"], "emailed", "x") and not MR.is_mine("somebody", b["id"]), "only the worker that holds it")
MR.finish("twin", b["id"], "nothing", "")
ck(MR.stop(ME)["stopped"] >= 1 and ap.claim("twin", owners=[ME], mail=True).get("item") is None, "his Stop ends it")
MR.GAP_S = 45
job("late3")
MR.start(ME)
ck(ap.claim("twin", owners=[ME], mail=True).get("item") is None, "between two letters jobs there is room for a form")
sc = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck(all(x in sc for x in (">Restart alt email</button>", ">Stop the letters</button>", "<Letters d={d} />", "/api/autopilot/alt-email/preview")), "the button, the stop and the list are on the page")
ws = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
ck('"note": "letters"' in ws and ws.index('item.get("phase") == "mail":\n                letters(item)') < ws.index("one(item, profile)\n"), "the worker says it can, and never opens a form for it")
print("test_mailrun: " + ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
