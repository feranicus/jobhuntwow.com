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
CREATE TABLE IF NOT EXISTS workers(name TEXT PRIMARY KEY, seen REAL, item TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS skips(item TEXT PRIMARY KEY, ts REAL);""")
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
    added, dup, bad, requeued = 0, 0, 0, 0
    with _lock, _con() as c:
        c.execute("INSERT INTO campaigns VALUES (?,?,?,?,?,?)",
                  (cid, owner, now, str(query or "")[:200], json.dumps(params or {})[:4000], "active"))
        for j in jobs or []:
            url = str((j or {}).get("url") or "")
            if not url.startswith(("http://", "https://")):
                bad += 1
                continue
            k = url_key(url)
            old = c.execute("SELECT id, state, why, score FROM items WHERE owner=? AND url_key=?", (owner, k)).fetchone()
            if old and retryable(old["state"], old["why"], old["score"]):
                # A JOB THE OLD RULES NEVER REALLY LOOKED AT GETS ANOTHER GO (2026-12-11): unreadable
                # pages (needs_human), holds, failed attempts and keyword-gate rejections on a thin
                # scrape. A job the MODELS rejected, or one that was APPLIED, is never re-queued.
                c.execute("UPDATE items SET campaign=?, state='queued', stage='', attempts=0, lease_until=0, "
                          "worker='', why='', updated=? WHERE id=?", (cid, now, old["id"]))
                requeued += 1
                continue
            if old:
                dup += 1
                continue
            iid = "it-" + uuid.uuid4().hex[:12]
            c.execute("INSERT INTO items (id, campaign, owner, url, url_key, title, company, location, ats,"
                      " state, stage, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (iid, cid, owner, url[:1000], k, str(j.get("role") or j.get("title") or "")[:300],
                       str(j.get("company") or "")[:200], str(j.get("location") or "")[:200],
                       str(j.get("ats") or "")[:40], "queued", "", now, now))
            added += 1
        _event(c, "", cid, "campaign started from the search %r: %d queued, %d re-queued (the old rules never "
               "really read them), %d already done, %d without a link" % (query, added, requeued, dup, bad))
    _log(evt="autopilot_start", campaign=cid, owner=owner, queued=added, requeued=requeued, duplicate=dup, no_link=bad)
    return {"ok": True, "campaign": cid, "queued": added + requeued, "requeued": requeued, "duplicate": dup, "no_link": bad}


RETRY_WHY = ("could not read the posting", "the posting mentions his field")


def retryable(state: str, why: str, score=None) -> bool:
    """PURE. Outcomes about OUR blindness - and a model rejection made by an OLDER qualifier version
    (2026-12-11: v1 called his banking-IT experience 'not cyber/cloud'). His own Skip never is."""
    if state in ("needs_human", "hold", "failed"):
        return True
    if state != "rejected":
        return False
    if any(str(why or "").startswith(w) for w in RETRY_WHY):
        return True
    try:
        sc = json.loads(score) if isinstance(score, str) else (score or {})
    except ValueError:
        sc = {}
    from .qualify import QUALIFIER_V
    return bool(sc.get("votes")) and int(sc.get("qv") or 1) < QUALIFIER_V


def set_campaign_state(owner: str, cid: str, state: str) -> bool:
    if state not in ("active", "paused", "stopped"):
        return False
    with _lock, _con() as c:
        n = c.execute("UPDATE campaigns SET state=? WHERE id=? AND owner=?", (state, cid, owner.lower())).rowcount
        if n:
            _event(c, "", cid, "campaign %s by him" % state)
    return bool(n)


RECENT_PAGE = 50
FINAL_VIEW = ("applied", "rejected", "hold", "needs_human", "failed")


def status(owner: str, events: int = 60, page: int = 0, state: str = "") -> dict:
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
        # PAGED, 50 A PAGE (2026-12-11, his words: "this list of rejected is eating itself"). A state
        # filter narrows it (applied / rejected / hold / needs_human / failed); the counts per state
        # come with it so the page can label the filter buttons.
        states = [state] if state in FINAL_VIEW else list(FINAL_VIEW)
        where = "owner=? AND state IN (%s)" % ",".join("?" * len(states))
        total = c.execute("SELECT COUNT(*) FROM items WHERE " + where, [owner] + states).fetchone()[0]
        pages = max(1, (total + RECENT_PAGE - 1) // RECENT_PAGE)
        page = min(max(0, int(page or 0)), pages - 1)
        out["recent"] = [dict(r) for r in c.execute(
            "SELECT id, title, company, url, state, why, job_id, updated FROM items WHERE " + where +
            " ORDER BY updated DESC LIMIT ? OFFSET ?", [owner] + states + [RECENT_PAGE, page * RECENT_PAGE])]
        out["recent_total"], out["recent_page"], out["recent_pages"] = total, page, pages
        out["recent_state"] = state if state in FINAL_VIEW else ""
        out["recent_counts"] = {st: n for st, n in c.execute(
            "SELECT state, COUNT(*) FROM items WHERE owner=? AND state IN (%s) GROUP BY state"
            % ",".join("?" * len(FINAL_VIEW)), [owner] + list(FINAL_VIEW))}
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
        # PAUSE AND SKIP MUST REACH THE ENGINE (2026-12-11: he pressed Pause and the agent kept
        # browsing Jobicy for 15 minutes). Every report the worker sends gets the answer "keep going?"
        cp = c.execute("SELECT state FROM campaigns WHERE id=?", (r["campaign"],)).fetchone()
        skipped = c.execute("SELECT 1 FROM skips WHERE item=?", (item_id,)).fetchone()
        stop = "skipped" if skipped else ("" if (cp and cp["state"] == "active") else "paused")
        jid = job_id or r["job_id"] or ""
    if state == "applied":
        try:
            from . import tracker
            tracker.record_sent(jid or ("autopilot-" + item_id), email=owner, url=url, employer=company,
                                title=title, status="applied", note="autopilot: " + str(why)[:200], ats=ats)
        except Exception as e:
            _log(evt="autopilot_tracker_error", item=item_id, err="%s: %s" % (type(e).__name__, str(e)[:160]))
    _log(evt="autopilot_step", item=item_id, state=state, stage=stage, why=str(why)[:160])
    return {"ok": True, "go": not stop, "stop": stop}


def request_skip(owner: str, item_id: str) -> bool:
    """His Skip button: the worker kills the engine at its next report (<= 20 s) and moves on."""
    with _lock, _con() as c:
        r = c.execute("SELECT campaign FROM items WHERE id=? AND owner=? AND state='working'",
                      (item_id, str(owner or "").lower())).fetchone()
        if not r:
            return False
        c.execute("INSERT OR REPLACE INTO skips VALUES (?,?)", (item_id, time.time()))
        _event(c, item_id, r["campaign"], "skip requested by him")
    return True


def worker_pause(worker: str, item_id: str, why: str = "") -> bool:
    """A pause that came from TELEGRAM ("stop"/"pause" in the chat): pause the item's campaign, so the
    page shows Resume, and put the item back in the queue so Resume continues with it."""
    now = int(time.time())
    with _lock, _con() as c:
        r = c.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        if not r or r["worker"] != str(worker)[:60]:
            return False
        c.execute("UPDATE campaigns SET state='paused' WHERE id=?", (r["campaign"],))
        if r["state"] == "working":
            c.execute("UPDATE items SET state='queued', lease_until=0, updated=? WHERE id=?", (now, item_id))
        _event(c, item_id, r["campaign"], "campaign paused by him (%s)" % (why or "Telegram"))
    return True


def item_owner(item_id: str) -> dict:
    with _con() as c:
        r = c.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else {}


# ============================================================== THE LOGS, ONE FILE PER SOURCE
# 2026-12-11, his words: "there are no clear logs for anything ... we need separate logs for
# chromium, for the usage of the LLMs, for Stagehand, for Playwright, collected and presented for
# download on Job Scout". The twin's worker uploads the tail of each file every minute; the LLM
# usage log is built HERE from the meter (llm_meter.calls) - the website is where those calls are
# counted, so it is the one home for that log.
LOG_KINDS = {
    "worker": "Autopilot worker (qualify / tailor / apply decisions)",
    "engine": "Playwright / ATS engine (every form field it filled)",
    "chromium": "Chromium + noVNC (browser container)",
    "stagehand": "Stagehand (AI browser service)",
    "llm": "LLM usage (every model call, cost, status)",
    "models": "The 4 models: working or not (per-model calls, failures, latency, last error)",
    "graph": "LangGraph (every node entered, left, retried, failed)",
    "events": "Engine events (events.jsonl - every structured step of every driver)",
    "telegram": "Telegram bridge (questions sent, answers received)",
    "all": "Everything (docker compose logs of all four containers, interleaved)",
}
COMPUTED_LOGS = ("llm", "models")
_OK_STATUS = ("ok", "stop", "length", "tool_calls", "200")


def _ok(status) -> bool:
    s = str(status or "").lower()
    return s in _OK_STATUS or s.startswith("2")
LOG_MAX = int(os.getenv("AUTOPILOT_LOG_MAX", str(3 * 1024 * 1024)))


def logs_dir() -> str:
    d = os.path.join(os.path.dirname(db_path()) or ".", "autopilot_logs")
    os.makedirs(d, exist_ok=True)
    return d


def save_log(kind: str, data: bytes) -> dict:
    """The worker sends the TAIL of a file; we keep the newest LOG_MAX bytes. Unknown kinds refused."""
    if kind not in LOG_KINDS or kind in COMPUTED_LOGS:
        return {"ok": False, "why": "unknown log kind"}
    data = bytes(data or b"")[-LOG_MAX:]
    path = os.path.join(logs_dir(), kind + ".log")
    tmp = path + ".part"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)
    return {"ok": True, "bytes": len(data)}


def _meter_rows(hours: int) -> tuple:
    from . import llm_meter as _m
    ids = sorted(getattr(_m, "AUTOPILOT_IDENTITIES", set()) or set())
    if not ids:
        return ids, []
    con = _m._connect()
    try:
        return ids, con.execute(
            "SELECT ts, caller, model, tin, tout, usd, charged, estimated, ms, status, user FROM calls "
            "WHERE ts >= ? AND user IN (%s) ORDER BY ts" % ",".join("?" * len(ids)),
            [time.time() - hours * 3600] + ids).fetchall()
    finally:
        con.close()


def models_health_text(hours: int = 24) -> str:
    """ARE THE MODELS WORKING? One line per model: calls, failures (by status), latency, cost, the last
    failure. Built from the same meter rows as the usage log, so the two can never disagree."""
    try:
        ids, rows = _meter_rows(hours)
    except Exception as e:
        return "the meter could not be read: %s: %s\n" % (type(e).__name__, str(e)[:200])
    per = {}
    for ts, caller, model, tin, tout, usd, charged, est, ms, st, user in rows:
        d = per.setdefault(str(model), {"n": 0, "bad": 0, "ms": [], "usd": 0.0, "why": {}, "last_bad": None, "last": 0, "callers": set()})
        d["n"] += 1
        d["usd"] += float(charged or 0)
        d["last"] = max(d["last"], ts)
        d["callers"].add(str(caller))
        if _ok(st):
            d["ms"].append(int(ms or 0))
        else:
            d["bad"] += 1
            d["why"][str(st)] = d["why"].get(str(st), 0) + 1
            d["last_bad"] = (ts, str(st), str(caller))
    out = ["# The models used by the autopilot, last %dh (identities: %s)" % (hours, ", ".join(ids) or "none"),
           "# verdict  model                          calls  failed  fail%   median_ms  p95_ms   usd       last call (UTC)       failures by status / last failure"]
    if not per:
        out.append("# NO model calls recorded in this window - either nothing ran, or the calls are not attributed (check the worker log)")
    for model, d in sorted(per.items(), key=lambda kv: -kv[1]["n"]):
        ms = sorted(d["ms"])
        med = ms[len(ms) // 2] if ms else 0
        p95 = ms[min(len(ms) - 1, int(len(ms) * 0.95))] if ms else 0
        rate = 100.0 * d["bad"] / d["n"]
        verdict = "DOWN   " if d["bad"] == d["n"] else ("FLAKY  " if rate >= 20 else "OK     ")
        lb = d["last_bad"]
        out.append("%s  %-30s %5d  %6d  %5.1f%%  %9d  %6d  %.4f   %s   %s%s" % (
            verdict, model[:30], d["n"], d["bad"], rate, med, p95, d["usd"],
            time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(d["last"])),
            ", ".join("%s x%d" % kv for kv in sorted(d["why"].items(), key=lambda kv: -kv[1])) or "-",
            ("; last %s at %s from %s" % (lb[1], time.strftime("%H:%M:%S", time.gmtime(lb[0])), lb[2])) if lb else ""))
    return "\n".join(out) + "\n"


def llm_usage_text(hours: int = 48) -> str:
    """Every model call the autopilot made (his account and the twin's proxy identity), newest last."""
    try:
        from . import llm_meter as _m
        ids = sorted(getattr(_m, "AUTOPILOT_IDENTITIES", set()) or set())
        con = _m._connect()                       # the meter's own connection: schema guaranteed
        try:
            q = ("SELECT ts, caller, model, tin, tout, usd, charged, estimated, ms, status, user FROM calls "
                 "WHERE ts >= ? AND user IN (%s) ORDER BY ts" % ",".join("?" * len(ids))) if ids else None
            rows = con.execute(q, [time.time() - hours * 3600] + ids).fetchall() if q else []
        finally:
            con.close()
    except Exception as e:
        return "LLM usage could not be read: %s: %s\n" % (type(e).__name__, str(e)[:200])
    out = ["# LLM calls by the autopilot (identities: %s), last %dh" % (", ".join(ids) or "none", hours),
           "# time(UTC)            model                         caller                    in    out   usd       ms     status  user"]
    tot = 0.0
    for ts, caller, model, tin, tout, usd, charged, est, ms, st, user in rows:
        tot += float(charged or 0)
        out.append("%s  %-28s  %-24s %5d %5d  %.5f%s %6d  %-6s  %s" % (
            time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ts)), str(model)[:28], str(caller)[:24],
            int(tin or 0), int(tout or 0), float(charged or 0), "~" if est else " ", int(ms or 0), str(st)[:6], user))
    out.append("# %d call(s), $%.4f charged (~ = tokens estimated)" % (len(rows), tot))
    return "\n".join(out) + "\n"


def read_log(kind: str, tail: int = 0) -> bytes:
    """`tail` > 0 = only the last N bytes, cut at a line start (the live window polls this)."""
    data = _read_log(kind)
    if tail and len(data) > tail:
        data = data[-tail:]
        nl = data.find(b"\n")
        data = data[nl + 1:] if 0 <= nl < 4096 else data
    return data


def _read_log(kind: str) -> bytes:
    if kind == "llm":
        return llm_usage_text().encode("utf-8")
    if kind == "models":
        return models_health_text().encode("utf-8")
    if kind not in LOG_KINDS:
        return b""
    try:
        with open(os.path.join(logs_dir(), kind + ".log"), "rb") as fh:
            return fh.read()
    except OSError:
        return ("(no %s log has arrived from the twin yet - the worker uploads it every minute)\n" % kind).encode()
