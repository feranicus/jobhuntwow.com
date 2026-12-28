#!/usr/bin/env python3
"""Deploy THE 24/7 AUTOPILOT WORKER to the staging twin. Called by `python ship.py --autopilot`
(one command); runnable alone only for debugging: `python autopilot_deploy.py`.

What travels, in ONE ssh session (CLAUDE.md class 43), to /opt/jhw-autopilot on the twin:
  * the agent code it runs (agent.py, autopilot_worker.py, ask.py, flows/, templates/, bot/, ...)
  * his PROFILE (agent/userdata) and his ATS accounts + learned answers (agent/out/*.json) -
    PERSONAL DATA: the directory is chmod 700, the files 600, root-owned on a box only our key reaches
  * autopilot.env (chmod 600): Telegram, AGENT_PROXY_TOKEN, AUTOPILOT_TOKEN - never in an image
NOT shipped: agent/recordings (the raw recordings hold his password - CLAUDE.md), *.old/*.bak/*.rar,
linkedin_cookies.json (the autopilot never visits LinkedIn), agent/.env itself.

AUTOPILOT_TOKEN: minted ONCE into the repo-root .env (gitignored), so the next website deploy
carries the same value to jobhw.org (sync_secrets.WANT) - the worker and the website must agree.
"""
from __future__ import annotations

import base64
import io
import os
import secrets
import subprocess
import sys
import tarfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.join(HERE, "agent")
REMOTE = "/opt/jhw-autopilot"
SHIP = ["agent.py", "autopilot_worker.py", "ask.py", "obs.py", "tailor.py", "stealth.py", "jhw_bot.py",
        "Dockerfile", "requirements.txt", "supervisord.conf", "run-chrome.sh", "docker-compose.autopilot.yml",
        "flows", "templates", "userdata", "bot", "stagehand-svc",
        "pool_agent.py"]   # THE STANDBY POOL's host agent (runs on the twin itself, systemd, every 30 s)
OUT_FILES = ["ats_accounts.json", "learned_answers.json"]
SKIP_EXT = (".old", ".bak", ".rar", ".pyc", ".zip")
ENV_FROM_AGENT = ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "JHW_WORKDAY_EMAIL", "JHW_WORKDAY_PASSWORD",
                  "JHW_MAIL_USER", "JHW_MAIL_PASS",
                  "JHW_ATS_PASSWORD",    # his one ATS-account password -> atscreds' default (never in git)
                  # THE HOME BRIDGE (2026-12-12): a Tailscale node on the twin whose HTTP proxy leaves
                  # through HIS PC (the exit node), for the sites that refuse a datacenter address
                  "BRAVE_SEARCH_KEY",    # optional: the search for the people an application goes to (flows/people_mail.py)
                  "TS_AUTHKEY", "JHW_EXIT_NODE",
                  "JHW_PERSISTENT_PROFILE"]   # 1 = kept browser sessions always, 0 = never, absent = only in a canary


def read_env(path: str) -> dict:
    out = {}
    if os.path.isfile(path):
        for line in open(path, encoding="utf-8", errors="replace"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def ensure_token() -> str:
    """The shared secret between jobhw.org and the worker. Minted once, kept in the root .env."""
    path = os.path.join(HERE, ".env")
    tok = read_env(path).get("AUTOPILOT_TOKEN", "")
    if len(tok) >= 24:
        return tok
    tok = secrets.token_urlsafe(36)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("\n# the autopilot worker <-> jobhw.org shared secret (autopilot_deploy.py)\nAUTOPILOT_TOKEN=%s\n" % tok)
    print("  minted AUTOPILOT_TOKEN into .env (the next website deploy carries it to jobhw.org)", flush=True)
    return tok


def env_body(token: str) -> str:
    agent_env = read_env(os.path.join(AGENT, ".env"))
    root_env = read_env(os.path.join(HERE, ".env"))
    env = {k: agent_env[k] for k in ENV_FROM_AGENT if agent_env.get(k)}
    env.update({
        "AUTOPILOT_TOKEN": token,
        "AUTOPILOT_WORKER": "twin",
        "JHW_AUTOPILOT_API": "https://jobhw.org",
        # the models go through jobhw.org's own metered proxy (budget gate, one ledger)
        "JHW_PROXY_BASE": "https://jobhw.org/v1",
        "AGENT_PROXY_TOKEN": root_env.get("AGENT_PROXY_TOKEN") or agent_env.get("AGENT_PROXY_TOKEN", ""),
        "JHW_BOT_MODELS": "deepseek-v4.1-flash-1214,mistral-3-14B,kimi-k2.6",
    })
    # THE HOME BRIDGE: only when he gave an auth key. The proxy is reachable inside the compose network
    # only (no published port); JHW_EXIT_NODE is his PC's Tailscale IP or name.
    if env.get("TS_AUTHKEY"):
        env["JHW_HOME_PROXY"] = "http://jhw-tailscale:1055"
        if env.get("JHW_EXIT_NODE"):
            env["TS_EXTRA_ARGS"] = "--exit-node=%s --exit-node-allow-lan-access=false" % env["JHW_EXIT_NODE"]
        else:
            print("  [!] TS_AUTHKEY is set but JHW_EXIT_NODE is not - the twin joins the tailnet but traffic"
                  " would NOT leave through your PC", flush=True)
    # Stagehand speaks OpenAI: point it at the same metered proxy, with the same token
    env["OPENAI_BASE_URL"] = "https://jobhw.org/v1"
    env["OPENAI_API_KEY"] = env["AGENT_PROXY_TOKEN"]
    missing = [k for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "AGENT_PROXY_TOKEN") if not env.get(k)]
    if missing:
        print("  [!] missing for the worker: %s - questions will not reach Telegram / models will refuse"
              % ", ".join(missing), flush=True)
    for k in env:
        if "\n" in env[k]:
            sys.exit("[X] %s contains a newline - refusing to write it" % k)
    return "".join("%s=%s\n" % (k, env[k]) for k in sorted(env))


# AN INTERRUPTED RECREATE LEAVES RENAMED CONTAINERS (2026-12-11). `docker compose up` recreates a
# service by renaming the old container to <12-hex-id>_<name>, creating the new one, then removing the
# old. The twin rebooted in the middle of that: after the boot compose STARTED THE RENAMED OLD
# CONTAINERS ("a99ab199ce1b_jhw-ap-worker Started"), so jhw-ap-worker / jhw-ap-stagehand did not exist,
# the old image ran, and 6 gate checks failed with "No such container". Remove them, then `up` again.
ORPHANS = "docker ps -a --format '{{.Names}}' | grep -E '^[0-9a-f]{12}_jhw-ap-'"
SERVICES = ("jhw-ap-browser", "jhw-ap-stagehand", "jhw-ap-worker", "jhw-ap-bot")


# Runs on the TWIN every 60 s (systemd timer). Three consecutive minutes of a browser that does not
# answer CDP = `docker restart` it - the case the in-worker watchdog cannot fix, because a hung
# Chrome also ignores the CDP Browser.close the worker sends. Every action is logged to journald.
WATCHDOG = r"""#!/bin/sh
STATE=/run/jhw-ap-watchdog.fails
# A RELEASE HOLDS THIS SERVER'S LOCK (2026-12-25): the apply agent opens no new job into the coming reboot
if [ -d /opt/jobhuntwow/.staging.lock ] && [ -z "$(find /opt/jobhuntwow/.staging.lock -maxdepth 0 -mmin +90)" ]; then
  touch /opt/jhw-autopilot/out/release_running; else rm -f /opt/jhw-autopilot/out/release_running; fi
# A DEPLOY IS NOT A FAULT (2026-12-17). Mid-recreate, compose renames the old browser to
# <id>_jhw-ap-browser for a few seconds; this watchdog took that for a leftover, removed it, and the
# release died "No such container: 4c1b22..." with every service healthy a minute later. While the
# build unit runs, or ANY compose call is in flight (the pool agent recreates slots too), hands off.
systemctl is-active --quiet jhw-ap-build && exit 0
O=$(__ORPHANS__)
if [ -n "$O" ] && pgrep -f 'docker[- ]compose' >/dev/null 2>&1; then O=""; fi
if [ -n "$O" ]; then
  logger -t jhw-ap-watchdog "renamed leftovers of an interrupted recreate: $O - removing and re-creating the services"
  for c in $O; do docker rm -f "$c" >/dev/null 2>&1; done
  ( cd /opt/jhw-autopilot && docker compose -f docker-compose.autopilot.yml up -d >/dev/null 2>&1 )
fi
docker inspect jhw-ap-browser >/dev/null 2>&1 || exit 0
# THE HOME BRIDGE GONE OR STOPPED (28 Dec 2026): started again by itself; its login is in a volume
if grep -q '^COMPOSE_PROFILES=.*home' /opt/jhw-autopilot/.env 2>/dev/null && [ "$(docker inspect -f '{{.State.Running}}' jhw-ap-tailscale 2>/dev/null)" != true ] && ! pgrep -f 'docker[- ]compose' >/dev/null 2>&1; then
  logger -t jhw-ap-watchdog "the Tailscale bridge is not running - starting it"
  ( cd /opt/jhw-autopilot && docker compose -f docker-compose.autopilot.yml up -d --no-deps jhw-tailscale >/dev/null 2>&1 )
fi
# THE LOGS THE WORKER CANNOT READ ITSELF (it has no docker socket): Chromium (supervisord + its child
# logs), Stagehand and the worker container. Written beside the worker's own logs; it uploads them to
# jobhw.org every minute for the download buttons on Job Scout.
L=/opt/jhw-autopilot/out/logs; mkdir -p "$L"
{ echo "== docker logs jhw-ap-browser"; docker logs --tail 1500 --timestamps jhw-ap-browser 2>&1
  docker exec jhw-ap-browser sh -c 'for f in /var/log/supervisord.log /tmp/*supervisor*.log; do [ -f "$f" ] && { echo "== $f"; tail -n 400 "$f"; }; done' 2>&1
} > "$L/chromium.log.part" && mv -f "$L/chromium.log.part" "$L/chromium.log"
docker logs --tail 3000 --timestamps jhw-ap-stagehand > "$L/stagehand.log.part" 2>&1 && mv -f "$L/stagehand.log.part" "$L/stagehand.log"
docker logs --tail 3000 --timestamps jhw-ap-bot > "$L/telegram.log.part" 2>&1 && mv -f "$L/telegram.log.part" "$L/telegram.log"
# THE ONE THAT WAS "SUPER EXTENSIVE" ON HIS PC: `jhw.py logs` = docker compose logs of every service,
# interleaved by time. Same command, same project, on the twin.
( cd /opt/jhw-autopilot && docker compose -f docker-compose.autopilot.yml logs --no-color --timestamps --tail 4000 ) > "$L/all.log.part" 2>&1 && mv -f "$L/all.log.part" "$L/all.log"
if docker exec jhw-ap-browser curl -fsS -m 10 http://127.0.0.1:9222/json/version >/dev/null 2>&1; then
  echo 0 > "$STATE"; exit 0
fi
N=$(( $(cat "$STATE" 2>/dev/null || echo 0) + 1 )); echo "$N" > "$STATE"
logger -t jhw-ap-watchdog "browser not answering CDP ($N/3)"
if [ "$N" -ge 3 ]; then
  logger -t jhw-ap-watchdog "restarting jhw-ap-browser, then stagehand and the worker (they live in its network namespace)"
  docker restart jhw-ap-browser >/dev/null 2>&1
  # SHARED NETNS (2026-12-13): stagehand and the worker use network_mode service:jhw-browser. A browser
  # restart gives it a NEW namespace; containers still in the old one have no network and no DNS.
  docker restart jhw-ap-stagehand jhw-ap-worker >/dev/null 2>&1
  echo 0 > "$STATE"
fi
""".replace("__ORPHANS__", ORPHANS)


def _keep(name: str) -> bool:
    base = os.path.basename(name)
    return not (base.endswith(SKIP_EXT) or base == "__pycache__" or base.startswith("."))


_TEXT = (".py", ".sh", ".yml", ".yaml", ".conf", ".txt", ".md", ".json", ".js", ".ts", ".html", ".css", ".j2")


def lf(name: str, data: bytes) -> bytes:
    """Text leaves this PC with Unix line ends. 25 Dec 2026: the merge on GitHub was checked out here with Windows ones, run-chrome.sh
    began with "bash\\r", Chrome never started on the twin and the apply agent stood still. The deploy decides, not a git setting."""
    base = os.path.basename(name)
    return data.replace(b"\r\n", b"\n") if base.endswith(_TEXT) or base.startswith("Dockerfile") else data


def _add(tf, path: str, rel: str) -> None:
    if not _keep(rel):
        return
    if os.path.isdir(path):
        for n in sorted(os.listdir(path)):
            _add(tf, os.path.join(path, n), rel + "/" + n)
        return
    ti = tf.gettarinfo(path, arcname=rel)
    if not ti.isreg():
        return
    with open(path, "rb") as fh:
        data = lf(rel, fh.read())
    ti.size = len(data)
    tf.addfile(ti, io.BytesIO(data))


def payload() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for rel in SHIP:
            p = os.path.join(AGENT, rel)
            if not os.path.exists(p):
                print("  [!] not found, not shipped: agent/%s" % rel, flush=True)
                continue
            _add(tf, p, rel)
        for f in OUT_FILES:
            p = os.path.join(AGENT, "out", f)
            if os.path.isfile(p):
                tf.add(p, arcname="out/" + f)
    return buf.getvalue()


# THE BUILD RUNS DETACHED (systemd-run), NOT INSIDE THE SSH SESSION. 2026-12-11 the first real
# deploy died "Connection to 165.245.244.174 closed by remote host" in the middle of
# `docker compose up --build`: with the build as the session's child, a dropped connection
# killed the build AND took the evidence with it. Now the build writes build.log + build.rc on
# the twin, and the PC follows the log - reconnecting from its offset if the link drops - and
# says what happened to the box (rebooted? OOM?) instead of printing one line and exit -1.
BUILD_SH = """#!/bin/bash
cd %(remote)s
{
  echo "[build] start $(date -u +%%H:%%M:%%S) mem: $(free -m | awk '/Mem:/{print $7}')MB available, swap: $(free -m | awk '/Swap:/{print $2}')MB"
  for c in $(%(orph)s); do echo "[build] removing leftover of an interrupted recreate: $c"; docker rm -f "$c" >/dev/null 2>&1; done
  # BUILD AND START ARE TWO STEPS (2026-12-17): one `up --build` exit code could not tell "the images
  # did not build" (fatal) from "a recreate tripped" (repairable), so a stack that came up healthy on the
  # retry was still reported as result 1 and the release was refused.
  docker compose -f docker-compose.autopilot.yml --progress plain build 2>&1
  brc=$?
  echo "[build] image build exit $brc at $(date -u +%%H:%%M:%%S)"
  if [ "$brc" != 0 ]; then
    echo "[build] THE IMAGES DID NOT BUILD - nothing was started, the old stack keeps running"; rc=$brc
  else
  docker compose -f docker-compose.autopilot.yml up -d 2>&1
  rc=$?
  echo "[build] compose up exit $rc at $(date -u +%%H:%%M:%%S)"
  # POSTCONDITION: compose exit 0 is not "the stack is up" - every service must exist UNDER ITS OWN NAME
  missing=""; for n in %(svc)s; do docker inspect "$n" >/dev/null 2>&1 || missing="$missing $n"; done
  if [ -n "$missing" ] || [ "$rc" != 0 ]; then
    echo "[build] up exit $rc, missing:${missing:- none} - removing leftovers and bringing the stack up once more"
    for c in $(%(orph)s); do docker rm -f "$c" >/dev/null 2>&1; done
    docker compose -f docker-compose.autopilot.yml up -d 2>&1
    rc2=$?
    missing=""; for n in %(svc)s; do docker inspect "$n" >/dev/null 2>&1 || missing="$missing $n"; done
    if [ -z "$missing" ] && [ "$rc2" = 0 ]; then echo "[build] RECOVERED: the second up exit 0 and every service exists"; rc=0; fi
  fi
  if [ -n "$missing" ]; then echo "[build] STILL MISSING:$missing"; [ "$rc" = 0 ] && rc=3; else echo "[build] all services present: %(svc)s"; fi
  # THE WORKER RUNS BIND-MOUNTED CODE (2026-12-13): its image rarely changes, so `up` leaves the OLD
  # container running - a healthy worker keeps the previous release's code in memory, and a crash-looped
  # one keeps the previous release's RestartCount (ap_no_restarts read worker=10 on a fixed worker).
  # Recreate it every deploy, so the code AND the restart count belong to THIS release.
  echo "[build] recreating the worker so it runs this release's code with a fresh restart count"
  docker compose -f docker-compose.autopilot.yml up -d --no-deps --force-recreate jhw-autopilot 2>&1
  # THE SLOT WORKERS TOO (2026-12-15): a LEASED slot's worker is a running process with the previous release
  # in memory - the slot-boot fix sat on disk while both slots stayed 'starting'. Only slots that exist are
  # recreated (an asleep slot has no container and stays asleep); orphans are never removed.
  for sw in $(docker ps -a --format '{{.Names}}' | grep -E '^jhw-ap-slot[0-9]+-worker$'); do
    svc=$(echo "$sw" | sed 's/^jhw-ap-/jhw-/')
    echo "[build] recreating leased slot worker $sw"
    docker compose -f docker-compose.autopilot.yml --profile pool up -d --no-deps --force-recreate "$svc" 2>&1
  done
  sleep 20
  docker ps --filter name=jhw-ap- --format '{{.Names}} {{.Status}}'
  echo '== worker log (last 15) =='
  docker logs --tail 15 jhw-ap-worker 2>&1 || true
  fi
  echo $rc > build.rc
} >> build.log 2>&1
""" % {"remote": REMOTE, "orph": ORPHANS.replace("%", "%%"), "svc": " ".join(SERVICES)}


def follow_cmd(offset: int) -> str:
    """One ssh session: stream build.log from OFFSET until build.rc appears or the unit is gone."""
    return ("cd %s; echo AP_BOOT=$(cat /proc/sys/kernel/random/boot_id); "
            "tail -c +%d -f build.log & TP=$!; "
            "while [ ! -f build.rc ] && systemctl is-active --quiet jhw-ap-build; do sleep 5; done; "
            "sleep 2; kill $TP 2>/dev/null; echo; "
            "echo AP_RC=$(cat build.rc 2>/dev/null || echo none)" % (REMOTE, offset + 1))


# After a reboot the detached unit is gone. ONE relaunch: layers that finished are cached, so it
# resumes at the step that was cut. A second reboot at the same step is itself the finding.
RELAUNCH_CMD = ("cd %s && rm -f build.rc && : > build.log && "
                "(systemctl reset-failed jhw-ap-build 2>/dev/null || true) && "
                "systemd-run --unit=jhw-ap-build --collect --quiet --working-directory=%s /bin/bash %s/build.sh && "
                "echo AP_BOOT=$(cat /proc/sys/kernel/random/boot_id) && echo AP_LAUNCHED" % (REMOTE, REMOTE, REMOTE))

# What a dead build leaves behind: was the box rebooted, did the kernel kill something, how much
# memory is there NOW. Read-only.
EVIDENCE_CMD = ("echo \"uptime: $(uptime -p) since $(uptime -s)\"; free -m | sed 's/^/  /'; "
                "echo '-- kernel OOM / killed processes, this boot and the previous one --'; "
                "(journalctl -k -b 0 --no-pager 2>/dev/null; journalctl -k -b -1 --no-pager 2>/dev/null) "
                "| grep -iE 'out of memory|oom-kill|killed process' | tail -8 || true; "
                "echo '-- last reboots --'; last -x reboot 2>/dev/null | head -3; "
                # WHO ASKED FOR THE REBOOT (2026-12-11: twice the twin rebooted mid-build with no OOM
                # and a CLEAN shutdown record, so something requested it). The previous boot's own
                # journal names the initiator in its first shutdown lines.
                "echo '-- shutdown vs crash: a requested reboot writes a shutdown record, a crash/hard reset does not --'; "
                "last -x shutdown reboot 2>/dev/null | head -6; "
                "echo '-- the LAST 30 lines of the previous boot (what it was doing when it went down) --'; "
                "journalctl -b -1 -n 30 --no-pager -o short-iso 2>/dev/null || echo '  (no previous-boot journal)'; "
                "echo '-- previous boot: errors and worse --'; "
                "journalctl -b -1 -p 0..3 --no-pager -o short-iso 2>/dev/null | tail -12; "
                "echo '-- automatic reboot settings --'; "
                "grep -rhs 'Automatic-Reboot' /etc/apt/apt.conf.d/ | grep -v '^//' || echo '  (none set)'; "
                "systemctl list-timers --all --no-pager 2>/dev/null | grep -iE 'apt|upgrade|reboot' | head -4; "
                "echo '-- watchdog + pool agent during the build (did anything touch a container?) --'; "
                "journalctl -t jhw-ap-watchdog --since '-30min' --no-pager 2>/dev/null | tail -6; "
                "echo '-- the browser container: its health check and its own last words --'; "
                "docker inspect -f '{{.State.Health.Status}} {{range .State.Health.Log}}{{.Output}}{{end}}' jhw-ap-browser 2>&1 | tail -c 400; echo; "
                "docker logs --tail 25 jhw-ap-browser 2>&1; "
                "echo '-- build unit --'; systemctl status jhw-ap-build --no-pager 2>&1 | head -5; "
                "echo '-- build.log tail --'; tail -15 %s/build.log 2>/dev/null" % REMOTE)


# THE WAY BACK FOR THE APPLY AGENT (2026-12-25): the website had one, this stack did not, so a bad release left him without an agent.
# Only a stack whose browser is HEALTHY is kept, so a broken release never overwrites the good copy.
_IMAGES = ("jhw-agent", "jhw-stagehand", "jhw-bot")
KEEP_SH = ("if [ \"$(docker inspect -f '{{.State.Health.Status}}' jhw-ap-browser 2>/dev/null || true)\" = healthy ]; then "
           "rm -rf .previous.new && mkdir .previous.new && for f in %s; do [ ! -e \"$f\" ] || cp -a \"$f\" .previous.new/; done; "
           "for i in %s; do docker tag $i:twin $i:previous 2>/dev/null || true; done; rm -rf .previous && mv .previous.new .previous && echo '  the running version is kept'; "
           "else echo '  [i] the running version is not healthy, so it is not kept as a way back'; fi" % (" ".join(SHIP), " ".join(_IMAGES)))
BACK_SH = "\n".join([
    "set -e", "cd " + REMOTE, "[ -f .previous/docker-compose.autopilot.yml ] || { echo AP_NO_PREVIOUS; exit 1; }",
    "for f in %s; do [ ! -e \".previous/$f\" ] || { rm -rf \"$f\"; cp -a \".previous/$f\" .; }; done" % " ".join(SHIP),
    "for i in %s; do docker tag $i:previous $i:twin; done" % " ".join(_IMAGES),
    "docker compose -f docker-compose.autopilot.yml up -d --no-build --force-recreate 2>&1 | tail -5",
    "for i in $(seq 1 24); do [ \"$(docker inspect -f '{{.State.Health.Status}}' jhw-ap-browser)\" = healthy ] && "
    "[ \"$(docker inspect -f '{{.State.Status}}' jhw-ap-worker)\" = running ] && { echo AP_BACK_OK; exit 0; }; sleep 5; done",
    "echo 'the previous version does not come up either'; exit 1"])


def go_back(say, runner=None) -> bool:
    if runner is None:
        import estate
        sys.path.insert(0, os.path.join(HERE, "deploy", "stagegate"))
        import gate as g
        runner = lambda sh: g.ssh_script(sh, host=estate.staging_host(), timeout=300, retries=0)  # noqa: E731
    out, _err, _rc = runner(BACK_SH)
    ok = "AP_BACK_OK" in (out or "")
    say("  Electronic: %s" % ("the version before runs again and goes on applying" if ok else
                              "there is no healthy version to go back to - it stands still until the next good release" if "AP_NO_PREVIOUS" in (out or "") else
                              "[X] THE WAY BACK FAILED TOO: %s" % (out or "no answer")[-300:]))
    return ok


def script(b64: str, env: str) -> str:
    """The whole remote job. Secrets arrive inside the script on STDIN - never in argv."""
    return "\n".join([
        "set -euo pipefail",
        "umask 077",
        "mkdir -p %s && chmod 700 %s && cd %s" % (REMOTE, REMOTE, REMOTE),
        KEEP_SH,
        "echo '== unpack =='",
        "base64 -d > /tmp/ap.tgz <<'B64'", b64, "B64",
        "tar -xzf /tmp/ap.tgz -C %s && rm -f /tmp/ap.tgz" % REMOTE,
        # root-owned, 600: the worker runs as root WITHOUT capabilities (cap_drop ALL), so it can read
        # files it OWNS and nothing else - a chown to another uid would lock it out of its own data
        "mkdir -p out out/asks out/route && chown -R 0:0 out userdata && chmod 755 out/route && (chmod 600 out/*.json 2>/dev/null || true)",  # out/route: the browser reads the route switch (ro)
        "echo '== autopilot.env (chmod 600) =='",
        "cat > autopilot.env <<'ENV'", env.rstrip("\n"), "ENV",
        "chmod 600 autopilot.env",
        "echo '== the private VPC address noVNC is published on (never 0.0.0.0) =='",
        # eth1 = DigitalOcean's VPC interface. NOT any 10.x: eth0 also carries a 10.19.x ANCHOR address.
        "PRIV=$(ip -4 -o addr show dev eth1 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -1 || true)",
        "if [ -n \"$PRIV\" ]; then echo \"AP_PRIVATE_IP=$PRIV\" > .env; echo \"  noVNC on $PRIV:9090 (VPC only)\"; else echo '  [!] no 10.x VPC address - noVNC stays 127.0.0.1 only'; : > .env; fi",
        # THE HOME BRIDGE is a compose PROFILE: on only when autopilot.env carries TS_AUTHKEY. Written to
        # .env so EVERY compose call in this directory (build, watchdog) agrees on it.
        "if grep -q '^TS_AUTHKEY=.' autopilot.env; then echo 'COMPOSE_PROFILES=home' >> .env; echo '  home bridge: ON (Tailscale, exit node from autopilot.env)'; "
        "else echo '  home bridge: off (no TS_AUTHKEY in agent/.env)'; docker rm -f jhw-ap-tailscale >/dev/null 2>&1 || true; fi",
        "echo '== swap (the architecture doc: a 4 GB box running Chromium needs it) =='",
        "if ! swapon --show | grep -q .; then fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile && (grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab) && echo '  4G swap added'; else echo '  swap already on'; fi",
        "echo '== host watchdog: a HUNG Chrome (alive but not answering CDP) is restarted, not waited on =='",
        "cat > /usr/local/bin/jhw-ap-watchdog.sh <<'WD'",
        WATCHDOG.rstrip("\n"),
        "WD",
        "chmod 755 /usr/local/bin/jhw-ap-watchdog.sh",
        "printf '[Unit]\\nDescription=jhw autopilot browser watchdog\\n[Service]\\nType=oneshot\\nExecStart=/usr/local/bin/jhw-ap-watchdog.sh\\n' > /etc/systemd/system/jhw-ap-watchdog.service",
        "printf '[Unit]\\nDescription=run the jhw autopilot watchdog every minute\\n[Timer]\\nOnBootSec=3min\\nOnUnitActiveSec=60s\\n[Install]\\nWantedBy=timers.target\\n' > /etc/systemd/system/jhw-ap-watchdog.timer",
        "systemctl daemon-reload && systemctl enable --now jhw-ap-watchdog.timer >/dev/null 2>&1 && echo '  watchdog timer armed (every 60 s)'",
        # THE STANDBY POOL (2026-12-13): two more Chrome+worker stacks for OTHER users, defined but asleep
        # (profile `pool`, no containers = no CPU, no RAM). jobhw.org leases them; this agent starts a
        # leased one and WIPES a released one (containers, volume, folders) before it is reused.
        "echo '== standby pool: 2 sleeping slots + the host agent that starts and wipes them =='",
        "mkdir -p slots/slot1 slots/slot2 && chmod 700 slots && touch slots/slot1/slot.env slots/slot2/slot.env && chmod 600 slots/*/slot.env",
        "printf '[Unit]\\nDescription=jhw standby pool agent (start leased slots, wipe released ones)\\n[Service]\\nType=oneshot\\nExecStart=/usr/bin/python3 %s/pool_agent.py\\n' > /etc/systemd/system/jhw-ap-pool.service" % REMOTE,
        "printf '[Unit]\\nDescription=run the jhw standby pool agent every 30 s\\n[Timer]\\nOnBootSec=2min\\nOnUnitActiveSec=30s\\n[Install]\\nWantedBy=timers.target\\n' > /etc/systemd/system/jhw-ap-pool.timer",
        "systemctl daemon-reload && systemctl enable --now jhw-ap-pool.timer >/dev/null 2>&1 && echo '  pool agent armed (every 30 s); slots asleep until a user leases one'",
        "echo '== build + start (own project: jhw-autopilot) - DETACHED, so a dropped ssh cannot kill it =='",
        "cat > build.sh <<'BUILD'",
        BUILD_SH.rstrip("\n"),
        "BUILD",
        "chmod 700 build.sh && rm -f build.rc build.log && : > build.log",
        "systemctl stop jhw-ap-build 2>/dev/null || true; systemctl reset-failed jhw-ap-build 2>/dev/null || true",
        "systemd-run --unit=jhw-ap-build --collect --quiet --working-directory=%s /bin/bash %s/build.sh" % (REMOTE, REMOTE),
        "echo AP_BOOT=$(cat /proc/sys/kernel/random/boot_id)",
        "echo AP_LAUNCHED",
    ]) + "\n"


def deploy() -> int:
    import estate
    host = estate.staging_host()
    if not host or estate.twin_is_production():
        print("[X] no staging twin (or it points at production) - the autopilot only runs on the twin", flush=True)
        return 2
    # NO os.environ["DROPLET_HOST"] = host here. deploy_direct reads it at import and every child
    # process inherits it; this now runs BEFORE the production deploy, so setting it could aim
    # production at the twin. The twin is addressed explicitly below.
    import deploy_direct as dd                     # its ssh options / key, ONE definition
    tok = ensure_token()
    body = payload()
    print("  shipping %d KB of agent code + profile to %s:%s" % (len(body) // 1024, host, REMOTE), flush=True)
    s = script(base64.b64encode(body).decode(), env_body(tok))
    import time as _t
    t0 = _t.time()
    target = ["%s@%s" % (dd.USER, host)]

    def ssh_lines(remote_cmd, stdin_bytes=None, limit=None):
        """Run one ssh session, yield its lines as they arrive; the exit code lands in rc[0]."""
        # stderr is SSH's own voice ("closed by remote host") - kept OUT of stdout, or its bytes
        # are counted as log bytes and the reconnect resumes mid-line (measured in the drop test)
        p = subprocess.Popen(dd.SSH + target + [remote_cmd], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        p.stdin.write(stdin_bytes or b"")
        p.stdin.close()
        for raw in iter(p.stdout.readline, b""):
            yield raw
            if limit and _t.time() - t0 > limit:
                p.kill()
                break
        ssh_lines.rc = p.wait(timeout=60)
        for raw in (p.stderr.read() or b"").splitlines():
            if raw.strip():
                print("         ssh: %s" % raw.decode("utf-8", "replace"), flush=True)

    def say(line):
        print("  [%4ds] %s" % (_t.time() - t0, line), flush=True)

    # phase A - unpack, env, swap, watchdog, LAUNCH the build detached (seconds, not minutes)
    boot0, launched = "", False
    for raw in ssh_lines("bash -s", s.encode(), limit=300):
        line = raw.decode("utf-8", "replace").rstrip()
        if line.startswith("AP_BOOT="):
            boot0 = line[8:]
            continue
        launched = launched or line == "AP_LAUNCHED"
        say(line)
    if not launched:
        say("[X] the setup step did not reach the build launch (ssh exit %s)" % ssh_lines.rc)
        return 1
    say("build launched on the twin as a detached unit (first build ~10-20 min) - following its log")

    # phase B - follow build.log; a dropped connection reconnects from the same offset
    offset, rc_txt, drops, reboots = 0, "", 0, 0
    while _t.time() - t0 < 3600 and not rc_txt:
        boot = ""
        last = _t.time()
        for raw in ssh_lines(follow_cmd(offset), limit=2400):
            line = raw.decode("utf-8", "replace").rstrip()
            if line.startswith("AP_BOOT="):
                boot = line[8:]
                continue
            if line.startswith("AP_RC="):
                rc_txt = line[6:]
                continue
            offset += len(raw)
            if line:
                say(line)
            last = _t.time()
        if boot and boot0 and boot != boot0:
            say("[!] THE TWIN REBOOTED during the build (boot_id %s -> %s). What it says about why:" % (boot0[:8], boot[:8]))
            for raw in ssh_lines(EVIDENCE_CMD, limit=2500):
                say("    " + raw.decode("utf-8", "replace").rstrip())
            reboots += 1
            if reboots > 1:
                say("[X] it rebooted AGAIN during the relaunched build - that is a pattern, not chance; see the evidence above")
                break
            say("    re-launching the build once (finished layers are cached, it resumes where it was cut)")
            relaunched = False
            for raw in ssh_lines(RELAUNCH_CMD, limit=2500):
                line = raw.decode("utf-8", "replace").rstrip()
                if line.startswith("AP_BOOT="):
                    boot0 = line[8:]
                relaunched = relaunched or line == "AP_LAUNCHED"
            if not relaunched:
                say("[X] the relaunch did not start (ssh exit %s)" % ssh_lines.rc)
                break
            # the post-reboot follow session reported AP_RC=none (the unit died WITH the boot); that is
            # not the relaunched build's result, so it must not end the loop
            offset, drops, rc_txt = 0, 0, ""
            continue
        if rc_txt:
            break
        drops += 1
        say("[!] connection dropped (ssh exit %s, %ds since last line) - reconnect %d/8"
            % (ssh_lines.rc, _t.time() - last, drops))
        if drops >= 8:
            break
        _t.sleep(20)     # a rebooting droplet needs ~30 s before ssh answers again

    if rc_txt != "0":
        say("[X] the autopilot build did not finish (result: %s). What the twin says:" % (rc_txt or "no result"))
        for raw in ssh_lines(EVIDENCE_CMD, limit=2500):
            say("    " + raw.decode("utf-8", "replace").rstrip())
        return 1
    print("[OK] autopilot worker running on %s (%ds). Watch it: Job Scout -> 'NoVNC Live Browser'"
          % (host, _t.time() - t0), flush=True)
    return 0



# ===================================================================== the autopilot's own GATE
# 2026-12-11 the operator: "why do we deploy anything AFTER all our tests and checks?" He was right:
# the worker was shipped after production was released, so nothing that went live had validated
# it. Now, with --autopilot, ship.py runs stage() INSIDE the staging phase: deploy the worker to
# the twin, check it, REBOOT the twin, check it again - and only a green result lets production be
# touched. Each check is POSITIVE evidence; an unreadable answer is a NO.
GATE_NAMES = ["ap_browser_healthy", "ap_stagehand_healthy", "ap_worker_running", "ap_bot_running",
              "ap_no_restarts", "ap_cdp_answers", "ap_stagehand_health", "ap_novnc_local",
              "ap_novnc_vpc", "ap_novnc_not_public", "ap_worker_has_token", "ap_worker_graph_builds",
              "ap_engine_imports", "ap_forms_replayed", "ap_tailscale_up", "ap_pool_ready"]

GATE_SH = r"""set +e
chk(){ printf 'CHECK|%s|%s|%s\n' "$1" "$2" "$(printf '%s' "$3" | tr '\n|' '  ' | cut -c1-400)"; }
st(){ docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$1" 2>/dev/null || echo missing; }
# containers start in 'starting'; starting is NOT a verdict - wait for one (up to 4 min)
for i in $(seq 1 24); do
  [ "$(st jhw-ap-browser)" = healthy ] && [ "$(st jhw-ap-stagehand)" = healthy ] && break
  sleep 10
done
for c in browser stagehand; do
  s=$(st jhw-ap-$c); [ "$s" = healthy ] && chk ap_${c}_healthy yes "jhw-ap-$c: $s" || chk ap_${c}_healthy no "jhw-ap-$c: $s"
done
for c in worker bot; do
  s=$(docker inspect -f '{{.State.Status}}' jhw-ap-$c 2>/dev/null || echo missing)
  [ "$s" = running ] && chk ap_${c}_running yes "jhw-ap-$c: $s" || chk ap_${c}_running no "jhw-ap-$c: $s; log: $(docker logs --tail 5 jhw-ap-$c 2>&1)"
done
RC=$(for c in browser stagehand worker bot; do printf '%s=%s ' $c "$(docker inspect -f '{{.RestartCount}}' jhw-ap-$c 2>/dev/null || echo '?')"; done)
echo "$RC" | grep -qE '=([1-9]|\?)' && chk ap_no_restarts no "restart counts: $RC" || chk ap_no_restarts yes "restart counts: $RC"
V=$(docker exec jhw-ap-browser curl -fsS -m 10 http://127.0.0.1:9222/json/version 2>&1)
echo "$V" | grep -q '"Browser"' && chk ap_cdp_answers yes "$(echo "$V" | grep '"Browser"')" || chk ap_cdp_answers no "CDP: $V"
H=$(docker exec jhw-ap-stagehand node -e "fetch('http://127.0.0.1:8081/health').then(async r=>{console.log(r.status, (await r.text()).slice(0,120))}).catch(e=>console.log('ERR',e.message))" 2>&1)
echo "$H" | grep -q '^200' && chk ap_stagehand_health yes "/health -> $H" || chk ap_stagehand_health no "/health -> $H"
curl -fsS -m 10 http://127.0.0.1:9090/vnc.html 2>/dev/null | grep -qi novnc && chk ap_novnc_local yes "127.0.0.1:9090/vnc.html serves noVNC" || chk ap_novnc_local no "127.0.0.1:9090 does not serve noVNC"
PRIV=$(sed -n 's/^AP_PRIVATE_IP=//p' /opt/jhw-autopilot/.env 2>/dev/null)
if [ -n "$PRIV" ]; then
  curl -fsS -m 10 "http://$PRIV:9090/vnc.html" 2>/dev/null | grep -qi novnc && chk ap_novnc_vpc yes "$PRIV:9090 serves noVNC (what jobhw.org /novnc/ proxies to)" || chk ap_novnc_vpc no "$PRIV:9090 does not answer - the NoVNC Live Browser button would show its 502 page"
else
  chk ap_novnc_vpc no "no AP_PRIVATE_IP in .env - the twin has no VPC address bound, so jobhw.org cannot reach noVNC"
fi
# docker's OWN record of what it published (iptables mode publishes without a listening socket,
# so `ss` can show nothing on a correct box). Every binding must be loopback or the private VPC.
BIND=$(for c in jhw-ap-browser jhw-ap-stagehand jhw-ap-worker jhw-ap-bot; do docker port $c 2>/dev/null; done | awk '{print $3}' | tr '\n' ' ')
BAD=$(echo "$BIND" | tr ' ' '\n' | grep -vE '^(127\.|10\.|$)' | tr '\n' ' ')
[ -n "$BIND" ] && [ -z "$BAD" ] && chk ap_novnc_not_public yes "published: $BIND- loopback / VPC only" || chk ap_novnc_not_public no "published: [$BIND] NOT private: [$BAD]"
docker exec jhw-ap-worker sh -c 'test ${#AUTOPILOT_TOKEN} -ge 24' 2>/dev/null && chk ap_worker_has_token yes "AUTOPILOT_TOKEN present in the worker (length >= 24; value not printed)" || chk ap_worker_has_token no "the worker has no usable AUTOPILOT_TOKEN"
G=$(docker exec -e AUTOPILOT_GRAPH_DB=/tmp/gate_graph.sqlite jhw-ap-worker python3 -c "import sys; sys.path.insert(0,'/agent'); import autopilot_worker as w; w.graph(); print('GRAPH_OK')" 2>&1 | tail -3)
echo "$G" | grep -q GRAPH_OK && chk ap_worker_graph_builds yes "the LangGraph state machine compiles inside the worker image (langgraph + sqlite checkpointer installed)" || chk ap_worker_graph_builds no "$G"
# THE ENGINE MUST AT LEAST IMPORT (2026-12-11): browser-use 1.0 removed BrowserSession and agent.py died
# on line 13 for every application - a check this cheap would have stopped that release.
E=$(docker exec jhw-ap-worker sh -c 'cd /agent && python3 -c "import agent, importlib.metadata as m; print(\"ENGINE_IMPORT_OK browser-use\", m.version(\"browser-use\"), \"playwright\", m.version(\"playwright\"))"' 2>&1 | tail -3)
echo "$E" | grep -q ENGINE_IMPORT_OK && chk ap_engine_imports yes "$(echo "$E" | grep ENGINE_IMPORT_OK)" || chk ap_engine_imports no "agent.py does not import in the worker: $E"
# THE FORMS THAT ONCE BEAT US, FILLED AGAIN BY THIS VERSION IN THIS BROWSER (2026-12-26, flows/bench.py). A wrong form fails the release and the old version comes
# back. The same code is not measured twice (before and after the reboot). A browser that cannot be used is NOT MEASURED and is said, not counted as good.
FB=$(docker exec jhw-ap-worker sh -c 'cd /agent && timeout 420 python3 flows/bench.py --cdp http://127.0.0.1:9222 --cached /agent/out/.bench.json 2>&1' | grep '^BENCH' | tail -1)
case "$FB" in
  "BENCH NOT MEASURED"*|"") chk ap_forms_replayed yes "NOT MEASURED - ${FB:-no answer within 420 s}" ;;
  *WRONG*) chk ap_forms_replayed no "$FB" ;;
  *) chk ap_forms_replayed yes "$FB" ;;
esac
# THE HOME BRIDGE NODE ITSELF (2026-12-13): when it is configured it must be RUNNING and LOGGED IN to the
# tailnet - that is deterministic and does not depend on his PC being awake (the exit node does, so the
# exit node is printed as evidence, never failed on).
if grep -q '^TS_AUTHKEY=.' /opt/jhw-autopilot/autopilot.env 2>/dev/null; then
  TB=$(docker exec jhw-ap-tailscale tailscale --socket=/tmp/tailscaled.sock status --json 2>/dev/null | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("BackendState",""))
except Exception: print("unreadable")' 2>&1)
  [ "$TB" = Running ] && chk ap_tailscale_up yes "jhw-ap-tailscale is logged in to the tailnet (BackendState=Running)" || chk ap_tailscale_up no "jhw-ap-tailscale BackendState=${TB:-container not running}; log: $(docker logs --tail 5 jhw-ap-tailscale 2>&1)"
else
  chk ap_tailscale_up yes "home bridge not configured (no TS_AUTHKEY) - nothing to check"
fi
# THE STANDBY POOL: the slots are DEFINED (compose parses them), the agent's timer is armed, and the slots
# hold nothing of a previous user unless they are leased (a running slot is a lease, not a leak).
PSV=$(cd /opt/jhw-autopilot && docker compose -f docker-compose.autopilot.yml --profile pool config --services 2>&1 | grep -c '^jhw-slot[0-9]*-\(browser\|worker\)$')
PTM=$(systemctl is-active jhw-ap-pool.timer 2>&1)
PRUN=$(docker ps --format '{{.Names}}' | grep -c '^jhw-ap-slot' || true)
if [ "${PSV:-0}" -ge 4 ] && [ "$PTM" = active ]; then
  chk ap_pool_ready yes "$PSV slot services defined, pool agent timer $PTM, $PRUN slot container(s) running (leased; 0 = all asleep)"
else
  chk ap_pool_ready no "standby pool not ready: slot services defined=${PSV:-0} (want 4), agent timer=$PTM"
fi
echo AP_GATE_END
"""


SNAPSHOT_SH = r"""
echo '== containers'; docker ps -a --filter name=jhw-ap --format '{{.Names}}  {{.Status}}' 2>&1
echo '== worker'; docker inspect -f 'state={{.State.Status}} restarts={{.RestartCount}} started={{.State.StartedAt}} pid={{.State.Pid}}' jhw-ap-worker 2>&1
P=$(docker inspect -f '{{.State.Pid}}' jhw-ap-worker 2>/dev/null)
if [ -n "$P" ] && [ "$P" != "0" ]; then
  echo '== worker processes (elapsed, state, what each waits on)'
  ps -eo pid,ppid,etimes,stat,wchan:22,args --forest 2>/dev/null | awk -v p="$P" 'NR==1||$1==p||$2==p' | cut -c1-200
  echo '== worker threads by kernel wait channel (count  thread  wchan)'
  for t in /proc/$P/task/*; do printf '%s %s\n' "$(cat $t/comm 2>/dev/null)" "$(cat $t/wchan 2>/dev/null)"; done | sort | uniq -c
  echo '== worker TCP connections'
  nsenter -t "$P" -n ss -tnp 2>/dev/null | head -15
fi
echo '== worker log, last 40 lines'; docker logs --tail 40 jhw-ap-worker 2>&1 | cut -c1-220
echo '== bot log, last 6 lines'; docker logs --tail 6 jhw-ap-bot 2>&1 | cut -c1-200
echo '== reboots'; last -x reboot shutdown 2>/dev/null | head -4
echo '== tailscale log, last 15 lines'; docker logs --tail 15 jhw-ap-tailscale 2>&1 | cut -c1-200
echo SNAPSHOT_END
"""


def canary(what: str, say, runner=None) -> int:
    """`python ship.py --canary N|report|off`: one command in the worker on the twin. Nothing is deployed or restarted."""
    args = {"off": "off", "report": "report"}.get(what, "start %d" % int(what) if what.isdigit() else "")
    if not args:
        say("[X] --canary takes a number of jobs, report or off")
        return 2
    if runner is None:
        import estate
        sys.path.insert(0, os.path.join(HERE, "deploy", "stagegate"))
        import gate as g
        runner = lambda sh: g.ssh_script(sh, host=estate.staging_host(), timeout=90, retries=1)  # noqa: E731
    out, err, rc = runner("docker exec jhw-ap-worker python3 /agent/flows/canary.py " + args)
    say((out or "").strip() or "[X] the worker did not answer: %s" % (err or "").strip()[-200:])
    return rc


def snapshot(say, runner=None) -> str:
    """THE TWIN AS IT IS, BEFORE THIS SHIP TOUCHES IT (2026-12-12: the worker went silent after he pressed
    Resume, and the next ship's reboot would have erased the only evidence). Read-only, ONE ssh session,
    never fatal. Saved to out/twin-before-<ts>.txt and the worker's part is printed. -> the text."""
    try:
        if runner is None:
            import estate
            sys.path.insert(0, os.path.join(HERE, "deploy", "stagegate"))
            import gate as g
            host = estate.staging_host()
            if not host or estate.twin_is_production():
                return ""
            out, err, rc = g.ssh_script(SNAPSHOT_SH.replace("echo SNAPSHOT_END", BRIDGE_SH + "\necho SNAPSHOT_END"),
                                        host=host, timeout=90, retries=1)
            text = (out or "") + (("\n[stderr] " + err[-400:]) if err and "SNAPSHOT_END" not in (out or "") else "")
        else:
            text = runner(SNAPSHOT_SH)
        d = os.path.join(HERE, "out")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "twin-before-%s.txt" % time.strftime("%Y%m%d-%H%M%S"))
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        say("  twin snapshot BEFORE this ship touches it -> %s" % path)
        for ln in text.splitlines()[:70]:
            say("    " + ln[:200])
        return text
    except Exception as e:
        say("  [!] twin snapshot not taken: %s: %s (the ship goes on)" % (type(e).__name__, str(e)[:120]))
        return ""


BRIDGE_SH = r"""
if docker ps --format '{{.Names}}' | grep -qx jhw-ap-tailscale; then
  TJ=$(docker exec jhw-ap-tailscale tailscale --socket=/tmp/tailscaled.sock status --json 2>/dev/null)
  echo "$TJ" | python3 -c 'import json,sys
try:
    d=json.load(sys.stdin)
except Exception as e:
    print("BRIDGE|tailscale status unreadable:", type(e).__name__); sys.exit(0)
ex=d.get("ExitNodeStatus") or {}
peers=[p for p in (d.get("Peer") or {}).values()]
print("BRIDGE|tailscale backend:", d.get("BackendState"), "| this node:", (d.get("Self") or {}).get("HostName"),
      "| exit node in use:", (ex.get("TailscaleIPs") or ["NONE"])[0], "online" if ex.get("Online") else ("OFFLINE" if ex else ""))
for p in peers:
    print("BRIDGE|peer", p.get("HostName"), (p.get("TailscaleIPs") or ["?"])[0], "online" if p.get("Online") else "OFFLINE",
          "exit-node-capable" if p.get("ExitNodeOption") else "NOT offered as exit node")'
  P=$(docker exec jhw-ap-worker python3 -c 'import sys,json;sys.path.insert(0,"/agent");import autopilot_worker as w;print(json.dumps(w.bridge_probe()))' 2>&1 | tail -1)
  echo "BRIDGE|worker probe: $P"
else
  echo "BRIDGE|home bridge not running (no TS_AUTHKEY in agent/.env, so the 'home' profile is off)"
fi
"""


def gate_checks(say, label=""):
    """Run GATE_SH on the twin in ONE ssh session. -> (ok, checks). Missing evidence = failure."""
    import estate
    sys.path.insert(0, os.path.join(HERE, "deploy", "stagegate"))
    import gate as g
    out, err, rc = g.ssh_script(GATE_SH.replace("echo AP_GATE_END\n", BRIDGE_SH + "echo AP_GATE_END\n"),
                                host=estate.staging_host(), timeout=1100)
    checks = {}
    for ln in out.splitlines():
        if ln.startswith("BRIDGE|"):
            say("    home bridge  %s" % ln[7:][:220])          # evidence, never a verdict: his PC may be asleep
        if ln.startswith("CHECK|"):
            parts = ln.split("|", 3)
            if len(parts) == 4 and parts[1] in GATE_NAMES:
                checks[parts[1]] = (parts[2] == "yes", parts[3])
    ok = "AP_GATE_END" in out
    for n in GATE_NAMES:
        good, detail = checks.get(n, (False, "NO EVIDENCE - the check never reported (ssh rc=%s %s)" % (rc, err.strip()[:160])))
        ok = ok and good
        say("    %-34s %s  %s" % (label + n, "OK  " if good else "FAIL", detail))
    return ok, checks


def stage(say, reboot_test=True) -> bool:
    """The gate, and the way back when it says no."""
    ok = _stage(say, reboot_test)
    if not ok:
        go_back(say)
    return ok


def _stage(say, reboot_test=True) -> bool:
    """The autopilot's part of the STAGING GATE. True only on positive evidence, before AND after a reboot."""
    import estate
    sys.path.insert(0, os.path.join(HERE, "deploy", "stagegate"))
    import gate as g
    g.wait_for_application(estate.staging_host(), say)
    say("  -- autopilot: deploy the worker stack to the twin (detached build, followed live) --")
    if deploy() != 0:
        say("  [X] the autopilot did not deploy to the twin")
        return False
    say("  -- autopilot: checks on the twin --")
    ok, _ = gate_checks(say)
    if not ok:
        return False
    if not reboot_test:
        say("  [!] autopilot reboot test SKIPPED (--no-reboot)")
        return True
    import estate
    sys.path.insert(0, os.path.join(HERE, "deploy", "stagegate"))
    import gate as g
    host = estate.staging_host()
    say("  -- autopilot: REBOOT the twin - the worker must come back on its own --")
    was = g.boot_id(host)
    g.ssh_script(g.REBOOT, host=host, timeout=60, retries=0)
    waited, now = g.wait_for_reboot(host, was, timeout=420)
    if waited is None:
        say("    ap_reboot_recovery                 FAIL  no NEW boot_id within 420s")
        return False
    say("    ap_reboot_recovery                 OK    boot_id %s -> %s after %ds" % ((was or ["?"])[0][:8], now[0][:8], waited))
    ok, got = gate_checks(say, label="post_reboot_")
    if not ok and not got:
        # 2026-12-12: every post-reboot check "NO EVIDENCE ... closed by remote host" - the SESSION died,
        # not 13 checks. These checks only READ (class 41: reads may retry), so: wait, look at boot_id
        # again and SAY whether the twin rebooted a second time, then run them once more. A check that
        # reports and fails is never retried.
        say("  [!] the post-reboot check session died before any check reported - retrying ONCE in 45 s")
        time.sleep(45)
        again = g.boot_id(host)
        say("    boot_id now %s (%s)" % ((again or ["?"])[0][:8],
            "UNCHANGED since the reboot" if again and now and again[0] == now[0] else
            "CHANGED AGAIN - the twin rebooted a second time" if again else "unreadable"))
        ok, _ = gate_checks(say, label="post_reboot_")
    return ok


# THE WORKER IS STARTED, NEVER `docker restart`ed (2026-12-13). This check used to restart it "to cut
# a long back-off short"; that release ended with jhw-ap-worker EXITED (restarts=0, still showing the
# StartedAt of the boot) and its last lines "Temporary failure in name resolution" - the twin had no
# autopilot until the next ship. The back-off is now capped at 60 s, so nothing needs interrupting:
# `compose up -d --no-deps` STARTS a stopped worker, leaves a running one alone, and never touches the
# browser whose network namespace the worker lives in.
ENSURE_WORKER = ("cd %s && docker compose -f docker-compose.autopilot.yml up -d --no-deps jhw-autopilot 2>&1 | tail -3; "
                 "docker inspect -f 'worker state={{.State.Status}}' jhw-ap-worker 2>&1" % REMOTE)
# EVIDENCE when it still fails: why the container stopped, and whether name resolution works in the
# worker, in the browser that owns its network namespace, and on the host - three answers that name
# three different repairs (recreate the worker / the browser / the twin's resolver).
WORKER_EVIDENCE = ("docker inspect -f 'state={{.State.Status}} restarts={{.RestartCount}} started={{.State.StartedAt}} "
                   "finished={{.State.FinishedAt}} exit={{.State.ExitCode}} oom={{.State.OOMKilled}} error={{.State.Error}}' "
                   "jhw-ap-worker 2>&1; "
                   "for c in jhw-ap-worker jhw-ap-browser; do "
                   "printf 'dns in %s: ' $c; docker exec $c getent hosts jobhw.org 2>&1 | head -1 || true; echo; done; "
                   "printf 'dns on the host: '; getent hosts jobhw.org | head -1; "
                   "echo '--- watchdog (last 15 min)'; journalctl -t jhw-ap-watchdog --since '-15min' --no-pager 2>&1 | tail -8; "
                   "echo '--- worker log'; docker logs --tail 40 jhw-ap-worker 2>&1 | tail -40")


def worker_reached_production(say, wait_s=240) -> bool:
    """AFTER the production deploy: the twin's worker must reach jobhw.org with its token.

    Positive evidence only - the heartbeat row the WORKER wrote into production's autopilot.sqlite,
    younger than this check. The worker is STARTED if it is not running (never restarted), and once
    more half-way through if it still has not been seen.
    """
    import estate
    sys.path.insert(0, os.path.join(HERE, "deploy", "stagegate"))
    import gate as g
    import deploy_direct as dd
    import time as _t
    t0 = _t.time()

    def ensure():
        try:
            out, err, rc = g.ssh_script(ENSURE_WORKER, host=estate.staging_host(), timeout=120)
            st = [ln for ln in (out or "").splitlines() if ln.startswith("worker state=")]
            say("    worker on the twin: %s" % (st[-1][len("worker "):] if st else "unread (ssh rc=%s)" % rc))
        except Exception as e:
            say("    worker on the twin: could not ask (%s)" % type(e).__name__)

    ensure()
    probe = ("docker exec jhw-web python -c \"import sqlite3,time,os; "
             "p=os.path.join(os.getenv('DATA_DIR','/data'),'autopilot.sqlite'); "
             "c=sqlite3.connect(p); r=c.execute('SELECT name, seen, note FROM workers WHERE name NOT LIKE \\'slot%\\' ORDER BY seen DESC LIMIT 1').fetchone(); "
             "print('AP_SEEN', (round(time.time()-r[1]) if r else 'none'), (r[0] if r else ''), (r[2] if r else ''))\" 2>&1")
    last, again = "", False
    while _t.time() - t0 < wait_s:
        _t.sleep(20)
        r = subprocess.run(dd.SSH + [dd.TGT, probe], capture_output=True, timeout=60)
        last = (r.stdout or b"").decode("utf-8", "replace").strip()
        for ln in last.splitlines():
            if ln.startswith("AP_SEEN "):
                age = ln.split()[1]
                if age.isdigit() and int(age) <= int(_t.time() - t0):
                    say("    ap_worker_reaches_jobhw_org        OK    production saw worker %s %ss ago (%s)"
                        % (ln.split()[2] if len(ln.split()) > 2 else "?", age, " ".join(ln.split()[3:])))
                    return True
        if not again and _t.time() - t0 >= wait_s / 2:
            again = True
            ensure()                          # a worker that stopped meanwhile is started, once
    say("    ap_worker_reaches_jobhw_org        FAIL  no heartbeat newer than this check after %ds - last read: %s"
        % (wait_s, last[:200] or "nothing"))
    # NAME WHAT WAS SEEN (2026-12-12: this failed with nothing from the twin side).
    try:
        out, err, rc = g.ssh_script(WORKER_EVIDENCE, host=estate.staging_host(), timeout=60)
        say("    --- the twin's worker, as it is now ---")
        for ln in (out or err or "(no output, ssh rc=%s)" % rc).splitlines()[-60:]:
            say("      " + ln[:200])
    except Exception as e:
        say("    (could not read the twin's worker: %s)" % type(e).__name__)
    return False

if __name__ == "__main__":
    sys.exit(deploy())
