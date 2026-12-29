"""FULL MEMBERS (28 Dec 2026, his order): named people who get every feature the main account has, each with THEIR OWN things.

    main account (AUTOPILOT_USERS)  his own stack on the twin, his Telegram, his files, his logs
    a member (this list)            a private browser of the pool, plus: emails from THEIR OWN mailbox, his home address (Tailscale), LinkedIn,
                                    the reject rules, the daily study
    anybody else                    the pool as before: no email, no home address

  * `autopilot.full(owner)` is the question for a FEATURE. `autopilot.is_main(owner)` stays the question for HIS things (his stack, his Telegram, his files).
  * A member's mail leaves from the member's mailbox only, after the member said yes in the onboarding. No answer = no mail.
  * What a member wants (pay, places, languages, jobs) is read from the member's own answers. Evgeny's rules are never applied to somebody else.

GOOGLE: one service account with domain-wide delegation may act for every USER of the domain, with the scope that is granted already (gmail.send).
An ALIAS is not a user and is refused. `check()` asks Google itself, the Users page and `python ship.py` show the answer.
developers.google.com/identity/protocols/oauth2/service-account (read 28 Dec 2026)"""
from __future__ import annotations

import base64
import json
import os
import re
import time

# test: his account for showing the product. The person may start the profile over, and it counts as the same human as the main account
MEMBERS = {"nick@s4biz.io": {}, "evgeny@s4biz.io": {"test": True}}
SEND = "https://www.googleapis.com/auth/gmail.send"
READ = "https://www.googleapis.com/auth/gmail.readonly"
YES_READ, YES_SEND, NO = "Yes, send and read the answers", "Yes, send only", "No"
_STATE: dict = {}                 # mailbox -> {ok, why, ts}
REFUSED_S = 900


def _o(owner) -> str:
    return str(owner or "").strip().lower()


def listed() -> dict:
    """The committed names, and more from JHW_MEMBERS (a "+" behind an address = a test account)."""
    out = dict(MEMBERS)
    for x in os.getenv("JHW_MEMBERS", "").split(","):
        x = _o(x)
        if "@" in x:
            out[x.rstrip("+")] = {"test": True} if x.endswith("+") else {}
    return out


def member(owner) -> bool:
    from . import autopilot as AP
    return _o(owner) in listed() and not AP.is_main(_o(owner))


def test_account(owner) -> bool:
    return member(owner) and bool(listed()[_o(owner)].get("test"))


def same_person(owner) -> list:
    """The accounts behind which the same human stands: a person at a company gets one letter from a human, not one per account."""
    from . import autopilot as AP
    o = _o(owner)
    if AP.is_main(o) or test_account(o):
        return sorted({o} | set(AP.USERS) | {m for m, v in listed().items() if v.get("test")})
    return [o]


def answers(owner) -> dict:
    from . import profiles as P
    try:
        return P.bank_answers(_o(owner))
    except Exception as e:
        print('{"service": "jhw-web", "evt": "member_answers", "err": "%s"}' % type(e).__name__, flush=True)
        return {}


# ------------------------------------------------------------------------------------------ the mailbox
def mailbox(owner) -> str:
    """The address an account's mails leave from. A member's own address, only inside the domain the delegation is for."""
    from . import autopilot as AP, mailapply as MA, mailconnect as MC
    if AP.is_main(owner) or not _o(owner):
        return MA.sender()
    b = MC.of(owner)
    if b:
        return b["address"]                                  # the mailbox this person connected (29 Dec 2026)
    if not member(owner):
        return ""
    return _o(owner) if MA.sender() and _o(owner).split("@")[1] == _o(MA.sender()).split("@")[-1] else ""


def mail_off(owner) -> str:
    """'' or why no mail may leave for this account."""
    from . import autopilot as AP
    if AP.is_main(owner):
        return ""
    from . import mailconnect as MC
    b = MC.of(owner)
    if b:                                                    # connecting it WAS the yes
        return "" if b["state"] == "on" else "your email connection ended (%s). Connect again: Connections, My email" % b["why"]
    if not member(owner):
        return "you have not connected your email yet: Connections, My email"
    box = mailbox(owner)
    if not box:
        return "%s is not a mailbox of our domain" % _o(owner)
    a = answers(owner).get("mail_consent")
    if a not in (YES_READ, YES_SEND):
        return "you said no emails from %s" % box if a == NO else "Electronic has not asked you yet if it may send emails from %s. Open the Electronic chat, My profile" % box
    s = _STATE.get(box) or {}
    return "" if s.get("ok", True) or time.time() - s["ts"] > REFUSED_S else s["why"]


def route(owner) -> str:
    """How this ACCOUNT's letters leave: workspace (the company's service account) / google / microsoft / self. Decided by the account, never by the From line."""
    from . import autopilot as AP, mailconnect as MC
    if AP.is_main(owner):
        return "workspace"
    b = MC.of(owner)
    return b["provider"] if b else "workspace" if member(owner) else ""


def own_box(owner) -> bool:
    """Counts and answers of this account are its own, not the main account's."""
    from . import autopilot as AP
    return bool(_o(owner)) and not AP.is_main(owner) and (member(owner) or bool(mailbox(owner)))


def read_on(owner) -> bool:
    from . import mailconnect as MC
    return member(owner) and not MC.of(owner) and bool(mailbox(owner)) and answers(owner).get("mail_consent") == YES_READ


def read_boxes() -> list:
    return [m for m in sorted(listed()) if read_on(m)]


def rows_for(box: str, rows: list, shared: list) -> list:
    """PURE but for the consent. Whose applications a mail of this mailbox may be about: never another person's. `shared` = the mailboxes the main account applies with."""
    box, own = _o(box), listed()
    if not box:
        return rows

    def may(r):
        e = _o(r.get("email"))
        if e in own and member(e):
            return e == box and read_on(e)
        return box in [_o(x) for x in shared]
    return [r for r in rows if may(r)]


def why_refused(err) -> str:
    """PURE. Google's own words -> what he has to do."""
    t = str(err)
    if re.search(r"invalid_grant|invalid email|user id", t, re.I):
        return "Google does not know this address as a USER. An alias cannot send alone: make it a user in admin.google.com, Directory, Users"
    if re.search(r"unauthorized_client|access_denied|not authorized", t, re.I):
        return "Google has not given the service account this right: admin.google.com, Security, API controls, Domain-wide delegation, its client id, add the scope"
    return "Google did not answer as expected (%s)" % " ".join(t.split())[:120]


def _refresh(box: str, scope: str) -> None:
    from google.auth.transport.requests import Request as GRequest
    from google.oauth2 import service_account
    info = json.loads(base64.b64decode(os.environ.get("GMAIL_SA_B64", "")))
    service_account.Credentials.from_service_account_info(info, scopes=[scope], subject=box).refresh(GRequest())


def note(box: str, ok: bool, why: str = "") -> None:
    _STATE[_o(box)] = {"ok": bool(ok), "why": why, "ts": time.time()}


def check(refresh=None) -> list:
    """[{box, owner, send, read, why, consent}]: Google is asked for a key to each mailbox. No mail is sent and none is read."""
    from . import mailapply as MA
    out = []
    boxes = [(MA.sender(), "main")] + [(mailbox(m), m) for m in sorted(listed()) if member(m)]
    for box, owner in boxes:
        r = {"box": box or owner, "owner": owner, "send": False, "read": False, "why": "", "consent": "yes" if owner == "main" else answers(owner).get("mail_consent") or "not answered yet"}
        out.append(r)
        if not box or (refresh is None and not os.environ.get("GMAIL_SA_B64")):
            r["why"] = "the mail account is not configured on this server" if not os.environ.get("GMAIL_SA_B64") else "not a mailbox of our domain"
            continue
        for k, scope in (("send", SEND), ("read", READ)):
            try:
                (refresh or _refresh)(box, scope)
                r[k] = True
            except Exception as e:
                r["why"] = r["why"] or ("%s: %s" % (k, why_refused(e)))
        note(box, r["send"], r["why"])
    return out


# ------------------------------------------------------------------------------------------ their rules
def rules(owner) -> dict:
    """What this member refuses, from their own answers. {} = nothing is refused by a rule."""
    if not member(owner):
        return {}
    a = answers(owner)
    low = re.sub(r"\D", "", str(a.get("min_salary") or ""))
    from . import profiles as P
    return {"floor": int(low) if low else 0, "currency": str(a.get("salary_currency") or ""),
            "speaks": [w.title() for w in P.LANG_WORDS if re.search(r"(?i)\b%s\b" % w, str(a.get("languages_spoken") or ""))],
            "places": words(a.get("reject_places")), "hybrid": str(a.get("reject_hybrid") or "") == "Yes", "wants": words(a.get("jobs_wanted"))}


def words(text) -> list:
    return [x for x in (" ".join(p.split()).strip(" .") for p in re.split(r"[,;\n|]+", str(text or ""))) if 2 < len(x) <= 60][:30]


def wanted(r: dict, title: str) -> bool:
    """PURE. Is this title one of the jobs they named? Every word of one of their entries stands in it."""
    t = set(re.findall(r"[^\W_]+", str(title or "").lower()))
    return any(w and w <= t for w in ({x for x in re.findall(r"[^\W_]+", p.lower()) if x not in ("or", "and", "a", "the", "in", "of", "for", "roles", "role", "jobs", "job")} for p in (r or {}).get("wants") or []))


def start_over(owner) -> dict:
    """The onboarding from question 1. The searches are paused first: with an empty profile nothing may be sent. A test account's projects go too."""
    from . import autopilot as AP, electronic_chat as EC, pool, profiles as P
    o = _o(owner)
    if not o or AP.is_main(o):
        return {"ok": False, "why": "the main account's candidate.md is a file, never reset from here"}
    with AP._lock, AP._con() as c:
        n = c.execute("UPDATE campaigns SET state='paused' WHERE owner=? AND state='active'", (o,)).rowcount
    pool.release_owner(o, "the profile starts over")
    p, ch = P.reset(o), EC.reset_owner(o)
    if test_account(o):
        from . import portfolio
        portfolio.save(o, [])
    return {"ok": True, "paused": n, "profile": p, "chat": ch, "state": P.state(o)}
