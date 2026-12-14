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
# THE TWIN'S LOCK - ONE HOME (2026-12-12). Both things that REBOOT the twin take it: GitHub's
# pipeline (staging job) and the operator's `python ship.py`. Only the pipeline used to, so a local
# ship rebooted the twin at 21:21:46 in the middle of the pipeline's pre-reboot pass (ssh rc=255,
# 17 checks, 10 missing) and the panel halted a release that had nothing wrong with it. A full
# --autopilot ship can outlive 45 min, so the twin's lock is stale only after 90.
TWIN_LOCK = "/opt/jobhuntwow/.staging.lock"
TWIN_STALE_S = int(os.environ.get("TWIN_LOCK_STALE_S", "5400"))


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


def _ssh(script: str, timeout: int = 60, host: str = "") -> tuple:
    """(rc, out). The payload travels in argv as base64; stdin stays free."""
    cmd = ["ssh", "-o", "StrictHostKeyChecking=accept-new", "-o", "BatchMode=yes",
           "-o", "ConnectTimeout=15"]
    if KEY and os.path.exists(KEY):
        cmd += ["-i", KEY]
    payload = base64.b64encode(script.encode()).decode()
    cmd += ["%s@%s" % (USER, host or _host()), "echo %s | base64 -d | bash -s" % payload]
    r = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def runner_for(host: str):
    """A runner that talks to ONE named box (the twin), whatever DROPLET_HOST says."""
    def run(script, timeout=60):
        return _ssh(script, timeout=timeout, host=host)
    return run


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
  if [ "%(own)s" = "1" ] && [ "$(cat "$D/owner" 2>/dev/null)" = "%(owner)s" ]; then
    printf '%%s' "%(owner)s" > "$D/owner"; date +%%s > "$D/started"
    echo "TOOKOVER=1"; echo "TOOK_AGE=$AGE"; echo "RESULT=acquired"
  elif [ "$AGE" -gt %(stale)d ] || [ "$THEN" -eq 0 ]; then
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


def acquire(owner=None, runner=_ssh, stale_s=None, lock=None, own_takeover=False) -> tuple:
    """(ok, info). FAILS OPEN: an unreachable droplet returns ok=True with RESULT=unknown.

    own_takeover: a lock whose holder is THIS owner (same user@host) is taken over at once. A ship
    is one process per PC; a lock it left behind (a crash, a release that came back 'unknown' over
    a twin mid-reboot) used to make the NEXT ship wait up to 90 minutes on ITSELF (2026-12-14, it
    waited 12). Off by default: CI and the deploy lock keep the plain rule."""
    owner = owner or who()
    try:
        rc, out = runner(_ACQUIRE % {"lock": lock or lock_path(runner), "owner": owner,
                                     "stale": int(stale_s or STALE_S),
                                     "own": "1" if own_takeover else "0"})
    except Exception as e:
        return True, {"RESULT": "unknown", "ERROR": repr(e)[:160]}
    info = _parse(out)
    if info.get("RESULT") == "held":
        return False, info
    if info.get("RESULT") == "acquired":
        return True, info
    return True, {"RESULT": "unknown", "RC": str(rc), "OUT": (out or "")[-200:]}


def release(owner=None, runner=_ssh, force=False, lock=None) -> dict:
    owner = owner or who()
    try:
        _, out = runner(_RELEASE % {"lock": lock or lock_path(runner), "owner": owner,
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


def wait_acquire(owner=None, runner=_ssh, lock=None, stale_s=None, wait_s=2700, poll_s=20,
                 say=print, sleep=None, clock=None, own_takeover=False) -> tuple:
    """(ok, info). WAIT for a held lock instead of failing on it: the holder is another release of
    the same app (the operator's ship, or the pipeline), and it ends by itself. Says who holds it on
    every poll. Fails OPEN on an UNKNOWN answer like acquire(); refuses only after wait_s."""
    import time as _t
    sleep, clock = sleep or _t.sleep, clock or _t.monotonic
    t0 = clock()
    while True:
        ok, info = acquire(owner, runner, stale_s, lock, own_takeover=own_takeover)
        if ok:
            if info.get("RESULT") == "unknown":
                say("  twin lock: could not be checked (%s) - continuing, failing OPEN"
                    % (info.get("ERROR") or info.get("RC") or "?")[:100])
            elif info.get("TOOKOVER"):
                say("  twin lock: it was held by THIS machine's own earlier ship (%ss old, %s) - "
                    "taken over at once" % (info.get("TOOK_AGE"), owner))
            elif info.get("BROKE"):
                say("  twin lock: broke a STALE lock (%ss old) and took it" % info.get("BROKE_AGE"))
            else:
                say("  twin lock: taken after %ds" % int(clock() - t0))
            return ok, info
        waited = clock() - t0
        if waited >= wait_s:
            say("  twin lock: still HELD by %s (%ss) after waiting %ds - giving up"
                % (info.get("HOLDER", "?"), info.get("AGE", "?"), int(waited)))
            return False, info
        say("  twin lock: HELD by %s for %ss - waiting (it reboots the twin; two at once break both)"
            % (info.get("HOLDER", "?"), info.get("AGE", "?")))
        sleep(poll_s)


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
    ap.add_argument("--wait", type=int, default=0, help="seconds to WAIT for a held lock")
    a = ap.parse_args()
    if a.acquire:
        ok, info = wait_acquire(wait_s=a.wait) if a.wait > 0 else acquire()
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

    # WAITING: the holder is another release of the same app - wait for it, never fail on it
    box.clear()
    box["lock"] = ("feran@perseus1", int(_t.time()))
    polls = {"n": 0}

    def _sleep(s):
        polls["n"] += 1
        if polls["n"] == 3:
            box.clear()                                            # the other release finished
    said = []
    okw, infow = wait_acquire("ci", runner=fake, lock=TWIN_LOCK, wait_s=600, poll_s=20,
                              say=said.append, sleep=_sleep, clock=lambda: polls["n"] * 20)
    ck(okw and infow["RESULT"] == "acquired" and polls["n"] == 3,
       "a HELD twin lock is WAITED for, then taken when the holder finishes", (polls["n"], infow))
    ck(any("feran@perseus1" in x for x in said), "...and every poll NAMES who holds it", said[:1])
    box["lock"] = ("feran@perseus1", int(_t.time()))
    polls["n"] = 0
    okt, _ = wait_acquire("ci", runner=fake, lock=TWIN_LOCK, wait_s=60, poll_s=20,
                          say=said.append, sleep=lambda s: polls.__setitem__("n", polls["n"] + 1),
                          clock=lambda: polls["n"] * 20)
    ck(not okt and polls["n"] == 3, "a lock held past the wait REFUSES, saying so", polls["n"])
    box.clear()
    ck("/opt/jobhuntwow/.staging.lock" in _ACQUIRE % {"lock": TWIN_LOCK, "owner": "x", "stale": 1, "own": "0"},
       "the twin's lock path reaches the script")
    ck(TWIN_STALE_S > STALE_S, "the twin's lock outlives a long --autopilot ship (90 min)", TWIN_STALE_S)

    ck(who(), "the holder is identifiable", who())
    print("teamlock selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    sys.exit(main())
