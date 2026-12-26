"""APPLY BY EMAIL (2026-12-24, his order): when a form cannot be sent, the application goes out as a mail from HIS mailbox, with
the resume and the cover letter that were written for this job.

  * WHERE TO is arithmetic, never a model. First choice: an address the posting itself gives. Second: jobs@ and info@ at the
    employer's own domain - a guess, and called one everywhere.
  * ONE mail per job, ever. The day limit is GOOGLE'S (support.google.com/a/answer/166852, read 26 Dec 2026): 2,000 messages and 3,000 outside
    recipients in 24 hours. A guess goes to two addresses, so 1,500 mails is the ceiling; 100 stay free for the site's own mails from this mailbox
    (sign-in codes, alerts), because a mailbox over the limit is locked for up to 24 hours. No limit per company (his order).
  * "Applied" is said only for an address from the posting and only after Gmail took the mail (it returns an id). A mail to
    a guessed address stays "Emailed". A mail that comes back takes the word back (`bounce`).
  * His account only: the sender is his mailbox. Nobody else's application is ever sent from it.
Switch: AUTOPILOT_EMAIL_APPLY=0. Sender: AUTOPILOT_EMAIL_FROM, else GMAIL_SENDER (never written here)."""
from __future__ import annotations

import base64
import json
import os
import re
import time

DAY_MAX = int(os.getenv("AUTOPILOT_EMAIL_DAY_MAX", "1400"))
COMPANY_MAX = int(os.getenv("AUTOPILOT_EMAIL_COMPANY_MAX", "0"))      # in seven days to one domain, 0 = no limit
SUBJECT_MAX = 400
ADDR = re.compile(r"[a-z0-9][a-z0-9._%+-]{0,62}@(?:[a-z0-9-]{1,63}\.)+[a-z]{2,24}", re.I)
GUESSED = ("jobs", "info", "careers", "career", "karriere", "bewerbung", "hr", "recruiting")
# never an application address: robots, lawyers, support desks
NOT_FOR_US = re.compile(r"^(no-?_?reply|do-?not-?reply|noreply|mailer-daemon|postmaster|abuse|privacy|datenschutz|dataprotection|gdpr|dpo|legal|"
                        r"support|help(desk)?|security|press|presse|media|billing|sales|accommodations?|accessibility|disability|eeo|webmaster|compliance|fraud)\b", re.I)
NOT_AN_EMPLOYER = re.compile(r"(^|\.)(greenhouse\.io|lever\.co|ashbyhq\.com|myworkday(jobs)?\.com|workable\.com|workablemail\.com|smartrecruiters\.com|personio\.\w+|"
                             r"recruitee\.com|teamtailor\.com|bamboohr\.com|breezy\.hr|icims\.com|jobvite\.com|rippling\.com|linkedin\.com|indeed\.\w+|glassdoor\.\w+|"
                             r"stepstone\.\w+|xing\.com|arbeitsagentur\.de|jobgether\.com|himalayas\.app|builtin\.com|example\.(com|org|net)|sentry\.io|w3\.org|schema\.org)$", re.I)
FREE_MAIL = re.compile(r"@(gmail|googlemail|outlook|hotmail|yahoo|gmx|web|t-online|icloud|proton(mail)?|aol)\.", re.I)


def sender() -> str:
    return (os.getenv("AUTOPILOT_EMAIL_FROM", "") or os.getenv("GMAIL_SENDER", "")).strip()


def enabled() -> bool:
    return os.getenv("AUTOPILOT_EMAIL_APPLY", "1") == "1"


def usable(addr: str, guessed: bool = False) -> bool:
    """PURE. May an application go to this address?"""
    a = str(addr or "").strip().lower()
    if not ADDR.fullmatch(a) or NOT_FOR_US.search(a) or NOT_AN_EMPLOYER.search(a.split("@")[1]):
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


def compose(title: str, company: str, url: str, name: str, lang: str = "en", phone: str = "") -> tuple:
    """PURE. (subject, body). Short on purpose: the cover letter is attached."""
    ref = job_ref(url, title)
    subject = lambda s: s + ": " + url if url and len(s) + len(url) + 2 <= SUBJECT_MAX else s  # noqa: E731  a cut link is no link
    end = name + ("\n" + phone if phone else "")
    if str(lang or "").lower().startswith("de"):
        return (subject("Bewerbung als %s%s" % (title, " bei %s" % company if company else "")),
                "Guten Tag,\n\nhiermit bewerbe ich mich auf die Position \"%s\"%s%s.\n\nMein Lebenslauf und mein Anschreiben liegen bei. "
                "Die Stellenanzeige: %s\n\nIch freue mich auf Ihre Rückmeldung. Falls Sie nicht zuständig sind, leiten Sie diese E-Mail bitte an "
                "die Personalabteilung weiter.\n\nMit freundlichen Grüßen\n%s" % (title, " bei %s" % company if company else "", " (Referenz %s)" % ref if ref else "", url, end))
    return (subject("Application to position of %s%s" % (title, " at %s" % company if company else "")),
            "Dear Hiring Manager,\n\nI would like to apply for the position of %s%s%s.\n\nMy resume and my cover letter are attached. "
            "The job posting: %s\n\nI look forward to hearing from you. If you are not the right contact, please forward this email to "
            "your recruiting team.\n\nKind regards\n%s" % (title, " at %s" % company if company else "", " (ref. %s)" % ref if ref else "", url, end))


def _table(c):
    c.execute("CREATE TABLE IF NOT EXISTS mail_apply(item TEXT PRIMARY KEY, ts REAL, rcpt TEXT, domain TEXT, guessed INTEGER, msg_id TEXT, state TEXT)")


def _gmail_send(raw: bytes) -> str:
    """-> Gmail's message id. Raises on anything but a 2xx: no id, no claim."""
    import requests
    from google.auth.transport.requests import Request as GRequest
    from google.oauth2 import service_account
    info = json.loads(base64.b64decode(os.environ.get("GMAIL_SA_B64", "")))
    creds = service_account.Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/gmail.send"], subject=sender())
    creds.refresh(GRequest())
    r = requests.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                      headers={"Authorization": "Bearer " + creds.token, "Content-Type": "application/json"},
                      json={"raw": base64.urlsafe_b64encode(raw).decode()}, timeout=30)
    if not 200 <= r.status_code < 300:
        raise RuntimeError("Gmail said HTTP %s: %s" % (r.status_code, r.text[:120]))
    mid = str((r.json() or {}).get("id") or "")
    if not mid:
        raise RuntimeError("Gmail returned no message id")
    return mid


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
    return out, man


def send(item: dict, to: list, guessed: bool, name: str = "", phone: str = "", lang: str = "", mail=None, docs=None, now=None) -> dict:
    """{ok, why, to, id}. Never raises. The row is written BEFORE the mail leaves: a crash in between can lose a mail,
    it can never send the same application twice."""
    from . import autopilot as AP
    now = now or time.time()
    owner = str(item.get("owner") or "").lower()
    if not enabled():
        return {"ok": False, "why": "email applications are switched off"}
    if not AP.is_main(owner):
        return {"ok": False, "why": "email applications go out from his own mailbox only"}
    if not sender() or (mail is None and not os.environ.get("GMAIL_SA_B64")):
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
    try:
        files, man = (docs or documents)(owner, item.get("job_id") or "")
    except Exception as e:
        return {"ok": False, "why": "the documents could not be read (%s)" % type(e).__name__}
    with AP._lock, AP._con() as c:
        _table(c)
        r = c.execute("SELECT rcpt, state FROM mail_apply WHERE item=?", (item["id"],)).fetchone()
        if r and r["state"] != "failed":
            return {"ok": False, "why": "already emailed to %s" % r["rcpt"]}
        if c.execute("SELECT COUNT(*) FROM mail_apply WHERE ts>? AND state<>'failed'", (now - 86400,)).fetchone()[0] >= DAY_MAX:
            return {"ok": False, "why": "the limit of %d mails a day is reached" % DAY_MAX}
        if COMPANY_MAX and c.execute("SELECT COUNT(*) FROM mail_apply WHERE ts>? AND domain=? AND state<>'failed'", (now - 7 * 86400, dom)).fetchone()[0] >= COMPANY_MAX:
            return {"ok": False, "why": "%s already got %d mails this week" % (dom, COMPANY_MAX)}
        c.execute("INSERT OR REPLACE INTO mail_apply VALUES (?,?,?,?,?,?,?)", (item["id"], now, ", ".join(rcpt), dom, int(bool(guessed)), "", "sending"))
    import email.policy
    from email.message import EmailMessage
    company = str((man.get("jd") or {}).get("company") or item.get("company", ""))        # the employer the letter greets, not a link's "wlt"
    subject, body = compose(item.get("title", ""), company, item.get("url", ""), name, lang or man.get("lang") or "en", phone)
    m = EmailMessage(policy=email.policy.SMTP.clone(max_line_length=990))      # a folded link in the subject got a space in front
    m["Subject"], m["From"], m["To"] = re.sub(r"[\r\n]+", " ", subject)[:SUBJECT_MAX], sender(), ", ".join(rcpt)
    m.set_content(body)
    for fn, data in files:
        m.add_attachment(data, maintype="application", subtype="pdf", filename=fn)
    try:
        mid, st, why = (mail or _gmail_send)(m.as_bytes()), "sent", ""
    except Exception as e:
        # a timeout is an UNKNOWN: Gmail may have it. Only its own refusal allows a second try.
        mid, st, why = "", ("failed" if "Gmail said HTTP" in str(e) else "unknown"), "%s: %s" % (type(e).__name__, str(e)[:160])
    with AP._lock, AP._con() as c:
        c.execute("UPDATE mail_apply SET msg_id=?, state=? WHERE item=?", (mid, st, item["id"]))
        AP._event(c, item["id"], item.get("campaign", ""), ("ALT EMAIL SENT to %s (%s): %s - %s" % (
            ", ".join(rcpt), "guessed address" if guessed else "address in the posting", item.get("title", ""), item.get("company", ""))) if mid else "ALT EMAIL not sent: %s" % why)
    AP._log(evt="autopilot_email", item=item["id"], domain=dom, guessed=bool(guessed), ok=bool(mid))
    return {"ok": bool(mid), "why": why, "to": rcpt, "id": mid}


def bounce(msg: dict) -> str:
    """A mail that came back: the job it was for is no longer 'applied' / 'emailed'. -> the item id, '' when it is not ours."""
    if not re.search(r"mailer-daemon|postmaster", str(msg.get("from") or ""), re.I):
        return ""
    text = "%s %s %s" % (msg.get("subject") or "", msg.get("snippet") or "", msg.get("body") or "")
    if not re.search(r"not (be )?(delivered|found)|undeliver|unzustellbar|delivery (status|has failed|incomplete)|failure|address couldn", text, re.I):
        return ""
    back = {a.lower() for a in ADDR.findall(text)}
    from . import autopilot as AP
    with AP._lock, AP._con() as c:
        _table(c)
        for r in c.execute("SELECT * FROM mail_apply WHERE state='sent' AND ts>? ORDER BY ts DESC", (time.time() - 14 * 86400,)).fetchall():
            rcpt = [x.strip() for x in r["rcpt"].split(",")]
            left = [a for a in rcpt if a not in back]
            if len(left) == len(rcpt):
                continue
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


SHOWN = ("sent", "bounced")                              # what the page lists: mails Gmail took, also the ones that came back


def tag(row) -> dict:
    """PURE. What a job's row shows about its mail."""
    return {"to": str(row["rcpt"] or ""), "guessed": bool(row["guessed"]), "state": str(row["state"] or ""), "ts": row["ts"]}


def log_text(now=None) -> str:
    """The "Alt email sent" log: every mail with its address and state, then every job that got none and why. A failed read says so."""
    from . import autopilot as AP

    def t(x):
        return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(float(x or 0)))
    try:
        with AP._lock, AP._con() as c:
            _table(c)
            rows = [dict(r) for r in c.execute("SELECT m.*, i.title, i.company, i.url FROM mail_apply m LEFT JOIN items i ON i.id=m.item ORDER BY m.ts")]
            no = [dict(r) for r in c.execute("SELECT e.ts, e.item, e.line, i.title, i.company FROM events e LEFT JOIN items i ON i.id=e.item "
                                             "WHERE e.line LIKE 'ALT EMAIL not %' OR e.line LIKE 'ALT EMAIL CAME BACK%' ORDER BY e.ts DESC LIMIT 500")][::-1]
    except Exception as e:
        return "the mails could not be read: %s\n" % type(e).__name__
    word = {"sent": "SENT", "bounced": "CAME BACK", "failed": "REFUSED BY GMAIL", "unknown": "NOT KNOWN IF SENT", "sending": "NOT KNOWN IF SENT"}
    n = {s: sum(r["state"] == s for r in rows) for s in ("sent", "bounced")}
    out = ["ALT EMAIL SENT: applications that went to the company by email because the form could not be sent",
           "%s UTC   sent %d, came back %d   (limit: %d in 24 hours, %s to one company)   switch: %s" % (
               t(now or time.time()), n["sent"] + n["bounced"], n["bounced"], DAY_MAX, "%d a week" % COMPANY_MAX if COMPANY_MAX else "no limit", "on" if enabled() else "OFF"), ""]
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
    ck(1000 <= DAY_MAX <= 1500 and COMPANY_MAX == 0, "Google's own ceiling: 2,000 messages, 3,000 outside recipients, two per mail")
    print("mailapply selftest: %d check(s) failed" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(_selftest())
