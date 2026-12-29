"""mailconnect.py - "CONNECT MY EMAIL" (29 Dec 2026, his order: "how every person can connect his email in order to send emails, for example using regular gmail or proton").

    Gmail / Google Workspace   the person presses a button and Google asks: may jobhw.org SEND mail for you? Nothing else is asked for.
    Outlook / Microsoft 365    the same with Microsoft (Mail.Send).
    any other mailbox          "I send it myself": Electronic writes the letter and prepares the papers, the person presses Send in their own mail program. Works with free Proton.

  * WE NEVER SEE A PASSWORD. What is kept is the permission Google or Microsoft gave (a refresh token), encrypted with the vault's key of that person (vault.py). No vault key = nothing is stored.
  * SEND ONLY. The mailbox is never read: reading needs Google's security assessment (developers.google.com/workspace/gmail/api/auth/scopes, read 29 Dec 2026). Answers arrive in the person's own mailbox.
  * WHICH MAILBOX A LETTER LEAVES FROM IS DECIDED BY THE ACCOUNT, never by the From line: nobody can type somebody else's address and send as them. One mailbox belongs to one account.
  * The answer of Google or Microsoft counts once, for ten minutes, for the account that pressed the button (state + PKCE).
  * A permission that ended is said to the person once, and nothing is sent until they connect again.
Google: GOOGLE_OAUTH_CLIENT_ID / _SECRET. Microsoft: MS_OAUTH_CLIENT_ID / _SECRET. Without them the button says that it is not ready. How to get them: docs/EMAIL_CONNECT.md"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import time
import urllib.parse

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from .auth import require_user

STATE_S = 600
DAY_MAX = int(os.getenv("JHW_CONNECTED_MAILS_DAY", "100"))         # in 24 hours from one connected mailbox: a private mailbox that sends more looks like a robot to Google
JOBS_DAY = int(os.getenv("JHW_CONNECTED_JOBS_DAY", "10"))          # jobs with letters per person and day, and for all connected people together: their people search is paid by the site
JOBS_ALL = int(os.getenv("JHW_CONNECTED_JOBS_ALL", "100"))
MS_MAX = 2_900_000                                                 # Microsoft takes requests up to 4 MB, and base64 makes a mail a third bigger
SELF = "self"
P = {
    "google": {"name": "Google", "env": "GOOGLE_OAUTH", "auth": "https://accounts.google.com/o/oauth2/v2/auth", "token": "https://oauth2.googleapis.com/token", "send": "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
               "scope": "openid email https://www.googleapis.com/auth/gmail.send", "need": "gmail.send", "more": {"access_type": "offline", "prompt": "consent"}},
    "microsoft": {"name": "Microsoft", "env": "MS_OAUTH", "auth": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize", "token": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
                  "send": "https://graph.microsoft.com/v1.0/me/sendMail", "scope": "openid email profile offline_access https://graph.microsoft.com/Mail.Send", "need": "mail.send", "more": {"prompt": "select_account"}},
}


class Ended(RuntimeError):
    """The permission is gone: the person has to connect again."""


def _o(owner) -> str:
    return str(owner or "").strip().lower()


def _log(**k):
    print(json.dumps(dict(k, service="jhw-web", ts=time.time())), flush=True)


def _keys(provider: str) -> tuple:
    e = P[provider]["env"]
    return os.getenv(e + "_CLIENT_ID", "").strip(), os.getenv(e + "_CLIENT_SECRET", "").strip()


def ready(provider: str) -> bool:
    return provider in P and all(_keys(provider))


def _con():
    import sqlite3
    d = os.getenv("DATA_DIR", "/data")
    os.makedirs(d, exist_ok=True)
    c = sqlite3.connect(os.path.join(d, "mailboxes.sqlite"), timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS boxes(owner TEXT PRIMARY KEY, provider TEXT, address TEXT, secret BLOB, state TEXT, why TEXT, ts REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS asked(state TEXT PRIMARY KEY, owner TEXT, provider TEXT, verifier TEXT, ts REAL)")
    try:
        os.chmod(os.path.join(d, "mailboxes.sqlite"), 0o600)
    except OSError:
        pass
    return c


def _run(sql: str, *a) -> list:
    c = _con()
    try:
        with c:
            return [dict(r) for r in c.execute(sql, a).fetchall()]
    finally:
        c.close()


def of(owner) -> dict:
    """{provider, address, state, why} of this account, {} when nothing is connected. Never the key."""
    try:
        r = _run("SELECT provider, address, state, why, ts FROM boxes WHERE owner=?", _o(owner))
    except Exception as e:                                     # not readable = nobody sends
        _log(evt="mailconnect_read", err=type(e).__name__)
        return {}
    return r[0] if r else {}


def owners() -> list:
    try:
        return [r["owner"] for r in _run("SELECT owner FROM boxes")]
    except Exception as e:
        _log(evt="mailconnect_read", err=type(e).__name__)
        return []


def redirect_uri(provider: str) -> str:
    from .hosts import CANONICAL
    return "https://%s/api/mail/callback/%s" % (CANONICAL or "jobhw.org", provider)


def start(owner: str, provider: str) -> dict:
    """The address of Google's or Microsoft's own question page."""
    from . import vault
    if provider not in P:
        return {"ok": False, "why": "unknown mail service"}
    if not ready(provider):
        return {"ok": False, "why": "connecting with %s is not switched on yet. You can use \"I send it myself\" today" % P[provider]["name"]}
    v = vault.status()
    if not v["enabled"]:
        return {"ok": False, "why": v["why"]}
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    _run("DELETE FROM asked WHERE ts<? OR owner=?", time.time() - STATE_S, _o(owner))
    _run("INSERT INTO asked VALUES (?,?,?,?,?)", hashlib.sha256(state.encode()).hexdigest(), _o(owner), provider, verifier, time.time())
    q = {"client_id": _keys(provider)[0], "redirect_uri": redirect_uri(provider), "response_type": "code", "scope": P[provider]["scope"], "state": state, "code_challenge_method": "S256",
         "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()}
    return {"ok": True, "url": P[provider]["auth"] + "?" + urllib.parse.urlencode(dict(q, **P[provider]["more"]))}


def _post(url: str, data=None, headers=None, body=None) -> tuple:
    """(status, json, headers). The one door to the internet, replaced in the tests."""
    import requests
    r = requests.post(url, data=data if body is None else body, headers=headers or {}, timeout=30)
    try:
        d = r.json() if r.content else {}
    except ValueError:
        d = {}
    return r.status_code, d if isinstance(d, dict) else {}, dict(r.headers)


def _claims(token: str) -> dict:
    """The content of an id_token that came straight from the provider over TLS (OpenID Connect Core 3.1.3.7: the signature may then be left out)."""
    try:
        p = str(token).split(".")[1]
        d = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def finish(owner: str, provider: str, state: str, code: str, error: str = "", post=None) -> dict:
    """The person comes back from Google or Microsoft."""
    from . import vault
    owner, name = _o(owner), P.get(provider, {}).get("name", "")
    h = hashlib.sha256(str(state or "").encode()).hexdigest()
    row = _run("SELECT * FROM asked WHERE state=?", h)
    _run("DELETE FROM asked WHERE state=?", h)                  # counts once, whatever happens now
    if not row or row[0]["owner"] != owner or row[0]["provider"] != provider or time.time() - row[0]["ts"] > STATE_S:
        return {"ok": False, "why": "this answer does not belong to a question of yours, or it is older than ten minutes. Press the button again"}
    if error or not code:
        return {"ok": False, "why": "you did not allow it at %s. Nothing changed" % name if error == "access_denied" else "%s said: %s" % (name, re.sub(r"[^\w .-]", " ", str(error or "no answer"))[:80])}
    cid, sec = _keys(provider)
    try:
        st, d, _h = (post or _post)(P[provider]["token"], {"grant_type": "authorization_code", "code": code, "client_id": cid, "client_secret": sec, "redirect_uri": redirect_uri(provider), "code_verifier": row[0]["verifier"]})
    except Exception as e:
        return {"ok": False, "why": "%s did not answer (%s). Press the button again" % (name, type(e).__name__)}
    if st != 200 or not d.get("refresh_token"):
        _log(evt="mailconnect_token", provider=provider, status=st, err=str(d.get("error") or "")[:60])
        return {"ok": False, "why": "%s gave no lasting permission. Press the button again" % name}
    if P[provider]["need"] not in str(d.get("scope") or "").lower():      # Google lets a person untick it
        return {"ok": False, "why": "the box \"send email\" was not ticked at %s, so nothing can be sent. Press the button again and tick it" % name}
    c = _claims(d.get("id_token"))
    addr = _o(c.get("email") or (c.get("preferred_username") if provider == "microsoft" else ""))
    if c.get("aud") != cid or not re.fullmatch(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[a-z]{2,24}", addr) or (provider == "google" and c.get("email_verified") not in (True, "true")):
        return {"ok": False, "why": "%s did not say which mailbox this is" % name}
    if _run("SELECT 1 FROM boxes WHERE address=? AND provider<>? AND owner<>?", addr, SELF, owner):
        return {"ok": False, "why": "%s is connected to another account here" % addr}
    try:
        vault._need_open()
        blob = vault._fernet("mail|" + owner).encrypt(str(d["refresh_token"]).encode())
    except vault.VaultClosed as e:
        return {"ok": False, "why": str(e)}
    _run("INSERT OR REPLACE INTO boxes VALUES (?,?,?,?,'on','',?)", owner, provider, addr, blob, time.time())
    _log(evt="mailconnect_on", owner=owner, provider=provider)
    return {"ok": True, "address": addr}


def by_hand(owner: str) -> dict:
    """ "I send it myself". The address is the one of the account; nothing is sent by the site."""
    off(owner)
    _run("INSERT OR REPLACE INTO boxes VALUES (?,?,?,NULL,'on','',?)", _o(owner), SELF, _o(owner), time.time())
    _log(evt="mailconnect_on", owner=_o(owner), provider=SELF)
    return {"ok": True, "address": _o(owner)}


def off(owner: str, post=None) -> dict:
    """The key is deleted here, and at Google the permission is taken back too."""
    r = _run("SELECT * FROM boxes WHERE owner=?", _o(owner))
    _run("DELETE FROM boxes WHERE owner=?", _o(owner))
    if r and r[0]["provider"] == "google" and r[0]["secret"]:
        try:
            (post or _post)("https://oauth2.googleapis.com/revoke", {"token": _open(r[0])})
        except Exception as e:
            _log(evt="mailconnect_revoke", err=type(e).__name__)
    if r:
        _log(evt="mailconnect_off", owner=_o(owner), provider=r[0]["provider"])
    return {"ok": True}


def _open(row: dict) -> str:
    from . import vault
    vault._need_open()
    return vault._fernet("mail|" + row["owner"]).decrypt(row["secret"]).decode()


def _broken(owner: str, provider: str, why: str) -> None:
    n = _run("SELECT 1 FROM boxes WHERE owner=? AND state='on'", owner)
    _run("UPDATE boxes SET state='ended', why=? WHERE owner=?", why, owner)
    if n:
        _log(evt="mailconnect_ended", owner=owner, provider=provider, why=why[:120])
        try:
            from . import electronic_chat as EC
            EC.hear([owner], "Your email connection ended: %s. No letters go out until you connect again: Connections, My email." % why, "mailconnect:%d" % time.time())
        except Exception as e:
            _log(evt="mailconnect_tell", err=type(e).__name__)


def _access(row: dict, post) -> str:
    p, (cid, sec) = P[row["provider"]], _keys(row["provider"])
    st, d, _h = post(p["token"], {"grant_type": "refresh_token", "refresh_token": _open(row), "client_id": cid, "client_secret": sec})
    if st == 200 and d.get("access_token"):
        if d.get("refresh_token"):                             # Microsoft hands out a new one each time
            from . import vault
            _run("UPDATE boxes SET secret=? WHERE owner=? AND provider=?", vault._fernet("mail|" + row["owner"]).encrypt(str(d["refresh_token"]).encode()), row["owner"], row["provider"])
        return d["access_token"]
    if d.get("error") in ("invalid_grant", "interaction_required", "consent_required"):
        _broken(row["owner"], row["provider"], "%s took the permission back or it ran out" % p["name"])
        raise Ended("%s took the permission back" % p["name"])
    raise RuntimeError("no key from %s (HTTP %s %s)" % (p["name"], st, str(d.get("error") or "")[:40]))


def send(owner: str, raw: bytes, post=None) -> str:
    """One finished mail from the mailbox THIS ACCOUNT connected -> the provider's id. mailapply.NotSent = nothing left, for certain."""
    from .mailapply import NotSent, _from
    post, owner = post or _post, _o(owner)
    r = _run("SELECT * FROM boxes WHERE owner=?", owner)
    if not r or r[0]["state"] != "on" or r[0]["provider"] not in P:
        raise NotSent("no mailbox is connected")
    row = r[0]
    if _o(_from(raw)) != row["address"]:
        raise NotSent("the mail names another sender than the connected mailbox")
    if row["provider"] == "microsoft" and len(raw) > MS_MAX:
        raise NotSent("the papers are too large for Microsoft (%d KB)" % (len(raw) // 1024))
    try:
        key = _access(row, post)
    except Exception as e:                                     # nothing was handed over yet
        raise NotSent("%s: %s" % (type(e).__name__, str(e)[:120]))
    if row["provider"] == "google":
        st, d, h = post(P["google"]["send"], None, {"Authorization": "Bearer " + key, "Content-Type": "application/json"}, json.dumps({"raw": base64.urlsafe_b64encode(raw).decode()}))
        mid = str(d.get("id") or "")
    else:
        st, d, h = post(P["microsoft"]["send"], None, {"Authorization": "Bearer " + key, "Content-Type": "text/plain"}, base64.b64encode(raw).decode())
        mid = "ms-" + str({k.lower(): v for k, v in (h or {}).items()}.get("request-id") or secrets.token_hex(8)) if st == 202 else ""
    name = "Gmail" if row["provider"] == "google" else "Outlook"
    if not 200 <= st < 300:
        if st in (401, 403):
            _broken(owner, row["provider"], "%s refused to send (HTTP %d)" % (P[row["provider"]]["name"], st))
        raise RuntimeError("%s said HTTP %s: %s" % (name, st, str(d.get("error") or "")[:120]))
    if not mid:
        raise RuntimeError("%s returned no message id" % name)
    return mid


def test(owner: str, post=None) -> dict:
    """A short mail from the connected mailbox to itself: the person sees that it works before an employer gets one."""
    b = of(owner)
    if not b or b["provider"] == SELF:
        return {"ok": False, "why": "connect Gmail or Outlook first"}
    from .mailapply import _message
    try:
        send(owner, _message("jobhw.org can send from this mailbox", "This is the test you asked for. Electronic can now send your applications from %s.\n\nYou can stop it any time: jobhw.org, Connections, My email, Disconnect." % b["address"],
                             b["address"], [], b["address"]), post)
        return {"ok": True, "address": b["address"]}
    except Exception as e:
        return {"ok": False, "why": str(e)[:200]}


def view(owner: str) -> dict:
    """What the page shows."""
    from . import autopilot as AP, mailapply as MA, members as MB
    b = of(owner)
    out = {"provider": b.get("provider", ""), "address": b.get("address", ""), "state": b.get("state", ""), "why": b.get("why", ""), "google": ready("google"), "microsoft": ready("microsoft"),
           "fixed": "", "mails_a_day": DAY_MAX, "jobs_a_day": 0 if AP.full(owner) else JOBS_DAY}
    if AP.is_main(owner):
        out["fixed"] = MA.sender() or "the company's mailbox"
    elif not b and MB.member(owner) and not MB.mail_off(owner):
        out["fixed"] = MB.mailbox(owner)
    return out


# ------------------------------------------------------------------------------------------ the doors
router = APIRouter()


@router.get("/api/mail")
def r_view(user: str = Depends(require_user)):
    return view(user)


@router.post("/api/mail/connect/{provider}")
def r_connect(provider: str, user: str = Depends(require_user)):
    from . import autopilot as AP
    if AP.is_main(user):
        raise HTTPException(status_code=400, detail="the main account sends through the company's own Google Workspace")
    return by_hand(user) if provider == SELF else start(user, provider)


@router.get("/api/mail/callback/{provider}")
def r_callback(provider: str, state: str = "", code: str = "", error: str = "", user: str = Depends(require_user)):
    got = finish(user, provider, state, code, error)
    return RedirectResponse("/connections?" + urllib.parse.urlencode({"mail": "ok" if got["ok"] else got["why"]}), status_code=303)


@router.post("/api/mail/disconnect")
def r_off(user: str = Depends(require_user)):
    return off(user)


@router.post("/api/mail/test")
def r_test(user: str = Depends(require_user)):
    return test(user)


class MineReq(BaseModel):
    item: str
    to: str


@router.post("/api/mail/i-sent-it")
def r_mine(req: MineReq, user: str = Depends(require_user)):
    """ "I send it myself": the person pressed Send in their own mail program and says so."""
    from . import mailapply as MA
    if not MA.sent_by_hand(user, req.item, req.to):
        raise HTTPException(status_code=404, detail="no letter of yours waits for this address")
    return {"ok": True}
