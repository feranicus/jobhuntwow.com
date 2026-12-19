"""LOOK AT THE CABINET BEFORE SHIPPING IT - one command, local only (2026-12-19).

    python preview.py

Starts the real FastAPI backend on 127.0.0.1:8000 and Vite's React dev server on 127.0.0.1:5173
(hot reload: edit a .jsx and the page updates), signs a local preview account in for you and opens
the browser at Job Scout. Ctrl+C stops both.

LOCAL ONLY, NOTHING SHARED WITH PRODUCTION:
  * its own data directory: out/preview-data/ (gitignored) - never the droplet's users or pipeline;
  * both servers bind 127.0.0.1, never 0.0.0.0;
  * the mailer is switched OFF and AUTH_DEV_ECHO_OTP=1, so the login code is shown on the login page
    instead of being emailed (production never sets that flag; with a mailer it is never used);
  * the preview account and its password are minted here, stored in out/preview-data/PREVIEW_LOGIN.txt.
Your root .env is read only for DO_INFERENCE_* (so Hermes chat answers) - nothing else is taken from it.
What it cannot show: live boards (no Ever Jobs sidecar locally) and the autopilot worker (it lives
on the twin). The daily ATS index IS searched - it downloads from its public feed on first use."""
from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.join(ROOT, "backend")
FRONTEND = os.path.join(ROOT, "frontend")
DATA = os.path.join(ROOT, "out", "preview-data")
LOGIN_FILE = os.path.join(DATA, "PREVIEW_LOGIN.txt")
EMAIL = "preview@jobhw-preview.local"
API_PORT, UI_PORT = 8000, 5173
KEEP_FROM_ENV = ("DO_INFERENCE_BASE_URL", "DO_INFERENCE_KEY", "QWEN_MODEL")


def say(m):
    print("[preview] " + m, flush=True)


def die(m, code=1):
    print("[preview] STOP: " + m, flush=True)
    sys.exit(code)


def _dotenv(path):
    out = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                ln = ln.strip()
                if ln and not ln.startswith("#") and "=" in ln:
                    k, _, v = ln.partition("=")
                    out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def backend_env() -> dict:
    env = dict(os.environ)
    for k in list(env):          # never inherit a mailer or a production switch from this shell
        if k.startswith(("GMAIL_", "TELEGRAM_", "EVER_JOBS_")):
            env.pop(k)
    dot = _dotenv(os.path.join(ROOT, ".env"))
    env.update({k: dot[k] for k in KEEP_FROM_ENV if dot.get(k)})
    env.update({"DATA_DIR": DATA, "AUTH_DEV_ECHO_OTP": "1", "COOKIE_SECURE": "0", "ALERTS_ENABLED": "0",
                "JHW_EGRESS_LOOKUP": "0", "JHW_INTENTS": "0", "AUTOPILOT_USERS": EMAIL,
                "AUTOPILOT_DB": os.path.join(DATA, "autopilot.sqlite"),
                "JHW_TRACKER_DB": os.path.join(DATA, "tracker.sqlite"),
                "SESSION_SECRET": _session_secret(), "PYTHONIOENCODING": "utf-8"})
    return env


def _session_secret() -> str:
    p = os.path.join(DATA, "session.key")
    try:
        with open(p, encoding="utf-8") as f:
            s = f.read().strip()
        if len(s) >= 32:
            return s
    except OSError:
        pass
    s = secrets.token_urlsafe(48)
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)
    return s


def port_free(port) -> bool:
    import socket
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) != 0


def ensure_python_deps():
    r = subprocess.run([sys.executable, "-c", "import fastapi, uvicorn, httpx, pydantic"], cwd=BACKEND,
                       capture_output=True, encoding="utf-8", errors="replace")
    if r.returncode == 0:
        return
    say("installing the backend's requirements (once)")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"], cwd=BACKEND)
    if r.returncode:
        die("pip install -r backend/requirements.txt failed (exit %d)" % r.returncode)


def ensure_node_deps() -> str:
    node, npm = shutil.which("node"), shutil.which("npm")
    if not node or not npm:
        die("Node.js is not installed (need node + npm on PATH): https://nodejs.org")
    vite = os.path.join(FRONTEND, "node_modules", "vite", "bin", "vite.js")
    if not os.path.exists(vite):
        say("installing the frontend's packages (once)")
        r = subprocess.run([npm, "install", "--no-audit", "--no-fund"], cwd=FRONTEND)
        if r.returncode or not os.path.exists(vite):
            die("npm install in frontend/ failed (exit %d)" % r.returncode)
    return node, vite


def ensure_account(env) -> str:
    """The local preview account: created once, verified, its password kept in out/preview-data/."""
    pw = ""
    try:
        with open(LOGIN_FILE, encoding="utf-8") as f:
            for ln in f:
                if ln.startswith("password: "):
                    pw = ln.split(": ", 1)[1].strip()
    except OSError:
        pass
    pw = pw or ("pv-" + secrets.token_urlsafe(14))
    code = ("import sys\nfrom app import users\ne, p = sys.argv[1], sys.argv[2]\n"
            "if not users.get_user(e):\n    users.create_user(e, p)\n"
            "if not users.verify_login(e, p):\n    users.set_password(e, p)\n"
            "users.mark_verified(e)\nprint('ACCOUNT_OK' if users.verify_login(e, p) else 'ACCOUNT_BAD')\n")
    r = subprocess.run([sys.executable, "-c", code, EMAIL, pw], cwd=BACKEND, env=env, capture_output=True,
                       encoding="utf-8", errors="replace", timeout=60)
    if "ACCOUNT_OK" not in r.stdout:
        die("could not create the preview account: %s" % (r.stderr.strip().splitlines() or ["?"])[-1])
    with open(LOGIN_FILE, "w", encoding="utf-8") as f:
        f.write("LOCAL PREVIEW ONLY - this account exists in out/preview-data, never on jobhw.org\n"
                "email: %s\npassword: %s\n" % (EMAIL, pw))
    return pw


def wait_http(url, secs, proc, log):
    t0 = time.time()
    while time.time() - t0 < secs:
        if proc.poll() is not None:
            tail = open(log, encoding="utf-8", errors="replace").read().splitlines()[-15:]
            die("%s exited (code %s). Last lines of %s:\n  %s" % (url, proc.returncode, log, "\n  ".join(tail)))
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status < 500:
                    return True
        except Exception:
            time.sleep(0.7)
    die("%s did not answer within %ds - see %s" % (url, secs, log))


def main():
    os.makedirs(DATA, exist_ok=True)
    for p in (API_PORT, UI_PORT):
        if not port_free(p):
            die("port %d is already in use on 127.0.0.1 - close whatever runs there (an earlier preview?)" % p)
    ensure_python_deps()
    node, vite = ensure_node_deps()
    env = backend_env()
    pw = ensure_account(env)
    blog, ulog = os.path.join(DATA, "backend.log"), os.path.join(DATA, "vite.log")
    procs = []
    try:
        say("backend  -> http://127.0.0.1:%d  (log: %s)" % (API_PORT, os.path.relpath(blog, ROOT)))
        bf = open(blog, "w", encoding="utf-8")
        procs.append(subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                                       "--port", str(API_PORT), "--reload", "--reload-dir", "app"],
                                      cwd=BACKEND, env=env, stdout=bf, stderr=subprocess.STDOUT))
        wait_http("http://127.0.0.1:%d/api/health" % API_PORT, 90, procs[0], blog)
        say("frontend -> http://127.0.0.1:%d  (Vite dev server, hot reload; log: %s)" % (UI_PORT, os.path.relpath(ulog, ROOT)))
        uenv = dict(os.environ, JHW_API="http://127.0.0.1:%d" % API_PORT)
        uf = open(ulog, "w", encoding="utf-8")
        procs.append(subprocess.Popen([node, vite, "--host", "127.0.0.1", "--port", str(UI_PORT), "--strictPort"],
                                      cwd=FRONTEND, env=uenv, stdout=uf, stderr=subprocess.STDOUT))
        wait_http("http://127.0.0.1:%d/" % UI_PORT, 90, procs[1], ulog)
        print("\n" + "=" * 70)
        print("  PREVIEW READY:  http://127.0.0.1:%d/login" % UI_PORT)
        print("  email:     %s" % EMAIL)
        print("  password:  %s" % pw)
        print("  the 6-digit code is shown ON the login page (local preview only)")
        print("  then open Job Scout. Ctrl+C here stops both servers.")
        print("=" * 70 + "\n", flush=True)
        webbrowser.open("http://127.0.0.1:%d/login" % UI_PORT)
        while all(p.poll() is None for p in procs):
            time.sleep(1)
        dead = [p for p in procs if p.poll() is not None]
        die("a server stopped (exit %s) - see %s" % (dead[0].returncode, os.path.relpath(DATA, ROOT)))
    except KeyboardInterrupt:
        say("stopping")
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    main()
