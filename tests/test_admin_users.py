"""The administrator's user view: every account, who is live, from which addresses, what they made.
Admin-only on the server, no password hash ever leaves, an unreadable record is None not 0, and the
release gate's own synthetic account is LABELLED rather than hidden."""
import json
import os
import sys
import tempfile
import time

os.environ["AUTOPILOT_USERS"] = "owner@example.org"      # an invented account: no real address in a test
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_TMP = tempfile.mkdtemp()
os.environ.update(EXTRA_ADMIN_EMAILS="owner@example.org,admin@example.org", JHW_AUTOPILOT_IDENTITIES="owner@example.org,proxy:165.245.244.174")   # invented accounts
os.environ["DATA_DIR"] = _TMP
os.environ.setdefault("SESSION_SECRET", "test-secret")
os.environ["ALERTS_ENABLED"] = "0"
os.environ["EVENTS_LOG"] = os.path.join(_TMP, "events.log")
os.environ["JHW_TRACKER_DB"] = os.path.join(_TMP, "tracker.sqlite")
os.environ["JHW_METER_DB"] = os.path.join(_TMP, "meter.sqlite")

from app import users, tracker, security, admin_users, auth   # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % d) if d != "" else ""))
    if not c:
        FAILS.append(m)


users._PATH = os.path.join(_TMP, "users.sqlite")
users.create_user("real@example.org", "a-long-password-1")
users.mark_verified("real@example.org")
users.create_user("gate@staging.invalid", "a-long-password-2")
tracker.record_tailored({"job_id": "20261209-120000-acme-pm-aaaaaa", "email": "real@example.org",
                         "created": int(time.time()),
                         "jd": {"company": "Acme", "title": "Project Manager"}},
                        files=["resume_acme_project-manager.pdf", "cover_letter_acme_project-manager.pdf"])
now = time.time()
with open(os.environ["EVENTS_LOG"], "w", encoding="utf-8") as fh:
    for ip, ago in (("198.51.100.7", 60), ("198.51.100.7", 30), ("203.0.113.5", 7200)):
        fh.write(json.dumps({"evt": "http", "service": security.SERVICE, "user": "real@example.org",
                             "ip": ip, "ts": now - ago, "country": "DE"}) + "\n")
    fh.write(json.dumps({"evt": "http", "service": "someone-else", "user": "real@example.org",
                         "ip": "192.0.2.1", "ts": now}) + "\n")
security.EVENTS_LOG = os.environ["EVENTS_LOG"]

o = admin_users.overview(now)
by = {r["email"]: r for r in o["users"]}
ck(set(by) == {"real@example.org", "gate@staging.invalid"}, "every account is listed", sorted(by))
ck(by["real@example.org"]["live"] is True, "seen a minute ago reads LIVE")
ck(by["gate@staging.invalid"]["synthetic"] and not by["gate@staging.invalid"]["live"],
   "the release gate's own account is LABELLED synthetic, not hidden")
ck(by["real@example.org"]["addresses"] == 2, "addresses are counted from OUR service only",
   by["real@example.org"]["addresses"])
ck(by["real@example.org"]["applications"] == 1, "his applications are counted", by["real@example.org"])
d = admin_users.detail("real@example.org")
ck([i["ip"] for i in d["ips"]] == ["198.51.100.7", "203.0.113.5"] and d["ips"][0]["n"] == 2,
   "detail lists every address, newest first, with a count", d["ips"])
ck(d["applications"] and d["applications"][0]["employer"] == "Acme"
   and "resume_acme_project-manager.pdf" in d["applications"][0]["files"],
   "detail carries what he made: employer, role, files", d["applications"])
ck("password_hash" not in json.dumps(d) and "password_hash" not in json.dumps(o),
   "no password hash ever leaves this module")
security.EVENTS_LOG = os.path.join(_TMP, "nope.log")
o2 = admin_users.overview(now)
ck(o2["users"][0]["requests"] is None and not o2["activity_source"]["readable"],
   "an unreadable event record is None with a reason, never 0")
ck(admin_users.detail("nobody@example.org")["known"] is False, "an unknown account is known:false")

# the operator signs in as this address; it must be an administrator
ck(auth.is_admin("owner@example.org") and auth.is_admin("admin@example.org"),
   "both of his addresses are administrators")
ck(not auth.is_admin("real@example.org"), "an ordinary account is not")

# THE ROUTES ARE ADMIN-ONLY ON THE SERVER, not hidden in a menu
src = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
import re  # noqa: E402
# DOCTRINE REWRITTEN 2026-12-15: this said "three admin user routes exist" (list, detail, artifact). His order
# "logs ... and restart ... for every user" added the Electronic view, the per-user logs, the per-user restart
# and the fleet. The property was never the COUNT - it is that every /api/admin route, GET or POST, depends on
# require_admin. So: the known routes must exist (a floor), and ALL of them must be admin-only.
routes = re.findall(r'@app\.(?:get|post)\("(/api/admin/[^"]*)"\)\s*\ndef \w+\(([^)]*)\)', src)
_want = {"/api/admin/users", "/api/admin/users/{email}", "/api/admin/users/{email}/artifacts/{job_id}/{filename}",
         "/api/admin/fleet", "/api/admin/users/{email}/electronic", "/api/admin/users/{email}/logs/{kind}",
         "/api/admin/users/{email}/restart"}
ck(_want <= {r[0] for r in routes}, "the admin user + fleet routes exist", sorted(_want - {r[0] for r in routes}))
ck(all("require_admin" in sig for _, sig in routes), "every /api/admin route (GET and POST) depends on require_admin",
   [r[0] for r in routes if "require_admin" not in r[1]])

# the public signup refuses an address that can never receive the code
for bad in ("x@staging.invalid", "x@foo.test", "x@foo.example", "x@host.localhost"):
    ck(auth.undeliverable_reason(bad), "signup refuses %s" % bad)
ck(not auth.undeliverable_reason("someone@gmail.com"), "a real address is accepted")

# THE TWIN NEVER MESSAGES HIM - at the transport, for every feed, even with a bot token present
from app import notify, observability  # noqa: E402
sent = []
notify.TG_TOKEN = "123:not-a-real-token"
notify._tg_chats = lambda: ["1"]
import urllib.request as _ur  # noqa: E402
_real = _ur.urlopen
_ur.urlopen = lambda *a, **k: sent.append(a) or (_ for _ in ()).throw(OSError("blocked in test"))
os.environ["ALERT_DELIVERY"] = "0"
r1 = notify.telegram("New job description - resume tailored")
r2 = observability.notify_telegram("Visitor on www.jobhw.org")
ck(r1 is False and r2 is False and not sent, "with ALERT_DELIVERY=0 nothing reaches Telegram, from either sender", len(sent))
os.environ.pop("ALERT_DELIVERY")
notify.telegram("production would send this")
ck(len(sent) >= 1, "NEGATIVE: without the switch the same call does try to send (so the check above is real)", len(sent))
_ur.urlopen = _real
print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
