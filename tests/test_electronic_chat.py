"""ELECTRONIC IN THE SITE (2026-12-14, his order): users without Telegram talk to Electronic in a floating
chat - its questions, their answers, feedback on every job. Proven by behaviour: who sees which question,
which worker may post for which item, and that a web answer reaches the SAME ask file the engine waits on."""
import asyncio
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.join(ROOT, "agent"))
sys.path.insert(0, os.path.join(ROOT, "agent", "flows"))
_TMP = tempfile.mkdtemp()
HIS = "feranicus@gmail.com"
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "autopilot.sqlite"),
                   "JHW_TRACKER_DB": os.path.join(_TMP, "tracker.sqlite"), "ALERTS_ENABLED": "0",
                   "SESSION_SECRET": "test-secret-not-used-in-prod", "AUTOPILOT_TOKEN": "m" * 40,
                   "AGENT_PROXY_TOKEN": "p" * 40, "AUTOPILOT_USERS": HIS, "AUTOPILOT_POOL": "1",
                   "AUTOPILOT_SLOTS": "2", "JHW_INTENTS": "0", "JHW_JEVSTEP": "0", "JHW_EGRESS_LOOKUP": "0"})

FAILS = []


def ck(cond, label, detail=""):
    print("  %s  %s%s" % ("ok  " if cond else "FAIL", label, ("   " + str(detail)[:200]) if detail != "" else ""), flush=True)
    if not cond:
        FAILS.append(label)


from app import autopilot as ap, pool, electronic_chat as ec  # noqa: E402
from app.main import app  # noqa: E402
from app import auth, users  # noqa: E402
import web_ask  # noqa: E402

sys.path.insert(0, ROOT)
from authz_audit import iter_api_routes as _routes  # noqa: E402  the ONE route walker (FastAPI nests included routers)
print("\n[0] the router is mounted by main.py itself (not only by this test)")
_main_src = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
_wired = bool(re.search(r"^app\.include_router\(\s*(?:electronic_chat_router|(?:_?ec|electronic_chat)\.router)\s*\)", _main_src, re.M)) \
    and any(r.path.startswith("/api/electronic-chat/") for r in _routes(app))
ck(_wired, "main.py includes electronic_chat.router and the routes are live")
if not any(r.path.startswith("/api/electronic-chat/") for r in _routes(app)):
    app.include_router(ec.router)        # so the behaviour below still runs and reports


def call(method, path, body=None, cookie=None, token=None):
    hdrs = [(b"host", b"jobhw.org"), (b"content-type", b"application/json")]
    if cookie:
        hdrs.append((b"cookie", cookie.encode()))
    if token:
        hdrs.append((b"authorization", ("Bearer " + token).encode()))
    raw = json.dumps(body).encode() if body is not None else b""
    path, _, qs = path.partition("?")
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https",
             "path": path, "raw_path": path.encode(), "query_string": qs.encode(), "headers": hdrs,
             "client": ("203.0.113.9", 1), "server": ("jobhw.org", 443)}
    out = {"status": None, "body": b""}
    sent = [False]

    async def receive():
        if sent[0]:
            await asyncio.sleep(3600)
        sent[0] = True
        return {"type": "http.request", "body": raw, "more_body": False}

    async def send(m):
        if m["type"] == "http.response.start":
            out["status"] = m["status"]
        elif m["type"] == "http.response.body":
            out["body"] += m.get("body", b"")
    asyncio.new_event_loop().run_until_complete(app(scope, receive, send))
    return out


def session(email):
    try:
        users.create_user(email, "Correct-Horse-9!")
    except Exception:
        pass
    return "%s=%s" % (auth.SESSION_COOKIE, auth.make_session(email))


def J(r):
    try:
        return json.loads(r["body"] or b"{}")
    except ValueError:
        return {}


A, B = "alice@example.org", "bob@example.org"
M = "m" * 40
T1, T2 = pool.slot_token("slot1"), pool.slot_token("slot2")
for who in (A, B):
    ap.start(who, [{"url": "https://jobs.lever.co/%s/1" % who.split("@")[0], "role": "PM", "company": "Co"}])
ap.start(HIS, [{"url": "https://jobs.lever.co/his/1", "role": "Principal", "company": "Acme"}])
ck(pool.acquire(A)["slot"] == "slot1" and pool.acquire(B)["slot"] == "slot2", "fixture: A holds slot1, B holds slot2")
ia = J(call("POST", "/api/autopilot/worker/claim", {"worker": "slot1:twin"}, token=T1)).get("item") or {}
ib = J(call("POST", "/api/autopilot/worker/claim", {"worker": "slot2:twin"}, token=T2)).get("item") or {}
ih = J(call("POST", "/api/autopilot/worker/claim", {"worker": "twin"}, token=M)).get("item") or {}
ck(ia.get("owner") == A and ib.get("owner") == B and ih.get("owner") == HIS, "fixture: each worker holds its own item")
CA, CB = session(A), session(B)

print("\n[1] nothing here is public")
for m, p, b in (("GET", "/api/electronic-chat/questions", None), ("GET", "/api/electronic-chat/jobs", None),
                ("POST", "/api/electronic-chat/questions/x/answer", {"answer": "y"}),
                ("POST", "/api/electronic-chat/worker/ask", {"item": "x", "key": "k", "question": "q"}),
                ("GET", "/api/electronic-chat/worker/answers?item=x", None)):
    ck(call(m, p, b)["status"] == 401, "anonymous %s %s -> 401" % (m, p))

print("\n[2] a worker posts only for items it may touch (slot tokens: their leaseholder's only)")
ck(call("POST", "/api/electronic-chat/worker/ask", {"item": ib["id"], "key": "k1", "question": "Bob's question"}, token=T1)["status"] == 409,
   "slot1 cannot post a question on B's item")
ck(call("POST", "/api/electronic-chat/worker/ask", {"item": ih["id"], "key": "k1", "question": "his question"}, token=T1)["status"] == 409,
   "slot1 cannot post a question on HIS item")
ck(call("GET", "/api/electronic-chat/worker/answers?item=" + ib["id"], token=T1)["status"] == 409,
   "slot1 cannot read the answers to B's questions")
r = call("POST", "/api/electronic-chat/worker/ask", {"item": ia["id"], "key": "k1", "question": "Notice period?",
                                                      "options": ["1 month", "3 months"], "job": "PM at Co"}, token=T1)
ck(r["status"] == 200 and J(r).get("state") == "open", "slot1 posts on its leaseholder's item", r)
ck(J(call("POST", "/api/electronic-chat/worker/ask", {"item": ia["id"], "key": "k1", "question": "Notice period?"}, token=T1)).get("id") == J(r).get("id"),
   "posting the same question again is idempotent (one row per item+key)")

print("\n[3] the user sees only HIS open questions, and only he can answer them")
qa = J(call("GET", "/api/electronic-chat/questions", cookie=CA)).get("questions") or []
qb = J(call("GET", "/api/electronic-chat/questions", cookie=CB)).get("questions") or []
ck(len(qa) == 1 and qa[0]["question"] == "Notice period?" and qa[0]["options"] == ["1 month", "3 months"], "A sees her question with its options", qa)
ck(qb == [], "B sees nothing of A's", qb)
ck(call("POST", "/api/electronic-chat/questions/%s/answer" % qa[0]["id"], {"answer": "evil"}, cookie=CB)["status"] == 404,
   "B cannot answer A's question (404, no hint it exists)")
jb = J(call("GET", "/api/electronic-chat/jobs", cookie=CB)).get("jobs") or []
ck(all(j.get("id") != ia["id"] for j in jb) and any(j.get("id") == ib["id"] for j in jb), "B's job list holds B's job and never A's")

print("\n[4] round trip: engine ask file -> web -> user answer -> the SAME file the engine waits on")
ask_dir = tempfile.mkdtemp()
qpath = os.path.join(ask_dir, "1700000000_1234.json")
json.dump({"q": "Which start date?", "ts": 1700000000, "sent": False, "answered": False}, open(qpath, "w"))
json.dump([{"x": 1}], open(os.path.join(ask_dir, "_volunteered.json"), "w"))   # the bot's own state: never a question
os.environ["JHW_SLOT"] = "slot1"


def wcall(path, body=None, token=T1):
    r = call("GET" if body is None else "POST", path, body, token=token)
    if r["status"] != 200:
        raise RuntimeError("HTTP %s" % r["status"])
    return J(r)


ck(web_ask.pump(wcall, ia["id"], ask_dir=ask_dir, force=True, log=lambda *_: None) == 0, "first pump posts, nothing answered yet")
d = json.load(open(qpath))
ck(d.get("sent") is True and not d.get("answered"), "in a slot (no bot) the file is marked sent so ask.py does not cry wolf", d)
qs = J(call("GET", "/api/electronic-chat/questions", cookie=CA)).get("questions") or []
ck(any(q["question"] == "Which start date?" for q in qs) and not any("x" in str(q.get("question")) and q["question"] == "[{'x': 1}]" for q in qs),
   "the engine's question is on A's screen; the bot's _state file is not", qs)
qid = [q for q in qs if q["question"] == "Which start date?"][0]["id"]
ck(call("POST", "/api/electronic-chat/questions/%s/answer" % qid, {"answer": "  1 March  "}, cookie=CA)["status"] == 200, "A answers")
ck(web_ask.pump(wcall, ia["id"], ask_dir=ask_dir, force=True, log=lambda *_: None) == 1, "the next pump delivers it")
d = json.load(open(qpath))
ck(d.get("answered") is True and d.get("answer") == "1 March" and d.get("via") == "web",
   "the ask file now says answered, with her words verbatim - exactly what ask.py waits for", d)
ck(web_ask.pump(wcall, ia["id"], ask_dir=ask_dir, force=True, log=lambda *_: None) == 0, "delivered once, never twice")

print("\n[5] first answer wins: Telegram answered first -> the web closes it; his stack keeps the bot's 'sent' flag")
os.environ.pop("JHW_SLOT", None)
hdir = tempfile.mkdtemp()
hp = os.path.join(hdir, "1700000001_1.json")
json.dump({"q": "Do you speak French?", "ts": 1700000001, "sent": False, "answered": False}, open(hp, "w"))
CH = session(HIS)
web_ask.pump(lambda p, b=None: wcall(p, b, token=M), ih["id"], ask_dir=hdir, force=True, log=lambda *_: None)
ck(json.load(open(hp)).get("sent") is False, "on his stack the web relay never sets 'sent' (that would stop the Telegram bot relaying)")
ck(any(q["question"] == "Do you speak French?" for q in J(call("GET", "/api/electronic-chat/questions", cookie=CH)).get("questions") or []),
   "his question is on the web too - both channels")
d = json.load(open(hp)); d.update(answered=True, answer="No"); json.dump(d, open(hp, "w"))
web_ask.pump(lambda p, b=None: wcall(p, b, token=M), ih["id"], ask_dir=hdir, force=True, log=lambda *_: None)
ck(not any(q["question"] == "Do you speak French?" for q in J(call("GET", "/api/electronic-chat/questions", cookie=CH)).get("questions") or []),
   "answered on Telegram -> closed on the web")
ck(ec.answer(HIS, ih["id"] + ":1700000001_1", "Oui") is False and json.load(open(hp))["answer"] == "No",
   "a late web answer to a closed question changes nothing")
ck(web_ask.pump(lambda p, b=None: (_ for _ in ()).throw(OSError("down")), ih["id"], ask_dir=hdir, force=True, log=lambda *_: None) == 0,
   "jobhw.org unreachable: the relay says so and returns, it never raises into the run")

print("\n[6] the widget: exists, mounted-ready, polls ONLY while open, never answers for the user")
wsrc = open(os.path.join(ROOT, "frontend", "src", "components", "ElectronicChat.jsx"), encoding="utf-8").read()
eff = wsrc.split("POLL ONLY WHILE OPEN", 1)[1].split("useEffect(() => { if (bodyRef", 1)[0]
ck("if (!open) return" in eff and "setInterval(load" in eff and "clearInterval" in eff and "[open]" in eff,
   "the poll effect starts only when open and is torn down on close")
ck(wsrc.count("setInterval(") == 1, "no other timer anywhere in the widget")
# DOCTRINE REWRITTEN 2026-12-14: the widget used to stream /api/chat straight from the browser, so each device
# kept its own history and the model could CLAIM an action ('marked as skipped') that nothing performed. The
# conversation now goes through the server (/say, /history), which acts first and guards every reply.
ck("/api/electronic-chat/questions" in wsrc and "/api/electronic-chat/jobs" in wsrc and "/api/electronic-chat/say" in wsrc
   and "/api/electronic-chat/history" in wsrc and "/api/chat" not in wsrc.replace("/api/electronic-chat", "") and "chatStream(" not in wsrc,
   "it reads its own routes, and every sentence goes through the server (one history, actions before words)")
from app import electronic_chat as _ECs  # noqa: E402
ck("Never answer a form question for the user" in _ECs.SYSTEM and "YOU CANNOT PERFORM ANY ACTION" in _ECs.SYSTEM,
   "the model is told it never answers a form question and can never claim an action")
_css = open(os.path.join(ROOT, "frontend", "src", "components", "ElectronicChat.css"), encoding="utf-8").read()
_mob = re.search(r"@media \(max-width:(\d+)px\)\{(.*?)\n\}", _css, re.S)
ck(_mob and int(_mob.group(1)) >= 768 and re.search(r"\.ec-panel\{inset:0[^}]*width:100%", _mob.group(2))
   and re.search(r"\.ec-launch\{[^}]*bottom:calc\((\d+)px", _mob.group(2))
   and int(re.search(r"\.ec-launch\{[^}]*bottom:calc\((\d+)px", _mob.group(2)).group(1)) >= 60,
   "on a phone (the same <=768px the app shell uses) the chat is a full-screen sheet and the robot sits ABOVE the bottom tab bar")

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
