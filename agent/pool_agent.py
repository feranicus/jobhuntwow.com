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
        "JHW_VAULT_REMOTE": "1",            # the leaseholder's ATS accounts live in THEIR vault on jobhw.org
    }
    if env.get("JHW_HOME_PROXY"):           # only the ADDRESS of the bridge, no key. The worker uses it when the website says its user is a member
        lines["JHW_SLOT_HOME_PROXY"] = env["JHW_HOME_PROXY"]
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
    os.makedirs(os.path.join(base, "out", "route"), exist_ok=True)      # mounted into the slot's browser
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


def old_env(slot: str, env: dict) -> bool:
    """A release changed what a slot is told: a running lease gets it too, once."""
    try:
        with open(os.path.join(ROOT, "slots", slot, "slot.env"), encoding="utf-8") as fh:
            return fh.read() != slot_env(env, slot)
    except OSError:
        return False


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
            if not have or not running(slot, run) or old_env(slot, env):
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
    # ONE USER'S SLOT (2026-12-15, the admin Users page): slotN:worker|browser|all. The slot worker lives in its
    # browser's network namespace, so a browser restart restarts the worker after it (the watchdog's order).
    slot, _, part = str(what or "").partition(":")
    if part:
        if not (slot.startswith("slot") and slot[4:].isdigit()):
            return []
        b, w = "jhw-%s-browser" % slot, "jhw-%s-worker" % slot
        if part == "worker":
            return [COMPOSE + ["up", "-d", "--no-deps", "--force-recreate", w]]
        if part == "browser":
            return [["docker", "restart", names(slot)[0]], ["docker", "restart", names(slot)[1]]]
        if part == "all":
            return [COMPOSE + ["up", "-d", "--force-recreate", b, w]]
        return []
    if what == "worker":
        return [MAIN + ["up", "-d", "--no-deps", "--force-recreate", "jhw-autopilot"]]
    if what == "browser":
        # stagehand and the worker live in the browser's network namespace: browser FIRST (the watchdog's order)
        return [["docker", "restart", "jhw-ap-browser"], ["docker", "restart", "jhw-ap-stagehand", "jhw-ap-worker"]]
    if what == "all":
        return [MAIN + ["up", "-d", "--force-recreate"]]
    if what == "tailscale":                       # the home bridge alone (28 Dec 2026): its login is in a volume and stays; also starts it when it is gone
        return [MAIN + ["up", "-d", "--no-deps", "--force-recreate", "jhw-tailscale"]]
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
        if rc != 0 and "unhealthy" in o and c[:2] == ["docker", "compose"]:
            # ONE SLOW CHROME LEFT THE WHOLE STACK DOWN (26 Dec 2026, "container jhw-ap-browser is unhealthy"): the worker waits for a healthy browser,
            # compose gave up, and nothing tried again. The browser alone once more, then everything that is not up yet.
            run(["docker", "restart", next(("jhw-ap-" + x[4:] for x in c if x.startswith("jhw-slot") and x.endswith("-browser")), "jhw-ap-browser")], 120)
            rc, o = run([x for x in c if x != "--force-recreate"], 300)
            o = "the browser was slow, tried once more: " + o
        out += o
        ok = ok and rc == 0
        if rc != 0:
            break
    log(evt="pool_restart", id=rid, what=what, ok=ok, out=out[-300:])
    (post or _post)("/api/autopilot/pool/restarted", {"id": rid, "ok": ok, "out": out[-1500:]}, env)
    return ("restart", what, ok)


# ------------------------------------------------------------------ THE FLEET'S METRICS (2026-12-15)
# "are they up or not how much cpu and ram and storage they are taking" - for every jhw-ap-* container, his and
# every slot's. Measured HERE (root, docker) and posted to jobhw.org every run; the admin Users page renders it.
_UNITS = {"b": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12, "kib": 1024, "mib": 1024 ** 2, "gib": 1024 ** 3,
          "tib": 1024 ** 4}


def to_mb(v):
    """'123.4MiB' / '1.2GB' / '512kB' / '0B' -> MB (float) or None when it is not a size."""
    import re
    m = re.match(r"^\s*([0-9.]+)\s*([kKmMgGtT]?i?[bB])\s*$", str(v or ""))
    if not m:
        return None
    try:
        return round(float(m.group(1)) * _UNITS[m.group(2).lower()] / 1e6, 1)
    except (KeyError, ValueError):
        return None


def _pct(v):
    try:
        return round(float(str(v).strip().rstrip("%")), 1)
    except ValueError:
        return None


def _jsonl(out: str) -> list:
    rows = []
    for line in (out or "").splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    return rows


def _du_mb(path: str, run=sh):
    if not os.path.exists(path):
        return 0.0
    rc, out = run(["du", "-sk", path], 60)
    try:
        return round(int(out.split()[0]) / 1024.0, 1) if rc == 0 else None
    except (ValueError, IndexError):
        return None


def host_metrics() -> dict:
    h = {"cpus": os.cpu_count()}
    # POSIX-only APIs are probed, never assumed (os.getloadavg / os.statvfs do not exist on Windows,
    # where the suite also runs): a missing one leaves its field out - unmeasured, never zero.
    try:
        h["load1"], h["load5"], _ = [round(x, 2) for x in os.getloadavg()]
    except (OSError, AttributeError):
        pass
    try:
        mi = {}
        for line in open("/proc/meminfo", encoding="utf-8"):
            k, _, v = line.partition(":")
            mi[k] = int(v.split()[0]) if v.split() else 0
        h["mem_total_mb"], h["mem_avail_mb"] = mi.get("MemTotal", 0) // 1024, mi.get("MemAvailable", 0) // 1024
        h["swap_used_mb"] = (mi.get("SwapTotal", 0) - mi.get("SwapFree", 0)) // 1024
    except OSError:
        pass
    try:
        st = os.statvfs("/")
        h["disk_total_gb"] = round(st.f_blocks * st.f_frsize / 1e9, 1)
        h["disk_free_gb"] = round(st.f_bavail * st.f_frsize / 1e9, 1)
    except (OSError, AttributeError):
        pass
    return h


def collect_metrics(run=sh) -> dict:
    """Every jhw-ap-* container: state, health, restarts, uptime, CPU %, RAM used/limit, disk written. A
    stopped container has no stats - it is reported with its state, never left out."""
    rc, out = run(["docker", "ps", "-a", "-s", "--filter", "name=jhw-ap-", "--format", "{{json .}}"], 60)
    ps = [r for r in _jsonl(out) if str(r.get("Names", "")).startswith("jhw-ap-")] if rc == 0 else []
    rc2, out2 = run(["docker", "stats", "--no-stream", "--format", "{{json .}}"], 60)
    stats = {str(r.get("Name", "")): r for r in _jsonl(out2)} if rc2 == 0 else {}
    names_ = [str(r["Names"]) for r in ps]
    insp = {}
    if names_:
        rc3, out3 = run(["docker", "inspect", "-f", "{{.Name}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none"
                         "{{end}}|{{.RestartCount}}|{{.State.StartedAt}}|{{.HostConfig.Memory}}"] + names_, 60)
        for line in (out3 or "").splitlines() if rc3 == 0 else []:
            f = line.strip().lstrip("/").split("|")
            if len(f) == 5:
                insp[f[0]] = f
    cts = []
    for r in ps:
        n = str(r["Names"])
        st, i = stats.get(n) or {}, insp.get(n) or [n, "", "", "", ""]
        used, _, limit = str(st.get("MemUsage", "")).partition("/")
        size = str(r.get("Size", "")).split("(")[0].strip()
        try:
            lim_mb = round(int(i[4]) / 1e6, 1) if i[4] and int(i[4]) > 0 else to_mb(limit)
        except ValueError:
            lim_mb = to_mb(limit)
        cts.append({"name": n, "state": str(r.get("State", "")), "status": str(r.get("Status", ""))[:60],
                    "health": i[1] or "", "restarts": int(i[2]) if str(i[2]).isdigit() else None, "started": i[3],
                    "cpu_pct": _pct(st.get("CPUPerc")) if st else None, "mem_mb": to_mb(used) if st else None,
                    "mem_limit_mb": lim_mb, "mem_pct": _pct(st.get("MemPerc")) if st else None,
                    "disk_mb": to_mb(size), "net": str(st.get("NetIO", ""))[:40], "block": str(st.get("BlockIO", ""))[:40],
                    "pids": st.get("PIDs")})
    dirs = {"main_out_mb": _du_mb(os.path.join(ROOT, "out"), run)}
    base = os.path.join(ROOT, "slots")
    for sl in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        dirs["%s_mb" % sl] = _du_mb(os.path.join(base, sl), run)
    return {"host": host_metrics(), "containers": cts, "dirs": dirs,
            "errors": [x for x in (("docker ps rc=%s" % rc) if rc else "", ("docker stats rc=%s" % rc2) if rc2 else "") if x]}


# EVERY SLOT'S LOGS, per user (2026-12-15): his page has them for his stack; the admin page has them for each user.
# Uploaded under THE LEASE they were collected for - jobhw.org files them under that lease's holder only.
SLOT_LOG_FILES = ("worker", "engine", "graph", "answers", "improve", "improve_jobs")
LOG_EVERY_S = 60
LOG_TAIL = 512 * 1024
LOGS_TS = os.path.join(ROOT, "out", ".pool_logs_ts")


def slot_logs(slot: str, run=sh) -> dict:
    """{kind: bytes} for one running slot: the worker's own files, events.jsonl, and the docker logs."""
    out = {}
    base = os.path.join(ROOT, "slots", slot, "out")
    for k in SLOT_LOG_FILES + ("events",):
        p = os.path.join(base, "events.jsonl") if k == "events" else os.path.join(base, "logs", k + ".log")
        try:
            with open(p, "rb") as fh:
                fh.seek(0, 2)
                fh.seek(max(0, fh.tell() - LOG_TAIL))
                out[k] = fh.read()
        except OSError:
            pass
    b, w = names(slot)
    _, lb = run(["docker", "logs", "--tail", "1500", "--timestamps", b], 60)
    _, lw = run(["docker", "logs", "--tail", "1500", "--timestamps", w], 60)
    out["chromium"] = ("== docker logs %s\n" % b + (lb or "")).encode("utf-8", "replace")[-LOG_TAIL:]
    out["all"] = ("== docker logs %s\n%s\n== docker logs %s\n%s" % (b, lb or "", w, lw or "")).encode("utf-8", "replace")[-LOG_TAIL:]
    return out


def ship_logs(desired: dict, env: dict, run=sh, post=None, now=None, ts_path: str = "") -> list:
    """Once a minute: every LIVE slot's logs -> /api/autopilot/pool/logs with its lease. -> [(slot, kind, ok)]."""
    import base64
    import time as _t
    now = now if now is not None else _t.time()
    path = ts_path or LOGS_TS
    try:
        last = float(open(path, encoding="utf-8").read().strip() or 0)
    except (OSError, ValueError):
        last = 0.0
    if now - last < LOG_EVERY_S:
        return []
    sent = []
    for slot, d in sorted((desired or {}).items()):
        if d.get("state") not in ("starting", "active") or not d.get("lease") or not running(slot, run):
            continue
        for kind, data in slot_logs(slot, run).items():
            r = (post or _post)("/api/autopilot/pool/logs", {"slot": slot, "lease": d["lease"], "kind": kind,
                                                             "b64": base64.b64encode(data).decode()}, env)
            sent.append((slot, kind, bool(r.get("ok"))))
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(str(now))
    except OSError:
        pass
    return sent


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


def deploying(run=sh) -> bool:
    """A release is rebuilding the stack (2026-12-17): the agent starting or wiping a slot while compose
    recreates containers is two writers on one docker - it measures, it does not act."""
    rc, _ = run(["systemctl", "is-active", "--quiet", "jhw-ap-build"], 10)
    return rc == 0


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
    if deploying():
        log(evt="pool_agent", result="a deploy is rebuilding the stack - no start/wipe/restart this pass")
    else:
        a = do_restart(got.get("restart"), env)
        if a:
            log(evt="pool_action", action=a[0], slot=a[1], ok=a[2])
        for a in reconcile(desired, env):
            log(evt="pool_action", action=a[0], slot=a[1], ok=a[2])
    # MONITORING NEVER BLOCKS THE POOL: measured after the work, each in its own try
    try:
        m = collect_metrics()
        r = _post("/api/autopilot/pool/metrics", m, env)
        if not r.get("ok"):
            log(evt="pool_metrics", result="not accepted", containers=len(m["containers"]), errors=m.get("errors"))
    except Exception as e:
        log(evt="pool_metrics", result="failed", err="%s: %s" % (type(e).__name__, str(e)[:160]))
    try:
        sent = ship_logs(desired, env)
        if sent:
            log(evt="pool_logs", sent=len(sent), refused=[x[:2] for x in sent if not x[2]])
    except Exception as e:
        log(evt="pool_logs", result="failed", err="%s: %s" % (type(e).__name__, str(e)[:160]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
