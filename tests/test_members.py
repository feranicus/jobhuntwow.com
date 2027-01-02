"""FULL MEMBERS (28 Dec 2026, his order): named people get his features with THEIR OWN mailbox, rules and browser. The home address and the letters are for them only.
Through the real routes, with the real tokens of the slots. No network, no model, invented people."""
import json
import os
import sys
import tempfile
import time
from email import message_from_bytes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "backend"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "agent", "flows"), ROOT]
TMP = tempfile.mkdtemp()
HIS, NICK, DEMO, ALICE = "owner@example.org", "nick@example.org", "demo@example.org", "alice@example.org"
os.environ.update({"JHW_TEST": "1", "DATA_DIR": TMP, "AUTOPILOT_DB": os.path.join(TMP, "a.sqlite"), "JHW_TRACKER_DB": os.path.join(TMP, "t.sqlite"), "PROFILES_DB": os.path.join(TMP, "p.sqlite"), "ALERTS_ENABLED": "0",
                   "SESSION_SECRET": "test-secret-not-used-in-prod", "AUTOPILOT_TOKEN": "m" * 40, "AGENT_PROXY_TOKEN": "p" * 40, "AUTOPILOT_USERS": HIS, "AUTOPILOT_POOL": "1", "AUTOPILOT_SLOTS": "3", "JHW_OUT": TMP,
                   "JHW_MEMBERS": NICK + "," + DEMO + "+", "GMAIL_SENDER": "boss@example.org", "AUTOPILOT_EMAIL_FROM": "", "GMAIL_SA_B64": "e30=", "JHW_MAIL_READ": "0", "JHW_JEVSTEP": "0", "JHW_INTENTS": "0", "JHW_EGRESS_LOOKUP": "0",
                   "AUTOPILOT_EMAIL_APPLY": "1"})
os.environ.pop("JHW_MAIL_BOXES", None)
FAILS = []


def ck(c, m, d=""):
    print("  %s  %s%s" % ("ok  " if c else "FAIL", m, ("   " + str(d)[:260]) if d != "" else ""), flush=True)
    if not c:
        FAILS.append(m)


from app import auth, autopilot as ap, gmail_read as GR, linkedin as LI, lowpay as LP, mailapply as MA, mailrun as MR, mailwatch as MW, members as MB, pool, portfolio, profiles as P, qualify as Q, tracker, truth, usjob, users  # noqa: E402
from app.main import app  # noqa: E402
import asyncio  # noqa: E402
import pool_agent as PA  # noqa: E402

M = "m" * 40


def call(method, path, body=None, user="", token=""):
    h = [(b"host", b"jobhw.org"), (b"content-type", b"application/json")]
    if user:
        try:
            users.create_user(user, "Correct-Horse-9!")
        except Exception:
            pass
        h.append((b"cookie", ("%s=%s" % (auth.SESSION_COOKIE, auth.make_session(user))).encode()))
    if token:
        h.append((b"authorization", ("Bearer " + token).encode()))
    raw, out, sent = json.dumps(body).encode() if body is not None else b"", {"status": 0, "body": b""}, [False]

    async def receive():
        if sent[0]:
            await asyncio.sleep(3600)
        sent[0] = True
        return {"type": "http.request", "body": raw, "more_body": False}

    async def send(m):
        out["status"] = m.get("status", out["status"])
        out["body"] += m.get("body", b"")
    p, _, qs = path.partition("?")
    asyncio.new_event_loop().run_until_complete(app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https", "path": p, "raw_path": p.encode(), "query_string": qs.encode(),
                                                     "headers": h, "client": ("203.0.113.9", 1), "server": ("jobhw.org", 443)}, receive, send))
    try:
        d = json.loads(out["body"] or b"{}")
    except ValueError:
        d = {}
    return out["status"], d


FULL = {"full_name": "Nick Example", "email": NICK, "phone_country_code": "+49", "phone_national": "15100000000", "country": "Germany", "city": "Berlin", "citizenship": "German", "authorized_countries": "EU",
        "requires_visa_sponsorship": "No", "willing_to_relocate": "No", "notice_period": "1 month", "salary_expectation": "90000", "salary_currency": "EUR", "salary_period": "year", "languages_spoken": "English: Fluent, Polish: Native",
        "years_experience": "12", "current_title": "Delivery Manager", "gender": P.PNTS, "race_ethnicity": P.PNTS, "hispanic_latino": P.PNTS, "veteran_status": "I do not wish to answer", "disability_status": "I do not wish to answer"}


def fill(who, **more):
    for k, v in dict(FULL, **more).items():
        ok, why = P.answer_bank(who, k, v)
        assert ok, (k, why)


print("[1] who is what")
ck(ap.full(HIS) and ap.full(NICK) and ap.full(DEMO) and not ap.full(ALICE) and not ap.full("") and not ap.is_main(NICK), "the owner and the named members have every feature, nobody else")
ck(MB.member("nick@s4biz.io") and MB.test_account("evgeny@s4biz.io") and not MB.test_account("nick@s4biz.io"), "the two he named; only his own test account may be started over")
ck((MB.mailbox(HIS), MB.mailbox(NICK)) == ("boss@example.org", NICK), "each account has its own mailbox")
os.environ["JHW_MEMBERS"] += ",x@elsewhere.test"
ck(MB.mailbox("x@elsewhere.test") == "" and "not a mailbox" in MB.mail_off("x@elsewhere.test"), "an address outside our domain never sends")

print("[2] the questions")
s = P.state(NICK)
ck(s["next"]["key"] == "mail_consent" and NICK in s["next"]["question"] and not s["complete"], "the first question names his own address", s["next"]["question"])
ck(P.state(ALICE)["next"]["key"] == "full_name" and P.state(ALICE)["total"] < s["total"], "a pool user is asked what he was asked before")
ck("send" in s["next"]["question"] and "read" in s["next"]["question"], "...and asks for both: to send and to read")
fill(NICK)
ck(P.state(NICK)["next"]["key"] == "mail_consent" and not P.skip(NICK, "mail_consent"), "still the first one when everything else is answered, and it cannot be skipped")
ck(not P.complete(NICK) and P.state(NICK)["missing_required"] == 2, "a profile that was complete yesterday asks the two new required ones")
st, d = call("POST", "/api/autopilot/start", {"run_id": "r"}, user=NICK)
ck(st == 409 and d.get("detail") == "profile_incomplete", "no search is sent before the profile is complete", d)
ck(not P.answer_bank(NICK, "mail_consent", "yes maybe")[0], "a consent is one of the offered words")
ck("not asked you yet" in MB.mail_off(NICK), "no answer = no mail", MB.mail_off(NICK))
P.answer_bank(NICK, "mail_consent", MB.NO)
ck("you said no" in MB.mail_off(NICK), "No = no mail")
fill(NICK, mail_consent=MB.YES_SEND, jobs_wanted="Project Manager, Delivery Manager", jobs_not_wanted="developer jobs", min_salary="80,000", reject_places="Brazil, Rome", reject_hybrid="Yes",
     whatsapp="+49 151 00000000", website="https://nick.example.org/", reference_links="https://nick.example.org/a.pdf https://nick.example.org/b.pdf")
ck(P.complete(NICK) and MB.mail_off(NICK) == "" and not MB.read_on(NICK), "Yes, send only: he sends, his mailbox is not read")
md = P.render_candidate_md(NICK, NICK)
f, r = usjob.presence(md, "job_focus"), truth.reach(usjob.presence(md, "letter_header"), "", "en")
ck(f.get("wants") == "Project Manager, Delivery Manager" and f.get("does_not_want") == "developer jobs", "candidate.md carries what he looks for, where the scoring reads it", f)
ck(r["line"] == "WhatsApp: +49 151 00000000" and "travel" not in r["line"] and [n for n, _u in dict(r["links"])["Reference letters"]] == ["Reference 1", "Reference 2"], "his number and his links on the papers, not somebody else's sentence", r)

print("[3] his own rules")
R = MB.rules(NICK)
for t, l, x, want in (("Project Manager", "Rome", "", "Place"), ("Project Manager", "Warsaw, Poland", "", ""), ("Project Manager", "Berlin; Rome", "", ""), ("Project Manager", "Berlin (Hybrid)", "", "Hybrid"),
                      ("Project Manager", "Berlin", "Salary: EUR 60,000 - 70,000 per year", "Low pay"), ("Project Manager", "Berlin", "Salary: EUR 85,000 per year", ""), ("Project Manager", "Berlin", "Salary: USD 60,000 per year", ""),
                      ("Consultant", "Berlin", "", ""), ("Jefe de Proyecto IT", "", "", "Posting in Spanish"), ("Kierownik projektu", "", "", "")):
    got = LP.own(R, t, l, x)
    ck(got.startswith(want) if want else got == "", "%s / %s / %s -> %s" % (t, l, x[:24], want or "stays"), got)
ck(LP.own({}, "Consultant", "Rome", "") == "" and MB.rules(HIS) == {} and MB.rules(ALICE) == {}, "no answers, no rule")
ck(MB.wanted(R, "Senior Marketing Project Manager") and not MB.wanted(R, "Product Owner"), "his titles are his field")
seen = []


async def ask(role, msgs):
    seen.append(msgs)
    return '{"score": 8, "why": "fits"}'
v = asyncio.run(Q.qualify("Marketing Project Manager", "Acme", "We run campaigns for shops. " * 90, md, ask=ask, own=R, location="New York, United States"))
sys_ = seen[0][0]["content"]
ck(v["verdict"] == "qualified" and "Delivery Manager" in sys_ and not any(x in sys_ for x in ("CyberGod", "four carriers", "FTTH")), "the models are told HIS field, nothing of the owner's life", v["why"])
seen.clear()
ck(asyncio.run(Q.qualify("Project Manager", "Acme", "x", md, ask=ask, own=R, location="Rome"))["verdict"] == "rejected" and not seen, "his rule is code, no model is asked")

from app import whyno  # noqa: E402
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO items(id, owner, state, title, url, location) VALUES ('w1', ?, 'qualified', 'Consultant', 'https://x.test/1', 'Berlin')", (NICK,))


async def page(url):
    return {"status": "ok", "text": "We look for a consultant for our team. " * 30, "location": "Berlin"}
gone = asyncio.run(whyno.study(NICK, look=page, ask=ask, clean=True))["closed"]
ck(gone == [], "the daily study cleans his list by his rules, not by the owner's", gone)
ck(asyncio.run(Q.qualify("Project Manager", "Acme", "U.S. citizenship is required. Remote. " * 5, md, ask=ask, own=R, location="Austin, TX, United States"))["verdict"] == "qualified", "the owner's way of working for America is not told about him")
with ap._lock, ap._con() as c:
    c.execute("DELETE FROM items WHERE id='w1'")

print("[4] a private browser with the home address and letters: for a member only")
n = 0


def job(who, k, state="qualified"):
    global n
    n += 1
    ap.start(who, [{"url": "https://jobs.lever.co/%s/%d" % (k, n), "role": "Project Manager", "company": k}])
    with ap._lock, ap._con() as c:
        i = c.execute("SELECT id FROM items WHERE owner=? ORDER BY created DESC, rowid DESC LIMIT 1", (who,)).fetchone()["id"]
        c.execute("UPDATE items SET state=?, job_id=?, score=? WHERE id=?", (state, "j-%d" % n, json.dumps({"verdict": "qualified", "qv": Q.QUALIFIER_V, "votes": []}), i))
    return i


a = {who: job(who, k) for who, k in ((HIS, "alpha"), (NICK, "beta"), (ALICE, "gamma"))}
T = {}
for who in (NICK, ALICE):
    sl = pool.acquire(who)["slot"]
    T[who] = (sl, pool.slot_token(sl))
kn, ka = call("GET", "/api/autopilot/worker/kit", token=T[NICK][1])[1], call("GET", "/api/autopilot/worker/kit", token=T[ALICE][1])[1]
ck((kn["home"], kn["mail"], kn["people"]) == (True, True, True) and not (ka["home"] or ka["mail"] or ka["people"]), "the website tells each slot what its user may use")
claim = lambda who: call("POST", "/api/autopilot/worker/claim", {"worker": T[who][0] + ":twin", "note": "letters"}, token=T[who][1])[1]  # noqa: E731
ap.set_route(ALICE, "home")
ck(claim(ALICE)["item"]["route"] == "server", "a pool user never gets the home address, whatever is stored")
ck(call("POST", "/api/autopilot/route", {"mode": "home"}, user=NICK)[0] == 200 and call("POST", "/api/autopilot/route", {"mode": "home"}, user=ALICE)[0] == 403, "the switch is there for him, not for her")
got = claim(NICK)["item"]
with ap._lock, ap._con() as c:
    p1 = a[NICK]
    c.execute("UPDATE items SET location='Rome', state='working', worker=? WHERE id=?", (T[NICK][0] + ":twin", p1))
qv = call("POST", "/api/autopilot/worker/qualify", {"worker": T[NICK][0] + ":twin", "item": p1, "jd_text": "x", "profile": md}, token=T[NICK][1])[1]
ck(qv.get("why", "").startswith("Place: Rome"), "WIRED: the scoring route asks his rules", qv.get("why"))
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET location='Berlin', state='qualified', worker='' WHERE id=?", (p1,))
ck(got["id"] == a[NICK] and got["phase"] == "mail" and got["route"] == "home", "his slot gets his job, letters first, through the home address", (got.get("phase"), got.get("route")))
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO mail_run VALUES (?,?,'first-1',1,'waiting','',0,0,'',0)", (a[HIS], HIS))
    mine = MR.take(c, "twin", [HIS], time.time())
ck(mine.get("id") == a[HIS], "his letters do not wait for a member's")

print("[5] the mail itself")
box = []
asked = []
import requests  # noqa: E402
from google.oauth2 import service_account as SA  # noqa: E402
keep = (SA.Credentials.from_service_account_info, requests.post)
SA.Credentials.from_service_account_info = lambda info, scopes=None, subject="": asked.append((subject, scopes)) or type("C", (), {"token": "t", "refresh": lambda self, r: None})()
requests.post = lambda url, **k: type("R", (), {"status_code": 200, "text": "", "json": lambda self: {"id": "g"}})()
MA._gmail_send(MA._message("s", "b", "x@y.test", [], NICK))
ck(asked == [(NICK, [MB.SEND])], "the key is asked for HIS mailbox, only to send", asked)
SA.Credentials.from_service_account_info, requests.post = keep
MA._gmail_send = lambda raw: box.append(message_from_bytes(raw)) or "gm-%d" % len(box)
MA.documents = lambda o, j: ([("resume_a.pdf", b"%PDF-1" * 400), ("cover_letter_a.pdf", b"%PDF-2" * 300)], {"language": "en", "jd": {"company": "Acme"}})
from app import rebuild  # noqa: E402
rebuild.old_papers = lambda o, j: []
w = T[NICK][0] + ":twin"
body = {"worker": w, "item": a[NICK], "to": ["jobs@beta.test"], "guessed": True, "name": "Nick Example", "phone": "+49 151 00000000"}
st, d = call("POST", "/api/autopilot/worker/email", body, token=T[NICK][1])
ck(st == 200 and d["ok"] and box[-1]["From"] == NICK and box[-1]["To"] == "jobs@beta.test", "the application leaves from his own address", d)
ck(MA._from(box[-1].as_bytes()) == NICK, "Google is asked for the mailbox that stands in From")
who = [{"slot": "HR", "name": "Eva Example", "role": "Head of HR", "addresses": ["eva.example@beta.test"], "source": "https://www.linkedin.com/in/eva"}]
st, d = call("POST", "/api/autopilot/worker/email-people", dict(body, people=who, nobody={}), token=T[NICK][1])
ck(st == 200 and d["sent"] == 1 and box[-1]["From"] == NICK, "the letter to a person too", d)
ck(LI.view(NICK, {"job_id": got["job_id"], "employer": "beta"})["can_search"], "and she is there for LinkedIn")
ck("authuser=" + NICK in call("GET", "/api/autopilot/item/" + a[NICK], user=NICK)[1].__str__(), "the link opens his mailbox")
k = len(box)
ck(call("POST", "/api/autopilot/worker/email", dict(body, worker=T[ALICE][0] + ":twin", item=a[ALICE]), token=T[ALICE][1])[0] == 403, "a pool user's slot may not mail")
ck(call("POST", "/api/autopilot/worker/email", dict(body, item=a[HIS]), token=T[NICK][1])[0] == 409, "his slot may not touch the owner's job")
ck(not MA.send(dict(ap.item_owner(a[ALICE])), ["jobs@gamma.test"], True, name="Alice")["ok"] and len(box) == k, "and nothing leaves for her on any other road")
call("POST", "/api/autopilot/worker/mail-done", {"worker": w, "item": a[NICK], "state": "emailed"}, token=T[NICK][1])
b2, h2 = job(NICK, "delta"), job(HIS, "epsilon")
for i, to in ((b2, "x@delta.test"), (h2, "x@epsilon.test")):
    with ap._lock, ap._con() as c:
        it = dict(c.execute("SELECT * FROM items WHERE id=?", (i,)).fetchone())
        MA._table(c)
        c.execute("INSERT INTO mail_people VALUES (?,?,?,?,?,?,0,?,?,'waiting','','',?)", (i, "HR", "Eva Example", "HR", "", json.dumps(["eva.example@beta.test"]), "eva.example@beta.test", time.time(), json.dumps({"name": "N", "phone": ""})))
    it["ok"] = MA._one(it, "HR")
    ck(it["ok"] is (i == h2), "the same person: not twice from him, but the owner is another human" if i == b2 else "the owner may write to her, he never did")
ck(box[-1]["From"] == "boss@example.org", "the owner's mail still leaves from the owner's mailbox")
old = MA.DAY_MAX
with ap._lock, ap._con() as c:
    MA.DAY_MAX = 2
    ck(not MA._room(c, time.time(), owner=NICK) and MA._room(c, time.time()), "Google's limit is counted per mailbox")
    MA.DAY_MAX = old
ck(NICK not in MA.log_text() and "beta" in call("GET", "/api/autopilot/logs/alt_email", user=NICK)[1].__str__() + ap.read_user_log(NICK, "alt_email").decode() and "epsilon" not in ap.read_user_log(NICK, "alt_email").decode(), "his mail log holds his mails only")
ck(call("GET", "/api/autopilot/logs/alt_email", user=ALICE)[0] == 404 and call("GET", "/api/autopilot/logs/people", user=NICK)[0] == 404, "no other log is opened by this")

print("[6] a mail that came back, and answers")
back = {"id": "b1", "from": "mailer-daemon@googlemail.com", "subject": "Delivery Status Notification (Failure)", "body": "eva.example@beta.test address couldn't be found"}
ck(MA.bounce(dict(back, box=NICK)) == a[NICK], "in his mailbox: it is about his letter")
ck(MA.bounce(dict(back, box="boss@example.org")) == h2, "in the owner's mailbox: about the owner's")
rows = [{"job_id": "1", "email": HIS}, {"job_id": "2", "email": NICK}, {"job_id": "3", "email": ALICE}]
ids = lambda b, sh=("boss@example.org",): [r["job_id"] for r in MB.rows_for(b, rows, list(sh))]  # noqa: E731
ck(ids("boss@example.org") == ["1", "3"] and ids(NICK) == [], "an answer is never put on another person's job; without his yes his mailbox decides nothing")
P.answer_bank(NICK, "mail_consent", MB.YES_READ)
ck(ids(NICK) == ["2"] and MB.read_boxes() == [NICK], "with his yes: his jobs only")
GR.configured = lambda: True
tags = []
GR.fetch_recent = lambda days=None, fetch=None, box="": (tags.append(box) or [{"id": "m-" + box, "subject": "private", "from": "mum@home.test", "ts": time.time()}], "ok")
GR.BOXES = ["boss@example.org"]
got = MW.run_once(rows=[], tell=lambda *x: None)
ck(tags == ["boss@example.org", NICK] and tracker.mail_seen("m-boss@example.org") and not tracker.mail_seen("m-" + NICK), "a private mail of his is neither stored nor shown", got)

general = {"id": "b2", "from": "mailer-daemon@googlemail.com", "subject": "Delivery Status Notification (Failure)", "body": "jobs@beta.test address couldn't be found"}
ck(MA.bounce(dict(general, box="boss@example.org")) == "" and MA.bounce(dict(general, box=NICK)) == a[NICK], "the general mail the same way")
with ap._lock, ap._con() as c:
    for k in range(9):
        c.execute("INSERT INTO items(id, owner) VALUES (?,?)", ("bk%d" % k, NICK))
        c.execute("INSERT INTO mail_people(item, slot, idx, ts, state) VALUES (?,'HR',2,?,'bounced')", ("bk%d" % k, time.time()))
    ck(MA.guess_brake(c, time.time(), NICK) and not MA.guess_brake(c, time.time()), "his addresses that come back stop his guessing, not the owner's")
    c.execute("DELETE FROM mail_people WHERE item LIKE 'bk%'")
    c.execute("DELETE FROM items WHERE id LIKE 'bk%'")

print("[7] Google says no")
err = lambda t: (lambda b, s: (_ for _ in ()).throw(RuntimeError(t)) if b == NICK else None)  # noqa: E731
r = {x["owner"]: x for x in MB.check(refresh=err("invalid_grant: Invalid email or User ID"))}
ck(r["main"]["send"] and r[DEMO]["send"] and not r[NICK]["send"] and "alias" in r[NICK]["why"], "an alias is named, with what to do", r[NICK]["why"])
ck("alias" in MB.mail_off(NICK) and MB.mail_off(HIS) == "", "his letters wait, the forms go on, the owner is not touched")
with ap._lock, ap._con() as c:
    c.execute("INSERT OR REPLACE INTO mail_run VALUES (?,?,'his-1',1,'waiting','',0,0,'',0)", (b2, NICK))
    ck(MR.due(c, [NICK], time.time()) == 0 and MR.take(c, w, [NICK], time.time(), his=True) == {}, "a refused mailbox holds no queue")
MB.note(NICK, True)
ck("Domain-wide" in MB.why_refused("unauthorized_client: Client is unauthorized"), "a missing right is named")
ck(MA._deliver(b"x", lambda raw: (_ for _ in ()).throw(MA.NotSent("no")))[1] == "failed" and MA._deliver(b"x", lambda raw: (_ for _ in ()).throw(TimeoutError()))[1] == "unknown", "refused before sending = not sent, a timeout = unknown")
ck(call("GET", "/api/admin/mailboxes", user=NICK)[0] == 403 and call("GET", "/api/autopilot/worker/mailboxes", token=T[NICK][1])[0] == 403, "the check is for the administrator")

print("[8] start over")
fill(DEMO, mail_consent=MB.YES_SEND, jobs_wanted="CTO")
portfolio.save(DEMO, [{"title": "P", "summary": "s"}])
job(DEMO, "zeta")
sl = pool.acquire(DEMO)["slot"]
ck(call("GET", "/api/profile", user=DEMO)[1]["can_restart"] and not call("GET", "/api/profile", user=NICK)[1]["can_restart"], "the button is on the test account only")
ck(call("POST", "/api/profile/start-over", {}, user=NICK)[0] == 403 and P.complete(NICK), "nobody else can lose a profile by it")
st, d = call("POST", "/api/profile/start-over", {}, user=DEMO)
with ap._lock, ap._con() as c:
    left = c.execute("SELECT COUNT(*) FROM campaigns WHERE owner=? AND state='active'", (DEMO,)).fetchone()[0]
ck(st == 200 and d["answered"] == 0 and d["next"]["key"] == "mail_consent" and left == 0 and portfolio.load(DEMO) == [] and pool.slot_of(DEMO) == "", "question 1 again, the search paused, the browser given back", (st, d.get("answered"), left))
ck(MB.mail_off(DEMO) != "" and not MB.start_over(HIS)["ok"], "no mail after it; the owner's profile is a file and stays")

print("[9] the slot")
import autopilot_worker as W  # noqa: E402
W.SLOT, W.SLOT_HOME_PROXY, W.HOME_PROXY = "slot1", "http://bridge:1055", ""
sent = []
W.report = lambda *x, **k: sent.append(k.get("line"))
W._pressed_submit = lambda i: True
W.member(dict(owner=ALICE, home=False, mail=False))
ck(W.HOME_PROXY == "" and W.by_email({"id": "x"}, "failed", "why", "")[0] == "failed" and not sent and not W.route_home(True), "a pool user: no home address, no letters")
W.member(dict(owner=NICK, home=True, mail=True))
W._ROUTE["mode"] = "auto"
W.by_email({"id": "x"}, "failed", "why", "")
ck(W.HOME_PROXY and W.route_home(True) and not W.route_home(False) and sent, "a member: the home address when a site refuses the server, and letters", sent)
W.member({"owner": "", "home": True, "mail": True})
ck(W.HOME_PROXY == "" and not W._MAY["mail"], "between two users nothing stays switched on")
env = {"AUTOPILOT_TOKEN": M, "AGENT_PROXY_TOKEN": "p" * 40, "JHW_HOME_PROXY": "http://jhw-tailscale:1055", "TS_AUTHKEY": "ts-secret"}
e = PA.slot_env(env, "slot1")
ck("JHW_SLOT_HOME_PROXY=http://jhw-tailscale:1055" in e and "ts-secret" not in e and "JHW_SLOT_HOME_PROXY" not in PA.slot_env({k: v for k, v in env.items() if k != "JHW_HOME_PROXY"}, "slot1"), "the slot knows the bridge's address, never its key")
PA.ROOT = os.path.join(TMP, "ap")
acts, runs = [], []


def run(cmd, timeout=0):
    runs.append(cmd)
    return (0, "true") if cmd[:2] == ["docker", "inspect"] else (0, "")
os.makedirs(os.path.join(PA.ROOT, "templates"))
want = {"slot1": {"state": "active", "lease": "L"}}
PA.prepare("slot1", "L", {k: v for k, v in env.items() if k != "JHW_HOME_PROXY"})
one, two = PA.reconcile(want, env, run), PA.reconcile(want, env, run)
ck(one == [("start", "slot1", True)] and two == [], "a running slot learns a new release's settings once, then it is left alone", (one, two))
ck(os.path.isdir(os.path.join(PA.ROOT, "slots", "slot1", "out", "route")), "the folder of the route switch exists before the browser starts")
import yaml  # noqa: E402
sv = yaml.safe_load(open(os.path.join(ROOT, "agent", "docker-compose.autopilot.yml"), encoding="utf-8"))["services"]
ck(all("./slots/slot%d/out/route:/agent/out/route:ro" % i in sv["jhw-slot%d-browser" % i]["volumes"] for i in (1, 2)), "each slot's browser reads its own switch")

print("[10] the page")
s = ap.status(NICK)
ck(s["full"] and not s["main"] and s["mailbox"]["box"] == NICK and "home" in s and "mail_run" in s and not ap.status(ALICE)["full"] and "home" not in ap.status(ALICE), "his page has the features, hers has not")
pool.request_restart("slot9:all", "x")
ck(call("POST", "/api/autopilot/restart", {"what": "tailscale"}, user=NICK)[0] == 409 and call("POST", "/api/autopilot/restart", {"what": "browser"}, user=NICK)[1].get("what") == T[NICK][0] + ":browser"
   and call("POST", "/api/autopilot/restart", {"what": "browser"}, user=ALICE)[0] == 403, "he restarts his own browser, not the bridge and not anybody else's")
import learned_sync  # noqa: E402
import io  # noqa: E402
said = []


class Ans(io.BytesIO):
    pass


learned_sync.mailboxes(said.append, lambda req, timeout=0: Ans(json.dumps({"boxes": [{"box": NICK, "send": False, "why": "send: alias"}]}).encode()))
ck(len(said) == 1 and "CANNOT SEND" in said[0], "python ship.py says which mailbox works", said)
ck(open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read().count(".mailboxes(say=say)") == 2, "WIRED into both roads of the release")

print("\n%s" % ("OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), "; ".join(FAILS))))
sys.exit(1 if FAILS else 0)
