"""Administrator view of every account: who exists, who is on the site now, from which addresses,
and everything each one produced.

READ-ONLY, ADMIN-ONLY (main.py wires every route through auth.require_admin, server-side). Nothing
here changes an account. Three sources, each named in the answer so a gap reads as a gap:
  * users.sqlite      - every account (never the password hash)
  * tracker           - every tailored application, its files and stage
  * the event record  - evt=http lines carry `user` and `ip`, so "last seen" and "from where" are
                        MEASURED, not stored twice. An unreadable record says so; it never reads as
                        "nobody has been here".
"""
from __future__ import annotations

import os
import sqlite3
import time

from . import users, tracker, security

LIVE_S = int(os.environ.get("JHW_ADMIN_LIVE_S", "600"))      # "on the site now" = seen in 10 min
WINDOW_H = float(os.environ.get("JHW_ADMIN_WINDOW_H", "720"))  # addresses over the last 30 days
# Synthetic accounts our OWN release gate creates on the staging twin (RFC 2606 / 6761 names).
# Labelled, never hidden: an account that exists must be visible to the administrator.
SYNTHETIC_TLDS = (".invalid", ".test", ".example", ".localhost")


def _all_accounts() -> list:
    try:
        with sqlite3.connect(users._PATH) as c:
            c.row_factory = sqlite3.Row
            rs = c.execute("SELECT email, created_at, verified_at, last_login FROM users "
                           "ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rs]
    except Exception as e:
        print('{"evt":"admin_users_unreadable","err":"%s"}' % type(e).__name__, flush=True)
        return []


def _activity(window_h=WINDOW_H):
    """{email: {"last_seen", "requests", "ips": {ip: {"n","first","last","country"}}}}, source."""
    evs, source = security.read_events(window_h=window_h)
    out = {}
    for d in evs:
        if d.get("evt") != "http":
            continue
        u = str(d.get("user") or "").strip().lower()
        if not u:
            continue
        ts = float(d.get("ts") or 0)
        a = out.setdefault(u, {"last_seen": 0.0, "requests": 0, "ips": {}})
        a["requests"] += 1
        a["last_seen"] = max(a["last_seen"], ts)
        ip = str(d.get("ip") or "-")
        i = a["ips"].setdefault(ip, {"n": 0, "first": ts, "last": ts, "country": d.get("country") or "-"})
        i["n"] += 1
        i["first"], i["last"] = min(i["first"], ts), max(i["last"], ts)
    return out, source


def _apps(email: str, limit=500) -> list:
    try:
        return tracker.rows(since_ts=0, email=email, limit=limit)
    except Exception as e:
        print('{"evt":"admin_tracker_unreadable","err":"%s"}' % type(e).__name__, flush=True)
        return []


def synthetic(email: str) -> bool:
    return str(email or "").lower().endswith(SYNTHETIC_TLDS)


def overview(now=None) -> dict:
    now = now or time.time()
    act, source = _activity()
    rows = []
    for a in _all_accounts():
        e = a["email"]
        s = act.get(e, {})
        apps = _apps(e)
        rows.append({
            "email": e, "created": a.get("created_at"), "verified": bool(a.get("verified_at")),
            "last_login": a.get("last_login"),
            "last_seen": s.get("last_seen") or None,
            "live": bool(s.get("last_seen")) and now - s["last_seen"] <= LIVE_S,
            "requests": s.get("requests") if source.get("readable") else None,
            "addresses": len(s.get("ips", {})) if source.get("readable") else None,
            "applications": len(apps),
            "synthetic": synthetic(e),
        })
    return {"users": rows, "live_window_s": LIVE_S, "activity_source": source,
            "counts": {"accounts": len(rows), "live": sum(1 for r in rows if r["live"]),
                       "synthetic": sum(1 for r in rows if r["synthetic"])}}


def detail(email: str) -> dict:
    e = users.norm_email(email)
    acct = next((a for a in _all_accounts() if a["email"] == e), None)
    if not acct:
        return {"known": False, "email": e}
    act, source = _activity()
    s = act.get(e, {})
    apps = []
    for r in _apps(e):
        files = r.get("files")
        if isinstance(files, str):
            try:
                import json
                files = json.loads(files or "[]")
            except Exception:
                files = []
        apps.append({k: r.get(k) for k in ("job_id", "employer", "title", "location", "jd_url",
                                           "stage", "created_ts", "sent_ts", "ats", "confirmed")}
                    | {"files": [f for f in (files or []) if isinstance(f, str)]})
    ips = sorted(({"ip": ip} | v for ip, v in s.get("ips", {}).items()),
                 key=lambda x: x["last"], reverse=True)
    return {"known": True, "email": e, "synthetic": synthetic(e),
            "created": acct.get("created_at"), "verified": bool(acct.get("verified_at")),
            "last_login": acct.get("last_login"), "last_seen": s.get("last_seen") or None,
            "ips": ips if source.get("readable") else None, "activity_source": source,
            "applications": apps}

