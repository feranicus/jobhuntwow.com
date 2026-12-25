#!/usr/bin/env python3
"""release_log.py - every `python ship.py` run is SAVED to a file and SENT to him.

    release-logs/ship-YYYYMMDD-HHMMSS.log     (gitignored, newest KEEP kept)
    -> emailed as an attachment to feranicus@s4biz.io (Gmail API, the same service account the site uses)
    -> sent to Telegram as a document (the same bot + chat the alerts use)

Why (2026-12-20, his words): "I need to go to cmd and like an idiot scroll and copy all of this and
paste it here". A release log that only exists in a console scrollback is a log nobody can attach.

How: ship.py re-runs ITSELF as a child (SHIP_LOG_CHILD=1) with stdout+stderr on a pipe, and this
parent copies every byte to the console AND the file. A child, not a sys.stdout swap, because the
docker builds, the gate and git are SUBPROCESSES that write to the inherited handle - an in-process
tee would miss exactly the lines that explain a failure. The parent stays tiny, so even a crash's
traceback lands in the file. stdin is inherited, so keyprompt's getpass still works.

Credentials come from sync_secrets.collect() - the ONE home of the runtime env - and are never
printed. Delivery never raises and never changes ship.py's exit code. Off in CI and under
SHIP_GATES_OFFLINE=1 (no network, no console); SHIP_LOG=0 turns it off by hand.
"""
from __future__ import annotations

import base64
import codecs
import glob
import gzip
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import uuid

HERE = os.path.abspath(os.path.dirname(__file__))
LOG_DIR = os.path.join(HERE, "release-logs")
KEEP = int(os.environ.get("SHIP_LOG_KEEP", "60"))
TO = os.environ.get("SHIP_LOG_EMAIL", "feranicus@s4biz.io")
CHILD = "SHIP_LOG_CHILD"
MAIL_RAW_MAX = 3_500_000          # Gmail's simple /send takes ~5 MB raw; gzip well before that
TG_MAX = 49_000_000               # Telegram bots: 50 MB per document


def enabled(env=None) -> bool:
    env = os.environ if env is None else env
    if env.get(CHILD) == "1":
        return False                                   # we ARE the child
    if env.get("SHIP_GATES_OFFLINE") == "1" or env.get("CI"):
        return False                                   # the CI gate: no network, nobody to send to
    return env.get("SHIP_LOG", "1") != "0"


def wants_send(argv) -> bool:
    return "--test" not in list(argv)                  # a test-only run is saved, not mailed


def new_path(now=None) -> str:
    return os.path.join(LOG_DIR, "ship-%s.log" % time.strftime("%Y%m%d-%H%M%S", time.localtime(now)))


def tee(cmd, path, out=None, env=None, header=b"", quiet=False) -> int:
    """Run cmd; every byte of its stdout+stderr goes to the console AND to path. Returns its rc.
    Reads CHUNKS, not lines, so a prompt with no newline (getpass, input) still shows at once."""
    out = out or sys.stdout
    if quiet:
        out = open(os.devnull, "w", encoding="utf-8")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    dec = codecs.getincrementaldecoder("utf-8")(errors="replace")
    with open(path, "wb") as f:
        f.write(header)
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
        fd = p.stdout.fileno()
        while True:
            try:
                b = os.read(fd, 8192)
            except KeyboardInterrupt:
                continue                               # the child got Ctrl+C too; keep its last words
            except OSError:
                break
            if not b:
                break
            f.write(b)
            f.flush()
            s = dec.decode(b).replace("\r\n", "\n")
            if s:
                try:
                    out.write(s)
                    out.flush()
                except Exception:
                    pass                               # a console hiccup never loses the file
        while True:
            try:
                rc = p.wait()
                break
            except KeyboardInterrupt:
                continue
        f.write(("\n=== exit code %d at %s ===\n" % (rc, time.strftime("%Y-%m-%d %H:%M:%S"))).encode())
    return rc


def verdict(text: str, rc: int) -> str:
    """The line he reads first: the LAST [OK]/[X] line ship.py printed, else the exit code."""
    for line in reversed(text.splitlines()):
        s = line.strip()
        if s.startswith("[OK]") or s.startswith("[X]"):
            return s[:300]
    return ("finished, exit code %d" % rc) if rc == 0 else ("FAILED, exit code %d (no verdict line - see the log)" % rc)


def prune(keep=None, d=None) -> int:
    d, keep = d or LOG_DIR, KEEP if keep is None else keep
    files = sorted(glob.glob(os.path.join(d, "ship-*.log")))
    old = files[:-keep] if keep > 0 else files
    for p in old:
        try:
            os.remove(p)
        except OSError:
            pass
    return len(old)


def creds() -> dict:
    sys.path.insert(0, HERE)
    import sync_secrets
    merged, _ = sync_secrets.collect()
    return {k: merged.get(k, "") for k in ("BOT_TOKEN", "ALERT_TG_CHAT", "GMAIL_SENDER", "GMAIL_SA_B64")}


def _multipart(fields: dict, fname: str, data: bytes):
    bnd = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (bnd, k, v)).encode())
    parts.append(('--%s\r\nContent-Disposition: form-data; name="document"; filename="%s"\r\n'
                  'Content-Type: text/plain\r\n\r\n' % (bnd, fname)).encode() + data + b"\r\n")
    parts.append(("--%s--\r\n" % bnd).encode())
    return b"".join(parts), "multipart/form-data; boundary=%s" % bnd


def _post(url, body, ctype, headers=None, timeout=60):
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers=dict({"Content-Type": ctype}, **(headers or {})))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()


def send_telegram(path, caption, token, chat, post=None) -> tuple:
    if not (token and chat):
        return False, "no BOT_TOKEN / ALERT_TG_CHAT in your local .env files"
    data = open(path, "rb").read()
    if len(data) > TG_MAX:
        return False, "log is %d MB, over Telegram's 50 MB" % (len(data) // 1_000_000)
    chat = str(chat).split(",")[0].strip()
    body, ctype = _multipart({"chat_id": chat, "caption": caption[:1000]}, os.path.basename(path), data)
    try:
        st, raw = (post or _post)("https://api.telegram.org/bot%s/sendDocument" % token, body, ctype)
        ok = st == 200 and json.loads(raw or b"{}").get("ok") is True
        return ok, "sent" if ok else "HTTP %s" % st
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, str(e).replace(token, "***")[:160])


def _gmail_token(sender, sa_b64):
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request as GRequest
    info = json.loads(base64.b64decode(sa_b64))
    c = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/gmail.send"], subject=sender)
    c.refresh(GRequest())
    return c.token


def build_mail(path, subject, body, sender, to) -> bytes:
    from email.message import EmailMessage
    data = open(path, "rb").read()
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = subject[:200], sender, to
    m.set_content(body)
    name = os.path.basename(path)
    if len(data) > MAIL_RAW_MAX:
        m.add_attachment(gzip.compress(data), maintype="application", subtype="gzip", filename=name + ".gz")
    else:
        m.add_attachment(data, maintype="text", subtype="plain", filename=name)
    return m.as_bytes()


def send_email(path, subject, body, sender, sa_b64, to=TO, post=None, token_fn=None) -> tuple:
    if not (sender and sa_b64):
        return False, "no GMAIL_SENDER / GMAIL_SA_B64 in your local .env files"
    try:
        tok = (token_fn or _gmail_token)(sender, sa_b64)
        raw = base64.urlsafe_b64encode(build_mail(path, subject, body, sender, to)).decode()
        st, _ = (post or _post)("https://gmail.googleapis.com/gmail/v1/users/%s/messages/send" % sender,
                                json.dumps({"raw": raw}).encode(), "application/json",
                                {"Authorization": "Bearer " + tok})
        return st in (200, 202), "sent" if st in (200, 202) else "HTTP %s" % st
    except ImportError as e:
        return False, "google-auth is not installed for this Python (%s)" % e.name
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, str(e)[:160])


def deliver(path, rc, argv, say=print, c=None, tg=None, mail=None) -> dict:
    """Never raises. Returns {'telegram': (ok, why), 'email': (ok, why)}."""
    res = {}
    try:
        text = open(path, "rb").read().decode("utf-8", "replace")
        v = verdict(text, rc)
        stamp = os.path.basename(path)[5:-4]
        state = "OK" if rc == 0 else "FAILED rc=%d" % rc
        subject = "jobhw.org release %s - %s" % (stamp, state)
        tail = "\n".join(text.splitlines()[-40:])
        body = ("python ship.py %s\n\n%s\n\nThe whole log is attached (%s, %d KB).\n\nLast 40 lines:\n\n%s\n"
                % (" ".join(argv), v, os.path.basename(path), len(text.encode()) // 1024, tail))
        c = c if c is not None else creds()
        res["email"] = (mail or send_email)(path, subject, body, c.get("GMAIL_SENDER"), c.get("GMAIL_SA_B64"))
        res["telegram"] = (tg or send_telegram)(path, "%s\n%s" % (subject, v), c.get("BOT_TOKEN"), c.get("ALERT_TG_CHAT"))
    except Exception as e:
        res.setdefault("email", (False, "%s: %s" % (type(e).__name__, str(e)[:120])))
        res.setdefault("telegram", (False, "not attempted"))
    say("  emailed to %s: %s" % (TO, "OK" if res["email"][0] else "NOT SENT - " + res["email"][1]))
    say("  Telegram document: %s" % ("OK" if res["telegram"][0] else "NOT SENT - " + res["telegram"][1]))
    return res


# ON GITHUB THE LOG IS PUBLIC (24 Dec 2026, copied from herkos.net's shiplog.py). These two steps print their verdict there;
# the whole console goes to the server, which keeps it and sends it to him.
RUNNER_VERBS = ("--promote", "--aftercare")
_PUBLIC = re.compile(r"^\s*(LIVE: |\[X\] |the previous version runs again|pages: |safe point: |DONE)")
_ADDRESS = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b|[\w.+-]+@[\w.-]+")
_SECRET = re.compile(r"\b\d{8,10}:AA[\w-]{30,}|\bgh[pousr]_\w{30,}|\bghs_\w+|\bsk-[\w-]{20,}|\bdop_v1_[a-f0-9]{40,}")


def public_lines(text) -> list:
    res = [_ADDRESS.sub("***", _SECRET.sub("***", ln.rstrip()))[:200] for ln in text.splitlines() if _PUBLIC.match(ln)]
    n = sum(1 for ln in text.splitlines() if "[!] TO REPAIR:" in ln)
    if n:                                              # GitHub shows it on the run, shipflow.follow() on his PC
        res.append("::warning title=aftercare::The site is up. %d thing(s) to repair, named in the owner's mail" % n)
    return res


def to_server(path, rc, what, runner=subprocess.run) -> bool:
    """One ssh session: the server keeps the file and jhw-web sends it."""
    import deploy_direct as dd
    name = os.path.basename(path)
    cmd = ("mkdir -p {d} && chmod 700 {d} && cat > {d}/{n} && ls -t {d}/ship-*.log | tail -n +61 | xargs -r rm -f; "
           "docker exec -i jhw-web python -m app.ship_log --name {n} --rc {rc} --what {w} < {d}/{n}").format(
               d=dd.APP + "/release-logs", n=name, rc=int(rc), w=what)
    try:
        with open(path, "rb") as fh:
            r = runner(dd.SSH + [dd.TGT, cmd], input=fh.read(), capture_output=True, timeout=180)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def on_runner(argv, env=None) -> str:
    env = os.environ if env is None else env
    if env.get(CHILD) == "1" or env.get("GITHUB_ACTIONS") != "true" or env.get("SHIP_GATES_OFFLINE") == "1":
        return ""
    return next((v.strip("-") for v in RUNNER_VERBS if v in argv), "")


def wrap(main, argv, script) -> int:
    """ship.py's entry point. Runs main() directly when logging is off; otherwise re-runs ship.py
    as a child, saves everything, sends it, and returns the CHILD's exit code."""
    verb = on_runner(argv)
    if verb:
        path = new_path().replace(".log", "-%s.log" % verb)
        rc = tee([sys.executable, script] + list(argv), path, quiet=True,
                 env=dict(os.environ, **{CHILD: "1", "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}))
        with open(path, encoding="utf-8", errors="replace") as fh:
            for ln in public_lines(fh.read()):
                print(ln, flush=True)
        print("  the whole log: %s to the owner" % ("sent" if to_server(path, rc, verb) else "NOT sent"), flush=True)
        return rc
    if not enabled():
        return main()
    path = new_path()
    env = dict(os.environ, **{CHILD: "1", "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"})
    header = ("JobHuntWOW ship log\ncommand : python ship.py %s\nstarted : %s\nhost    : %s\n%s\n"
              % (" ".join(argv), time.strftime("%Y-%m-%d %H:%M:%S %z"),
                 os.environ.get("COMPUTERNAME") or os.environ.get("HOSTNAME") or "?", "=" * 78)).encode()
    rc = tee([sys.executable, script] + list(argv), path, env=env, header=header)
    print("\n" + "-" * 78)
    print("  release log saved: %s" % path)
    if wants_send(argv):
        deliver(path, rc, argv)
    prune()
    return rc


# ---------------------------------------------------------------------------- selftest
def selftest() -> int:
    import tempfile
    fails = []

    def ck(c, m, d=""):
        print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:160]) if d else ""))
        if not c:
            fails.append(m)

    ck(not enabled({CHILD: "1"}), "the child never wraps itself again")
    ck(not enabled({"SHIP_GATES_OFFLINE": "1"}) and not enabled({"CI": "true"}), "off in CI / the offline gate")
    ck(not enabled({"SHIP_LOG": "0"}) and enabled({}), "on by default on his PC, off with SHIP_LOG=0")
    ck(on_runner(["--promote", "x"], {"GITHUB_ACTIONS": "true"}) == "promote" and not on_runner(["--test"], {"GITHUB_ACTIONS": "true"})
       and not on_runner(["--promote"], {}) and not on_runner(["--promote"], {"GITHUB_ACTIONS": "true", CHILD: "1"}),
       "on a runner the two public steps are quiet, everywhere else nothing changes")
    pub = public_lines("  LIVE: abc\n  settings: DB at 10.1.2.3\n  [X] mail a@b.co failed at 10.1.2.3\n  [!] TO REPAIR: Grafana\n")
    ck(pub[:2] == ["  LIVE: abc", "  [X] mail *** failed at ***"] and len(pub) == 3 and "Grafana" not in "".join(pub),
       "a public log gets the verdict, no address and no name of what is inside", pub)
    sent = {}
    ck(not wants_send(["--test"]) and wants_send(["--autopilot", "--override-panel"]), "a --test run is saved, not sent")
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "ship-20261220-091500.log")

        class Sink:
            buf = []

            def write(self, s):
                self.buf.append(s)

            def flush(self):
                pass

        sink = Sink()
        gc = os.path.join(d, "grandchild.py")
        open(gc, "w", encoding="utf-8").write("import sys\nsys.stderr.write('GRANDCHILD-' + 'STDERR' + chr(10))\n")
        ch = os.path.join(d, "child.py")
        open(ch, "w", encoding="utf-8").write(
            "import subprocess, sys\nprint('parent line \\u2713', flush=True)\n"
            "rc = subprocess.run([sys.executable, %r]).returncode\n"
            "print('[X] VERIFY FAILED - demo', flush=True)\nsys.exit(3 if rc == 0 else 9)\n" % gc)
        rc = tee([sys.executable, ch], p, out=sink, header=b"HDR\n",
                 env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        raw = open(p, "rb").read().decode("utf-8")
        ck(rc == 3, "the CHILD's exit code comes back unchanged", rc)
        ck("GRANDCHILD-STDERR" in raw and "Error" not in raw, "a GRANDCHILD's stderr (docker, git, the gate) is in the file", raw[-120:])
        ck("parent line \u2713" in raw and "parent line \u2713" in "".join(sink.buf), "console AND file both get the line, unicode intact")
        ck(raw.startswith("HDR") and "=== exit code 3" in raw, "header first, exit code last")
        ck(verdict(raw, rc) == "[X] VERIFY FAILED - demo", "the verdict is the last [OK]/[X] line", verdict(raw, rc))
        ck("FAILED, exit code 2" in verdict("noise", 2), "no verdict line -> the exit code, never a blank")
        got = {}

        def fake_post(url, body, ctype, headers=None):
            got.setdefault("urls", []).append(url)
            got.setdefault("bodies", []).append(body)
            return 200, b'{"ok": true}'

        okt, _ = send_telegram(p, "cap", "TOKEN123", "42,77", post=fake_post)
        ck(okt and got["urls"][-1].endswith("/sendDocument") and b'name="chat_id"\r\n\r\n42\r\n' in got["bodies"][-1]
           and b"GRANDCHILD-STDERR" in got["bodies"][-1], "Telegram gets the WHOLE file as a document, first chat id")
        oke, _ = send_email(p, "subj", "body", "me@x", "Zg==", post=fake_post, token_fn=lambda s, b: "tok")
        mail = base64.urlsafe_b64decode(json.loads(got["bodies"][-1])["raw"])
        ck(oke and b"ship-20261220-091500.log" in mail and b"To: feranicus@s4biz.io" in mail,
           "the email carries the log as an attachment, to him")
        ck(not send_telegram(p, "c", "", "", post=fake_post)[0] and not send_email(p, "s", "b", "", "", post=fake_post)[0],
           "missing credentials = NOT SENT with the reason, never a crash")

        def boom(*a, **k):
            raise OSError("network down TOKEN123")
        bad = send_telegram(p, "c", "TOKEN123", "1", post=boom)
        ck(not bad[0] and "TOKEN123" not in bad[1], "a failure never prints the bot token", bad[1])
        lines = []
        r = deliver(p, rc, ["--autopilot"], say=lines.append, c={},
                    tg=lambda *a: (False, "x"), mail=lambda *a: (_ for _ in ()).throw(RuntimeError("y")))
        ck(r["email"][0] is False and len(lines) == 2, "deliver() never raises and always reports both channels", lines)
        okq = to_server(p, 1, "promote", runner=lambda c, **k: sent.update(cmd=c[-1], n=len(k["input"])) or subprocess.CompletedProcess(c, 0))
        ck(okq and "app.ship_log" in sent["cmd"] and "--rc 1" in sent["cmd"] and sent["n"] == os.path.getsize(p),
           "the runner's whole log goes to the server, which keeps and sends it", sent["cmd"][:120])
        quiet = Sink()
        quiet.buf = []
        tee([sys.executable, ch], p, out=quiet, quiet=True)
        ck(not quiet.buf and b"GRANDCHILD" in open(p, "rb").read(), "quiet: nothing on the console, everything in the file")
        big = os.path.join(d, "ship-big.log")
        open(big, "wb").write(os.urandom(10) + b"x" * (MAIL_RAW_MAX + 10))
        ck(b"application/gzip" in build_mail(big, "s", "b", "a@b", "t@u"), "a log over the mail limit is gzipped, not dropped")
        for i in range(5):
            open(os.path.join(d, "ship-2026010%d-000000.log" % i), "w").close()
        ck(prune(keep=3, d=d) == 4 and len(glob.glob(os.path.join(d, "ship-*.log"))) == 3, "only the newest KEEP logs are kept")
    print("release_log selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(selftest())
