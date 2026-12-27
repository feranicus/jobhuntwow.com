"""ONE CONVERSATION, TWO WINDOWS (2026-12-27, his words: "our Electronic on the website needs to copy the telegram capabilities"). The real bot functions talk to the real routes of the site;
Telegram, the models and the internet are replaced. Invented people."""
import asyncio
import base64
import json
import os
import sys
import tempfile
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_two_")
ME, OTHER = "owner@example.org", "other@example.org"
OUT = os.path.join(TMP, "out")
os.makedirs(os.path.join(OUT, "asks"))
os.environ.update(DATA_DIR=TMP, JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), JHW_LESSONS_DB=os.path.join(TMP, "l.sqlite"), AUTOPILOT_DB=os.path.join(TMP, "ap.sqlite"), AUTOPILOT_USERS=ME, AUTOPILOT_TOKEN="t" * 40, JHW_OUT_DIR=OUT, JHW_OUT=OUT,
                  JHW_ASK_DIR=os.path.join(OUT, "asks"), EVENTS_LOG=os.path.join(TMP, "e.jsonl"), JHW_EGRESS_LOOKUP="0", ALERT_DELIVERY="0", JHW_AUTOPILOT="1", SESSION_SECRET="test-only-" + "x" * 40, TELEGRAM_BOT_TOKEN="1:x", TELEGRAM_CHAT_ID="7",
                  JHW_PROFILE=os.path.join(TMP, "candidate.md"))
for k in ("JHW_SLOT", "DO_INFERENCE_KEY", "JHW_ENGINE_RUN"):
    os.environ.pop(k, None)
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"), ROOT]
import ask  # noqa: E402
import jhw_bot as B  # noqa: E402
from app import auth, autopilot as ap, electronic_chat as EC, users  # noqa: E402
from app.main import app  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:700]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


def call(method, path, body=None, cookie="", token="", raw=None, ctype="application/json"):
    path, _, qs = path.partition("?")
    h = [(b"host", b"jobhw.org"), (b"content-type", ctype.encode())] + ([(b"cookie", cookie.encode())] if cookie else []) + ([(b"authorization", ("Bearer " + token).encode())] if token else [])
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https", "path": path, "raw_path": path.encode(), "query_string": qs.encode(), "headers": h, "client": ("203.0.113.9", 1), "server": ("jobhw.org", 443)}
    out, sent = {"status": 0, "body": b""}, [False]

    async def receive():
        if sent[0]:
            await asyncio.sleep(3600)
        sent[0] = True
        return {"type": "http.request", "body": raw if raw is not None else json.dumps(body or {}).encode(), "more_body": False}

    async def send(m):
        if m["type"] == "http.response.start":
            out["status"] = m["status"]
        else:
            out["body"] += m.get("body", b"")
    asyncio.new_event_loop().run_until_complete(app(scope, receive, send))
    try:
        return out["status"], json.loads(out["body"] or b"{}")
    except ValueError:
        return out["status"], out["body"]


def login(e):
    try:
        users.create_user(e, "Correct-Horse-9!")
    except Exception:
        pass
    return "%s=%s" % (auth.SESSION_COOKIE, auth.make_session(e))


C1, C2, T = login(ME), login(OTHER), "t" * 40
say = lambda t, c=C1: call("POST", "/api/electronic-chat/say", {"text": t}, c)  # noqa: E731
hist = lambda c=C1: call("GET", "/api/electronic-chat/history", cookie=c)[1]["messages"]  # noqa: E731


def api(path, body=None):
    st, d = call("POST" if body is not None else "GET", "/api/electronic-chat/" + path, body, token=T)
    if st >= 400:
        raise B.httpx.HTTPStatusError("x", request=None, response=types.SimpleNamespace(status_code=st))
    return d


phone, prompts = [], []


class Tg:
    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get(self, url, params=None):
        phone.append((params or {}).get("text"))
        return types.SimpleNamespace(status_code=200, text="", json=lambda: {})

    def post(self, url, data=None, files=None, **k):
        phone.append("FILE " + list(files.values())[0][0])


B.httpx.Client = Tg


class TgA(Tg):
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, url, params=None):
        phone.append((params or {}).get("text"))
        return types.SimpleNamespace(status_code=200, text="")


ask.httpx.AsyncClient = TgA
B._llm = lambda m, max_tokens=0: prompts.append(json.dumps(m)) or "The form asks for your notice period."


def round_():
    B.site_sync(api)
    while not B._TODO.empty():
        B.site_one(B._TODO.get(), api)
    B.site_sync(api)


print("[1] before the bot is there")
st, r = say("how is it going?")
ck(st == 200 and r["messages"][-1]["role"] == "assistant" and not r.get("waiting"), "the old answer still works when his agent is away", r)
asyncio.run(ask.notify("nobody carries this"))
ck(phone[-1].endswith("nobody carries this") and not os.path.exists(os.path.join(OUT, "site_out")), "without the bot nothing piles up on the disk")

print("[2] Telegram -> the site")
os.makedirs(os.path.join(OUT, "site_out"))
asyncio.run(ask.notify("EMAILED: Project Manager - Acme\nEmailed to jobs@acme.test"))
ck("EMAILED: Project Manager" in phone[-1], "the phone gets it as before")
B.site_sync(api)
ck(hist()[-1]["content"].startswith("EMAILED: Project Manager - Acme") and hist()[-1]["role"] == "assistant", "and the chat on the site has the same line", hist()[-1])
n = len(hist())
EC.hear([ME], "twice", "u1")
EC.hear([ME], "twice", "u1")
ck(len(hist()) == n + 1, "a line that is delivered twice stands there once")
B._site_out("what is the state?", role="user", via="Telegram")
B._send("All quiet.")
B.site_sync(api)
ck([(m["role"], m["content"]) for m in hist()[-2:]] == [("user", "what is the state?"), ("assistant", "All quiet.")] and hist()[-2]["action"] == {"via": "Telegram"}, "what he writes on Telegram and its answer too, in order", hist()[-2:])
ck(hist(C2) == [] and call("GET", "/api/electronic-chat/unread?after=0", cookie=C1)[1]["n"] >= 3 and call("GET", "/api/electronic-chat/unread?after=0", cookie=C2)[1]["n"] == 0, "nobody else reads it; the robot shows the number of new lines")
ck(os.listdir(os.path.join(OUT, "site_out")) == [], "carried over and gone")


def away(path, body=None):
    raise OSError("away")


B._send("kept")
try:
    B.site_sync(away)
except OSError:
    pass
B.site_sync(api)
ck(hist()[-1]["content"] == "kept", "the site was away for a moment: the line comes afterwards")

print("[3] the site -> the same brain")
phone.clear()
B._current = lambda: {"item": "it-1", "title": "PM", "company": "Acme", "lines": ["asks notice period"]}
st, r = say("use three months as notice period")
ck(r.get("waiting") and len(r["messages"]) == 1, "his message goes to his agent, no second model answers", r)
round_()
g = [json.load(open(os.path.join(OUT, "guidance", f), encoding="utf-8"))["text"] for f in os.listdir(os.path.join(OUT, "guidance"))]
ck(g == ["use three months as notice period"], "an instruction reaches the form that is open right now", g)
ck(hist()[-1]["content"].endswith("The form asks for your notice period.") and phone == [], "the answer comes to the site, his phone stays quiet", (hist()[-1], phone))
with ap._con() as c:
    ck(c.execute("SELECT COUNT(*) FROM chat_inbox").fetchone()[0] == 0, "done is done: never handled twice")
B._DONE.clear()
say("next")
round_()
ck(json.load(open(os.path.join(OUT, "autopilot.control")))["action"] == "skip" and "Skipping this job" in hist()[-1]["content"], "'next' skips the job on screen, as on Telegram", hist()[-1])
B._handle_real, B._handle = B._handle, lambda t: 1 / 0
B._current = lambda: {}
B._LAST_ANSWER[0] = 0
say("hello there")
round_()
ck("internal error" in hist()[-1]["content"] and not B._DONE and not getattr(B._CH, "owner", ""), "a message that breaks something is said, and does not come again", hist()[-1])
B._handle = B._handle_real

print("[4] the same questions, the same answers")
qf = os.path.join(OUT, "asks", "followup_list_1.json")
json.dump({"q": "1 question for 1 application.\n\n1. Shoe size?", "ts": int(time.time()), "sent": True, "answered": False, "labels": ["Shoe size?"], "item": "it-9", "job": "1 applications", "plain": True}, open(qf, "w"))
json.dump({"q": "later", "ts": int(time.time()), "sent": False, "answered": False, "later": True}, open(os.path.join(OUT, "asks", "followup_x.json"), "w"))
for i in range(3):
    EC.post_question(ME, "dead-%d" % i, "old-%d" % i, "A form that ended last week asks")
q0 = call("GET", "/api/electronic-chat/questions", cookie=C1)[1]["questions"]
B.site_sync(api)
q = call("GET", "/api/electronic-chat/questions", cookie=C1)[1]["questions"]
ck(len(q0) == 3 and len(q) == 1 and "Shoe size?" in q[0]["question"], "three dead ones are gone, the one Telegram shows is there", q)
ck(call("POST", "/api/electronic-chat/questions/%s/answer" % q[0]["id"], {"answer": "x"}, C2)[0] == 404, "only he can answer it")
ck(call("POST", "/api/electronic-chat/questions/%s/answer" % q[0]["id"], {"answer": "1: 45"}, C1)[0] == 200, "answered on the site")
B.site_sync(api)
d = json.load(open(qf))
ck(d["answered"] and d["answer"] == "1: 45" and d["via"] == "web", "a PARKED question gets his answer from the site (it never did: only a running form was asked)", d)
json.dump({"q": "Notice period?", "ts": int(time.time()), "sent": True, "answered": False, "item": "it-1"}, open(os.path.join(OUT, "asks", "77.json"), "w"))
B.site_sync(api)
say("I have applied before")
round_()
ck(json.load(open(os.path.join(OUT, "asks", "77.json")))["answer"] == "I have applied before", "or he just writes it in the chat: the open question takes it")

print("[5] files and passwords")
raw = b"--b\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\nmy reference\r\n--b\r\nContent-Disposition: form-data; name=\"file\"; filename=\"../../Reference letter.pdf\"\r\nContent-Type: application/pdf\r\n\r\n%PDF-1.4 x\r\n--b--\r\n"
got = []
B.on_file = lambda n_, d_, c_="": got.append((n_, d_, c_)) or B._send("Kept " + n_)
st, r = call("POST", "/api/electronic-chat/upload", cookie=C1, raw=raw, ctype="multipart/form-data; boundary=b")
round_()
ck(st == 200 and got == [("Reference letter.pdf", b"%PDF-1.4 x", "my reference")] and hist()[-1]["content"] == "Kept Reference letter.pdf", "a file goes the same way as one on Telegram; its name is no path", (st, r, got))
fid = r["messages"][0]["action"]["id"]
ck(call("GET", "/api/electronic-chat/file/" + fid, cookie=C1)[1] == b"%PDF-1.4 x" and call("GET", "/api/electronic-chat/file/" + fid, cookie=C2)[0] == 404, "he can open it, nobody else can")
ck(call("POST", "/api/electronic-chat/upload", cookie=C2, raw=raw, ctype="multipart/form-data; boundary=b")[0] == 409, "an account without an agent is told, not fooled")
open(os.path.join(TMP, "resume_x.md"), "w").write("# x")
B._CH.owner = ME
B._send_doc(os.path.join(TMP, "resume_x.md"), "your resume")
B._CH.owner = ""
B.site_sync(api)
m = hist()[-1]
ck(m["content"] == "your resume" and m["action"]["name"] == "resume_x.md" and call("GET", "/api/electronic-chat/file/" + m["action"]["id"], cookie=C1)[1] == b"# x", "a document he asked for on the site comes to the site", m)
prompts.clear()
PW = "Zq7!" + "kfTw9#aa"
import contextlib  # noqa: E402
import io  # noqa: E402
log = io.StringIO()
with contextlib.redirect_stdout(log):
    for t in ("/password " + PW, "password: " + PW, PW):
        say(t)
        round_()
ck(PW not in log.getvalue() and log.getvalue().count("you -> bot") == 3, "nor in the log")
with ap._con() as c:
    kept = json.dumps([list(r) for t in ("chat_msgs", "chat_inbox") for r in c.execute("SELECT * FROM " + t)])
ck(PW not in kept and PW not in " ".join(prompts), "a password is in no conversation and in no model")
ck(open(os.path.join(OUT, ".set_password")).read() == PW and "does not keep it" in json.dumps(hist()), "and /password still works")
st, r = say("password: " + PW, C2)
ck("did not pass it" in r["messages"][-1]["content"] and PW not in json.dumps(r), "without an agent it is refused, not sent to a model", r)

print("[6] the words that need no agent")
for c, who in ((C1, "his"), (C2, "another")):
    a = [say(t, c)[1]["messages"][-1]["content"] for t in ("help", "send", "ticks", "auto on", "yes auto", "auto off")]
    ck("send -" in a[0] and "No repaired" in a[1] and "Nothing is waiting" in a[2] and "without asking" in a[3] and "is ON" in a[4] and "is OFF" in a[5], "%s account: help, send, ticks, auto" % who, a)
ck(say("yes auto", C2)[1]["messages"][-1]["content"] == "First write: auto on", "automatic sending needs both words")
ck("/resume" in say("help")[1]["messages"][-1]["content"] and "/resume" not in say("help", C2)[1]["messages"][-1]["content"], "help promises only what this account has")

print("[7] who may call")
ck(call("POST", "/api/electronic-chat/bot/sync", {})[0] == 401 and call("POST", "/api/electronic-chat/bot/sync", {}, cookie=C1)[0] == 401 and call("GET", "/api/electronic-chat/bot/file/" + fid, cookie=C1)[0] == 401 and call("POST", "/api/electronic-chat/worker/say", {"text": "x"})[0] == 401, "the agent's doors need the agent's key")
from app import pool as P  # noqa: E402
P.owner_for = lambda s: OTHER
P.identity = lambda h: "slot1" if h == "Bearer slot" else "main" if h == "Bearer " + T else ""
ck(call("POST", "/api/electronic-chat/worker/say", {"text": "APPLIED: x", "uid": "1"}, token="slot")[1]["ok"] and hist(C2)[-1]["content"] == "APPLIED: x" and hist()[-1]["content"] != "APPLIED: x", "a customer without Telegram hears about every job in his own chat")
ck(call("POST", "/api/electronic-chat/bot/sync", {}, token="slot")[0] == 403, "a customer's slot never reads his messages")
EC.reset_owner(ME)
ck(hist() == [] and not EC.file_get(fid), "deleted means the files too")
src = open(os.path.join(ROOT, "agent", "jhw_bot.py"), encoding="utf-8").read()
ck("target=site_loop" in src and "target=site_worker" in src and "on_text(txt, m.get(\"message_id\"))" in src and "on_text(str(m[\"text\"]))" in src, "both windows are wired to ONE function")
print("test_two_windows: " + ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
