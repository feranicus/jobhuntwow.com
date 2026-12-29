"""CONNECT MY EMAIL (2026-12-29, his order: every person connects their own Gmail or Outlook, and somebody with Proton presses Send themselves). Through the real routes; Google and Microsoft are played by a
function that answers what their documents say. No network, no mail, invented people."""
import asyncio
import base64
import json
import os
import sys
import tempfile
import time
import urllib.parse
from email import message_from_bytes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "backend"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "agent", "flows"), ROOT]
TMP = tempfile.mkdtemp(prefix="jhw_mc_")
HIS, NICK, ALICE, BOB, CARA = "owner@example.org", "nick@example.org", "alice@proton.example", "bob@example.net", "cara@example.net"
os.environ.update({"JHW_TEST": "1", "DATA_DIR": TMP, "AUTOPILOT_DB": os.path.join(TMP, "a.sqlite"), "JHW_TRACKER_DB": os.path.join(TMP, "t.sqlite"), "PROFILES_DB": os.path.join(TMP, "p.sqlite"), "ALERTS_ENABLED": "0", "ALERT_DELIVERY": "0",
                   "SESSION_SECRET": "test-secret-not-used-in-prod", "AUTOPILOT_TOKEN": "m" * 40, "AUTOPILOT_USERS": HIS, "AUTOPILOT_POOL": "1", "AUTOPILOT_SLOTS": "2", "JHW_OUT": TMP, "JHW_MEMBERS": NICK, "GMAIL_SENDER": "boss@example.org",
                   "AUTOPILOT_EMAIL_FROM": "", "GMAIL_SA_B64": "e30=", "JHW_MAIL_READ": "0", "JHW_EGRESS_LOOKUP": "0", "AUTOPILOT_EMAIL_APPLY": "1", "JHW_VAULT_KEY": base64.b64encode(b"k" * 32).decode(),
                   "JHW_VAULT_DB": os.path.join(TMP, "v.sqlite"), "EVENTS_LOG": os.path.join(TMP, "e.jsonl")})
for k_ in ("GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET", "MS_OAUTH_CLIENT_ID", "MS_OAUTH_CLIENT_SECRET", "JHW_CANONICAL_HOST"):
    os.environ.pop(k_, None)
FAILS = []


def ck(c, m, d=""):
    print("  %s  %s%s" % ("ok  " if c else "FAIL", m, ("   " + str(d)[:500]) if d != "" and not c else ""), flush=True)
    if not c:
        FAILS.append(m)


from app import auth, autopilot as ap, electronic_chat as EC, mailapply as MA, mailconnect as MC, mailrun as MR, members as MB, pool, users  # noqa: E402
from app.main import app  # noqa: E402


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
    raw, out, sent = json.dumps(body).encode() if body is not None else b"", {"status": 0, "body": b"", "h": {}}, [False]

    async def receive():
        if sent[0]:
            await asyncio.sleep(3600)
        sent[0] = True
        return {"type": "http.request", "body": raw, "more_body": False}

    async def send(m):
        out["status"] = m.get("status", out["status"])
        out["h"].update({k.decode().lower(): v.decode() for k, v in m.get("headers") or []})
        out["body"] += m.get("body", b"")
    p, _, qs = path.partition("?")
    asyncio.new_event_loop().run_until_complete(app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https", "path": p, "raw_path": p.encode(), "query_string": qs.encode(),
                                                     "headers": h, "client": ("203.0.113.9", 1), "server": ("jobhw.org", 443)}, receive, send))
    try:
        d = json.loads(out["body"] or b"{}")
    except ValueError:
        d = {}
    return out["status"], d, out["h"]


jwt = lambda c: "x." + base64.urlsafe_b64encode(json.dumps(c).encode()).decode().rstrip("=") + ".y"  # noqa: E731
seen, world = [], {"address": BOB, "scope": "openid email https://www.googleapis.com/auth/gmail.send", "verified": True, "refresh": "ok", "send": 200}


def post(url, data=None, headers=None, body=None):
    """Google (developers.google.com/identity/protocols/oauth2/web-server) and Microsoft (learn.microsoft.com, user: sendMail), as their documents describe the answers."""
    seen.append((url, data, headers, body))
    ms = "microsoft" in url
    if url.endswith("/token"):
        if data["grant_type"] == "authorization_code":
            return 200, {"access_token": "at", "refresh_token": "REFRESH-SECRET-1", "scope": world["scope"], "id_token": jwt({"aud": data["client_id"], "email": world["address"], "email_verified": world["verified"]})}, {}
        if world["refresh"] != "ok":
            return 400, {"error": world["refresh"]}, {}
        return 200, dict({"access_token": "at"}, **({"refresh_token": "REFRESH-SECRET-2"} if ms else {})), {}
    if "revoke" in url:
        return 200, {}, {}
    if world["send"] != 200:
        return world["send"], {"error": "no"}, {}
    return (202, {}, {"request-id": "r-1"}) if "graph" in url else (200, {"id": "g-1"}, {})


MC._post = post
GSA = []
MA._gmail_send = lambda raw: GSA.append(raw) or "workspace-1"          # the company's own road: whoever lands here sends as somebody of s4biz


def job(i, owner, state="qualified"):
    good = json.dumps({"verdict": "qualified", "yes": 3, "votes": [{"model": m, "verdict": "qualified", "why": "fits"} for m in "abc"]})
    with ap._lock, ap._con() as c:
        c.execute("INSERT OR IGNORE INTO campaigns(id, owner, state, params) VALUES (?, ?, 'active', '{}')", ("c-" + owner, owner))
        c.execute("INSERT INTO items(id, campaign, owner, url, url_key, title, company, location, state, stage, why, score, job_id, worker, handoff, updated, created) VALUES (?, ?, ?, ?, ?, 'Program Manager', 'Acme', 'Berlin', ?, '', '', ?, ?, '', 0, 1, 1)",
                  (i, "c-" + owner, owner, "https://x.test/" + i, i, state, good, "j-" + i))
    return ap.item_owner(i)


MA.documents = lambda owner, job_id: ([("resume_a.pdf", b"%PDF-1"), ("cover_letter_a.pdf", b"%PDF-2")], {"jd": {"company": "Acme"}, "language": "en"})
PPL = [{"slot": "HR", "name": "Ina Sample", "role": "Head of People", "source": "", "addresses": ["ina.sample@acme.test"]}]


def connect(user, provider="google"):
    st, d, _h = call("POST", "/api/mail/connect/" + provider, {}, user=user)
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(d.get("url", "")).query))
    return q, d


print("[1] before anything is connected")
st, d, _h = call("GET", "/api/mail")
ck(st == 401 and call("GET", "/api/mail/callback/google?state=x&code=y")[0] == 401 and call("POST", "/api/mail/i-sent-it", {"item": "a", "to": "b"})[0] == 401, "a stranger gets nothing", st)
ck(MB.route(BOB) == "" and MB.mailbox(BOB) == "" and "not connected your email" in MB.mail_off(BOB) and not ap.letters(BOB), "a user without a mailbox sends nothing, and never from the main one")
ck(MB.mailbox("stranger@example.org") == "" and MB.route("stranger@example.org") == "", "an address that only looks like the company's has no mailbox")
ck(not MA.send(job("b0", BOB), ["jobs@acme.test"], True, name="Bob")["ok"] and not GSA, "also when the worker asks")
ck("not switched on" in connect(BOB)[1]["why"], "without a client id the button says so", connect(BOB)[1])
os.environ.update(GOOGLE_OAUTH_CLIENT_ID="gid", GOOGLE_OAUTH_CLIENT_SECRET="gsecret-gsecret-1", MS_OAUTH_CLIENT_ID="mid", MS_OAUTH_CLIENT_SECRET="msecret-msecret-1")

print("[2] Gmail")
q, d = connect(BOB)
ck(d["url"].startswith("https://accounts.google.com/") and q["redirect_uri"] == "https://jobhw.org/api/mail/callback/google" and q["access_type"] == "offline" and q["code_challenge_method"] == "S256" and "gsecret" not in d["url"], "Google's own page asks", q)
ck(q["scope"].split() == ["openid", "email", "https://www.googleapis.com/auth/gmail.send"], "for sending only, never for reading")
st, _d, h = call("GET", "/api/mail/callback/google?state=%s&code=c" % q["state"], user=CARA)
ck(st == 303 and "mail=ok" not in h["location"] and not MC.of(CARA) and not MC.of(BOB), "Google's answer to Bob counts for nobody else", h.get("location"))
ck("mail=ok" not in call("GET", "/api/mail/callback/google?state=%s&code=c" % q["state"], user=BOB)[2]["location"], "and an answer that was used counts no more")
q, d = connect(BOB)
world["scope"] = "openid email"
ck("not+ticked" in call("GET", "/api/mail/callback/google?state=%s&code=c" % q["state"], user=BOB)[2]["location"] and not MC.of(BOB), "the box was not ticked: said, not connected")
world.update(scope="openid email https://www.googleapis.com/auth/gmail.send", verified=False)
q, d = connect(BOB)
ck("mail=ok" not in call("GET", "/api/mail/callback/google?state=%s&code=c" % q["state"], user=BOB)[2]["location"], "an address Google has not verified is no mailbox")
world["verified"] = True
q, d = connect(BOB)
MC._run("UPDATE asked SET ts=?", time.time() - 700)
ck("mail=ok" not in call("GET", "/api/mail/callback/google?state=%s&code=c" % q["state"], user=BOB)[2]["location"], "ten minutes, then the question is over")
q, d = connect(BOB)
st, _d, h = call("GET", "/api/mail/callback/google?state=%s&code=c" % q["state"], user=BOB)
ck(h["location"] == "/connections?mail=ok" and MC.of(BOB)["address"] == BOB and MB.mail_off(BOB) == "" and ap.letters(BOB) and not ap.full(BOB), "connected: letters yes, the home address and LinkedIn of members no", h)
raw_db = open(os.path.join(TMP, "mailboxes.sqlite"), "rb").read()
ck(b"REFRESH-SECRET" not in raw_db and "REFRESH" not in json.dumps(call("GET", "/api/mail", user=BOB)[1]), "the permission is encrypted, and no page shows it")
q, d = connect(CARA)
ck("another+account" in call("GET", "/api/mail/callback/google?state=%s&code=c" % q["state"], user=CARA)[2]["location"], "one mailbox, one account")
seen.clear()
r = MA.send(job("b1", BOB), ["jobs@acme.test", "info@acme.test"], True, name="Bob Example")
m = message_from_bytes(base64.urlsafe_b64decode(json.loads(seen[-1][3])["raw"]))
ck(r["ok"] and not r["yours"] and m["From"] == BOB and m["To"] == "jobs@acme.test, info@acme.test" and len([p for p in m.walk() if p.get_filename()]) == 2 and not GSA, "the letter leaves from Bob's mailbox with both papers", r)
ck(MA.send_people(ap.item_owner("b1"), PPL, {}, name="Bob Example")["sent"] == 1, "and the one to the person")
seen.clear()
ck(call("POST", "/api/mail/test", {}, user=BOB)[1].get("ok") and message_from_bytes(base64.urlsafe_b64decode(json.loads(seen[-1][3])["raw"]))["To"] == BOB, "the test mail goes to himself")
try:
    MC.send(BOB, MA._message("s", "b", "x@acme.test", [], "boss@example.org"))
    ck(False, "a mail that names another sender does not leave")
except MA.NotSent:
    ck(True, "a mail that names another sender does not leave")

print("[3] limits")
with ap._lock, ap._con() as c:
    ck(MA._room(c, time.time(), 5, BOB) and MA._of(HIS).count(BOB) == 1, "his mails are counted alone, not with the main account's")
    keep, MC.DAY_MAX = MC.DAY_MAX, 4
    ck(not MA._room(c, time.time(), 5, BOB) and MA._room(c, time.time(), 5, HIS), "a private mailbox has its own small limit")
    MC.DAY_MAX = keep
    from app import people_search as PS
    PS.off = lambda *a, **k: ""
    ck(MR.waits(c, time.time(), owner=BOB) == "", "today there is room")
    for i in range(MC.JOBS_DAY):
        c.execute("INSERT INTO mail_run VALUES (?,?,'first-x',1,'done','slot1',0,1,'sent',?)", ("z%d" % i, BOB, time.time()))
    ck("goes on by itself tomorrow" in MR.waits(c, time.time(), owner=BOB) and MR.waits(c, time.time(), owner=HIS) == "" and MR.waits(c, time.time(), owner=CARA) != "", "ten jobs a day for a connected user, the owner is not held back")
    c.execute("DELETE FROM mail_run WHERE item LIKE 'z%'")
    ck(MR.first(c, [dict(ap.item_owner("b0"))], time.time()) == 1, "a connected user's tailored job gets its letters before the form")
    ck(MR.take(c, "slot1:twin", [BOB], time.time()).get("phase") == "mail", "and the worker of that user is handed the job")

print("[4] the permission ends")
world["refresh"] = "temporarily_unavailable"
r = MA.send(job("b2", BOB), ["jobs@acme.test"], True, name="Bob")
ck(not r["ok"] and MC.of(BOB)["state"] == "on", "a bad minute at Google ends nothing", r)
world["refresh"] = "invalid_grant"
r = MA.send(ap.item_owner("b2"), ["jobs@acme.test"], True, name="Bob")
ck(not r["ok"] and MC.of(BOB)["state"] == "ended" and "Connect again" in MB.mail_off(BOB), "taken back: nothing is sent any more, and he can read why", (r, MC.of(BOB)))
ck(sum("connection ended" in str(x) for x in EC.chat_history(BOB, 0, 40)) == 1, "said to him once in the chat")
world["refresh"] = "ok"
seen.clear()
q, d = connect(BOB)
call("GET", "/api/mail/callback/google?state=%s&code=c" % q["state"], user=BOB)
ck(MA.send(ap.item_owner("b2"), ["jobs@acme.test"], True, name="Bob")["ok"], "connected again: the letter that did not leave goes out")
call("POST", "/api/mail/disconnect", {}, user=BOB)
ck(any("revoke" in x[0] and x[1]["token"] == "REFRESH-SECRET-1" for x in seen) and not MC.of(BOB) and not ap.letters(BOB), "disconnect: deleted here and taken back at Google")

print("[5] Outlook")
world.update(address=CARA, scope="openid email profile https://graph.microsoft.com/Mail.Send")
q, d = connect(CARA, "microsoft")
ck(d["url"].startswith("https://login.microsoftonline.com/common/") and "offline_access" in q["scope"] and "Mail.Read" not in q["scope"], "Microsoft's own page asks, for sending only")
call("GET", "/api/mail/callback/microsoft?state=%s&code=c" % q["state"], user=CARA)
seen.clear()
r = MA.send(job("k1", CARA), ["jobs@acme.test"], True, name="Cara")
ck(r["ok"] and r["id"] == "ms-r-1" and seen[-1][0].startswith("https://graph.microsoft.com/") and message_from_bytes(base64.b64decode(seen[-1][3]))["From"] == CARA, "the finished mail, as Microsoft wants it", r)
ck(MC._open(MC._run("SELECT * FROM boxes WHERE owner=?", CARA)[0]) == "REFRESH-SECRET-2", "Microsoft's new key replaces the old one")
world["send"] = 403
ck(not MA.send(job("k2", CARA), ["jobs@acme.test"], True, name="Cara")["ok"] and MC.of(CARA)["state"] == "ended", "a refusal is a refusal")
world["send"] = 200

print("[6] I send it myself")
n = len(seen)
ck(call("POST", "/api/mail/connect/self", {}, user=ALICE)[1].get("ok") and MB.route(ALICE) == "self", "Proton: no permission is needed")
r = MA.send(job("a1", ALICE), ["jobs@acme.test", "info@acme.test"], True, name="Alice")
MA.send_people(ap.item_owner("a1"), PPL, {}, name="Alice Example")
with ap._lock, ap._con() as c:
    s, le = MA.status_of(c, "a1"), MA.letters_of(c, "a1")
ck(r["ok"] and r["yours"] and len(seen) == n and not GSA, "nothing leaves", r)
ck({x["state"] for x in s["mails"]} == {"yours"} and s["sent"] == 0 and len(le) == 2 and all(x["subject"] and x["body"] and x["link"] == "" for x in le), "every letter stands ready with its text, and nothing is called sent", s)
ck("wait for your Send" in MA.send(ap.item_owner("a1"), ["jobs@acme.test"], True, name="Alice")["why"], "a second run writes nothing twice")
ck(call("POST", "/api/mail/i-sent-it", {"item": "a1", "to": "ina.sample@acme.test"}, user=BOB)[0] == 404, "nobody ticks another person's letter")
ck(call("POST", "/api/mail/i-sent-it", {"item": "a1", "to": "ina.sample@acme.test"}, user=ALICE)[0] == 200, "she sent it")
with ap._lock, ap._con() as c:
    s = {x["to"]: x["state"] for x in MA.status_of(c, "a1")["mails"]}
ck(s["ina.sample@acme.test"] == "sent" and s["jobs@acme.test"] == "yours", "only that one is sent", s)

print("[7] who may not become somebody else")
MC._run("INSERT OR REPLACE INTO boxes VALUES (?,?,?,NULL,'on','',1)", BOB, "self", "boss@example.org")      # the worst case: a wrong address in the table
MA.send(job("b3", BOB), ["jobs@acme.test"], True, name="Bob")
ck(not GSA, "the road is the account's: a foreign address in the From line never opens the company's mailbox")
MC._run("DELETE FROM boxes WHERE owner=?", BOB)
try:
    MA.leave(BOB, MA._message("s", "b", "x@acme.test", [], "boss@example.org"))
    ck(False, "an account without a mailbox can not use it either")
except MA.NotSent:
    ck(not GSA, "an account without a mailbox can not use it either")
MA.leave(HIS, MA._message("s", "b", "x@acme.test", [], "boss@example.org"))
ck(len(GSA) == 1 and call("POST", "/api/mail/connect/google", {}, user=HIS)[0] == 400, "the main account goes on as before")
ck(MB.route(NICK) == "workspace" and MB.mailbox(NICK) == NICK, "a member of the company too")
os.environ["JHW_VAULT_KEY"] = ""
ck(not connect(BOB)[1]["ok"], "no key for the vault: nothing is asked and nothing is stored")

print("[8] the worker")
import autopilot_worker as w  # noqa: E402
ck(w.letters_news({"title": "PM", "company": "Acme", "state": "qualified"}, "ready", "The letters are written.", [{"state": "yours", "to": "jobs@acme.test"}]).startswith("READY, YOU PRESS SEND: PM - Acme\n- jobs@acme.test"), "the message says who has to press Send")
import known as KN  # noqa: E402
KN.load = lambda p="": ({"full_name": "Alice Example", "phone": ""}, [])
w.to_people, w.report = (lambda *a, **k: 0), (lambda *a, **k: None)
door = lambda p, b, **k: {"ok": True, "yours": True, "to": b["to"], "id": "you-1"}  # noqa: E731
fnd = lambda *a: {"to": ["jobs@acme.test"], "guessed": True, "domain": "acme.test"}  # noqa: E731
it = {"id": "a9", "company": "Acme", "title": "PM", "url": "https://x.test"}
ck(w.by_email(it, "nothing", "", "jd", find=fnd, post=door)[0] == "ready", "letters before the form: ready")
ck(w.by_email(it, "stuck", "Stuck", "jd", find=fnd, post=door)[0] == "stuck", "after a form: the form's own result stays")

print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
