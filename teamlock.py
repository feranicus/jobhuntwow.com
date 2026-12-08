"""teamlock.py - ONE deploy lock, and it lives on the DROPLET.

WHY THE DROPLET AND NOT GITHUB. jobhw.org and cybergod.ai are two repositories deploying to the
SAME box, behind the SAME shared Caddy that owns :443 for every site. A GitHub concurrency group
serialises jobs inside one repository; it cannot see the other repository, and it cannot see the
operator's laptop running `python ship.py` at the same moment. The droplet is the only thing every
deploy path touches, so the lock is a `mkdir` there - atomic, and visible to all three.

**THE LOCK PATH IS A PROPERTY OF THE BOX, NOT OF THIS APP.** Today jobhw.org shares a droplet
with cybergod.ai, so it takes cybergod's lock - `/opt/colt-stack/.deploy.lock` - because two
deploys that would fight over one Caddyfile must queue, and a second lock file would be two locks
and no mutual exclusion.

**BUT THIS APP MUST STAY PORTABLE.** The day jobhw.org moves to its own droplet or another cloud,
there is no sibling stack and that path means nothing. So the path is DERIVED, not baked:
`lock_path()` uses the shared lock only when the shared stack is actually there, and otherwise
this app's own. One env var (`DEPLOY_LOCK`) overrides either way. Moving the app is then a
`docker compose` and a DNS record - not a code change.

IT FAILS OPEN. If the droplet cannot be reached, the lock is UNKNOWN and the deploy proceeds -
being unable to ask must never become being unable to ship. It clears by STALENESS (45 minutes),
never by trusting a `finally`: a killed job cannot run its cleanup, and a lock nothing can clear
is an outage with good intentions.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys

HOST = os.environ.get("DROPLET_HOST", "")
USER = os.environ.get("DROPLET_USER", "root")
KEY = os.environ.get("SSH_KEY", "")
# The shared stack's lock, used ONLY while we actually share a box with it. OWN_LOCK is this
# app's own - the one a fresh droplet, a different cloud or a laptop gets.
SHARED_LOCK = "/opt/colt-stack/.deploy.lock"
OWN_LOCK = "/opt/jobhuntwow/.deploy.lock"
LOCK = os.environ.get("DEPLOY_LOCK", "") or SHARED_LOCK
STALE_S = int(os.environ.get("DEPLOY_LOCK_STALE_S", "2700"))        # 45 minutes


def _host() -> str:
    if HOST:
        return HOST
    try:
        import estate
        return estate.production_host()
    except Exception:
        return "64.225.108.200"


def lock_path(runner=None) -> str:
    """Which lock to take. DEPLOY_LOCK wins; otherwise the shared one if the shared stack is
    really on this box, else our own.

    ASK THE BOX, NEVER ASSUME. A path that exists on today's droplet and nowhere else is the kind
    of assumption that makes "move it to another cloud" a code change instead of a config change.
    If the question cannot be asked (no ssh, a new host), the answer is OUR OWN lock: a lock we
    can definitely create beats a path that may not exist."""
    env = (os.environ.get("DEPLOY_LOCK") or "").strip()
    if env:
        return env
    probe = runner or _ssh
    try:
        rc, out = probe("test -d %s && echo SHARED || echo OWN"
                        % os.path.dirname(SHARED_LOCK), timeout=25)
        if "SHARED" in (out or ""):
            return SHARED_LOCK
    except Exception:
        pass
    return OWN_LOCK


def who() -> str:
    """Who is holding it, in words a human can act on."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        return "github-actions/%s/%s" % (os.environ.get("GITHUB_REPOSITORY", "?"),
                                         os.environ.get("GITHUB_RUN_ID", "?"))
    import getpass
    import socket
    try:
        return "%s@%s" % (getpass.getuser(), socket.gethostname())
    except Exception:
        return "unknown"


def _ssh(script: str, timeout: int = 60) -> tuple:
    """(rc, out). The payload travels in argv as base64; stdin stays free."""
    cmd = ["ssh", "-o", "StrictHostKeyChecking=accept-new", "-o", "BatchMode=yes",
           "-o", "ConnectTimeout=15"]
    if KEY and os.path.exists(KEY):
        cmd += ["-i", KEY]
    payload = base64.b64encode(script.encode()).decode()
    cmd += ["%s@%s" % (USER, _host()), "echo %s | base64 -d | bash -s" % payload]
    r = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


_ACQUIRE = """
set -u
D=%(lock)s
mkdir -p "$(dirname "$D")" 2>/dev/null || true
if mkdir "$D" 2>/dev/null; then
  printf '%%s' "%(owner)s" > "$D/owner"; date +%%s > "$D/started"
  echo "RESULT=acquired"
else
  NOW=$(date +%%s); THEN=$(cat "$D/started" 2>/dev/null || echo 0)
  AGE=$((NOW-THEN))
  echo "HOLDER=$(cat "$D/owner" 2>/dev/null || echo unknown)"
  echo "AGE=$AGE"
  if [ "$AGE" -gt %(stale)d ] || [ "$THEN" -eq 0 ]; then
    rm -rf "$D"
    if mkdir "$D" 2>/dev/null; then
      printf '%%s' "%(owner)s" > "$D/owner"; date +%%s > "$D/started"
      echo "BROKE=1"; echo "BROKE_AGE=$AGE"; echo "RESULT=acquired"
    else
      echo "RESULT=held"
    fi
  else
    echo "RESULT=held"
  fi
fi
"""

_RELEASE = """
set -u
D=%(lock)s
if [ ! -d "$D" ]; then echo "RESULT=absent"; exit 0; fi
MINE=$(cat "$D/owner" 2>/dev/null || echo "")
if [ "$MINE" = "%(owner)s" ] || [ "%(force)s" = "1" ]; then
  rm -rf "$D"; echo "RESULT=released"
else
  echo "HOLDER=$MINE"; echo "RESULT=not-mine"
fi
"""

_STATUS = """
set -u
D=%(lock)s
if [ ! -d "$D" ]; then echo "RESULT=free"; exit 0; fi
NOW=$(date +%%s); THEN=$(cat "$D/started" 2>/dev/null || echo 0)
echo "HOLDER=$(cat "$D/owner" 2>/dev/null || echo unknown)"
echo "AGE=$((NOW-THEN))"
echo "RESULT=held"
"""


def _parse(out: str) -> dict:
    info = {}
    for line in (out or "").splitlines():
        if "=" in line and not line.startswith(" "):
            k, v = line.split("=", 1)
            if k.isupper():
                info[k.strip()] = v.strip()
    return info


def acquire(owner=None, runner=_ssh, stale_s=None) -> tuple:
    """(ok, info). FAILS OPEN: an unreachable droplet returns ok=True with RESULT=unknown."""
    owner = owner or who()
    try:
        rc, out = runner(_ACQUIRE % {"lock": lock_path(runner), "owner": owner,
                                     "stale": int(stale_s or STALE_S)})
    except Exception as e:
        return True, {"RESULT": "unknown", "ERROR": repr(e)[:160]}
    info = _parse(out)
    if info.get("RESULT") == "held":
        return False, info
    if info.get("RESULT") == "acquired":
        return True, info
    return True, {"RESULT": "unknown", "RC": str(rc), "OUT": (out or "")[-200:]}


def release(owner=None, runner=_ssh, force=False) -> dict:
    owner = owner or who()
    try:
        _, out = runner(_RELEASE % {"lock": lock_path(runner), "owner": owner,
                                    "force": "1" if force else "0"})
    except Exception as e:
        return {"RESULT": "unknown", "ERROR": repr(e)[:160]}
    return _parse(out) or {"RESULT": "unknown"}


def status(runner=_ssh) -> dict:
    try:
        _, out = runner(_STATUS % {"lock": lock_path(runner)})
    except Exception as e:
        return {"RESULT": "unknown", "ERROR": repr(e)[:160]}
    return _parse(out) or {"RESULT": "unknown"}


class held:
    """`with teamlock.held("deploy"):` for ONE process. CI uses --acquire/--release instead,
    because its acquire and release are two different processes and a context manager cannot
    span them."""

    def __init__(self, label, owner=None, runner=_ssh, dry=False):
        self.label, self.owner, self.runner, self.dry, self.got = label, owner, runner, dry, False

    def __enter__(self):
        if self.dry:
            return True
        self.got, info = acquire(self.owner, self.runner)
        if not self.got:
            print("  deploy lock: HELD by %s for %ss - not deploying"
                  % (info.get("HOLDER", "?"), info.get("AGE", "?")))
        elif info.get("RESULT") == "unknown":
            print("  deploy lock: could not be checked (%s) - continuing, failing OPEN"
                  % (info.get("ERROR") or info.get("RC") or "?")[:80])
        elif info.get("BROKE"):
            print("  deploy lock: broke a STALE lock (%ss old) and took it" % info.get("BROKE_AGE"))
        return self.got

    def __exit__(self, *exc):
        if self.got and not self.dry:
            release(self.owner, self.runner)
            print("  deploy lock: released")
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--acquire", action="store_true")
    ap.add_argument("--release", action="store_true")
    ap.add_argument("--break", dest="brk", action="store_true", help="force-release somebody else's")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.acquire:
        ok, info = acquire()
        print(json.dumps(info) if a.json else
              ("lock: %s %s" % (info.get("RESULT"), info.get("HOLDER", ""))).strip())
        if not ok:
            print("HELD by %s for %ss - not deploying"
                  % (info.get("HOLDER", "?"), info.get("AGE", "?")))
            return 2
        return 0
    if a.release or a.brk:
        info = release(force=a.brk)
        print(json.dumps(info) if a.json else "lock: %s" % info.get("RESULT"))
        return 0
    info = status()
    print(json.dumps(info) if a.json else
          ("lock: %s %s" % (info.get("RESULT"), info.get("HOLDER", ""))).strip())
    return 0


def _selftest() -> int:
    fails = []

    def ck(c, m, extra=""):
        print(("  ok   " if c else "  FAIL ") + m + (("   " + str(extra)[:110]) if extra else ""))
        if not c:
            fails.append(m)

    print("[teamlock] one lock per BOX, and the app stays portable")

    def _shared(script, timeout=60):
        return 0, "SHARED"

    def _alone(script, timeout=60):
        return 0, "OWN"

    def _unreachable(script, timeout=60):
        raise OSError("no route to host")

    _keep = os.environ.pop("DEPLOY_LOCK", None)
    try:
        ck(lock_path(_shared) == SHARED_LOCK,
           "sharing a droplet with the sibling -> the SIBLING'S lock (one box, one lock)")
        ck(lock_path(_alone) == OWN_LOCK,
           "its OWN droplet or another cloud -> its own lock, so moving it is not a code change")
        ck(lock_path(_unreachable) == OWN_LOCK,
           "a box we cannot even ask -> our own lock; a lock we can create beats a path that "
           "may not exist")
        os.environ["DEPLOY_LOCK"] = "/opt/x/.l"
        ck(lock_path(_shared) == "/opt/x/.l", "an explicit DEPLOY_LOCK always wins")
        os.environ.pop("DEPLOY_LOCK")
    finally:
        if _keep is not None:
            os.environ["DEPLOY_LOCK"] = _keep

    # A fake droplet: a dict that behaves like the filesystem the shell script manipulates.
    import time as _t
    box = {}

    def fake(script, timeout=60):
        if "RESULT=free" in script:                                   # _STATUS
            if "lock" not in box:
                return 0, "RESULT=free"
            return 0, "HOLDER=%s\nAGE=%d\nRESULT=held" % (box["lock"][0],
                                                          int(_t.time()) - box["lock"][1])
        if "RESULT=released" in script:                               # _RELEASE
            owner = script.split('= "')[1].split('"')[0] if '= "' in script else ""
            force = '"1" = "1"' in script or 'force' in script and '"1"' in script
            if "lock" not in box:
                return 0, "RESULT=absent"
            if box["lock"][0] == owner or force:
                box.pop("lock")
                return 0, "RESULT=released"
            return 0, "HOLDER=%s\nRESULT=not-mine" % box["lock"][0]
        owner = script.split("printf '%s' \"")[1].split('"')[0]       # _ACQUIRE
        stale = int(script.split("-gt ")[1].split(" ")[0])
        if "lock" not in box:
            box["lock"] = (owner, int(_t.time()))
            return 0, "RESULT=acquired"
        age = int(_t.time()) - box["lock"][1]
        if age > stale:
            box["lock"] = (owner, int(_t.time()))
            return 0, "BROKE=1\nBROKE_AGE=%d\nRESULT=acquired" % age
        return 0, "HOLDER=%s\nAGE=%d\nRESULT=held" % (box["lock"][0], age)

    ok, info = acquire("alice", runner=fake)
    ck(ok and info["RESULT"] == "acquired", "a free lock is taken")
    ok2, info2 = acquire("bob", runner=fake)
    ck(not ok2 and info2["RESULT"] == "held" and info2["HOLDER"] == "alice",
       "a SECOND deploy is refused, and told who holds it", info2)
    ck(release("bob", runner=fake).get("RESULT") == "not-mine",
       "bob cannot release alice's lock")
    ck(release("alice", runner=fake).get("RESULT") == "released", "alice can")
    ck(status(runner=fake).get("RESULT") == "free", "...and it reads free afterwards")

    box["lock"] = ("ghost", int(_t.time()) - (STALE_S + 60))
    ok3, info3 = acquire("carol", runner=fake)
    ck(ok3 and info3.get("BROKE") == "1",
       "a STALE lock is broken - a killed job cannot run its own cleanup", info3)
    box.clear()

    def dead(script, timeout=60):
        raise OSError("ssh: connect to host: Connection timed out")

    ok4, info4 = acquire("dan", runner=dead)
    ck(ok4 and info4["RESULT"] == "unknown",
       "an UNREACHABLE droplet FAILS OPEN - not being able to ask must not stop a ship", info4)
    ck(release("dan", runner=dead).get("RESULT") == "unknown",
       "...and releasing it is likewise an unknown, never a crash")

    def garbage(script, timeout=60):
        return 0, "the droplet said something we do not understand"

    ok5, info5 = acquire("eve", runner=garbage)
    ck(ok5 and info5["RESULT"] == "unknown",
       "an unparseable answer is UNKNOWN and fails open, not 'free'")

    ck(who(), "the holder is identifiable", who())
    print("teamlock selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    sys.exit(main())
