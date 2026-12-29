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
EM.find = lambda co, jd, page, url, **k: {"to": [], "why": "nothing ties a website to this job"} if co == "Failed" else {"to": ["jobs@%s.test" % co.lower(), "info@%s.test" % co.lower()], "guessed": True, "domain": co.lower() + ".test"}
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
        from app import main as MAIN_
        return MAIN_.autopilot_worker_mail_done(MAIN_.WorkerReq(**{k_: body[k_] for k_ in ("worker", "item", "state", "why")}), "main")      # the real route
    assert ck_held, "not held"
    return MA.send(ap.item_owner(i), body["to"], body["guessed"], name=body["name"]) if v == "email" else MA.send_people(ap.item_owner(i), body["people"], body["nobody"], name=body["name"])


w.call, told_ = call, []
w.tell = told_.append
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
# 29 Dec 2026, his words: "why I see emails going out but no messages what so ever on telegram?"
news_ = next((x for x in told_ if "eva.example@stuck.test" in x), "")
ck(news_.startswith("EMAILED: ") and "- jobs@stuck.test" in news_ and "ina.sample@stuck.test" in news_ and "None" not in news_, "Telegram: one message per job, with everybody who got a letter", news_)
ck(len(told_) == 3 and not any("Closed" in x or "Failed" in x for x in told_), "a job whose letters did not go out sends none", [x.split("\n")[0] for x in told_])
ck(w.letters_news({"title": "PM", "company": "Acme", "state": "qualified"}, "emailed", "Emailed to jobs@a.test", None) == "EMAILED: PM - Acme\nEmailed to jobs@a.test", "a website of yesterday: the old words")
ck(w.letters_news({"title": "PM", "company": "Acme", "state": "qualified"}, "emailed", "", [{"to": "a@b.c", "state": "sent"}, {"to": "x@b.c", "state": "bounced"}, {"to": "e@b.c", "name": "Eva, HR", "state": "sent"}]).split("\n")[1:] == ["- a@b.c", "- Eva, HR, e@b.c", "The form comes later."], "what came back is not called sent")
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

print("[5] his order of 27 Dec: search, score + papers, ALL letters, only then the forms")
MR.stop(ME)
MR.GAP_S = 0
with ap._lock, ap._con() as c:
    c.execute("DELETE FROM mail_run")
    c.execute("UPDATE items SET state='rejected'")
    c.execute("INSERT INTO campaigns(id, owner, state, params) VALUES ('c9', ?, 'active', '{}')", (ME,))
SENT_ = []
PM.find_ = PM.find


def job9(i, state="qualified", score=GOOD, jid="j", title="Program Manager", stage=""):
    job(i, state, "", score, jid, title=title)
    with ap._lock, ap._con() as c:
        c.execute("UPDATE items SET campaign='c9', stage=?, attempts=0 WHERE id=?", (stage, i))


def step(mail_=True):
    r_ = ap.claim("twin", owners=[ME], mail=mail_)
    return r_.get("item") or {}, r_.get("idle") or ""


job9("new1", "queued", "", "")
job9("ord1")
job9("ord2")
job9("nopaper", jid="")
it, _ = step()
ck(it["id"] == "new1" and it.get("phase") != "mail", "1 every job is scored first", it.get("id"))
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='rejected', worker='', lease_until=0 WHERE id='new1'")
it, _ = step()
ck(it["id"] == "nopaper" and it["phase"] == "tailor", "2 then every qualified job gets its papers", (it.get("id"), it.get("phase")))
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='qualified', job_id='j', stage='', worker='', lease_until=0, attempts=0 WHERE id='nopaper'")
seen_, box[:] = [], []
for _ in range(3):
    it, _ = step()
    seen_.append((it.get("id"), it.get("phase")))
    other, why_ = step()
    ck(not other and "emails go first" in why_, "3 while one job gets its letters, no form is opened", (other.get("id"), why_))
    w.letters(it)
ck({i_ for i_, _ in seen_} == {"ord1", "ord2", "nopaper"} and {p_ for _, p_ in seen_} == {"mail"}, "3 ...and every job gets its letters", seen_)
ck(sum("jobs@" in str(m["To"]) for m in box) == 3 and len(box) > 3, "the company and the people", [str(m["To"]) for m in box])
MR.GAP_S = 45
it, _ = step()
ck(it.get("phase") == "apply" and it.get("mailed", "").startswith("jobs@") and ap.item_owner(it["id"])["state"] == "working", "4 only then the forms, and the form knows that the mail is out", (it.get("phase"), it.get("mailed")))
n_ = len(box)
st_, why_ = w.by_email(it, "stuck", "stuck on page 3", "jd", "https://x.test")
ck(st_ == "emailed" and "before the form" in why_ and "stuck on page 3" in why_ and len(box) == n_, "a form that fails afterwards sends nothing twice", (st_, why_))
MR.GAP_S = 0
job9("ord3")
with ap._lock, ap._con() as c:
    MR.first(c, [c.execute("SELECT * FROM items WHERE id='ord3'").fetchone()], time.time())
    ck(MR.due(c, [ME], time.time()) == 1, "it waits for its letters")
    c.execute("UPDATE campaigns SET state='paused' WHERE id='c9'")
it, _ = step()
ck(not it, "his Pause stops the letters too", it.get("id"))
with ap._lock, ap._con() as c:
    c.execute("UPDATE campaigns SET state='active' WHERE id='c9'")
keep, MA.DAY_MAX = MA.DAY_MAX, 1
it, _ = step()
ck(it.get("phase") == "apply", "Google's daily limit: the letters wait, the forms go on meanwhile", (it.get("id"), it.get("phase")))
MA.DAY_MAX = keep
ck(step(False)[0].get("phase") != "mail", "an older worker is never given a letters job")

print("[5b] his button Send alt emails on one job (28 Dec 2026)")
job9("wait1")
job9("press", "applied")
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET why='Submit was clicked, no confirmation' WHERE id='press'")
    c.execute("INSERT INTO items(id, campaign, owner, url, title, company, state, updated, created, attempts) VALUES ('q9', 'c9', ?, 'https://q9.test', 'PM', 'Q9', 'queued', 1, 1, 0)", (ME,))
keep_, w._pressed_submit = w._pressed_submit, lambda i: i == "press"
n_ = len(box)
MR.GAP_S = 999
ck(not MR.one("other@example.org", "press")["ok"] and not MR.one(ME, "nope")["ok"], "only his own jobs")
r_ = MR.one(ME, "press")
ck(r_["ok"], "the button takes a submitted job without a confirmation", r_)
it, _ = step()
ck((it.get("id"), it.get("phase"), it.get("his")) == ("press", "mail", True), "that one job is next: before the scoring of others and without the pause between two letters", (it.get("id"), it.get("phase")))
w.letters(it)
ck(len(box) > n_ and any("press" in str(m["To"]) for m in box[n_:]) and ap.item_owner("press")["state"] == "applied", "its letters are out, although Submit was pressed; the job stays applied", [str(m["To"]) for m in box[n_:]])
n_ = len(box)
st_, why_ = w.by_email(dict(ap.item_owner("press")), "stuck", "x", "jd", "https://x.test")
ck(len(box) == n_, "without his click a pressed Submit still stops every letter")
job9("tech2", "qualified", json.dumps({"verdict": "rejected", "why": "Too technical", "votes": [{"model": "a", "score": 2, "why": "Too technical"}]}))
ck("not qualified" in MR.one(ME, "tech2")["why"] and "No email" in MR.one(ME, "tech2")["why"], "a job that does not fit is refused with the reason")
job9("nop", jid="") if "jid" in job9.__code__.co_varnames else None
w._pressed_submit, MR.GAP_S = keep_, 0
with ap._lock, ap._con() as c:
    ck(not str((MR.view(c, ME) or {}).get("run", "")).startswith("his"), "the numbers of a big run are not replaced by one click")
    c.execute("DELETE FROM items WHERE id IN ('q9', 'wait1', 'press', 'tech2', 'nop')")

print("[5c] his button Send all missing emails (29 Dec 2026)")
from app import linkedin as LI, tracker as T_  # noqa: E402
with ap._lock, ap._con() as c:
    LI._table(c)
    for t_ in ("mail_run", "mail_apply", "mail_people", "li_people", "li_search", "items"):
        c.execute("DELETE FROM " + t_)
    c.execute("INSERT INTO campaigns(id, owner, state, params, query) VALUES ('cp', ?, 'paused', '{}', 'project manager')", (ME,))


def got_(i, *slots, state="sent", src="https://www.linkedin.com/in/x"):
    mailed(i)
    with ap._lock, ap._con() as c:
        for s_ in slots:
            c.execute("INSERT INTO mail_people(item, slot, name, role, source, addrs, idx, rcpt, ts, state) VALUES (?,?,'Old Friend','Head',?,'[]',0,?,?,?)", (i, s_, src, "%s@%s.test" % (s_.lower(), i), time.time() - 9e5, state))


def parkit(i):
    with ap._lock, ap._con() as c:
        c.execute("UPDATE items SET campaign='cp' WHERE id=?", (i,))


job9("pz1")
job9("pz2")
job9("pz3")
for i_ in ("pz1", "pz2", "pz3"):
    parkit(i_)
job("stuckx")
job("half")
got_("half", "VP")
job("onlyg", "applied", "confirmed")
got_("onlyg", "VP", "HR", state="nobody")
job("refused")
got_("refused", "HR", "MANAGER")
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO mail_people(item, slot, name, role, source, addrs, idx, rcpt, ts, state) VALUES ('refused','VP','A B','x','','[]',0,'a@refused.test',?,'failed')", (time.time() - 9e5,))
job("full3")
got_("full3", "VP", "HR", "MANAGER")
job("noli")
got_("noli", "VP", "HR", "MANAGER", src="https://acme.test/team")
job("formed", "applied", "the site confirmed it")
job("maybe2", "hold", "Submit was clicked, no confirmation")
job("mine", "hold", "Skipped by you: no")
job("noverdict", "failed", "Models unavailable", NONE, "")
job("talks", "applied", "ok", jid="jtalk")
job("notfit", "hold", "x", json.dumps({"verdict": "rejected", "why": "Too technical", "votes": [{"model": "a", "score": 2, "why": "x"}]}))
job("strange", owner="other@example.org")
job("halfway")
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO mail_apply VALUES ('halfway',1,'jobs@halfway.test','halfway.test',1,'','unknown')")
    c.execute("INSERT INTO mail_run VALUES ('pz3', ?, 'first-1', 1, 'waiting', '', 0, 0, '', 0)", (ME,))
keep_get, T_.get = T_.get, lambda j: {"stage": "tech"} if j == "jtalk" else {}
v = ap.status(ME)
ck(v["mail_run"]["left"] == 0 and v["mail_run"]["held"] == 1, "a letter in a paused search is not 'left', it is held", v["mail_run"])
ck("Nothing is running" in v["idle"]["text"] and '3 job(s) wait in the search "project manager", it is paused' in v["idle"]["text"] and v["idle"]["search"] == "cp", "the page says why nothing happens, and which search to resume", v["idle"])
p = MR.fill_plan(ME)
names = {k: sorted(r["id"] for r in x) for k, x in p.items() if k != "busy"}
ck(names == {"new": ["pz1", "pz2", "pz3", "stuckx"], "partly": ["half", "onlyg", "refused"], "sent": ["formed", "maybe2"], "again": ["noverdict"], "li": ["noli"], "tried": [], "left": ["halfway", "mine", "notfit", "talks"]}, "new, partly, form sent, LinkedIn only, and who is left alone", names)
r_ = MR.fill(ME, dry=True)
with ap._con() as c:
    ck(r_["new"] == 4 and c.execute("SELECT COUNT(*) FROM mail_run").fetchone()[0] == 1, "the preview starts nothing", r_)
ck(not MR.fill("other@example.org")["ok"], "nobody else")
box[:] = []
r_ = MR.fill(ME)
ck(r_["letters"] == 7 and MR.fill(ME, dry=True)["new"] == 0 and MR.fill(ME, dry=True)["busy"] == 8, "a second press adds nothing twice", (r_, MR.fill(ME, dry=True)))
ck(ap.status(ME)["mail_run"]["left"] == 7 and ap.status(ME)["idle"] == {}, "now they can go out, also from the paused search", ap.status(ME)["mail_run"])
from app import people_search as PS_  # noqa: E402
PS_._set_off("the search is down")
with ap._lock, ap._con() as c:
    ck(LI.take(c, "twin", [ME], time.time()) == {}, "the search is down: the LinkedIn jobs wait")
PS_._set_off("")
ran = []
for _ in range(12):
    it, _w2 = step()
    if not it:
        break
    ran.append((it["id"], it.get("phase"), bool(it.get("people_only"))))
    if it.get("people_only"):
        LI.finish("twin", it["id"])
        continue
    ck(it["phase"] == "mail" and bool(it.get("his")) == (it["id"] in ("half", "onlyg", "refused")), "%s: letters only, no form; a pressed Submit still counts for a job that had no mail" % it["id"])
    w.letters(it)
ck(ran[0] == ("noli", "mail", True) and sorted(x[0] for x in ran[1:]) == ["half", "onlyg", "pz1", "pz2", "pz3", "refused", "stuckx"], "each once, the paused search too", ran)
to = [str(m["To"]) for m in box]
ck("jobs@pz1.test, info@pz1.test" in to and "eva.example@pz1.test" in to and "jobs@half.test, info@half.test" not in to and "ina.sample@half.test" in to and "eva.example@half.test" not in to and "eva.example@refused.test" in to, "the company once, and only the people who were missing", to)
ck(ap.item_owner("pz1")["state"] == "qualified" and ap.item_owner("onlyg")["state"] == "applied" and not any("formed" in x or "maybe2" in x for x in to), "the job keeps its state, and the submitted forms wait for his second yes")
r_ = MR.fill(ME, dry=True)
ck((r_["new"], r_["partly"]) == (0, 0) and r_["tried"] >= 1 and r_["sent"] == 2 and r_["li"] == 0, "pressed again in the same week: nobody is searched for twice", r_)
keep_, w._pressed_submit, n_ = w._pressed_submit, lambda i: i in ("formed", "maybe2"), len(box)
ck(MR.fill(ME, sent=True)["letters"] == 2, "his second yes")
for _ in range(2):
    it, _w2 = step()
    ck(it.get("his") is True, "%s: his yes counts for a pressed Submit" % it.get("id"))
    w.letters(it)
ck(sum("jobs@" in str(m["To"]) for m in box[n_:]) == 2 and ap.item_owner("formed")["state"] == "applied", "their companies got the emails", [str(m["To"]) for m in box[n_:]])
w._pressed_submit = keep_
job("again2")
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO mail_run VALUES ('again2', ?, 'all-1', 1, 'done', '', 0, 1, 'no address found, the web search did not answer', ?)", (ME, time.time()))
ck(MR.fill(ME, dry=True)["new"] == 1, "a search that did not answer is not a try")
MR.fill(ME)
with ap._lock, ap._con() as c:
    c.execute("INSERT OR REPLACE INTO li_search VALUES ('noli', ?, 1, 'waiting', '', 0, '')", (ME,))
ck(MR.stop(ME)["stopped"] == 2 and not step()[0], "his Stop ends it")
T_.get = keep_get
with ap._lock, ap._con() as c:
    c.execute("DELETE FROM items")
    c.execute("DELETE FROM campaigns WHERE id='cp'")
job9("ord1")
mailed("ord1x")
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO mail_apply VALUES ('ord1', ?, 'jobs@ord1.test', 'ord1.test', 1, 'o', 'sent')", (time.time(),))
    c.execute("INSERT INTO mail_people(item, slot, name, role, source, addrs, idx, rcpt, ts, state, msg_id, why, sign) VALUES ('ord1','VP','Eva Example','Head','x','[]',0,'eva.example@ord1.test',?,'sent','','','{}')", (time.time(),))

print("[6] no letter for a job that is not qualified NOW")
bad_ = json.dumps({"verdict": "rejected", "why": "Too technical", "votes": [{"model": "a", "score": 2, "why": "Too technical"}]})
for i_, sc_, st_, word in (("tech", bad_, "qualified", "not qualified (Too technical"), ("dis", NONE, "hold", "not qualified"), ("unscored", "", "qualified", "no verdict yet"), ("rejd", GOOD, "rejected", "is rejected")):
    job9(i_, st_, sc_)
    r_ = MA.send(ap.item_owner(i_), ["jobs@%s.test" % i_], True, name="Me")
    ck(not r_["ok"] and word in r_["why"] and MA.send_people(ap.item_owner(i_), [], {}, name="Me")["sent"] == 0 and word in MA.send_people(ap.item_owner(i_), [], {}, name="Me")["why"], "%s: no letter, and it says why" % i_, r_)
n_ = len(box)
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='rejected' WHERE id='ord1'")
    c.execute("UPDATE mail_people SET addrs=? WHERE item='ord1' AND slot='VP'", (json.dumps(["eva.example@ord1.test", "eva@ord1.test"]),))
MA.bounce(back("eva.example@ord1.test"))
with ap._con() as c:
    ck(c.execute("SELECT idx FROM mail_people WHERE item='ord1' AND slot='VP'").fetchone()[0] == 1, "the next spelling was there")
ck(len(box) == n_, "a letter that comes back after the job was rejected is not tried again")

sc = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck(all(x in sc for x in (">Restart alt email</button>", ">Send all missing emails</button>", "missing-preview", "s.idle.text", ">Stop the letters</button>", "<Letters d={d} />", "/api/autopilot/alt-email/preview")), "the button, the stop and the list are on the page")
ws = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
ck('"note": "letters"' in ws and ws.index('item.get("phase") == "mail":\n                letters(item)') < ws.index("one(item, profile)\n"), "the worker says it can, and never opens a form for it")
print("test_mailrun: " + ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
