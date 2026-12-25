"""ship_log.py - the log of a release step that ran on GitHub, sent to the owner as a file (email + Telegram).

A GitHub log of this repository can be read by everybody, so `ship.py --promote / --aftercare` print only their verdict
there and pipe the whole console into this module over ssh:   docker exec -i jhw-web python -m app.ship_log --name F --rc N
It runs in jhw-web because the mail account and the bot live here and never on a runner. It can never fail a release.
"""
import argparse
import gzip
import re
import sys

GZIP_OVER = 3 * 1024 * 1024


def body(text, rc, what):
    bad = [ln.strip()[:220] for ln in text.splitlines() if re.match(r"\s*\[(X|!)\]", ln)][:25]
    return "jobhw.org, %s on GitHub: %s\n\n%s\n\nThe whole console is attached." % (
        what, "OK" if rc == 0 else "FAILED (exit %d)" % rc, "\n".join(bad) or "Nothing flagged.")


def main(argv=None, data=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--rc", type=int, default=0)
    ap.add_argument("--what", default="release")
    a = ap.parse_args(argv)
    data = sys.stdin.buffer.read() if data is None else data
    if not data:
        print("ship_log: nothing on stdin, nothing sent")
        return 1
    name = re.sub(r"[^\w.\-]", "_", a.name)[:120]
    text = body(data.decode("utf-8", "replace"), a.rc, re.sub(r"[^\w.\- ]", "_", a.what)[:40])
    if len(data) > GZIP_OVER:
        name, data = name + ".gz", gzip.compress(data)
    from . import notify
    tg = notify.telegram_document(name, data, text[:1000])
    ml = notify.email("[jobhw.org] " + text.split("\n", 1)[0], text, attachments=[(name, data, "application", "octet-stream")])
    print("ship_log: telegram=%s email=%s" % (bool(tg), bool(ml)))
    return 0 if tg or ml else 1


if __name__ == "__main__":
    sys.exit(main())
