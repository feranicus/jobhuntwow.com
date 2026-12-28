#!/usr/bin/env python3
"""gate.py - validate a change on the STAGING droplet before production is touched.

BUILDING BLOCK, NOT A COMMAND. `python ship.py` calls it. `python deploy/stagegate/gate.py` exists
for debugging only and the operator should never need it (CLAUDE.md: ONE orchestrator, ONE verb).

    ship.py -> gate.run() -> ("GO"|"NO-GO"|"SKIP", digest) -> production deploy proceeds or is refused

WHY A SECOND DROPLET AND WHY A REBOOT
-------------------------------------
Config that is valid on disk but never re-read is invisible until the next restart. On this very
host a shared Caddyfile was truncated at 16:15, nothing failed for twelve hours, and an unattended
kernel reboot at 04:22 made Caddy re-read the file and took every domain down together. There was
no environment in which that change could have been REBOOTED first.

So this gate is not "did the deploy succeed". It is:
    deploy to staging (the SAME function production uses) -> health -> REBOOT IT -> health again
    -> completeness -> advisory panel -> GO / NO-GO
The reboot is the point, and it cannot be run on production or in a container that shares the
host kernel.

THE HOST IS A PARAMETER, AND AN UNCONFIGURED GATE SAYS SO OUT LOUD
------------------------------------------------------------------
    JHW_STAGING_HOST=<ip>            the twin (nothing else needed)
There is no default: a hardcoded IP would either be someone else's box or silently absent. When it
is unset `run()` returns "SKIP" with the one line that enables it, and ship.py prints that and
CONTINUES. A check that cannot run must SAY SO - never silently pass, and never silently fail a
release for a facility the operator has not provisioned yet.

WHAT THIS GATE DOES *NOT* PROVE, stated here so nobody has to infer it
  * staging is deployed with --no-caddy and has NO shared reverse proxy, so nothing here measures
    the vhost, TLS, or SSE buffering through Caddy. Production proves that separately via
    `jhw.py status` (which tags a request and greps jhw-web's own access log for the tag).
  * the ATS apply drivers run in a local sandbox on the operator's PC, never on a droplet.
  * `engine_fresh` hashes backend python; `frontend_fresh` proves the bundle was BUILT from the
    shipped frontend sources. Neither executes the JavaScript, and the landing page is not hashed.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import quorum  # noqa: E402  (same directory; stdlib-only for the pure functions)

APP_DIR = "/opt/jobhuntwow"
CONTAINER = "jhw-web"
# The external network + volume docker-compose.web.yml expects. On production they belong to other
# projects and already exist; on a FRESH twin they do not, and `docker compose up` fails outright
# with "external volume not found" - which would look like a broken app rather than an unprovisioned
# box. The twin therefore creates them itself, with the same default names.
NETWORK = "videodead_appnet"
EVENTS_VOLUME = "colt-stack_colt_events"

# HOW LONG THE END-TO-END JOB CHECK MAY TAKE. It drives a real tailor run (author model + a
# different-vendor auditor + rendering), so it is the slowest check by far and it costs a fraction
# of a cent per pass. It runs in BOTH passes on purpose: "a job still completes after a reboot" is
# precisely what the reboot test is for.
JOB_TIMEOUT = int(os.environ.get("JHW_GATE_JOB_TIMEOUT", "420"))


def staging_host() -> str:
    """The twin's address. ONE HOME: estate.py, which carries the committed default.

    It used to be `os.environ.get("JHW_STAGING_HOST", "")` - an env var with no default, so on
    every machine that had not exported it the gate printed SKIP and the release went out
    unvalidated. The twin is paid for and has one address; that address is now in the repo, and
    "" is reachable only by typing JHW_STAGING_HOST=none."""
    try:
        import estate
        return estate.staging_host()
    except Exception as e:                       # pragma: no cover - a broken import is NOT a GO
        print("[gate] estate.py could not be read (%r) - falling back to the environment"
              % (e,), file=sys.stderr)
        return os.environ.get("JHW_STAGING_HOST", "").strip()


def _ssh_base():
    """Reuse deploy_direct's ssh options so there is ONE definition of how we reach a droplet.

    It handles the two platform facts this repo has already paid for: Windows OpenSSH cannot
    multiplex, and a passphrase-protected key forbids BatchMode.
    """
    import deploy_direct as dd
    return list(dd.SSH), (os.environ.get("DROPLET_USER", "root"))


def ssh_script(script: str, host: str = "", timeout: int = 900, retries: int = 2):
    """Run a multi-line bash script on the twin in ONE session. Returns (stdout, stderr, rc).

    THREE PLATFORM LESSONS ARE ENCODED HERE, EACH ONE A PREVIOUS FAILURE:
      1. the payload travels over STDIN, never in argv. Windows caps a command line at ~32 KB and
         a base64'd payload silently exceeded it - surfacing as FileNotFoundError, which was then
         reported as "ssh client not found" on a machine where ssh worked perfectly.
      2. it is written as BYTES. Python text mode on Windows rewrites every \\n into \\r\\n and bash
         answers `$'\\r': command not found`.
      3. sshd 9.8 enables PerSourcePenalties by default and penalties ACCRUE, so a refused
         connection with NO output is the throttle signature and is retried with back-off. A real
         command failure still produces output and must NOT be retried.
    """
    host = host or staging_host()
    SSH, user = _ssh_base()
    delay = 15
    for attempt in range(retries + 1):
        try:
            r = subprocess.run(SSH + ["%s@%s" % (user, host), "bash -s"],
                               input=script.encode("utf-8"), capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            if attempt < retries:
                time.sleep(delay)
                delay *= 2
                continue
            return "", "TIMEOUT after %ds" % timeout, 124
        dec = lambda b: (b or b"").decode("utf-8", "replace")   # noqa: E731
        out, err = dec(r.stdout), dec(r.stderr)
        if r.returncode == 255 and not out and attempt < retries:
            time.sleep(delay)
            delay *= 2
            continue
        return out, err, r.returncode
    return "", "unreachable", 255


def sections(out: str) -> dict:
    """Split output on '#### NAME' delimiters into {name: text}, in emission order."""
    res, cur = {}, None
    for line in (out or "").splitlines():
        m = re.match(r"^####\s+(\S+)\s*$", line)
        if m:
            cur = m.group(1)
            res[cur] = []
        elif cur is not None:
            res[cur].append(line)
    return {k: "\n".join(v).strip() for k, v in res.items()}


# =========================================================================== the expected evidence
# THE GATE KNOWS WHAT IT EXPECTS. It does not count what it received.
#
# This list is COMMITTED, and both the pre-reboot and the post-reboot pass are compared against it.
# The sibling project derived "expected" from whatever the pre-reboot pass happened to produce,
# which cannot see a pre-reboot run that was ALSO cut short - both halves then agree with each other
# and the gate reports "35/35 passed" over six checks that never ran. A shrinking denominator is
# missing evidence, not a smaller pass.
#
# Adding a chk line to HEALTH without adding its name here (or vice versa) fails
# tests/test_gate_integrity.py, so the list cannot drift from the script.
EXPECTED = [
    "container_running",
    "container_healthy",
    "restart_count",
    "no_published_ports",
    "runs_as_nonroot",
    "secret_not_baked_into_image",
    "api_health",
    "api_auth",
    "app_served",
    "spa_shell",
    "spa_assets_served",
    "html_nocache",
    "api_404_is_json",
    "datadir_writable",
    "data_persists",
    "chat_stream_delivers",
    "agent_proxy_path",
    "job_session_minted",
    "job_completes",
    "job_artifacts_rendered",
    "auditor_not_author",
    "engine_fresh",
    "image_is_current",
    "frontend_fresh",
    "events_written",
    # The alert chain, fired for real against the twin. See the ALERTCHAIN block in HEALTH.
    "probe_paths_are_refused",
    "security_alert_fires",
    "disk",
    "memory",
]

# ============================================================================ the remote scripts
PROVISION = r"""
set +e
export DEBIAN_FRONTEND=noninteractive
echo "#### PROVISION"
if ! command -v docker >/dev/null 2>&1; then
  echo "installing docker (first run on this twin)..."
  apt-get update -qq && apt-get install -y -qq ca-certificates curl git >/dev/null 2>&1
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -qq
  apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin >/dev/null 2>&1
fi
echo "docker : $(docker --version 2>/dev/null || echo MISSING)"
echo "python3: $(python3 --version 2>&1 || echo MISSING)"
# docker-compose.web.yml declares BOTH of these `external:`. On production they belong to other
# projects; on a fresh twin they must exist or `up` refuses to start and the whole gate fails for
# a provisioning reason rather than a code reason.
docker network create __NETWORK__ >/dev/null 2>&1 && echo "created network __NETWORK__" || echo "network __NETWORK__ present"
docker volume  create __EVENTS_VOLUME__ >/dev/null 2>&1 && echo "created volume __EVENTS_VOLUME__" || echo "volume __EVENTS_VOLUME__ present"
mkdir -p __APP_DIR__ /opt/stagegate
echo "kernel : $(uname -r)"
echo "ram    : $(free -m | awk '/Mem:/{print $2}')MB total, $(free -m | awk '/Mem:/{print $7}')MB available"
echo "disk   : $(df -h / | awk 'NR==2{print $4}') free of $(df -h / | awk 'NR==2{print $2}')"
"""

# ONE CHECK = ONE LINE = `CHECK|name|yes|no|detail`, and the SAME strings become the evidence the
# panel reads. `tr` is the PROTOCOL PROTECTION: a newline or a pipe inside a detail does not merely
# look untidy, it truncates the record and everything after it is silently lost. `cut` is ONLY a
# runaway guard for a crashing command dumping a traceback into $3, and it sits FAR above any real
# detail - the sibling project had it at 200 and silently amputated every long detail AT SOURCE for
# weeks, then "fixed" it on the printing side where the cut had never happened.
HEALTH = r"""
set +e
C=__CONTAINER__
IN="docker exec __CONTAINER__"
# A BROWSER USER-AGENT, and this is not cosmetic. Any bot/probe gate serves an unrecognised agent a
# 404 by design, so a curl-shaped UA gets the 404 the gate exists to return and the check records a
# broken app. (Measured on the sibling: its external monitor reported HTTP 404 for its own home page
# for weeks and counted it as "answering".) jobhuntwow has no such gate TODAY - verified: there is no
# BOT_404 branch in backend/app/observability.py - so this is armour against the day it gains one.
UA='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36'
chk() { printf 'CHECK|%s|%s|%s\n' "$1" "$2" "$(printf '%s' "$3" | tr '\n|' '  ' | cut -c1-1000)"; }
echo "#### KERNEL"
uname -r
echo "#### HEALTH"

S=$(docker inspect -f '{{.State.Status}}' "$C" 2>/dev/null)
if [ "$S" = "running" ]; then chk container_running yes "$C is running"; else chk container_running no "$C is ${S:-absent}"; fi

# docker's OWN healthcheck (the image HEALTHCHECKs /api/health). "running" alone can be a boot loop
# that has not fallen over yet.
# WAIT FOR THE VERDICT BEFORE JUDGING IT. "starting" is docker's word for "I have not finished
# asking yet" - it is the ABSENCE of a verdict, not a bad one, and scoring it as a failure means
# the check measures the gate's own impatience. Dockerfile.web declares its own start-period; poll
# until it resolves, bounded, and only THEN read it.
for _i in $(seq 1 60); do
  HS=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$C" 2>/dev/null)
  [ "$HS" = "starting" ] || break
  sleep 2
done
case "$HS" in
  healthy)  chk container_healthy yes "docker healthcheck: healthy" ;;
  starting) chk container_healthy no  "docker healthcheck STILL 'starting' after 120s of polling - it never resolved, which is not the same as unhealthy and is reported as its own fact" ;;
  none)     chk container_healthy no  "the image declares no healthcheck (Dockerfile.web should)" ;;
  *)        chk container_healthy no  "docker healthcheck: ${HS:-unknown}" ;;
esac

R=$(docker inspect -f '{{.RestartCount}}' "$C" 2>/dev/null || echo 99)
if [ "${R:-99}" -le 1 ]; then chk restart_count yes "restarts=$R"; else chk restart_count no "restarts=$R - crash loop, and a crash loop still reports 'running' between restarts"; fi

# HARD RULE (CLAUDE.md): nothing may be published on 0.0.0.0. Public traffic arrives ONLY through
# the shared proxy. A stray `ports:` entry is a remote-access finding, not a convenience.
PB=$(docker inspect -f '{{json .HostConfig.PortBindings}}' "$C" 2>/dev/null)
PM=$(docker inspect -f '{{json .NetworkSettings.Ports}}' "$C" 2>/dev/null)
# ASSERT THE PROPERTY, NEVER A LIST OF SPELLINGS. This enumerated four exact strings, so the
# ordinary healthy shape - `{"8000/tcp":null}`, meaning the image EXPOSES the port and nothing is
# published to a host - fell through to the failure arm and reported a security finding about a
# container that is correctly closed. EXPOSE is a declaration; a host binding is a hole. The
# question is "is any host binding present", and docker will answer it directly.
HOSTBOUND=$(docker inspect -f '{{range $p, $conf := .NetworkSettings.Ports}}{{if $conf}}{{$p}} {{end}}{{end}}' "$C" 2>/dev/null)
BINDS=$(docker inspect -f '{{if .HostConfig.PortBindings}}{{len .HostConfig.PortBindings}}{{else}}0{{end}}' "$C" 2>/dev/null)
if [ -z "$(echo "$HOSTBOUND" | tr -d ' ')" ] && [ "${BINDS:-0}" = "0" ]; then
  chk no_published_ports yes "no host port binding (exposed-only is correct: bindings=$PB mapped=$PM)"
else
  chk no_published_ports no "the container PUBLISHES ports to a host: $HOSTBOUND (bindings=$PB mapped=$PM)"
fi

U=$($IN id -u 2>/dev/null)
if [ "$U" = "10001" ]; then chk runs_as_nonroot yes "uid=$U (the non-root user the image creates)"; else chk runs_as_nonroot no "uid=${U:-unknown}, expected 10001"; fi

# A secret must never be baked into a layer. Compare the IMAGE's env, not the container's: the
# container legitimately receives DO_INFERENCE_KEY at runtime via env_file.
IMG=$(docker inspect -f '{{.Config.Image}}' "$C" 2>/dev/null)
IE=$(docker image inspect "$IMG" -f '{{json .Config.Env}}' 2>/dev/null)
case "$IE" in
  *DO_INFERENCE_KEY*|*AGENT_PROXY_TOKEN*|*GMAIL_SA_B64*) chk secret_not_baked_into_image no "image $IMG carries a secret NAME in its env layer: $IE" ;;
  \[*\]) chk secret_not_baked_into_image yes "read the env of image $IMG and it carries no secret keys" ;;
  *) chk secret_not_baked_into_image no "could not read the image config for ${IMG:-unknown} (got '${IE:-empty}') - being unable to see the subject is not a clean image" ;;
esac

# ---- the app itself. Measured from INSIDE the container: there are no published ports on the host,
# ---- and on the twin there is no shared proxy in front, so this is uvicorn directly.
H=$($IN curl -s -o /tmp/h.json -w '%{http_code}' --max-time 15 http://127.0.0.1:8000/api/health 2>/dev/null)
B=$($IN sh -c 'head -c 400 /tmp/h.json 2>/dev/null')
case "$H|$B" in
  200*'"ok":true'*) chk api_health yes "GET /api/health -> 200 $B" ;;
  *) chk api_health no "GET /api/health -> ${H:-no answer} body=${B:-empty}" ;;
esac

# AUTH IS ARMED. Probing "/" alone would go green on a cached SPA shell served to anyone.
H=$($IN curl -s -o /dev/null -w '%{http_code}' --max-time 15 http://127.0.0.1:8000/api/me 2>/dev/null)
if [ "$H" = "401" ]; then chk api_auth yes "GET /api/me with no cookie -> 401 (up AND locked)"; else chk api_auth no "GET /api/me -> ${H:-no answer}, want 401 - the tenant gate is not enforcing"; fi

$IN curl -s -A "$UA" -o /tmp/root.html -w '%{http_code}' --max-time 20 http://127.0.0.1:8000/ >/tmp/rc.txt 2>/dev/null
H=$($IN sh -c 'cat /tmp/rc.txt 2>/dev/null')
SZ=$($IN sh -c 'wc -c < /tmp/root.html 2>/dev/null' | tr -d ' ')
# BYTES, NOT JUST THE STATUS CODE: a 200 with an empty body is the failure mode this project has
# actually shipped (a file_server pointed at an empty directory answered 200/0 bytes).
if $IN grep -q 'href="/login"' /tmp/root.html 2>/dev/null; then
  chk app_served yes "GET / (browser UA) -> $H, ${SZ} bytes, links to /login"
else
  chk app_served no "GET / -> ${H:-no answer}, ${SZ:-0} bytes, and the body does NOT link to /login"
fi

$IN curl -s -A "$UA" -o /tmp/login.html --max-time 20 http://127.0.0.1:8000/login >/dev/null 2>&1
if $IN grep -qE 'id="root"|id=root' /tmp/login.html 2>/dev/null; then
  chk spa_shell yes "GET /login -> the built SPA shell (id=root) is in the image"
else
  chk spa_shell no "GET /login is NOT the SPA shell - the frontend build did not land in the image"
fi

# THE SHELL IS NOT THE APPLICATION. `id="root"` is four bytes of static HTML: a frontend build that
# produced nothing, or an asset the image never copied, serves that shell perfectly and then shows
# the operator a white screen - which all three reviewers on the 2026-12-08 run named as the gap
# this gate had. So: take the asset URLs out of the shell the server just gave us, ask for each one,
# and require a real body. This proves the bundle EXISTS, IS SERVED and IS NOT EMPTY. It does NOT
# prove the JavaScript is correct - nothing here executes it - and the detail says so rather than
# letting a green line read as more than it measured.
ASSETS=$($IN sh -c "grep -oE '/assets/[^\"]+' /tmp/login.html 2>/dev/null | sort -u" 2>/dev/null)
A_N=0; A_JS=0; A_BAD=""
for A in $ASSETS; do
  A_N=$((A_N+1))
  AH=$($IN curl -s -o /tmp/asset.bin -w '%{http_code} %{size_download}' --max-time 20 "http://127.0.0.1:8000$A" 2>/dev/null)
  ACODE=${AH%% *}; ASIZE=${AH##* }
  case "$A" in *.js) A_JS=$((A_JS+1)) ;; esac
  if [ "$ACODE" != "200" ] || [ "${ASIZE:-0}" -lt 1024 ]; then
    A_BAD="$A_BAD $A($ACODE,${ASIZE}B)"
  fi
done
if [ "$A_N" -eq 0 ]; then
  chk spa_assets_served no "the SPA shell references NO /assets/ file at all - the vite build produced no bundle, and id=root alone would still have passed"
elif [ "$A_JS" -eq 0 ]; then
  chk spa_assets_served no "the shell references $A_N asset(s) but not one of them is JavaScript - a cabinet with no script is a white screen"
elif [ -n "$A_BAD" ]; then
  chk spa_assets_served no "asset(s) the shell asks for are missing or empty:$A_BAD"
else
  chk spa_assets_served yes "all $A_N asset(s) the shell references answer 200 with a real body ($A_JS JavaScript). Proves the bundle was built, copied and is SERVED. LIMIT: nothing here runs the script, so this measures delivery only"
fi

CC=$($IN curl -s -A "$UA" -o /dev/null -D - --max-time 20 http://127.0.0.1:8000/ 2>/dev/null | tr -d '\r' | grep -i '^cache-control:' | head -1)
case "$CC" in
  *no-cache*) chk html_nocache yes "/ sends $CC" ;;
  *) chk html_nocache no "/ has NO no-cache header (got '${CC:-none}') - browsers then apply HEURISTIC caching and serve a stale landing for days" ;;
esac

# The SPA catch-all must never swallow an unknown API path and turn a 404 into HTML.
AJ=$($IN curl -s --max-time 15 -o /tmp/nf.json -w '%{http_code}' http://127.0.0.1:8000/api/definitely-not-a-route 2>/dev/null)
if [ "$AJ" = "404" ] && $IN grep -q 'detail' /tmp/nf.json 2>/dev/null; then
  chk api_404_is_json yes "unknown /api path -> 404 JSON, not the SPA shell"
else
  chk api_404_is_json no "unknown /api path -> ${AJ:-no answer} and the body is not JSON - the SPA catch-all is swallowing API routes"
fi

if $IN sh -c 'touch /data/.gatewrite && rm -f /data/.gatewrite' 2>/dev/null; then
  chk datadir_writable yes "DATA_DIR=/data is writable by uid 10001 (the JSON store and artifacts live there)"
else
  chk datadir_writable no "/data is NOT writable by the app user - the store and every artifact write fails"
fi

# THE DATA SURVIVES A REBOOT, measured two ways (the panel, 2026-12-09, twice):
#  * BEFORE the reboot: /data is a real MOUNT. A marker comparison cannot mean anything on the boot
#    it was written in, and a container with NO volume at /data would have passed that vacuously.
#  * AFTER the reboot: the marker written by the pre-reboot pass is still there under the OLD
#    boot_id AND the job that pass produced still has its files - the app's own data, not a token.
#    The marker is written at the END of each pass, once that pass's job id is known.
BID=$(cat /proc/sys/kernel/random/boot_id 2>/dev/null)
MNT=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Type}} {{.Name}}{{.Source}}{{end}}{{end}}' "$C" 2>/dev/null)
PREV=$($IN sh -c 'cat /data/.gate_persist 2>/dev/null')
PBID=${PREV%% *}; PJID=${PREV#* }; [ "$PJID" = "$PREV" ] && PJID=""
if [ -z "$MNT" ]; then
  chk data_persists no "nothing is mounted at /data - everything the app writes is lost when the container is recreated"
elif [ "__POST_REBOOT__" = "1" ]; then
  PN=0
  [ -n "$PJID" ] && PN=$($IN sh -c "cd /data 2>/dev/null && find . -path '*$PJID*' -type f | wc -l" 2>/dev/null | tr -d ' ')
  if [ -z "$PREV" ]; then
    chk data_persists no "the marker the pre-reboot pass wrote to /data is gone - the volume did not survive the reboot"
  elif [ "$PBID" = "$BID" ]; then
    chk data_persists no "after the reboot /data holds only a marker from THIS boot (${BID:0:8}) - the pre-reboot one was lost, or no reboot happened"
  elif [ -z "$PJID" ] || [ "${PN:-0}" -lt 4 ]; then
    chk data_persists no "the marker survived (boot ${PBID:0:8} -> ${BID:0:8}) but the job written before the reboot (${PJID:-none}) has ${PN:-0} file(s) on /data - the app's own data did not"
  else
    chk data_persists yes "the job written before the reboot ($PJID) still has $PN file(s) on /data ($MNT), marker from boot ${PBID:0:8} read under boot ${BID:0:8}"
  fi
else
  # THE REPLACEMENT, NOT ONLY THE REBOOT (2026-12-13, gpt-oss on the CI panel: "data_persists only validates
  # persistence across a kernel reboot, not across container replacement which is the actual deploy path").
  # This deploy just did `up -d --force-recreate`. The previous release's last pass left its marker and its
  # job on /data: both must still be here, read through the NEW container.
  PN=0
  [ -n "$PJID" ] && PN=$($IN sh -c "cd /data 2>/dev/null && find . -path '*$PJID*' -type f | wc -l" 2>/dev/null | tr -d ' ')
  VNAME=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$C" 2>/dev/null)
  VAGE=$(( $(date +%s) - $(date -d "$(docker volume inspect -f '{{.CreatedAt}}' "$VNAME" 2>/dev/null)" +%s 2>/dev/null || echo 0) ))
  if [ -n "$PJID" ] && [ "${PN:-0}" -ge 4 ]; then
    chk data_persists yes "/data is a mounted volume ($MNT) and the PREVIOUS release's job ($PJID, $PN file(s)) is still on it, read through the container this deploy just RECREATED; the post-reboot pass checks the reboot"
  elif [ -z "$PREV" ] && [ -n "$VNAME" ] && [ "$VAGE" -lt 1800 ]; then
    chk data_persists yes "/data is a NEW volume ($VNAME, created ${VAGE}s ago) - the first release on it has nothing to carry over; the post-reboot pass checks the reboot"
  else
    chk data_persists no "the container was recreated and the previous release's data is not on /data (marker='${PREV:-none}', its job has ${PN:-0} file(s), volume ${VNAME:-?} is ${VAGE}s old) - a redeploy loses data"
  fi
fi

# ---- A REAL JOB, END TO END, AND WE READ THE OUTPUT. "The endpoint returned 200" is not "the job
# ---- worked": a well-formed nothing parses perfectly and renders an empty document.
cat > /tmp/jhw_gen.json <<'GENEOF'
{"email":"gate@staging.invalid","run_id":"gate-tailor-run",
 "jd":"Senior Presales Solutions Architect, Frankfurt. Own technical discovery and demos for enterprise network security deals. Required: 8+ years presales, SASE and ZTNA, MEDDICC qualification, fluent German and English, RFP leadership.",
 "profile":"# Jane Gate\nPresales Solutions Architect, Frankfurt.\n\n## Experience\n### Acme Networks - Senior Presales Engineer (2019-2026)\n- Led technical discovery and demos for enterprise network security deals across DACH.\n- Ran RFP responses with legal and finance; qualified opportunities with MEDDICC.\n- Designed SASE and ZTNA architectures for retail and manufacturing customers.\n### Globex GmbH - Network Engineer (2015-2019)\n- Operated MPLS and SD-WAN estates for German mid-market customers.\n\n## Skills\nSASE, ZTNA, SD-WAN, MPLS, MEDDICC, RFP leadership, German (native), English (fluent)\n"}
GENEOF
docker cp /tmp/jhw_gen.json "$C":/tmp/jhw_gen.json >/dev/null 2>&1
# THE JOB ENDPOINT IS BEHIND THE SESSION, AND SO IT SHOULD BE - `api_auth` above proves exactly
# that, by getting a 401 with no cookie. So this check must SIGN IN, or it measures the lock
# rather than the product: for three releases it reported "HTTP 401, 0 rendered file(s)" and that
# read as a broken tailor when the tailor was never asked.
#
# The session is minted by the APP'S OWN `auth.make_session()`, inside the container, with the
# container's own SESSION_SECRET. Not a bypass header, not a test-only door in the product: there
# is no code path here that production does not have, and a signed cookie this twin can mint is
# one any signed-in person could present. The address is a synthetic one (.invalid, RFC 2606).
GSESS=$($IN python -c "import sys, secrets; sys.path.insert(0,'/app');
from app import users
from app.auth import make_session, SESSION_COOKIE
try:
    users.create_user('gate@staging.invalid', secrets.token_urlsafe(24))
except Exception:
    pass
assert users.get_user('gate@staging.invalid'), 'the account was not created'
print(SESSION_COOKIE + '=' + make_session('gate@staging.invalid'))" 2>/dev/null | tr -d '\r')
if [ -z "$GSESS" ]; then
  chk job_session_minted no "could not create the synthetic account and mint a session with the app's own users.create_user()/auth.make_session() - the job checks below cannot sign in, so they measure nothing"
else
  chk job_session_minted yes "created gate@staging.invalid with the app's OWN users.create_user() - a random password that stays inside the container - and signed in with its OWN session signer, so this uses only code production also has"
fi

# ---- THE LIVE MODEL PATH, END TO END. /api/chat is a StreamingResponse; a stream that opens and
# ---- emits nothing is the empty-200 of streaming, so count the BYTES.
$IN sh -c 'printf %s "{\"messages\":[{\"role\":\"user\",\"content\":\"Count from 1 to 12 separated by spaces, then write the word ready. Nothing else.\"}]}" > /tmp/chat.json'
# BYTES ARE NOT AN ANSWER (the panel, every run): a refusal or an inference error is also streamed
# as text, so the stream must carry the WORD we asked for and none of the app's warning prefix.
# SIGNED IN, with the session minted above. 2026-12-09: this check passed for weeks on 30 bytes
# that were '{"detail":"Not authenticated"}' - it measured the LOCK, not the model. The panel kept
# saying 30 bytes proved nothing; requiring the word is what exposed it.
# THE STREAM MUST CLOSE (2026-12-15, kimi): curl's own exit code says whether the transfer COMPLETED -
# 0 = the server ended the stream; 28 = it hung until --max-time, 18 = it was cut. 'ready' then a hang fails.
CRC=$($IN sh -c "curl -s --max-time 90 -o /tmp/jhw_chat_out.txt -X POST -H 'Content-Type: application/json' -H 'Cookie: $GSESS' --data-binary @/tmp/chat.json http://127.0.0.1:8000/api/chat >/dev/null 2>&1; echo \$?" 2>/dev/null | tr -dc '0-9')
CB=$($IN sh -c 'head -c 2000 /tmp/jhw_chat_out.txt 2>/dev/null' | tr '\n|' '  ')
SB=$(printf '%s' "$CB" | wc -c | tr -d ' ')
if [ -z "$GSESS" ]; then
  chk chat_stream_delivers no "no session could be minted (see job_session_minted), so the chat was never asked - not measured"
elif printf '%s' "$CB" | grep -q '"detail"'; then
  chk chat_stream_delivers no "POST /api/chat refused the signed-in session: $(printf '%s' "$CB" | cut -c1-200)"
elif printf '%s' "$CB" | grep -q '⚠'; then
  chk chat_stream_delivers no "POST /api/chat answered with the app's warning instead of the model: $(printf '%s' "$CB" | cut -c1-200)"
elif [ "${CRC:-x}" != "0" ]; then
  chk chat_stream_delivers no "POST /api/chat did not END cleanly: curl exit ${CRC:-none} (28 = hung until the 90 s limit, 18 = cut mid-stream) after ${SB:-0} bytes: '$(printf '%s' "$CB" | cut -c1-120)'"
elif printf '%s' "$CB" | grep -qi 'ready' && printf '%s' "$CB" | grep -q '12' && [ "${SB:-0}" -ge 20 ]; then
  chk chat_stream_delivers yes "POST /api/chat streamed ${SB} bytes carrying the counted sequence up to 12 and the word it was asked for, and the server CLOSED the stream (curl exit 0): '$(printf '%s' "$CB" | cut -c1-80)'"
else
  chk chat_stream_delivers no "POST /api/chat streamed ${SB:-0} bytes without the counted sequence (12) and the word ready: '$(printf '%s' "$CB" | cut -c1-200)'"
fi

# ---- THE APPLY AGENT'S DOOR (2026-12-17, the panel: "nothing exercises /v1 with AGENT_PROXY_TOKEN, yet it is
# ---- the production path for the apply agent"). Refused without a token and with a wrong one, answered with
# ---- the deployment's own token - read inside the container, never printed. One tiny metered call.
PX_ANON=$($IN sh -c "curl -s -o /dev/null -w '%{http_code}' --max-time 20 -X POST -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8000/v1/chat/completions" 2>/dev/null | tr -dc '0-9')
# the WRONG token is made at run time: a literal one in a curl Authorization header is exactly what gitleaks'
# curl-auth-header rule exists to catch (it did, 2026-12-17) - and it is no credential, so nothing is hidden.
PXW="gate-wrong-token-$$"
PX_BAD=$($IN sh -c "curl -s -o /dev/null -w '%{http_code}' --max-time 20 -X POST -H 'Content-Type: application/json' -H 'Authorization: Bearer $PXW' --data '{}' http://127.0.0.1:8000/v1/chat/completions" 2>/dev/null | tr -dc '0-9')
PX_OK=$($IN sh -c 'printf %s "{\"model\":\"jhw-driver\",\"max_tokens\":16,\"messages\":[{\"role\":\"user\",\"content\":\"Reply with the single word ready.\"}]}" > /tmp/px.json; [ -n "$AGENT_PROXY_TOKEN" ] || { echo NOTOKEN; exit 0; }; curl -s --max-time 90 -o /tmp/px_out.txt -w "%{http_code}" -X POST -H "Content-Type: application/json" -H "Authorization: Bearer $AGENT_PROXY_TOKEN" --data-binary @/tmp/px.json http://127.0.0.1:8000/v1/chat/completions' 2>/dev/null | tr -dc 'A-Z0-9')
PXB=$($IN sh -c 'cat /tmp/px_out.txt 2>/dev/null' 2>/dev/null | tr -d '\n' | cut -c1-160)
if [ "$PX_OK" = "NOTOKEN" ]; then
  chk agent_proxy_path no "AGENT_PROXY_TOKEN is not set in jhw-web - the apply agent's door cannot open (anon=${PX_ANON:-none} wrong=${PX_BAD:-none})"
elif [ "$PX_ANON" = "401" ] && [ "$PX_BAD" = "401" ] && [ "$PX_OK" = "200" ] && printf '%s' "$PXB" | grep -q '"choices"'; then
  chk agent_proxy_path yes "POST /v1/chat/completions: no token 401, a wrong token 401, the deployment's AGENT_PROXY_TOKEN 200 with a choices body (model jhw-driver, the alias the apply agent sends)"
else
  chk agent_proxy_path no "POST /v1/chat/completions: no token ${PX_ANON:-none}, wrong token ${PX_BAD:-none}, right token ${PX_OK:-none} (want 401/401/200 with choices): '$(printf '%s' "$PXB" | cut -c1-120)'"
fi

GC=$($IN curl -s -o /tmp/jhw_gen_out.json -w '%{http_code}' --max-time __JOB_TIMEOUT__ \
     -X POST -H 'Content-Type: application/json' -H "Cookie: $GSESS" --data-binary @/tmp/jhw_gen.json \
     http://127.0.0.1:8000/api/electronic/generate 2>/dev/null)
$IN sh -c 'cat /tmp/jhw_gen_out.json 2>/dev/null' > /tmp/jhw_gen_out.json 2>/dev/null
# THE MANIFEST NAMING A FILE IS NOT THE FILE EXISTING WITH CONTENT IN IT. Size the rendered
# artifacts where they actually live: inside the container, under DATA_DIR.
JID=$(sed -n 's/.*"job_id"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' /tmp/jhw_gen_out.json | head -1)
[ -n "$JID" ] && $IN sh -c "printf '%s %s' '$BID' '$JID' > /data/.gate_persist" 2>/dev/null
: > /tmp/jhw_sizes.txt
if [ -n "$JID" ]; then
  $IN sh -c "cd /data 2>/dev/null && find . -path '*$JID*' -type f \( -name '*.pdf' -o -name '*.docx' -o -name 'run*log*.txt' \) -printf '%f %s\n' 2>/dev/null" > /tmp/jhw_sizes.txt 2>/dev/null
fi
# THREE DIFFERENT PROPERTIES of one expensive run, so a failure says WHICH one broke. They are
# computed in python because the manifest is JSON, in the ONE helper shipped by ship_verdict_py() -
# a second copy of "what does this manifest prove" is a second place for it to rot. The verdicts are
# still EMITTED by chk, so there is exactly one emitter of the CHECK| protocol.
# WHAT THE DOCUMENT SAYS, not how many bytes it took to say it. pypdf is already in the image
# (attach.py reads uploaded PDFs with it), so this costs nothing and answers the question the byte
# count was only standing in for. A file the reader cannot open prints -1: UNKNOWN, never zero.
: > /tmp/jhw_pdftext.txt
: > /tmp/jhw_doc_says.txt
if [ -n "$JID" ]; then
  $IN rm -f /tmp/jhw_doc_says.txt >/dev/null 2>&1
  $IN python -c "
import os, sys
try:
    from pypdf import PdfReader
except Exception as e:
    sys.exit(0)
for root, _d, fs in os.walk('/data'):
    if '$JID' not in root:
        continue
    for f in sorted(fs):
        low = f.lower()
        if low.endswith('.txt') and 'log' in low:
            # THE RUN LOG IS READ, NOT COUNTED (2026-12-15, kimi): it must say the run COMPLETED and
            # hold no traceback. NO DOUBLE QUOTE in this block (it lives inside a shell string).
            try:
                lt = open(os.path.join(root, f), encoding='utf-8', errors='replace').read()
            except Exception:
                lt = ''
            st = ('EMPTY' if len(lt.strip()) < 200 else 'TRACEBACK' if 'Traceback (most recent' in lt
                  else 'clean' if ('TAILORING COMPLETE' in lt and 'tailor_done' in lt) else 'NOTDONE')
            with open('/tmp/jhw_doc_says.txt', 'a') as fh:
                fh.write('%s runlog %s\n' % (f, st))
            continue
        if not low.endswith(('.pdf', '.docx')):
            continue
        try:
            # A WHOLE FILE, not only readable text (28 Dec 2026, kimi: two readers can agree on the text of a broken file)
            raw = open(os.path.join(root, f), 'rb').read()
            if low.endswith('.pdf'):
                whole = raw[:5] == b'%PDF-' and b'%%EOF' in raw[-1024:]
            else:
                import io, zipfile
                whole = zipfile.ZipFile(io.BytesIO(raw)).testzip() is None
            if not whole:
                raise ValueError('not a whole file')
            if low.endswith('.pdf'):
                txt = ''.join((p.extract_text() or '') for p in PdfReader(os.path.join(root, f)).pages)
            else:
                # A .docx is OPENED, not weighed (the panel): a zip of broken XML has a size too.
                import docx
                txt = ' '.join(par.text for par in docx.Document(os.path.join(root, f)).paragraphs)
            n = len(' '.join(txt.split()))
            low_t = ' '.join(txt.split()).lower()
            # WHAT IT SAYS, not only how much (2026-12-13, kimi: XXXX repeated 1297 times would pass).
            # NO DOUBLE QUOTE in this block: it lives inside a shell double-quoted python -c string.
            # The fixture's candidate is Jane Gate, a presales architect: every document must name her and
            # carry at least one term of the job and her record.
            terms = [t for t in ('presales', 'sase', 'ztna', 'meddicc', 'rfp') if t in low_t]
            with open('/tmp/jhw_doc_says.txt', 'a') as fh:
                fh.write('%s %s %s\\n' % (f, 'name' if 'jane gate' in low_t else 'NONAME', ','.join(terms) or 'NOTERMS'))
        except Exception:
            n = -1
            with open('/tmp/jhw_doc_says.txt', 'a') as fh:
                fh.write('%s BROKEN NOTERMS\\n' % f)
        print(f, n)
" > /tmp/jhw_pdftext.txt 2>/dev/null
  docker cp "$C":/tmp/jhw_doc_says.txt /tmp/jhw_doc_says.txt >/dev/null 2>&1 || : > /tmp/jhw_doc_says.txt
  $IN rm -f /tmp/jhw_doc_says.txt >/dev/null 2>&1
fi
python3 /tmp/jhw_verdict.py "$GC" /tmp/jhw_gen_out.json /tmp/jhw_sizes.txt /tmp/jhw_pdftext.txt /tmp/jhw_doc_says.txt > /tmp/jhw_gen_verdicts.txt 2>&1
while IFS='|' read -r n o d; do
  [ -n "$n" ] && chk "$n" "$o" "$d"
done < /tmp/jhw_gen_verdicts.txt

# ---- THE CONTAINER RUNS THE IMAGE THIS DEPLOY BUILT (2026-12-13, kimi on the CI panel: engine_fresh hashes
# ---- backend/app/*.py only - "a stale or tampered deploy could run old code while those match"). The build
# ---- INPUTS (Dockerfile.web, docker-compose.web.yml, frontend, backend) are the shipped fingerprint the
# ---- release already guards end to end; what was unmeasured is whether the running container came from the
# ---- image those inputs just produced. Compare the container's image id with the tag's.
IMG_RUN=$(docker inspect -f '{{.Image}}' "$C" 2>/dev/null)
IMG_REF=$(docker inspect -f '{{.Config.Image}}' "$C" 2>/dev/null)
IMG_TAG=$(docker image inspect -f '{{.Id}}' "$IMG_REF" 2>/dev/null)
if [ -z "$IMG_RUN" ] || [ -z "$IMG_TAG" ]; then
  chk image_is_current no "could not read the image ids (container=${IMG_RUN:-none}, ${IMG_REF:-?}=${IMG_TAG:-none}) - the check could not see its subject"
elif [ "$IMG_RUN" = "$IMG_TAG" ]; then
  chk image_is_current yes "the container runs ${IMG_REF} as it stands now (${IMG_RUN:7:12}) - recreated from the image this deploy built from the shipped Dockerfile.web and compose file"
else
  chk image_is_current no "STALE CONTAINER: it runs ${IMG_RUN:7:12} but ${IMG_REF} is now ${IMG_TAG:7:12} - it was not recreated from the image this deploy built"
fi

# ---- THE DEPLOY PROOF. A liveness probe is not a deploy proof: a three-day-old container answers
# ---- /api/health and 401s /api/me perfectly happily. Compare the sha256 of every backend python
# ---- file INSIDE the container against the sources this deploy actually shipped to the droplet.
SUM_IN=$($IN sh -c 'cd /app/app 2>/dev/null && find . -name "*.py" -not -path "*__pycache__*" | LC_ALL=C sort | xargs sha256sum 2>/dev/null | sha256sum' | cut -d" " -f1)
N_IN=$($IN sh -c 'cd /app/app 2>/dev/null && find . -name "*.py" -not -path "*__pycache__*" | wc -l' | tr -d ' ')
SUM_ON=$(cd __APP_DIR__/backend/app 2>/dev/null && find . -name "*.py" -not -path "*__pycache__*" | LC_ALL=C sort | xargs sha256sum 2>/dev/null | sha256sum | cut -d" " -f1)
N_ON=$(cd __APP_DIR__/backend/app 2>/dev/null && find . -name "*.py" -not -path "*__pycache__*" | wc -l | tr -d ' ')
if [ "${N_IN:-0}" -lt 6 ] || [ "${N_ON:-0}" -lt 6 ]; then
  chk engine_fresh no "could not enumerate the sources (container=${N_IN:-0} files, droplet=${N_ON:-0}) - the check could not see its subject, which is not the same as a match"
elif [ -n "$SUM_IN" ] && [ "$SUM_IN" = "$SUM_ON" ]; then
  chk engine_fresh yes "backend python in the container matches the shipped sources ($N_IN files, ${SUM_IN}) - covers backend/app/*.py only, NOT the frontend bundle"
else
  chk engine_fresh no "STALE CONTAINER: container=${SUM_IN} ($N_IN files) vs shipped=${SUM_ON} ($N_ON files) - the image was not rebuilt from this source"
fi

# ---- THE SPA BUNDLE WAS BUILT FROM THIS SOURCE. Named by the panel on every run: engine_fresh saw
# ---- the backend only. Dockerfile.web writes /app/frontend_srchash in the SAME RUN as `npm run
# ---- build`, after it succeeds; here the same hash is recomputed over the shipped frontend/.
FS_IN=$($IN sh -c 'cat /app/frontend_srchash 2>/dev/null' | tr -d ' \n')
FS_ON=$(cd __APP_DIR__/frontend 2>/dev/null && find src index.html package.json vite.config.js -type f 2>/dev/null | LC_ALL=C sort | xargs sha256sum 2>/dev/null | sha256sum | cut -d" " -f1)
FN_ON=$(cd __APP_DIR__/frontend 2>/dev/null && find src index.html package.json vite.config.js -type f 2>/dev/null | LC_ALL=C sort | wc -l | tr -d ' ')
if [ -z "$FS_IN" ] || [ "${FN_ON:-0}" -lt 3 ]; then
  chk frontend_fresh no "could not read the bundle's source hash (image='${FS_IN:-none}', shipped files=${FN_ON:-0}) - the check could not see its subject, which is not the same as a match"
elif [ "$FS_IN" = "$FS_ON" ]; then
  chk frontend_fresh yes "the SPA bundle in the image was built from the shipped frontend sources ($FN_ON files, $FS_IN), hash written by the build step itself - delivery and provenance, not execution"
else
  chk frontend_fresh no "STALE BUNDLE: image built from ${FS_IN} vs shipped ${FS_ON} ($FN_ON files) - the SPA was not rebuilt from this source"
fi

EL=$($IN sh -c 'printenv EVENTS_LOG' 2>/dev/null)
if [ -z "$EL" ]; then
  chk events_written no "EVENTS_LOG is not set in the container - structured events have nowhere to go"
else
  # THIS PASS, NOT HISTORY (2026-12-13, kimi on the panel): the log is SHARED and keeps every earlier
  # run, so "N lines tagged jhw-web" passed even for an app that had stopped writing. One request with
  # a fresh nonce in its path must come back as a line in the log - written now, by this container.
  NONCE="gate-$(date +%s)-$$"
  # UP TO FIVE TRIES (2026-12-24): on 23 Dec one unanswered request, seconds after the reboot, refused a release with
  # 60 of 61 checks green - and the fixes in it never reached him. An app that does not write fails all five.
  for TRY in 1 2 3 4 5; do
    $IN curl -s -o /dev/null --max-time 10 "http://127.0.0.1:8000/api/$NONCE" >/dev/null 2>&1
    sleep 2
    EN=$($IN sh -c "grep -c '$NONCE' \"$EL\" 2>/dev/null" | tr -d ' ')
    [ "${EN:-0}" -ge 1 ] && break
  done
  # ...AND IT IS ONE WHOLE JSON OBJECT (2026-12-17, kimi: "a truncated line would pass and break promtail's
  # json stage"). The line carrying the nonce is parsed by the container's own python.
  EJ=$($IN sh -c "grep '$NONCE' \"$EL\" 2>/dev/null | tail -1 | python -c 'import sys,json; d=json.loads(sys.stdin.read()); print(\"json\" if isinstance(d, dict) and d.get(\"evt\") else \"notobj\")' 2>/dev/null || echo notjson")
  if [ "${EN:-0}" -ge 1 ] && [ "$EJ" != "json" ]; then
    chk events_written no "the request made by THIS pass (/api/$NONCE) is in $EL but its line is not one JSON object with an evt field ($EJ) - promtail's json stage would drop it"
  elif [ "${EN:-0}" -ge 1 ]; then
    chk events_written yes "the request made by THIS pass (/api/$NONCE) is in $EL ($EN line, parsed as one JSON object with an evt field) - written now, not history (proves the WRITE; on the twin there is no promtail/Loki, so it does NOT prove the pipeline)"
  else
    chk events_written no "the request made by THIS pass (/api/$NONCE) is not in $EL - the app is not appending now, whatever older lines the shared log holds"
  fi
fi

# ==============================================================================================
# THE ALERT CHAIN, FIRED FOR REAL. Nothing on either side of this estate had ever proven that
# jobhuntwow can produce a security alert, and for 24 measured hours it did not: 4002 requests,
# 320 attack-shaped, 0 alerts, because the SPA catch-all answered 200 to everything and the rules
# that catch scanners are gated on 404/403. A check that cannot fail is not a check, so this one
# sends the real thing at the real container and reads the real event log.
#
# X-Forwarded-For CARRIES A DOCUMENTATION ADDRESS (RFC 5737 TEST-NET-3) ON PURPOSE. Both the
# sidecar and observability read XFF first, so the scoring, the tarpit and any block land on
# 203.0.113.77 and never on loopback - otherwise this section would block the health checks that
# run after it. Which is also why it is LAST in this script.
#
# THE TWIN DOES NOT PAGE: deploy_to_staging() ships ALERT_DELIVERY=0, so fire() writes the
# security_alert event and skips the Telegram/email send. Detection is what is asserted here;
# delivery is a different failure and asserting it would mean messaging the operator every release.
echo "#### ALERTCHAIN"
PIP=203.0.113.77
# BASELINE FIRST (2026-12-13, kimi on the panel): the events log is shared and cumulative, so counting
# every security_alert ever written passed on history. Only alerts written AFTER this line count.
EL2=$($IN sh -c 'printenv EVENTS_LOG' 2>/dev/null)
AL_0F=$($IN sh -c "grep security_alert \"$EL2\" 2>/dev/null | grep -c jhw-web" | tr -d ' ')
AL_0D=$(docker logs "$C" 2>&1 | grep security_alert | grep -c jhw-web)
# THE APP'S OWN 404, MEASURED PER PATH (2026-12-14, kimi on the CI panel, rightly): from ONE source
# the shield answers 429 after the third probe, so 3 of 6 paths were never asked of the app and a
# regression in their 404 would hide behind the limiter. Each path is asked ONCE from its OWN
# documentation address (RFC 5737 TEST-NET-2), one probe per source so no shield rule can trip,
# the octet derived from this pass's clock so a persisted block from an earlier pass is not reused.
# All six must be 404; a 429 here is NAMED as the shield answering, which means NOT MEASURED.
F404=0; F200=0; F429=0; FCODES=""; FO=$(( $(date +%s) % 180 + 20 ))
for PP in /.env /wp-login.php /phpmyadmin/ /.git/config /.aws/credentials /admin.php; do
  FO=$((FO+1)); FIP="198.51.100.$FO"
  FRC=$($IN curl -s -o /dev/null -w '%{http_code}' --max-time 25 -H "X-Forwarded-For: $FIP" "http://127.0.0.1:8000$PP" 2>/dev/null)
  FCODES="$FCODES $PP=${FRC:-none}@$FIP"
  [ "$FRC" = "404" ] && F404=$((F404+1))
  [ "$FRC" = "200" ] && F200=$((F200+1))
  [ "$FRC" = "429" ] && F429=$((F429+1))
done
P404=0; P200=0; PCODES=""
for PP in /.env /wp-login.php /phpmyadmin/ /.git/config /.aws/credentials /admin.php; do
  PRC=$($IN curl -s -o /dev/null -w '%{http_code}' --max-time 25 -H "X-Forwarded-For: $PIP" "http://127.0.0.1:8000$PP" 2>/dev/null)
  PCODES="$PCODES $PP=${PRC:-none}"
  [ "$PRC" = "404" ] && P404=$((P404+1))
  [ "$PRC" = "200" ] && P200=$((P200+1))
done
# A 200 IS THE REGRESSION. 404 is the fix; 429 is the local shield refusing the same source, which
# is also a refusal and also not a catch-all. Only 200 means the SPA swallowed a probe again.
if [ "$(( ${F200:-0} + ${P200:-0} ))" -gt 0 ]; then
  chk probe_paths_are_refused no "the SPA catch-all answered 200 to a probe path - the alert rules are gated on 404/403 and cannot fire. One source per path:$FCODES | one source:$PCODES"
elif [ "${F404:-0}" -eq 6 ]; then
  chk probe_paths_are_refused yes "the APP answered 404 to all 6 probe paths, each asked once from its own fresh source, so per-source scoring had nothing to act on:$FCODES. The alert pass from one source then saw:$PCODES (a 429 there is the shield answering a source that already probed 3 paths)"
elif [ "${F404:-0}" -ge 3 ] && [ "$(( ${F404:-0} + ${F429:-0} ))" -eq 6 ]; then
  chk probe_paths_are_refused yes "the APP answered 404 to ${F404} of 6 probe paths, each asked once from its own fresh source; the other ${F429} got 429 on a SINGLE probe from an unseen source, which only a PATH rule does (IP scoring needs 3), and production applies that rule before the app too:$FCODES. The alert pass from one source then saw:$PCODES"
else
  chk probe_paths_are_refused no "only ${F404:-0} of 6 probe paths answered 404 when each was asked once from its own source:$FCODES"
fi

sleep 1
# NAME WHERE THE EVIDENCE CAME FROM. emit() writes to the events log AND stdout, so a failure to
# append to the shared volume is not a failure to detect - but the two are different facts and a
# check that does not say which one it read sends the next investigation down the wrong road.
AL_SRC="none"; AL_N=0
if [ -n "$EL2" ]; then
  AL_1=$($IN sh -c "grep security_alert \"$EL2\" 2>/dev/null | grep -c jhw-web" | tr -d ' ')
  AL_N=$(( ${AL_1:-0} - ${AL_0F:-0} ))
  [ "$AL_N" -gt 0 ] && AL_SRC="$EL2 (${AL_0F:-0} before the probes, ${AL_1:-0} after)"
fi
if [ "${AL_N:-0}" -le 0 ]; then
  AL_1=$(docker logs "$C" 2>&1 | grep security_alert | grep -c jhw-web)
  AL_N=$(( ${AL_1:-0} - ${AL_0D:-0} ))
  [ "$AL_N" -gt 0 ] && AL_SRC="docker logs $C (stdout, ${AL_0D:-0} before, ${AL_1:-0} after; the shared events volume had none new)"
fi
AL_RULE=$($IN sh -c "grep security_alert \"$EL2\" 2>/dev/null | tail -1" | sed 's/.*"rule": *"\([a-z_]*\)".*/\1/')
if [ "${AL_N:-0}" -ge 1 ]; then
  chk security_alert_fires yes "$AL_N NEW security_alert event(s) tagged jhw-web written by THIS pass's 6 probe paths, read from $AL_SRC (last rule: ${AL_RULE:-unparsed}). Proves DETECTION and the event write; delivery is suppressed on the twin by ALERT_DELIVERY=0"
else
  chk security_alert_fires no "SIX probe paths produced NO NEW security_alert tagged jhw-web (counted before and after them), in ${EL2:-no EVENTS_LOG} or on stdout. The rules are in observability.Alerts.observe_http and are fed by install_middleware; either the probes were not 404s (see probe_paths_are_refused), the middleware is not installed, or ALERTS_ENABLED=0"
fi

DF=$(df -P / | awk 'NR==2{print $4}')
DP=$(df -P / | awk 'NR==2{print $5}' | tr -d '%')
if [ "${DP:-100}" -lt 90 ]; then chk disk yes "${DF}KB free on / (${DP}% used)"; else chk disk no "${DP}% of / is used (${DF}KB free) - a docker build will fail"; fi

MA=$(free -m | awk '/Mem:/{print $7}')
if [ "${MA:-0}" -ge 250 ]; then chk memory yes "${MA}MB available"; else chk memory no "only ${MA:-0}MB available - the app or a build will be OOM-killed"; fi

echo "#### HEALTH_END"
"""

# The verdict computation is written to the droplet ONCE and re-used by both python invocations, so
# there is exactly one implementation of "what does this manifest prove".
VERDICT_PY = r"""
# jhw_verdict.py - job verdicts from the generate manifest.
# ONE implementation, shipped to the droplet by gate.ship_verdict_py() and called once per pass.
#
#     python3 /tmp/jhw_verdict.py <http_code> <manifest.json> [<sizes.txt>]
#
# Prints `name|yes|no|detail` lines; the CALLER emits them through chk(), so the CHECK| protocol
# keeps exactly one emitter.
#
# NOTE: no docstring, deliberately. This source is embedded in an r-string in gate.py and a triple
# quote here terminates that literal - which is a syntax error in gate.py, not here.
import json, sys

code = sys.argv[1] or "?"
path = sys.argv[2]
sizes = {}
if len(sys.argv) > 3:
    try:
        for ln in open(sys.argv[3], encoding="utf-8", errors="replace"):
            parts = ln.split()
            if len(parts) >= 2 and parts[-1].isdigit():
                sizes[" ".join(parts[:-1])] = int(parts[-1])
    except Exception:
        pass


def out(name, ok, detail):
    # squash newlines and pipes HERE too: this text becomes a CHECK| field downstream.
    print("%s|%s|%s" % (name, "yes" if ok else "no",
                        " ".join(str(detail).replace("|", " ").split())[:900]))


try:
    m = json.load(open(path, encoding="utf-8"))
    if not isinstance(m, dict):
        raise ValueError("manifest is %s, not an object" % type(m).__name__)
except Exception as e:
    raw = ""
    try:
        raw = open(path, encoding="utf-8", errors="replace").read()[:200]
    except Exception:
        pass
    # Report the failure on ALL THREE names. Staying silent would turn a readable failure into
    # missing evidence, which is a worse thing to hand an operator.
    for n in ("job_completes", "job_artifacts_rendered", "auditor_not_author"):
        out(n, False, "HTTP %s and the response is not a manifest (%s: %s) raw=%r"
                      % (code, type(e).__name__, e, raw))
    sys.exit(0)

files = [f for f in (m.get("files") or []) if isinstance(f, str)]


def _audit_said(m):
    # WHAT the reviewer flagged when its round was refused - so REFUSED is evidence, not a mood.
    # (No triple quotes in here: VERDICT_PY is itself a raw triple-quoted string.)
    try:
        rounds = ((m.get("audit") or {}).get("rounds") or [])
        r = rounds[-1] if rounds else {}
        inv = [x.get("text") or x.get("claim") or x.get("where") for x in
               ((r.get("kept") or {}).get("invented_facts") or [])][:2]
        if not (r.get("refused_all") or inv):
            return ""
        return " <<audit: %s; flagged: %s>>" % (str(r.get("refused_reason") or "")[:140],
                                                 "; ".join(str(x)[:90] for x in inv if x) or "-")
    except Exception as e:
        return " <<audit unreadable: %s>>" % type(e).__name__
# THE APP'S OWN DEPTH FLOOR IS PART OF "COMPLETED" (2026-12-17, kimi: "a 40% shorter resume passes"). Each run is
# a NEW model draft, so length varies run to run and is not an invariant; what must hold on EVERY run is the
# tailor's own floor (prose 900 resume / 700 cover), reported in the manifest. A thin draft, or no report, fails.
_q = m.get("quality") if isinstance(m.get("quality"), dict) else {}
_docs = [f for f in files if not f.lower().endswith(".txt")]
_thin = [k for k in ("resume_thin", "cover_thin") if _q.get(k) is not False]
out("job_completes", code == "200" and len(_docs) >= 4 and not _thin,
    "HTTP %s, %d documents (4 needed) and %d run log: %s, elapsed %sms, job_id=%s, notes the app shows the applicant: %d (not part of this verdict) %s, quality=%s"
    % (code, len(_docs), len(files) - len(_docs), files[:6], m.get("elapsed_ms"), m.get("job_id"),
       len(m.get("warnings") or []),
       # WHAT the warning SAYS, not only how many (the panel, 2026-12-09) - QUOTED in << >> so the
       # demoter reads it as the app's words, not as this check's verdict
       " ".join("<<%s>>" % str(w)[:160].replace(">>", "> >") for w in (m.get("warnings") or [])[:3])
       + _audit_said(m)
       # WHAT THE RUN ITSELF REPORTED (the panel, 2026-12-11: "the run log could hold a 'generation
       # failed' note nobody reads"). The manifest's own errors list, quoted like the warnings.
       + (" errors=%d %s" % (len(m.get("errors") or []), " ".join(
           "<<%s>>" % str(e)[:160].replace(">>", "> >") for e in (m.get("errors") or [])[:3]))),
       m.get("quality"))
    + ((" BELOW THE APP'S OWN DEPTH FLOOR (or not reported): %s" % _thin) if _thin else ""))

# A FLOOR IS MEASURED AGAINST THE DOCUMENT IT GUARDS. One 6000-byte floor for every artefact
# called a perfectly good resume TOO SMALL on three releases: a .docx is a zip of XML and lands
# near 37 kB, while a reportlab PDF carrying the same 1800 characters is 2.6-3.2 kB. Same words,
# twelve times the bytes. So the floor is per FORMAT - and bytes are a weak proxy anyway, which
# is why the PDFs are also opened and their TEXT counted. That is the question the size was
# standing in for: does the document the candidate would send actually say anything.
FLOORS = {".pdf": 1200, ".docx": 10000, ".txt": 200}
small = sorted(k for k, v in sizes.items()
               if int(v or 0) < FLOORS.get(k[k.rfind("."):].lower(), 1200))
chars = {}
if len(sys.argv) > 4:
    try:
        for ln in open(sys.argv[4], encoding="utf-8", errors="replace"):
            parts = ln.split()
            if len(parts) >= 2 and parts[-1].lstrip("-").isdigit():
                chars[" ".join(parts[:-1])] = int(parts[-1])
    except Exception:
        pass
# -1 means the reader itself could not run: unknown, never scored as empty (absence of evidence).
thin = sorted(k for k, v in chars.items() if 0 <= v < 400)
unread = sorted(k for k, v in chars.items() if v < 0)
# WHAT EACH DOCUMENT SAYS: the fixture candidate's NAME and at least one term of the job and her record.
says = {}
if len(sys.argv) > 5:
    try:
        for ln in open(sys.argv[5], encoding="utf-8", errors="replace"):
            parts = ln.split()
            if len(parts) >= 3:
                says[" ".join(parts[:-2])] = (parts[-2], parts[-1])
    except Exception:
        pass
runlogs = {k: v[1] for k, v in says.items() if v[0] == "runlog"}
says = {k: v for k, v in says.items() if v[0] != "runlog"}
wrong = sorted(k for k, (nm, tm) in says.items() if nm != "name" or tm == "NOTERMS")
blind = not says and bool(chars)
# THE RUN LOG (2026-12-15, kimi): the manifest names it; it must also SAY the run completed, with no traceback.
listed_log = [f for f in files if f.lower().endswith(".txt") and "log" in f.lower()]
bad_log = sorted("%s=%s" % (k, v) for k, v in runlogs.items() if v != "clean")
log_missing = bool(listed_log) and not runlogs


def _lbl(f):
    # resume_jobhw-gate_presales-architect.pdf -> resume.pdf: short enough that the panel sees ALL of them
    stem, _, ext = f.rpartition(".")
    head = stem.split("_letter")[0] + ("_letter" if "_letter" in stem else "") if stem.startswith("cover") else stem.split("_")[0]
    return "%s.%s" % (head, ext)


# TWO READERS, ONE CONTENT (2026-12-15, kimi: 'identical DOCX/PDF counts are suspicious'). The DOCX is read
# by python-docx and the PDF by pypdf, both whitespace-normalised: the SAME words are the point - both are
# rendered from one struct. So it is a CHECK now: a pair that disagrees by more than 25% lost a section in
# one renderer.
pairs = {}
for k, v in chars.items():
    if v >= 0 and "." in k:
        pairs.setdefault(k.rsplit(".", 1)[0], {})[k.rsplit(".", 1)[1].lower()] = v
disagree = sorted("%s docx=%d pdf=%d" % (_lbl(b + ".pdf")[:-4], p["docx"], p["pdf"]) for b, p in pairs.items()
                  if "docx" in p and "pdf" in p and abs(p["docx"] - p["pdf"]) > 0.25 * max(p["docx"], p["pdf"], 1))
if sizes:
    docs = sorted(k for k in sizes if not k.lower().endswith(".txt"))
    ok = (not small) and (not thin) and (not wrong) and (not blind) and len(docs) >= 4 and not bad_log \
        and not log_missing and not disagree
    out("job_artifacts_rendered", ok,
        "%d docs, each a whole file, opened+read: %s | run log: %s%s%s%s%s%s%s%s%s"
        % (len(docs),
           "; ".join("%s %sch %s" % (_lbl(k),
                                            ("%d" % chars[k]) if chars.get(k, -1) >= 0 else "unread",
                                                ("Jane+%s" % says[k][1]) if k in says and says[k][0] == "name" else "NO-NAME")
                     for k in docs),
           (", ".join("%s" % v for v in runlogs.values()) + " (says COMPLETE)") if runlogs and not bad_log
           else ("%s" % bad_log if bad_log else ("listed but not read" if log_missing else "none listed")),
           (" UNDER ITS FORMAT FLOOR: %s" % small) if small else "",
           (" CARRIES ALMOST NO TEXT: %s" % thin) if thin else "",
           (" DOES NOT SAY WHO OR WHAT (no candidate name, or no term of the job): %s" % wrong) if wrong else "",
           (" the content could not be read at all - not a pass" if blind else ""),
           (" DOCX AND PDF DISAGREE: %s" % disagree) if disagree else "",
           (" RUN LOG NOT CLEAN: %s" % bad_log) if bad_log else "",
           (" THE RUN LOG WAS LISTED BUT NOT READ" if log_missing else ""),
           (" (the reader could not open: %s - unknown, not scored)" % unread) if unread else ""))
else:
    out("job_artifacts_rendered", False,
        "no rendered artifact could be sized on disk (the manifest listed %d file(s)) - being "
        "unable to see the subject is not a pass" % len(files))

mods = m.get("models") or {}
author, auditor = str(mods.get("resume") or ""), str(mods.get("auditor") or "")
out("auditor_not_author", bool(author) and bool(auditor) and author != auditor,
    "author=%r auditor=%r auditor_vendor=%r - nothing may mark its own work"
    % (author, auditor, mods.get("auditor_vendor")))
"""

REBOOT = "echo '#### REBOOT'\n(sleep 1; systemctl reboot) >/dev/null 2>&1 &\necho issued\n"

# THE DAEMON'S OWN ACCOUNT. 2026-12-09: the pre-reboot pass died on "Cannot connect to the Docker
# daemon" and the run printed 17 missing checks and no cause, so the reboot that followed erased
# the only live evidence. When a pass is cut short this is read BEFORE the reboot, and the PREVIOUS
# boot's journal is read after it. It names; it never decides - the gate is still the checks.
DAEMON = r"""
echo '#### DAEMON'
for u in docker containerd; do
  echo "$u: $(systemctl is-active $u 2>&1) since $(systemctl show $u -p ActiveEnterTimestamp --value 2>&1) restarts=$(systemctl show $u -p NRestarts --value 2>&1)"
done
free -m 2>&1 | head -3
echo '--- kernel: out-of-memory kills, this boot ---'
journalctl -k --no-pager -o short-iso 2>/dev/null | grep -iE 'out of memory|oom-kill|killed process' | tail -15
echo '--- docker + containerd journal, last 40 lines ---'
journalctl -u docker -u containerd --no-pager -o short-iso -n 40 2>&1
echo '--- dpkg: docker/containerd installs or upgrades (an upgrade restarts the daemon) ---'
grep -hE ' (upgrade|install) (docker|containerd)' /var/log/dpkg.log 2>/dev/null | tail -5
echo '#### DAEMON_END'
"""
DAEMON_PREV = r"""
echo '#### DAEMON_PREV'
echo '--- PREVIOUS boot: out-of-memory kills ---'
journalctl -b -1 -k --no-pager -o short-iso 2>/dev/null | grep -iE 'out of memory|oom-kill|killed process' | tail -15
echo '--- PREVIOUS boot: docker + containerd journal, last 40 lines ---'
journalctl -b -1 -u docker -u containerd --no-pager -o short-iso -n 40 2>&1
echo '#### DAEMON_END'
"""


def daemon_evidence(say, script) -> str:
    """Read the daemon's own account and PRINT it in full (a tail shows whatever was noisiest).
    Never raises: a diagnostic must not be able to fail the gate it explains."""
    try:
        o, e, r = ssh_script(script, timeout=90, retries=1)
    except Exception as ex:
        o, e, r = "", "%s: %s" % (type(ex).__name__, ex), "exc"
    text = (o or "").strip() or "(nothing came back: ssh rc=%s %s)" % (r, (e or "").strip()[:200])
    say("--- DOCKER DAEMON EVIDENCE (read because a pass was cut short) ---")
    for line in text.splitlines():
        say("    " + line)
    return text[-6000:]
BOOTID = ("echo '#### BOOTID'\ncat /proc/sys/kernel/random/boot_id\nuname -r\n"
          "cut -d. -f1 /proc/uptime\n")


def health_script(post_reboot: bool = False) -> str:
    """The rendered HEALTH script. Substitution, NOT %-format: the script is full of printf '%s'."""
    return (HEALTH.replace("__CONTAINER__", CONTAINER)
                  .replace("__POST_REBOOT__", "1" if post_reboot else "0")
                  .replace("__APP_DIR__", APP_DIR)
                  .replace("__JOB_TIMEOUT__", str(JOB_TIMEOUT)))


def provision_script() -> str:
    return (PROVISION.replace("__NETWORK__", NETWORK)
                     .replace("__EVENTS_VOLUME__", EVENTS_VOLUME)
                     .replace("__APP_DIR__", APP_DIR))


def ship_verdict_py() -> str:
    """Put the one verdict implementation on the droplet before HEALTH runs."""
    return ("mkdir -p /opt/stagegate\ncat > /tmp/jhw_verdict.py <<'JHWVEOF'\n%s\nJHWVEOF\n"
            "python3 -m py_compile /tmp/jhw_verdict.py || echo '[!] verdict helper does not compile'\n"
            % VERDICT_PY)


# ============================================================================ parsing the evidence
# A PASS whose DETAIL describes a failure is a BROKEN CHECK, and a check we cannot trust must not be
# counted as evidence that we may promote. Twice on the sibling project the panel spotted exactly
# this and was right both times; it is cheaper to demote it automatically.
_CONTRADICTION = re.compile(
    r"(?i)\b(stale|unrecognis|unrecogniz|unavailable|cannot|could not|failed|failure|broken|"
    r"never |no answer|empty|too small|refus)")
# Phrases that legitimately contain a scary word while describing a HEALTHY outcome. Without these,
# "carries no secret keys" and "does NOT prove the pipeline" would flag themselves. Keep this list
# SHORT and specific: a blanket exemption for one question silences a different question.
_BENIGN = re.compile(r"(?i)(no secret keys|does not prove the pipeline|not the same as a match|"
                     r"no host port bindings|never mark|not empty)")


_QUOTED = re.compile(r"<<.*?(?:>>|$)", re.S)   # an unclosed quote cut at 1000 chars counts too


def self_contradictory(c: dict) -> str:
    """"" or a fragment SHOWING THE MATCH IN CONTEXT.

    It must show the context. Returning the bare regex match printed `detail says 'refus'` on the
    sibling - five characters, matched inside the word "refuses" in a detail that was describing
    correct behaviour, and it took a model reasoning from first principles to work out why a green
    run was being failed. Print what matched AND what surrounds it.
    """
    if not c.get("ok"):
        return ""
    d = str(c.get("detail") or "")
    # QUOTED PRODUCT TEXT IS NOT THE CHECK'S OWN VERDICT. 2026-12-09: job_completes began quoting the
    # tailor's warnings (the panel asked to see them), and one said "The independent review was
    # REFUSED" - the product's guard working as designed - so a green check demoted itself on BOTH
    # passes. Text between << >> is the app's words, reported, and is not scanned.
    d = _QUOTED.sub(" ", d)
    if _BENIGN.search(d):
        return ""
    m = _CONTRADICTION.search(d)
    if not m:
        return ""
    a, b = max(0, m.start() - 30), min(len(d), m.end() + 30)
    return "%r in ...%s..." % (m.group(0), d[a:b].strip())


def parse_checks(text: str) -> list:
    out = []
    for ln in (text or "").splitlines():
        if not ln.startswith("CHECK|"):
            continue
        p = ln.split("|", 3)
        if len(p) != 4:
            continue
        c = {"name": p[1].strip(), "ok": p[2].strip() == "yes", "detail": p[3].strip()}
        word = self_contradictory(c)
        if word:
            c["ok"] = False
            c["detail"] = ("SELF-CONTRADICTORY CHECK (said PASS, detail says %s) -> treated as a "
                           "FAILURE: %s" % (word, c["detail"]))
        out.append(c)
    return out


def say_check(say, c, pad=26, width=96):
    """Print ONE check, WRAPPING the detail rather than truncating it.

    The detail is where a check states WHAT it measured. Cutting it destroys exactly the evidence
    the check exists to provide, silently, on the PASSING path where nobody looks twice - and it
    feeds the panel, so a reviewer reading half a sentence reasons from half the facts. ONE
    implementation, called by both passes: the sibling fixed the pre-reboot loop and left the
    post-reboot loop truncating for three more releases, twelve lines below the comment explaining
    why truncating is wrong.
    """
    d = str(c.get("detail") or "")
    say("  %-*s %s  %s" % (pad, c["name"], "OK  " if c["ok"] else "FAIL", d[:width]))
    rest = d[width:]
    while rest:
        say("  %-*s       %s" % (pad, "", rest[:width]))
        rest = rest[width:]


def completeness(checks: list, expected: list, label: str, rc, prefix="") -> dict:
    """One check ABOUT the checks: did every COMMITTED expectation report in this pass?"""
    got = {c["name"][len(prefix):] if prefix and c["name"].startswith(prefix) else c["name"]
           for c in checks}
    lost = sorted(set(expected) - got)
    if lost:
        return {"name": prefix + "evidence_complete", "ok": False,
                "detail": "%d expected check(s) never reported in the %s pass: %s. The run was cut "
                          "short (ssh rc=%s), so this is MISSING EVIDENCE, not a smaller pass."
                          % (len(lost), label, ", ".join(lost), rc)}
    return {"name": prefix + "evidence_complete", "ok": True,
            "detail": "all %d expected checks reported in the %s pass" % (len(expected), label)}


# ============================================================================ droplet interaction
def deploy_to_staging(say) -> bool:
    """Deploy with THE SAME FUNCTION production uses, pointed at the twin, with no proxy wiring.

    `deploy_direct.deploy()` is exactly what `jhw.py deploy` calls. Using a different path for
    staging would validate something other than what ships - and the sibling's first gate did not
    deploy at all, then health-checked a container that had never been put there and failed 14
    checks for entirely the wrong reason. A gate that fails because the GATE is incomplete teaches
    you to ignore it.

    A SUBPROCESS, not an import: deploy_direct resolves HOST/TGT/SSH at IMPORT time from the
    environment, so overriding the host inside this process would be read too late. `--no-caddy` is
    an existing flag; the twin has no shared proxy to wire.
    """
    host = staging_host()
    say("provisioning %s (docker, the external network + volume compose expects)..." % host)
    out, err, rc = ssh_script(provision_script(), timeout=600)
    for ln in (sections(out).get("PROVISION") or "").splitlines():
        say("  " + ln)
    if rc != 0:
        say("  [X] provisioning failed (rc=%s) %s" % (rc, (err or "").strip()[:200]))
        return False
    say("deploying to the twin with deploy_direct.deploy() - the same call jhw.py deploy makes")
    # THE TWIN NEVER PAGES. The health script below fires real probe paths at this container to
    # prove the alert chain can still fire; without this the operator would get a synthetic attack
    # alert on every single release, and an alert that arrives every time is one you stop reading.
    # Detection is untouched - observability.fire() still writes the security_alert event, which
    # is exactly what the gate then asserts.
    env = dict(os.environ, DROPLET_HOST=host,
               JHW_EXTRA_ENV=((os.environ.get("JHW_EXTRA_ENV", "") + ",") if
                              os.environ.get("JHW_EXTRA_ENV") else "") + "ALERT_DELIVERY=0,JHW_BOARDS_SWEEP=0")
    # ONE ARTIFACT. With WEB_TAG set, the twin PULLS the image CI built and scanned, so staging
    # rehearses the exact bytes production will run. Without it (the operator at his desk), the
    # twin builds from the packed commit exactly as before. A gate that validates a DIFFERENT
    # build from the one that ships is a gate on something nobody deploys.
    _tag = os.environ.get("WEB_TAG", "").strip()
    if _tag:
        say("  twin will PULL the CI artifact (tag %s) - the same bytes production gets" % _tag)
    r = subprocess.run([sys.executable, "-c",
                        "import deploy_direct as dd; dd.deploy(False, %r)" % _tag],
                       cwd=ROOT, env=env)
    if r.returncode != 0:
        say("  [X] the staging deploy failed (exit %s). Production was NOT touched." % r.returncode)
        return False
    return True


# HIS APPLICATION IS NOT CUT IN HALF (2026-12-25): the gate rebooted this server 40 s after his job was opened. The apply agent
# is told to open nothing new, and the one on screen gets up to 10 minutes. Its file is written while a job runs; one
# that nobody touched for 5 minutes belongs to a dead run. No apply agent on this server = nothing to wait for.
WAIT_APPLICATION = r"""
O=/opt/jhw-autopilot/out; [ -d $O ] || { echo "no apply agent on this server"; exit 0; }
touch $O/release_running
F=$O/autopilot.current.json; T=0
while [ -n "$(find $F -mmin -5 2>/dev/null)" ] && [ $T -lt 600 ]; do sleep 10; T=$((T+10)); done
[ -n "$(find $F -mmin -5 2>/dev/null)" ] && echo "an application is still open after ${T}s - it is resumed after the restart" || echo "no application is running (waited ${T}s)"
"""


def wait_for_application(host="", say=print) -> None:
    """Best-effort: it never fails a release."""
    try:
        out, err, rc = ssh_script(WAIT_APPLICATION, host=host, timeout=660, retries=0)
        say("    apply agent: %s" % ((out or "").strip().splitlines() or ["could not ask (ssh rc=%s)" % rc])[-1][:200])
    except Exception as e:
        say("    apply agent: could not ask (%s)" % type(e).__name__)


def boot_id(host="", quiet=False):
    """(boot_id, kernel, uptime_s) or None. retries=0 while polling: a refusal IS the signal."""
    out, _, rc = ssh_script(BOOTID, host=host, timeout=25, retries=0 if quiet else 1)
    if rc != 0:
        return None
    lines = (sections(out).get("BOOTID") or "").splitlines()
    return (lines + ["", "", ""])[:3]


def wait_for_reboot(host, was, timeout=420):
    """Wait for a DIFFERENT boot_id. Returns (seconds, new) or (None, None).

    NOT "wait until ssh answers": right after `systemctl reboot` is issued the box is still up and
    answers instantly, which is how an earlier version of this test reported a 1-second reboot and
    PASSED. A test that can pass without the event happening is not a test. boot_id is regenerated
    by the kernel on every boot, so it is the identity of the running kernel instance.

    Sleep FIRST and sleep LONG: a droplet takes ~25-40s to come back and polling every 8s only buys
    ~30 extra ssh handshakes, which is the shape sshd's PerSourcePenalties exists to refuse - and it
    is the NEXT run that then hangs on its first connection.
    """
    t0 = time.time()
    time.sleep(25)
    while time.time() - t0 < timeout:
        now = boot_id(host, quiet=True)
        if now and was and now[0] and now[0] != was[0]:
            return int(time.time() - t0), now
        time.sleep(30)
    return None, None


def ask_panel(evidence: dict, say) -> dict:
    """Ship quorum.py into the container and run it there (the inference key lives there).

    ADVISORY. Whatever it returns, the gate below is recomputed from the deterministic checks; the
    panel cannot set it. If the panel does not answer at all, that is DATA and the release is
    unaffected.
    """
    q = open(os.path.join(HERE, "quorum.py"), encoding="utf-8").read()
    ev = json.dumps(evidence)
    script = ("set +e\nmkdir -p /opt/stagegate\ncat > /opt/stagegate/quorum.py <<'QEOF'\n%s\nQEOF\n"
              "docker cp /opt/stagegate/quorum.py %s:/tmp/quorum.py >/dev/null 2>&1\n"
              "cat > /tmp/jhw_ev.json <<'EVEOF'\n%s\nEVEOF\n"
              "docker cp /tmp/jhw_ev.json %s:/tmp/jhw_ev.json >/dev/null 2>&1\n"
              "echo '#### PANEL'\n"
              "docker exec %s sh -c 'python3 /tmp/quorum.py < /tmp/jhw_ev.json'\n"
              % (q, CONTAINER, ev, CONTAINER, CONTAINER))
    out, err, rc = ssh_script(script, timeout=900)
    body = sections(out).get("PANEL") or out
    try:
        return json.loads(body[body.index("{"):body.rindex("}") + 1])
    except Exception as e:
        say("  [!] the panel did not return JSON (%s). The gate is unaffected - it is decided by "
            "the deterministic checks." % type(e).__name__)
        # NAME WHAT CAME BACK. 2026-12-09 printed only "ValueError" with an empty stderr, which is
        # unactionable: the raw answer and the ssh rc say whether the panel crashed, timed out or
        # printed prose.
        say("      ssh rc=%s, %d byte(s) came back" % (rc, len(out or "")))
        for line in ((body or "").strip()[-800:] or "(nothing at all)").splitlines():
            say("      | " + line)
        if (err or "").strip():
            say("      stderr: " + (err or "").strip()[-600:])
        return {}


# ============================================================================ the run
def run(reboot_test=True, quiet=False):
    """-> (gate, digest). gate is 'GO', 'NO-GO' or 'SKIP'. Never raises."""
    say = (lambda *a: None) if quiet else (lambda *a: print("  " + " ".join(str(x) for x in a),
                                                           flush=True))
    host = staging_host()
    # A GATE THAT REBOOTS PRODUCTION IS AN OUTAGE WITH A VERDICT ATTACHED. The whole reason the
    # twin exists is that production can never be rebooted as a test; pointing one at the other
    # (a copied env var, a typo in CI) would do exactly that, with every check still passing.
    try:
        import estate
        if estate.twin_is_production():
            return "NO-GO", (
                "REFUSING TO RUN: the staging host and the production host are the same address "
                "(%s). This gate REBOOTS the host it validates on. Nothing was touched.\n"
                "    Unset JHW_STAGING_HOST / STAGING_HOST to use the committed twin (%s)."
                % (host, estate.STAGING))
    except Exception:
        pass
    if not host:
        return "SKIP", (
            "STAGING GATE NOT CONFIGURED - no twin to validate on, so nothing was validated.\n"
            "This is a SKIP, not a pass: no deterministic check ran and the panel saw no evidence.\n"
            "To enable it, create a droplet that matches production (same size, image and region -\n"
            "a twin that differs in those is not a twin) and set ONE variable:\n"
            "    PowerShell:  $env:JHW_STAGING_HOST = \"<ip>\"\n"
            "    bash      :  export JHW_STAGING_HOST=<ip>\n"
            "Then `python ship.py` provisions it, deploys, health-checks, REBOOTS it, health-checks\n"
            "again and asks the panel - all by itself.")

    say("staging twin: %s   (synthetic fixtures only - never production personal data)" % host)
    if not deploy_to_staging(say):
        return "NO-GO", ("Could not deploy to the staging twin (%s), so the change is UNVALIDATED. "
                         "Nothing on production was touched." % host)

    checks = []
    out, err, rc = ssh_script(ship_verdict_py() + health_script(), timeout=JOB_TIMEOUT + 480)
    pre = parse_checks(out)
    # THE SSH RETURN CODE IS NEVER DISCARDED. ssh returns PARTIAL stdout when a connection drops,
    # and a call site that ignores rc reads a cut-short run as a complete one.
    if "#### HEALTH_END" not in out:
        pre.append({"name": "health_run_complete", "ok": False,
                    "detail": "the health script never reached its terminal sentinel (ssh rc=%s, "
                              "%d check(s) received, stderr=%r). Everything above is PARTIAL "
                              "evidence." % (rc, len(pre), (err or "").strip()[:120])})
    kernel_before = (sections(out).get("KERNEL") or "").strip().splitlines()[:1]
    for c in pre:
        say_check(say, c)
    pre.append(completeness(pre, EXPECTED, "pre-reboot", rc))
    say_check(say, pre[-1])
    checks += pre
    daemon = {}
    if "#### HEALTH_END" not in out:
        daemon["pre_reboot_live"] = daemon_evidence(say, DAEMON)

    reboot = {}
    if reboot_test:
        say("rebooting the twin - the one test production can never run...")
        wait_for_application(host)
        was = boot_id(host)
        ssh_script(REBOOT, timeout=60, retries=0)
        waited, now = wait_for_reboot(host, was, timeout=420)
        if waited is None:
            checks.append({"name": "reboot_recovery", "ok": False,
                           "detail": "the twin never came back with a NEW boot_id within 420s "
                                     "(boot_id before=%s)" % ((was or ["?"])[0][:8])})
            say_check(say, checks[-1])
            reboot = {"came_back": False}
        else:
            say("back after %ds - boot_id %s -> %s (kernel %s)"
                % (waited, (was or ["?"])[0][:8], now[0][:8], now[1]))
            checks.append({"name": "reboot_recovery", "ok": True,
                           "detail": "boot_id CHANGED after %ds (kernel %s, uptime %ss) - the "
                                     "kernel instance is genuinely new, not merely reachable"
                                     % (waited, now[1], now[2])})
            say_check(say, checks[-1])
            if daemon:
                daemon["previous_boot"] = daemon_evidence(say, DAEMON_PREV)
            out2, err2, rc2 = ssh_script(ship_verdict_py() + health_script(post_reboot=True),
                                         timeout=JOB_TIMEOUT + 480)
            post = parse_checks(out2)
            if "#### HEALTH_END" not in out2:
                post.append({"name": "health_run_complete", "ok": False,
                             "detail": "the POST-REBOOT health script never reached its terminal "
                                       "sentinel (ssh rc=%s, %d check(s) received)" % (rc2, len(post))})
            for c in post:
                c["name"] = "post_reboot_" + c["name"]
                say_check(say, c)
            post.append(completeness(post, EXPECTED, "post-reboot", rc2, prefix="post_reboot_"))
            say_check(say, post[-1])
            reboot = {"came_back": True, "seconds": waited,
                      "boot_id_before": (was or [None])[0], "boot_id_after": now[0],
                      "kernel_before": kernel_before, "kernel_after": now[1]}
            checks += post

    expected_all = list(EXPECTED) + ["evidence_complete"]
    if reboot.get("came_back"):
        expected_all += ["reboot_recovery"] + ["post_reboot_" + n for n in EXPECTED] \
                        + ["post_reboot_evidence_complete"]
    elif reboot_test:
        expected_all += ["reboot_recovery"]

    evidence = {"host": host, "role": "staging twin (synthetic fixtures only)",
                "checks": checks, "expected": expected_all, "reboot": reboot,
                "docker_daemon": daemon,
                "container": CONTAINER, "ts": int(time.time())}

    say("asking 2 soldiers + 2 auditors to read the SAME evidence (advisory)...")
    verdict = ask_panel(evidence, say)

    # THE GATE IS RECOMPUTED HERE FROM THE CHECKS, whatever the panel said or failed to say. The
    # panel's own copy of the rule is only there so the artifact the operator receives shows it.
    gate, failed, missing = quorum.gate_from_checks(checks, expected_all)
    if not verdict:
        verdict = {"reviews": [], "answered": 0,
                   "digest": quorum.build_digest(evidence, checks, expected_all, failed, missing,
                                                 gate, [])}
    verdict["gate"] = gate
    globals()["_LAST"] = verdict
    return quorum.decide_from_verdict(verdict)


_LAST = {}


def last_verdict():
    return _LAST


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Validate a change on the staging twin (building "
                                             "block: `python ship.py` calls this).")
    ap.add_argument("--no-reboot", action="store_true",
                    help="skip the reboot test (faster, and WEAKER - say so if you use it)")
    ap.add_argument("--print-health", action="store_true",
                    help="print the rendered remote script and exit (no droplet needed)")
    a = ap.parse_args()
    if a.print_health:
        print(provision_script())
        print(health_script())
        return 0
    gate, digest = run(reboot_test=not a.no_reboot)
    print("\n" + digest + "\n\nGATE: %s" % gate)
    # SKIP IS GREEN ONLY WHERE SOMEBODY IS WATCHING. At the operator's desk `ship.py` prints
    # "Continuing to production UNVALIDATED" and he decides. In CI there is nobody to tell, the
    # next job reads an exit code, and a green staging job followed by a production deploy is
    # exactly the thing this gate exists to prevent - so in Actions a SKIP FAILS the job. One
    # repository variable typed `0` could otherwise switch the gate off and paint it green.
    if gate == "SKIP" and os.environ.get("GITHUB_ACTIONS") == "true":
        print("::error title=Staging gate::the gate was SKIPPED, so nothing was validated. In CI "
              "that is a failure, not a note.")
        return 1
    return 0 if gate in ("GO", "SKIP") else 1


if __name__ == "__main__":
    sys.exit(main())
