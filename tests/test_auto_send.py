"""25 December 2026. He wrote 'send' twice, nothing went out. Three causes, each RUN here, offline, with invented people:
  1  the bot showed jobhw.org the wrong key (401). The bot's own call now goes through the REAL route in this process;
  2  the browser on the twin did not start: run-chrome.sh had Windows line ends after the merge was checked out on his PC;
  3  a bad release of the apply agent had no way back.
And his order: one explicit yes to automatic sending, stored with its time, taken back at any moment; and a check of the
conversation every four hours that mails what went wrong."""
import asyncio
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "backend"), os.path.join(ROOT, "agent")]
TMP = tempfile.mkdtemp(prefix="jhw_auto_")
HIS, POOL = "owner@example.org", "alice@example.org"
os.environ.update({"DATA_DIR": TMP, "AUTOPILOT_DB": os.path.join(TMP, "autopilot.sqlite"), "JHW_TRACKER_DB": os.path.join(TMP, "t.sqlite"), "ALERTS_ENABLED": "0",
                   "SESSION_SECRET": "test-secret-not-used-in-prod", "AUTOPILOT_TOKEN": "w" * 40, "AGENT_PROXY_TOKEN": "p" * 40, "AUTOPILOT_USERS": HIS, "JHW_INTENTS": "0",
                   "JHW_JEVSTEP": "0", "JHW_EGRESS_LOOKUP": "0", "JHW_OUT_DIR": TMP, "EVENTS_LOG": os.path.join(TMP, "e.jsonl"), "ALERT_DELIVERY": "1"})
FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,))[:260] if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


import autopilot_deploy as apd  # noqa: E402
import jhw_bot as bot  # noqa: E402
import ship  # noqa: E402
from app import auth, autopilot as ap, botcheck as bc, users  # noqa: E402
from app.main import app  # noqa: E402


def call(path, body=None, cookie=None, token=None):
    h = [(b"host", b"jobhw.org"), (b"content-type", b"application/json")] + ([(b"cookie", cookie.encode())] if cookie else []) + ([(b"authorization", token.encode())] if token else [])
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "https", "path": path, "raw_path": path.encode(), "query_string": b"",
             "headers": h, "client": ("203.0.113.9", 1), "server": ("jobhw.org", 443)}
    out, sent = {"status": 0, "body": b""}, [False]

    async def receive():
        if sent[0]:
            await asyncio.sleep(3600)
        sent[0] = True
        return {"type": "http.request", "body": json.dumps(body or {}).encode(), "more_body": False}

    async def send(m):
        if m["type"] == "http.response.start":
            out["status"] = m["status"]
        else:
            out["body"] += m.get("body", b"")
    asyncio.new_event_loop().run_until_complete(app(scope, receive, send))
    return out["status"], json.loads(out["body"] or b"{}")


def login(email):
    try:
        users.create_user(email, "Correct-Horse-9!")
    except Exception:
        pass
    return "%s=%s" % (auth.SESSION_COOKIE, auth.make_session(email))


SEEN = []


def through_the_site(url, json=None, headers=None, timeout=0):
    """httpx.post, answered by the real application instead of the internet."""
    path = url.split("jobhw.org", 1)[1]
    st, d = call(path, json, token=(headers or {}).get("Authorization"))
    SEEN.append((path, st))
    r = types.SimpleNamespace(status_code=st, json=lambda: d)

    def raise_for_status():
        if st >= 400:
            e = bot.httpx.HTTPStatusError("x", request=None, response=r)
            raise e
    r.raise_for_status = raise_for_status
    return r


bot.httpx.post = through_the_site
Q = {"verdict": "qualified", "why": "Fits", "rule": "quorum", "qv": 3, "votes": []}


def parked(owner, n, tag):
    cid = ap.start(owner, [{"url": "https://ex.org/%s/%d" % (tag, i), "role": "PM %s %d" % (tag, i), "company": "Co %s %d" % (tag, i)} for i in range(n)], query=tag, params={})["campaign"]
    with ap._con() as c:
        c.execute("UPDATE items SET state='qualified', job_id='j-'||id, score=? WHERE campaign=?", (json.dumps(Q), cid))
        c.execute("UPDATE campaigns SET params=? WHERE id=?", (json.dumps({"retailor_only": True}), cid))
    return cid


print("[1] 'send' on Telegram reaches the site")
parked(HIS, 2, "a")
ck(ap.claim("twin", [HIS]).get("item") is None, "repaired applications wait")
said = bot.send_repaired()
ck("2 repaired applications go out now" in said and SEEN[-1][1] == 200, "the bot's own call, through the real route: accepted", (said, SEEN))
got = ap.claim("twin", [HIS]).get("item")
ck(got and got["phase"] == "apply", "...and the next claim is an application to send", got)
ck(bot.start_ticks() == "Nothing is waiting for a tick right now." and SEEN[-1][1] == 200, "'ticks' had the same fault")
bot.httpx.post = lambda url, json=None, headers=None, timeout=0: through_the_site(url, json, {"Authorization": "Bearer " + "p" * 40})     # the key it used to show
bad = bot.send_repaired()
bot.httpx.post = through_the_site
ck("refused my key (401)" in bad and "HTTPStatusError" not in bad and "Job Scout" in bad, "a refusal says what it is and what works meanwhile, never 'try again in a minute'", bad)
ck("cannot reach" in bot._site_error(OSError("x")) and "error 500" in bot._site_error(types.SimpleNamespace(response=types.SimpleNamespace(status_code=500))), "an outage and a fault of the site read differently")

print("[2] one explicit yes, with its time")
with ap._con() as c:
    c.execute("DELETE FROM items")
    c.execute("DELETE FROM campaigns")
parked(HIS, 3, "b")
ck(bot.auto_send("yes auto") == "First write: auto on", "a yes to nothing is nothing")
t = bot.auto_send("Auto on")
ck("3 are waiting right now" in t and "WITHOUT asking you" in t and not ap.consent(HIS)["on"], "'auto on' explains and changes nothing yet", t)
ck(bot.auto_send("yes auto", now=time.time() + bot.AUTO_ASK_S + 5) == "First write: auto on" and not ap.consent(HIS)["on"], "a yes ten minutes later does not count")
bot.auto_send("auto on")
t = bot.auto_send("Yes, auto!")
cn = ap.consent(HIS)
ck("is ON since" in t and cn["on"] and abs(cn["ts"] - time.time()) < 5 and cn["channel"] == "telegram" and cn["words"] == ap.CONSENT_WORDS, "stored: when, how and the words he agreed to", cn)
ck([bot.auto_send(x) for x in ("yes", "send", "automatic doors", "auto on please send me jobs")] == [""] * 4, "no other sentence is taken for it")
got = ap.claim("twin", [HIS]).get("item")
ck(got and got["phase"] == "apply", "repaired applications now go out by themselves", got)
ap.set_consent(HIS, True, "website")
with ap._con() as c:
    ck(c.execute("SELECT COUNT(*) FROM consents").fetchone()[0] == 1, "agreeing twice keeps the first time")
ck("is OFF" in bot.auto_send("auto off") and not ap.consent(HIS)["on"], "'auto off' needs no confirmation")
ck(ap.claim("twin", [HIS]).get("item") is None, "...and the very next one waits again")
with ap._con() as c:
    r = dict(c.execute("SELECT * FROM consents").fetchone())
ck(r["granted"] and r["revoked"] >= r["granted"] and r["revoked_by"] == "telegram", "both times stay on record", r)

print("[3] the switch on the website, and who may use it")
me, alice = login(HIS), login(POOL)
P = "/api/autopilot/consent"
ck(call(P, {"action": "on"})[0] == 401 and call("/api/autopilot/worker/consent", {"action": "on", "confirm": "yes"}, token="Bearer " + "p" * 40)[0] == 401, "nobody without an account, no wrong key")
ck(call(P, {"action": "on"}, cookie=me)[0] == 400 and call(P, {"action": "x"}, cookie=me)[0] == 400 and not ap.consent(HIS)["on"], "without the explicit yes nothing is stored")
st, d = call(P, {"action": "on", "confirm": "yes"}, cookie=alice)
ck(st == 200 and d["on"] and ap.consent(POOL)["on"] and not ap.consent(HIS)["on"], "another user decides for himself only", d)
from app import pool  # noqa: E402
ck(call("/api/autopilot/worker/consent", {"action": "off"}, token="Bearer " + pool.slot_token("slot1") if hasattr(pool, "slot_token") else "Bearer x")[0] in (401, 403), "a pool worker cannot touch his consent")
ck(ap.status(HIS)["auto_send"]["on"] is False and call(P, {"action": "on", "confirm": "yes"}, cookie=me)[1]["channel"] == "website" and ap.status(HIS)["auto_send"]["on"], "the page shows and sets it")
ap.set_consent(HIS, False, "website")
jsx = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck('auto.on ? { action: "off" } : { action: "on", confirm: "yes" }' in jsx and "onClick={toggleAuto}" in jsx and jsx.index("confirm(`${txt(auto.words)}") < jsx.index('"/api/autopilot/consent"'), "the button asks first and shows the same words")

print("[4] line ends")
src = tempfile.mkdtemp(dir=TMP)
os.makedirs(os.path.join(src, "flows"))
for n, b in (("run-chrome.sh", b"#!/usr/bin/env bash\r\nexit 0\r\n"), ("Dockerfile", b"FROM x\r\n"), ("flows/a.py", b"x=1\r\n"), ("flows/b.pdf", b"%PDF\r\n1"), ("flows/c.old", b"x")):
    with open(os.path.join(src, *n.split("/")), "wb") as fh:
        fh.write(b)
real = apd.AGENT, apd.SHIP
apd.AGENT, apd.SHIP = src, ["run-chrome.sh", "Dockerfile", "flows"]
try:
    with tarfile.open(fileobj=io.BytesIO(apd.payload())) as tf:
        box = {m.name: tf.extractfile(m).read() for m in tf.getmembers()}
    fp = ship.agent_fingerprint()
    with open(os.path.join(src, "run-chrome.sh"), "wb") as fh:
        fh.write(b"#!/usr/bin/env bash\nexit 0\n")
    ck(ship.agent_fingerprint() == fp, "another line end is not another agent: it is not deployed again for that")
finally:
    apd.AGENT, apd.SHIP = real
ck(box == {"run-chrome.sh": b"#!/usr/bin/env bash\nexit 0\n", "Dockerfile": b"FROM x\n", "flows/a.py": b"x=1\n", "flows/b.pdf": b"%PDF\r\n1"}, "text arrives with Unix line ends, a PDF byte for byte, old copies stay here", box)
with tarfile.open(fileobj=io.BytesIO(apd.payload())) as tf:
    names = tf.getnames()
    crlf = [m.name for m in tf.getmembers() if m.name.endswith((".sh", ".py", ".yml", ".conf")) and b"\r\n" in tf.extractfile(m).read()]
ck(not crlf and {"run-chrome.sh", "docker-compose.autopilot.yml", "flows/known.py", "bot/Dockerfile"} <= set(names), "the real package too", crlf or len(names))
ck("* text=auto eol=lf" in open(os.path.join(ROOT, ".gitattributes"), encoding="utf-8").read(), "git checks the files out that way as well")

print("[5] the way back for the apply agent")
order = []
real = apd._stage, apd.go_back
apd.go_back = lambda say: order.append("back") or True
try:
    apd._stage = lambda say, rt=True: False
    ck(apd.stage(print) is False and order == ["back"], "a red gate: the version before is started again")
    apd._stage = lambda say, rt=True: True
    ck(apd.stage(print) is True and order == ["back"], "a green one is left alone")
finally:
    apd._stage, apd.go_back = real
for out, word in (("AP_BACK_OK", "runs again"), ("AP_NO_PREVIOUS", "stands still"), ("boom", "FAILED TOO")):
    lines = []
    ck(apd.go_back(lines.append, runner=lambda sh, o=out: (o, "", 0)) is (out == "AP_BACK_OK") and word in lines[0], "it says which of the three happened: %s" % word, lines)
if os.name != "nt" and shutil.which("bash"):
    d = tempfile.mkdtemp(dir=TMP)
    os.makedirs(os.path.join(d, "bin"))
    with open(os.path.join(d, "bin", "docker"), "w") as fh:
        fh.write('#!/bin/bash\necho "$@" >> %s/calls\ncase "$*" in *Health*) cat %s/health;; *State.Status*) echo running;; esac\n' % (d, d))
    os.chmod(os.path.join(d, "bin", "docker"), 0o755)
    env = dict(os.environ, PATH=os.path.join(d, "bin") + ":" + os.environ["PATH"])

    def put(name, text):
        with open(os.path.join(d, name), "w") as fh:
            fh.write(text)

    def sh(s):
        return subprocess.run(["bash", "-c", "cd %s\nset -euo pipefail\n" % d + s.replace("cd " + apd.REMOTE, "cd " + d)], capture_output=True, text=True, env=env)
    put("docker-compose.autopilot.yml", "good")
    put("run-chrome.sh", "good")
    put("health", "unhealthy")
    ck("not healthy" in sh(apd.KEEP_SH).stdout and not os.path.exists(os.path.join(d, ".previous")) and sh(apd.BACK_SH).returncode == 1, "a broken stack is never kept as the good one")
    put("health", "healthy")
    ck("is kept" in sh(apd.KEEP_SH).stdout, "a healthy one is")
    put("run-chrome.sh", "broken")
    r = sh(apd.BACK_SH)
    ck("AP_BACK_OK" in r.stdout and open(os.path.join(d, "run-chrome.sh")).read() == "good" and "--no-build" in open(os.path.join(d, "calls")).read(), "its files and images come back, nothing is built", r.stdout + r.stderr)
s = apd.script("QQ==", "A=1")
ck(s.index(".previous.new") < s.index("== unpack =="), "it is kept BEFORE the new files are unpacked")

print("[6] every four hours: what went wrong in the conversation")
LOG = """2026-12-25T10:43:01.1Z [chat] you -> bot: Send
2026-12-25T10:43:02.1Z [chat] bot -> you: I could not start it (HTTPStatusError). Try again in a minute.
2026-12-25T10:45:01.1Z [chat] you -> bot: Send
2026-12-25T10:45:02.1Z [chat] bot -> you: I could not start it (HTTPStatusError). Try again in a minute.
2026-12-25T10:46:00.1Z [chat] bot -> you: APPLIED: PM - Acme
2026-12-25T10:47:00.1Z [bot] file download failed: OSError: call me at +49 1700 000 000 or a@b.example
"""
errs, newest = bc.errors(LOG)
ck(len(errs) == 3 and errs[0]["him"] == "Send" and newest.startswith("2026-12-25T10:47"), "three errors, with what he had written", errs)
ck(bc.errors(LOG, newest) == ([], newest) and "1700" not in errs[2]["said"] and "a@b" not in errs[2]["said"], "read once; phone numbers and addresses do not go into the mail")
ap.save_log("telegram", LOG.encode())
mails = []
ck(bc.check(mail=lambda s, b: mails.append((s, b)) or False)["mailed"] is False, "the mail could not be sent")
r = bc.check(mail=lambda s, b: mails.append((s, b)) or True)
ck(r["errors"] == 3 and r["mailed"] and "2x  I could not start it" in mails[-1][1] and "after you wrote: Send" in mails[-1][1] and "3 error(s)" in mails[-1][0], "...so the next one carries the same errors, counted", mails[-1])
ck(bc.check(mail=lambda s, b: mails.append((s, b)) or True)["quiet"], "'nothing goes out' is not repeated every hour")
ck(bc.check(now=time.time() + 90000, mail=lambda s, b: mails.append((s, b)) or True)["errors"] == 0 and "0 confirmed in 24 h" in mails[-1][0], "no error but nothing sent for a day is said too")
with ap._con() as c:
    c.execute("UPDATE items SET state='applied', updated=? WHERE id=(SELECT id FROM items LIMIT 1)", (int(time.time()),))
k = len(mails)
ck(bc.check(mail=lambda s, b: mails.append(1))["quiet"] and len(mails) == k, "applications go out and nobody saw an error: no mail")
real = ap._con
ap._con = lambda: 1 / 0
n = bc.numbers()
ap._con = real
ck(n["confirmed"] is None and "could not be read" in bc.report([], n)[1], "a table that cannot be read is not zero")
runs = []
ck(bc.maybe(now=time.time() + 60, start=runs.append) is False and bc.maybe(now=time.time() + bc.EVERY_S + 60, start=lambda f: runs.append(1) or bc._BUSY.release()) is True and runs == [1], "once an hour, not at every upload")

print("-" * 70)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
