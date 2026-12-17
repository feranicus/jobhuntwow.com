"""THE ATS-PASSWORD VAULT (2026-12-17, his decision: "for now only for all ATS systems that require a user and
password, later we will see"). Proven by behaviour, through the real app: encrypted at rest with a per-user key,
fails CLOSED without its key, an import keeps ATS entries ONLY, job boards are refused, nobody reads another user's
entry, the worker gets exactly its OWN user's account, and no password reaches a log line. Plus: a Pipeline card
moved to Applied marks the Job Scout job applied (his second ask in the same message)."""
import asyncio
import base64
import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.join(ROOT, "agent", "flows"))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "agent"))
_TMP = tempfile.mkdtemp()
HIS = "feranicus@gmail.com"
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "ap.sqlite"), "JHW_TRACKER_DB": os.path.join(_TMP, "t.sqlite"),
                   "JHW_VAULT_DB": os.path.join(_TMP, "vault.sqlite"), "ALERTS_ENABLED": "0",
                   "SESSION_SECRET": "test-secret-not-used-in-prod", "AUTOPILOT_TOKEN": "m" * 40, "AGENT_PROXY_TOKEN": "p" * 40,
                   "AUTOPILOT_USERS": HIS, "AUTOPILOT_POOL": "1", "AUTOPILOT_SLOTS": "2", "JHW_EGRESS_LOOKUP": "0", "JHW_INTENTS": "0"})
os.environ.pop("JHW_VAULT_KEY", None)
FAILS = []


def ck(cond, label, detail=""):
    print("  %s  %s%s" % ("ok  " if cond else "FAIL", label, ("   " + str(detail)[:200]) if detail != "" else ""), flush=True)
    if not cond:
        FAILS.append(label)


from app import vault as V, autopilot as ap, pool, auth, users, electronic_chat as ec, tracker  # noqa: E402
from app.main import app  # noqa: E402

LOG = io.StringIO()


def call(method, path, body=None, cookie=None, token=None, raw=None, ctype="application/json"):
    hdrs = [(b"host", b"jobhw.org"), (b"content-type", ctype.encode())]
    if cookie:
        hdrs.append((b"cookie", cookie.encode()))
    if token:
        hdrs.append((b"authorization", ("Bearer " + token).encode()))
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else b"")
    path, _, qs = path.partition("?")
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https",
             "path": path, "raw_path": path.encode(), "query_string": qs.encode(), "headers": hdrs,
             "client": ("203.0.113.9", 1), "server": ("jobhw.org", 443)}
    out = {"status": None, "body": b""}
    sent = [False]

    async def receive():
        if sent[0]:
            await asyncio.sleep(3600)
        sent[0] = True
        return {"type": "http.request", "body": data, "more_body": False}

    async def send(m):
        if m["type"] == "http.response.start":
            out["status"] = m["status"]
        elif m["type"] == "http.response.body":
            out["body"] += m.get("body", b"")
    with contextlib.redirect_stdout(LOG):
        asyncio.new_event_loop().run_until_complete(app(scope, receive, send))
    return out


def J(r):
    try:
        return json.loads(r["body"] or b"{}")
    except ValueError:
        return {}


def session(email):
    try:
        users.create_user(email, "Correct-Horse-9!")
    except Exception:
        pass
    return "%s=%s" % (auth.SESSION_COOKIE, auth.make_session(email))


def upload(path, filename, content, cookie):
    b = "----jhwboundary"
    raw = ("--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"%s\"\r\nContent-Type: text/csv\r\n\r\n"
           % (b, filename)).encode() + content + ("\r\n--%s--\r\n" % b).encode()
    return call("POST", path, cookie=cookie, raw=raw, ctype="multipart/form-data; boundary=" + b)


A, B = "alice@example.org", "bob@example.org"
CA, CB, CH = session(A), session(B), session(HIS)
PW1, PW2 = "Wd-test-pass-111", "Sf-test-pass-222"        # test values, visibly fake

print("\n[1] no key = the vault REFUSES (fails closed), and says why")
ck(not V.status()["enabled"] and "JHW_VAULT_KEY" in V.status()["why"], "no master key -> disabled, with the variable named", V.status())
r = call("POST", "/api/vault/entry", {"url": "https://acme.wd3.myworkdayjobs.com/x", "username": A, "password": PW1}, cookie=CA)
ck(r["status"] == 503 and b"not configured" in r["body"], "storing is a 503 with the reason - a password is never kept in the clear", r["body"][:90])
ck(not os.path.exists(os.environ["JHW_VAULT_DB"]) or not sqlite3.connect(os.environ["JHW_VAULT_DB"]).execute(
    "SELECT name FROM sqlite_master WHERE name='creds'").fetchone() or
   sqlite3.connect(os.environ["JHW_VAULT_DB"]).execute("SELECT COUNT(*) FROM creds").fetchone()[0] == 0, "...and nothing was written")
os.environ["JHW_VAULT_KEY"] = base64.b64encode(b"k" * 32).decode()
ck(V.status()["enabled"], "with a 32-byte key it opens")

print("\n[2] nothing here is public; a user sees only THEIR entries")
for m, pth in (("GET", "/api/vault"), ("POST", "/api/vault/entry"), ("GET", "/api/vault/entry/x/reveal"), ("DELETE", "/api/vault/entry/x"),
               ("GET", "/api/autopilot/worker/vault?url=x"), ("POST", "/api/autopilot/worker/vault")):
    ck(call(m, pth, {} if m == "POST" else None)["status"] == 401, "anonymous %s %s -> 401" % (m, pth))
r = J(call("POST", "/api/vault/entry", {"url": "https://acme.wd3.myworkdayjobs.com/en-US/careers/job/1", "username": A, "password": PW1}, cookie=CA))
ck(r.get("ok") and r.get("site") == "acme.wd3", "a Workday account is stored under its TENANT (one account per employer)", r)
lst = J(call("GET", "/api/vault", cookie=CA))
ck(len(lst["entries"]) == 1 and PW1 not in json.dumps(lst), "her list shows the entry and NEVER the password", lst["entries"])
ck(J(call("GET", "/api/vault", cookie=CB))["entries"] == [], "Bob sees nothing of hers")
eid = lst["entries"][0]["id"]
ck(call("GET", "/api/vault/entry/%s/reveal" % eid, cookie=CB)["status"] == 404 and call("DELETE", "/api/vault/entry/%s" % eid, cookie=CB)["status"] == 404,
   "Bob cannot reveal or delete her entry (404 - not even 'it exists')")
ck(J(call("GET", "/api/vault/entry/%s/reveal" % eid, cookie=CA)).get("password") == PW1, "she can reveal her own (to sign in herself)")
ck(call("POST", "/api/vault/entry", {"url": "https://www.linkedin.com/login", "username": A, "password": PW1}, cookie=CA)["status"] == 400,
   "a LinkedIn login is refused - Electronic never signs in to a job board (his decision: ATS only)")

print("\n[3] encrypted at rest, with a key per user")
blob = sqlite3.connect(os.environ["JHW_VAULT_DB"]).execute("SELECT secret FROM creds WHERE owner=?", (A,)).fetchone()[0]
ck(PW1.encode() not in bytes(blob) and len(blob) > 50, "the stored bytes do not contain the password", len(blob))
try:
    V._fernet(B).decrypt(blob)
    ck(False, "Bob's derived key cannot open Alice's password")
except Exception as e:
    ck(type(e).__name__ == "InvalidToken", "Bob's derived key cannot open Alice's password", type(e).__name__)

print("\n[4] import a password-manager export: ATS rows ONLY, the rest dropped and counted")
google = ("name,url,username,password,note\n"
          "acme,https://acme.wd3.myworkdayjobs.com/en-US/careers,%s,%s,\n"
          "dkb,https://career5.successfactors.eu/careers?company=dkbservice,%s,%s,\n"
          "bank,https://online.mybank.example/login,%s,bank-pass-xyz,\n"
          "gmail,https://accounts.google.com,%s,mail-pass-xyz,\n"
          "li,https://www.linkedin.com/login,%s,li-pass-xyz,\n"
          "indeed,https://secure.indeed.com/auth,%s,in-pass-xyz,\n"
          "blank,https://x.taleo.net,,,\n" % (B, PW1, B, PW2, B, B, B, B)).encode()
r = J(upload("/api/vault/import", "Google Passwords.csv", google, CB))
ck(r.get("ok") and r.get("stored") == 2 and r.get("ignored") == 4 and r.get("blank") == 1 and r.get("format") == "google/chrome/edge",
   "Google export: 2 ATS accounts stored, 4 others (bank, mail, LinkedIn, Indeed) dropped, 1 blank", r)
sites = sorted(e["site"] for e in J(call("GET", "/api/vault", cookie=CB))["entries"])
ck(sites == ["acme.wd3", "career5.successfactors.eu"], "only the two ATS sites are in his vault", sites)
dump = bytes(open(os.environ["JHW_VAULT_DB"], "rb").read())
ck(all(x not in dump for x in (b"bank-pass-xyz", b"mail-pass-xyz", b"li-pass-xyz", b"mybank", b"accounts.google", b"linkedin")),
   "the dropped rows left NO trace in the database file (not even the site)")
bw = ("folder,favorite,type,name,notes,fields,reprompt,login_uri,login_username,login_password,login_totp\n"
      ",,login,taleo,,,0,https://corp.taleo.net/careersection,%s,taleo-pass-1,\n" % B).encode()
op = ("Title,Url,Username,Password,OTPAuth,Favorite,Archived,Tags,Notes\nicims,https://careers-acme.icims.com/jobs,%s,icims-pass-1,,,,,\n" % B).encode()
ck(J(upload("/api/vault/import", "bitwarden.csv", bw, CB)).get("stored") == 1, "a Bitwarden export is read (login_uri / login_username / login_password)")
ck(J(upload("/api/vault/import", "1password.csv", op, CB)).get("stored") == 1, "a 1Password export is read (Title / Url / Username / Password)")
bad = upload("/api/vault/import", "notes.txt", b"hello world\nno columns here\n", CB)
ck(bad["status"] == 400 and b"no url / username / password columns" in bad["body"], "a file with no login columns is refused, saying what it has")
r2 = J(upload("/api/vault/import", "Google Passwords.csv", google, CB))
ck(r2.get("stored") == 0 and r2.get("updated") == 2, "importing the same export again UPDATES, never duplicates", r2)

print("\n[5] the worker gets exactly its OWN user's account - and nothing else")
ap.start(A, [{"url": "https://x.example/1", "role": "PM", "company": "X"}])
ck(pool.acquire(A)["slot"] == "slot1", "fixture: Alice holds slot1")
T1 = pool.slot_token("slot1")
r = J(call("GET", "/api/autopilot/worker/vault?url=https%3A%2F%2Facme.wd3.myworkdayjobs.com%2Fjob%2F9", token=T1))
ck(r.get("found") and r.get("username") == A and r.get("password") == PW1, "slot1 reads ALICE's Workday account for that tenant", {k: v for k, v in r.items() if k != "password"})
r = J(call("GET", "/api/autopilot/worker/vault?url=https%3A%2F%2Fcareer5.successfactors.eu%2Fx", token=T1))
ck(r.get("found") is False, "slot1 can NOT read Bob's SuccessFactors account (it is Bob's vault, not Alice's)")
ck(call("GET", "/api/autopilot/worker/vault?url=x", token=pool.slot_token("slot2"))["status"] == 409, "a slot nobody leases gets nothing (409)")
r = J(call("GET", "/api/autopilot/worker/vault?url=https%3A%2F%2Fwww.linkedin.com%2Flogin", token=T1))
ck(r.get("found") is False, "a job board is never answered, even if asked")
r = J(call("POST", "/api/autopilot/worker/vault", {"url": "https://globex.wd5.myworkdayjobs.com/c", "username": A, "password": "Gx-test-pass-9", "created": True}, token=T1))
msgs = [m["content"] for m in ec.chat_history(A)] if hasattr(ec, "chat_history") else \
    [x[0] for x in ec._chat_con().execute("SELECT content FROM chat_msgs WHERE owner=?", (A,))]
ck(r.get("ok") and any("globex.wd5" in m and "Vault" in m for m in msgs) and not any("Gx-test-pass-9" in m for m in msgs),
   "an account Electronic CREATED lands in her vault, and she is told in the chat - without the password", msgs[-1:])
ck(not any(p in LOG.getvalue() for p in (PW1, PW2, "Gx-test-pass-9", "taleo-pass-1", "bank-pass-xyz")),
   "no password appears in ANY log line the app printed during all of the above")

print("\n[6] the engine: the vault first, every account written back, and redacted")
import atscreds as AC  # noqa: E402
ck(AC.tenant_of("https://acme.wd3.myworkdayjobs.com/x") == V.site_of("https://acme.wd3.myworkdayjobs.com/x") == "acme.wd3"
   and all(AC.tenant_of(u) == V.site_of(u) for u in ("https://career5.successfactors.eu/careers?company=x", "https://corp.taleo.net/a",
                                                    "https://careers-acme.icims.com/jobs/1")),
   "ONE account boundary: the server's site_of == the engine's tenant_of (copied, asserted equal)")
calls = []


def fake_remote(path, body=None, opener=None):
    calls.append((path, body and {k: ("***" if k == "password" else v) for k, v in body.items()}))
    if body is None:
        return {"found": True, "username": "alice@example.org", "password": "From-vault-77", "site": "acme.wd3"}
    return {"ok": True}
_orig = (AC._remote, os.environ.get("JHW_VAULT_REMOTE"), AC.STORE)
AC._remote, os.environ["JHW_VAULT_REMOTE"], AC.STORE = fake_remote, "1", os.path.join(_TMP, "ats.json")
try:
    acct = AC.account("https://acme.wd3.myworkdayjobs.com/job/1", "x@y.z")
    ck(acct["password"] == "From-vault-77" and acct["exists"] and acct["email"] == "alice@example.org",
       "account() takes the USER'S vault account first (it survives the slot's wipe)", {k: v for k, v in acct.items() if k != "password"})
    AC.remember("https://newco.wd1.myworkdayjobs.com/c", "alice@example.org", "Created-pass-5", created=True)
    ck(calls[-1][0] == "/api/autopilot/worker/vault" and calls[-1][1]["created"] is True, "remember() writes a created account BACK to the vault", calls[-1])
    ck(AC.redact("signed in with From-vault-77") == "signed in with ***", "a vault password is redacted from every engine log line")
finally:
    AC._remote, AC.STORE = _orig[0], _orig[2]
    os.environ.pop("JHW_VAULT_REMOTE", None)
ck(AC.vault_get("https://acme.wd3.myworkdayjobs.com/x") == {}, "without JHW_VAULT_REMOTE (tests, his PC) the engine never reaches out")

print("\n[7] a Pipeline card moved to Applied marks the Job Scout job applied (his ask)")
ap.start(HIS, [{"url": "https://armada.example/cto", "role": "Field CTO, AI Factory", "company": "Armada"}])
with ap._lock, ap._con() as c:
    iid = c.execute("SELECT id FROM items WHERE company='Armada'").fetchone()[0]
    c.execute("UPDATE items SET state='hold', job_id='jid-armada' WHERE id=?", (iid,))
def tailored(jid, url, company, title):
    tracker.record_tailored({"job_id": jid, "email": HIS, "jd": {"url": url, "company": company, "title": title}},
                            files=["resume_x.pdf"])
tailored("jid-armada", "https://armada.example/cto", "Armada", "Field CTO, AI Factory")
r = call("PATCH", "/api/applications/jid-armada", {"stage": "applied"}, cookie=CH)
with ap._lock, ap._con() as c:
    it = dict(c.execute("SELECT state, why FROM items WHERE id=?", (iid,)).fetchone())
ck(r["status"] == 200 and it["state"] == "applied" and "Pipeline" in it["why"], "drag to Applied -> Job Scout says 'Applied by you (Pipeline)'", it)
ck(tracker.get("jid-armada")["stage"] == "applied", "...and the card stays where he put it")
ap.start(HIS, [{"url": "https://later.example/x", "role": "VP Delivery", "company": "Later"}])
with ap._lock, ap._con() as c:
    iid2 = c.execute("SELECT id FROM items WHERE company='Later'").fetchone()[0]
    c.execute("UPDATE items SET job_id='jid-later' WHERE id=?", (iid2,))
tailored("jid-later", "https://later.example/x", "Later", "VP Delivery")
call("PATCH", "/api/applications/jid-later", {"stage": "hr_screen"}, cookie=CH)
with ap._lock, ap._con() as c:
    st2 = c.execute("SELECT state FROM items WHERE id=?", (iid2,)).fetchone()[0]
ck(st2 == "applied" and tracker.get("jid-later")["stage"] == "hr_screen", "a card moved straight to HR screen is applied in Job Scout too, and STAYS at HR screen")
ap.start(HIS, [{"url": "https://rej.example/x", "role": "Head of PMO", "company": "Rej"}])
with ap._lock, ap._con() as c:
    iid3 = c.execute("SELECT id FROM items WHERE company='Rej'").fetchone()[0]
    c.execute("UPDATE items SET job_id='jid-rej' WHERE id=?", (iid3,))
tailored("jid-rej", "https://rej.example/x", "Rej", "Head of PMO")
call("PATCH", "/api/applications/jid-rej", {"stage": "rejected"}, cookie=CH)
with ap._lock, ap._con() as c:
    ck(c.execute("SELECT state FROM items WHERE id=?", (iid3,)).fetchone()[0] != "applied", "Rejected on the board never claims 'applied'")

print("\n[7b] REJECTED both ways, with HIS reason (2026-12-17)")
call("PATCH", "/api/applications/jid-rej", {"stage": "rejected", "note": "The employer rejected me"}, cookie=CH)
with ap._lock, ap._con() as c:
    r3 = dict(c.execute("SELECT state, why FROM items WHERE id=?", (iid3,)).fetchone())
ck(r3["state"] == "rejected" and r3["why"] == "Rejected by you: The employer rejected me",
   "a card moved to Rejected in Pipeline moves the Job Scout job to rejected, with the reason typed on the card", r3)
call("PATCH", "/api/applications/jid-armada", {"stage": "rejected", "note": "no answer for a month"}, cookie=CH)
with ap._lock, ap._con() as c:
    ra = dict(c.execute("SELECT state, why FROM items WHERE id=?", (iid,)).fetchone())
ck(ra["state"] == "rejected" and "no answer for a month" in ra["why"],
   "...also a job that was already APPLIED (the employer said no) - Job Scout follows the board", ra)
ap.start(HIS, [{"url": "https://mudflap.example/doe", "role": "Director of Engineering", "company": "mudflap"}])
with ap._lock, ap._con() as c:
    im = c.execute("SELECT id FROM items WHERE company='mudflap'").fetchone()[0]
    c.execute("UPDATE items SET state='needs_human', job_id='jid-mud' WHERE id=?", (im,))
tailored("jid-mud", "https://mudflap.example/doe", "mudflap", "Director of Engineering")
ck(not J(call("POST", "/api/autopilot/item/%s/reject" % im, {"reason": "x"}, cookie=CA)).get("ok"), "another account cannot reject HIS job")
r = J(call("POST", "/api/autopilot/item/%s/reject" % im, {"reason": "Not my field"}, cookie=CH))
with ap._lock, ap._con() as c:
    rm = dict(c.execute("SELECT state, why FROM items WHERE id=?", (im,)).fetchone())
ck(r.get("ok") and rm["why"] == "Rejected by you: Not my field" and tracker.get("jid-mud")["stage"] == "rejected"
   and "Not my field" in (tracker.get("jid-mud").get("note") or ""),
   "'I rejected it myself' on the job screen: rejected with his reason, and its Pipeline card is in Rejected with it", (rm, r.get("pipeline")))
ck(not ap.retryable("rejected", rm["why"], None), "a job he rejected is never re-scored back to life")
SC = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
PL = open(os.path.join(ROOT, "frontend", "src", "pages", "Pipeline.jsx"), encoding="utf-8").read()
ck("I rejected it myself" in SC and '"/reject", { reason: rejWhy.trim() }' in SC and "Why reject it?" in SC,
   "Job Scout's job screen has 'I rejected it myself', asks WHY (chips + a free field), then posts the reason")
mv = PL.split("async function move(", 1)[1].split("\n  }\n", 1)[0]
ck('to === "rejected"' in mv and "window.prompt(" in mv and "if (why === null) return;" in mv and "{ stage: to, note }" in mv,
   "the Pipeline asks for the reason when a card goes to Rejected; Cancel keeps the card where it is")

print("\n[8] WIRED: the key is minted on the box once, read by jhw-web, every worker asks the vault")
import deploy_direct as DD  # noqa: E402
import yaml  # noqa: E402
rs = DD.remote_script(False)
ck(rs.index("test -s vault.env ||") < rs.index("docker-compose.web.yml up -d") and "chmod 600 vault.env" in rs and "/dev/urandom" in rs,
   "the deploy mints vault.env ONCE (test -s), chmod 600, BEFORE jhw-web starts")
web = yaml.safe_load(open(os.path.join(ROOT, "docker-compose.web.yml")))["services"]["jhw-web"]
ck({"path": "vault.env", "required": False} in web["env_file"], "jhw-web reads vault.env (optional: the site starts without it)")
apc = yaml.safe_load(open(os.path.join(ROOT, "agent", "docker-compose.autopilot.yml")))["services"]
ck(all("JHW_VAULT_REMOTE=1" in apc[n]["environment"] for n in ("jhw-autopilot", "jhw-slot1-worker", "jhw-slot2-worker")),
   "his worker and both slot workers ask the vault")
import pool_agent as PA  # noqa: E402
ck("JHW_VAULT_REMOTE=1" in PA.slot_env({"AUTOPILOT_TOKEN": "m" * 40, "AGENT_PROXY_TOKEN": "p" * 40}, "slot1"), "a fresh slot's env carries it too")
ck(any(l.startswith("cryptography==") for l in open(os.path.join(ROOT, "backend", "requirements.txt"))), "the crypto library is a pinned dependency")

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
