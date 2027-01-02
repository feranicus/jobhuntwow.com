"""MAIL HEALTH (1 Jan 2027, "is feranicus@s4biz.io classified as spam?"). The returned mails are the real forms of that week with invented names; DNS, sending and messages are injected."""
import base64
import json
import os
import struct
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP, ME, BOX = tempfile.mkdtemp(), "owner@example.org", "owner@s4biz.io"
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, EVENTS_LOG=os.path.join(TMP, "e.jsonl"), JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), AUTOPILOT_DB=os.path.join(TMP, "a.sqlite"), AUTOPILOT_USERS=ME, GMAIL_SENDER=BOX, JHW_TEST="1", ALERT_DELIVERY="0")
sys.path[:0] = [os.path.join(ROOT, "backend")]
from app import autopilot as ap, mailapply as MA, mailcare as MC  # noqa: E402
FAILS, TOLD = [], []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:700]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


MC._tell = TOLD.append
ap._log = lambda **k: None
NOW = time.time()
LETTER = "\nDear Hiring Manager,\nI built spam filters, a blocklist and reputation systems, unsolicited or not."
back = lambda body, i="m1", who="MAILER-DAEMON@relay.test": {"id": i, "ts": NOW, "box": BOX, "from": who, "subject": "Undeliverable", "snippet": "", "body": body + LETTER}  # noqa: E731

print("[1] why it came back")
for body, kind, addr in (
        ("I was unable to deliver your message to the following addresses:\nlior@firm.test\nReason: 550 5.4.1 Recipient address rejected: Access denied. For more information see https://aka.ms/EXOSmtpErrors", "nobody", "lior@firm.test"),
        ("<jobs@firm.test>\n (reason: 550-5.1.1 The email account that you tried to reach does not exist. Please try)", "nobody", "jobs@firm.test"),
        ("Your message to info@firm.test couldn't be delivered. The group info only accepts messages from people in its organization or on its allowed senders list", "closed", "info@firm.test"),
        ("jobs@firm.test\nRemote server returned '550 5.7.520 Access denied, Your organization does not allow external forwarding.'", "closed", "jobs@firm.test"),
        ("info@firm.test The recipient's mailbox is full and can't accept messages now.", "full", "info@firm.test"),
        ("eva@firm.test Your message wasn't delivered. Despite repeated attempts to deliver your message, a connection to the remote server couldn't be made", "dead", "eva@firm.test"),
        ("hr@firm.test\n550 5.7.1 Service unavailable, Client host blocked using Spamhaus", "spam", "hr@firm.test"),
        ("hr@firm.test\n554 5.7.1 Message rejected as spam by Content Filtering", "spam", "hr@firm.test"),
        ("\u05d4\u05de\u05e1\u05d9\u05e8\u05d4 \u05e0\u05db\u05e9\u05dc\u05d4: jobs@firm.test \u05db\u05ea\u05d5\u05d1\u05ea \u05dc\u05d0 \u05e0\u05de\u05e6\u05d0\u05d4", "nobody", "jobs@firm.test")):
    r = MC.read_back(back(body))
    ck(r and r["kind"] == kind and r["addr"] == addr, "%s: %s" % (kind, body[:60].replace("\n", " ")), r)
ck(MC.read_back(back("x@firm.test 550 5.1.1", who="hr@firm.test")) is None, "an ordinary mail is no returned mail")

first = {"id": "x", "ts": NOW, "from": "MAILER-DAEMON@relay.test", "subject": "Returned mail", "snippet": "The original message was received ... permanent fatal errors ----- &lt;jobs@firm.test&gt; (reason:", "body": "Dear Hiring Manager, I moved 450 users and fought spam.\n<jobs@firm.test> (reason: 550-5.1.1 The email account that you tried to reach does not exist)"}
r = MC.read_back(first)
ck(r["kind"] == "nobody" and "450 users" not in r["said"], "our own letter stands first in the mail: the server's code is found behind it", r)
r = MC.read_back({"id": "x", "from": "postmaster@firm.test", "snippet": "Delivery has failed to these recipients or groups: info@firm.test The email address you entered couldn&#39;t be found.", "body": "Dear Hiring Manager"})
ck(r["kind"] == "nobody", "the short text of Gmail is read with its signs", r)

print("[2] blocklists: no answer is never clean")
KEY = base64.b64encode(b"\x30\x82\x01\x22" + bytes(290)).decode()           # the shape of a 2048-bit key: 392 characters
ZONES = {z: t for _n, z, t, _s, _l in MC.LISTS}


def dns(listed=(), refuse=(), direct=True):
    def ask(name, kind="A", server=""):
        if kind == "TXT":
            return True, ["v=spf1 include:_spf.google.com ~all"] if name == "s4biz.io" else ["v=DKIM1; k=rsa; p=" + KEY] if "_domainkey" in name else ["v=DMARC1; p=none;"]
        z = next(z for z in ZONES if name.endswith(z))
        if z in refuse and not (server and direct):
            return True, ["127.0.0.1"] if "uribl" in z else []
        return True, ["127.0.1.2"] if name.startswith(ZONES[z] + ".") or z in listed else []
    return ask


st = lambda a: {x["name"]: x["state"] for x in MC.lists("s4biz.io", a)}  # noqa: E731
ck(set(st(dns()).values()) == {"clean"}, "not listed", st(dns()))
ck(st(dns(listed=("dbl.spamhaus.org",)))["Spamhaus DBL"] == "LISTED", "listed")
ck(st(dns(refuse=("dbl.spamhaus.org", "multi.uribl.com"))) == {"Spamhaus DBL": "clean", "SURBL": "clean", "URIBL": "clean"}, "the usual server refuses: the list's own server is asked")
ck(st(dns(refuse=("dbl.spamhaus.org", "multi.uribl.com"), direct=False)) == {"Spamhaus DBL": "no answer", "SURBL": "clean", "URIBL": "no answer"}, "a list that does not know its own test entry did not answer")
ck(all(x["state"] == "ok" for x in MC.papers("s4biz.io", dns())) and {x["state"] for x in MC.papers("s4biz.io", lambda *a: (True, []))} == {"MISSING"} and {x["state"] for x in MC.papers("s4biz.io", lambda *a: (False, []))} == {"no answer"}, "SPF, DKIM, DMARC: there, missing, not known")
ck(len(KEY) == 392 and MC.whole_key("v=DKIM1; p=" + KEY) and not MC.whole_key("v=DKIM1; p=" + KEY[:100] + KEY[107:]) and not MC.whole_key("v=DKIM1; p=" + KEY[:100] + KEY[104:]) and not MC.whole_key("v=DKIM1; p="), "a key that lost characters is no key")
bad = MC.papers("s4biz.io", lambda n, k="A", s="": (True, ["v=DKIM1; k=rsa; p=" + KEY[:-7]]) if "_domainkey" in n else dns()(n, k, s))
ck([x["state"] for x in bad] == ["ok", "BROKEN", "ok"] and "broken" in MC.worse({"papers": bad}, {})[0], "and he is told", bad)
q = MC._name("a.test")
pkt = struct.pack(">HHHHHH", 7, 0x8180, 1, 2, 0, 0) + q + struct.pack(">HH", 1, 1) + b"\xc0\x0c" + struct.pack(">HHIH", 1, 1, 9, 4) + bytes([127, 0, 1, 2]) + b"\xc0\x0c" + struct.pack(">HHIH", 16, 1, 9, 6) + b"\x02ab\x02cd"
ck(MC.parse(pkt, 7) == (True, ["127.0.1.2", "abcd"]) and MC.parse(pkt, 8)[0] is False and MC.parse(pkt[:3] + b"\x85" + pkt[4:], 7)[0] is False, "a DNS answer is read; another's or a refused one is not")

print("[3] told once, when it gets worse")
ck(MC.note(back("hr@firm.test\n554 5.7.1 rejected as spam", "s1")) == "spam" and MC.note(back("hr@firm.test\n554 5.7.1 rejected as spam", "s1")) == "" and len(TOLD) == 1, "a refusal as spam is told at once, one time", TOLD)
for i in range(9):
    MC.note(back("p%d@gone.test\n550 5.1.1 User unknown" % i, "g%d" % i))
with ap._lock, ap._con() as c:
    MA._table(c)
    for i in range(100):
        c.execute("INSERT INTO mail_letters(item, ts, rcpt, state) VALUES (?,?,?,'sent')", ("i%d" % i, NOW, "a@b.test"))
n = len(TOLD)
r = MC.check(NOW, dns(listed=("multi.surbl.org",)))
ck(len(TOLD) == n + 1 and "SURBL" in TOLD[-1] and "10 of 100" in TOLD[-1], "a new listing and too many returns", TOLD[-1])
MC.check(NOW + 60, dns(listed=("multi.surbl.org",)))
ck(len(TOLD) == n + 1, "the same news is not told twice")
ck(MC.daily(NOW + 120) is False, "once a day by itself")

print("[4] the appeal goes out by his click only")
v = MC.view(ME)
ck([a["domain"] for a in v["appeals"]] == ["firm.test"] and v["appeals"][0]["state"] == "ready" and v["appeals"][0]["to"] == "postmaster@firm.test", "it lies ready", v["appeals"])
ck("no advertising" in v["appeals"][0]["text"] and "tell me and I will not write again" in v["appeals"][0]["text"], "with what it is and a way to say no")
went = []
leave = lambda o, raw: went.append(raw) or "id1"  # noqa: E731
ck(not MC.send_appeal("other@example.org", "firm.test", leave=leave)["ok"] and not MC.send_appeal(ME, "gone.test", leave=leave)["ok"] and not went, "nobody else, and never where nobody called it spam")
ck(MC.send_appeal(ME, "firm.test", leave=leave)["ok"] and b"postmaster@firm.test" in went[0] and not MC.send_appeal(ME, "firm.test", leave=leave)["ok"] and len(went) == 1, "once to one company")
ck(MC.view("other@example.org") == {"allowed": False}, "another account sees nothing")

print("[5] the next spelling")
with ap._lock, ap._con() as c:
    ck(MC.hopeless(c, "gone.test", NOW) == "", "his switch is OFF: all spellings are tried as before")
MC.note(back("a@dead.test a connection to the remote server couldn't be made", "d1"))
MC.note(back("b@dead.test a connection to the remote server couldn't be made", "d2"))
with ap._lock, ap._con() as c:
    ck("does not answer" in MC.hopeless(c, "dead.test", NOW), "a dead server: another spelling can not arrive either")
MC.set_stop(True)
with ap._lock, ap._con() as c:
    ck("you chose" in MC.hopeless(c, "gone.test", NOW) and MC.hopeless(c, "new.test", NOW) == "", "switched on: after three unknown addresses it stops at that company only")
src = open(os.path.join(ROOT, "backend", "app", "mailapply.py"), encoding="utf-8").read()
ck("mailcare.hopeless(c," in src.split("def _person_back", 1)[1].split("\ndef ", 1)[0] and "_mc.note(msg)" in open(os.path.join(ROOT, "backend", "app", "mailwatch.py"), encoding="utf-8").read(), "and the mail loop uses it")

print("[6] nick has his own")
from app import gmail_read as GM, members as MB, qualify as Q  # noqa: E402
NICK = "nick@s4biz.io"
GM.BOXES[:] = [BOX]
MB.answers = lambda o: {}
v = MC.view(NICK)
ck(v["allowed"] and v["back"] == [] and v["box"] == NICK and "has not asked you yet" in v["off"] and v["reads"] is False and v["stop"] is False, "his card, his mailbox, and what is missing; nothing of the main account", {k: v[k] for k in ("box", "off", "reads", "stop")})
MB.answers = lambda o: {"mail_consent": MB.YES_READ}
from app import electronic_chat as EC  # noqa: E402
heard = []
EC.hear = lambda who, text, uid="", *a: heard.append((who, text))
n = len(TOLD)
MC.note(dict(back("hr@his.test\n554 5.7.1 rejected as spam", "n1"), box=NICK))
v, m = MC.view(NICK), MC.view(ME)
ck(v["off"] == "" and v["reads"] and [b["addr"] for b in v["back"]] == ["hr@his.test"] and "hr@his.test" not in [b["addr"] for b in m["back"]], "a letter that came back to him stands on his card only")
ck(heard and heard[0][0] == [NICK] and len(TOLD) == n, "he is told in his chat, not the main account on Telegram", heard)
ck(not MC.send_appeal(ME, "his.test", leave=leave)["ok"] and MC.send_appeal(NICK, "his.test", leave=leave)["ok"] and NICK.encode() in went[-1], "he sends his own appeal from his own mailbox")
MC.set_stop(True, NICK)
MC.set_stop(False)
with ap._lock, ap._con() as c:
    ck(MC.stop_on(c, NICK) and not MC.stop_on(c, ME), "each has his own switch")
ck(not MC.allowed("evgeny@s4biz.io") and "one of the others" in Q.FAIR_ANY, "not the test account; and a fair judgement for members")

print("test_mailcare: %s" % ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
