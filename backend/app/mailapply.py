"""APPLY BY EMAIL (2026-12-24, his order): when a form cannot be sent, the application goes out as a mail from HIS mailbox, with
the resume and the cover letter that were written for this job.

  * WHERE TO is arithmetic, never a model. First choice: an address the posting itself gives. Second: jobs@ and info@ at the
    employer's own domain - a guess, and called one everywhere.
  * ONE mail per job, ever. The day limit is GOOGLE'S (support.google.com/a/answer/166852, read 26 Dec 2026): 2,000 messages and 3,000 outside
    recipients in 24 hours. 100 of each stay free for the site's own mails from this mailbox (sign-in codes, alerts), because a mailbox over the limit is
    locked for up to 24 hours. No limit per company (his order).
  * THREE PEOPLE MORE (26 Dec 2026, his order): VP or Head of the field, Head of HR, Director or manager (agent/flows/people_mail.py finds them). One letter
    each, only at the domain that is proven for this employer. A guessed address that comes back gets the next pattern, three at most. The same person gets one
    letter in PERSON_DAYS, whatever number of jobs. Too many coming back stops the guessing: Google locks a mailbox for that.
  * "Applied" is said only for an address from the posting and only after Gmail took the mail (it returns an id). A mail to
    a guessed address stays "Emailed". A mail that comes back takes the word back (`bounce`).
  * EVERY ACCOUNT ITS OWN MAILBOX (28 Dec 2026, members.py): the main account mails from his, a member from the member's own address after a yes, nobody from another's.
    Google's limits, the brake for guessed addresses and "one letter to a person" are counted per mailbox.
Switch: AUTOPILOT_EMAIL_APPLY=0. Sender: AUTOPILOT_EMAIL_FROM, else GMAIL_SENDER (never written here)."""
from __future__ import annotations

import base64
import json
import os
import re
import time

DAY_MAX = int(os.getenv("AUTOPILOT_EMAIL_DAY_MAX", "1900"))       # messages in 24 hours, all kinds together
RCPT_MAX = int(os.getenv("AUTOPILOT_EMAIL_RCPT_MAX", "2900"))     # outside recipients in 24 hours
PERSON_DAYS = int(os.getenv("AUTOPILOT_EMAIL_PERSON_DAYS", "7"))
BACK_MIN, BACK_SHARE = 8, 0.2                                     # so many guessed addresses came back in a week, and this share: stop guessing
SLOTS = ("VP", "HR", "MANAGER")
COMPANY_MAX = int(os.getenv("AUTOPILOT_EMAIL_COMPANY_MAX", "0"))      # in seven days to one domain, 0 = no limit
SUBJECT_MAX = 400
ADDR = re.compile(r"[a-z0-9][a-z0-9._%+-]{0,62}@(?:[a-z0-9-]{1,63}\.)+[a-z]{2,24}", re.I)
GUESSED = ("jobs", "info", "careers", "career", "karriere", "bewerbung", "hr", "recruiting")
# never an application address: robots, lawyers, support desks
NOT_FOR_US = re.compile(r"^(no-?_?reply|do-?not-?reply|noreply|mailer-daemon|postmaster|abuse|privacy|datenschutz|dataprotection|gdpr|dpo|legal|"
                        r"support|help(desk)?|security|press|presse|media|billing|sales|accommodations?|accessibility|disability|eeo|webmaster|compliance|fraud)\b", re.I)
NOT_AN_EMPLOYER = re.compile(r"(^|\.)(greenhouse\.io|lever\.co|ashbyhq\.com|myworkday(jobs)?\.com|workable\.com|workablemail\.com|smartrecruiters\.com|personio\.\w+|"
                             r"recruitee\.com|teamtailor\.com|bamboohr\.com|breezy\.hr|icims\.com|jobvite\.com|rippling\.com|linkedin\.com|indeed\.\w+|glassdoor\.\w+|"
                             r"stepstone\.\w+|xing\.com|arbeitsagentur\.de|jobgether\.com|himalayas\.app|builtin\.com|jobicy\.com|jooble\.\w+|adzuna\.[\w.]+|talent\.com|remoteok\.(com|io)|weworkremotely\.com|remotive\.(com|io)|workingnomads\.\w+|jobsbylevel\.com|wellfound\.com|welcometothejungle\.\w+|otta\.com|example\.(com|org|net)|sentry\.io|w3\.org|schema\.org)$", re.I)
# a form's sample text is nobody (jane@yourcompany.com, 26 Dec 2026); the worker has the same list
SAMPLE = re.compile(r"@(your-?(company|domain|email|name|work|business)|my-?(company|domain)|company(name)?|domain(name)?|email|firma|beispiel|muster(firma)?|sample)\.[a-z.]{2,8}$|^(jane|john|max|erika)(\.?(doe|smith|mustermann))?@|"
                    r"^(name|first\.?last|firstname|vorname|your\.?name|someone|example)@", re.I)
FREE_MAIL = re.compile(r"@(gmail|googlemail|outlook|hotmail|yahoo|gmx|web|t-online|icloud|proton(mail)?|aol)\.", re.I)


def sender() -> str:
    return (os.getenv("AUTOPILOT_EMAIL_FROM", "") or os.getenv("GMAIL_SENDER", "")).strip()


def enabled() -> bool:
    return os.getenv("AUTOPILOT_EMAIL_APPLY", "1") == "1"


def usable(addr: str, guessed: bool = False) -> bool:
    """PURE. May an application go to this address?"""
    a = str(addr or "").strip().lower()
    if not ADDR.fullmatch(a) or SAMPLE.search(a) or NOT_FOR_US.search(a) or NOT_AN_EMPLOYER.search(a.split("@")[1]):
        return False
    return not guessed or (a.split("@")[0] in GUESSED and not FREE_MAIL.search(a))


def job_ref(url: str, title: str = "") -> str:
    """PURE. The posting's own id for the subject, or ''."""
    m = re.search(r"\b(JR[-_ ]?\d{3,}|R[-_]?\d{4,}|REQ[-_ ]?\d{3,})\b", re.sub(r"_", " ", "%s %s" % (title, url)), re.I)
    if m:
        return m.group(1)
    q = re.search(r"[?&](?:gh_jid|jid|jobid|job_id|id|pos_id)=([\w.-]{3,40})", str(url or ""), re.I)
    if q:
        return q.group(1)
    for s in reversed([s for s in str(url or "").split("?")[0].split("/") if s]):
        if re.fullmatch(r"\d{4,20}|[0-9A-F]{8,12}", s):
            return s
        n = re.match(r"(\d{5,20})-", s)
        if n:
            return n.group(1)
    return ""


def _case(app: dict, de: bool) -> str:
    """PURE. THEIR TASK, then his case for it (approach.py). '' when the papers name none: the mail is then the short one."""
    t, p = str((app or {}).get("task") or ""), str((app or {}).get("proof") or "")
    if not t or not p:
        return ""
    if (app or {}).get("gone"):
        return ("in Ihrer Anzeige, die nicht mehr online ist, stand eine Aufgabe, die ich gut kenne: \"%s\"\n\nWas ich daf\u00fcr mitbringe: %s\n\n" if de else
                "Your posting, which is no longer online, named a task I know well: \"%s\"\n\nWhat I bring for it: %s\n\n") % (t, p)
    return ("in Ihrer Anzeige steht eine Aufgabe, die mir am wichtigsten erscheint: \"%s\"\n\nWas ich daf\u00fcr mitbringe: %s\n\n" if de else
            "One task in your posting looks like the most important one to me: \"%s\"\n\nWhat I bring for it: %s\n\n") % (t, p)


def compose(title: str, company: str, url: str, name: str, lang: str = "en", phone: str = "", app: dict | None = None) -> tuple:
    """PURE. (subject, body). Short on purpose: the cover letter is attached."""
    case = _case(app or {}, str(lang or "").lower().startswith("de"))
    late = "" if not (app or {}).get("gone") else (" Die Anzeige ist nicht mehr online. Ich freue mich, wenn Sie mich f\u00fcr diese oder eine \u00e4hnliche Position ber\u00fccksichtigen." if str(lang or "").lower().startswith("de") else
                                                   " The posting is no longer online. I would be glad to be considered for this position or a similar one.")
    ref = job_ref(url, title)
    subject = lambda s: s + ": " + url if url and len(s) + len(url) + 2 <= SUBJECT_MAX else s  # noqa: E731  a cut link is no link
    end = name + ("\n" + phone if phone else "")
    if str(lang or "").lower().startswith("de"):
        return (subject("Bewerbung als %s%s" % (title, " bei %s" % company if company else "")),
                "Guten Tag,\n\n%s bewerbe ich mich auf die Position \"%s\"%s%s.%s\n\nMein Lebenslauf und mein Anschreiben liegen bei. "
                "Die Stellenanzeige: %s\n\nIch freue mich auf Ihre Rückmeldung. Falls Sie nicht zuständig sind, leiten Sie diese E-Mail bitte an "
                "die Personalabteilung weiter.\n\nMit freundlichen Grüßen\n%s" % (case + "Deshalb" if case else "hiermit", title, " bei %s" % company if company else "", " (Referenz %s)" % ref if ref else "", late, url, end))
    return (subject("Application to position of %s%s" % (title, " at %s" % company if company else "")),
            "Dear Hiring Manager,\n\n%sI would like to apply for the position of %s%s%s.%s\n\nMy resume and my cover letter are attached. "
            "The job posting: %s\n\nI look forward to hearing from you. If you are not the right contact, please forward this email to "
            "your recruiting team.\n\nKind regards\n%s" % (case, title, " at %s" % company if company else "", " (ref. %s)" % ref if ref else "", late, url, end))


def compose_person(title: str, company: str, url: str, name: str, who: str, role: str, slot: str, lang: str = "en", phone: str = "", app: dict | None = None) -> tuple:
    """PURE. (subject, body) to one named person. It says who writes, why to them, and that one word ends it. With a task: their problem first, and ONE question that a line answers."""
    de = str(lang or "").lower().startswith("de")
    case = _case(app or {}, de)
    ask = "" if not case else (("Woran messen Sie nach einem Jahr, dass die Besetzung ein Erfolg war?" if slot == "HR" else "Ist das die gr\u00f6\u00dfte Herausforderung dieser Position, oder dr\u00e4ngt etwas anderes mehr?") + " Eine Zeile gen\u00fcgt, dann antworte ich genau darauf.\n\n" if de else
                               ("How will you know after a year that this hire was a success?" if slot == "HR" else "Is this the biggest challenge of the position, or is something else more pressing?") + " One line is enough, and I will answer exactly that.\n\n")
    if (app or {}).get("gone"):
        ask = ("Die Anzeige ist nicht mehr online. Ist die Stelle besetzt, oder ist etwas \u00c4hnliches geplant? Eine Zeile gen\u00fcgt.\n\n" if de else "The posting is no longer online. Is the position filled, or is something similar planned? One line is enough.\n\n")
    ref, end = job_ref(url, title), name + ("\n" + phone if phone else "")
    subject = compose(title, company, url, name, lang)[0]
    if str(lang or "").lower().startswith("de"):
        why = "Sie verantworten bei %s das Thema Personal" % company if slot == "HR" else "Als %s sind Sie nach meinem Verst\u00e4ndnis nah an dieser Stelle" % role
        return subject, ("Guten Tag %s,\n\n%s bewerbe mich auf die Position \"%s\" bei %s%s. %s, deshalb wende ich mich direkt an Sie.\n\n%sMein Lebenslauf und mein Anschreiben liegen bei. Die Stellenanzeige: %s\n\n"
                         "Falls jemand anderes zust\u00e4ndig ist, freue ich mich, wenn Sie die E-Mail weiterleiten. M\u00f6chten Sie keine Nachricht mehr von mir, gen\u00fcgt eine kurze Antwort.\n\nMit freundlichen Gr\u00fc\u00dfen\n%s"
                         % (who, case + "Ich" if case else "ich", title, company, " (Referenz %s)" % ref if ref else "", why, ask, url, end))
    why = "You look after hiring at %s" % company if slot == "HR" else "As %s you are, as far as I can see, close to this role" % role
    return subject, ("Dear %s,\n\n%sI am applying for the position of %s at %s%s. %s, so I am writing to you directly.\n\n%sMy resume and my cover letter are attached. The job posting: %s\n\n"
                     "If a colleague is in charge, I would be grateful if you could forward this email. If you prefer not to hear from me again, a short reply is enough.\n\nKind regards\n%s"
                     % (who, case, title, company, " (ref. %s)" % ref if ref else "", why, ask, url, end))


def label(slot: str, role: str = "") -> str:
    """PURE. His abbreviations."""
    if slot == "VP":
        return "email2VP" if re.search(r"\b(s?vp|evp|vice president|chief|c[tio]o|ciso)\b", role or "", re.I) else "email2Head"
    return {"HR": "email2HR", "MANAGER": "email2Manager"}.get(slot, "email2" + slot)


def _table(c):
    c.execute("CREATE TABLE IF NOT EXISTS mail_people(item TEXT, slot TEXT, name TEXT, role TEXT, source TEXT, addrs TEXT, idx INTEGER, rcpt TEXT, ts REAL, state TEXT, msg_id TEXT, why TEXT, sign TEXT, PRIMARY KEY(item, slot))")
    c.execute("CREATE TABLE IF NOT EXISTS mail_letters(item TEXT, ts REAL, label TEXT, rcpt TEXT, name TEXT, subject TEXT, body TEXT, files TEXT, state TEXT, msg_id TEXT, why TEXT, back TEXT DEFAULT '')")
    c.execute("CREATE TABLE IF NOT EXISTS mail_lost(item TEXT, addr TEXT, ts REAL, PRIMARY KEY(item, addr))")
    c.execute("CREATE TABLE IF NOT EXISTS mail_apply(item TEXT PRIMARY KEY, ts REAL, rcpt TEXT, domain TEXT, guessed INTEGER, msg_id TEXT, state TEXT)")


class NotSent(RuntimeError):
    """Google refused before the mail left: nothing was sent, for certain."""


def _from(raw: bytes) -> str:
    """The mailbox a finished mail leaves from: its own From line, so the two can never differ."""
    from email import message_from_bytes
    from email.utils import parseaddr
    return parseaddr(str(message_from_bytes(raw)["From"] or ""))[1]


def leave(owner: str, raw: bytes) -> str:
    """THE ROAD A MAIL TAKES IS THE ROAD OF ITS ACCOUNT (members.route), never the one its From line asks for."""
    from . import mailconnect, members
    w = members.route(owner)
    if w in mailconnect.P:
        return mailconnect.send(owner, raw)
    if w != "workspace" or _from(raw).lower() != members.mailbox(owner).lower():
        raise NotSent("this account has no mailbox it may send from")
    return _gmail_send(raw)


def _gmail_send(raw: bytes) -> str:
    """-> Gmail's message id. Raises on anything but a 2xx: no id, no claim."""
    import requests
    from . import members
    box = _from(raw)
    from google.auth.transport.requests import Request as GRequest
    from google.oauth2 import service_account
    info = json.loads(base64.b64decode(os.environ.get("GMAIL_SA_B64", "")))
    creds = service_account.Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/gmail.send"], subject=box)
    try:
        creds.refresh(GRequest())
    except Exception as e:
        members.note(box, False, members.why_refused(e))
        raise NotSent("%s: %s" % (box, members.why_refused(e)))
    r = requests.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                      headers={"Authorization": "Bearer " + creds.token, "Content-Type": "application/json"},
                      json={"raw": base64.urlsafe_b64encode(raw).decode()}, timeout=30)
    if not 200 <= r.status_code < 300:
        raise RuntimeError("Gmail said HTTP %s: %s" % (r.status_code, r.text[:120]))
    mid = str((r.json() or {}).get("id") or "")
    if not mid:
        raise RuntimeError("Gmail returned no message id")
    return mid


def _tel(man: dict, phone: str) -> str:
    """The number under a mail is the one on the papers: his US one for a US job (28 Dec 2026)."""
    return "WhatsApp " + man["whatsapp"] if man.get("whatsapp") else phone


def documents(owner: str, job_id: str) -> tuple:
    """([(name, bytes)], manifest): the PDFs of THIS job, resume first. Both or nothing."""
    from . import electronic as EL
    d = EL.job_dir(owner, job_id)
    with open(os.path.join(d, "job.json"), encoding="utf-8") as fh:
        man = json.load(fh) or {}
    out = []
    for pre in ("resume_", "cover_letter_"):
        f = next((os.path.basename(str(x)) for x in man.get("files") or [] if os.path.basename(str(x)).startswith(pre) and str(x).endswith(".pdf")), "")
        if not f:
            raise FileNotFoundError("no %s pdf for this job" % pre.strip("_"))
        with open(os.path.join(d, f), "rb") as fh:
            out.append((f, fh.read()))
    try:                                                     # what the mail says about their task: read from the letter that is attached
        from . import approach
        with open(os.path.join(d, "tailored.json"), encoding="utf-8") as fh:
            cover = (json.load(fh) or {}).get("cover") or {}
        if not man.get("approach"):                          # papers from before 26 Dec 2026: the task is read now, from the posting on the card
            from . import tracker
            man["approach"] = approach.late(tracker.get(job_id) or {})
        man["mail_case"] = approach.of(man, cover)
    except Exception as e:
        print(json.dumps({"service": "jhw-web", "evt": "mail_case", "err": type(e).__name__}), flush=True)
    return out, man


def _of(owner: str) -> str:
    """SQL: only the mails of this account's mailbox. '' as owner = the main one: everything that is not a member's."""
    from . import members
    q = lambda xs: ",".join("'%s'" % str(x).replace("'", "''") for x in xs)  # noqa: E731
    if members.own_box(owner):
        return " AND item IN (SELECT id FROM items WHERE LOWER(owner)=%s)" % q([str(owner).lower()])
    from . import mailconnect
    ms = sorted({m for m in list(members.listed()) + mailconnect.owners() if members.own_box(m)})
    return " AND item NOT IN (SELECT id FROM items WHERE LOWER(owner) IN (%s))" % q(ms) if ms else ""


def _room(c, now: float, more: int = 1, owner: str = "") -> bool:
    """Is there room under Google's two daily limits of this mailbox, general mails and letters to people together?"""
    w = _of(owner)
    g = c.execute("SELECT COUNT(*), COALESCE(SUM(1 + LENGTH(rcpt) - LENGTH(REPLACE(rcpt, ',', ''))), 0) FROM mail_apply WHERE ts>? AND state<>'failed'" + w, (now - 86400,)).fetchone()
    p = c.execute("SELECT COALESCE(SUM(idx + 1), 0) FROM mail_people WHERE ts>? AND state IN ('sent', 'bounced', 'unknown', 'sending', 'yours')" + w, (now - 86400,)).fetchone()[0]
    from . import mailconnect, members
    if owner and members.route(owner) not in ("workspace", ""):          # a private mailbox: far under what Google or Microsoft allow
        return g[1] + p + more <= mailconnect.DAY_MAX
    return g[0] + p + 1 <= DAY_MAX and g[1] + p + more <= RCPT_MAX


def _keep(c, item_id: str, label_: str, to: str, name: str, subject: str, body: str, files: list, state: str, mid: str, why: str, now: float) -> None:
    """WHAT WAS REALLY SENT (27 Dec 2026, his order): every letter as Gmail got it, for the job's own screen."""
    c.execute("DELETE FROM mail_letters WHERE ts<?", (now - 90 * 86400,))
    c.execute("INSERT INTO mail_letters VALUES (?,?,?,?,?,?,?,?,?,?,?,'')", (item_id, now, label_, to, name, subject[:SUBJECT_MAX], body, json.dumps([[f, len(d)] for f, d in files]), state, mid, why))


def guess_brake(c, now: float, owner: str = "") -> str:
    """'' or why no more addresses are guessed: too many came back this week."""
    week = c.execute("SELECT COALESCE(SUM(idx + 1), 0), COALESCE(SUM(idx + (state='bounced')), 0) FROM mail_people WHERE ts>? AND state IN ('sent', 'bounced')" + _of(owner), (now - 7 * 86400,)).fetchone()
    return "too many guessed addresses came back this week (%d of %d)" % (week[1], week[0]) if week[1] >= BACK_MIN and week[1] > BACK_SHARE * week[0] else ""


def letters_of(c, item_id: str) -> list:
    """Every mail of one job, oldest first, with its text. A mail from before 27 Dec 2026 has no stored text: Gmail has it, and the link opens it."""
    _table(c)
    from . import members
    who = c.execute("SELECT owner FROM items WHERE id=?", (item_id,)).fetchone()
    box = members.mailbox(who["owner"]) if who else sender()

    def link(mid):
        return "https://mail.google.com/mail/?authuser=%s#all/%s" % (box, mid) if mid and not mid.startswith(("you-", "ms-")) else ""
    out = [{"ts": r["ts"], "label": r["label"], "to": r["rcpt"], "name": r["name"], "subject": r["subject"], "body": r["body"], "files": ["%s (%d kB)" % (f, max(1, round(n / 1024))) for f, n in json.loads(r["files"] or "[]")],
            "state": "bounced" if r["back"] and len([x for x in r["back"].split(",") if x]) >= len(r["rcpt"].split(",")) else r["state"], "back": r["back"], "why": r["why"] or "", "link": link(r["msg_id"]), "id": r["msg_id"]}
           for r in c.execute("SELECT * FROM mail_letters WHERE item=? ORDER BY ts", (item_id,))]
    have = {x["id"] for x in out if x["id"]}
    g = c.execute("SELECT * FROM mail_apply WHERE item=?", (item_id,)).fetchone()
    old = [dict(ts=g["ts"], label="general address", to=g["rcpt"], name="", state=g["state"], id=g["msg_id"])] if g else []
    old += [dict(ts=r["ts"], label=label(r["slot"], r["role"]), to=r["rcpt"], name="%s, %s" % (r["name"], r["role"]), state=r["state"], id=r["msg_id"]) for r in c.execute("SELECT * FROM mail_people WHERE item=? AND name<>''", (item_id,))]
    for x in old:
        if x["id"] and x["id"] not in have:
            out.append(dict(x, subject="", body="", files=[], back="", why="the text was not stored at that time, Gmail has it", link=link(x["id"])))
    return sorted(out, key=lambda x: x["ts"] or 0)


def _message(subject: str, body: str, to: str, files: list, box: str = "") -> bytes:
    import email.policy
    from email.message import EmailMessage
    m = EmailMessage(policy=email.policy.SMTP.clone(max_line_length=990))      # a folded link in the subject got a space in front
    m["Subject"], m["From"], m["To"] = re.sub(r"[\r\n]+", " ", subject)[:SUBJECT_MAX], box or sender(), to
    m.set_content(body)
    for fn, data in files:
        m.add_attachment(data, maintype="application", subtype="pdf", filename=fn)
    return m.as_bytes()


def _deliver(raw: bytes, mail=None, owner: str = "") -> tuple:
    """(Gmail's id, state, why). A timeout is UNKNOWN: Gmail may have it. Only its own refusal allows a second try. "yours" = written, and the person presses Send themselves."""
    from . import mailconnect, members
    if owner and members.route(owner) == mailconnect.SELF:
        import uuid
        return "you-" + uuid.uuid4().hex[:12], "yours", ""
    try:
        return (mail or (lambda r: leave(owner, r)))(raw), "sent", ""
    except Exception as e:
        return "", ("failed" if isinstance(e, NotSent) or re.search(r"(Gmail|Outlook) said HTTP", str(e)) else "unknown"), "%s: %s" % (type(e).__name__, str(e)[:160])


def _one(item: dict, slot: str, mail=None, docs=None, now=None) -> bool:
    """The letter to one person, to the address the row stands at. The row is written before the mail leaves."""
    from . import autopilot as AP
    now = now or time.time()
    from . import members
    owner = str(item.get("owner") or "").lower()
    if members.mail_off(owner):
        return False
    if AP.may_mail(item):                                   # also the next address after one that came back: the job may be rejected by now
        return False
    with AP._lock, AP._con() as c:
        _table(c)
        r = c.execute("SELECT * FROM mail_people WHERE item=? AND slot=?", (item["id"], slot)).fetchone()
        r = dict(r) if r else {}
        if not r or not r.get("addrs"):
            return False
        to = json.loads(r["addrs"])[int(r["idx"])]
        no = ""
        if not _room(c, now, owner=owner):
            no = "the limit of %d mails a day is reached" % DAY_MAX
        elif c.execute("SELECT 1 FROM mail_people WHERE rcpt=? AND ts>? AND state IN ('sent', 'unknown', 'yours') AND NOT (item=? AND slot=?) AND item NOT IN (SELECT id FROM items WHERE LOWER(owner) NOT IN (%s))" % ",".join("?" * len(members.same_person(owner))), [to, now - PERSON_DAYS * 86400, item["id"], slot] + members.same_person(owner)).fetchone():
            no = "had a letter from you in the last %d days" % PERSON_DAYS
        c.execute("UPDATE mail_people SET rcpt=?, ts=?, state=?, why=? WHERE item=? AND slot=?", (to, now, "skipped" if no else "sending", no, item["id"], slot))
    if no:
        return False
    sign = json.loads(r.get("sign") or "{}")
    try:
        files, man = (docs or documents)(str(item.get("owner") or "").lower(), item.get("job_id") or "")
        company = str((man.get("jd") or {}).get("company") or item.get("company", ""))
        subject, body = compose_person(item.get("title", ""), company, item.get("url", ""), sign.get("name", ""), r["name"], r["role"], slot, man.get("language") or "en", _tel(man, sign.get("phone", "")), dict(man.get("mail_case") or {}, gone=bool(sign.get("gone"))))
        mid, st, why = _deliver(_message(subject, body, to, files, members.mailbox(owner)), mail, owner)
    except Exception as e:
        mid, st, why, subject, body, files = "", "failed", "the documents could not be read (%s)" % type(e).__name__, "", "", []
    with AP._lock, AP._con() as c:
        _keep(c, item["id"], label(slot, r["role"]), to, "%s, %s" % (r["name"], r["role"]), subject, body, files, st, mid, why, now)
        c.execute("UPDATE mail_people SET state=?, msg_id=?, why=? WHERE item=? AND slot=?", (st, mid, why, item["id"], slot))
        AP._event(c, item["id"], item.get("campaign", ""), "ALT EMAIL WRITTEN %s to %s (%s), you press Send" % (label(slot, r["role"]), r["name"], to) if st == "yours" else "ALT EMAIL SENT %s to %s (%s), guessed address %s" % (label(slot, r["role"]), r["name"], r["role"], to) if mid else "ALT EMAIL not sent, %s: %s" % (label(slot, r["role"]), why))
    AP._log(evt="autopilot_email_person", item=item["id"], slot=slot, ok=bool(mid))
    return bool(mid)


def send_people(item: dict, people: list, nobody: dict, name: str = "", phone: str = "", mail=None, docs=None, now=None) -> dict:
    """The three letters of one job. Only when the company's own domain is proven (the general mail went there), only at that domain. -> {sent, why}"""
    from . import autopilot as AP
    now = now or time.time()
    owner = str(item.get("owner") or "").lower()
    from . import members
    if not enabled() or (members.route(owner) == "workspace" and not sender()) or not str(name or "").strip():
        return {"sent": 0, "why": "email applications are switched off, or no name to sign with"}
    if members.mail_off(owner):
        return {"sent": 0, "why": members.mail_off(owner)}
    no = AP.may_mail(item)
    if no:
        return {"sent": 0, "why": no}
    with AP._lock, AP._con() as c:
        _table(c)
        g = c.execute("SELECT domain, state FROM mail_apply WHERE item=?", (item["id"],)).fetchone()
        if not g or g["state"] not in ("sent", "bounced", "yours"):
            return {"sent": 0, "why": "the general mail did not go out, so the company's domain is not proven"}
        brake = guess_brake(c, now, owner)
        if brake:
            return {"sent": 0, "why": brake}
        c.execute("DELETE FROM mail_people WHERE ts<?", (now - 90 * 86400,))         # names of strangers are not kept longer than they are needed
        have = {r["slot"] for r in c.execute("SELECT slot FROM mail_people WHERE item=? AND state NOT IN ('nobody', 'failed')", (item["id"],))}      # refused by Gmail = nobody got it
        todo = []
        for p in people or []:
            slot, who, role = str(p.get("slot") or ""), " ".join(str(p.get("name") or "").split())[:80], " ".join(str(p.get("role") or "").split())[:90]
            addrs = [a for a in (str(x).strip().lower() for x in p.get("addresses") or []) if ADDR.fullmatch(a) and a.split("@")[1] == g["domain"]][:3]
            if slot not in SLOTS or slot in have or not addrs or not re.fullmatch(r"[^\W\d_][\w'\u2019. -]{3,79}", who) or not role:
                continue
            c.execute("INSERT OR REPLACE INTO mail_people VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (item["id"], slot, who, role, str(p.get("source") or "")[:200], json.dumps(addrs), 0, addrs[0], now, "waiting", "", "",
                                                                                          json.dumps({"name": name, "phone": phone, "gone": bool(item.get("gone"))})))
            have.add(slot)
            todo.append(slot)
        for slot, why in (nobody or {}).items():
            if slot in SLOTS and slot not in have:
                c.execute("INSERT OR REPLACE INTO mail_people VALUES (?,?,'','','','',0,'',?,'nobody','',?,'')", (item["id"], slot, now, str(why)[:160]))
                AP._event(c, item["id"], item.get("campaign", ""), "ALT EMAIL not sent, %s: %s" % (label(slot), str(why)[:160]))
    return {"sent": sum(_one(item, s, mail, docs, now) for s in todo), "why": ""}


def status_of(c, item_id: str) -> dict:
    """What the page shows for one job: each general address and each person with its state."""
    _table(c)
    g = c.execute("SELECT * FROM mail_apply WHERE item=?", (item_id,)).fetchone()
    lost = [r["addr"] for r in c.execute("SELECT addr FROM mail_lost WHERE item=?", (item_id,))]
    out = [{"label": "%s email" % a.split("@")[0], "to": a, "state": "bounced" if a in lost else str(g["state"]), "name": "", "why": ""} for a in dict.fromkeys([x.strip() for x in (g["rcpt"] if g else "").split(",") if x.strip()] + lost)] if g else []
    for r in c.execute("SELECT * FROM mail_people WHERE item=? ORDER BY CASE slot WHEN 'VP' THEN 0 WHEN 'HR' THEN 1 ELSE 2 END", (item_id,)):
        out.append({"label": label(r["slot"], r["role"]), "to": r["rcpt"], "state": r["state"], "name": "%s, %s" % (r["name"], r["role"]) if r["name"] else "", "why": r["why"] or ""})
    return {"mails": out, "sent": bool(g and g["state"] == "sent") + sum(m["state"] == "sent" for m in out if m["label"].startswith("email2"))}


def send(item: dict, to: list, guessed: bool, name: str = "", phone: str = "", lang: str = "", mail=None, docs=None, now=None) -> dict:
    """{ok, why, to, id}. Never raises. The row is written BEFORE the mail leaves: a crash in between can lose a mail,
    it can never send the same application twice."""
    from . import autopilot as AP
    now = now or time.time()
    owner = str(item.get("owner") or "").lower()
    if not enabled():
        return {"ok": False, "why": "email applications are switched off"}
    from . import members
    if members.mail_off(owner):
        return {"ok": False, "why": members.mail_off(owner)}
    if members.route(owner) == "workspace" and (not sender() or (mail is None and not os.environ.get("GMAIL_SA_B64"))):
        return {"ok": False, "why": "the mail account is not configured"}
    if not str(name or "").strip():
        return {"ok": False, "why": "no name to sign with"}
    rcpt = []
    for a in to or []:
        a = str(a).strip().lower()
        if usable(a, guessed) and a not in rcpt:
            rcpt.append(a)
    rcpt = rcpt[:2]
    if not rcpt:
        return {"ok": False, "why": "no usable address"}
    dom = rcpt[0].split("@")[1]
    no = AP.may_mail(item)
    if no:                                                  # DevOps, SRE and a French job were mailed on 26 Dec although his rules refuse them
        return {"ok": False, "why": no}
    try:
        files, man = (docs or documents)(owner, item.get("job_id") or "")
    except Exception as e:
        return {"ok": False, "why": "the documents could not be read (%s)" % type(e).__name__}
    with AP._lock, AP._con() as c:
        _table(c)
        r = c.execute("SELECT rcpt, state, domain FROM mail_apply WHERE item=?", (item["id"],)).fetchone()
        # ONCE PER EMPLOYER, not once per mistake: omilia.de was a wedding agency, the job is at omilia.com (26 Dec 2026)
        if r and r["state"] != "failed" and r["domain"] == dom:
            return {"ok": False, "why": "the letters are written and wait for your Send" if r["state"] == "yours" else "already emailed to %s" % r["rcpt"]}
        if not _room(c, now, len(rcpt), owner):
            return {"ok": False, "why": "the limit of %d mails a day is reached" % DAY_MAX}
        if COMPANY_MAX and c.execute("SELECT COUNT(*) FROM mail_apply WHERE ts>? AND domain=? AND state<>'failed'" + _of(owner), (now - 7 * 86400, dom)).fetchone()[0] >= COMPANY_MAX:
            return {"ok": False, "why": "%s already got %d mails this week" % (dom, COMPANY_MAX)}
        c.execute("INSERT OR REPLACE INTO mail_apply VALUES (?,?,?,?,?,?,?)", (item["id"], now, ", ".join(rcpt), dom, int(bool(guessed)), "", "sending"))
    company = str((man.get("jd") or {}).get("company") or item.get("company", ""))        # the employer the letter greets, not a link's "wlt"
    subject, body = compose(item.get("title", ""), company, item.get("url", ""), name, lang or man.get("language") or man.get("lang") or "en", _tel(man, phone), dict(man.get("mail_case") or {}, gone=bool(item.get("gone"))))      # the record says "language": every German job got an English mail
    mid, st, why = _deliver(_message(subject, body, ", ".join(rcpt), files, members.mailbox(owner)), mail, owner)
    with AP._lock, AP._con() as c:
        c.execute("UPDATE mail_apply SET msg_id=?, state=? WHERE item=?", (mid, st, item["id"]))
        _keep(c, item["id"], "general address", ", ".join(rcpt), "", subject, body, files, st, mid, why, now)
        AP._event(c, item["id"], item.get("campaign", ""), "ALT EMAIL WRITTEN to %s, you press Send" % ", ".join(rcpt) if st == "yours" else ("ALT EMAIL SENT to %s (%s): %s - %s" % (
            ", ".join(rcpt), "guessed address" if guessed else "address in the posting", item.get("title", ""), item.get("company", ""))) if mid else "ALT EMAIL not sent: %s" % why)
    AP._log(evt="autopilot_email", item=item["id"], domain=dom, guessed=bool(guessed), ok=bool(mid))
    return {"ok": bool(mid), "why": why, "to": rcpt, "id": mid, "yours": st == "yours"}


def sent_by_hand(owner: str, item_id: str, to: str) -> bool:
    """The person sent this letter from their own mail program: "yours" becomes "sent". Only their own job, only a letter that waits."""
    from . import autopilot as AP
    owner, to = str(owner or "").strip().lower(), ", ".join(x.strip().lower() for x in str(to or "").split(",") if x.strip())
    with AP._lock, AP._con() as c:
        _table(c)
        it = c.execute("SELECT campaign FROM items WHERE id=? AND LOWER(owner)=?", (item_id, owner)).fetchone()
        if not it or not to:
            return False
        n = sum(c.execute("UPDATE %s SET state='sent' WHERE item=? AND rcpt=? AND state='yours'" % t, (item_id, to)).rowcount for t in ("mail_apply", "mail_people"))
        c.execute("UPDATE mail_letters SET state='sent' WHERE item=? AND rcpt=? AND state='yours'", (item_id, to))
        if n:
            AP._event(c, item_id, it["campaign"], "ALT EMAIL SENT by you to %s" % to)
    return bool(n)


def _person_back(back: set, mail=None, docs=None, box: str = "") -> str:
    """A guessed address of a person came back: the next pattern gets the letter, or the person is given up."""
    from . import autopilot as AP
    with AP._lock, AP._con() as c:
        _table(c)
        r = next((dict(r) for r in c.execute("SELECT * FROM mail_people WHERE state='sent' AND ts>? ORDER BY ts DESC", (time.time() - 14 * 86400,)).fetchall() if r["rcpt"] in back and _left(c, r["item"], box)), None)
        if not r:
            return ""
        more = int(r["idx"]) + 1 < len(json.loads(r["addrs"] or "[]"))
        from . import mailcare
        who = c.execute("SELECT owner FROM items WHERE id=?", (r["item"],)).fetchone()
        end = mailcare.hopeless(c, r["rcpt"].split("@")[1], time.time(), who["owner"] if who else "") if more else ""
        more = more and not end
        c.execute("UPDATE mail_letters SET back=? WHERE item=? AND rcpt=?", (r["rcpt"], r["item"], r["rcpt"]))
        c.execute("UPDATE mail_people SET state=?, idx=?, why=? WHERE item=? AND slot=?", ("waiting" if more else "bounced", int(r["idx"]) + (1 if more else 0), end or "%s does not exist" % r["rcpt"], r["item"], r["slot"]))
        it = c.execute("SELECT * FROM items WHERE id=?", (r["item"],)).fetchone()
        AP._event(c, r["item"], it["campaign"] if it else "", "ALT EMAIL CAME BACK, %s: %s%s" % (label(r["slot"], r["role"]), r["rcpt"], ", the next spelling is tried" if more else ", " + (end or "no spelling left")))
    if more and it:
        _one(dict(it), r["slot"], mail, docs)
    return r["item"]


def late(now=None, mail=None, docs=None, most: int = 10) -> int:
    """31 Dec 2026, "there are few that not all emails were sent": somebody responsible for two of his jobs gets one letter a week, and the second letter was dropped for ever. Now it goes out when the week is over, while the job
    is still open. Three letters to one person in 30 days are the end. -> how many left."""
    from . import autopilot as AP, rebuild as RB, tracker as T
    now, n, seen = now or time.time(), 0, set()
    if not enabled():
        return 0
    with AP._lock, AP._con() as c:
        _table(c)
        rows = [dict(r) for r in c.execute("SELECT p.item, p.slot, p.rcpt FROM mail_people p JOIN items i ON i.id=p.item WHERE p.state='skipped' AND p.why LIKE 'had a letter from you%' AND p.ts>? AND i.state IN ('qualified', 'hold', 'failed', 'needs_human', 'applied') "
                                           "AND NOT EXISTS (SELECT 1 FROM mail_people x WHERE x.rcpt=p.rcpt AND x.state IN ('sent', 'unknown', 'sending', 'yours') AND x.ts>?) ORDER BY p.ts", (now - 30 * 86400, now - PERSON_DAYS * 86400))]
        full = {r[0] for r in c.execute("SELECT rcpt FROM mail_letters WHERE ts>? GROUP BY rcpt HAVING COUNT(*)>=3", (now - 30 * 86400,))}
    for r in rows:
        if n >= most:
            break
        if r["rcpt"] in seen or r["rcpt"] in full:
            continue
        it = AP.item_owner(r["item"]) or {}
        owner, jid = str(it.get("owner") or "").lower(), it.get("job_id") or ""
        card = T.get(jid) if jid else {}
        with AP._lock, AP._con() as c:
            brake = guess_brake(c, now, owner)
        if brake or not card or T.canon_stage(card.get("stage") or "tailored") not in ("tailored", "applied") or RB.old_papers(owner, jid):
            continue
        seen.add(r["rcpt"])
        n += bool(_one(it, r["slot"], mail, docs, now))
    if n:
        AP._log(evt="mail_late", sent=n)
    return n


def _left(c, item_id: str, box: str) -> bool:
    """Did this job's mail leave from the mailbox the answer came to? Two people may write to the same address."""
    from . import members
    r = c.execute("SELECT owner FROM items WHERE id=?", (item_id,)).fetchone() if box else None
    if not r:
        return True
    return members.mailbox(r["owner"]) == box.lower() if members.own_box(r["owner"]) else box.lower() in _shared()


def _shared() -> list:
    from . import gmail_read
    return [b.lower() for b in gmail_read.BOXES]


def bounce(msg: dict, mail=None, docs=None) -> str:
    """A mail that came back: the job it was for is no longer 'applied' / 'emailed'. -> the item id, '' when it is not ours."""
    if not re.search(r"mailer-daemon|postmaster", str(msg.get("from") or ""), re.I):
        return ""
    text = "%s %s %s" % (msg.get("subject") or "", msg.get("snippet") or "", msg.get("body") or "")
    if not re.search(r"not (be )?(delivered|found)|undeliver|unzustellbar|delivery (status|has failed|incomplete)|failure|address couldn|permanent fatal error", text, re.I):
        return ""
    if re.search(r"mailbox (is |was )?(full|over quota)|quota exceeded", text, re.I):
        return ""                                       # the address exists: a full mailbox is no wrong spelling
    back = {a.lower() for a in ADDR.findall(text)}
    from . import autopilot as AP
    box = str(msg.get("box") or "")
    hit = _person_back(back, mail, docs, box)
    if hit:
        return hit
    with AP._lock, AP._con() as c:
        _table(c)
        for r in c.execute("SELECT * FROM mail_apply WHERE state='sent' AND ts>? ORDER BY ts DESC", (time.time() - 14 * 86400,)).fetchall():
            rcpt = [x.strip() for x in r["rcpt"].split(",")]
            left = [a for a in rcpt if a not in back]
            if len(left) == len(rcpt) or not _left(c, r["item"], box):
                continue
            c.executemany("INSERT OR REPLACE INTO mail_lost VALUES (?,?,?)", [(r["item"], a, time.time()) for a in rcpt if a in back])
            c.execute("UPDATE mail_letters SET back=(CASE WHEN back='' THEN '' ELSE back || ',' END) || ? WHERE item=? AND msg_id=?", (",".join(a for a in rcpt if a in back), r["item"], r["msg_id"]))
            if left:                                    # jobs@ does not exist, info@ took it: still emailed
                c.execute("UPDATE mail_apply SET rcpt=? WHERE item=?", (", ".join(left), r["item"]))
                return ""
            c.execute("UPDATE mail_apply SET state='bounced' WHERE item=?", (r["item"],))
            it = c.execute("SELECT * FROM items WHERE id=?", (r["item"],)).fetchone()
            if it and it["state"] in ("applied", "hold") and re.search(r"(?i)email", it["why"] or ""):
                c.execute("UPDATE items SET state='hold', why=?, updated=? WHERE id=?",
                          ("The email came back: %s does not take mail" % r["rcpt"], int(time.time()), r["item"]))
                AP._event(c, r["item"], it["campaign"], "ALT EMAIL CAME BACK: %s" % r["rcpt"])
            return r["item"]
    return ""


SHOWN = ("sent", "bounced", "yours")                              # what the page lists: mails Gmail took, also the ones that came back


def tag(row) -> dict:
    """PURE. What a job's row shows about its mail."""
    return {"to": str(row["rcpt"] or ""), "guessed": bool(row["guessed"]), "state": str(row["state"] or ""), "ts": row["ts"]}


def log_text(now=None, owner: str = "") -> str:
    """The "Alt email sent" log: every mail with its address and state, then every job that got none and why. A failed read says so."""
    from . import autopilot as AP

    def t(x):
        return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(float(x or 0)))
    try:
        with AP._lock, AP._con() as c:
            _table(c)
            ppl: dict = {}
            for r in c.execute("SELECT m.* FROM mail_people m LEFT JOIN items i ON i.id=m.item WHERE (?='' OR LOWER(i.owner)=?) ORDER BY m.ts", (owner, owner)):
                ppl.setdefault(r["item"], []).append(dict(r, back=r["idx"] + (r["state"] == "bounced")))
            lost: dict = {}
            for r in c.execute("SELECT item, addr FROM mail_lost"):
                lost.setdefault(r["item"], []).append(r["addr"])
            rows = [dict(r) for r in c.execute("SELECT m.*, i.title, i.company, i.url FROM mail_apply m LEFT JOIN items i ON i.id=m.item WHERE (?='' OR LOWER(i.owner)=?) ORDER BY m.ts", (owner, owner))]
            no = [dict(r) for r in c.execute("SELECT e.ts, e.item, e.line, i.title, i.company FROM events e LEFT JOIN items i ON i.id=e.item "
                                             "WHERE (e.line LIKE 'ALT EMAIL not %' OR e.line LIKE 'ALT EMAIL CAME BACK%') AND (?='' OR LOWER(i.owner)=?) ORDER BY e.ts DESC LIMIT 500", (owner, owner))][::-1]
    except Exception as e:
        return "the mails could not be read: %s\n" % type(e).__name__
    word = {"nobody": "NOBODY FOUND", "skipped": "NOT SENT", "waiting": "WAITING", "sent": "SENT", "bounced": "CAME BACK", "failed": "REFUSED BY GMAIL", "yours": "YOU PRESS SEND", "unknown": "NOT KNOWN IF SENT", "sending": "NOT KNOWN IF SENT"}
    n = {s: sum(r["state"] == s for r in rows) for s in ("sent", "bounced")}
    out = ["ALT EMAIL SENT: applications that went to the company by email. Every qualified job gets its emails first, its form comes after",
           "%s UTC   sent %d, came back %d   (limit: %d in 24 hours, %s to one company)   switch: %s" % (
               t(now or time.time()), n["sent"] + n["bounced"], n["bounced"], DAY_MAX, "%d a week" % COMPANY_MAX if COMPANY_MAX else "no limit", "on" if enabled() else "OFF"), ""]
    flat = [p for v in ppl.values() for p in v]
    out[2:2] = ["people: " + ", ".join("%s sent %d" % (k, sum(label(p["slot"], p["role"]) == k and p["state"] == "sent" for p in flat)) for k in ("email2VP", "email2Head", "email2HR", "email2Manager"))
                + ", guessed addresses that came back %d" % sum(p["back"] for p in flat)]

    def under(i):
        return "".join("\n                       came back: " + a for a in lost.get(i, [])) + "".join("\n                       %-13s %-17s %s%s" % (
            label(p["slot"], p["role"]), word.get(p["state"], p["state"]), "%s, %s, %s" % (p["name"], p["role"], p["rcpt"]) if p["name"] else "", "  (%s)" % p["why"] if p["why"] else "") for p in ppl.get(i, []))
    for r in rows:
        r["url"] = (r["url"] or "") + under(r["item"]) if not r["msg_id"] else r["url"]
        r["msg_id"] = (r["msg_id"] + under(r["item"])) if r["msg_id"] else ""
    out += ["%s  %-17s to %s  (%s)  %s - %s  %s%s" % (t(r["ts"]), word.get(r["state"], r["state"]), r["rcpt"], "guessed" if r["guessed"] else "from the posting",
                                                      r["title"] or r["item"], r["company"] or "", r["url"] or "", "  gmail id " + r["msg_id"] if r["msg_id"] else "") for r in rows] or ["no mail yet"]
    out += ["", "NOT SENT, AND WHY (newest 500)"]
    out += ["%s  %s - %s  %s" % (t(r["ts"]), r["title"] or r["item"], r["company"] or "", r["line"]) for r in no] or ["nothing"]
    return "\n".join(out) + "\n"


def _selftest() -> int:
    bad = []

    def ck(c, m, d=""):
        print(("  ok   " if c else "  FAIL ") + m + (("  - %s" % (d,)) if d and not c else ""))
        if not c:
            bad.append(m)
    ck(usable("bewerbung@acme.test") and usable("a.muster@acme.test") and usable("jobs@acme.test", True), "an employer's address is usable")
    ck(not any(usable(a) for a in ("noreply@acme.test", "datenschutz@acme.test", "support@acme.test", "x@greenhouse.io", "a@example.com", "accommodations@acme.test", "nope")),
       "robots, privacy, support, the ATS itself: never")
    ck(not usable("a.muster@acme.test", True) and not usable("info@gmail.com", True), "a GUESS is only jobs@ / info@ and the like, never a person, never a free mailbox")
    ck(job_ref("https://jobs.smartrecruiters.com/acme/744000167364111") == "744000167364111"
       and job_ref("https://acme.wd3.myworkdayjobs.com/a/job/UK/Manager_JR166000") == "JR166000" and job_ref("https://acme.test/career/pm") == "", "the posting's own id")
    s, b = compose("Projektleiter", "Acme GmbH", "https://acme.test/1", "Eva Example", "de")
    ck(s == "Bewerbung als Projektleiter bei Acme GmbH: https://acme.test/1" and "Mit freundlichen Grüßen\nEva Example" in b, "a German posting gets a German mail")
    s, b = compose("Implementation Manager", "Acme", "https://acme.wd3.myworkdayjobs.com/c/job/X/Implementation-Manager_R261001200-1", "Eva Example")
    ck(s == "Application to position of Implementation Manager at Acme: https://acme.wd3.myworkdayjobs.com/c/job/X/Implementation-Manager_R261001200-1" and "R261001200" in b, "the subject names the position, the company and the link", s)
    ck(compose("PM", "Acme", "https://acme.test/" + "x" * 500, "E")[0] == "Application to position of PM at Acme", "a link that does not fit is left out of the subject, never cut")
    ck(DAY_MAX <= 1900 and RCPT_MAX <= 2900 and COMPANY_MAX == 0, "below Google's own ceiling: 2,000 messages, 3,000 outside recipients")
    s, b = compose_person("Program Manager", "Acme", "https://acme.test/1", "Eva Example", "Tom Test", "VP Delivery", "VP")
    ck(b.startswith("Dear Tom Test,") and "As VP Delivery" in b and "a short reply is enough" in b and s.startswith("Application to position"), "a letter to one person")
    ck([label("VP", "VP Delivery"), label("VP", "Head of PMO"), label("HR"), label("MANAGER")] == ["email2VP", "email2Head", "email2HR", "email2Manager"], "his abbreviations")
    print("mailapply selftest: %d check(s) failed" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(_selftest())
