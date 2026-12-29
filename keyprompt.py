"""Keys he gives ONCE, asked by `python ship.py` (2026-12-12, his words: "Give me during the deployment of
our ship.py a possibility to enter it").

ONE HOME for "ask for a key, prove it, store it":
  * asked only when the key is ABSENT from its .env file, only on an interactive console (CI and
    `--test` never prompt), typed with getpass (never echoed, never in the shell history);
  * PROVED BEFORE IT IS WRITTEN (the sibling's rule: a credential nobody can read back must be proven):
    Jev gets one tiny real call - 200 = saved; 401 = refused and NOT saved; a tier refusal or no network
    = saved with the reason said out loud (UNKNOWN is not a pass, and it is not a reason to lose his key);
    a Tailscale auth key is checked for its SHAPE only - using it would register a device;
  * written to the gitignored .env (root for Jev - the website reads it; agent/.env for Tailscale - the
    twin reads it), atomically, never printed. Enter = skip: it asks again next ship.

`python keyprompt.py --selftest` runs the offline checks (wired into ship.py's test list).
"""
from __future__ import annotations

import getpass
import json
import os
import re
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_ENV = os.path.join(HERE, ".env")
AGENT_ENV = os.path.join(HERE, "agent", ".env")
JEV_URL = "https://inference.do-ai.run/v1/systemone"
JEV_MODEL = "typesafe-jev-1.13.0"


def has(path: str, name: str) -> bool:
    try:
        with open(path, encoding="utf-8") as fh:
            return any(re.match(r"\s*%s\s*=\s*\S" % re.escape(name), ln) for ln in fh)
    except OSError:
        return False


def store(path: str, name: str, value: str) -> None:
    """Replace or append NAME=value, atomically. The value is never printed."""
    if "\n" in value or "\r" in value:
        raise ValueError("a key cannot contain a newline")
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        lines = []
    lines = [ln for ln in lines if not re.match(r"\s*%s\s*=" % re.escape(name), ln)]
    lines.append("%s=%s" % (name, value))
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def prove_jev(key: str, post=None) -> tuple:
    """('ok'|'refused'|'unknown', why). One tiny call (~400 input tokens, output free)."""
    body = {"model": JEV_MODEL, "state": "A senior IT project manager role.",
            "questions": {"ping": {"type": "noul", "instructions": "This text mentions a job"}}}

    def _post():
        req = urllib.request.Request(JEV_URL, data=json.dumps(body).encode(), method="POST",
                                     headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read(2000).decode("utf-8", "replace")
    try:
        status, text = (post or _post)()
    except urllib.error.HTTPError as e:
        try:
            text = e.read(300).decode("utf-8", "replace")
        except Exception:
            text = ""
        if e.code == 401:
            return "refused", "DigitalOcean rejected this key (401) - check you copied the whole model access key"
        if "tier" in text.lower():
            return "unknown", "the key is valid but your account tier does not include Jev yet: %s" % text[:160]
        return "unknown", "HTTP %d: %s" % (e.code, text[:160])
    except Exception as e:
        return "unknown", "could not reach DigitalOcean (%s) - saved anyway, the first real call will tell" % type(e).__name__
    if status == 200 and '"answers"' in text:
        return "ok", "Jev answered"
    return "unknown", "HTTP %s without answers: %s" % (status, text[:160])


TS_SHAPE = re.compile(r"^tskey-auth-[A-Za-z0-9]+-[A-Za-z0-9]{10,}$")


def interactive() -> bool:
    return sys.stdin.isatty() and not os.getenv("CI") and os.getenv("SHIP_NO_PROMPT", "0") != "1"


def ask_all(autopilot: bool, ask=None, prove=None, say=print) -> list:
    """Ask for every absent key this ship needs. Returns [(name, outcome)]. Never raises."""
    ask = ask or (lambda prompt: getpass.getpass(prompt))
    prove = prove or prove_jev
    done = []
    if not has(ROOT_ENV, "JEV_API_KEY"):
        say("\n  JEV (the fast scorer, DigitalOcean): paste your Jev model access key, or press Enter to skip.")
        k = (ask("  Jev key (hidden): ") or "").strip()
        if k:
            verdict, why = prove(k)
            if verdict == "refused":
                say("  [X] NOT saved: %s" % why)
                done.append(("JEV_API_KEY", "refused"))
            else:
                store(ROOT_ENV, "JEV_API_KEY", k)
                say("  [%s] Jev key saved to .env (gitignored) - %s" % ("ok" if verdict == "ok" else "!", why))
                done.append(("JEV_API_KEY", verdict))
        else:
            say("  skipped - Jev stays off; the next ship asks again")
    # "CONNECT MY EMAIL" (29 Dec 2026): asked while a client id waits without its secret, so nobody is asked at every ship. docs/EMAIL_CONNECT.md says where both come from
    for pre, who in (("GOOGLE_OAUTH", "Google"), ("MS_OAUTH", "Microsoft")):
        if has(ROOT_ENV, pre + "_CLIENT_ID") and not has(ROOT_ENV, pre + "_CLIENT_SECRET"):
            say("\n  CONNECT MY EMAIL, %s: paste the client SECRET that belongs to the client id in .env, or press Enter to skip." % who)
            k = (ask("  %s client secret (hidden): " % who) or "").strip()
            if k and re.fullmatch(r"[\w.~+/=-]{16,200}", k):
                store(ROOT_ENV, pre + "_CLIENT_SECRET", k)
                say("  [ok] saved to .env (gitignored). The button \"Connect\" works after this release")
                done.append((pre + "_CLIENT_SECRET", "ok"))
            else:
                say("  [X] NOT saved: that does not look like a client secret" if k else "  skipped - the next ship asks again")
                done += [(pre + "_CLIENT_SECRET", "refused")] if k else []
    if autopilot and not has(AGENT_ENV, "TS_AUTHKEY"):
        say("\n  HOME BRIDGE (Tailscale): paste the auth key for the twin (tskey-auth-...), or press Enter to skip.")
        k = (ask("  Tailscale auth key (hidden): ") or "").strip()
        if k and not TS_SHAPE.match(k):
            say("  [X] NOT saved: that does not look like a Tailscale auth key (tskey-auth-<id>-<secret>)")
            done.append(("TS_AUTHKEY", "refused"))
        elif k:
            store(AGENT_ENV, "TS_AUTHKEY", k)
            say("  [ok] Tailscale key saved to agent/.env (gitignored) - the twin joins your tailnet on this deploy")
            if not has(AGENT_ENV, "JHW_EXIT_NODE"):
                say("  [!] JHW_EXIT_NODE is not set in agent/.env - traffic would NOT leave through your PC")
            done.append(("TS_AUTHKEY", "ok"))
        else:
            say("  skipped - the home bridge stays off; the next ship asks again")
    return done


def selftest() -> int:
    import tempfile
    fails = []
    global ROOT_ENV, AGENT_ENV
    save = ROOT_ENV, AGENT_ENV
    d = tempfile.mkdtemp()
    ROOT_ENV, AGENT_ENV = os.path.join(d, "root.env"), os.path.join(d, "agent.env")
    try:
        with open(ROOT_ENV, "w") as fh:
            fh.write("DO_INFERENCE_KEY=abc\nJEV_API_KEY=\n")
        with open(AGENT_ENV, "w") as fh:
            fh.write("JHW_EXIT_NODE=100.101.35.7\n")
        said = []
        answers = iter(["jev-secret-123", "tskey-auth-kAbC123CNTRL-abcdefghijklmnop"])
        out = ask_all(True, ask=lambda p: next(answers), prove=lambda k: ("ok", "Jev answered"), say=said.append)
        root = open(ROOT_ENV).read()
        if out != [("JEV_API_KEY", "ok"), ("TS_AUTHKEY", "ok")] or "JEV_API_KEY=jev-secret-123" not in root \
                or root.count("JEV_API_KEY") != 1 or "DO_INFERENCE_KEY=abc" not in root:
            fails.append("an EMPTY JEV_API_KEY= line counts as absent; the key replaces it, other lines kept")
        if any("jev-secret-123" in s or "abcdefghijklmnop" in s for s in said):
            fails.append("a key must never be printed")
        if ask_all(True, ask=lambda p: (_ for _ in ()).throw(AssertionError("asked")), say=said.append):
            fails.append("a key already present is never asked again")
        os.remove(ROOT_ENV)
        if ask_all(False, ask=lambda p: "bad", prove=lambda k: ("refused", "401"), say=said.append) != [("JEV_API_KEY", "refused")] \
                or has(ROOT_ENV, "JEV_API_KEY"):
            fails.append("a key DigitalOcean refused (401) is NOT saved")
        os.remove(AGENT_ENV)
        _it = iter(["", "not-a-key"])
        if ask_all(True, ask=lambda p: next(_it), say=said.append) != [("TS_AUTHKEY", "refused")] \
                or has(AGENT_ENV, "TS_AUTHKEY"):
            fails.append("a malformed Tailscale key is refused; Enter skips Jev")
        def _h403():
            import io
            raise urllib.error.HTTPError(JEV_URL, 403, "x", {}, io.BytesIO(b"this model is not available for your subscription tier"))
        if prove_jev("k", post=_h403)[0] != "unknown" or prove_jev("k", post=lambda: (200, '{"answers": {}}'))[0] != "ok":
            fails.append("a tier refusal is UNKNOWN (key kept), a 200 with answers is OK")
    finally:
        ROOT_ENV, AGENT_ENV = save
    for f in fails:
        print("  FAIL  " + f)
    print("keyprompt selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(selftest())
    raise SystemExit(0 if ask_all("--autopilot" in sys.argv) is not None else 1)
