"""THE STANDBY POOL (2026-12-13, his order): every feature for ANY user, on sleeping Chrome slots that are
WIPED between users. This suite proves the isolation by behaviour, not by reading the code:
whose jobs a slot can claim, what it can touch, who pays for its models, whose browser a session sees,
what the host agent deletes, and that nothing of a previous user survives into the next lease."""
import asyncio
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.join(ROOT, "agent"))
_TMP = tempfile.mkdtemp()
HIS = "owner@example.org"
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "autopilot.sqlite"),
                   "JHW_TRACKER_DB": os.path.join(_TMP, "tracker.sqlite"), "ALERTS_ENABLED": "0",
                   "SESSION_SECRET": "test-secret-not-used-in-prod", "AUTOPILOT_TOKEN": "m" * 40,
                   "AGENT_PROXY_TOKEN": "p" * 40, "AUTOPILOT_USERS": HIS, "AUTOPILOT_POOL": "1",
                   "AUTOPILOT_SLOTS": "2", "JHW_INTENTS": "0", "JHW_JEVSTEP": "0", "JHW_EGRESS_LOOKUP": "0",
                   "NOVNC_UPSTREAM": "http://10.114.0.3:9090"})

FAILS = []


def ck(cond, label, detail=""):
    print("  %s  %s%s" % ("ok  " if cond else "FAIL", label, ("   " + str(detail)[:200]) if detail != "" else ""), flush=True)
    if not cond:
        FAILS.append(label)


from app import autopilot as ap, pool, proxy, novnc  # noqa: E402
from app.main import app  # noqa: E402
from app import auth, users  # noqa: E402
import pool_agent as pa  # noqa: E402

proxy.AGENT_PROXY_TOKEN = "p" * 40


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
T1, T2 = pool.slot_token("slot1"), pool.slot_token("slot2")

print("\n[1] tokens: each slot has its OWN, derived; nobody holds another's")
ck(pool.identity("Bearer " + M) == "main" and pool.identity("Bearer " + T1) == "slot1" and pool.identity("Bearer " + T2) == "slot2"
   and pool.identity("Bearer " + "x" * 48) == "" and T1 != T2 and M not in (T1, T2), "master -> main, slot tokens -> their slot, junk -> refused")
ck(pa.derive(M, "worker:slot1") == T1 and pa.derive("p" * 40, "proxy:slot2") == pool.slot_proxy_token("slot2"),
   "the twin's host agent derives EXACTLY the tokens jobhw.org accepts (one formula, two homes, asserted equal)")
os.environ["AUTOPILOT_TOKEN"] = "short"
ck(pool.slot_token("slot1") == "", "an unset/short master gives NO slot token - never 'open'")
os.environ["AUTOPILOT_TOKEN"] = M

print("\n[2] leases: his stack, two slots, then a queue")
for who, n in ((A, 3), (B, 2), (C, 2)):
    jobs = [{"url": "https://jobs.lever.co/%s/%d" % (who.split("@")[0], i), "role": "PM %d" % i, "company": "Co%d" % i} for i in range(n)]
    ck(ap.start(who, jobs)["ok"], "%s can start a search of their own" % who)
ap.start(HIS, [{"url": "https://jobs.lever.co/his/1", "role": "Principal", "company": "Acme"}])
ra, rb, rc, rh = pool.acquire(A), pool.acquire(B), pool.acquire(C), pool.acquire(HIS)
ck((ra["slot"], rb["slot"], rc["slot"], rc["position"], rh["slot"]) == ("slot1", "slot2", "", 1, "main"),
   "his account -> his own stack; A -> slot1, B -> slot2, C waits as number 1", (ra, rb, rc, rh))

print("\n[3] a slot claims ONLY its leaseholder's jobs - decided by the token, not by the worker")
got = [J(call("POST", "/api/autopilot/worker/claim", {"worker": "slot1:twin"}, token=T1)).get("item") for _ in range(4)]
owners = {(g or {}).get("owner") for g in got if g}
ck(owners == {A} and sum(1 for g in got if g) == 3, "slot1 got A's 3 jobs and nothing else", owners)
ck(all((g or {}).get("route", "server") == "server" for g in got), "a slot's job never carries his home-IP route")
hisgot = J(call("POST", "/api/autopilot/worker/claim", {"worker": "twin"}, token=M)).get("item") or {}
ck(hisgot.get("owner") == HIS, "his worker claims only his jobs", hisgot.get("owner"))
ck(call("POST", "/api/autopilot/worker/claim", {"worker": "twin"}, token=T1)["status"] == 400
   and call("POST", "/api/autopilot/worker/claim", {"worker": "slot2:twin"}, token=T1)["status"] == 400,
   "a slot worker must carry ITS slot in its name (a release re-queues exactly its jobs)")
idle = J(call("POST", "/api/autopilot/worker/claim", {"worker": "slot1:twin"}, token=T1))
ck(idle.get("item") is None and "active campaigns" not in str(idle.get("idle")) and idle.get("route") == "server",
   "an idle slot learns nothing about other users (no counts) and never gets his route", idle)

print("\n[4] a slot cannot touch anyone else's item, nor anything that is his")
a_item = got[0]["id"]
b_item = J(call("POST", "/api/autopilot/worker/claim", {"worker": "slot2:twin"}, token=T2)).get("item", {}).get("id")
ck(call("POST", "/api/autopilot/worker/report", {"worker": "slot1:twin", "item": b_item, "state": "applied"}, token=T1)["status"] == 409
   and call("POST", "/api/autopilot/worker/confirm", {"worker": "slot1:twin", "item": b_item, "why": "x"}, token=T1)["status"] == 409
   and call("POST", "/api/autopilot/worker/report", {"worker": "slot1:twin", "item": hisgot["id"], "state": "applied"}, token=T1)["status"] == 409,
   "slot1 cannot report or confirm B's job, nor his")
ck(call("POST", "/api/autopilot/worker/report", {"worker": "slot1:twin", "item": a_item, "state": "working", "stage": "fetching"}, token=T1)["status"] == 200,
   "...but reports on its own leaseholder's job")
ck(all(call(m, pth, body, token=T1)["status"] == 403 for m, pth, body in (
        ("POST", "/api/autopilot/worker/logs", {"worker": "slot1:twin", "kind": "worker", "b64": ""}),
        ("GET", "/api/autopilot/worker/answers", None),
        ("POST", "/api/autopilot/worker/home", {"worker": "slot1:twin", "home": {"state": "on"}}),
        ("POST", "/api/autopilot/worker/baseline", {"worker": "slot1:twin", "kind": "resume", "name": "x.txt", "b64": ""}),
        ("GET", "/api/autopilot/pool/desired", None),
        ("POST", "/api/autopilot/pool/wiped", {"slot": "slot2"}))),
   "a slot token can never write his logs, read his learned answers, report his home IP, upload to his search, or run the pool")

print("\n[5] the kit: the leaseholder's own facts, nothing of his")
ap.set_baseline(A, ap.latest_campaign(A)["id"], "resume", "alice.pdf", "Alice Example\nSenior Analyst\n" + "Did things. " * 40)
kit = J(call("GET", "/api/autopilot/worker/kit", token=T1))
ck(kit.get("owner") == A and kit.get("name") == "Alice Example" and "Senior Analyst" in kit.get("resume", "")
   and HIS not in json.dumps(kit) and "Vainshtein" not in json.dumps(kit), "slot1's kit is Alice's resume and address - not one byte of his", kit.get("name"))
ck(call("GET", "/api/autopilot/worker/kit", token=M)["status"] == 403, "his worker never takes a kit (it reads his candidate.md)")

print("\n[6] the models: a slot spends its LEASEHOLDER's budget, never his")
ck(proxy._check_auth("Bearer " + pool.slot_proxy_token("slot1"), "165.245.244.174") == A
   and proxy._check_auth("Bearer " + "p" * 40, "165.245.244.174") == "proxy:165.245.244.174",
   "slot1's model calls are charged to Alice (per-user cap); his agent's stay 'proxy:<twin>'")
try:
    proxy._check_auth("Bearer " + "nope" * 12, "1.2.3.4")
    ck(False, "a wrong proxy token is refused")
except Exception as e:
    ck(getattr(e, "status_code", 0) == 401, "a wrong proxy token is refused", e)

print("\n[7] whose live browser a session sees")
ck(novnc.upstream_for(HIS) == "http://10.114.0.3:9090" and novnc.upstream_for(A) == "http://10.114.0.3:9091"
   and novnc.upstream_for(B) == "http://10.114.0.3:9092" and novnc.upstream_for(C) == "",
   "his session -> his Chrome; Alice -> slot1's; Bob -> slot2's; Carol (queued) -> none")
# 2026-12-15: a pool user now HAS log buttons - for THEIR OWN slot's logs (tests/test_fleet.py [9]). What stays
# his alone is his stack's logs: a pool user asking for one of those (telegram) gets nothing.
ck(call("GET", "/novnc/live", cookie=session(C))["status"] == 403 and call("GET", "/api/autopilot/logs/telegram", cookie=session(A))["status"] == 404
   and call("POST", "/api/autopilot/route", {"mode": "home"}, cookie=session(A))["status"] == 403,
   "a pool user gets no browser while queued, never his logs, never his home-IP switch")
st = J(call("GET", "/api/autopilot/status", cookie=session(A)))
ck(st.get("pool", {}).get("slot") == "slot1" and "home" not in st and all(str(w["name"]).startswith("slot1:") for w in st.get("workers", [])),
   "Alice's page: her slot, her worker only, no home bridge", st.get("pool"))

print("\n[8] PAUSE = the slot is wiped before anyone else gets it")
cpa = ap.latest_campaign(A)["id"]
ck(call("POST", "/api/autopilot/campaign/%s/pause" % cpa, {}, cookie=session(A))["status"] == 200, "Alice pauses")
d = pool.desired()
ck(d["slot1"]["state"] == "wiping" and pool.owner_for("slot1") == "", "slot1 goes to WIPING - it serves nobody", d["slot1"])
with ap._con() as c:
    left = c.execute("SELECT COUNT(*) FROM items WHERE owner=? AND state='working'", (A,)).fetchone()[0]
ck(left == 0, "Alice's in-flight jobs are back in HER queue, not lost and not on the slot")
ck(J(call("POST", "/api/autopilot/worker/claim", {"worker": "slot1:twin"}, token=T1)).get("item") is None
   and call("GET", "/api/autopilot/worker/kit", token=T1)["status"] == 200 and not J(call("GET", "/api/autopilot/worker/kit", token=T1)).get("owner"),
   "a wiping slot gets no job and no kit")
ck(pool.view(C)["mode"] == "waiting", "Carol still waits: a slot is never reused before the wipe is CONFIRMED")
ck(J(call("POST", "/api/autopilot/pool/wiped", {"slot": "slot1"}, token=M)).get("ok") and pool.view(C).get("slot") == "slot1",
   "after the host agent confirms the wipe, Carol gets slot1")
ck(call("POST", "/api/auth/logout", {}, cookie=session(B))["status"] == 200 and pool.desired()["slot2"]["state"] == "wiping",
   "LOG OUT wipes Bob's slot too")

print("\n[9] the host agent: what a wipe deletes, and that it is MEASURED before it is reported")
_root = tempfile.mkdtemp()
pa.ROOT = _root
pa.COMPOSE = ["docker", "compose", "-f", "x.yml", "--profile", "pool"]
os.makedirs(os.path.join(_root, "templates"))
open(os.path.join(_root, "templates", "resume.html"), "w").write("<html/>")
open(os.path.join(_root, "templates", "resume_data.json"), "w").write('{"basics": {"name": "HIS NAME"}}')
calls, world = [], {"containers": set(), "volumes": set()}


def fake(cmd, timeout=0):
    calls.append(cmd)
    if cmd[:2] == ["docker", "inspect"]:
        n = cmd[-1]
        return (0, "true") if n in world["containers"] else (1, "No such object")
    if cmd[:3] == ["docker", "volume", "ls"]:
        return 0, "\n".join(sorted(v for v in world["volumes"] if cmd[-1].split("=")[-1].split("_")[0] in v))
    if cmd[:3] == ["docker", "volume", "rm"]:
        world["volumes"].discard(cmd[-1])
    if cmd[:3] == ["docker", "rm", "-fv"]:
        world["containers"].discard(cmd[-1])
    if "up" in cmd:
        world["containers"].update({"jhw-ap-slot1-browser", "jhw-ap-slot1-worker"})
        world["volumes"].add("jhw-autopilot_slot1_profile")
    return 0, ""


env = {"AUTOPILOT_TOKEN": M, "AGENT_PROXY_TOKEN": "p" * 40, "TELEGRAM_BOT_TOKEN": "tg-secret", "TS_AUTHKEY": "ts-secret",
       "JHW_ATS_PASSWORD": "his-pass", "JHW_AUTOPILOT_API": "https://jobhw.org"}
acts = pa.reconcile({"slot1": {"state": "starting", "lease": "L1"}}, env, run=fake)
senv = open(os.path.join(_root, "slots", "slot1", "slot.env")).read()
ck(acts == [("start", "slot1", True)] and "AUTOPILOT_TOKEN=%s" % T1 in senv and "JHW_SLOT=slot1" in senv,
   "a lease STARTS the slot with its own derived token", acts)
ck(not any(x in senv for x in (M, "p" * 40 + "\n", "tg-secret", "ts-secret", "his-pass", "TELEGRAM", "TS_AUTHKEY", "JHW_ATS_PASSWORD")),
   "the slot's env holds NONE of his secrets: no master token, Telegram, Tailscale or ATS password")
ck(os.listdir(os.path.join(_root, "slots", "slot1", "templates")) == ["resume.html"],
   "the slot gets the generic HTML templates - never his resume_data.json")
open(os.path.join(_root, "slots", "slot1", "out", "memory.sqlite"), "w").write("alice's learned answers")
open(os.path.join(_root, "slots", "slot1", "userdata", "candidate.md"), "w").write("Alice")
pa._posted = []
acts = pa.reconcile({"slot1": {"state": "wiping", "lease": "L1"}}, env, run=fake,
                    post=lambda p, b, e: pa._posted.append(b) or {"ok": True})
base = os.path.join(_root, "slots", "slot1")
ck(acts == [("wipe", "slot1", True)] and pa._posted == [{"slot": "slot1"}] and not world["containers"] and not world["volumes"]
   and not any(os.path.exists(os.path.join(base, d)) for d in ("out", "userdata", "templates", "lease")),
   "WIPE removes the containers, the browser-profile volume, every folder and the lease - THEN reports it", (acts, world))
world["volumes"].add("jhw-autopilot_slot1_profile")                 # a volume that will not die
_orig_fake = fake


def stuck(cmd, timeout=0):
    if cmd[:3] == ["docker", "volume", "rm"]:
        calls.append(cmd)
        return 1, "volume is in use"
    return _orig_fake(cmd, timeout)


pa._posted = []
acts = pa.reconcile({"slot1": {"state": "wiping", "lease": "L1"}}, env, run=stuck, post=lambda p, b, e: pa._posted.append(b) or {"ok": True})
ck(acts == [("wipe", "slot1", False)] and pa._posted == [], "a wipe that LEFT something is NOT reported - the slot stays out of service", acts)
world["volumes"].clear()
pa.reconcile({"slot1": {"state": "starting", "lease": "L1"}}, env, run=fake)
open(os.path.join(base, "out", "memory.sqlite"), "w").write("previous user")
acts = pa.reconcile({"slot1": {"state": "starting", "lease": "L2"}}, env, run=fake)
ck(acts[0] == ("wipe-before-new-lease", "slot1", True) and acts[-1][0] == "start" and not os.path.exists(os.path.join(base, "out", "memory.sqlite")),
   "a NEW lease on a slot still holding the last one's files is wiped FIRST, then started", acts)

print("\n[10] the slot worker: one person per container life")
import autopilot_worker as w  # noqa: E402
_d = tempfile.mkdtemp()
o, u, t = (os.path.join(_d, x) for x in ("out", "ud", "tpl"))
os.makedirs(o)
r1 = w.write_kit({"owner": A, "name": "Alice Example", "email": A, "resume": "Alice resume"}, out=o, userdata=u, templates=t)
cand = open(os.path.join(u, "candidate.md")).read()
r2 = w.write_kit({"owner": A, "name": "Alice Example", "email": A, "resume": "Alice resume"}, out=o, userdata=u, templates=t)
r3 = w.write_kit({"owner": B, "name": "Bob", "email": B, "resume": "Bob resume"}, out=o, userdata=u, templates=t)
ck((r1, r2, r3) == ("written", "same", "refused") and "Alice resume" in cand and "Bob" not in open(os.path.join(u, "candidate.md")).read(),
   "the kit is written once; a DIFFERENT user in the same container is refused (the worker then exits)", (r1, r2, r3))
_old = (w.SLOT, w.HOME_PROXY)
# 24 Dec 2026: tell() keeps the words of a day in OUT. OUT was the default folder here, so the FIRST ship of a day passed and the
# second one on the same PC failed on "not sent twice". A test writes into its own folder, never into the machine's.
_old_told, w.TOLD_FILE = w.TOLD_FILE, os.path.join(_d, "told.json")
w.SLOT, w.HOME_PROXY = "slot1", ""
_sent = []
_orig_call_quiet = w.call_quiet
w.call_quiet = lambda *a, **k: _sent.append(a) or {}
_fake_ask = type(sys)("ask")


async def _notify(text):
    _sent.append(("telegram", text))
_fake_ask.notify = _notify
_saved_ask = sys.modules.get("ask")
sys.modules["ask"] = _fake_ask
try:
    w.report_home()
    w.tell("APPLIED: x")
    _slot_sent = list(_sent)
    w.SLOT = ""
    w.tell("APPLIED: y")                                      # control: his worker DOES message
    # rewritten 27 Dec 2026: a pool user heard nothing at all. Never HIS Telegram still holds; the line goes to that user's own chat on the site
    ck([x[0] for x in _slot_sent] == ["/api/electronic-chat/worker/say"] and _slot_sent[0][1]["text"] == "APPLIED: x" and _sent[1:] == [("telegram", "APPLIED: y")] and (setattr(w, "SLOT", "slot1") or True)
       and w.ask_baseline_once({"campaign": "c"}) is False,
       "a slot never reports his home bridge, never messages Telegram, never asks his bot for a baseline (his worker does message)", _sent)
finally:
    w.SLOT, w.HOME_PROXY = _old
    w.TOLD_FILE = _old_told
    w.call_quiet = _orig_call_quiet
    if _saved_ask is not None:
        sys.modules["ask"] = _saved_ask
    else:
        sys.modules.pop("ask", None)
src = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
ck('HOME_PROXY = "" if SLOT else' in src and "if not SLOT:                                  # a slot never writes into HIS log store" in src,
   "WIRED: no home IP and no log uploads in a slot")

print("\n[11] the twin: two sleeping slots, none of his mounts")
import yaml  # noqa: E402
cp = yaml.safe_load(open(os.path.join(ROOT, "agent", "docker-compose.autopilot.yml"), encoding="utf-8"))
sv = cp["services"]
slots = [n for n in sv if n.startswith("jhw-slot")]
ck(len(slots) == 4 and all(sv[n].get("profiles") == ["pool"] for n in slots), "4 slot services (2 x browser+worker), all behind profile 'pool' - asleep until leased", slots)
mounts = [v for n in slots for v in sv[n].get("volumes", [])]
ck(not any(v.startswith(("./userdata", "./templates", "./out:", "./out/")) for v in mounts)
   and not any("autopilot.env" in str(sv[n].get("env_file", "")) for n in slots),
   "no slot mounts his candidate.md, templates or out/, and none reads autopilot.env")
ck(all(sv[n].get("mem_limit") and sv[n].get("healthcheck") for n in slots)
   and all(p.startswith(("127.0.0.1:", "${AP_PRIVATE_IP")) for n in slots for p in sv[n].get("ports", [])),
   "every slot is capped, health-checked, and never published on 0.0.0.0")
dep = open(os.path.join(ROOT, "autopilot_deploy.py"), encoding="utf-8").read()
ck('"pool_agent.py"' in dep and "jhw-ap-pool.timer" in dep and "ap_pool_ready" in dep, "the deploy ships the agent, arms its timer, and the gate checks it")

print("\n[12] the restart button: the host agent runs it ONCE per id, browser before what lives in its netns")
_d12 = tempfile.mkdtemp(); _done12 = os.path.join(_d12, "done.json")
_runs12, _posts12 = [], []
_run12 = lambda c, to=300: _runs12.append(c) or (0, "restarted\n")  # noqa: E731
_post12 = lambda path, body, env: _posts12.append((path, body)) or {"ok": True}  # noqa: E731
_a12 = pa.do_restart({"id": "r1", "what": "browser"}, {}, run=_run12, post=_post12, done_path=_done12)
ck(_a12 == ("restart", "browser", True) and _runs12 == [["docker", "restart", "jhw-ap-browser"],
                                                       ["docker", "restart", "jhw-ap-stagehand", "jhw-ap-worker"]],
   "browser: the browser first, then stagehand + worker (they live in its network namespace)", _runs12)
ck(_posts12 and _posts12[0][0] == "/api/autopilot/pool/restarted" and _posts12[0][1]["id"] == "r1" and _posts12[0][1]["ok"] is True,
   "the outcome is reported to jobhw.org with its id", _posts12)
_n12 = len(_runs12)
ck(pa.do_restart({"id": "r1", "what": "browser"}, {}, run=_run12, post=_post12, done_path=_done12) is None and len(_runs12) == _n12,
   "the SAME id is never run twice (the agent runs every 30 s)")
pa.do_restart({"id": "r2", "what": "worker"}, {}, run=_run12, post=_post12, done_path=_done12)
pa.do_restart({"id": "r3", "what": "all"}, {}, run=_run12, post=_post12, done_path=_done12)
ck(_runs12[-2][-4:] == ["up", "-d", "--no-deps", "--force-recreate"] + [] or _runs12[-2][-5:] == ["up", "-d", "--no-deps", "--force-recreate", "jhw-autopilot"],
   "worker: only the worker is recreated", _runs12[-2])
ck(_runs12[-1][-3:] == ["up", "-d", "--force-recreate"] and "--profile" not in _runs12[-1] and not any("--remove-orphans" in c for c in _runs12),
   "all: the main stack is recreated - never the pool profile, never --remove-orphans", _runs12[-1])
_f12 = lambda c, to=300: (1, "Error: no such container")  # noqa: E731
_posts12.clear()
ck(pa.do_restart({"id": "r4", "what": "worker"}, {}, run=_f12, post=_post12, done_path=_done12) == ("restart", "worker", False)
   and _posts12[-1][1]["ok"] is False and "no such container" in _posts12[-1][1]["out"], "a failed restart is reported as failed, with docker's words")
_u12 = []
_slow12 = lambda c, to=300: _u12.append(c) or ((1, "dependency failed to start: container jhw-ap-browser is unhealthy") if len(_u12) == 1 else (0, "up\n"))  # noqa: E731
ck(pa.do_restart({"id": "r6", "what": "all"}, {}, run=_slow12, post=_post12, done_path=_done12) == ("restart", "all", True)
   and _u12[1] == ["docker", "restart", "jhw-ap-browser"] and _u12[2][-2:] == ["up", "-d"], "a slow browser: it alone once more, then what is not up yet", _u12)
_u12.clear()
_dead12 = lambda c, to=300: _u12.append(c) or (1, "container jhw-ap-browser is unhealthy")  # noqa: E731
ck(pa.do_restart({"id": "r7", "what": "all"}, {}, run=_dead12, post=_post12, done_path=_done12) == ("restart", "all", False) and len(_u12) == 3, "a dead one is reported as failed, after one retry", _u12)
ck(pa.do_restart({"id": "r5", "what": "rm -rf"}, {}, run=_run12, post=_post12, done_path=_done12) == ("restart", "rm -rf", False)
   and pa.do_restart(None, {}, run=_run12, post=_post12, done_path=_done12) is None,
   "an unknown 'what' runs nothing; no request does nothing")
_src12 = open(os.path.join(ROOT, "agent", "pool_agent.py"), encoding="utf-8").read().split("def main()", 1)[1]
ck("do_restart(got.get(\"restart\"), env)" in _src12, "WIRED: every pass reads 'restart' from /pool/desired and runs it")

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
