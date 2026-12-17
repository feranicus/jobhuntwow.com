"""THE CREDENTIAL VAULT - ATS accounts only (2026-12-17, his decision: "for now only for all ATS systems that require a
user and password, later we will see"). LinkedIn, Indeed and every other job BOARD are refused by name: Electronic
never signs in to a board (his standing rule, unchanged).

WHY: an employer on Workday / SuccessFactors / Taleo / iCIMS / Oracle / Phenom ... wants an ACCOUNT before it takes an
application, and a pool user's standby slot is WIPED after every lease - so an account Electronic created there, or one
the user already had, was lost or never known. The vault is the one durable home, per user, on jobhw.org.

SECURITY, by construction:
  * every password is ENCRYPTED at rest (Fernet = AES-128-CBC + HMAC-SHA256) with a key DERIVED PER USER (HKDF over
    the master key JHW_VAULT_KEY and the account's email) - one user's key opens nothing of another's;
  * the master key lives ONLY in the droplet's vault.env (minted on the box once, chmod 600, never in git, never in
    the payload). No key = the vault REFUSES to store (fails closed) and says so;
  * an import keeps ATS entries ONLY: everything else in the user's password-manager export (bank, mail, social) is
    dropped IN MEMORY and never written, never logged - only COUNTED;
  * a password never reaches a model, a log line, the chat history or Telegram. It is decrypted for: the user's own
    'reveal' (logged as an event, no value) and the user's OWN worker/slot (token-scoped, logged, no value).
"""
from __future__ import annotations

import base64
import csv
import io
import os
import re
import sqlite3
import threading
import time
import uuid

DATA_DIR = os.getenv("DATA_DIR", "/data")
KEY_ENV = "JHW_VAULT_KEY"
MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_IMPORT_ROWS = 20000
_lock = threading.Lock()

# WHICH SITES ARE ATS - an account Electronic may use. The same vendor table as agent/flows/atscreds.vendor_of, plus
# the vendors that are only ever seen behind a sign-in. A white-labelled careers site (Phenom/Eightfold on the
# employer's own domain) is added BY THE USER by hand - an import never guesses one.
ATS_RX = re.compile(
    r"myworkdayjobs\.com|myworkdaysite\.com|myworkday\.com|\.wd\d+\.|successfactors\.(com|eu)|sapsf\.|jobs\.sap\.com|"
    r"taleo\.net|oraclecloud\.com|icims\.com|phenompeople\.com|eightfold\.ai|smartrecruiters\.com|"
    r"workforcenow\.adp\.com|recruiting\.adp\.com|ultipro\.com|ukg\.(com|net)|dayforcehcm\.com|avature\.net|"
    r"brassring\.com|kenexa|jobvite\.com|csod\.com|cornerstoneondemand|softgarden\.(io|de)|rexx-systems\.com|"
    r"dvinci|umantis\.com|haufe-umantis|personio\.(de|com)|bamboohr\.com|workable\.com|recruitee\.com|"
    r"teamtailor\.com|greenhouse\.io|lever\.co|ashbyhq\.com|successfactors|hrmdirect\.com|paylocity\.com|"
    r"paycomonline\.net|jazzhr\.com|applytojob\.com|breezy\.hr|pinpointhq\.com|rippling\.com|join\.com|"
    r"zohorecruit\.|freshteam\.com|comeet\.(co|com)|hibob\.com|kenjo\.io|concludis\.de|prescreen\.io", re.I)
# Never: the job BOARDS (his rule). A board login in an export is dropped like any non-ATS entry.
BOARD_RX = re.compile(r"linkedin\.|indeed\.|glassdoor\.|xing\.|stepstone\.|monster\.|ziprecruiter\.|"
                      r"welcometothejungle\.|arbeitsagentur\.|jobware\.|kununu\.", re.I)


def _db() -> str:
    return os.getenv("JHW_VAULT_DB") or os.path.join(os.getenv("DATA_DIR", DATA_DIR), "vault.sqlite")


def _con():
    p = _db()
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    c = sqlite3.connect(p, timeout=10)
    c.row_factory = sqlite3.Row
    c.executescript("""
CREATE TABLE IF NOT EXISTS creds(id TEXT PRIMARY KEY, owner TEXT, site TEXT, url TEXT, username TEXT, secret BLOB,
  source TEXT, created REAL, updated REAL, last_used REAL, UNIQUE(owner, site, username));
CREATE INDEX IF NOT EXISTS creds_owner ON creds(owner, site);""")
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
    return c


def _o(owner) -> str:
    return str(owner or "").strip().lower()


def host_of(url: str) -> str:
    u = str(url or "").strip().lower()
    if "://" not in u:
        u = "https://" + u
    m = re.match(r"[a-z][a-z0-9+.-]*://([^/?#:]+)", u)
    return (m.group(1) if m else "").replace("www.", "", 1) if m else ""


def site_of(url: str) -> str:
    """THE ACCOUNT BOUNDARY - copied from agent/flows/atscreds.tenant_of (asserted equal by tests/test_vault.py):
    a Workday tenant ('accenture.wd103') serves several hostnames; anything else is its host."""
    h = host_of(url)
    wd = re.match(r"^([a-z0-9\-]+)\.(wd\d+)\.", h)
    return "%s.%s" % (wd.group(1), wd.group(2)) if wd else h


def is_ats(url: str) -> bool:
    u = str(url or "")
    return bool(u) and not BOARD_RX.search(u) and bool(ATS_RX.search(u))


# ------------------------------------------------------------------ the key
def _master():
    raw = os.getenv(KEY_ENV, "").strip()
    if not raw:
        return None
    try:
        k = base64.b64decode(raw + "=" * (-len(raw) % 4))
    except Exception:
        return None
    return k if len(k) >= 32 else None


def status() -> dict:
    """{enabled, why}: the vault can store only with a master key AND the crypto library."""
    try:
        import cryptography  # noqa: F401
    except Exception:
        return {"enabled": False, "why": "the encryption library (cryptography) is not installed on the server"}
    if not _master():
        return {"enabled": False, "why": "the vault key is not configured on the server (%s) - nothing can be stored" % KEY_ENV}
    return {"enabled": True, "why": ""}


def _fernet(owner: str):
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"jhw-vault-v1", info=_o(owner).encode()).derive(_master())
    return Fernet(base64.urlsafe_b64encode(key))


class VaultClosed(RuntimeError):
    """No key / no library: the vault refuses - it never stores a password in the clear."""


def _need_open():
    st = status()
    if not st["enabled"]:
        raise VaultClosed(st["why"])


# ------------------------------------------------------------------ store
def put(owner: str, url: str, username: str, password: str, source: str = "added by you") -> dict:
    """-> {ok, id, site, created|updated, why}. ATS only; one row per (user, site, username), newest password wins."""
    _need_open()
    owner, username, password = _o(owner), str(username or "").strip(), str(password or "")
    if not owner or not url or not username or not password:
        return {"ok": False, "why": "a site, a user name and a password are all needed"}
    if BOARD_RX.search(str(url)):
        return {"ok": False, "why": "job boards (LinkedIn, Indeed, ...) are not stored - Electronic never signs in to a board"}
    site = site_of(url)
    if not site:
        return {"ok": False, "why": "that is not a web address"}
    blob = _fernet(owner).encrypt(password.encode("utf-8"))
    now = time.time()
    with _lock, _con() as c:
        r = c.execute("SELECT id FROM creds WHERE owner=? AND site=? AND username=?", (owner, site, username)).fetchone()
        if r:
            c.execute("UPDATE creds SET secret=?, url=?, source=?, updated=? WHERE id=?", (blob, str(url)[:500], source[:60], now, r["id"]))
            return {"ok": True, "id": r["id"], "site": site, "updated": True}
        cid = "vc-" + uuid.uuid4().hex[:12]
        c.execute("INSERT INTO creds VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (cid, owner, site, str(url)[:500], username[:200], blob, source[:60], now, now, None))
    return {"ok": True, "id": cid, "site": site, "created": True}


def entries(owner: str) -> list:
    """What the user's page lists: NEVER a password."""
    with _lock, _con() as c:
        return [{"id": r["id"], "site": r["site"], "url": r["url"], "username": r["username"], "source": r["source"],
                 "created": r["created"], "updated": r["updated"], "last_used": r["last_used"]}
                for r in c.execute("SELECT * FROM creds WHERE owner=? ORDER BY site, username", (_o(owner),))]


def reveal(owner: str, cid: str) -> str:
    """The user's own password, for the user (the route logs the read, never the value)."""
    _need_open()
    with _lock, _con() as c:
        r = c.execute("SELECT secret FROM creds WHERE id=? AND owner=?", (str(cid), _o(owner))).fetchone()
    return _fernet(owner).decrypt(r["secret"]).decode("utf-8") if r else ""


def delete(owner: str, cid: str) -> bool:
    with _lock, _con() as c:
        return bool(c.execute("DELETE FROM creds WHERE id=? AND owner=?", (str(cid), _o(owner))).rowcount)


def for_url(owner: str, url: str) -> dict:
    """{found, username, password, site} for ONE site of ONE user - what that user's worker signs in with."""
    _need_open()
    owner, site = _o(owner), site_of(url)
    if not site or BOARD_RX.search(str(url or "")):
        return {"found": False, "site": site}
    with _lock, _con() as c:
        r = c.execute("SELECT * FROM creds WHERE owner=? AND site=? ORDER BY updated DESC LIMIT 1", (owner, site)).fetchone()
        if not r:
            return {"found": False, "site": site}
        c.execute("UPDATE creds SET last_used=? WHERE id=?", (time.time(), r["id"]))
    return {"found": True, "site": site, "username": r["username"],
            "password": _fernet(owner).decrypt(r["secret"]).decode("utf-8")}


# ------------------------------------------------------------------ import from a password manager
# Column names as each manager EXPORTS them (lower-cased): Google Password Manager / Chrome / Edge
# (name,url,username,password,note), 1Password (Title,Url,Username,Password,...), Bitwarden (login_uri,
# login_username,login_password), LastPass (url,username,password,...), Firefox (url,username,password,...),
# Apple Passwords (Title,URL,Username,Password,...), Dashlane (username,...,password,note,url,...), KeePass
# ("Account","Login Name","Password","Web Site").
_URL_COLS = ("url", "login_uri", "website", "web site", "uri", "login url", "address", "origin_url", "hostname")
_USER_COLS = ("username", "login_username", "user name", "login name", "login", "email", "e-mail", "user")
_PASS_COLS = ("password", "login_password", "pass")


def parse_export(data: bytes) -> tuple:
    """-> (rows [(url, username, password)], format, error). Reads the CSV a password manager exports."""
    if len(data or b"") > MAX_IMPORT_BYTES:
        return [], "", "the file is larger than 5 MB - export only your logins"
    try:
        text = bytes(data or b"").decode("utf-8-sig")
    except UnicodeDecodeError:
        text = bytes(data or b"").decode("latin-1")
    try:
        rd = csv.reader(io.StringIO(text))
        head = [h.strip().lower() for h in next(rd)]
    except StopIteration:
        return [], "", "the file is empty"
    except csv.Error as e:
        return [], "", "this is not a CSV export (%s)" % e

    def col(names):
        return next((head.index(n) for n in names if n in head), -1)
    iu, iuser, ipw = col(_URL_COLS), col(_USER_COLS), col(_PASS_COLS)
    if iu < 0 or iuser < 0 or ipw < 0:
        return [], "", ("no url / username / password columns in this file (it has: %s) - export your logins as CSV"
                        % ", ".join(head[:12]))
    fmt = ("bitwarden" if "login_uri" in head else "1password/apple" if "title" in head and "otpauth" in head
           else "google/chrome/edge" if head[:4] == ["name", "url", "username", "password"] else "csv")
    rows = []
    for i, r in enumerate(rd):
        if i >= MAX_IMPORT_ROWS:
            break
        if len(r) <= max(iu, iuser, ipw):
            continue
        rows.append((r[iu].strip(), r[iuser].strip(), r[ipw]))
    return rows, fmt, ""


def import_export(owner: str, data: bytes) -> dict:
    """-> {ok, format, stored, updated, ignored, blank, why}. Only ATS rows are stored; the rest is COUNTED, never kept."""
    _need_open()
    rows, fmt, err = parse_export(data)
    if err:
        return {"ok": False, "why": err}
    stored = updated = ignored = blank = 0
    for url, user, pw in rows:
        if not url or not user or not pw:
            blank += 1
            continue
        if not is_ats(url):
            ignored += 1                   # a bank, a mailbox, LinkedIn: dropped here, never written, never logged
            continue
        r = put(owner, url, user, pw, source="imported (%s)" % fmt)
        if r.get("ok"):
            stored += 1 if r.get("created") else 0
            updated += 1 if r.get("updated") else 0
    del rows
    return {"ok": True, "format": fmt, "stored": stored, "updated": updated, "ignored": ignored, "blank": blank}
