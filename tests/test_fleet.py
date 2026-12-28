"""EVERY USER'S ELECTRONIC ON THE ADMIN USERS PAGE (2026-12-15, his order): "inside users ... full gui monitoring
and also logs exactly like we have on my page ... for every user including metrics of their chrome ... are they up
or not how much cpu and ram and storage ... same mechanisms for restart of services ... for each user".
Proven by BEHAVIOUR through the real app: who may read it, that a metric nobody measured is NOT zero, that a log
is filed under the leaseholder of THAT lease only, and that an admin restart never hits somebody else's browser."""
import asyncio
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.join(ROOT, "agent"))
sys.path.insert(0, ROOT)
_TMP = tempfile.mkdtemp()
os.environ.update(EXTRA_ADMIN_EMAILS="owner@example.org,admin@example.org", JHW_AUTOPILOT_IDENTITIES="owner@example.org,proxy:165.245.244.174")   # invented accounts
HIS = "owner@example.org"
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "autopilot.sqlite"),
                   "JHW_TRACKER_DB": os.path.join(_TMP, "tracker.sqlite"), "ALERTS_ENABLED": "0",
                   "SESSION_SECRET": "test-secret-not-used-in-prod", "AUTOPILOT_TOKEN": "m" * 40,
                   "AGENT_PROXY_TOKEN": "p" * 40, "AUTOPILOT_USERS": HIS, "AUTOPILOT_POOL": "1",
                   "AUTOPILOT_SLOTS": "2", "JHW_INTENTS": "0", "JHW_JEVSTEP": "0", "JHW_EGRESS_LOOKUP": "0",
                   "JHW_AP_ROOT": os.path.join(_TMP, "twin")})
FAILS = []


def ck(cond, label, detail=""):
    print("  %s  %s%s" % ("ok  " if cond else "FAIL", label, ("   " + str(detail)[:200]) if detail != "" else ""), flush=True)
    if not cond:
        FAILS.append(label)


from app import autopilot as ap, pool  # noqa: E402
from app.main import app  # noqa: E402
from app import auth, users  # noqa: E402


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


A, B, C = "alice@example.org", "bob@example.org", "carol@example.org"
M = "m" * 40
ADM, CA = session(HIS), session(A)
for u in (A, B, C):
    ap.start(u, [{"url": "https://jobs.lever.co/%s/1" % u[:3], "role": "Data Analyst", "company": "Corp " + u[:3]}])

print("\n[1] who may look: admin only, server-side")
for path in ("/api/admin/fleet", "/api/admin/users/%s/electronic" % A, "/api/admin/users/%s/logs/worker" % A):
    ck(call("GET", path)["status"] == 401 and call("GET", path, cookie=CA)["status"] == 403,
       "anonymous 401, a normal user 403: %s" % path)
ck(call("POST", "/api/admin/users/%s/restart" % A, {"what": "worker"}, cookie=CA)["status"] == 403,
   "a normal user cannot restart anybody's Electronic")
ck(call("POST", "/api/autopilot/pool/metrics", {"containers": []}, token=pool.slot_token("slot1"))["status"] == 403,
   "a SLOT token cannot post fleet metrics (master only)")

print("\n[2] NOT MEASURED is not zero")
f = J(call("GET", "/api/admin/fleet", cookie=ADM))
ck(f.get("measured") is False and f.get("stale") is True and f.get("containers") == [] and "not reported" in f.get("why", ""),
   "before the twin reports: measured=false, stale, and the reason - never an empty healthy fleet", f)

print("\n[3] the host agent's snapshot -> every container, WHOSE it is")
sa, sb = pool.acquire(A), pool.acquire(B)
sc = pool.acquire(C)
ck(sa["slot"] == "slot1" and sb["slot"] == "slot2" and sc["state"] == "waiting", "two slots leased, the third user waits", (sa, sb, sc))
snap = {"host": {"mem_total_mb": 3975, "mem_avail_mb": 900, "disk_total_gb": 80, "disk_free_gb": 40, "cpus": 2, "load1": 1.5},
        "containers": [
            {"name": "jhw-ap-browser", "state": "running", "health": "healthy", "cpu_pct": 12.5, "mem_mb": 700, "mem_limit_mb": 1536},
            {"name": "jhw-ap-slot1-browser", "state": "running", "health": "healthy", "cpu_pct": 30.0, "mem_mb": 800, "mem_limit_mb": 1024},
            {"name": "jhw-ap-slot1-worker", "state": "exited", "health": "", "cpu_pct": None, "mem_mb": None, "mem_limit_mb": 512},
            {"name": "jhw-ap-slot2-browser", "state": "running", "cpu_pct": 5.0, "mem_mb": 300, "mem_limit_mb": 1024}],
        "dirs": {"slot1_mb": 120.5}}
r = J(call("POST", "/api/autopilot/pool/metrics", snap, token=M))
ck(r.get("ok") and r.get("containers") == 4, "the master token posts a snapshot", r)
J(call("POST", "/api/autopilot/pool/metrics", snap, token=M))
f = J(call("GET", "/api/admin/fleet", cookie=ADM))
own = {c["name"]: c.get("owner") for c in f.get("containers") or []}
ck(f.get("measured") and not f.get("stale") and own.get("jhw-ap-browser") == HIS and own.get("jhw-ap-slot1-browser") == A
   and own.get("jhw-ap-slot2-browser") == B, "each container is attributed: his stack to him, a slot to ITS leaseholder", own)
ck([w["owner"] for w in f.get("waitlist") or []] == [C] and sum(1 for s in f["slots"] if s["state"] != "free") == 2,
   "the waitlist and the slots in use are on the page", f.get("waitlist"))
s1w = [c for c in f["containers"] if c["name"] == "jhw-ap-slot1-worker"][0]
ck(s1w["state"] == "exited" and s1w.get("cpu_pct") is None, "a STOPPED container is listed with its state, its CPU unknown - not 0", s1w)
ck(len([c for c in f["containers"] if c["name"] == "jhw-ap-browser"][0].get("trend") or []) == 2, "a CPU trend accumulates per container")
fj = os.path.join(ap.logs_dir(), "fleet.json")
d = json.load(open(fj))
d["received"] = time.time() - 600
json.dump(d, open(fj, "w"))
ck(J(call("GET", "/api/admin/fleet", cookie=ADM)).get("stale") is True, "a snapshot 10 minutes old is STALE, said out loud")
J(call("POST", "/api/autopilot/pool/metrics", snap, token=M))

print("\n[4] one user's page: their stack, their containers, their logs")
e = J(call("GET", "/api/admin/users/%s/electronic" % A, cookie=ADM))
ck(e.get("slot") == "slot1" and {c["name"] for c in e.get("containers") or []} == {"jhw-ap-slot1-browser", "jhw-ap-slot1-worker"}
   and (e.get("campaign") or {}).get("total") == 1, "alice: slot1, ONLY her two containers, her search", e.get("containers"))
kinds = [l["kind"] for l in e.get("logs") or []]
ck(set(ap.SLOT_LOG_KINDS) <= set(kinds) and "llm" in kinds and "candidate" in kinds, "every log a slot produces is offered", kinds)
eh = J(call("GET", "/api/admin/users/%s/electronic" % HIS, cookie=ADM))
ck(eh.get("main") and eh.get("slot") == "main" and [l["kind"] for l in eh["logs"]] == list(ap.LOG_KINDS)
   and {c["name"] for c in eh["containers"]} == {"jhw-ap-browser"}, "his account: his own stack and EXACTLY his Job Scout logs", eh.get("slot"))
ec = J(call("GET", "/api/admin/users/%s/electronic" % C, cookie=ADM))
ck(ec.get("slot") == "" and (ec.get("pool") or {}).get("mode") == "waiting" and ec.get("containers") == [],
   "carol: no slot, WAITING with her position, no containers", ec.get("pool"))

print("\n[5] logs are filed under the leaseholder of THAT lease, never the next one")
lease1 = pool.desired()["slot1"]["lease"]
import base64  # noqa: E402
r = J(call("POST", "/api/autopilot/pool/logs", {"slot": "slot1", "lease": lease1, "kind": "worker",
                                               "b64": base64.b64encode(b"alice line 1\n").decode()}, token=M))
ck(r.get("ok"), "the current lease's log is accepted", r)
r = J(call("POST", "/api/autopilot/pool/logs", {"slot": "slot1", "lease": "000000000000", "kind": "worker",
                                               "b64": base64.b64encode(b"ghost\n").decode()}, token=M))
ck(not r.get("ok"), "a lease that is not current is refused", r)
r = J(call("POST", "/api/autopilot/pool/logs", {"slot": "slot1", "lease": lease1, "kind": "telegram", "b64": ""}, token=M))
ck(not r.get("ok"), "a kind a slot does not have (telegram) is refused", r)
ck(call("POST", "/api/autopilot/pool/logs", {"slot": "slot1", "lease": lease1, "kind": "worker", "b64": ""},
        token=pool.slot_token("slot1"))["status"] == 403, "a slot token cannot file logs (the agent uploads, with the master token)")
got = call("GET", "/api/admin/users/%s/logs/worker?tail=5000" % A, cookie=ADM)
ck(got["status"] == 200 and b"alice line 1" in got["body"], "the admin reads alice's worker log", got["body"][:80])
dl = call("GET", "/api/admin/users/%s/logs/worker" % A, cookie=ADM)
ck(b"alice line 1" in dl["body"], "...and downloads it whole")
ck(b"alice" not in call("GET", "/api/admin/users/%s/logs/worker" % B, cookie=ADM)["body"], "bob's worker log does not contain alice's lines")
ck(call("GET", "/api/admin/users/%s/logs/telegram" % A, cookie=ADM)["status"] == 404, "a log kind this user has no such of -> 404")
ck(call("GET", "/api/admin/users/%s/logs/models" % HIS, cookie=ADM)["status"] == 200, "his account serves his computed logs too")
pool.release_owner(A, "test: lease ends")
pool.wiped("slot1")
r = J(call("POST", "/api/autopilot/pool/logs", {"slot": "slot1", "lease": lease1, "kind": "worker",
                                               "b64": base64.b64encode(b"late\n").decode()}, token=M))
ck(not r.get("ok"), "after the lease ended, its old lease id files NOTHING", r)
ck(b"alice line 1" in call("GET", "/api/admin/users/%s/logs/worker" % A, cookie=ADM)["body"],
   "alice's logs stay readable after her slot was wiped")
s1 = [s for s in pool.fleet_view()["slots"] if s["slot"] == "slot1"][0]
ck(s1["owner"] == C, "the freed slot went to carol (the waitlist), so her logs will be filed under HER", s1)

print("\n[6] restart: the same mechanism, aimed at the slot the user HOLDS")
ck(call("POST", "/api/admin/users/%s/restart" % A, {"what": "worker"}, cookie=ADM)["status"] == 409,
   "a user who holds no slot: 409, nothing queued")
ck(call("POST", "/api/admin/users/%s/restart" % B, {"what": "reboot"}, cookie=ADM)["status"] == 400, "an unknown target is refused")
r = J(call("POST", "/api/admin/users/%s/restart" % B, {"what": "browser"}, cookie=ADM))
ck(r.get("ok") and r.get("what") == "slot2:browser", "bob's browser -> slot2:browser", r)
r2 = J(call("POST", "/api/admin/users/%s/restart" % HIS, {"what": "worker"}, cookie=ADM))
ck(r2.get("ok") and r2.get("what") == "worker", "his account -> his own stack's worker, a SEPARATE pending request", r2)
ck(pool.pending_restart() == {"id": r["id"], "what": "slot2:browser"}, "the host agent is handed the oldest one first")
pool.restarted(r["id"], True, "done")
ck(pool.pending_restart()["what"] == "worker", "then his")
pool.restarted(r2["id"], True, "")
r3 = J(call("POST", "/api/admin/users/%s/restart" % B, {"what": "all"}, cookie=ADM))
pool.release_owner(B, "test")
ck(pool.pending_restart() is None and pool.restart_view("slot2:").get("state") == "failed"
   and "no longer holds" in pool.restart_view("slot2:").get("out", ""),
   "bob let go of slot2 before the agent asked: the restart is CLOSED, never run on the next user's browser", pool.restart_view("slot2:"))
ck(pool.restart_view().get("what") == "worker", "his Job Scout's restart line still shows HIS stack only, not a slot's")

print("\n[7] the host agent: commands, parsing, and the idle branch")
import pool_agent as PA  # noqa: E402
ck(PA.restart_cmds("slot2:worker") == [PA.COMPOSE + ["up", "-d", "--no-deps", "--force-recreate", "jhw-slot2-worker"]],
   "slot2:worker -> recreate that slot's worker only")
ck(PA.restart_cmds("slot2:browser") == [["docker", "restart", "jhw-ap-slot2-browser"], ["docker", "restart", "jhw-ap-slot2-worker"]],
   "slot2:browser -> browser FIRST, then its worker (shared network namespace)")
ck(PA.restart_cmds("slotx:all") == [] and PA.restart_cmds("slot1:rm") == [] and PA.restart_cmds("../x:worker") == [],
   "anything else runs NOTHING")
ck(all("--remove-orphans" not in c for w in ("slot1:all", "all", "worker") for c in PA.restart_cmds(w)), "never --remove-orphans")
PS = "\n".join(json.dumps(x) for x in [
    {"Names": "jhw-ap-browser", "State": "running", "Status": "Up 2 hours", "Size": "12.3MB (virtual 1.2GB)"},
    {"Names": "jhw-ap-slot1-worker", "State": "exited", "Status": "Exited (1) 3 minutes ago", "Size": "0B (virtual 900MB)"},
    {"Names": "videodead-caddy-1", "State": "running", "Status": "Up", "Size": "1MB"}])
ST = json.dumps({"Name": "jhw-ap-browser", "CPUPerc": "12.34%", "MemUsage": "700MiB / 1.5GiB", "MemPerc": "45.6%",
                 "NetIO": "1MB / 2MB", "BlockIO": "0B / 0B", "PIDs": "40"})
IN = "/jhw-ap-browser|healthy|0|2026-12-15T07:00:00Z|1610612736\n/jhw-ap-slot1-worker|none|4|2026-12-15T06:00:00Z|536870912\n"


def fake(cmd, timeout=300):
    if cmd[:2] == ["docker", "ps"]:
        return 0, PS
    if cmd[:2] == ["docker", "stats"]:
        return 0, ST
    if cmd[:2] == ["docker", "inspect"]:
        return 0, IN
    if cmd[0] == "du":
        return 0, "2048\t" + cmd[-1]
    return 1, ""


m = PA.collect_metrics(run=fake)
byn = {c["name"]: c for c in m["containers"]}
b = byn.get("jhw-ap-browser") or {}
ck(set(byn) == {"jhw-ap-browser", "jhw-ap-slot1-worker"}, "only jhw-ap-* containers - never the neighbours (caddy)", list(byn))
ck(b.get("cpu_pct") == 12.3 and b.get("mem_mb") == 734.0 and b.get("mem_limit_mb") == 1610.6 and b.get("health") == "healthy"
   and b.get("disk_mb") == 12.3, "docker's own numbers parsed: CPU %, RAM used/limit (MB), health, disk written", b)
w = byn.get("jhw-ap-slot1-worker") or {}
ck(w.get("state") == "exited" and w.get("cpu_pct") is None and w.get("restarts") == 4, "a stopped one: state, restarts, no invented CPU", w)
_gl, _sv = getattr(PA.os, "getloadavg", None), getattr(PA.os, "statvfs", None)
for _n in ("getloadavg", "statvfs"):
    if hasattr(PA.os, _n):
        delattr(PA.os, _n)
try:
    _hw = PA.host_metrics()
finally:
    if _gl:
        PA.os.getloadavg = _gl
    if _sv:
        PA.os.statvfs = _sv
ck("load1" not in _hw and "disk_free_gb" not in _hw and "cpus" in _hw,
   "a host WITHOUT getloadavg/statvfs (Windows) leaves those fields out - unmeasured, never a crash, never 0", _hw)
m2 = PA.collect_metrics(run=lambda c, t=300: (1, "Cannot connect to the Docker daemon"))
ck(m2["containers"] == [] and m2["errors"], "docker unreachable = an empty list WITH the error, which the agent logs", m2["errors"])
ts = os.path.join(_TMP, "logs_ts")
posted = []
ck(PA.ship_logs({"slot1": {"state": "free", "lease": "x"}}, {}, run=fake, post=lambda *a: posted.append(a) or {"ok": True},
                now=1000.0, ts_path=ts) == [] and posted == [], "IDLE: no live slot -> nothing uploaded (and nothing crashes)")
ck(PA.ship_logs({"slot1": {"state": "active", "lease": "L1"}}, {}, run=fake, post=lambda *a: posted.append(a) or {"ok": True},
                now=1030.0, ts_path=ts) == [], "...and the next pass inside a minute does not upload either")
os.makedirs(os.path.join(_TMP, "twin", "slots", "slot1", "out", "logs"), exist_ok=True)
open(os.path.join(_TMP, "twin", "slots", "slot1", "out", "logs", "worker.log"), "w").write("w1\n")


def fake2(cmd, timeout=300):
    if cmd[:2] == ["docker", "inspect"] and "{{.State.Running}}" in cmd:
        return 0, "true"
    if cmd[:2] == ["docker", "logs"]:
        return 0, "chrome says hi\n"
    return fake(cmd, timeout)


sent = PA.ship_logs({"slot1": {"state": "active", "lease": "L1"}}, {}, run=fake2,
                    post=lambda p, body, env: posted.append((p, body)) or {"ok": True}, now=1100.0, ts_path=ts)
kinds = {b["kind"] for p, b in posted}
ck(sent and all(p == "/api/autopilot/pool/logs" and b["lease"] == "L1" and b["slot"] == "slot1" for p, b in posted)
   and {"worker", "chromium", "all"} <= kinds, "a live slot: its files and docker logs, each tagged with ITS lease", kinds)
ck(set(kinds) <= set(ap.SLOT_LOG_KINDS), "every kind the agent sends is one the server accepts (one list each side, asserted)", kinds)

print("\n[7b] a FRESH slot boots: kit first, then the profile, then the claim (it never asked for its kit)")
import types as _ty  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "agent", "flows"))
import autopilot_worker as W  # noqa: E402
_bd = tempfile.mkdtemp()
_saved = {k: getattr(W, k) for k in ("SLOT", "HOME_PROXY", "PROFILE", "OUT", "TOKEN", "call", "time", "threading",
                                     "learn_sync", "process_followups", "live_confirm", "postmortem", "report_home", "LOGS", "preflight")}
_calls, _sleeps = [], []


class _Stop(BaseException):
    pass


def _fake_call(path, body=None, timeout=60, raw=False, opener=None):
    _calls.append(path)
    if path.endswith("/worker/kit"):
        return {"owner": A, "lease": "L", "name": "Alice Example", "email": A, "resume": "Alice resume",
                "candidate_md": "# Alice\n## contact\n- email: %s\n" % A}
    if path.endswith("/worker/claim"):
        raise _Stop()
    return {}


def _sleep(s):
    _sleeps.append(s)
    if len(_sleeps) > 3:
        raise _Stop()


try:
    W.SLOT, W.HOME_PROXY, W.TOKEN = "slot1", "", "t" * 40
    W.PROFILE, W.OUT = os.path.join(_bd, "userdata", "candidate.md"), os.path.join(_bd, "out")
    os.makedirs(W.OUT)
    os.environ["JHW_DATA"] = os.path.join(_bd, "templates", "resume_data.json")   # the slot's own folders
    W.LOGS = os.path.join(W.OUT, "logs")
    W.call = _fake_call
    W.time = _ty.SimpleNamespace(time=time.time, sleep=_sleep, strftime=time.strftime, gmtime=time.gmtime)
    W.threading = _ty.SimpleNamespace(Thread=lambda *a, **k: _ty.SimpleNamespace(start=lambda: None))
    W.preflight = lambda *a, **k: ""              # its own suite: tests/test_plan_b.py
    W.learn_sync = W.process_followups = W.live_confirm = W.postmortem = W.report_home = (lambda *a, **k: 0)
    try:
        W.loop()
    except _Stop:
        pass
finally:
    for k, v in _saved.items():
        setattr(W, k, v)
ck(os.path.isfile(os.path.join(_bd, "userdata", "candidate.md")) and "/api/autopilot/worker/claim" in _calls
   and _calls.index("/api/autopilot/worker/kit") < _calls.index("/api/autopilot/worker/claim") and 300 not in _sleeps,
   "no candidate.md at boot: it fetches its kit, writes the profile and CLAIMS in its first pass - no 300 s sleep", (_calls, _sleeps))

print("\n[9] every user's OWN logs on Job Scout, the profile reset, carried jobs, the slow start")
D = "dave@example.org"
CD = session(D)
ap.start(D, [{"url": "https://jobs.lever.co/dave/1", "role": "PM", "company": "Dcorp"}])
ap.save_user_log(D, "engine", b"dave engine line\n")
ap.save_log("engine", b"HIS engine line\n")
r = call("GET", "/api/autopilot/logs/engine", cookie=CD)
ck(r["status"] == 200 and b"dave engine line" in r["body"] and b"HIS" not in r["body"], "a user's Engine button: THEIR log, never his", r["body"][:60])
ck(call("GET", "/api/autopilot/logs/engine", cookie=ADM)["body"].startswith(b"HIS"), "his own button still serves his stack")
ck(call("GET", "/api/autopilot/logs/tailscale", cookie=CD)["status"] == 404, "his-stack-only logs (tailscale) do not exist for a user")
ck(b"dave engine" in call("GET", "/api/autopilot/logs/engine?tail=2000", cookie=CD)["body"], "...and the live window reads the same")
import re as _re  # noqa: E402
_S = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
_uk = _re.search(r"const USER_LOG_KINDS = \[([^\]]*)\]", _S)
ck(_uk and sorted(_re.findall(r'"([a-z_]+)"', _uk.group(1))) == sorted(ap.USER_LOG_KINDS)
   and "(s.full ? MEMBER_LOGS : USER_LOGS).map(" in _S and "(s.main ? AP_LOGS : s.full ? MEMBER_LOGS : USER_LOGS)" in _S,
   "Job Scout offers a user exactly the server's USER_LOG_KINDS (download row AND live window)", _uk and _uk.group(1))
from app import profiles as _P, electronic_chat as _EC  # noqa: E402
_P.answer_bank(D, "full_name", "Dave Example")
_P.add_rule(D, "reject_language:french", "never French")
_EC.chat_add(D, "user", "hello")
with ap._lock, ap._con() as _c:
    _m0 = _c.execute("SELECT COUNT(*) FROM chat_msgs WHERE owner=?", (D,)).fetchone()[0]
ck(_P.state(D)["answered"] >= 1 and _P.rules(D) and _m0 == 1, "fixture: dave has an answer, a rule and a chat message")
ck(call("POST", "/api/admin/users/%s/reset-profile" % D, {}, cookie=CD)["status"] == 403, "a user cannot reset (admin only)")
ck(call("POST", "/api/admin/users/%s/reset-profile" % HIS, {}, cookie=ADM)["status"] == 403, "HIS account is never reset from here")
r = J(call("POST", "/api/admin/users/%s/reset-profile" % D, {}, cookie=ADM))
with ap._lock, ap._con() as _c:
    _msgs = _c.execute("SELECT COUNT(*) FROM chat_msgs WHERE owner=?", (D,)).fetchone()[0]
    _items = _c.execute("SELECT COUNT(*) FROM items WHERE owner=?", (D,)).fetchone()[0]
ck(r.get("ok") and r["state"]["answered"] == 0 and not r["state"]["complete"] and r["state"]["next"]
   and _P.rules(D) == [] and _msgs == 0 and _items == 1,
   "reset: 0 answers, no rules, no chat, the onboarding has a NEXT question again - his searches stay", (r.get("profile"), r.get("chat")))
ck("Dave Example" not in _P.render_candidate_md(D, D), "candidate.md is empty of him again (it is rendered from that store)")
s1 = ap.start(D, [{"url": "https://jobs.lever.co/dave/1", "role": "PM", "company": "Dcorp"},
                  {"url": "https://jobs.lever.co/dave/2", "role": "PM2", "company": "Dcorp"}], query="again")
ck(s1["carried"] == 1 and s1["queued"] == 2 and s1["duplicate"] == 0, "a second Start CARRIES the still-queued job in (not 'already done')", s1)
pool.acquire(D)
_v = pool.view(D)
ck(_v.get("mode") in ("slot", "waiting") and ("starting_s" in _v or _v.get("mode") == "waiting"), "the page knows how long a slot has been starting", _v)
ck("has been starting for" in _S and "Number(p.starting_s) > 300" in _S, "Job Scout says so after 5 minutes - a fault, not 'give it a minute'")
import autopilot_deploy as _AD  # noqa: E402
_b = _AD.BUILD_SH
_i0 = _b.index("up -d --no-deps --force-recreate jhw-autopilot")
_i1 = _b.index("jhw-ap-slot[0-9]+-worker", _i0)
ck(_i0 < _i1 < _b.index("sleep 20", _i1) and _b.index("docker ps --filter name=jhw-ap-", _i1) > _i1
   and "--profile pool up -d --no-deps --force-recreate" in _b and "--remove-orphans" not in _b,
   "the deploy recreates every EXISTING slot worker too (a leased slot ran the old code), never --remove-orphans")
# the shell's own mapping, run by bash only where a POSIX bash exists (on Windows `bash` is WSL's - not ours)
import shutil as _shf, subprocess as _sp  # noqa: E402
if os.name != "nt" and _shf.which("bash"):
    _m = _sp.run(["bash", "-c", "echo jhw-ap-slot2-worker | sed 's/^jhw-ap-/jhw-/'"], capture_output=True, text=True).stdout.strip()
    ck(_m == "jhw-slot2-worker" and _m in open(os.path.join(ROOT, "agent", "docker-compose.autopilot.yml")).read(),
       "container -> compose service name mapping is the real service", _m)
else:
    print("  SKIP the bash run of the slot-name mapping (no POSIX bash here); the CI gate runs it")

print("\n[8] the page")
U = open(os.path.join(ROOT, "frontend", "src", "pages", "Users.jsx"), encoding="utf-8").read()
ck(all(x in U for x in ('"/api/admin/fleet"', '"/electronic"', '"/logs/"', '"/restart"', "<Electronic email=", "<Fleet f=", "<Containers list=")),
   "the Users page renders the fleet, each user's Electronic, their logs and restart buttons")
ck("window.confirm(" in U, "a restart asks first (it interrupts that user's current form)")

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
