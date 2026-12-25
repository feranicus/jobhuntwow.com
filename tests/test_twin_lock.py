"""ONE LOCK FOR THE TWIN, TAKEN BY BOTH THINGS THAT REBOOT IT (2026-12-12).

GitHub's pipeline (staging job) and the operator's `python ship.py` both deploy and REBOOT the twin.
Only the pipeline took /opt/jobhuntwow/.staging.lock, so a local ship rebooted the twin at 21:21:46
in the middle of the pipeline's pre-reboot pass (ssh rc=255, 10 checks never reported) and the panel
halted a release with nothing wrong in it - and the pipeline's reboot did the same to local ships.
Offline: no ssh, no network. Every assertion reads the AST (comments cannot satisfy it) or RUNS code.
"""
import ast
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


import teamlock  # noqa: E402

src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
tree = ast.parse(src)
fns = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}


def calls(node):
    out = []
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = n.func
            out.append((f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else "?", n.lineno))
    return out


print("[twin lock] one lock, both rebooters")
main = fns.get("main")
rest = fns.get("_ship_rest")
ck(main is not None and rest is not None, "ship.py has main() and _ship_rest()")
mc = calls(main)
take = [ln for n, ln in mc if n == "_twin_lock_take"]
run_rest = [ln for n, ln in mc if n == "_ship_rest"]
git_in_main = [ln for n, ln in mc if n == "do_git"]
ck(take and run_rest and take[0] < run_rest[0],
   "main() takes the twin lock BEFORE the push/stage/deploy (all of it lives in _ship_rest)", (take, run_rest))
ck(not git_in_main, "the push is not in main() any more - it cannot run outside the lock", git_in_main)
tries = [n for n in ast.walk(main) if isinstance(n, ast.Try) and n.finalbody]
ck(any(any(c == "_twin_lock_release" for c, _ in calls(ast.Module(body=t.finalbody, type_ignores=[])))
       and any(c == "_ship_rest" for c, _ in calls(ast.Module(body=t.body, type_ignores=[]))) for t in tries),
   "the lock is released in a FINALLY around _ship_rest - a red gate or a crash still frees the twin")
rc = {n for n, _ in calls(rest)}
for need in ("do_git", "do_stage", "stage", "do_deploy", "worker_reached_production"):
    ck(need in rc, "every twin-touching step runs INSIDE the lock: %s" % need)

# BEHAVIOUR: the lock ship.py asks for is THE twin lock, with the long staleness, on the twin's host
import ship  # noqa: E402
got = {}


def fake_wait(owner, runner, lock=None, stale_s=None, wait_s=0, say=print, **k):
    got.update(lock=lock, stale=stale_s, wait=wait_s, owner=owner)
    return True, {"RESULT": "acquired"}


released = {}
real_wait, real_rel, real_rf = teamlock.wait_acquire, teamlock.release, teamlock.runner_for
teamlock.wait_acquire = fake_wait
teamlock.release = lambda owner, runner, force=False, lock=None: released.update(lock=lock, owner=owner) or {"RESULT": "released"}
teamlock.runner_for = lambda host: ("runner-for", host)
# THE CI GATE RUNS WITH SHIP_GATES_OFFLINE=1 (Dockerfile.ci) - which correctly makes ship.py skip the
# lock. Measuring the ONLINE behaviour needs it unset HERE; the offline rule is asserted separately.
# (2026-12-12: this suite was green on his PC and red in `quality-and-secrets` for exactly this.)
_offline = os.environ.pop("SHIP_GATES_OFFLINE", None)
try:
    A = types.SimpleNamespace(no_stage=False)
    tw = ship._twin_lock_take(A)
    import estate
    ck(got.get("lock") == teamlock.TWIN_LOCK, "ship.py asks for THE twin lock (teamlock.TWIN_LOCK)", got.get("lock"))
    ck(got.get("stale") == teamlock.TWIN_STALE_S, "...with the twin's 90-minute staleness", got.get("stale"))
    ck(tw and tw[0] == ("runner-for", estate.staging_host()), "...on the TWIN's host, never production's", tw and tw[0])
    ck(got.get("wait", 0) > 0, "...and it WAITS for a pipeline that holds it", got.get("wait"))
    ship._twin_lock_release(tw)
    ck(released.get("lock") == teamlock.TWIN_LOCK and released.get("owner") == got.get("owner"),
       "release frees the same lock, as the same owner", released)
    got.clear()
    ck(ship._twin_lock_take(types.SimpleNamespace(no_stage=True)) is None and not got,
       "--no-stage touches no twin and takes no lock")
    os.environ["SHIP_GATES_OFFLINE"] = "1"
    got.clear()
    ck(ship._twin_lock_take(A) is None and not got, "the offline CI gate (no network) never asks for the lock")
    os.environ.pop("SHIP_GATES_OFFLINE", None)
    teamlock.wait_acquire = lambda *x, **k: (False, {"RESULT": "held", "HOLDER": "github-actions/x/1"})
    try:
        ship._twin_lock_take(A)
        ck(False, "a twin still busy after the wait STOPS the ship before the push")
    except SystemExit as e:
        ck("github-actions/x/1" in str(e), "a twin still busy after the wait STOPS the ship before the push, naming the holder", str(e)[:90])
    teamlock.wait_acquire = lambda *x, **k: (_ for _ in ()).throw(OSError("ssh down"))
    ck(ship._twin_lock_take(A) is None, "an unreachable twin fails OPEN (out loud), it never blocks a ship")
finally:
    teamlock.wait_acquire, teamlock.release, teamlock.runner_for = real_wait, real_rel, real_rf
    if _offline is not None:
        os.environ["SHIP_GATES_OFFLINE"] = _offline

# THE PIPELINE TAKES THE SAME LOCK, AND WAITS
import yaml  # noqa: E402
wf = yaml.safe_load(open(os.path.join(ROOT, ".github", "workflows", "pipeline.yml"), encoding="utf-8"))
st = wf["jobs"]["staging"]
acq = [s for s in st["steps"] if "teamlock.py --acquire" in str(s.get("run", ""))]
ck(len(acq) == 1, "the pipeline's staging job takes a lock exactly once", len(acq))
if acq:
    env = dict(st.get("env") or {}, **(acq[0].get("env") or {}))
    ck(env.get("DEPLOY_LOCK") == teamlock.TWIN_LOCK, "...the SAME path ship.py takes (one home: teamlock.TWIN_LOCK)", env.get("DEPLOY_LOCK"))
    ck("--wait" in acq[0]["run"], "...and WAITS for a local ship instead of failing on it", acq[0]["run"])
    ck(str(env.get("DEPLOY_LOCK_STALE_S")) == str(teamlock.TWIN_STALE_S),
       "...with the same staleness, so CI never breaks a long local ship's lock at 45 min", env.get("DEPLOY_LOCK_STALE_S"))
    import re
    w = re.search(r"--wait\s+(\d+)", acq[0]["run"])
    ck(w and int(st["timeout-minutes"]) * 60 > int(w.group(1)) + 1200,
       "the job's timeout leaves >= 20 min for the gate after the longest wait", (st["timeout-minutes"], w and w.group(1)))

import re  # noqa: E402
# 2026-12-20 run #80: the PRODUCTION job failed in 3 s on a lock his herkos.net ship held - it must WAIT too
pr = wf["jobs"]["production"]
pacq = [s_ for s_ in pr["steps"] if "teamlock.py --acquire" in str(s_.get("run", ""))]
pw = re.search(r"--wait\s+(\d+)", pacq[0]["run"]) if pacq else None
ck(pw and int(pw.group(1)) >= teamlock.STALE_S,
   "the production job WAITS for a held droplet lock, at least as long as a lock takes to go stale", pacq and pacq[0]["run"])
ck(pw and int(pr["timeout-minutes"]) * 60 > int(pw.group(1)) + 600,
   "...and its timeout leaves >= 10 min for the deploy after the longest wait", (pr.get("timeout-minutes"), pw and pw.group(1)))

gi = open(os.path.join(ROOT, "tests", "test_gate_integrity.py"), encoding="utf-8").read()
ck("ship._twin_lock_take = lambda a: None" in gi,
   "the suite that RUNS ship.main() stubs the lock - a test must never take the real twin's lock")
ck("_apd_snap.snapshot = lambda" in gi,
   "...and stubs the twin snapshot - a test must never ssh the twin from his PC")

# 2026-12-14: his own ship's lock (feran@perseus1, release came back 'unknown') made the NEXT ship
# wait 12 minutes on ITSELF. The REAL acquire script, run by bash on a temp dir: the same owner takes
# it over at once when ship.py asks (own_takeover), nobody else does, and the default is unchanged.
ck("own_takeover=True" in open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read(),
   "ship.py's twin lock asks for own_takeover")
import shutil as _shl, subprocess as _spl, tempfile as _tfl  # noqa: E402
if os.name != "nt" and _shl.which("bash"):
    def _acq(holder, me, own):
        d = _tfl.mkdtemp()
        lk = os.path.join(d, "l")
        os.mkdir(lk)
        open(os.path.join(lk, "owner"), "w").write(holder)
        open(os.path.join(lk, "started"), "w").write("%d\n" % int(__import__("time").time()))
        sc = teamlock._ACQUIRE % {"lock": lk, "owner": me, "stale": 5400, "own": own}
        r = _spl.run(["bash", "-s"], input=sc, capture_output=True, text=True)
        return teamlock._parse(r.stdout), open(os.path.join(lk, "owner")).read()
    i1, o1 = _acq("feran@perseus1", "feran@perseus1", "1")
    ck(i1.get("RESULT") == "acquired" and i1.get("TOOKOVER") == "1" and o1 == "feran@perseus1",
       "a fresh lock held by THIS owner is taken over at once when asked", i1)
    i2, _ = _acq("github-actions/r/1", "feran@perseus1", "1")
    ck(i2.get("RESULT") == "held", "a lock held by ANYONE else is still waited for", i2)
    i3, _ = _acq("feran@perseus1", "feran@perseus1", "0")
    ck(i3.get("RESULT") == "held", "without own_takeover (CI, the deploy lock) the old rule stands", i3)
else:
    print("  SKIP the bash run of _ACQUIRE (no POSIX bash here); the CI gate runs it")

# 2026-12-20: ONE rc=255 at lock time failed OPEN, the push started the pipeline, the pipeline took the
# lock nobody held and rebooted the twin under this ship (boot_id "CHANGED AGAIN"), and this ship's
# reboot cut the pipeline's pre-reboot pass (4 NO-GO). An UNKNOWN is now retried, and if it stays
# unknown the lock is taken again BEFORE the first twin step - the pipeline needs minutes to get there.
_offline = os.environ.pop("SHIP_GATES_OFFLINE", None)
_rs, _rf = ship._LOCK_RETRY_S, teamlock.runner_for
ship._LOCK_RETRY_S = 0
teamlock.runner_for = lambda host: ("runner-for", host)
try:
    seq = [{"RESULT": "unknown", "RC": "255"}, {"RESULT": "acquired"}]
    teamlock.wait_acquire = lambda *x, **k: (True, seq.pop(0))
    ship._TWIN.update(pending=False, retaken=None)
    tw = ship._twin_lock_take(types.SimpleNamespace(no_stage=False))
    ck(tw is not None and not seq and not ship._TWIN["pending"],
       "an UNANSWERED lock check is asked again, and the second answer is used", (tw, seq))
    teamlock.wait_acquire = lambda *x, **k: (True, {"RESULT": "unknown", "RC": "255"})
    tw = ship._twin_lock_take(types.SimpleNamespace(no_stage=False))
    ck(tw is None and ship._TWIN["pending"], "still unanswered -> fails OPEN for now, but marked PENDING", ship._TWIN)
    teamlock.wait_acquire = lambda *x, **k: (True, {"RESULT": "acquired"})
    ok = ship._twin_lock_retake(types.SimpleNamespace(no_stage=False))
    ck(ok and ship._TWIN["retaken"] is not None and not ship._TWIN["pending"],
       "...and is TAKEN before the first twin step, so the pipeline finds it held and waits", ship._TWIN)
    ship._TWIN.update(pending=True, retaken=None)
    teamlock.wait_acquire = lambda *x, **k: (False, {"RESULT": "held", "HOLDER": "github-actions/x/2"})
    ck(ship._twin_lock_retake(types.SimpleNamespace(no_stage=False)) is False,
       "if the pipeline got there first and does not finish, this ship does NOT touch the twin")
finally:
    ship._LOCK_RETRY_S, teamlock.runner_for = _rs, _rf
    teamlock.wait_acquire = real_wait
    ship._TWIN.update(pending=False, retaken=None)
    if _offline is not None:
        os.environ["SHIP_GATES_OFFLINE"] = _offline
rest_calls = calls(fns["_ship_rest"])
rt = [ln for n, ln in rest_calls if n == "_twin_lock_retake"]
first_twin = [ln for n, ln in rest_calls if n in ("snapshot", "do_stage", "stage")]
ck(rt and first_twin and min(rt) < min(first_twin),
   "_ship_rest retakes a pending lock BEFORE the snapshot, the gate and the autopilot gate", (rt, first_twin))
fin = [t for t in ast.walk(fns["main"]) if isinstance(t, ast.Try) and t.finalbody]
ck(any("retaken" in ast.unparse(ast.Module(body=t.finalbody, type_ignores=[])) for t in fin),
   "main()'s finally releases a lock taken LATE too, not only the one taken before the push")

print("-" * 70)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
