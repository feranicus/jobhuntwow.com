"""linkedin.py - WHO CAN OPEN THE DOOR (28 Dec 2026, his order): for every open application the people he already knows at that company, and the people who are responsible for the job, each with a finished personal message.

His words: "we need to be able to shoot him personal message with our resume and ask him very politely to introduce us to proper person or if this is his company then just refer us internally".
  * His contacts come from LinkedIn's own export (network.py). The responsible people are those the search proved for the letters (people_graph.py), kept here with their profile link, also when no email address was found.
  * HE presses Send on LinkedIn. LinkedIn gives no program the right to read contacts or to write messages for a member, and closes accounts that are run by a bot (help page a1341387). His account is worth more than one click.
  * One person is asked once in ASK_DAYS, whatever the job: a friend who gets three requests a week stops answering."""
from __future__ import annotations

import re
import time
import urllib.parse

from . import network

ASK_DAYS, KEEP_DAYS, NOTE_MAX, FOLLOW_DAYS, LEASE_S = 21, 90, 200, 6, 900          # 200: the note of an invitation from a free account


def _table(c):
    c.execute("CREATE TABLE IF NOT EXISTS li_people(item TEXT, owner TEXT, slot TEXT, name TEXT, role TEXT, url TEXT, ts REAL, PRIMARY KEY(item, slot))")
    c.execute("CREATE TABLE IF NOT EXISTS li_sent(owner TEXT, who TEXT, job_id TEXT, ts REAL, outcome TEXT, follow REAL, PRIMARY KEY(owner, who, job_id))")
    c.execute("CREATE TABLE IF NOT EXISTS li_search(item TEXT PRIMARY KEY, owner TEXT, ts REAL, state TEXT, worker TEXT, lease REAL, result TEXT)")


def clean(url: str) -> str:
    """https, linkedin.com or xing.com, a person's page, without the tracking tail. Else ''."""
    try:
        u = urllib.parse.urlsplit(str(url or "").strip())
    except ValueError:
        return ""
    h = (u.hostname or "").lower()
    if u.scheme not in ("http", "https") or not re.fullmatch(r"([a-z]{2,3}\.)?(linkedin|xing)\.com", h) or not re.match(r"/(in|profile)/[^/]+", u.path):
        return ""
    return "https://%s%s" % ("www." + h.split(".", 1)[1] if h.count(".") > 1 else "www." + h, "/".join(u.path.split("/")[:3]))


def find_url(name: str, company: str) -> str:
    return "https://www.linkedin.com/search/results/people/?keywords=" + urllib.parse.quote(("%s %s" % (name, company)).strip())


def _who(name: str, url: str) -> str:
    return (clean(url) or " ".join(str(name).split())).lower()


def record(item: dict, people: list, now=None) -> int:
    """The proven people of one job, with or without an email address. Names of strangers are deleted after KEEP_DAYS."""
    from . import autopilot as AP
    now, n = now or time.time(), 0
    owner = str(item.get("owner") or "").lower()
    if not AP.full(owner):
        return 0
    with AP._lock, AP._con() as c:
        _table(c)
        c.execute("DELETE FROM li_people WHERE ts<?", (now - KEEP_DAYS * 86400,))
        for p in (people or [])[:6]:
            name, role, url = " ".join(str(p.get("name") or "").split())[:80], " ".join(str(p.get("role") or "").split())[:120], clean(p.get("source") or p.get("url") or "")
            if not url or not re.fullmatch(r"[^\W\d_][\w'\u2019. -]{3,79}", name):
                continue
            c.execute("INSERT OR REPLACE INTO li_people VALUES (?,?,?,?,?,?,?)", (item["id"], owner, str(p.get("slot") or "")[:10], name, role, url, now))
            n += 1
    return n


SLOTS = (("VP", "VP or Head"), ("HR", "HR director"), ("MANAGER", "hiring manager"))
TEXT_MAX = 1300


def _first(text: str, n: int) -> str:
    """Whole sentences up to n characters."""
    out = ""
    for x in re.split(r"(?<=[.!?])\s+", " ".join(str(text or "").split())):
        if out and len(out) + len(x) + 1 > n:
            break
        out = (out + " " + x).strip()
    return out if len(out) <= n else out[:n].rsplit(" ", 1)[0].rstrip(" ,;:") + "."


def pitch(cover: dict, task: str = "", me: str = "") -> dict:
    """PURE. Why he is the one for THIS job, taken word for word from the letter written for it: {task, manager, vp, three, short}. Nothing is invented here."""
    from . import approach, firsthand as FH
    say = lambda x: FH.i_say(" ".join(str(x or "").split()), me)  # noqa: E731
    rs = [{"headline": say(r.get("headline")).rstrip(". "), "why": say(r.get("why"))} for r in (cover or {}).get("reasons") or [] if isinstance(r, dict) and r.get("headline") and r.get("why")]
    rs = rs[1:] if len(rs) > 2 else rs                      # the first one is his fixed statement, the same for every company
    if not rs:
        return {"task": "", "manager": "", "vp": "", "three": [], "short": ""}
    big = max(range(len(rs)), key=lambda i: (len(re.findall(r"EUR|\u20ac|\$|%|\b\d{2,}[\d.,]*\+?|\bmillion|\bcountries", "%s %s" % (rs[i]["headline"], rs[i]["why"]))), -i))
    tw = approach.words(task) if task else set()
    near = max(range(len(rs)), key=lambda i: (len(tw & approach.words("%s %s" % (rs[i]["headline"], rs[i]["why"]))), -i)) if tw else 0
    full = lambda r, n: _first("%s. %s" % (r["headline"], r["why"]), n)  # noqa: E731
    return {"task": " ".join(str(task or "").split())[:220], "manager": full(rs[near], 420), "vp": full(rs[big], 420), "three": [rs[i]["headline"] for i in dict.fromkeys([big, near] + list(range(len(rs))))][:3], "short": rs[big]["headline"]}


def _note(first: str, title: str, company: str, short: str, me: str, de: bool) -> str:
    """The note of an invitation: who, which job, the strongest fact. At most NOTE_MAX characters, never cut inside a word."""
    cut = lambda x, n: x if len(x) <= n else x[:n].rsplit(" ", 1)[0].rstrip(" ,;:-") + "\u2026"  # noqa: E731
    for tn, sn in ((70, 90), (55, 70), (45, 50), (35, 0), (20, 0)):
        t = ("Guten Tag %s, es geht um: %s bei %s. " if de else "Hello %s, about your %s role at %s. ") % (first, cut(title, tn), cut(company, 30))
        t += (cut(short, sn).rstrip(".") + ". " if short and sn else "") + ("Darf ich Ihnen kurz schreiben? " if de else "May I send you two lines? ") + me
        if len(t) <= NOTE_MAX:
            return t
    return t[:NOTE_MAX]


def message(kind: str, person: dict, title: str, company: str, url: str, me: str, lang: str = "en", p: dict | None = None, boss: str = "", slot: str = "") -> dict:
    """PURE. {text, note, follow}. kind 'friend' = he knows them; 'job' = responsible for the job, one text per role: the VP reads the result, HR three reasons, the manager his own main task."""
    p, de = p or {}, lang == "de"
    name = person.get("name") or ""
    first, mine = name.split(" ")[0], (me or "").split(" ")[0]
    link, role = str(url or "").split("?")[0], str(person.get("position") or person.get("role") or "")
    if kind == "friend":
        point = " " + _first(p.get("vp", ""), 260) if p.get("vp") else ""
        text = (("Hallo %s,\n\nich hoffe, es geht dir gut. %s sucht gerade: %s\n%s\n\nDie Aufgabe passt sehr gut zu mir.%s\n\nDarf ich dich um einen Gefallen bitten? Wenn es f\u00fcr dich in Ordnung ist: K\u00f6nntest du mich intern empfehlen oder mich der zust\u00e4ndigen Person vorstellen%s? "
                 "Mein Lebenslauf ist angeh\u00e4ngt, du kannst ihn einfach weiterleiten.\n\nWenn es gerade nicht passt, ist das \u00fcberhaupt kein Problem. Ich helfe dir auch jederzeit gern.\n\nVielen Dank und herzliche Gr\u00fc\u00dfe\n%s") if de else
                ("Hi %s,\n\nI hope you are doing well. %s is looking for a %s:\n%s\n\nThe role fits me very well.%s\n\nMay I ask you for a favour? If you are comfortable with it, could you refer me internally, or introduce me to the person in charge%s? "
                 "My resume is attached, you can simply forward it.\n\nIf now is not a good moment, that is no problem at all. I am always happy to help you in return.\n\nThank you and best regards\n%s"))
        text %= (first, company, title, link, point, (" (vielleicht %s)" if de else " (maybe %s)") % boss if boss else "", mine)
    else:
        hello = ("Guten Tag %s," if de else "Hello %s,") % name
        if slot == "MANAGER" and p.get("task") and p.get("manager"):
            body = ("ein Satz aus Ihrer Anzeige \u201e%s\u201c ist mir aufgefallen:\n\u201e%s\u201c\n\nSo eine Aufgabe kenne ich aus der Praxis. %s\n\nIst das gerade die gr\u00f6\u00dfte Aufgabe der Position? In 15 Minuten zeige ich Ihnen gern, wie ich sie angehen w\u00fcrde." if de else
                    "one line in your posting for the %s role stood out to me:\n\"%s\"\n\nI know this kind of work from practice. %s\n\nIs this the biggest challenge of the role right now? I would gladly show you in 15 minutes how I would approach it.") % (title, p["task"], p["manager"])
        elif slot == "HR" and p.get("three"):
            body = ("ich bewerbe mich als %s bei %s. %d Gr\u00fcnde, warum ich sehr gut passe:\n\n%s\n\nIst die Position noch offen, und sind Sie daf\u00fcr die richtige Ansprechperson?" if de else
                    "I am applying for the %s role at %s. %d reasons why I am a very strong match:\n\n%s\n\nIs the position still open, and are you the right person to talk to?") % (title, company, len(p["three"]), "\n".join("%d. %s" % (i + 1, x) for i, x in enumerate(p["three"])))
        else:
            body = ("%s sucht: %s. Das bringe ich daf\u00fcr mit:\n\n%s\n\nPassen Ihnen zehn Minuten in dieser oder der n\u00e4chsten Woche? Oder sagen Sie mir, wer in Ihrem Team dar\u00fcber entscheidet?" if de else
                    "%s is looking for a %s. This is what I would bring to it:\n\n%s\n\nWould ten minutes this week or next work for you? Or could you tell me who in your team decides on this role?") % (company, title, p.get("vp") or role)
        text = "%s\n\n%s\n\n%s\n%s\n\n%s\n%s" % (hello, body, "Mein Lebenslauf ist angeh\u00e4ngt. Die Anzeige:" if de else "My resume is attached. The posting:", link, "Freundliche Gr\u00fc\u00dfe" if de else "Kind regards", me)
    follow = ("Guten Tag %s,\n\nich melde mich kurz noch einmal zu %s bei %s. Mein Interesse ist unver\u00e4ndert gro\u00df. Ist die Position noch offen? Ein kurzes Ja oder Nein hilft mir schon.\n\nVielen Dank\n%s" if de else
              "Hello %s,\n\na short follow-up on the %s role at %s. I am still very interested. Is it still open? A short yes or no already helps me.\n\nThank you\n%s") % (first if kind == "friend" else name, title, company, mine if kind == "friend" else me)
    return {"text": text if len(text) <= TEXT_MAX else text[:TEXT_MAX].rsplit("\n", 1)[0], "note": _note(first, title, company, p.get("short", ""), me, de), "follow": follow}


def _papers(owner: str, job_id: str) -> tuple:
    """(his pitch for this job from the letter on the card, his name, language, the resume's file name)."""
    import json
    import os
    from . import electronic as EL
    d = EL.job_dir(owner, job_id)
    man, cover = {}, {}
    try:
        with open(os.path.join(d, "job.json"), encoding="utf-8") as fh:
            man = json.load(fh) or {}
        with open(os.path.join(d, "tailored.json"), encoding="utf-8") as fh:
            cover = (json.load(fh) or {}).get("cover") or {}
    except Exception:
        pass
    me = str((cover.get("basics") or {}).get("name") or (man.get("header") or {}).get("name") or "")
    pdf = next((os.path.basename(str(f)) for f in man.get("files") or [] if os.path.basename(str(f)).startswith("resume_") and str(f).endswith(".pdf")), "")
    return pitch(cover, str((man.get("approach") or {}).get("task") or ""), me), me, str(man.get("language") or "en")[:2], pdf


def _mailed(c, items: list) -> list:
    """The three people of the letters: name, role, profile link, and what became of the email."""
    from . import mailapply as MA
    MA._table(c)
    q = ",".join("?" * len(items)) or "''"
    return [dict(r) for r in c.execute("SELECT item, slot, name, role, source AS url, rcpt, state, ts FROM mail_people WHERE name<>'' AND item IN (%s)" % q, items)]


def for_job(owner: str, row: dict, people=None, now=None) -> list:
    """[{kind, slot, name, role, url, text, note, follow, sent, outcome, due, wait, mail, resume}] for one card: people he knows first, then VP, HR, manager."""
    from . import autopilot as AP
    now, owner, jid = now or time.time(), str(owner).lower(), row["job_id"]
    people = network.load(owner).get("people") or [] if people is None else people
    company, title, url = str(row.get("employer") or ""), str(row.get("title") or ""), str(row.get("jd_url") or "")
    with AP._lock, AP._con() as c:
        _table(c)
        items = [r["id"] for r in c.execute("SELECT id FROM items WHERE job_id=? AND LOWER(owner)=? ORDER BY updated DESC", (jid, owner))]
        got, mails = {}, {}
        for r in _mailed(c, items):                        # found for the letters, also before this existed
            mails.setdefault(r["slot"], r)
            if clean(r["url"]):
                got.setdefault(r["slot"], r)
        for r in c.execute("SELECT p.* FROM li_people p JOIN items i ON i.id=p.item WHERE i.job_id=? AND p.owner=? ORDER BY p.ts", (jid, owner)):
            got[r["slot"]] = dict(r)
        sent = {}
        for r in c.execute("SELECT * FROM li_sent WHERE owner=? ORDER BY ts", (owner,)):
            sent.setdefault(r["who"], {})[r["job_id"]] = dict(r)
    resp = [got[k] for k, _ in SLOTS if k in got]
    friends = network.at(people, company)[:5]
    if not friends and not resp:
        return []
    p_, me, lang, pdf = _papers(owner, jid)
    boss = next((got[k]["name"] for k in ("MANAGER", "VP", "HR") if k in got), "")
    out, seen = [], set()
    for kind, group in (("friend", friends), ("job", resp)):
        for p in group:
            who = _who(p["name"], p.get("url", ""))
            if who in seen:
                continue
            seen.add(who)
            mine, others = sent.get(who, {}).get(jid) or {}, [x for j, x in sent.get(who, {}).items() if j != jid]
            last = max((x["ts"] for x in others), default=0)
            never = any(x["outcome"] == "no" for x in others) or mine.get("outcome") == "no"
            m = mails.get(p.get("slot", ""), {}) if kind == "job" else {}
            m = m if m.get("name") == p["name"] else {}
            out.append(dict(kind=kind, slot=p.get("slot", ""), label=dict(SLOTS).get(p.get("slot", ""), "your contact"), name=p["name"], role=p.get("position") or p.get("role") or "", url=clean(p.get("url", "")) or find_url(p["name"], company), who=who,
                            sent=mine.get("ts") or 0, outcome=mine.get("outcome") or "", due=bool(mine) and not mine.get("outcome") and not mine.get("follow") and mine["ts"] < now - FOLLOW_DAYS * 86400,
                            wait="said no before, not to be written to again" if never and not mine else "you wrote to %s on %s about another job" % (p["name"].split(" ")[0], time.strftime("%d %b", time.gmtime(last))) if last > now - ASK_DAYS * 86400 else "",
                            mail={"to": m["rcpt"], "state": m["state"]} if m else {}, resume=pdf,
                            **message(kind, p, title, company, url, me, lang, p_, boss if kind == "friend" and boss != p["name"] else "", p.get("slot", ""))))
    return out


def view(owner: str, row: dict) -> dict:
    """What the job's screen shows: the people, the roles still missing with a ready LinkedIn search, and whether somebody is being looked for."""
    from . import autopilot as AP, mailapply as MA
    ps = for_job(owner, row)
    have, co = {p["slot"] for p in ps}, str(row.get("employer") or "")
    with AP._lock, AP._con() as c:
        _table(c)
        MA._table(c)
        r = c.execute("SELECT s.* FROM li_search s JOIN items i ON i.id=s.item WHERE i.job_id=? AND s.owner=? ORDER BY s.ts DESC LIMIT 1", (row["job_id"], str(owner).lower())).fetchone()
        it = c.execute("SELECT id FROM items WHERE job_id=? AND LOWER(owner)=? ORDER BY updated DESC LIMIT 1", (row["job_id"], str(owner).lower())).fetchone()
    words = {"VP": "VP OR Head", "HR": "Head of HR OR Talent Acquisition", "MANAGER": "Director OR Manager"}
    return {"people": ps, "missing": [{"slot": k, "label": lb, "url": find_url(words[k], co)} for k, lb in SLOTS if k not in have], "search": {"state": r["state"], "result": r["result"]} if r else {}, "can_search": bool(it) and AP.full(owner)}


def todo(owner: str, limit: int = 40, now=None) -> dict:
    """{left, sent, replied, calls, jobs}: his open cards with somebody to write to. Due follow-ups first, then people he knows, then the newest."""
    from . import autopilot as AP, tracker as T
    now, owner = now or time.time(), str(owner).lower()
    people, jobs, left, used = network.load(owner).get("people") or [], [], 0, set()
    with AP._lock, AP._con() as c:
        _table(c)
        from . import mailapply as MA
        MA._table(c)
        known = {r["job_id"] for r in c.execute("SELECT DISTINCT i.job_id FROM li_people p JOIN items i ON i.id=p.item WHERE p.owner=? AND i.job_id<>'' UNION SELECT DISTINCT i.job_id FROM mail_people m JOIN items i ON i.id=m.item WHERE LOWER(i.owner)=? AND i.job_id<>'' AND m.source LIKE '%linkedin.com/in/%'", (owner, owner))}
        rs = [dict(r) for r in c.execute("SELECT * FROM li_sent WHERE owner=?", (owner,))]
    late = {r["job_id"] for r in rs if not r["outcome"] and not r["follow"] and r["ts"] < now - FOLLOW_DAYS * 86400}
    hits = {}
    cards = [r for r in T.rows(email=owner, limit=2000) if r.get("stage") in ("tailored", "applied")]
    for r in cards:                                        # the same company is looked up once among 9810 people
        co = r.get("employer") or ""
        if co not in hits:
            hits[co] = bool(network.at(people, co))
    cards = [r for r in cards if hits[r.get("employer") or ""] or r["job_id"] in known]
    for r in sorted(cards, key=lambda r: (r["job_id"] not in late, not hits[r.get("employer") or ""], -(r.get("created_ts") or 0))):
        if len(jobs) >= limit:
            break
        ps = [p for p in for_job(owner, r, people, now) if p["due"] or (not p["sent"] and not p["wait"] and p["who"] not in used)][:4]
        if ps:
            used.update(p["who"] for p in ps)              # one person, one request
            left += len(ps)
            jobs.append({"job_id": r["job_id"], "title": r.get("title"), "company": r.get("employer"), "people": ps})
    return {"left": left, "sent": len(rs), "replied": sum(r["outcome"] in ("replied", "call") for r in rs), "calls": sum(r["outcome"] == "call" for r in rs), "jobs": jobs}


def mark(owner: str, job_id: str, who: str, what: str = "sent", now=None) -> bool:
    """What happened, told by him: sent, undo, follow (the reminder went out), replied, call, no."""
    from . import autopilot as AP
    owner, who, now = str(owner).lower(), str(who or "").strip().lower()[:200], now or time.time()
    if not who or not job_id or what not in ("sent", "undo", "follow", "replied", "call", "no"):
        return False
    with AP._lock, AP._con() as c:
        _table(c)
        if what == "undo":
            c.execute("DELETE FROM li_sent WHERE owner=? AND who=? AND job_id=?", (owner, who, job_id))
        elif what == "sent":
            c.execute("INSERT OR IGNORE INTO li_sent VALUES (?,?,?,?,'',0)", (owner, who, job_id, now))
        elif what == "follow":
            c.execute("UPDATE li_sent SET follow=? WHERE owner=? AND who=? AND job_id=?", (now, owner, who, job_id))
        else:
            c.execute("INSERT OR IGNORE INTO li_sent VALUES (?,?,?,?,'',0)", (owner, who, job_id, now))
            c.execute("UPDATE li_sent SET outcome=? WHERE owner=? AND who=? AND job_id=?", (what, owner, who, job_id))
    AP._log(evt="linkedin_message", job=job_id, what=what)
    return True


# ------------------------------------------------------------------ "FIND THEM NOW": the same AI search (Exa.ai) as for the letters, nothing is sent
def search(owner: str, job_id: str) -> dict:
    from . import autopilot as AP, mailapply as MA, mailrun as MR, people_search as PS
    owner, now = str(owner).lower(), time.time()
    if not AP.full(owner):
        return {"ok": False, "why": "the search is not part of this account"}
    with AP._lock, AP._con() as c:
        _table(c)
        MA._table(c)
        MR._table(c)
        r = c.execute("SELECT * FROM items WHERE job_id=? AND LOWER(owner)=? ORDER BY updated DESC LIMIT 1", (job_id, owner)).fetchone()
        if not r:
            return {"ok": False, "why": "this card was not made by Job Scout, so there is no job to search for. Use the LinkedIn search links"}
        if c.execute("SELECT 1 FROM mail_run WHERE item=? AND state='running'", (r["id"],)).fetchone() or c.execute("SELECT 1 FROM li_search WHERE item=? AND state IN ('waiting', 'running') AND (lease=0 OR lease>?)", (r["id"], now)).fetchone():
            return {"ok": True, "why": "they are being looked up already"}
        off = PS.off(c, now)
        if off:
            return {"ok": False, "why": off}
        c.execute("INSERT OR REPLACE INTO li_search VALUES (?,?,?,'waiting','',0,'')", (r["id"], owner, now))
        AP._event(c, r["id"], r["campaign"], "LINKEDIN: you asked for the people of this job, it is next")
    return {"ok": True, "why": ""}


def take(c, worker: str, owners, now: float) -> dict:
    """The next job whose people he wants, or {}. Called inside the queue's lock. The job's own state is never touched."""
    from . import autopilot as AP
    _table(c)
    c.execute("UPDATE li_search SET state='done', result='the worker stopped, please press again' WHERE state='running' AND lease<?", (now,))
    from . import people_search as PS
    if PS.off(c, now):                                     # the search is down: they wait, instead of "nobody could be proven" for all of them
        return {}
    mine = None if owners is None else [str(o).lower() for o in owners]
    r = next((r for r in c.execute("SELECT s.item, i.owner FROM li_search s JOIN items i ON i.id=s.item WHERE s.state='waiting' AND i.state<>'working' ORDER BY s.ts").fetchall() if AP.full(r["owner"]) and (mine is None or r["owner"].lower() in mine)), None)
    if not r:
        return {}
    c.execute("UPDATE li_search SET state='running', worker=?, lease=? WHERE item=?", (str(worker)[:60], now + LEASE_S, r["item"]))
    return dict(c.execute("SELECT * FROM items WHERE id=?", (r["item"],)).fetchone(), phase="mail", people_only=True)


def holds(c, worker: str, item_id: str, now=None) -> bool:
    _table(c)
    return bool(c.execute("SELECT 1 FROM li_search WHERE item=? AND state='running' AND worker=? AND lease>?", (item_id, str(worker)[:60], now or time.time())).fetchone())


def only_search(worker: str, item_id: str) -> bool:
    from . import autopilot as AP
    with AP._lock, AP._con() as c:
        return holds(c, worker, item_id)


def release(c, worker: str) -> None:
    _table(c)
    c.execute("UPDATE li_search SET state='waiting', worker='', lease=0 WHERE state='running' AND worker=?", (str(worker)[:60],))


def finish(worker: str, item_id: str) -> bool:
    from . import autopilot as AP
    with AP._lock, AP._con() as c:
        if not holds(c, worker, item_id):
            return False
        n = c.execute("SELECT COUNT(*) FROM li_people WHERE item=?", (item_id,)).fetchone()[0]
        c.execute("UPDATE li_search SET state='done', result=? WHERE item=?", ("%d of 3 people found" % n if n else "nobody could be proven, use the LinkedIn search links", item_id))
    return True


def email(owner: str, job_id: str, slot: str) -> dict:
    """HIS BUTTON "Send email to the hiring manager": the letter to this one person with resume and cover letter from his mailbox. No address known yet: the job's letters are next (mailrun.one finds the company and writes to all who had none)."""
    import json
    from . import autopilot as AP, mailapply as MA, mailrun as MR
    owner = str(owner).lower()
    from . import members as MB
    if MB.mail_off(owner):
        return {"ok": False, "why": MB.mail_off(owner)}
    with AP._lock, AP._con() as c:
        MA._table(c)
        it = c.execute("SELECT * FROM items WHERE job_id=? AND LOWER(owner)=? ORDER BY updated DESC LIMIT 1", (job_id, owner)).fetchone()
        r = c.execute("SELECT * FROM mail_people WHERE item=? AND slot=? AND name<>''", (it["id"], slot)).fetchone() if it else None
    if not it:
        return {"ok": False, "why": "this card was not made by Job Scout"}
    if r and r["state"] in ("sent", "unknown", "sending"):
        return {"ok": False, "why": "%s already had the email (%s)" % (r["name"], r["rcpt"])}
    if r and json.loads(r["addrs"] or "[]"):
        no = AP.may_mail(dict(it, handoff=0))
        if no:
            return {"ok": False, "why": "No email: %s" % no}
        from . import rebuild as RB
        old = RB.old_papers(owner, job_id)
        if old:
            return {"ok": False, "why": "its documents are from an old CV (%s)" % old[0]}
        if MA._one(dict(it), slot):
            return {"ok": True, "why": "Sent to %s, %s" % (r["name"], r["rcpt"])}
        with AP._lock, AP._con() as c:
            why = c.execute("SELECT why FROM mail_people WHERE item=? AND slot=?", (it["id"], slot)).fetchone()
        return {"ok": False, "why": "Not sent: %s" % ((why["why"] if why else "") or "no reason was given")}
    got = MR.one(owner, it["id"])
    return dict(got, why=got.get("why") or "The company's email address is looked up now. Everybody of this job who had no email yet gets one, this person too if an address is found.") if got["ok"] else got
