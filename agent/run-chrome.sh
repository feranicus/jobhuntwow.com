#!/usr/bin/env bash
# Reused from cybergodai/cybergodai (secure browser sandbox). Waits for X, launches HEADFUL
# Google Chrome in the Xvfb display with CDP open on 9222 so browser-use can drive it.
set -euo pipefail

export DISPLAY="${DISPLAY:-:0}"
export HOME="/home/chrome-user"
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/tmp/runtime-chrome-user}"
mkdir -p "$XDG_RUNTIME_DIR"
chown chrome-user:chrome-user "$XDG_RUNTIME_DIR" 2>/dev/null || true
chmod 700 "$XDG_RUNTIME_DIR"

# PERMANENT FIX: a container recreate/kill leaves Chrome's profile singleton lock behind, and Chrome
# then refuses to start (exit 21 -> supervisord FATAL -> CDP never opens). Clear the stale lock on every
# start. This does NOT touch cookies/session — the LinkedIn login in chrome-data is preserved.
# KEPT SESSIONS (2026-12-25, agent/flows/session_keep.py): the worker names another folder when the browser goes out in
# another country than the one this profile was made in, and the clock of the place he is in. Empty/absent = as before.
PROFILE_DIR="$HOME/chrome-data"
N=$(head -c 40 /agent/out/route/chrome_profile 2>/dev/null | tr -dc 'a-z0-9-' || true)
if [ -n "$N" ]; then PROFILE_DIR="$HOME/chrome-data/$N"; mkdir -p "$PROFILE_DIR"; echo "[chrome] profile: $N"; fi
Z=$(head -c 40 /agent/out/route/chrome_tz 2>/dev/null | tr -dc 'A-Za-z_/' || true)
if [ -n "$Z" ]; then export TZ="$Z"; echo "[chrome] clock: $Z"; fi
# one Chrome per profile: whatever a crash left running is ended before its lock is removed
for x in /proc/[0-9]*/exe; do
  case "$(readlink "$x" 2>/dev/null || true)" in */chrome) P="${x#/proc/}"; kill -9 "${P%/exe}" 2>/dev/null || true;; esac
done
rm -f "$PROFILE_DIR/SingletonLock" "$PROFILE_DIR/SingletonSocket" "$PROFILE_DIR/SingletonCookie" 2>/dev/null || true
echo "[chrome] cleared any stale profile singleton lock"

echo "[wait-for-x] Checking X server on $DISPLAY ..."
for i in {1..40}; do
  if xdpyinfo -display "$DISPLAY" >/dev/null 2>&1; then
    echo "[wait-for-x] X is ready after $i s."
    break
  fi
  echo "[wait-for-x] ($i) not ready yet; sleeping 1s..."
  sleep 1
done
sleep 3

# THE ROUTE SWITCH (2026-12-13): 'my home IP for every site' on Job Scout = the worker writes the
# Tailscale proxy here and restarts Chrome; every tab, his own in noVNC included, then leaves through
# his PC. Empty/absent = direct. CDP and loopback never go through it.
PROXY_ARGS=()
PF=/agent/out/route/chrome_proxy
if [ -s "$PF" ]; then
  PX=$(head -c 200 "$PF" | tr -d '\r\n ')
  case "$PX" in
    http://*|socks5://*) PROXY_ARGS=(--proxy-server="$PX" "--proxy-bypass-list=<-loopback>")
                         echo "[chrome] every page leaves through $PX (route: home)";;
    *) echo "[chrome] ignored an unexpected proxy value in $PF";;
  esac
fi

exec /usr/bin/google-chrome-stable \
  "${PROXY_ARGS[@]}" \
  --no-sandbox \
  --disable-gpu \
  --disable-dev-shm-usage \
  --disable-software-rasterizer \
  --disable-features=VizDisplayCompositor,AutofillServerCommunication,AutofillEnableAccountWalletStorage \
  --disable-autofill-keyboard-accessory-view \
  --disable-save-password-bubble \
  --no-first-run \
  --start-maximized \
  --user-data-dir="$PROFILE_DIR" \
  --remote-debugging-address=0.0.0.0 \
  --remote-debugging-port=9222 \
  about:blank
