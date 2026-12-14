"""THE STANDBY POOL'S HOST AGENT - runs ON THE TWIN (systemd timer, every 30 s), never in a container.

jobhw.org decides who leases which slot (backend/app/pool.py); this script makes the twin match:

    starting/active -> the slot's browser + worker run, with that slot's OWN derived tokens
    wiping          -> containers removed, their volumes removed, the slot's folders deleted,
                       PROVEN gone, and only then `wiped` is reported (the slot may be reused)
    free            -> nothing of the slot exists; leftovers are wiped

It holds the master tokens (autopilot.env, root-only) because it must DERIVE each slot's own token;
the slot containers never see a master token. Asleep = the containers do not exist: zero CPU, zero RAM.
Every action is one JSON line on stdout (journald: `journalctl -u jhw-ap-pool`).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import shutil
import subprocess
import sys
import urllib.request

ROOT = os.getenv("JHW_AP_ROOT", "/opt/jhw-autopilot")
COMPOSE = ["docker", "compose", "-f", os.path.join(ROOT, "docker-compose.autopilot.yml"), "--profile", "pool"]
SLOT_DIRS = ("out", "userdata", "templates")


def log(**k):
    print(json.dumps(dict(k, svc="jhw-ap-pool")), flush=True)


def read_env(path: str) -> dict:
    out = {}
    try:
        for line in open(path, encoding="utf-8", errors="replace"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


def derive(master: str, label: str) -> str:
    """MUST equal backend/app/pool.py::_derived - asserted by tests/test_autopilot.py."""
    if len(master or "") < 24:
        return ""
    return hmac.new(master.encode(), label.encode(), hashlib.sha256).hexdigest()[:48]


def slot_env(env: dict, slot: str) -> str:
    """The ONLY secrets a slot gets: its own two derived tokens. No Telegram, no Tailscale, no ATS password."""
    api = env.get("JHW_AUTOPILOT_API", "https://jobhw.org")
    proxy = derive(env.get("AGENT_PROXY_TOKEN", ""), "proxy:" + slot)
    lines = {
        "AUTOPILOT_TOKEN": derive(env.get("AUTOPILOT_TOKEN", ""), "worker:" + slot),
        "AGENT_PROXY_TOKEN": proxy, "OPENAI_API_KEY": proxy,
        "JHW_AUTOPILOT_API": api, "JHW_PROXY_BASE": api + "/v1", "OPENAI_BASE_URL": api + "/v1",
        "AUTOPILOT_WORKER": slot + ":twin", "JHW_SLOT": slot, "JHW_ASK_CHANNEL": "bridge",
    }
    return "".join("%s=%s\n" % kv for kv in sorted(lines.items()))


def sh(cmd, timeout=300) -> tuple:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 99, "%s: %s" % (type(e).__name__, e)


def names(slot: str) -> tuple:
    return ("jhw-ap-%s-browser" % slot, "jhw-ap-%s-worker" % slot)


def services(slot: str) -> list:
    return ["jhw-%s-browser" % slot, "jhw-%s-worker" % slot]


def running(slot: str, run=sh) -> bool:
    rc, out = run(["docker", "inspect", "-f", "{{.State.Running}}", names(slot)[1]], 30)
    return rc == 0 and out.strip() == "true"


def leftovers(slot: str, run=sh) -> list:
    """What still exists of a slot: containers, volumes, non-empty folders. [] = proven clean."""
    left = []
    for n in names(slot):
        rc, _ = run(["docker", "inspect", n], 30)
        if rc == 0:
            left.append("container " + n)
    rc, out = run(["docker", "volume", "ls", "-q", "--filter", "label=com.docker.compose.volume=%s_profile" % slot], 30)
    left += ["volume " + v for v in out.split() if rc == 0]
    base = os.path.join(ROOT, "slots", slot)
    for d in SLOT_DIRS:
        p = os.path.join(base, d)
        if os.path.isdir(p) and os.listdir(p):
            left.append("files " + p)
    return left


def wipe(slot: str, run=sh) -> list:
    """Remove EVERYTHING of a slot, then measure. -> what is still left ([] = clean)."""
    run(COMPOSE + ["rm", "-sfv"] + services(slot), 180)
    for n in names(slot):
        run(["docker", "rm", "-fv", n], 60)
    rc, out = run(["docker", "volume", "ls", "-q", "--filter", "label=com.docker.compose.volume=%s_profile" % slot], 30)
    for v in (out.split() if rc == 0 else []):
        run(["docker", "volume", "rm", "-f", v], 60)
    base = os.path.join(ROOT, "slots", slot)
    for d in SLOT_DIRS + ("lease",):
        p = os.path.join(base, d)
        if os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
        elif os.path.exists(p):
            os.remove(p)
    left = leftovers(slot, run)
    log(evt="pool_wipe", slot=slot, clean=not left, left=left)
    return left


def prepare(slot: str, lease: str, env: dict) -> None:
    """Fresh folders for a NEW lease: the generic HTML templates only, never his resume_data.json."""
    base = os.path.join(ROOT, "slots", slot)
    for d in SLOT_DIRS:
        os.makedirs(os.path.join(base, d), exist_ok=True)
    os.makedirs(os.path.join(base, "out", "asks"), exist_ok=True)
    tsrc = os.path.join(ROOT, "templates")
    for f in os.listdir(tsrc) if os.path.isdir(tsrc) else []:
        if f.endswith(".html"):
            shutil.copy(os.path.join(tsrc, f), os.path.join(base, "templates", f))
    p = os.path.join(base, "slot.env")
    with open(p + ".part", "w", encoding="utf-8") as fh:
        fh.write(slot_env(env, slot))
    os.chmod(p + ".part", 0o600)
    os.replace(p + ".part", p)
    with open(os.path.join(base, "lease"), "w", encoding="utf-8") as fh:
        fh.write(lease)


def reconcile(desired: dict, env: dict, run=sh, post=None) -> list:
    """One pass. -> the actions taken (for the log and the tests)."""
    acts = []
    for slot, d in sorted((desired or {}).items()):
        if not str(slot).startswith("slot") or not str(slot)[4:].isdigit():
            continue
        st, lease = d.get("state"), str(d.get("lease") or "")
        base = os.path.join(ROOT, "slots", slot)
        try:
            have = open(os.path.join(base, "lease"), encoding="utf-8").read().strip()
        except OSError:
            have = ""
        if st in ("starting", "active"):
            if have and have != lease:
                left = wipe(slot, run)                  # a NEW lease never inherits the last one's slot
                acts.append(("wipe-before-new-lease", slot, not left))
                if left:
                    continue                            # not clean = not started for anybody
                have = ""
            if not have or not running(slot, run):
                prepare(slot, lease, env)
                rc, out = run(COMPOSE + ["up", "-d"] + services(slot), 600)
                acts.append(("start", slot, rc == 0))
                log(evt="pool_start", slot=slot, ok=rc == 0, out=out[-300:] if rc else "")
        elif st == "wiping":
            left = wipe(slot, run)
            ok = not left and bool((post or _post)("/api/autopilot/pool/wiped", {"slot": slot}, env).get("ok"))
            acts.append(("wipe", slot, ok))
        elif st == "free":
            if leftovers(slot, run):
                acts.append(("wipe-leftovers", slot, not wipe(slot, run)))
    return acts


# THE RESTART BUTTON (2026-12-14, his words: "make a restart button for those containers or processes").
# jobhw.org puts {"id", "what"} into /pool/desired; this agent - the only thing on the twin that runs as root
# with docker - executes it ONCE per id and reports the outcome. The main stack, never the pool profile, and
# never --remove-orphans (that would delete the slots and the neighbours).
MAIN = ["docker", "compose", "-f", os.path.join(ROOT, "docker-compose.autopilot.yml")]
RESTART_DONE = os.path.join(ROOT, "out", ".restarts_done.json")


def restart_cmds(what: str) -> list:
    if what == "worker":
        return [MAIN + ["up", "-d", "--no-deps", "--force-recreate", "jhw-autopilot"]]
    if what == "browser":
        # stagehand and the worker live in the browser's network namespace: browser FIRST (the watchdog's order)
        return [["docker", "restart", "jhw-ap-browser"], ["docker", "restart", "jhw-ap-stagehand", "jhw-ap-worker"]]
    if what == "all":
        return [MAIN + ["up", "-d", "--force-recreate"]]
    return []


def do_restart(req, env: dict, run=sh, post=None, done_path: str = "") -> tuple:
    """-> ('restart', what, ok) or None. Runs each id ONCE - the id is recorded BEFORE the docker commands,
    so a crash mid-restart never restarts the stack every 30 s."""
    if not isinstance(req, dict) or not req.get("id"):
        return None
    rid, what = str(req["id"])[:80], str(req.get("what") or "")
    path = done_path or RESTART_DONE
    try:
        done = json.load(open(path, encoding="utf-8"))
        done = done if isinstance(done, list) else []
    except (OSError, ValueError):
        done = []
    if rid in done:
        return None
    cmds = restart_cmds(what)
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        json.dump((done + [rid])[-50:], open(tmp, "w", encoding="utf-8"))
        os.replace(tmp, path)
    except OSError as e:
        log(evt="pool_restart", id=rid, result="could not record the id - not run", err=type(e).__name__)
        return None
    ok, out = bool(cmds), "" if cmds else "unknown restart '%s' - nothing run" % what
    for c in cmds:
        rc, o = run(c, 300)
        out += o
        ok = ok and rc == 0
        if rc != 0:
            break
    log(evt="pool_restart", id=rid, what=what, ok=ok, out=out[-300:])
    (post or _post)("/api/autopilot/pool/restarted", {"id": rid, "ok": ok, "out": out[-1500:]}, env)
    return ("restart", what, ok)


def _req(path: str, env: dict, body=None) -> dict:
    api = env.get("JHW_AUTOPILOT_API", "https://jobhw.org").rstrip("/")
    req = urllib.request.Request(api + path, data=json.dumps(body).encode() if body is not None else None,
                                 method="POST" if body is not None else "GET",
                                 headers={"Authorization": "Bearer " + env.get("AUTOPILOT_TOKEN", ""),
                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8", "replace") or "{}")


def _post(path: str, body: dict, env: dict) -> dict:
    try:
        return _req(path, env, body)
    except Exception as e:
        log(evt="pool_post_failed", path=path, err=type(e).__name__)
        return {}


def main() -> int:
    env = read_env(os.path.join(ROOT, "autopilot.env"))
    if not env.get("AUTOPILOT_TOKEN"):
        log(evt="pool_agent", result="no AUTOPILOT_TOKEN in autopilot.env - nothing done")
        return 0
    try:
        got = _req("/api/autopilot/pool/desired", env)
        desired = got.get("slots") or {}
    except Exception as e:
        # jobhw.org unreachable: change NOTHING - a running lease keeps running, nothing is wiped on a guess
        log(evt="pool_agent", result="jobhw.org unreachable, nothing changed", err=type(e).__name__)
        return 0
    a = do_restart(got.get("restart"), env)
    if a:
        log(evt="pool_action", action=a[0], slot=a[1], ok=a[2])
    for a in reconcile(desired, env):
        log(evt="pool_action", action=a[0], slot=a[1], ok=a[2])
    return 0


if __name__ == "__main__":
    sys.exit(main())
