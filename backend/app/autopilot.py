"""AUTOPILOT - "Start Qualifying & Applying" (2026-12-11). The website is the CONTROL PLANE.

He runs a Job Scout search, presses the button, and every job in that search becomes an ITEM in a
durable queue here (DATA_DIR/autopilot.sqlite). A worker - the browser agent on the staging twin -
CLAIMS one item at a time over a token-authenticated API, and reports each step back. Nothing about
a job's progress lives only in the worker, so a crashed worker, a rebooted twin (the release gate
reboots it on every ship) or a lost connection costs at most that item's LEASE: it is re-claimed
and resumed from the stage it last reported. That is the checkpoint, and it is why no second state
store (LangGraph's, Redis) is needed: the queue IS the graph's state.

Item states (one way, except a lease expiry puts `working` back to `queued`):
    queued -> working(stage: fetching|qualifying|tailoring|applying) -> applied
                                                                    -> rejected   (not for him, with why)
                                                                    -> hold       (models could not agree / budget)
                                                                    -> needs_human (blocked: captcha, login, missing fact)
                                                                    -> failed     (MAX_ATTEMPTS used up, with the last error)
`applied` writes the Pipeline row (tracker.record_sent) - the same row the Tailor step created.

Who may use it: AUTOPILOT_USERS (his account only, for now). The worker proves itself with
AUTOPILOT_TOKEN (Authorization: Bearer ...), compared in constant time; it never holds a session."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
import threading
import time
import uuid

try:
    from .settings import DATA_DIR
except Exception:                       # standalone
    DATA_DIR = os.getenv("DATA_DIR", "/data")

USERS = {u.strip().lower() for u in os.getenv("AUTOPILOT_USERS", "feranicus@gmail.com").split(",") if u.strip()}
LEASE_S = int(os.getenv("AUTOPILOT_LEASE_S", str(30 * 60)))
MAX_ATTEMPTS = int(os.getenv("AUTOPILOT_MAX_ATTEMPTS", "3"))
STATES = ("queued", "working", "applied", "rejected", "hold", "needs_human", "failed")
FINAL = ("applied", "rejected", "failed")
STAGES = ("fetching", "qualifying", "tailoring", "applying")
_lock = threading.Lock()


def db_path() -> str:
    return os.getenv("AUTOPILOT_DB", "") or os.path.join(str(DATA_DIR), "autopilot.sqlite")


def _log(**k):
    try:
        print(json.dumps(dict(k, ts=time.time(), service="jhw-web")), flush=True)
    except Exception as e:
        print("autopilot log failed: %s" % type(e).__name__, flush=True)


def _con():
    os.makedirs(os.path.dirname(db_path()) or ".", exist_ok=True)
    c = sqlite3.connect(db_path(), timeout=30)
    c.row_factory = sqlite3.Row
    c.executescript("""
CREATE TABLE IF NOT EXISTS campaigns(id TEXT PRIMARY KEY, owner TEXT, created INTEGER, query TEXT,
  params TEXT, state TEXT);
CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY, campaign TEXT, owner TEXT, url TEXT, url_key TEXT,
  title TEXT, company TEXT, location TEXT, ats TEXT, state TEXT, stage TEXT, attempts INTEGER DEFAULT 0,
  lease_until INTEGER DEFAULT 0, worker TEXT, why TEXT, score TEXT, job_id TEXT, created INTEGER,
  updated INTEGER);
CREATE INDEX IF NOT EXISTS items_state ON items(state, created);
CREATE INDEX IF NOT EXISTS items_key ON items(owner, url_key);
CREATE TABLE IF NOT EXISTS events(item TEXT, campaign TEXT, ts REAL, line TEXT);
CREATE TABLE IF NOT EXISTS workers(name TEXT PRIMARY KEY, seen REAL, item TEXT, note TEXT);""")
    return c


def allowed(email: str) -> bool:
    return str(email or "").strip().lower() in USERS


def token_ok(header: str) -> bool:
    """Bearer token, constant-time. An UNSET token refuses everything (never 'open by default')."""
    want = os.getenv("AUTOPILOT_TOKEN", "")
    got = str(header or "")
    if got.lower().startswith("bearer "):
        got = got[7:].strip()
    return bool(want) and len(want) >= 24 and hmac.compare_digest(got.encode(), want.encode())


def url_key(url: str) -> str:
    u = str(url or "").strip().lower().split("#")[0].split("?")[0].rstrip("/")
    return hashlib.sha1(u.encode()).hexdigest()[:20]


def _event(c, item, campaign, line):
    c.execute("INSERT INTO events VALUES (?,?,?,?)", (item, campaign, time.time(), str(line)[:600]))


# ------------------------------------------------------------------------------- his side
def start(owner: str, jobs: list, query: str = "", params: dict | None = None) -> dict:
    """A search's jobs -> a campaign. A URL he already has in ANY campaign is not queued twice
    (an application is sent once; a rejected job stays rejected)."""
    owner = str(owner or "").strip().lower()
    if not allowed(owner):
        return {"ok": False, "why": "the autopilot is not enabled for this account"}
    cid = "ap-" + uuid.uuid4().hex[:10]
    now = int(time.time())
    added, dup, bad = 0, 0, 0
    with _lock, _con() as c:
        c.execute("INSERT INTO campaigns VALUES (?,?,?,?,?,?)",
                  (cid, owner, now, str(query or "")[:200], json.dumps(params or {})[:4000], "active"))
        for j in jobs or []:
            url = str((j or {}).get("url") or "")
            if not url.startswith(("http://", "https://")):
                bad += 1
                continue
            k = url_key(url)
            if c.execute("SELECT 1 FROM items WHERE owner=? AND url_key=?", (owner, k)).fetchone():
                dup += 1
                continue
            iid = "it-" + uuid.uuid4().hex[:12]
            c.execute("INSERT INTO items (id, campaign, owner, url, url_key, title, company, location, ats,"
                      " state, stage, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (iid, cid, owner, url[:1000], k, str(j.get("role") or j.get("title") or "")[:300],
                       str(j.get("company") or "")[:200], str(j.get("location") or "")[:200],
                       str(j.get("ats") or "")[:40], "queued", "", now, now))
            added += 1
        _event(c, "", cid, "campaign started from the search %r: %d queued, %d already in a campaign, %d without a link"
               % (query, added, dup, bad))
    _log(evt="autopilot_start", campaign=cid, owner=owner, queued=added, duplicate=dup, no_link=bad)
    return {"ok": True, "campaign": cid, "queued": added, "duplicate": dup, "no_link": bad}


def set_campaign_state(owner: str, cid: str, state: str) -> bool:
    if state not in ("active", "paused", "stopped"):
        return False
    with _lock, _con() as c:
        n = c.execute("UPDATE campaigns SET state=? WHERE id=? AND owner=?", (state, cid, owner.lower())).rowcount
        if n:
            _event(c, "", cid, "campaign %s by him" % state)
    return bool(n)


def status(owner: str, events: int = 60) -> dict:
    owner = str(owner or "").strip().lower()
    out = {"allowed": allowed(owner), "campaigns": [], "workers": [], "events": []}
    if not out["allowed"]:
        return out
    with _con() as c:
        for cp in c.execute("SELECT * FROM campaigns WHERE owner=? ORDER BY created DESC LIMIT 10", (owner,)):
            counts = {s: 0 for s in STATES}
            for st, n in c.execute("SELECT state, COUNT(*) FROM items WHERE campaign=? GROUP BY state", (cp["id"],)):
                counts[st] = n
            cur = [dict(r) for r in c.execute(
                "SELECT id, title, company, url, stage, worker, updated FROM items WHERE campaign=? AND state='working'",
                (cp["id"],))]
            out["campaigns"].append({"id": cp["id"], "query": cp["query"], "created": cp["created"],
                                     "state": cp["state"], "counts": counts, "total": sum(counts.values()),
                                     "working": cur})
        now = time.time()
        out["workers"] = [{"name": r["name"], "seen_s": int(now - r["seen"]), "item": r["item"], "note": r["note"],
                           "alive": now - r["seen"] < 180} for r in c.execute("SELECT * FROM workers ORDER BY seen DESC")]
        ids = [cp["id"] for cp in out["campaigns"]]
        if ids:
            out["events"] = [{"ts": r["ts"], "item": r["item"], "line": r["line"]} for r in c.execute(
                "SELECT * FROM events WHERE campaign IN (%s) ORDER BY ts DESC LIMIT ?" % ",".join("?" * len(ids)),
                ids + [int(events)])]
        out["recent"] = [dict(r) for r in c.execute(
            "SELECT id, title, company, url, state, why, job_id, updated FROM items WHERE owner=? AND state IN "
            "('applied','rejected','hold','needs_human','failed') ORDER BY updated DESC LIMIT 40", (owner,))]
    return out


# ------------------------------------------------------------------------------- the worker's side
def heartbeat(worker: str, item: str = "", note: str = "") -> None:
    with _lock, _con() as c:
        c.execute("INSERT OR REPLACE INTO workers VALUES (?,?,?,?)", (str(worker)[:60], time.time(), item, str(note)[:200]))


def claim(worker: str) -> dict:
    """The oldest queued item of an ACTIVE campaign, or one whose lease expired (its worker died).
    An item that has used MAX_ATTEMPTS fails with its last reason instead of looping forever."""
    now = int(time.time())
    with _lock, _con() as c:
        for r in c.execute("SELECT i.* FROM items i JOIN campaigns cp ON cp.id=i.campaign "
                           "WHERE cp.state='active' AND (i.state='queued' OR (i.state='working' AND i.lease_until<?)) "
                           "ORDER BY CASE WHEN i.state='working' THEN 0 ELSE 1 END, i.created LIMIT 20", (now,)).fetchall():
            # an ABANDONED job first: it was already in progress, and it may be half-applied
            if r["attempts"] >= MAX_ATTEMPTS:
                c.execute("UPDATE items SET state='failed', updated=? WHERE id=?", (now, r["id"]))
                _event(c, r["id"], r["campaign"], "FAILED after %d attempts: %s - %s" % (r["attempts"], r["title"], r["why"] or "no reason reported"))
                continue
            resumed = r["state"] == "working"
            c.execute("UPDATE items SET state='working', worker=?, lease_until=?, attempts=attempts+1, updated=? WHERE id=?",
                      (str(worker)[:60], now + LEASE_S, now, r["id"]))
            _event(c, r["id"], r["campaign"], "%s %s - %s (attempt %d)%s" % (
                "RESUMED" if resumed else "claimed", r["title"], r["company"], r["attempts"] + 1,
                (" from stage %s, the previous worker's lease expired" % r["stage"]) if resumed else ""))
            d = dict(r)
            d.update(state="working", attempts=r["attempts"] + 1)
            return {"item": d}
    return {"item": None}


def report(worker: str, item_id: str, state: str = "working", stage: str = "", why: str = "",
           score=None, job_id: str = "", line: str = "") -> dict:
    """One step of one item. Refuses a worker that does not hold the lease (a resumed item has a new
    holder), a state outside STATES, and any change to an item that is already final."""
    if state not in STATES or (stage and stage not in STAGES):
        return {"ok": False, "why": "unknown state/stage"}
    now = int(time.time())
    with _lock, _con() as c:
        r = c.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        if not r:
            return {"ok": False, "why": "no such item"}
        if r["state"] in FINAL:
            return {"ok": False, "why": "the item is already %s" % r["state"]}
        if r["worker"] != str(worker)[:60] or r["state"] != "working":
            return {"ok": False, "why": "this worker does not hold the item"}
        c.execute("UPDATE items SET state=?, stage=?, why=COALESCE(NULLIF(?,''),why), score=COALESCE(?,score), "
                  "job_id=COALESCE(NULLIF(?,''),job_id), lease_until=?, updated=? WHERE id=?",
                  (state, stage or r["stage"], str(why)[:500], json.dumps(score) if score is not None else None,
                   str(job_id)[:120], (now + LEASE_S) if state == "working" else 0, now, item_id))
        msg = line or ("%s%s: %s - %s%s" % (state.upper(), ("/" + stage) if stage else "", r["title"], r["company"],
                                              (" (%s)" % why) if why else ""))
        _event(c, item_id, r["campaign"], msg)
        owner, url, title, company, ats = r["owner"], r["url"], r["title"], r["company"], r["ats"]
        jid = job_id or r["job_id"] or ""
    if state == "applied":
        try:
            from . import tracker
            tracker.record_sent(jid or ("autopilot-" + item_id), email=owner, url=url, employer=company,
                                title=title, status="applied", note="autopilot: " + str(why)[:200], ats=ats)
        except Exception as e:
            _log(evt="autopilot_tracker_error", item=item_id, err="%s: %s" % (type(e).__name__, str(e)[:160]))
    _log(evt="autopilot_step", item=item_id, state=state, stage=stage, why=str(why)[:160])
    return {"ok": True}


def item_owner(item_id: str) -> dict:
    with _con() as c:
        r = c.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else {}
