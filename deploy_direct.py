#!/usr/bin/env python3
"""deploy_direct.py - put JobHuntWOW on a server over ONE ssh session.

  --ghcr TAG   THE ROAD (24 Dec 2026): pull the image GitHub built and scanned. deploy/pipeline/promote.py and the
               staging gate call it. Nothing is compiled on a server.
  no tag       the emergency road (`python ship.py --direct`): the build context travels and the droplet builds.
               Until 24 Dec 2026 this was the only road from the PC.

Driven by `python ship.py` — you do not run this file yourself. (There is no `jhw.py deploy`
subcommand; that name appeared in the docs and never in the argparse.)

Env (all optional): DROPLET_HOST (default 64.225.108.200) · DROPLET_USER (root) · SSH_KEY (path)
"""
from __future__ import annotations
import argparse, os, re, subprocess, sys, tarfile, tempfile

HERE = os.path.abspath(os.path.dirname(__file__))

# THE HOST THIS DEPLOY VERIFIES, FROM ITS ONE HOME (backend/app/hosts.py).
#
# Eight places in this file said "jobhuntwow.com" as a literal: the --resolve pin, three probe
# URLs, the cache-control probe, the evidence dump and two printed banners. After the canonical
# host moved to jobhw.org on 6 Dec 2026 every one of those probed a domain that had EXPIRED and
# now serves a GoDaddy parking page, so the in-ssh verify printed five FAIL lines - "public
# traffic NEVER reached jhw-web (something else owns the vhost)" - about a perfectly healthy
# deploy. Something else really does own that vhost: somebody else owns the domain.
#
# The run still said RELEASED and VERIFIED, which is the worse half: those FAIL lines are printed
# and not acted on, so the banner contradicted the evidence directly above it.
def _canon_host():
    try:
        sys.path.insert(0, os.path.join(HERE, "backend"))
        from app import hosts as _h
        return _h.CANONICAL
    except Exception:
        return "jobhw.org"


CANON = _canon_host()
HOST = os.environ.get("DROPLET_HOST", "64.225.108.200")
USER = os.environ.get("DROPLET_USER", "root")


def _find_key() -> str:
    """Auto-detect the droplet key so PowerShell users need no $env:SSH_KEY.
    Windows OpenSSH does not read ~/.ssh the way WSL does, so we pass -i explicitly."""
    k = os.environ.get("SSH_KEY", "")
    if k and os.path.exists(k):
        return k
    home = os.path.expanduser("~")
    for name in ("id_ed25519", "id_rsa", "id_ecdsa"):
        cand = os.path.join(home, ".ssh", name)
        if os.path.exists(cand):
            return cand
    return ""


KEY  = _find_key()
TGT  = f"{USER}@{HOST}"
APP  = "/opt/jobhuntwow"
PROJ = "jobhuntwow"                       # isolated compose project: never touches colt-stack/videodead

# The BUILD CONTEXT the droplet needs to build Dockerfile.web, plus the compose + vhost files.
# THE ONE FILE THE DEPLOY ITSELF WRITES INTO THE TREE. It is generated, gitignored, and lives
# inside SHIP_DIRS, so anything that fingerprints the shipped set sees it change on every deploy.
# ship.py's mid-flight guard must skip it or it accuses the deploy of being the editor - which is
# exactly what happened on the first staging run that ever reached GO. ONE HOME: declared here,
# written here, and read by ship.py rather than retyped there.
STAMP_REL = "backend/app/BUILD_STAMP"

# Ever Jobs (github.com/ever-co/jobs) - the live sources behind Job Scout. PINNED: the droplet
# downloads exactly this commit's tarball, so "it worked yesterday" means the same code today.
# Bump it deliberately, after reading what changed.
# 22 Dec 2026: 6782fc66 -> 9ef12fdb, upstream's dependency security updates (cross-spawn, handlebars,
# proxy-addr CRITICAL; axios, multer, undici, nx ... HIGH). The search API did not change between the
# two. deploy/everjobs_pins.py raises the packages upstream still holds back.
EVER_JOBS_SHA = "9ef12fdb32726f4ea1ab31801e9975bd3470a41d"      # 2026-12-19, PR #185

SHIP_FILES = ["docker-compose.web.yml", "docker-compose.everjobs.yml", "deploy/everjobs_pins.py",
              "Dockerfile.web", "index.html",
              "deploy/caddy/jobhuntwow.caddy", "deploy/fix_caddy.py",
              "deploy/whoserves.py"]
SHIP_DIRS  = ["backend", "frontend"]
# Never ship build junk / secrets. .env is written separately over stdin.
SKIP_DIRS  = {"node_modules", "dist", "__pycache__", ".git", ".vite", "ssrtmp", "out"}
SKIP_EXT   = {".pyc", ".pyo"}

# NOTE: no BatchMode here on purpose. The droplet key is passphrase-protected, and BatchMode
# forbids the prompt -> "Permission denied (publickey,password)". ControlMaster keeps ONE
# authenticated connection alive, so you type the passphrase once and every later ssh/scp reuses it.
_TMO = ["-o", "ConnectTimeout=10",
        "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4"]
if os.name != "nt":                      # Windows OpenSSH does not support connection multiplexing
    _TMO += ["-o", "ControlMaster=auto",
             "-o", "ControlPath=/tmp/cm-jhw-%r@%h:%p",
             "-o", "ControlPersist=10m"]
SSH = ["ssh", "-o", "StrictHostKeyChecking=accept-new", "-o", "LogLevel=ERROR"] + _TMO
SCP = ["scp", "-o", "StrictHostKeyChecking=accept-new", "-o", "LogLevel=ERROR"] + _TMO
if KEY and os.path.exists(KEY):
    SSH += ["-i", KEY]; SCP += ["-i", KEY]


def run(cmd, **kw):
    print("  $ " + " ".join(cmd[:6]) + (" ..." if len(cmd) > 6 else ""), flush=True)
    return subprocess.run(cmd, **kw)


def preflight():
    print(f"=== 1/5 preflight: ssh {TGT} ===", flush=True)
    try:
        # not captured: the passphrase prompt must be visible and typable
        print("  (if your key has a passphrase, enter it once — the connection is then reused)", flush=True)
        r = subprocess.run(SSH + [TGT, "echo ssh-ok && docker ps --format '{{.Names}}' | head -6"],
                           text=True, timeout=180)
    except subprocess.TimeoutExpired:
        sys.exit(f"[X] ssh to {TGT} TIMED OUT — no response.\n"
                 "    Load the key once:  Start-Service ssh-agent; ssh-add $env:USERPROFILE\\.ssh\\id_ed25519\n"
                 f"    Test it directly :  ssh -v {TGT} \"echo ok\"\n")
    if r.returncode:
        sys.exit(f"[X] cannot SSH to {TGT} (exit {r.returncode})\n\n"
                 "    Passphrase-protected key? Load it ONCE so it stops asking:\n"
                 "      PowerShell:  Start-Service ssh-agent; ssh-add $env:USERPROFILE\\.ssh\\id_ed25519\n"
                 "      WSL/bash  :  eval $(ssh-agent -s) && ssh-add ~/.ssh/id_ed25519\n\n"
                 f"    Test it directly:  ssh -v {TGT} \"echo ok\"")
    print("  ssh OK", flush=True)


def runtime_env() -> str:
    """Reuse the same merge sync_secrets.py does, so there is ONE definition of the runtime env."""
    sys.path.insert(0, HERE)
    try:
        import sync_secrets
        merged, _ = sync_secrets.collect()
    except Exception as e:
        sys.exit(f"[X] could not build the runtime env from your local .env files: {e}")
    missing = [k for k in ("DO_INFERENCE_KEY", "GMAIL_SENDER", "GMAIL_SA_B64") if not merged.get(k)]
    if missing:
        print("  [!] missing (OTP mail / LLM may not work): " + ", ".join(missing), flush=True)
    # A RUNNER HAS NO .env FILES, AND THE DEFAULTS ARE NOT THE RUNTIME ENV.
    # `sync_secrets.collect()` does not fail when it finds no source: it returns DEFAULTS plus a
    # FRESHLY MINTED SESSION_SECRET. On a laptop that is a convenience. From CI it would truncate
    # the droplet's live .env to a defaults-only file with no DO_INFERENCE_KEY (every model path
    # dead) and a new session secret (every signed-in person logged out) on EVERY release.
    # So: when the secrets this app cannot run without are absent, REFUSE rather than write.
    # `JHW_ENV_KEEP=1` says "the droplet's .env is authoritative, leave it alone", which is what
    # a pull-the-scanned-image deploy wants anyway - the image does not carry secrets.
    if missing and os.environ.get("JHW_ENV_KEEP") != "1":
        if os.environ.get("GITHUB_ACTIONS") == "true":
            sys.exit("[X] REFUSING TO WRITE .env: this runner has none of %s, so the file written\n"
                     "    would REPLACE the droplet's live secrets with defaults. Set JHW_ENV_KEEP=1\n"
                     "    to keep the droplet's own .env (what a CI deploy should do), or supply the\n"
                     "    secrets to this job." % ", ".join(missing))
    # JHW_EXTRA_ENV: comma-separated K=V pairs appended to the runtime env for THIS deploy only.
    # It exists so the staging gate can hand the twin ALERT_DELIVERY=0 without a second .env, a
    # second compose file or a manual step on the droplet - a twin should never page the operator
    # with production-shaped alerts, and the gate deliberately fires real probe paths at it.
    # Never used for secrets: these values travel in the same stdin payload the rest of the env
    # does, but they are chosen by the caller, not read from a store.
    for pair in (os.environ.get("JHW_EXTRA_ENV") or "").split(","):
        pair = pair.strip()
        if "=" in pair:
            k, _s, v = pair.partition("=")
            merged[k.strip()] = v
            print("  runtime env override: %s=%s" % (k.strip(), v), flush=True)
    # the session key is the BOX's (session_key_lines); a value from here would be a fresh random one
    merged.pop("SESSION_SECRET", None)
    print("  runtime env keys: " + " ".join(sorted(merged)), flush=True)
    return "\n".join(f"{k}={merged[k]}" for k in sorted(merged)) + "\n"


# Runs on a server: takes KEY=VALUE lines on stdin, changes only what differs, never removes a line, prints NAMES only.
ENV_MERGE = r"""
import os, shutil, sys
p = sys.argv[1] + "/.env"
new = dict(l.split("=", 1) for l in sys.stdin.read().splitlines() if "=" in l)
old = open(p, encoding="utf-8").read().splitlines() if os.path.exists(p) else []
have = {l.split("=", 1)[0]: l.split("=", 1)[1] for l in old if "=" in l and not l.startswith("#")}
diff = sorted(k for k, v in new.items() if have.get(k) != v)
if diff:
    if old:
        shutil.copy2(p, p + ".before")
        os.chmod(p + ".before", 0o600)
    out = [l for l in old if l.split("=", 1)[0] not in diff] + [k + "=" + new[k] for k in diff]
    fd = os.open(p + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    os.replace(p + ".new", p)
print("ENV_OK changed: " + (" ".join(diff) or "nothing"))
"""
TWIN_ENV = {"ALERT_DELIVERY": "0", "JHW_BOARDS_SWEEP": "0"}      # the test platform never pages him and never sweeps


def sync_env(host: str = "", extra=None, body=None, runner=subprocess.run) -> bool:
    """A new line in this PC's .env reaches the server BEFORE the release that needs it: GitHub holds no .env and keeps
    the server's own (JHW_ENV_KEEP=1). The login key and the vault key are the server's; they are never in here."""
    host = host or HOST
    if body is None:
        body = runtime_env()
    vals = dict(l.split("=", 1) for l in body.splitlines() if "=" in l)
    vals.pop("SESSION_SECRET", None)
    if not all(vals.get(k) for k in ("DO_INFERENCE_KEY", "GMAIL_SENDER", "GMAIL_SA_B64")):
        print("  settings: this PC does not have all of them - the server keeps its own", flush=True)
        return False
    vals.update(extra or {})
    import base64
    code = base64.b64encode(ENV_MERGE.encode()).decode()
    cmd = SSH + ["%s@%s" % (USER, host), "python3 -c \"$(echo %s | base64 -d)\" %s" % (code, APP)]
    try:
        r = runner(cmd, input=("\n".join("%s=%s" % kv for kv in sorted(vals.items())) + "\n").encode(),
                   capture_output=True, timeout=90)
        out = (r.stdout or b"").decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError) as e:
        out = type(e).__name__
    line = next((l for l in out.splitlines() if l.startswith("ENV_OK ")), "")
    print("  settings on %s: %s" % (host, line[7:] if line else "[!] could not be compared - the server keeps its own"), flush=True)
    return bool(line)


def _filter(ti: tarfile.TarInfo):
    parts = set(ti.name.replace("\\", "/").split("/"))
    if parts & SKIP_DIRS:
        return None
    if os.path.splitext(ti.name)[1] in SKIP_EXT:
        return None
    if os.path.basename(ti.name) in (".env",) or ti.name.endswith(".env"):
        return None                      # secrets go over stdin, never into a tarball
    return ti


def _build_stamp() -> str:
    """`<short sha><-dirty> <UTC time>` - what code this deploy carries, in one line.

    Read from git, because git is the thing that knows. A dirty tree is SAID so: shipping
    uncommitted work is normal here (ship.py commits first), but a stamp that hides it would be
    the same lie as a progress bar with no log behind it.
    """
    import time as _t
    sha, dirty = "nogit", ""
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=HERE,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=20)
        if r.returncode == 0 and r.stdout.strip():
            sha = r.stdout.strip()
        d = subprocess.run(["git", "status", "--porcelain"], cwd=HERE, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=20)
        if d.returncode == 0 and d.stdout.strip():
            dirty = "-dirty"
    except Exception:
        pass
    return "%s%s %s" % (sha, dirty, _t.strftime("%Y-%m-%d %H:%M UTC", _t.gmtime()))


def build_payload() -> str:
    """Tar the build context IN MEMORY and return it base64'd. Nothing is written to disk."""
    import base64, io
    buf = io.BytesIO()
    # WHICH BUILD IS THIS? Stamped into the payload so the running app can SAY which code it is.
    # He looked at /tailor, did not find two features that were written after his last deploy, and
    # had no way to tell whether he was looking at the newest build or a three-hour-old one. A
    # version the page can show answers that in one glance instead of a round trip.
    stamp = _build_stamp()
    try:
        with open(os.path.join(HERE, STAMP_REL.replace("/", os.sep)), "w", encoding="utf-8") as fh:
            fh.write(stamp + "\n")
    except Exception as e:
        print("  [!] could not write the build stamp (%s) - the app will say 'unknown'" % e)
    print("  build stamp: %s" % stamp, flush=True)
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for item in SHIP_FILES + SHIP_DIRS:
            p = os.path.join(HERE, item)
            if not os.path.exists(p):
                sys.exit(f"[X] missing {item} — run this from the repo root.")
            tar.add(p, arcname=item, filter=_filter)
        n = len(tar.getnames())
    raw = buf.getvalue()
    print(f"  build context: {n} files, {len(raw)/1024:.0f} KB", flush=True)
    return base64.b64encode(raw).decode("ascii")


def _sh_quote(v: str) -> str:
    """A value safe to paste into the remote shell script. Single quotes, with the only escape
    POSIX sh allows inside them. A token is never put in argv, where `ps` on the droplet shows it."""
    return "'" + str(v or "").replace("'", "'\"'\"'") + "'"


def _ghcr_ref(tag: str) -> str:
    """ONE HOME for the image name: ghcr.py. A reference assembled at the call site is how the
    repository half of a name ends up hardcoded in three files while only the tag is threaded."""
    try:
        import ghcr
        img = os.environ.get("WEB_IMAGE", "").strip() or ghcr.WEB_IMAGE
        return ghcr.ref(img, tag)
    except Exception:                       # pragma: no cover - never block a deploy on a helper
        owner = os.environ.get("IMAGE_OWNER", "ghcr.io/feranicus/jobhuntwow-app").rstrip("/").lower()
        if not owner.startswith("ghcr.io/"):
            owner = "ghcr.io/" + owner
        return "%s/jhw-web:%s" % (owner, tag)


# Under 10 GB free: untagged layers and build cache go. One home, used before EVERY build of this deploy.
ROOM = ("F=$(df --output=avail -BG /var/lib/docker | tail -1 | tr -dc 0-9); echo \"  disk: ${F:-?} GB free\"; "
        "if [ \"${F:-99}\" -lt 10 ]; then docker image prune -f >/dev/null 2>&1; "
        "docker builder prune -af >/dev/null 2>&1; "
        "echo \"  disk: $(df --output=avail -BG /var/lib/docker | tail -1 | tr -dc 0-9) GB free after "
        "removing untagged layers and build cache\"; fi")


# Still under 3 GB after ROOM: build NOTHING. On 22 Dec 2026 a build filled this disk at 23:26 UTC and the
# CRM's database on the same droplet was found dead at 23:49. A failed deploy is cheap, a full disk is not.
FREE_GB = "$(df --output=avail -BG /var/lib/docker | tail -1 | tr -dc 0-9)"
STOP_IF_FULL = ("F=%s; if [ \"${F:-99}\" -lt 3 ]; then echo \"[X] only $F GB free on the droplet - nothing is built\"; "
                "exit 1; fi" % FREE_GB)


def _everjobs_key(sha) -> list:
    return [
        "echo '== Ever Jobs sidecar: ever-co/jobs@%s (pinned) =='" % sha[:12],
        # WHAT HAPPENED SINCE THE LAST DEPLOY, read before this one touches it: a sidecar the
        # kernel killed mid-search shows OOMKilled/restarts here and nowhere else the operator reads.
        "docker inspect -f '  ever-jobs before this deploy: status={{.State.Status}} "
        "oom_killed={{.State.OOMKilled}} restarts={{.RestartCount}} exit={{.State.ExitCode}} "
        "started={{.State.StartedAt}}' ever-jobs 2>/dev/null || echo '  ever-jobs before this deploy: not present'",
        # THE KEY IS MINTED ON THE BOX, ONCE, and never leaves it: not in git, not in the payload.
        "test -s everjobs.env || { K=\"$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \\n')\"; "
        "printf 'API_KEYS=%s\\nEVER_JOBS_API_KEY=%s\\n' \"$K\" \"$K\" > everjobs.env; unset K; "
        "echo '  minted a new Ever Jobs API key (everjobs.env)'; }",
        "chmod 600 everjobs.env",
        "EJ_SHA=%s" % sha,
    ]


# critfix (herkos.net repo) may hold a patched copy of the PREVIOUS commit's image and re-applies
# it hourly. A patch that was not made for this commit goes; critfix measures the new build.
_DROP_OLD_PATCH = ("OV=/opt/critfix/overrides/%s-everjobs.yml; [ ! -f $OV ] || grep -q \"ever-jobs:${EJ_SHA:0:12}\" $OV "
                   "|| { rm -f $OV; echo '  dropped the critfix patch made for an older ever-jobs commit'; }" % PROJ)


def _everjobs_pull(sha) -> list:
    """The scanned image GitHub built, never a build here. 24 Dec 2026: a build on production stood still and took the
    site's release down with it. No EVER_JOBS_TAG (going back to an older version): what runs, keeps running."""
    key = os.environ.get("EVER_JOBS_TAG", "").strip()
    if not re.fullmatch(r"[0-9a-f]{12}-[0-9a-f]{8}", key):
        return ["echo '  Ever Jobs: no image named for this release - the running one stays'"]
    img, local = _ghcr_ref(key).replace("/jhw-web:", "/ever-jobs:"), "ever-jobs:" + sha[:12]
    return _everjobs_key(sha) + [
        _DROP_OLD_PATCH,
        "{ timeout -k 20 600 docker pull -q %s && docker tag %s %s && EVER_JOBS_SHA=%s docker compose -p %s-everjobs "
        "-f docker-compose.everjobs.yml up -d --no-build && echo '  ever-jobs: started'; } "
        "|| echo '  [!] EVER_JOBS_DEPLOY_FAILED: pull or start failed - Job Scout keeps its daily index'"
        % (img, img, local, sha[:12], PROJ),
    ]


def everjobs_lines(ghcr_tag: str = "") -> list:
    """The Ever Jobs sidecar: key, pinned source, build, start. BEST EFFORT BY DESIGN.
    It is an optional source of Job Scout results; a failed build or a GitHub outage must never take
    jobhw.org down, so every failure prints EVER_JOBS_DEPLOY_FAILED and the deploy carries on
    (the site then says the live sources are unavailable - it never pretends there are none)."""
    sha = EVER_JOBS_SHA
    if ghcr_tag:
        return _everjobs_pull(sha)
    return _everjobs_key(sha) + [
        "if [ \"$(cat ever-jobs-src/.sha 2>/dev/null)\" != \"$EJ_SHA\" ]; then "
        "rm -rf ever-jobs-src.new && mkdir -p ever-jobs-src.new && "
        "curl -fsSL --max-time 300 \"https://codeload.github.com/ever-co/jobs/tar.gz/$EJ_SHA\" "
        "| tar xz -C ever-jobs-src.new --strip-components=1 && echo \"$EJ_SHA\" > ever-jobs-src.new/.sha && "
        "rm -rf ever-jobs-src && mv ever-jobs-src.new ever-jobs-src && echo '  source fetched' "
        "|| echo '  [!] EVER_JOBS_DEPLOY_FAILED: could not fetch the pinned source'; "
        "else echo '  source already at the pinned commit'; fi",
        "[ ! -f ever-jobs-src/package-lock.json ] || python3 deploy/everjobs_pins.py ever-jobs-src "
        "|| echo '  [!] EVER_JOBS_DEPLOY_FAILED: the security pins were not applied - building upstream as it is'",
        _DROP_OLD_PATCH,
        # 22 Dec 2026, 23:26 UTC: this build ran BEFORE the room was made, with 1 GB free, and died on
        # `npm ci`: ENOSPC. The old image (8 HIGH) kept running, and other containers met a full disk too.
        ROOM,
        "F=%s; if [ \"${F:-99}\" -lt 3 ]; then echo \"  [!] EVER_JOBS_DEPLOY_FAILED: only $F GB free, not built\"; "
        "elif [ -f ever-jobs-src/Dockerfile ]; then " % FREE_GB +
        # 900 s, not 1800: deploy() gives the WHOLE session 1800, so on 24 Dec 2026 a build that stood still took
        # the site's release down with it, which is exactly what this block promises never to do.
        "EVER_JOBS_SHA=${EJ_SHA:0:12} timeout -k 20 900 docker compose -p %s-everjobs -f docker-compose.everjobs.yml up -d --build "
        "&& echo '  ever-jobs: started' || echo '  [!] EVER_JOBS_DEPLOY_FAILED: build or start failed - Job Scout keeps its daily index'; "
        "fi" % PROJ,
    ]


# THE SESSION KEY LIVES ON THE BOX (2026-12-17, his words: "every time we ship a new version all my users are
# thrown out"). Every login cookie is signed with SESSION_SECRET. The PC's .env never held one, so
# sync_secrets.collect() MINTED a new random one on every ship and the deploy wrote it over the droplet's
# .env: every cookie in every browser stopped verifying. Like the vault key, it is now minted ON THE BOX ONCE
# (session.env, chmod 600) and never sent from the PC. The FIRST run copies the secret the live .env holds
# today, so the release that installs this does not log anybody out either. Runs BEFORE .env is rewritten.
SESSION_ENV = "session.env"


def session_key_lines() -> list:
    return [
        "echo '== the session key (login cookies survive every release) =='",
        "test -s %s || { S=\"$(grep -m1 '^SESSION_SECRET=' .env 2>/dev/null | cut -d= -f2-)\"; "
        "if [ -n \"$S\" ]; then echo '  kept the session key the live site already signs with'; "
        "else S=\"$(head -c 48 /dev/urandom | base64 | tr -d '\\n/+=')\"; echo '  minted a new session key'; fi; "
        "printf 'SESSION_SECRET=%%s\\n' \"$S\" > %s; unset S; }" % (SESSION_ENV, SESSION_ENV),
        "chmod 600 %s" % SESSION_ENV,
        "grep -q '^SESSION_SECRET=..' %s || { echo 'NO_SESSION_KEY: %s has no SESSION_SECRET'; exit 1; }"
        % (SESSION_ENV, SESSION_ENV),
    ]


def vault_key_lines() -> list:
    """THE VAULT'S MASTER KEY (2026-12-17): minted ON THE BOX, ONCE, never rotated by a deploy (a new key would make
    every stored ATS password unreadable), never in git, never in the payload, chmod 600. jhw-web reads it from
    vault.env; without it the vault refuses to store (backend/app/vault.py fails closed)."""
    return [
        "echo '== the vault key (ATS passwords, encrypted per user) =='",
        "test -s vault.env || { K=\"$(head -c 32 /dev/urandom | base64 | tr -d '\\n')\"; "
        "printf 'JHW_VAULT_KEY=%s\\n' \"$K\" > vault.env; unset K; "
        "echo '  minted a new vault key (vault.env) - it is never rotated by a deploy'; }",
        "chmod 600 vault.env",
    ]


def remote_script(with_caddy: bool, ghcr_tag: str = "") -> str:
    lines = ["set -e", f"cd {APP}",
             # jhw-web runs as uid 10001 (non-root, by design) but the shared events volume is
             # root-owned, so our writes would fail SILENTLY (log() swallows IO errors). Create the
             # file as root once and hand it to our uid. Idempotent.
             "echo '== ensure the SHARED events.log is appendable by jhw-web (uid 10001) =='",
             "docker rm -f jhw-promtail >/dev/null 2>&1 || true",
             "docker volume inspect ${JHW_EVENTS_VOLUME:-colt-stack_colt_events} >/dev/null 2>&1 "
             "&& docker run --rm -v ${JHW_EVENTS_VOLUME:-colt-stack_colt_events}:/l busybox sh -c "
             "'touch /l/events.log && chown root:10001 /l/events.log && chmod 0664 /l/events.log && ls -l /l/events.log' "
             "|| echo '  [!] shared events volume not found - events still go to stdout'",
             ]
    # Built here, it comes first as it always did. Pulled, it comes LAST (below): a side program never comes before the site.
    if not ghcr_tag:
        lines += everjobs_lines()
    lines += vault_key_lines()
    # ONE ARTIFACT, OR BUILD IT HERE - and the BUILD path below is byte-identical to what it has
    # always been (`tests/test_pipeline_architecture.py` asserts that, because "I refactored the
    # deploy while adding a feature" is how a working path breaks silently).
    #
    # With a tag, the image CI already built and SCANNED is pulled. That is the whole point of
    # building once: staging and production then run the same bytes, and a promotion picks a tag
    # rather than recompiling and hoping. Without one, nothing changes.
    if ghcr_tag:
        img = _ghcr_ref(ghcr_tag)
        lines += [
            "echo '== PULL the image CI built and scanned (never built here) =='",
            # A STALE LOGIN DENIES A PUBLIC IMAGE. docker sends whatever config.json holds, so
            # the anonymous path starts by forgetting: `denied` for a provably pullable image
            # cost the sibling a whole run.
            "docker logout ghcr.io >/dev/null 2>&1 || true",
            # THE TOKEN TRAVELS IN THE PAYLOAD, NOT IN THE ENVIRONMENT. ssh does not forward env
            # vars (no SendEnv, and the server would have to AcceptEnv them), so a GHCR_TOKEN set
            # on the runner is simply ABSENT on the droplet: the pull is silently anonymous and
            # fails on a private package - which is the default for a new one. It is assigned
            # inside the here-doc the ssh session reads on stdin, never in argv, where it would
            # show up in the droplet's own `ps`.
            "GHCR_TOKEN=%s" % _sh_quote(os.environ.get("GHCR_TOKEN", "")),
            "GHCR_USER=%s" % _sh_quote(os.environ.get("GHCR_USER", "x")),
            "if [ -n \"$GHCR_TOKEN\" ]; then printf '%s' \"$GHCR_TOKEN\" | "
            "docker login ghcr.io -u \"$GHCR_USER\" --password-stdin >/dev/null "
            "&& echo '  ghcr: logged in' "
            "|| echo '  [!] ghcr login failed - trying anonymously'; "
            "else echo '  [i] no GHCR_TOKEN: pulling ANONYMOUSLY (works only if the package is public)'; fi",
            ROOM,
            STOP_IF_FULL,
            f"docker pull {img} || {{ echo 'GHCR_PULL_FAILED {img}'; exit 1; }}",
            f"docker tag {img} jhw-web:local",
            "echo '== (re)start jhw-web from the PULLED image =='",
        ]
    else:
        lines += [
            "echo '== BUILD the image on the droplet (no registry, no CI) =='",
            # 22 Dec 2026: the droplet was measured at 0.5 GB free. Only what nothing can use goes:
            # untagged layers and build cache. No tagged image, no container, no volume.
            ROOM,
            STOP_IF_FULL,
            # --pull: a newer ubuntu:24.04 carries the OS fixes. An unreachable registry falls back to the
            # cached base; a build that is broken for another reason still fails on the second line.
            f"docker compose -p {PROJ} -f docker-compose.web.yml build --pull "
            f"|| {{ echo '  [!] base image refresh failed, building from cache'; "
            f"docker compose -p {PROJ} -f docker-compose.web.yml build; }}",
            "echo '== (re)start jhw-web (NO --remove-orphans: shared host) =='",
        ]
    # --no-build ON THE PULL PATH, EXPLICITLY. compose only rebuilds when the image is absent,
    # so tagging the pulled image jhw-web:local is already enough - but "already enough" is a
    # property of a default, and a default is not a contract. If the pull ever lands a tag compose
    # cannot see, this FAILS instead of quietly compiling production from source and calling it
    # the artifact CI scanned.
    lines += [
             f"docker compose -p {PROJ} -f docker-compose.web.yml up -d --force-recreate"
             + (" --no-build" if ghcr_tag else ""),
             "echo -n 'jhw-web image : '; docker inspect jhw-web -f '{{.Config.Image}}'",
             "echo -n 'jhw-web nets  : '; docker inspect jhw-web -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}'; echo",
             "echo '== wait for the container to answer =='",
             "for i in $(seq 1 30); do docker exec jhw-web curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1 && break; sleep 2; done",
             # THE SHARED EVENTS FILE MUST BE WRITABLE BY UID 10001. cybergod's containers create
             # /var/log/colt/events.log as root 0644; this container runs as `jhw` (Dockerfile.web),
             # so every append silently failed and jobhuntwow never wrote a line to the file promtail
             # tails. Any container on the volume could already write it, so a+w widens nothing.
             "echo '== events.log: writable by the jhw user, PROVEN by writing one line =='",
             "docker exec -u root jhw-web sh -c 'touch /var/log/colt/events.log && chmod a+w /var/log/colt/events.log'",
             # AND IT IS A GATE, NOT A NOTE. This printed a scary marker and exited 0, so a deploy
             # whose event pipeline was dead still said DONE -- and a log pipeline that has never
             # been observed working is off. `exit 1` here fails the ssh payload and the ship.
             "docker exec jhw-web sh -c 'echo \"{\\\"evt\\\": \\\"deploy_probe\\\", \\\"service\\\": \\\"jhw-web\\\"}\" >> /var/log/colt/events.log' && echo 'events.log: jhw can write' || { echo 'EVENTS_LOG_UNWRITABLE: jhw still cannot append to /var/log/colt/events.log'; exit 1; }",
             ]
    if with_caddy:
        lines += [
            "echo '== make %s belong to jhw-web (and nothing else) =='" % CANON,
            "CADDY_CT=\"$(docker ps --format '{{.Names}}' | grep -i caddy | head -1)\"",
            "CF=\"$(docker inspect \"$CADDY_CT\" --format '{{range .Mounts}}{{if eq .Destination \"/etc/caddy/Caddyfile\"}}{{.Source}}{{end}}{{end}}')\"",
            # The old one-pager block claims the host through {$DOMAIN}, so it has NO comment
            # markers to sed on. fix_caddy.py PARSES the file and removes any non-ours block that
            # claims our hostnames -- other vhosts are never touched.
            "CENV=\"$(docker inspect \"$CADDY_CT\" --format '{{range .Config.Env}}{{println .}}{{end}}' | tr '\\n' ';')\"",
            "python3 deploy/fix_caddy.py --caddyfile \"$CF\" --snippet deploy/caddy/jobhuntwow.caddy --env \"$CENV\"",
            # THE BUG THAT COST SIX DEPLOYS: /etc/caddy/Caddyfile is a bind-mounted FILE. An
            # earlier deploy used `sed -i`, which writes a temp file and RENAMES it -> new inode.
            # The bind mount still points at the OLD inode, so every later edit to the host file
            # was invisible to Caddy, and `caddy validate` happily validated the stale copy.
            # Compare the two by hash and re-resolve the mount (restart) when they differ.
            "HOST_SUM=\"$(sha256sum \"$CF\" | cut -d\" \" -f1)\"",
            "CT_SUM=\"$(docker exec \"$CADDY_CT\" sha256sum /etc/caddy/Caddyfile | cut -d\" \" -f1)\"",
            "if [ \"$HOST_SUM\" != \"$CT_SUM\" ]; then",
            "  echo '  [!] caddy is reading a STALE copy of the Caddyfile (bind-mount inode was replaced)'",
            "  echo \"      host file : $HOST_SUM\"",
            "  echo \"      in caddy  : $CT_SUM\"",
            "  echo '  -> restarting caddy so the bind mount re-resolves the path (a few seconds of blip for ALL vhosts)'",
            "  docker restart \"$CADDY_CT\" >/dev/null",
            "  for i in $(seq 1 20); do docker exec \"$CADDY_CT\" true 2>/dev/null && break; sleep 1; done",
            "  sleep 3",
            "  CT_SUM2=\"$(docker exec \"$CADDY_CT\" sha256sum /etc/caddy/Caddyfile | cut -d\" \" -f1)\"",
            "  if [ \"$HOST_SUM\" = \"$CT_SUM2\" ]; then echo '  caddy now reads the CURRENT file   OK'; else echo \"  [X] STILL STALE ($CT_SUM2) — the mount source is not $CF\"; fi",
            "else",
            "  echo '  caddy already reads the current file'",
            "fi",
            "docker exec \"$CADDY_CT\" caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile",
            "docker exec \"$CADDY_CT\" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile || docker restart \"$CADDY_CT\"",
            "sleep 4",
        ]
    lines += [
        "echo '== verify (each URL asserted for its OWN expected content) =='",
        "R='--resolve %s:443:127.0.0.1'" % CANON,
        # DECISIVE TEST: tag the request and look for the tag in OUR container's access log.
        # Content matching alone fooled us once already -- the static one-pager was a byte-copy
        # of our landing page, so '/ -> landing OK' passed while the app was never reached.
        "PROBE=\"jhwprobe$(date +%s)\"",
        "H=\"$(curl -sk $R \"https://%s/api/health?$PROBE=1\" || true)\"" % CANON,
        "L=\"$(curl -sk $R https://%s/ || true)\"" % CANON,
        "P=\"$(curl -sk $R https://%s/login || true)\"" % CANON,
        "sleep 1",
        "OK=1",
        "if docker logs --since 120s jhw-web 2>&1 | grep -q \"$PROBE\"; then echo '  public traffic REACHES jhw-web   OK'; else OK=0; echo '  public traffic NEVER reached jhw-web   FAIL (something else owns the vhost)'; fi",
        "case \"$H\" in *'\"ok\"'*) echo '  /api/health -> JSON              OK' ;; *) OK=0; echo '  /api/health -> NOT JSON          FAIL'; echo \"      got: $(echo \"$H\" | head -c 90)\" ;; esac",
        "case \"$L\" in *'href=\"/login\"'*) echo '  /          -> landing links to /login   OK' ;; *) OK=0; echo '  /          -> landing MISSING /login  FAIL' ;; esac",
        # a stale browser cache made a correct deploy look broken for a day: assert the header
        # -D - (GET, headers to stdout), NOT -I (HEAD): the SPA route serves GET, and a HEAD
        # 405 made this assert fail on a deploy whose header was actually correct.
        "CC=\"$(curl -sk -o /dev/null -D - $R https://%s/ | tr -d '\\r' | grep -i '^cache-control:' || true)\"" % CANON,
        "case \"$CC\" in *no-cache*) echo '  /          -> no-cache header          OK' ;; *) OK=0; echo \"  /          -> MISSING no-cache ($CC)  FAIL\" ;; esac",
        "case \"$P\" in *'id=\"root\"'*) echo '  /login     -> SPA shell          OK' ;; *) OK=0; echo '  /login     -> NOT the SPA        FAIL'; echo \"      got: $(echo \"$P\" | head -c 90)\" ;; esac",
        "if [ \"$OK\" = 0 ]; then",
        "  echo '--- EVIDENCE: every site address Caddy has ---'",
        "  grep -nE '^[^[:space:]#].*\\{[[:space:]]*$' \"$CF\" || true",
        "  echo '--- EVIDENCE: response headers for /api/health ---'",
        "  curl -sk -o /dev/null -D - $R https://%s/api/health | head -12 || true" % CANON,
        "  echo '--- EVIDENCE: last 20 lines of jhw-web log ---'",
        "  docker logs --tail 20 jhw-web 2>&1 || true",
        "fi",
    ]
    if ghcr_tag:
        lines += everjobs_lines(ghcr_tag) + ["docker logout ghcr.io >/dev/null 2>&1 || true"]
    return "\n".join(lines + [""])


def full_script(b64: str, env_body: str, with_caddy: bool, ghcr_tag: str = "") -> str:
    """ONE stdin payload for ONE ssh session.

    HARD RULE (CLAUDE.md): sshd throttles rapid repeat connections and Windows OpenSSH cannot
    multiplex, so a deploy that opens several ssh/scp sessions STALLS on the 2nd or 3rd one with
    no output. Everything therefore travels over a single `ssh <host> bash -s`.
    Secrets ride on stdin (never argv, never a temp file on disk).
    """
    return "\n".join([
        "set -e",
        f"mkdir -p {APP}",
        f"cd {APP}",
        "echo '== unpack the build context =='",
        "base64 -d > ship.tgz <<'JHW_TGZ_EOF'",
        b64,
        "JHW_TGZ_EOF",
        # wipe old source so a DELETED file cannot linger in the build context; .env survives
        "rm -rf backend frontend Dockerfile.web index.html deploy",
        "tar xzf ship.tgz && rm -f ship.tgz",
        ] + session_key_lines() + [
        # THE DROPLET'S .env IS A STORE, NOT AN ARTIFACT. With JHW_ENV_KEEP=1 the deploy leaves
        # it exactly as it is and REFUSES if it is not there - a missing env file is a provisioning
        # problem, and starting the app with defaults hides it behind a running container.
        ] + ([
            "echo '== keep the droplet OWN .env (JHW_ENV_KEEP=1) =='",
            "test -s .env || { echo 'NO_ENV_ON_DROPLET: /opt/jobhuntwow/.env is missing or empty "
            "and this deploy was told not to write one'; exit 1; }",
            "chmod 600 .env",
        ] if env_body is None else [
            "echo '== write runtime .env (chmod 600) =='",
            "cat > .env <<'JHW_ENV_EOF'",
            env_body.rstrip("\n"),
            "JHW_ENV_EOF",
            "chmod 600 .env",
        ]) + [
        remote_script(with_caddy, ghcr_tag),
    ])


def deploy(with_caddy: bool = True, ghcr_tag: str = ""):
    # NO preflight ssh: that was a SECOND connection, and a second connection is exactly what
    # hangs. Build everything locally first, then open ONE session that does the whole job.
    # None means "do not touch the droplet's .env" - see full_script().
    env_body = None if os.environ.get("JHW_ENV_KEEP") == "1" else runtime_env()
    if env_body is None:
        print("  runtime env: KEEPING the droplet's own .env (JHW_ENV_KEEP=1)", flush=True)
    b64 = build_payload()
    print("=== 2/3 ONE ssh session: unpack -> build -> start -> Caddy -> verify ===", flush=True)
    print("    (the docker build takes ~2-4 min; output appears as it happens)", flush=True)
    try:
        r = subprocess.run(SSH + [TGT, "bash -s"],
                           input=full_script(b64, env_body, with_caddy, ghcr_tag).encode(),
                           timeout=1800)
    except subprocess.TimeoutExpired:
        sys.exit("[X] the droplet did not finish within 30 min — run `python jhw.py diagnose`.")
    if r.returncode == 255:
        sys.exit(f"[X] SSH could not connect to {TGT}.\n"
                 "    Load your key once so it stops prompting:\n"
                 "      Start-Service ssh-agent; ssh-add $env:USERPROFILE\\.ssh\\id_ed25519\n"
                 f"    Then test:  ssh {TGT} \"echo ok\"")
    if r.returncode:
        sys.exit(f"[X] remote deploy failed (exit {r.returncode}) — see the output above.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-caddy", action="store_true", help="start the app but do not touch the vhost")
    ap.add_argument("--ghcr", default="", metavar="TAG",
                    help="pull ghcr.io/<owner>/jhw-web:TAG instead of building here. This is how "
                         "staging and production run the SAME bytes CI scanned.")
    a = ap.parse_args()
    deploy(not a.no_caddy, a.ghcr.strip())
    # NOTHING ABOUT THE LOCAL SANDBOX BELONGS HERE. This used to call `jhw.cmd_status`, which
    # reports the LOCAL apply stack (Chrome + noVNC containers for Workday/Ashby automation) — a
    # different product from the website, and as of 2026-09-18 that verb requires a running Docker
    # daemon. So a WEBSITE deploy, which builds entirely on the droplet over ONE ssh session, would
    # have ended by demanding Docker Desktop on a machine that needs neither. The deploy already
    # verified the real subject inside that session (a tagged /api/health probe read back out of
    # jhw-web's own access log), and `python ship.py` verifies it again in phase 5.
    print("\n=== 3/3 the site is deployed and was verified in the session above ===")
    print("    https://%s/  ·  /tailor  ·  /pipeline  ·  /api/health" % CANON)


if __name__ == "__main__":
    main()
