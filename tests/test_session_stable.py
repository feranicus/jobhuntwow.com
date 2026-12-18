"""A RELEASE MUST NOT LOG ANYBODY OUT (2026-12-17).

His words: "every time we ship a new version all my users are thrown out and then they need to login
again". Every login cookie is signed with SESSION_SECRET. His PC's .env never held one, so
sync_secrets.collect() minted a fresh random one on every ship and the deploy wrote it over the droplet's
.env. The key now lives on the BOX (session.env, minted once, seeded from the live .env on the first
run) and the PC never sends one. This file proves: the payload carries no session key, the box keeps
the one it has across any number of deploys, compose reads it last, and a cookie signed before a
"release" still verifies after it.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
RUN, FAILS = [0], []


def check(ok, what, detail=""):
    RUN[0] += 1
    print("  %s    %s%s" % ("ok  " if ok else "FAIL", what, ("   " + str(detail)[:160]) if detail != "" else ""))
    if not ok:
        FAILS.append(what)


import deploy_direct as dd  # noqa: E402

print("[1] the PC never sends a session key")
os.environ.pop("JHW_ENV_KEEP", None)
os.environ.setdefault("SHIP_GATES_OFFLINE", "1")
_gha = os.environ.pop("GITHUB_ACTIONS", None)      # the CI runner has no .env; runtime_env refuses there by design
try:
    body = dd.runtime_env()
finally:
    if _gha is not None:
        os.environ["GITHUB_ACTIONS"] = _gha
check("SESSION_SECRET" not in body, "the runtime .env the deploy writes carries NO SESSION_SECRET (it would be a fresh random one)")
script = dd.full_script("QQ==", body, with_caddy=False)
i_seed = script.find("test -s %s" % dd.SESSION_ENV)
i_env = script.find("cat > .env")
check(0 <= i_seed < i_env, "the box's key is seeded BEFORE .env is rewritten (it reads the secret the live site signs with)",
      (i_seed, i_env))
keep = dd.full_script("QQ==", None, with_caddy=False)
check("test -s %s" % dd.SESSION_ENV in keep, "...on the JHW_ENV_KEEP (CI) path too")

print("\n[2] compose reads session.env LAST, so it wins over an old .env's value")
import yaml  # noqa: E402
ef = yaml.safe_load(open(os.path.join(ROOT, "docker-compose.web.yml"), encoding="utf-8"))["services"]["jhw-web"]["env_file"]
names = [e if isinstance(e, str) else e.get("path") for e in ef]
check(names and names[-1] == dd.SESSION_ENV, "session.env is the last env_file of jhw-web", names)

print("\n[3] RUN the box's lines: first deploy keeps the live key, every later deploy keeps it again")
if os.name != "nt" and shutil.which("bash"):
    sh = "set -e\n" + "\n".join(dd.session_key_lines()) + "\n"
    d = tempfile.mkdtemp()

    def deploy(env_text):
        if env_text is not None:
            with open(os.path.join(d, ".env"), "wb") as f:
                f.write(env_text.encode())
        r = subprocess.run(["bash", "-c", sh], cwd=d, capture_output=True, text=True)
        val = ""
        p = os.path.join(d, dd.SESSION_ENV)
        if os.path.exists(p):
            m = re.search(r"^SESSION_SECRET=(.*)$", open(p).read(), re.M)
            val = m.group(1) if m else ""
        return r.returncode, val, r.stdout

    rc, v1, out = deploy("DO_INFERENCE_KEY=x\nSESSION_SECRET=live-secret-abc=\n")
    check(rc == 0 and v1 == "live-secret-abc=", "the FIRST run copies the secret the live .env holds - nobody is logged out by this release", (rc, v1, out.strip()))
    rc, v2, _ = deploy("DO_INFERENCE_KEY=x\n")            # what every new ship now writes
    check(rc == 0 and v2 == v1, "the next release (no SESSION_SECRET in .env) keeps the same key", v2)
    rc, v3, _ = deploy("SESSION_SECRET=a-new-minted-one\n")  # an old PC that still sends one
    check(v3 == v1, "even a .env with ANOTHER value does not replace it", v3)
    e = tempfile.mkdtemp()
    d_old, d = d, e
    rc, v4, out = deploy(None)
    check(rc == 0 and len(v4) >= 32, "a brand-new box with no .env mints one (long, random)", (rc, len(v4)))
    os.remove(os.path.join(d, dd.SESSION_ENV))
    open(os.path.join(d, dd.SESSION_ENV), "w").close()
    os.remove(os.path.join(d, dd.SESSION_ENV))
    with open(os.path.join(d, dd.SESSION_ENV), "w") as f:
        f.write("SESSION_SECRET=\n")
    r = subprocess.run(["bash", "-c", "\n".join(dd.session_key_lines()[-1:])], cwd=d, capture_output=True, text=True)
    check(r.returncode != 0 and "NO_SESSION_KEY" in r.stdout, "an EMPTY key stops the deploy, out loud", r.stdout.strip())
else:
    print("  SKIP the bash run of the session-key lines (no POSIX bash here); the CI gate runs it")

print("\n[4] the property itself: a cookie signed before a release verifies after it")
code = ("import os,sys; sys.path.insert(0,%r); from app import auth; "
        "t=sys.argv[1]; print(auth.read_session(t) if t else auth.make_session('jane@example.org'))"
        % os.path.join(ROOT, "backend"))
env = dict(os.environ, SESSION_SECRET="same-key-on-the-box", DATA_DIR=tempfile.mkdtemp())
_r = subprocess.run([sys.executable, "-c", code, ""], env=env, capture_output=True, text=True)
tok = (_r.stdout.strip().splitlines() or [""])[-1]
check(bool(tok), "fixture: a cookie was signed", _r.stderr.strip()[-200:])
after = (subprocess.run([sys.executable, "-c", code, tok], env=env, capture_output=True, text=True).stdout.strip().splitlines() or [""])[-1]
check(after == "jane@example.org", "a NEW process (the recreated container) with the SAME key accepts yesterday's cookie", after)
env2 = dict(env, SESSION_SECRET="a-fresh-random-key")
gone = (subprocess.run([sys.executable, "-c", code, tok], env=env2, capture_output=True, text=True).stdout.strip().splitlines() or [""])[-1]
check(gone == "None", "NEGATIVE: with a NEW key (the old deploy) the same cookie is refused - which is what logged everyone out", gone)

print("-" * 78)
print("%d checks run, %d failed" % (RUN[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
