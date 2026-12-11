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

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.join(HERE, "agent")
REMOTE = "/opt/jhw-autopilot"
SHIP = ["agent.py", "autopilot_worker.py", "ask.py", "obs.py", "tailor.py", "stealth.py", "jhw_bot.py",
        "Dockerfile", "requirements.txt", "supervisord.conf", "run-chrome.sh", "docker-compose.autopilot.yml",
        "flows", "templates", "userdata", "bot", "stagehand-svc"]
OUT_FILES = ["ats_accounts.json", "learned_answers.json"]
SKIP_EXT = (".old", ".bak", ".rar", ".pyc", ".zip")
ENV_FROM_AGENT = ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "JHW_WORKDAY_EMAIL", "JHW_WORKDAY_PASSWORD",
                  "JHW_MAIL_USER", "JHW_MAIL_PASS"]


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
        "JHW_BOT_MODELS": "deepseek-v4.1-flash-1017,mistral-3-14B,kimi-k2.6",
    })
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


# Runs on the TWIN every 60 s (systemd timer). Three consecutive minutes of a browser that does not
# answer CDP = `docker restart` it - the case the in-worker watchdog cannot fix, because a hung
# Chrome also ignores the CDP Browser.close the worker sends. Every action is logged to journald.
WATCHDOG = r"""#!/bin/sh
STATE=/run/jhw-ap-watchdog.fails
docker inspect jhw-ap-browser >/dev/null 2>&1 || exit 0
if docker exec jhw-ap-browser curl -fsS -m 10 http://127.0.0.1:9222/json/version >/dev/null 2>&1; then
  echo 0 > "$STATE"; exit 0
fi
N=$(( $(cat "$STATE" 2>/dev/null || echo 0) + 1 )); echo "$N" > "$STATE"
logger -t jhw-ap-watchdog "browser not answering CDP ($N/3)"
if [ "$N" -ge 3 ]; then
  logger -t jhw-ap-watchdog "restarting jhw-ap-browser and jhw-ap-stagehand"
  docker restart jhw-ap-browser jhw-ap-stagehand >/dev/null 2>&1
  echo 0 > "$STATE"
fi
"""


def _keep(name: str) -> bool:
    base = os.path.basename(name)
    return not (base.endswith(SKIP_EXT) or base == "__pycache__" or base.startswith("."))


def payload() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for rel in SHIP:
            p = os.path.join(AGENT, rel)
            if not os.path.exists(p):
                print("  [!] not found, not shipped: agent/%s" % rel, flush=True)
                continue
            tf.add(p, arcname=rel, filter=lambda ti: ti if _keep(ti.name) else None)
        for f in OUT_FILES:
            p = os.path.join(AGENT, "out", f)
            if os.path.isfile(p):
                tf.add(p, arcname="out/" + f)
    return buf.getvalue()


def script(b64: str, env: str) -> str:
    """The whole remote job. Secrets arrive inside the script on STDIN - never in argv."""
    return "\n".join([
        "set -euo pipefail",
        "umask 077",
        "mkdir -p %s && chmod 700 %s && cd %s" % (REMOTE, REMOTE, REMOTE),
        "echo '== unpack =='",
        "base64 -d > /tmp/ap.tgz <<'B64'", b64, "B64",
        "tar -xzf /tmp/ap.tgz -C %s && rm -f /tmp/ap.tgz" % REMOTE,
        # root-owned, 600: the worker runs as root WITHOUT capabilities (cap_drop ALL), so it can read
        # files it OWNS and nothing else - a chown to another uid would lock it out of its own data
        "mkdir -p out out/asks && chown -R 0:0 out userdata && (chmod 600 out/*.json 2>/dev/null || true)",
        "echo '== autopilot.env (chmod 600) =='",
        "cat > autopilot.env <<'ENV'", env.rstrip("\n"), "ENV",
        "chmod 600 autopilot.env",
        "echo '== the private VPC address noVNC is published on (never 0.0.0.0) =='",
        # eth1 = DigitalOcean's VPC interface. NOT any 10.x: eth0 also carries a 10.19.x ANCHOR address.
        "PRIV=$(ip -4 -o addr show dev eth1 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -1 || true)",
        "if [ -n \"$PRIV\" ]; then echo \"AP_PRIVATE_IP=$PRIV\" > .env; echo \"  noVNC on $PRIV:9090 (VPC only)\"; else echo '  [!] no 10.x VPC address - noVNC stays 127.0.0.1 only'; : > .env; fi",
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
        "echo '== build + start (own project: jhw-autopilot) =='",
        "docker compose -f docker-compose.autopilot.yml up -d --build 2>&1 | tail -25",
        "sleep 20",
        "docker ps --filter name=jhw-ap- --format '{{.Names}} {{.Status}}'",
        "echo '== worker log (last 15) =='",
        "docker logs --tail 15 jhw-ap-worker 2>&1 || true",
        "echo AUTOPILOT_DEPLOY_DONE",
    ]) + "\n"


def deploy() -> int:
    import estate
    host = estate.staging_host()
    if not host or estate.twin_is_production():
        print("[X] no staging twin (or it points at production) - the autopilot only runs on the twin", flush=True)
        return 2
    os.environ["DROPLET_HOST"] = host
    import deploy_direct as dd                     # its ssh options / key, ONE definition
    tok = ensure_token()
    body = payload()
    print("  shipping %d KB of agent code + profile to %s:%s" % (len(body) // 1024, host, REMOTE), flush=True)
    s = script(base64.b64encode(body).decode(), env_body(tok))
    r = subprocess.run(dd.SSH + ["%s@%s" % (dd.USER, host), "bash -s"], input=s.encode(),
                       capture_output=True, timeout=1800)
    out = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
    print(out[-6000:], flush=True)
    if r.returncode or "AUTOPILOT_DEPLOY_DONE" not in out:
        print("[X] the autopilot deploy did not finish (exit %d) - see above" % r.returncode, flush=True)
        return 1
    print("[OK] autopilot worker running on %s. Watch the browser:  ssh -L 9090:127.0.0.1:9090 %s@%s  ->  http://localhost:9090/vnc.html"
          % (host, dd.USER, host), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(deploy())
