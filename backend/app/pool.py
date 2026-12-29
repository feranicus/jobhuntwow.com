"""THE STANDBY POOL (2026-12-13, his order): every feature he has - scoring, the Chrome sandbox, mass
applying - for ANY signed-in user, on the same staging twin.

    his account            -> his own stack (jhw-ap-*), exactly as before ("main")
    anybody else           -> one of SLOTS standby stacks (jhw-ap-slotN-*), leased for the length of
                              their search; none free = a WAITLIST, first come first served

A slot's containers EXIST but are STOPPED until a lease starts them - asleep they cost no CPU and no
RAM. When the lease ends (he pauses/stops his search, logs out, has nothing left to do for
IDLE_RELEASE_S, or someone has waited and he has held it MAX_LEASE_S) the slot goes to `wiping`: the
host agent on the twin (autopilot_deploy.POOL_AGENT) REMOVES the containers and their volumes and
deletes the slot's files - browser profile, cookies, logs, learned answers, ATS accounts, documents -
and only then reports `wiped`. A slot is never handed to anyone while it is `wiping`: if the wipe
never confirms, the slot stays out of service, which is the safe failure.

Isolation, by construction rather than by care:
  * each slot worker holds its OWN tokens, derived from the master secrets with HMAC and the slot name -
    it can claim only its leaseholder's jobs, touch only their items, and its model calls are charged to
    THAT user's per-user budget. It never holds the master token, his Telegram, his home IP (Tailscale),
    his candidate.md, his templates or his ATS password - none of those are mounted or in its env.
  * A FULL MEMBER (members.py, 28 Dec 2026) is the one exception he ordered: their worker may leave through his home address and write
    from THEIR OWN mailbox. The website says so before every job (kit: home, mail); the wipe stays the same.
  * the website, not the slot, decides whose jobs a slot sees (claim is scoped server-side).
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time

from . import autopilot as ap

SLOTS = tuple("slot%d" % i for i in range(1, max(0, int(os.getenv("AUTOPILOT_SLOTS", "2"))) + 1))
POOL_ON = os.getenv("AUTOPILOT_POOL", "1") == "1"
IDLE_RELEASE_S = int(os.getenv("AUTOPILOT_IDLE_RELEASE_S", "600"))
MAX_LEASE_S = int(os.getenv("AUTOPILOT_MAX_LEASE_S", str(2 * 3600)))
LIVE = ("starting", "active")


def _derived(env: str, label: str) -> str:
    """A slot's own secret: HMAC(master, label). Empty when the master is unset or short - never 'open'."""
    master = os.getenv(env, "")
    if len(master) < 24:
        return ""
    return hmac.new(master.encode(), label.encode(), hashlib.sha256).hexdigest()[:48]


def slot_token(slot: str) -> str:
    return _derived("AUTOPILOT_TOKEN", "worker:" + slot) if slot in SLOTS else ""


def slot_proxy_token(slot: str) -> str:
    return _derived("AGENT_PROXY_TOKEN", "proxy:" + slot) if slot in SLOTS else ""


def _bearer(header: str) -> str:
    got = str(header or "")
    return got[7:].strip() if got.lower().startswith("bearer ") else got.strip()


def identity(header: str) -> str:
    """'main' (his worker), a slot name, or '' (refused). Constant-time comparisons."""
    if ap.token_ok(header):
        return "main"
    got = _bearer(header).encode()
    for s in SLOTS:
        t = slot_token(s)
        if t and hmac.compare_digest(got, t.encode()):
            return s
    return ""


def proxy_slot(token: str) -> str:
    """Which slot a model-proxy token belongs to ('' = not a slot token)."""
    got = str(token or "").encode()
    for s in SLOTS:
        t = slot_proxy_token(s)
        if t and hmac.compare_digest(got, t.encode()):
            return s
    return ""


def _con():
    c = ap._con()
    c.executescript("""
CREATE TABLE IF NOT EXISTS slots(slot TEXT PRIMARY KEY, owner TEXT, state TEXT, since REAL, reason TEXT, seen REAL);
CREATE TABLE IF NOT EXISTS waitlist(owner TEXT PRIMARY KEY, since REAL);
CREATE TABLE IF NOT EXISTS restarts(id TEXT PRIMARY KEY, what TEXT, ts REAL, requested_by TEXT, state TEXT,
  ok INTEGER, out TEXT, done_ts REAL);""")
    try:                                    # 2026-12-15: a slot restart names the user it is FOR
        c.execute("ALTER TABLE restarts ADD COLUMN target TEXT DEFAULT ''")
    except Exception:
        pass                                # already there
    for s in SLOTS:
        c.execute("INSERT OR IGNORE INTO slots VALUES (?,?,?,?,?,?)", (s, "", "free", 0, "", 0))
    return c


def _has_work(c, owner: str) -> bool:
    if ap.letters(owner):                   # letters that wait, and people somebody asked for, need the member's browser too
        from . import linkedin as _li, mailrun as _mr
        _mr._table(c)
        _li._table(c)
        if c.execute("SELECT 1 FROM li_search WHERE LOWER(owner)=? AND state IN ('waiting', 'running') LIMIT 1", (owner,)).fetchone() or _mr.due(c, [owner], time.time()):
            return True
    return bool(c.execute(
        "SELECT 1 FROM items i JOIN campaigns cp ON cp.id=i.campaign WHERE cp.owner=? AND cp.state='active' "
        "AND (i.state IN ('queued','qualified') OR i.state='working') LIMIT 1", (owner,)).fetchone())


def _release(c, slot: str, reason: str) -> None:
    c.execute("UPDATE slots SET state='wiping', reason=?, since=? WHERE slot=? AND state IN ('starting','active')",
              (reason, time.time(), slot))
    # its leased-out items go back to the queue, so his search continues on the next slot he gets
    c.execute("UPDATE items SET state='queued', lease_until=0, worker='' WHERE state='working' AND worker LIKE ?",
              ("%s:%%" % slot,))
    ap._log(evt="pool_release", slot=slot, reason=reason)


def _promote(c, now: float) -> None:
    """Free slots go to the waitlist, oldest first - only to someone who still has work."""
    for (slot,) in c.execute("SELECT slot FROM slots WHERE state='free' ORDER BY slot").fetchall():
        while True:
            w = c.execute("SELECT owner FROM waitlist ORDER BY since LIMIT 1").fetchone()
            if not w:
                return
            c.execute("DELETE FROM waitlist WHERE owner=?", (w["owner"],))
            if _has_work(c, w["owner"]) and not c.execute(
                    "SELECT 1 FROM slots WHERE owner=? AND state IN ('starting','active')", (w["owner"],)).fetchone():
                c.execute("UPDATE slots SET owner=?, state='starting', since=?, reason='', seen=? WHERE slot=?",
                          (w["owner"], now, now, slot))
                ap._log(evt="pool_lease", slot=slot, owner=w["owner"], via="waitlist")
                break


def acquire(owner: str) -> dict:
    """His Start / Resume. -> {"slot": "main"|slotN|"", "state", "position"}."""
    owner = str(owner or "").strip().lower()
    if ap.is_main(owner):
        return {"slot": "main", "state": "active", "position": 0}
    now = time.time()
    with ap._lock, _con() as c:
        r = c.execute("SELECT slot, state FROM slots WHERE owner=? AND state IN ('starting','active')", (owner,)).fetchone()
        if r:
            c.execute("UPDATE slots SET seen=? WHERE slot=?", (now, r["slot"]))
            return {"slot": r["slot"], "state": r["state"], "position": 0}
        free = c.execute("SELECT slot FROM slots WHERE state='free' ORDER BY slot LIMIT 1").fetchone()
        waiting = c.execute("SELECT COUNT(*) FROM waitlist").fetchone()[0]
        if free and not waiting:
            c.execute("UPDATE slots SET owner=?, state='starting', since=?, reason='', seen=? WHERE slot=?",
                      (owner, now, now, free["slot"]))
            ap._log(evt="pool_lease", slot=free["slot"], owner=owner, via="start")
            return {"slot": free["slot"], "state": "starting", "position": 0}
        c.execute("INSERT OR IGNORE INTO waitlist VALUES (?,?)", (owner, now))
        pos = [w[0] for w in c.execute("SELECT owner FROM waitlist ORDER BY since")].index(owner) + 1
        _promote(c, now)
        r = c.execute("SELECT slot, state FROM slots WHERE owner=? AND state IN ('starting','active')", (owner,)).fetchone()
        if r:
            return {"slot": r["slot"], "state": r["state"], "position": 0}
    return {"slot": "", "state": "waiting", "position": pos}


def release_owner(owner: str, reason: str) -> bool:
    """Pause/stop with nothing else running, or log out: his slot is wiped; he leaves the waitlist."""
    owner = str(owner or "").strip().lower()
    if not owner or ap.is_main(owner):
        return False
    with ap._lock, _con() as c:
        c.execute("DELETE FROM waitlist WHERE owner=?", (owner,))
        r = c.execute("SELECT slot FROM slots WHERE owner=? AND state IN ('starting','active')", (owner,)).fetchone()
        if not r:
            return False
        _release(c, r["slot"], reason)
    return True


def owner_for(slot: str) -> str:
    """The leaseholder a slot works for RIGHT NOW ('' while free or wiping - nothing is handed out)."""
    with ap._lock, _con() as c:
        r = c.execute("SELECT owner, state FROM slots WHERE slot=?", (slot,)).fetchone()
        if r and r["state"] in LIVE and r["owner"]:
            if r["state"] == "starting":
                c.execute("UPDATE slots SET state='active' WHERE slot=?", (slot,))
            return r["owner"]
    return ""


def scope_ok(ident: str, owner: str) -> bool:
    """May this worker act on an item of this owner? main -> his accounts only; a slot -> its leaseholder only."""
    owner = str(owner or "").strip().lower()
    if ident == "main":
        return ap.is_main(owner)
    if ident in SLOTS:
        return bool(owner) and owner_for(ident) == owner
    return False


def _lease(slot: str, since) -> str:
    """The lease id the host agent sees (ONE home: desired() and every check of an upload)."""
    return hashlib.sha1(("%s:%s" % (slot, since)).encode()).hexdigest()[:12]


def holder(slot: str, lease: str) -> str:
    """Whose is this slot UNDER THIS LEASE? '' if the lease is not the current live one - a log or a metric
    the agent collected for the previous leaseholder never lands on the next one."""
    with ap._lock, _con() as c:
        r = c.execute("SELECT owner, state, since FROM slots WHERE slot=?", (str(slot),)).fetchone()
    if r and r["state"] in LIVE and r["owner"] and lease and _lease(slot, r["since"]) == str(lease):
        return r["owner"]
    return ""


def slot_of(owner: str) -> str:
    owner = str(owner or "").strip().lower()
    with ap._lock, _con() as c:
        r = c.execute("SELECT slot FROM slots WHERE owner=? AND state IN ('starting','active')", (owner,)).fetchone()
    return r["slot"] if r else ""


def desired() -> dict:
    """What the twin's host agent must make true, every 30 s. Housekeeping runs here: idle leases are
    released, a long lease rotates when someone waits, free slots go to the waitlist. No e-mail address
    ever leaves this function: the host needs a state and a lease id, not a person."""
    now = time.time()
    out = {}
    with ap._lock, _con() as c:
        waiting = c.execute("SELECT COUNT(*) FROM waitlist").fetchone()[0]
        for r in c.execute("SELECT * FROM slots WHERE state IN ('starting','active')").fetchall():
            if _has_work(c, r["owner"]):
                c.execute("UPDATE slots SET seen=? WHERE slot=?", (now, r["slot"]))
                if waiting and now - r["since"] > MAX_LEASE_S:
                    _release(c, r["slot"], "rotation: %d user(s) waiting" % waiting)
                    c.execute("INSERT OR IGNORE INTO waitlist VALUES (?,?)", (r["owner"], now))
            elif now - (r["seen"] or r["since"]) > IDLE_RELEASE_S:
                _release(c, r["slot"], "idle: nothing left to apply to")
        _promote(c, now)
        for r in c.execute("SELECT slot, state, since FROM slots ORDER BY slot"):
            if r["slot"] in SLOTS:
                out[r["slot"]] = {"state": r["state"], "lease": _lease(r["slot"], r["since"])}
    return out


# ------------------------------------------------------------------ HIS RESTART BUTTON (2026-12-14)
# "make a restart button for those containers or processes". The website cannot touch docker - the twin's
# host agent (pool_agent.py, every 30 s, master token) can. So the button stores ONE pending request, the
# agent picks it up from /pool/desired, runs it and reports back through /pool/restarted.
RESTART_WHAT = ("worker", "browser", "all")
BRIDGE = "tailscale"                       # HIS stack only (28 Dec 2026): a slot has no home bridge


def restart_ok(what: str) -> bool:
    """worker|browser|all (HIS stack) or slotN:worker|browser|all (one user's slot) - nothing else."""
    if what in RESTART_WHAT or what == BRIDGE:
        return True
    slot, _, part = str(what or "").partition(":")
    return slot in SLOTS and part in RESTART_WHAT


def request_restart(what: str, by: str, target: str = "") -> dict:
    """ONE pending request PER STACK (his, or one slot): a second press while one waits returns the pending one, never a queue.
    `target` = the user a slot restart is FOR; if they no longer hold that slot when the agent asks, it is
    dropped (pending_restart) - an administrator's click never restarts somebody else's browser."""
    if not restart_ok(what):
        return {"ok": False, "why": "unknown restart target"}
    import uuid as _uuid
    with ap._lock, _con() as c:
        # ONE PENDING PER STACK: his stack (worker|browser|all) is one group, each slot another
        grp = what.partition(":")[0] + ":%" if ":" in what else None
        p = (c.execute("SELECT * FROM restarts WHERE state='pending' AND what LIKE ? ORDER BY ts DESC LIMIT 1", (grp,))
             if grp else c.execute("SELECT * FROM restarts WHERE state='pending' AND what IN ('worker','browser','all','tailscale') "
                                   "ORDER BY ts DESC LIMIT 1")).fetchone()
        if p:
            return {"ok": True, "id": p["id"], "what": p["what"], "state": "pending", "already": True}
        rid = "rs-" + _uuid.uuid4().hex[:10]
        c.execute("INSERT INTO restarts(id, what, ts, requested_by, state, ok, out, done_ts, target) VALUES (?,?,?,?,?,?,?,?,?)",
                  (rid, what, time.time(), str(by)[:120], "pending", None, "", None, str(target or "").strip().lower()[:200]))
    ap._log(evt="restart_requested", id=rid, what=what)
    return {"ok": True, "id": rid, "what": what, "state": "pending"}


def pending_restart():
    """The oldest pending request the agent may run. A slot request whose user no longer holds that slot is
    closed as failed with the reason, and the next one is offered."""
    while True:
        with ap._lock, _con() as c:
            p = c.execute("SELECT id, what, target FROM restarts WHERE state='pending' ORDER BY ts LIMIT 1").fetchone()
            if not p:
                return None
            slot = str(p["what"]).partition(":")[0] if ":" in str(p["what"]) else ""
            if slot and p["target"]:
                r = c.execute("SELECT owner, state FROM slots WHERE slot=?", (slot,)).fetchone()
                if not (r and r["state"] in LIVE and r["owner"] == p["target"]):
                    c.execute("UPDATE restarts SET state='done', ok=0, out=?, done_ts=? WHERE id=?",
                              ("not run: %s no longer holds %s" % (p["target"], slot), time.time(), p["id"]))
                    continue
            return {"id": p["id"], "what": p["what"]}


def restarted(rid: str, ok: bool, out: str = "") -> bool:
    with ap._lock, _con() as c:
        n = c.execute("UPDATE restarts SET state='done', ok=?, out=?, done_ts=? WHERE id=? AND state='pending'",
                      (1 if ok else 0, str(out or "")[-4000:], time.time(), str(rid))).rowcount
    if n:
        ap._log(evt="restart_done", id=rid, ok=bool(ok))
    return bool(n)


def restart_view(prefix: str = "") -> dict:
    """The newest request - pending, done ok, or failed - with the host's last lines. prefix 'slot1:' = that
    slot's only; '' = HIS stack's (worker|browser|all, never a slot's)."""
    with ap._lock, _con() as c:
        if prefix:
            r = c.execute("SELECT * FROM restarts WHERE what LIKE ? ORDER BY ts DESC LIMIT 1", (prefix + "%",)).fetchone()
        else:
            r = c.execute("SELECT * FROM restarts WHERE what IN ('worker','browser','all','tailscale') ORDER BY ts DESC LIMIT 1").fetchone()
    if not r:
        return {}
    st = "pending" if r["state"] == "pending" else ("ok" if r["ok"] else "failed")
    return {"id": r["id"], "what": r["what"], "state": st, "ts": r["ts"], "done_ts": r["done_ts"], "out": r["out"] or ""}


def wiped(slot: str) -> bool:
    """The host agent removed the slot's containers, volumes and files. Only now is it free again."""
    with ap._lock, _con() as c:
        n = c.execute("UPDATE slots SET state='free', owner='', reason='', since=? WHERE slot=? AND state='wiping'",
                      (time.time(), slot)).rowcount
        if n:
            ap._log(evt="pool_wiped", slot=slot)
            _promote(c, time.time())
    return bool(n)


def view(owner: str) -> dict:
    """For HIS page (or theirs): which stack runs the search, or where they are in the queue."""
    owner = str(owner or "").strip().lower()
    if ap.is_main(owner):
        return {"mode": "own", "slot": "main"}
    with ap._lock, _con() as c:
        r = c.execute("SELECT slot, state, since FROM slots WHERE owner=? AND state IN ('starting','active')", (owner,)).fetchone()
        if r:
            # HOW LONG it has been 'starting' (2026-12-15): two users watched "is starting" for an hour
            return {"mode": "slot", "slot": r["slot"], "state": r["state"],
                    "starting_s": int(time.time() - (r["since"] or time.time())) if r["state"] == "starting" else 0}
        q = [w[0] for w in c.execute("SELECT owner FROM waitlist ORDER BY since")]
        busy = c.execute("SELECT COUNT(*) FROM slots WHERE state!='free'").fetchone()[0]
    if owner in q:
        return {"mode": "waiting", "position": q.index(owner) + 1, "slots": len(SLOTS), "busy": busy}
    return {"mode": "none", "slots": len(SLOTS), "busy": busy}


def kit(slot: str) -> dict:
    """What a slot worker needs to work for its leaseholder - THEIR facts only, never his: the address
    they signed up with and the baseline resume of their newest search. Name/phone are what that
    resume says; anything missing is asked of THEM on their own page (needs you), never invented."""
    owner = owner_for(slot)
    if not owner:
        return {"owner": "", "lease": ""}
    camp = ap.latest_campaign(owner)
    bl = ap.baseline_of(camp.get("id", "")) if camp else {}
    resume = (bl.get("resume") or {}).get("text", "")
    first = next((ln.strip() for ln in resume.splitlines() if ln.strip()), "")
    name = first if 2 <= len(first.split()) <= 5 and len(first) <= 60 and "@" not in first else ""
    lease = hashlib.sha1(("%s:%s" % (slot, owner)).encode()).hexdigest()[:12]
    from . import members as _mb
    k = {"home": ap.full(owner), "mail": not _mb.mail_off(owner), "people": ap.full(owner),          # what THIS user's worker may use, asked again before every job
         "owner": owner, "lease": lease, "name": name, "email": owner, "resume": resume[:60000],
         "cover": (bl.get("cover") or {}).get("text", "")[:20000]}
    # EVERYTHING THIS USER EVER ANSWERED (2026-12-14): their onboarding + every learned answer and standing
    # rule, rendered as the candidate.md the engine parses - so a NEW slot starts knowing it all.
    try:
        from . import profiles as _prof
        k["candidate_md"] = _prof.render_candidate_md(owner, owner)
        k["name"] = k["name"] or _prof.bank_answers(owner).get("full_name", "")
    except Exception as e:                      # the kit must still go out; say why it is thinner
        k["candidate_md"] = ""
        k["profile_error"] = type(e).__name__
    return k


# ------------------------------------------------------------------ THE FLEET (2026-12-15, his order)
# "live and resources metrics for those docker containers are they up or not how much cpu and ram and storage".
# The website cannot see docker; the twin's host agent measures every jhw-ap-* container each run and posts the
# snapshot here. Kept as a file beside the logs; a short history per container for the trend.
FLEET_STALE_S = int(os.getenv("AUTOPILOT_FLEET_STALE_S", "120"))
FLEET_HIST = 120                    # samples per container (~1 h at the agent's 30 s)


def _fleet_path(name: str) -> str:
    return os.path.join(ap.logs_dir(), name)


def save_metrics(snap: dict) -> dict:
    import json as _j
    if not isinstance(snap, dict) or not isinstance(snap.get("containers"), list):
        return {"ok": False, "why": "no containers list"}
    snap = dict(snap, received=time.time())
    try:
        hist = _j.load(open(_fleet_path("fleet_hist.json"), encoding="utf-8"))
        hist = hist if isinstance(hist, dict) else {}
    except (OSError, ValueError):
        hist = {}
    for ct in snap["containers"]:
        if isinstance(ct, dict) and ct.get("name"):
            h = hist.setdefault(str(ct["name"])[:80], [])
            h.append([int(snap["received"]), ct.get("cpu_pct"), ct.get("mem_mb")])
            del h[:-FLEET_HIST]
    for name, obj in (("fleet.json", snap), ("fleet_hist.json", hist)):
        p = _fleet_path(name)
        with open(p + ".part", "w", encoding="utf-8") as fh:
            _j.dump(obj, fh)
        os.replace(p + ".part", p)
    return {"ok": True, "containers": len(snap["containers"])}


def _whose(name: str, slots: dict, main: str) -> str:
    for s in SLOTS:
        if name.startswith("jhw-ap-%s-" % s):
            return (slots.get(s) or {}).get("owner") or ""
    return main


def fleet_view() -> dict:
    """For the admin Users page: the host, every container (whose it is, up or not, cpu/ram/disk, trend), the
    slots and the waitlist. NOT MEASURED is said out loud: no snapshot, or one older than FLEET_STALE_S."""
    import json as _j
    try:
        snap = _j.load(open(_fleet_path("fleet.json"), encoding="utf-8"))
    except (OSError, ValueError):
        snap = None
    try:
        hist = _j.load(open(_fleet_path("fleet_hist.json"), encoding="utf-8"))
    except (OSError, ValueError):
        hist = {}
    with ap._lock, _con() as c:
        slots = {r["slot"]: {"slot": r["slot"], "state": r["state"], "owner": r["owner"] or "", "since": r["since"],
                             "reason": r["reason"] or ""} for r in c.execute("SELECT * FROM slots ORDER BY slot")
                 if r["slot"] in SLOTS}
        waiting = [{"owner": w["owner"], "since": w["since"]} for w in c.execute("SELECT * FROM waitlist ORDER BY since")]
    main = sorted(ap.USERS)[0] if getattr(ap, "USERS", None) else ""
    age = (time.time() - float(snap.get("received") or 0)) if snap else None
    cts = []
    for ct in (snap or {}).get("containers") or []:
        if isinstance(ct, dict) and ct.get("name"):
            d = dict(ct)
            d["owner"] = _whose(str(ct["name"]), slots, main)
            d["trend"] = (hist.get(str(ct["name"])) or [])[-30:] if isinstance(hist, dict) else []
            cts.append(d)
    return {"measured": snap is not None, "age_s": None if age is None else int(age),
            "stale": snap is None or age > FLEET_STALE_S,
            "why": "" if snap else "the twin's host agent has not reported metrics yet",
            "host": (snap or {}).get("host") or {}, "dirs": (snap or {}).get("dirs") or {},
            "containers": cts, "slots": list(slots.values()), "waitlist": waiting, "main": main}


def user_containers(owner: str, fleet: dict = None) -> list:
    fleet = fleet or fleet_view()
    owner = str(owner or "").strip().lower()
    return [c for c in fleet.get("containers") or [] if str(c.get("owner") or "").lower() == owner and owner]
