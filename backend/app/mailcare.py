"""mailcare.py - is our mail wanted? (1 Jan 2027, his question: "does it mean that feranicus@s4biz.io is classified as spam?")

Read that day: 49 returned mails of two weeks. Not one named spam. Nearly all: the address does not exist (we guessed it), a few: the group takes mail from colleagues only, mailbox full, server dead.
Every day, and when he presses "Check now":
  1. WHY mails came back, read from the line with the server's code, never from the letter that is quoted below it.
  2. BLOCKLISTS of domains, asked by DNS. Each list is first asked for its own test entry: a list that does not know that one did not answer us, and "no answer" is never "clean".
  3. OUR PAPERS: SPF, DKIM, DMARC.
He is told once when something changes for the worse. An appeal is written by code and true in every sentence; it leaves only when he presses Send.
"""
from __future__ import annotations

import base64
import html
import json
import os
import random
import re
import socket
import struct
import time

CODE = re.compile(r"(?:\b[45]\d\d[ -])?\b[45]\.\d{1,3}\.\d{1,4}\b.*|\b(?:550|551|552|553|554|421|450|451)[ -].*", re.I)
SPAM = re.compile(r"\bspam|spamhaus|block ?list|black ?list|\blisted\b|reputation|unsolicited|bulk mail|content (?:was )?reject|banned sending|5\.7\.(?:50[1-9]|51[01]|606|60[7-9]|6[1-4]\d|708|750)\b", re.I)
CLOSED = re.compile(r"5\.7\.(?:1(?:2[0-9]|3[0-9])|193|520)\b|only accepts messages from|isn.?t set up to receive|allowed senders|external forwarding", re.I)
FULL = re.compile(r"mailbox (?:is |was )?(?:full|over quota)|quota exceeded|5\.2\.2\b", re.I)
DEAD = re.compile(r"connection to the remote server|despite repeated attempts|4\.4\.\d|5\.4\.(?:14|6|7)\b|hop count|host (?:unknown|not found)|timed? ?out", re.I)
NOBODY = re.compile(r"5\.1\.(?:1|10|0)\b|5\.4\.1\b|does not exist|user unknown|wasn.?t found|couldn.?t be found|recipient (?:unknown|address rejected)|no such user|\u05dc\u05d0 \u05e0\u05de\u05e6\u05d0\u05d4", re.I)
WORDS = {"spam": "REFUSED AS SPAM", "nobody": "the address does not exist", "closed": "the address takes no mail from outside", "full": "the mailbox is full", "dead": "their mail server does not answer", "other": "another reason"}
# in the whole mail only a line with a full server code counts ("550 5.1.1 ...", "Status: 5.1.1"): some mails bring our own letter FIRST, and a letter may say "450 users"
SURE = re.compile(r"(?:\b[45]\d\d[ -]|Status: ?|#)[45]\.\d{1,3}\.\d{1,4}\b.{0,200}", re.I)
QUOTE = re.compile(r"\n\s*(?:Original message headers|ARC-Seal:|Dear |Sehr geehrte|Hello |Hi )", re.I)
LISTS = (  # name, zone, its own test entry, servers to ask when the usual one is refused, where a removal is asked for
    ("Spamhaus DBL", "dbl.spamhaus.org", "dbltest.com", ("a.gns.spamhaus.org", "b.gns.spamhaus.org", "c.gns.spamhaus.org"), "https://check.spamhaus.org/"),
    ("SURBL", "multi.surbl.org", "test", (), "https://surbl.org/surbl-analysis"),
    ("URIBL", "multi.uribl.com", "test.uribl.com", ("aa.uribl.com", "bb.uribl.com", "cc.uribl.com"), "https://admin.uribl.com/"),
)
SHARE, LEAST = 0.05, 8                         # more than 5 % of a week's letters back, and at least eight: he is told
EVERY_S = 86400


def _ap():
    from . import autopilot
    return autopilot


def _table(c):
    c.execute("CREATE TABLE IF NOT EXISTS mail_back(id TEXT PRIMARY KEY, ts REAL, box TEXT, addr TEXT, domain TEXT, kind TEXT, said TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS mail_appeal(domain TEXT PRIMARY KEY, ts REAL, state TEXT, msg_id TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS mail_care(k TEXT PRIMARY KEY, ts REAL, v TEXT)")


# ------------------------------------------------------------------------------------------ 1 why it came back
def read_back(msg: dict):
    """PURE. A returned mail -> {addr, kind, said} or None. Only the server's own words count: our letter is quoted below them, and a letter may talk about anything."""
    if not re.search(r"mailer-daemon|postmaster", str(msg.get("from") or ""), re.I):
        return None
    snip, body = html.unescape(str(msg.get("snippet") or "")), str(msg.get("body") or "")
    text = QUOTE.split("%s\n%s" % (snip, body))[0]
    from .mailapply import ADDR
    addr = next((a.lower() for a in ADDR.findall(text) if not re.search(r"postmaster|mailer-daemon|@s4biz\.io$|prod\.outlook\.com$", a, re.I)), "")
    if not addr:
        return None
    lines = [" ".join(m.group(0).split())[:300] for rx, t in ((SURE, body), (CODE, text)) for m in rx.finditer(t)]
    said = " | ".join(dict.fromkeys(lines)) or " ".join(text.split())[:300]
    both = said + " " + " ".join(text.split())[:700]
    kind = "spam" if SPAM.search(said if lines else both) and not CLOSED.search(both) else next((k for k, rx in (("closed", CLOSED), ("full", FULL), ("nobody", NOBODY), ("dead", DEAD)) if rx.search(both)), "other")
    return {"addr": addr, "domain": addr.split("@")[1], "kind": kind, "said": said[:400]}


def note(msg: dict) -> str:
    """Called for every mail that is read. -> the kind, '' when it is no returned mail or is known already."""
    r = read_back(msg)
    if not r or not msg.get("id"):
        return ""
    AP = _ap()
    with AP._lock, AP._con() as c:
        _table(c)
        n = c.execute("INSERT OR IGNORE INTO mail_back VALUES (?,?,?,?,?,?,?)", (str(msg["id"]), float(msg.get("ts") or time.time()), str(msg.get("box") or "").lower(), r["addr"], r["domain"], r["kind"], r["said"])).rowcount
        if not n and r["kind"] != "other":               # read before we understood it
            c.execute("UPDATE mail_back SET kind=?, said=?, addr=?, domain=? WHERE id=? AND kind='other'", (r["kind"], r["said"], r["addr"], r["domain"], str(msg["id"])))
    if n and r["kind"] == "spam":
        _tell_box(str(msg.get("box") or ""), "MAIL HEALTH: %s refused a letter AS SPAM.\n%s\nJob Scout, card \"Mail health\": a letter to their postmaster is ready, you press Send." % (r["domain"], r["said"][:200]))
    return r["kind"] if n else ""


# ------------------------------------------------------------------------------------------ 2 DNS, asked by hand: no new package
def _name(n: str) -> bytes:
    return b"".join(bytes([len(p)]) + p.encode() for p in n.strip(".").encode("idna").decode().split(".")) + b"\0"


def _skip(d: bytes, i: int) -> int:
    while d[i]:
        if d[i] & 0xC0 == 0xC0:
            return i + 2
        i += d[i] + 1
    return i + 1


def parse(d: bytes, qid: int) -> tuple:
    """PURE. -> (answered, [A addresses and TXT strings]). A refused or broken answer is not an answer; "no such name" is one."""
    if len(d) < 12 or struct.unpack(">H", d[:2])[0] != qid or d[3] & 15 not in (0, 3):
        return False, []
    qd, an = struct.unpack(">HH", d[4:8])
    i, out = 12, []
    for _ in range(qd):
        i = _skip(d, i) + 4
    for _ in range(an):
        i = _skip(d, i)
        t, _c, _ttl, n = struct.unpack(">HHIH", d[i:i + 10])
        v, i = d[i + 10:i + 10 + n], i + 10 + n
        if t == 1 and n == 4:
            out.append(".".join(map(str, v)))
        elif t == 16:
            j, s = 0, b""
            while j < len(v):
                s += v[j + 1:j + 1 + v[j]]
                j += v[j] + 1
            out.append(s.decode("utf-8", "replace"))
    return True, out


def ask_dns(name: str, kind: str = "A", server: str = "") -> tuple:
    """(answered, answers). Never raises."""
    qid = random.randrange(1, 65535)
    q = struct.pack(">HHHHHH", qid, 0x0100, 1, 0, 0, 0) + _name(name) + struct.pack(">HH", {"A": 1, "TXT": 16}[kind], 1)
    try:
        if not server:
            with open("/etc/resolv.conf", encoding="utf-8") as fh:
                server = re.search(r"^nameserver\s+(\S+)", fh.read(), re.M).group(1)
        ip = socket.getaddrinfo(server, 53, type=socket.SOCK_DGRAM)[0]
        with socket.socket(ip[0], socket.SOCK_DGRAM) as s:
            s.settimeout(5)
            s.sendto(q, ip[4])
            d = s.recv(4096)
            if d[2] & 2:                              # cut off: the same question over TCP (a DKIM key is long)
                with socket.create_connection(ip[4][:2], 5) as t:
                    t.sendall(struct.pack(">H", len(q)) + q)
                    f = t.makefile("rb")
                    d = f.read(struct.unpack(">H", f.read(2))[0])
        return parse(d, qid)
    except (OSError, AttributeError, struct.error, IndexError, UnicodeError):
        return False, []


def _hit(answers: list) -> bool:
    """A listing is 127.0.0.x or 127.0.1.x. 127.0.0.1 and 127.255.255.x mean: this asker gets no answer."""
    return any(re.match(r"127\.0\.[01]\.\d+$", a) and a != "127.0.0.1" for a in answers)


def lists(domain: str, ask=None) -> list:
    ask, out = ask or ask_dns, []
    for name, zone, test, servers, link in LISTS:
        state = "no answer"
        for server in ("",) + tuple(servers):
            ok, a = ask("%s.%s" % (test, zone), "A", server)
            if not ok or not _hit(a):
                continue                              # it does not even know its own test entry: this answer proves nothing
            ok, a = ask("%s.%s" % (domain, zone), "A", server)
            if ok:
                state = "LISTED" if _hit(a) else "no answer" if a else "clean"
            break
        out.append({"name": name, "state": state, "link": link})
    return out


def whole_key(record: str) -> bool:
    """PURE. Is the public key of a DKIM record complete? 1 Jan 2027: ours had been typed by hand, 385 characters for 392, and "there is a key" called it ok while Google refused it."""
    m = re.search(r"\bp=([A-Za-z0-9+/=\s]+)", str(record or ""))
    try:
        d = base64.b64decode(re.sub(r"\s", "", m.group(1)), validate=True)
    except (AttributeError, ValueError):
        return False
    return len(d) > 130 and d[0] == 0x30 and d[1] & 0x80 == 0x80 and int.from_bytes(d[2:2 + (d[1] & 15)], "big") + 2 + (d[1] & 15) == len(d)


def papers(domain: str, ask=None) -> list:
    ask, out = ask or ask_dns, []
    for name, host, rx in (("SPF", domain, r"^v=spf1\b.*_spf\.google\.com"), ("DKIM", "google._domainkey." + domain, r"p=\S"), ("DMARC", "_dmarc." + domain, r"^v=DMARC1\b")):
        ok, a = ask(host, "TXT", "")
        v = next((x for x in a if re.search(rx, x)), "")
        if name == "DKIM" and v and not whole_key(v):
            out.append({"name": name, "state": "BROKEN", "value": v[:60]})
            continue
        out.append({"name": name, "state": "ok" if v else "MISSING" if ok else "no answer", "value": v[:60]})
    return out


# ------------------------------------------------------------------------------------------ 3 the daily look
def _mine(owner: str) -> tuple:
    """(sql, args) for mail_back: what came back to THIS account's mailbox. A member sees his own, the main account its own."""
    from . import gmail_read as GM, members
    if owner and not _ap().is_main(owner):
        return " AND box=?", [members.mailbox(owner).lower()]
    bs = [b.lower() for b in GM.BOXES] + [""]
    return " AND box IN (%s)" % ",".join("?" * len(bs)), bs


def allowed(owner: str) -> bool:
    """The main account and the full members with an own mailbox (nick@s4biz.io), not the test account."""
    from . import members
    return _ap().is_main(owner) or (members.member(owner) and not members.test_account(owner))


def week(c, now: float, owner: str = "") -> dict:
    from . import mailapply as MA
    MA._table(c)
    _table(c)
    t = now - 7 * 86400
    w, a = _mine(owner)
    sent = c.execute("SELECT COALESCE(SUM(1 + LENGTH(rcpt) - LENGTH(REPLACE(rcpt, ',', ''))), 0) FROM mail_letters WHERE ts>? AND state='sent'" + MA._of(owner), (t,)).fetchone()[0]
    kinds = dict(c.execute("SELECT kind, COUNT(*) FROM mail_back WHERE ts>?" + w + " GROUP BY kind", [t] + a).fetchall())
    worst = [dict(r) for r in c.execute("SELECT domain, COUNT(*) n FROM mail_back WHERE ts>? AND kind IN ('nobody', 'dead')" + w + " GROUP BY domain HAVING n>=3 ORDER BY n DESC LIMIT 8", [t] + a)]
    return {"sent": sent, "back": sum(kinds.values()), "kinds": kinds, "companies": worst}


def worse(new: dict, old: dict) -> list:
    """PURE. What he has to hear: only what is new since the last look."""
    was, out = {x["name"]: x["state"] for x in (old.get("lists") or []) + (old.get("papers") or [])}, []
    for x in new.get("lists") or []:
        if x["state"] == "LISTED" and was.get(x["name"]) != "LISTED":
            out.append("%s has our domain on its blocklist. Ask for the removal here: %s" % (x["name"], x["link"]))
    for x in new.get("papers") or []:
        if x["state"] in ("MISSING", "BROKEN") and was.get(x["name"]) != x["state"]:
            out.append("%s of our domain is %s: our mail can be taken for a forgery" % (x["name"], "missing" if x["state"] == "MISSING" else "broken, copy the record again from the Google admin console"))
    hi = lambda w: (w or {}).get("back", 0) >= LEAST and w["back"] > SHARE * max(1, w.get("sent", 0))  # noqa: E731
    if hi(new.get("week")) and not hi(old.get("week")):
        out.append("%d of %d addresses came back in seven days. Too many returned mails can make us look like spam" % (new["week"]["back"], new["week"]["sent"]))
    return out


def check(now=None, ask=None, tell=None) -> dict:
    from . import mailapply as MA
    AP, now = _ap(), now or time.time()
    domain = (MA.sender().split("@") + [""])[1]
    if not domain:
        return {"ts": now, "note": "no sender address is set"}
    new = {"ts": now, "domain": domain, "lists": lists(domain, ask), "papers": papers(domain, ask)}
    with AP._lock, AP._con() as c:
        new["week"] = week(c, now)
        r = c.execute("SELECT v FROM mail_care WHERE k='last'").fetchone()
        old = json.loads(r["v"]) if r else {}
        c.execute("INSERT OR REPLACE INTO mail_care VALUES ('last', ?, ?)", (now, json.dumps(new)))
    bad = worse(new, old)
    AP._log(evt="mail_care", domain=domain, lists={x["name"]: x["state"] for x in new["lists"]}, papers={x["name"]: x["state"] for x in new["papers"]}, **{k: new["week"][k] for k in ("sent", "back")})
    if bad:
        (tell or _tell)("MAIL HEALTH\n" + "\n".join("- " + b for b in bad))
    return new


def _tell(text: str) -> None:
    try:
        from . import notify
        notify.fire_and_forget(notify.telegram, text)
    except Exception as e:
        _ap()._log(evt="mail_care_tell", err=type(e).__name__)


def _tell_box(box: str, text: str) -> None:
    """To the person whose mailbox it is: a member reads it in the chat on the site, the main account on Telegram."""
    from . import members
    m = next((x for x in members.listed() if allowed(x) and not _ap().is_main(x) and members.mailbox(x).lower() == box.lower()), "") if box else ""
    if not m:
        return _tell(text)
    try:
        from . import electronic_chat as EC
        EC.hear([m], text, "mailcare:%d" % int(time.time()))
    except Exception as e:
        _ap()._log(evt="mail_care_tell", err=type(e).__name__)


def daily(now=None) -> bool:
    """From the mail loop, every few minutes: once a day it looks."""
    AP, now = _ap(), now or time.time()
    with AP._lock, AP._con() as c:
        _table(c)
        r = c.execute("SELECT ts FROM mail_care WHERE k='last'").fetchone()
    if r and now - r["ts"] < EVERY_S:
        return False
    check(now)
    return True


# ------------------------------------------------------------------------------------------ 4 the appeal: written here, sent by him
def appeal(domain: str, said: str, name: str, box: str) -> tuple:
    """PURE. (to, subject, text). Every sentence is true: these are applications for jobs the company advertises, and we say that there can be more than one person we wrote to."""
    return ("postmaster@" + domain, "A job application from %s was refused as spam" % box,
            "Hello,\n\nyour mail system refused a message from %s as spam. It was my application for a position your company advertises, with my resume and cover letter attached. "
            "For one position I write to the general address and to the few people who seem responsible for it. I send no advertising and no newsletter.\n\n"
            "Your server said:\n%s\n\nOur mail passes the SPF and DMARC checks. Could you please check the decision and allow mail from this address? If your company does not want applications by email, tell me and I will not write again.\n\n"
            "Kind regards\n%s\n%s" % (box, said[:300], name or box, box))


def appeals(c, now: float, owner: str = "") -> list:
    _table(c)
    w, a = _mine(owner)
    done = {r["domain"]: r["state"] for r in c.execute("SELECT domain, state FROM mail_appeal")}
    rows = c.execute("SELECT domain, said, box, MAX(ts) ts FROM mail_back WHERE kind='spam' AND ts>?" + w + " GROUP BY domain ORDER BY ts DESC", [now - 30 * 86400] + a).fetchall()
    return [{"domain": r["domain"], "said": r["said"], "box": r["box"], "state": done.get(r["domain"], "ready")} for r in rows]


def send_appeal(owner: str, domain: str, name: str = "", leave=None) -> dict:
    """He pressed Send. One letter to one company, ever."""
    from . import mailapply as MA, members
    AP = _ap()
    owner = str(owner or "").lower()
    with AP._lock, AP._con() as c:
        a = next((x for x in appeals(c, time.time(), owner) if x["domain"] == str(domain).lower()), None)
        if not a or not allowed(owner):
            return {"ok": False, "why": "there is nothing to appeal there"}
        if a["state"] != "ready":
            return {"ok": False, "why": "the letter to %s went out already" % domain}
        c.execute("INSERT INTO mail_appeal VALUES (?,?,'sending','')", (a["domain"], time.time()))
    box = members.mailbox(owner)
    to, subject, text = appeal(a["domain"], a["said"], name or _his_name(owner), box)
    try:
        mid = (leave or MA.leave)(owner, MA._message(subject, text, to, [], box))
        st, why = "sent", ""
    except Exception as e:
        mid, st, why = "", "", "%s: %s" % (type(e).__name__, str(e)[:160])
    with AP._lock, AP._con() as c:
        if st:
            c.execute("UPDATE mail_appeal SET state='sent', msg_id=? WHERE domain=?", (mid, a["domain"]))
        else:
            c.execute("DELETE FROM mail_appeal WHERE domain=?", (a["domain"],))
    AP._log(evt="mail_appeal", domain=a["domain"], ok=bool(st), why=why)
    return {"ok": bool(st), "why": why}


# ------------------------------------------------------------------------------------------ 5 his switch, OFF until he presses it
def _key(owner: str) -> str:
    o = str(owner or "").lower()
    return "stop" if not o or _ap().is_main(o) else "stop:" + o


def stop_on(c, owner: str = "") -> bool:
    _table(c)
    r = c.execute("SELECT v FROM mail_care WHERE k=?", (_key(owner),)).fetchone()
    return bool(r and r["v"] == "1")


def set_stop(on: bool, owner: str = "") -> bool:
    AP = _ap()
    with AP._lock, AP._con() as c:
        _table(c)
        c.execute("INSERT OR REPLACE INTO mail_care VALUES (?, ?, ?)", (_key(owner), time.time(), "1" if on else "0"))
    return bool(on)


def hopeless(c, domain: str, now: float, owner: str = "") -> str:
    """'' or why the next spelling at this company is not tried. Their dead server: always (no spelling reaches it). Three unknown addresses: only when he switched that on."""
    _table(c)
    n = dict(c.execute("SELECT kind, COUNT(DISTINCT addr) FROM mail_back WHERE domain=? AND ts>? GROUP BY kind", (domain, now - 30 * 86400)).fetchall())
    if n.get("dead", 0) >= 2:
        return "their mail server does not answer"
    return "%d addresses there do not exist, you chose to stop after three" % n["nobody"] if n.get("nobody", 0) >= 3 and stop_on(c, owner) else ""


def _his_name(owner: str) -> str:
    try:
        from . import rebuild
        return rebuild.his_name(owner) or ""
    except Exception:
        return ""


def view(owner: str) -> dict:
    AP = _ap()
    if not allowed(owner):
        return {"allowed": False}
    from . import members
    with AP._lock, AP._con() as c:
        _table(c)
        r = c.execute("SELECT v FROM mail_care WHERE k='last'").fetchone()
        last = json.loads(r["v"]) if r else {}
        last["week"] = week(c, time.time(), owner)
        w, a = _mine(owner)
        back = [dict(x, word=WORDS.get(x["kind"], x["kind"])) for x in c.execute("SELECT ts, addr, kind, said FROM mail_back WHERE 1=1" + w + " ORDER BY ts DESC LIMIT 60", a)]
        ap, stop = appeals(c, time.time(), owner), stop_on(c, owner)
    for a in ap:
        a["to"], a["subject"], a["text"] = appeal(a["domain"], a["said"], _his_name(owner), members.mailbox(owner))
    return {"allowed": True, "last": last, "words": WORDS, "back": back, "appeals": ap, "stop": stop, "box": members.mailbox(owner), "off": members.mail_off(owner), "reads": AP.is_main(owner) or members.read_on(owner)}
