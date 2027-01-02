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
import re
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
# PHASE 3 (2026-12-12, his order): 1 search, 2 qualify EVERY job, 3 apply EVERY qualified job, 4 only then
# go back over what did not end applied - at most IMPROVE_ROUNDS times per job (flows/fixplan.py).
IMPROVE_ROUNDS = int(os.getenv("AUTOPILOT_IMPROVE_ROUNDS", "3"))
# which unfinished jobs are worth another round: a form that was filled but not confirmed, a run that got
# stuck, an attempt that failed. NOT: a board-only listing, a blocked site, his skip/pause, a captcha
# waiting for his tick, a job waiting for his answers - those wait for something only he or the site can do.
IMPROVABLE_SQL = ("(i.state IN ('needs_human','failed') OR (i.state='hold' AND i.why LIKE 'Stuck:%')) "
                  "AND i.score IS NOT NULL AND COALESCE(i.improve,0) < ?")
# SCREEN FIRST (2026-12-12, his words: "the scoring process needs to be stage one in our overall
# process, just to eliminate bullshit jobs from our list and then give us to apply only to jobs that
# really matter"). A job is fetched and SCORED first and parks as `qualified`; nothing is tailored or
# applied while ANY job of an active run is still waiting to be scored. Then the qualified ones are
# applied to, best score first.
STATES = ("queued", "working", "qualified", "applied", "rejected", "hold", "needs_human", "failed")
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
CREATE TABLE IF NOT EXISTS skips(item TEXT PRIMARY KEY, ts REAL);
CREATE TABLE IF NOT EXISTS bridge(worker TEXT PRIMARY KEY, ts REAL, state TEXT);
CREATE TABLE IF NOT EXISTS settings(owner TEXT, key TEXT, value TEXT, PRIMARY KEY(owner, key));
CREATE TABLE IF NOT EXISTS baselines(campaign TEXT, kind TEXT, name TEXT, text TEXT, ts REAL, PRIMARY KEY(campaign, kind));""")
    cols = [r[1] for r in c.execute("PRAGMA table_info(items)").fetchall()]
    if "improve" not in cols:
        c.execute("ALTER TABLE items ADD COLUMN improve INTEGER DEFAULT 0")   # phase-3 rounds used
    if "handoff" not in cols:
        c.execute("ALTER TABLE items ADD COLUMN handoff INTEGER DEFAULT 0")   # he finishes it in the live browser
    if "epoch" not in cols:
        c.execute("ALTER TABLE items ADD COLUMN epoch INTEGER DEFAULT 0")     # +1 at every claim: an old run's report is refused
    c.execute("CREATE TABLE IF NOT EXISTS outcomes(ts REAL, item TEXT, owner TEXT, url TEXT, kind TEXT, sent INTEGER, build TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS brake(owner TEXT PRIMARY KEY, ts REAL, kind TEXT, build TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS consents(owner TEXT, granted REAL, channel TEXT, words TEXT, revoked REAL DEFAULT 0, revoked_by TEXT DEFAULT '')")
    c.execute("CREATE TABLE IF NOT EXISTS handoffs(item TEXT PRIMARY KEY, outcome TEXT, ts REAL)")
    return c


def is_main(email: str) -> bool:
    """HIS account(s): his own stack, his Telegram, his home IP, his logs."""
    return str(email or "").strip().lower() in USERS


def full(email: str) -> bool:
    """Every FEATURE the main account has: himself and the named members (members.py). is_main() stays the question for HIS things."""
    from . import members
    return is_main(email) or members.member(email)


def letters(email: str) -> bool:
    """May this account's jobs get emails: everybody with every feature, and everybody who connected a mailbox (mailconnect.py, 29 Dec 2026). LinkedIn and the home address stay with full()."""
    from . import mailconnect
    return full(email) or bool(mailconnect.of(email))


def allowed(email: str) -> bool:
    """May this signed-in account START an autopilot search? His, always; anybody else through the
    standby pool (pool.py) unless AUTOPILOT_POOL=0. Everything that is HIS (logs, route, Telegram,
    his live browser) is gated on is_main(), never on this."""
    e = str(email or "").strip().lower()
    if is_main(e):
        return True
    return bool(e) and "@" in e and os.getenv("AUTOPILOT_POOL", "1") == "1"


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
# ------------------------------------------------------------------ DUPLICATES (2026-12-17, his order)
# "one job is added like gazilion times ... classifying duplicates and rejecting them automatically if there are
# 2 jobs or more the same". Measured on azolotarev108's run: Bjak posted 'Product Owner, Technical - AI Neobank'
# once per country (Tokyo, Bangkok, Lisbon, Vienna ...) under 'bjakcareer' AND 'Bjak' - ~40 rows, each one
# screened, tailored and applied to on its own (4 min of engine each). ONE posting = the same normalized TITLE at
# the same normalized EMPLOYER; the location is not part of it. Deterministic - no model decides a duplicate.
DUPLICATE_OF = "Duplicate of"
_CO_NOISE = re.compile(r"(careers?|jobs?|hiring|recruiting|talent|gmbh|mbh|inc|ltd|llc|plc|ag|se|sa|sas|bv|nv|"
                       r"corp|corporation|company|co|group|holding|international|limited)$")
_TITLE_NOISE = re.compile(r"\((?:[mwfdxh]\s*/\s*)+[mwfdxh]\*?\)|\b(?:[mwfdxh]\s*/\s*){1,3}[mwfdxh]\b|"
                          r"\ball\s+genders?\b|\bgn\b|\bremote\b|\bhybrid\b|\bfull[- ]?time\b|\bvollzeit\b", re.I)


def company_key(company: str) -> str:
    """'bjakcareer', 'Bjak', 'BJAK Careers' and 'Bjak Sdn' are ONE employer: lower-case letters/digits, with the
    board's own noise words (careers, jobs, legal suffixes) peeled off the END - repeatedly."""
    k = "".join(re.findall(r"[a-z0-9]+", str(company or "").lower()))
    for _ in range(3):
        m = _CO_NOISE.search(k)
        if not m or m.start() < 3:
            break
        k = k[:m.start()]
    return k


def title_key(title: str) -> str:
    """The role, without gender markers ('(m/w/d)', 'all genders'), work-mode words or punctuation."""
    words = re.findall(r"[a-z0-9]+", _TITLE_NOISE.sub(" ", str(title or "").lower()))
    while words and words[-1] in ("in", "im", "de", "en", "for", "fur", "and", "und"):
        words.pop()                                 # 'Projektmanager (m/w/d) in Vollzeit' -> 'projektmanager'
    return " ".join(words)


def job_key(title: str, company: str) -> str:
    t, c = title_key(title), company_key(company)
    return "%s|%s" % (t, c) if t and c else ""


# Which sibling survives: the one furthest along (never undo work), then the oldest.
_KEEP_RANK = {"applied": 0, "working": 1, "needs_human": 3, "qualified": 2, "hold": 4, "queued": 5, "failed": 6}


def dedupe(c, owners=None) -> int:
    """Reject every later copy of a posting the owner already has. Only rows that are still WAITING (queued,
    qualified, hold, needs_human) are ever rejected - an applied, working or already-rejected row is never
    touched. -> how many were rejected. Called at Start and before every claim (one home)."""
    osql, oargs = _owner_sql(owners)
    rows = c.execute("SELECT i.id, i.owner, i.title, i.company, i.state, i.job_id, i.created, i.why FROM items i "
                     "WHERE i.state != 'rejected'" + osql, oargs).fetchall()
    groups = {}
    for r in rows:
        k = job_key(r["title"], r["company"])
        if k:
            groups.setdefault((r["owner"], k), []).append(r)
    n, now = 0, int(time.time())
    for (_o, _k), rs in groups.items():
        if len(rs) < 2:
            continue
        rs.sort(key=lambda r: (_KEEP_RANK.get(r["state"], 9) - (0.5 if r["job_id"] else 0), r["created"], r["id"]))
        keep = rs[0]
        for r in rs[1:]:
            if r["state"] not in ("queued", "qualified", "hold", "needs_human"):
                continue
            why = "%s %s - %s (#%s)" % (DUPLICATE_OF, keep["title"], keep["company"], keep["id"])
            c.execute("UPDATE items SET state='rejected', stage='', lease_until=0, worker='', why=?, updated=? "
                      "WHERE id=? AND state=?", (why[:500], now, r["id"], r["state"]))
            _event(c, r["id"], "", "DUPLICATE: %s - %s is the same posting as #%s - rejected, not screened or sent twice"
                   % (r["title"], r["company"], keep["id"]))
            n += 1
    if n:
        _log(evt="autopilot_duplicates", rejected=n)
    return n


def start(owner: str, jobs: list, query: str = "", params: dict | None = None, into: str = "", by_hand: bool = True) -> dict:
    """A search's jobs -> a campaign. A URL he already has in ANY campaign is not queued twice
    (an application is sent once; a rejected job stays rejected)."""
    owner = str(owner or "").strip().lower()
    if not allowed(owner):
        return {"ok": False, "why": "the autopilot is not enabled for this account"}
    now = int(time.time())
    with _lock, _con() as c:                       # the daily watch adds to its one search (watch.py)
        cid = into if into and c.execute("SELECT 1 FROM campaigns WHERE id=? AND owner=? AND state='active'", (into, owner)).fetchone() else ""
    fresh_one, cid = not cid, cid or "ap-" + uuid.uuid4().hex[:10]
    if by_hand:
        release_brake(owner)                      # he pressed Start: his word opens it. A watch is no word of his
    from . import resolve as _res
    added, dup, bad, requeued, carried = 0, 0, 0, 0, 0
    with _lock, _con() as c:
        if fresh_one:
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
            if old and old["state"] in ("qualified", "queued"):
                # NOT DONE - STILL WAITING (2026-12-15, azolotarev: a second Start said "453 already done, 0 queued"
                # while those 453 sat QUEUED in the earlier campaign, and the page showed the new empty one at 0%).
                # A job still waiting moves INTO this campaign and is counted as carried over, never as done.
                c.execute("UPDATE items SET campaign=?, updated=? WHERE id=?", (cid, now, old["id"]))
                carried += 1
                continue
            if old:
                dup += 1
                continue
            iid = "it-" + uuid.uuid4().hex[:12]
            role, firm = _res.true_employer(str(j.get("role") or j.get("title") or ""), str(j.get("company") or ""))
            c.execute("INSERT INTO items (id, campaign, owner, url, url_key, title, company, location, ats,"
                      " state, stage, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (iid, cid, owner, url[:1000], k, role[:300], firm[:200], str(j.get("location") or "")[:200],
                       str(j.get("ats") or "")[:40], "queued", "", now, now))
            if j.get("text"):
                from . import watch as _wt
                _wt.keep_text(c, iid, j["text"])
            added += 1
        dups = dedupe(c, [owner])
        c.execute("UPDATE campaigns SET params=? WHERE id=?", (json.dumps(dict(params or {}, found={"all": len(jobs or []), "new": added, "again": requeued, "carried": carried, "done": dup, "no_link": bad, "same": dups}))[:4000], cid))
        _event(c, "", cid, "campaign started from the search %r: %d queued, %d carried over still waiting from your "
               "earlier search, %d re-queued (the old rules never really read them), %d already done, %d without a link, "
               "%d duplicate posting(s) rejected (same role at the same employer)"
               % (query, added, carried, requeued, dup, bad, dups))
    _log(evt="autopilot_start", campaign=cid, owner=owner, queued=added, carried=carried, requeued=requeued,
         duplicate=dup, duplicates_rejected=dups, no_link=bad)
    return {"ok": True, "campaign": cid, "queued": added + requeued + carried - dups, "requeued": requeued, "carried": carried,
            "duplicate": dup, "duplicates_rejected": dups, "no_link": bad}


RETRY_WHY = ("could not read the posting", "the posting mentions his field", "Far away: Asia-Pacific")      # 31 Dec 2026: refused for one morning, against his wish


def rescore(owner: str) -> dict:
    """Every rejection an OLDER qualifier made (any campaign) -> one new campaign, re-judged by the
    current rules with a readable why. His Skips stay skipped; applied jobs are never touched."""
    owner = str(owner or "").strip().lower()
    if not allowed(owner):
        return {"ok": False, "why": "the autopilot is not enabled for this account"}
    now = int(time.time())
    cid = "ap-" + uuid.uuid4().hex[:10]
    with _lock, _con() as c:
        olds = [r for r in c.execute("SELECT id, state, why, score FROM items WHERE owner=? AND state='rejected'", (owner,))
                if retryable(r["state"], r["why"], r["score"])]
        if not olds:
            return {"ok": True, "campaign": "", "queued": 0, "why": "nothing to re-score - every rejection is already by the current rules"}
        c.execute("INSERT INTO campaigns VALUES (?,?,?,?,?,?)",
                  (cid, owner, now, "re-score of %d old rejections" % len(olds), "{}", "active"))
        for r in olds:
            c.execute("UPDATE items SET campaign=?, state='queued', stage='', attempts=0, lease_until=0, "
                      "worker='', why='', updated=? WHERE id=?", (cid, now, r["id"]))
        _event(c, "", cid, "re-scoring %d job(s) rejected by an older qualifier - each gets the current rules "
               "and a plain one-line reason" % len(olds))
    _log(evt="autopilot_rescore", campaign=cid, owner=owner, queued=len(olds))
    return {"ok": True, "campaign": cid, "queued": len(olds)}


# THE REPAIR (2026-12-19, his words: "retailor all resumes and cover letters for me for the jobs that I didn't
# applied yet ... Everything also that is Squarely ... models disagree need to be requalified and scored and
# then retailored"). The documents made before the header fix carry "AWS Certified Cloud Practitioner" as
# his name. One run, three groups, NOTHING SENT until he presses Send:
#   retailor  - a job the models QUALIFIED that is not applied (waiting, needs you, on hold, failed) and
#               already has documents: fetched again, re-scored by today's qualifier, tailored again IN
#               PLACE (same Pipeline card, same job folder, the bad files replaced).
#   requalify - a job whose verdict never happened (Models disagree / Models unavailable / the AI allowance):
#               screened again, and tailored if it qualifies.
#   untouched - applied, rejected (by the models or by him), skipped, and any card he moved past Tailored.
def unfair(r) -> bool:
    """PURE. A "no" of the models that was about OUR blindness: an empty Comeet page (all of them, until 1 Jan 2027), no text, or Israel as a reason."""
    from . import qualify as _q
    try:
        sc = json.loads(r["score"] or "{}")
    except (ValueError, TypeError):
        return False
    vs = [v for v in sc.get("votes") or [] if isinstance(v, dict) and v.get("score") is not None]
    if not vs or sc.get("by") == "him" or str(r["why"] or "").startswith(("Skipped by you", "Paused by you", REJECTED_BY_YOU, DUPLICATE_OF, "Emailed to", "Sent by email", "No longer online")):
        return False
    return "comeet.com/jobs/" in str(r["url"] or "") or any(v["score"] < _q.MIN_SCORE and (_q.NO_TEXT.search(str(v.get("why"))) or _q.NO_REASON.search(str(v.get("why")))) for v in vs)


def requalify_unfair(c, owners, now: int) -> int:
    """Once for each account: these jobs of the last 30 days are read and scored again, in the search they came from or the newest running one."""
    osql, oargs = _owner_sql(owners)
    done = {x["owner"] for x in c.execute("SELECT owner FROM settings WHERE key='fair_2027_01'").fetchall()}
    rows = [r for r in c.execute("SELECT i.* FROM items i WHERE i.state='rejected' AND i.created>?" + osql, [now - 30 * 86400] + list(oargs)).fetchall() if r["owner"] not in done]
    n = 0
    for owner in sorted({r["owner"] for r in rows}):
        cp = [x["id"] for x in c.execute("SELECT id FROM campaigns WHERE owner=? AND state='active' AND params NOT LIKE '%retailor_only%' ORDER BY created DESC", (owner,)).fetchall()]
        if not cp:
            continue                                     # nothing runs: asked again when he starts something
        mine = [r for r in rows if r["owner"] == owner and unfair(r) and not (r["job_id"] and _card_moved(r["job_id"]))]
        for r in mine:
            cid = r["campaign"] if r["campaign"] in cp else cp[0]
            c.execute("UPDATE items SET campaign=?, state='queued', stage='', attempts=0, lease_until=0, worker='', why='', updated=? WHERE id=?", (cid, now, r["id"]))
            _event(c, r["id"], cid, "SCORED AGAIN: we had not read this page, or counted Israel against it. It was rejected as: %s" % str(r["why"] or "")[:120])
        c.execute("INSERT OR REPLACE INTO settings VALUES (?, 'fair_2027_01', ?)", (owner, str(len(mine))))
        n += len(mine)
    if n:
        _log(evt="requalify_unfair", n=n)
    return n


def requalify_wanted(c, owners, now: int) -> int:
    """HIS NEW WORDS REACH THE OLD REJECTIONS (28 Dec 2026: "all jobs that were rejected based on those qualifications need to be requalified"). Once per job: the new score carries the new version.
    Never: his own no, a job that is gone, a rejection the same rule would repeat (wanted.STAYS), a card he moved himself."""
    from . import wanted as _wa
    osql, oargs = _owner_sql(owners)
    rows = c.execute("SELECT i.* FROM items i WHERE i.state='rejected'" + osql, oargs).fetchall()
    pick = [r for r in rows if is_main(r["owner"]) and retryable("rejected", r["why"], r["score"]) and _wa.again(r["title"], r["location"], fit_of(r["score"], "rejected", r["why"])["why"] or r["why"])
            and not (r["job_id"] and _card_moved(r["job_id"]))]
    for owner in sorted({r["owner"] for r in pick}):
        mine = [r for r in pick if r["owner"] == owner]
        cp = c.execute("SELECT id FROM campaigns WHERE owner=? AND state='active' AND params NOT LIKE '%retailor_only%' ORDER BY created DESC LIMIT 1", (owner,)).fetchone()
        cid = cp["id"] if cp else "ap-" + uuid.uuid4().hex[:10]
        if not cp:
            c.execute("INSERT INTO campaigns VALUES (?,?,?,?,?,?)", (cid, owner, now, "presales, director, innovation and telecom roles, scored again", "{}", "active"))
        for r in mine:
            c.execute("UPDATE items SET campaign=?, state='queued', stage='', attempts=0, lease_until=0, worker='', why='', updated=? WHERE id=?", (cid, now, r["id"]))
            _event(c, r["id"], cid, "SCORED AGAIN by your words of 28 Dec: %s - %s, it was rejected as: %s" % (r["title"], r["company"], str(r["why"] or "")[:120]))
        _event(c, "", cid, "%d old rejection(s) are scored again: presales, sales engineering, director, business development, innovation and telecom roles" % len(mine))
    if pick:
        _log(evt="requalify_wanted", n=len(pick))
    return len(pick)


_REQUALIFIED: dict = {}          # looked through once an hour, not on every claim
REPAIR_HOLDS = ("Models disagree", "Models unavailable", "AI allowance")


MAYBE_SENT = re.compile(r"submit (was|has been) clicked|clicked submit|after submit", re.I)


def repair_plan(rows, moved=None, active=None) -> dict:
    """PURE. rows: item dicts (id, state, why, score, job_id). moved(job_id) -> True when his Pipeline card
    is past Tailored (he moved it: never touched). -> {"retailor": [ids], "requalify": [ids], "maybe_sent": [ids]}.
    A job whose Submit WAS clicked but never confirmed may already be with the employer: it is listed, never
    re-tailored or re-sent (a second application is worse than a missing one)."""
    out = {"retailor": [], "requalify": [], "maybe_sent": []}
    for r in rows:
        st, why, jid = r.get("state"), str(r.get("why") or ""), str(r.get("job_id") or "")
        if st == "queued" and active is not None and r.get("campaign") not in active:
            out["requalify"].append(r["id"])      # waiting in a search that is no longer running
            continue
        if st not in ("qualified", "needs_human", "hold", "failed"):
            continue
        if why.startswith(("Skipped by you", "Paused by you", REJECTED_BY_YOU, DUPLICATE_OF)):
            continue
        if MAYBE_SENT.search(why):
            out["maybe_sent"].append(r["id"])
            continue
        if jid and moved and moved(jid):
            continue
        f = fit_of(r.get("score"), st, why)
        verdict, fwhy = f.get("verdict") or "", str(f.get("why") or "")
        if verdict == "qualified":
            if jid:
                out["retailor"].append(r["id"])
            continue                     # qualified, no documents yet: the normal run tailors it in the new format
        if verdict == "rejected":
            continue
        if fwhy.startswith(REPAIR_HOLDS) or why.startswith(REPAIR_HOLDS) or st == "hold":
            out["requalify"].append(r["id"])
    return out


def _card_moved(job_id: str) -> bool:
    try:
        from . import tracker as _t
        row = _t.get(job_id) or {}
        return bool(row) and _t.canon_stage(row.get("stage") or "tailored") not in ("tailored", "")
    except Exception as e:
        print("[autopilot] repair: card %s unreadable (%s) - left alone" % (job_id, type(e).__name__), flush=True)
        return True                      # cannot look = do not touch


def _manual_tailored_cards(owner: str, rows: list) -> tuple:
    """-> ([{job_id, url, title, company, location}], cards_without_a_link). Pipeline cards still at Tailored,
    never sent, whose job no autopilot item holds (made on the Tailor page)."""
    try:
        from . import tracker as _t
        trows = _t.rows(email=owner, limit=20000)
    except Exception as e:
        print("[autopilot] repair: pipeline unreadable (%s) - its own cards are not included" % type(e).__name__, flush=True)
        return [], 0
    held = {str(r.get("job_id") or "") for r in rows if r.get("job_id")}
    keys = {str(r.get("url_key") or "") for r in rows}
    out, no_link = [], 0
    for t in trows:
        jid = str(t.get("job_id") or "")
        if not jid or jid in held or int(t.get("sent_ts") or 0) > 0:
            continue
        try:
            if _t.canon_stage(t.get("stage") or "tailored") != "tailored":
                continue
        except Exception:
            continue
        u = str(t.get("jd_url") or "")
        if not u.startswith(("http://", "https://")):
            no_link += 1
            continue
        if url_key(u) in keys:
            continue
        keys.add(url_key(u))
        out.append({"job_id": jid, "url": u, "title": str(t.get("title") or ""), "company": str(t.get("employer") or ""),
                    "location": str(t.get("location") or "")})
    return out, no_link


def repair(owner: str, dry_run: bool = False) -> dict:
    owner = str(owner or "").strip().lower()
    if not allowed(owner):
        return {"ok": False, "why": "the autopilot is not enabled for this account"}
    now = int(time.time())
    with _lock, _con() as c:
        rows = [dict(r) for r in c.execute("SELECT id, state, why, score, job_id, campaign, url_key FROM items WHERE owner=?",
                                           (owner,))]
        active = {r["id"] for r in c.execute("SELECT id FROM campaigns WHERE state='active'")}
        plan = repair_plan(rows, moved=_card_moved, active=active)
        # PIPELINE CARDS HE TAILORED ON THE TAILOR PAGE are not autopilot jobs: each one with a link becomes
        # one (qualified, re-tailor in place, parked) so the same repair covers them; one with no link is counted
        cards, no_link = _manual_tailored_cards(owner, rows)
        n_rt, n_rq = len(plan["retailor"]) + len(cards), len(plan["requalify"])
        n_ms = len(plan["maybe_sent"])
        if dry_run or not (n_rt or n_rq):
            return {"ok": True, "campaign": "", "retailor": n_rt, "requalify": n_rq, "maybe_sent": n_ms,
                    "from_pipeline": len(cards), "no_link": no_link, "dry_run": dry_run,
                    "why": "" if (n_rt or n_rq) else "nothing to repair - no unsent job has old documents or an open verdict"}
        cid = "ap-" + uuid.uuid4().hex[:10]
        # each job keeps the SEARCH it came from: that search's baseline resume / cover letter still leads
        frm = {r["id"]: r["campaign"] for r in rows if r["id"] in set(plan["retailor"] + plan["requalify"])}
        c.execute("INSERT INTO campaigns VALUES (?,?,?,?,?,?)",
                  (cid, owner, now, "REPAIR: re-tailor %d, re-score %d - nothing is sent until you press Send" % (n_rt, n_rq),
                   json.dumps({"retailor_only": True, "repair": True, "from": frm}), "active"))
        for i in plan["retailor"]:
            c.execute("UPDATE items SET campaign=?, state='qualified', stage=?, attempts=0, lease_until=0, worker='', "
                      "handoff=0, updated=? WHERE id=?", (cid, RETAILOR, now, i))
        for i in plan["requalify"]:
            c.execute("UPDATE items SET campaign=?, state='queued', stage='', attempts=0, lease_until=0, worker='', "
                      "why='', handoff=0, updated=? WHERE id=?", (cid, now, i))
        for cd in cards:
            c.execute("INSERT INTO items (id, campaign, owner, url, url_key, title, company, location, ats, state, stage, "
                      "job_id, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      ("it-" + uuid.uuid4().hex[:12], cid, owner, cd["url"][:1000], url_key(cd["url"]), cd["title"][:300],
                       cd["company"][:200], cd["location"][:200], "", "qualified", RETAILOR, cd["job_id"], now, now))
        _event(c, "", cid, "REPAIR started by him: %d job(s) re-scored and re-tailored in place (new header, "
               "'Application for ...', top 5), %d job(s) with no verdict re-scored. NOTHING is sent until he presses Send."
               % (n_rt, n_rq))
    _log(evt="autopilot_repair", campaign=cid, owner=owner, retailor=n_rt, requalify=n_rq, maybe_sent=n_ms,
         from_pipeline=len(cards), no_link=no_link)
    return {"ok": True, "campaign": cid, "retailor": n_rt, "requalify": n_rq, "maybe_sent": n_ms,
            "from_pipeline": len(cards), "no_link": no_link}


# HIS "LOW PAY REJECT" BUTTON (2026-12-20, his account only). The rules live in lowpay.py (one home) and run in
# the qualifier for every job scored from now on; this applies them to what is ALREADY in the queue and on his
# board. Evidence: the title, the location, and the posting text the server holds (a tailored job's Pipeline
# card). A job whose posting the server never read is RE-SCORED (fetched, the same rules, then the models) in a
# parked run - nothing is sent until he presses Send. Untouched: applied jobs, rejections, his skips, a job
# whose Submit was clicked (it may already be with the employer), cards he moved past Tailored.
def his_no(item: dict) -> str:
    """'' or the reason HIS rules refuse this job (country, pay, language, role, what he taught it). Asked again before anything is sent: a job is scored once
    and the rules change. The posting's text is the one on its Pipeline card. The main account and the members, each by their own rules; a rule that cannot be read refuses nothing."""
    owner = str(item.get("owner") or "").lower()
    if not full(owner):
        return ""
    try:
        from . import lessons as _les, tracker as _t
        jd = str((_t.get(item["job_id"]) or {}).get("jd_text") or "") if item.get("job_id") else ""
        return _refuse(owner, item.get("title") or "", item.get("location") or "", jd, url=item.get("url") or "") or _les.title_reason(_les.for_owner(owner), item.get("title") or "", item.get("location") or "")
    except Exception as e:
        _log(evt="his_no", result="error", err="%s: %s" % (type(e).__name__, str(e)[:120]))
        return ""


def _refuse(owner: str, title: str, location: str, jd: str, own=None, url: str = "") -> str:
    """The main account's rules, or a member's own (their answers)."""
    from . import lowpay as _lp, members as _mb
    return _lp.reject(title, location, jd, url) if is_main(owner) else _lp.own(_mb.rules(owner) if own is None else own, title, location, jd, url)


def lowpay_reject(owner: str, dry_run: bool = False, rescore: bool = True) -> dict:
    from . import members as _mb
    owner = str(owner or "").strip().lower()
    if not full(owner):
        return {"ok": False, "why": "Low Pay Reject is not part of this account"}
    own = _mb.rules(owner)
    now = int(time.time())
    try:
        from . import tracker as _t
    except Exception:
        _t = None

    def card(jid):
        try:
            return (_t.get(jid) or {}) if (_t and jid) else {}
        except Exception:
            return {}

    from . import lessons as _les
    try:
        learned = _les.for_owner(owner)      # what his own rejections taught it, applied to the backlog too
    except Exception:
        learned = {}
    with _lock, _con() as c:
        rows = [dict(r) for r in c.execute("SELECT id, state, why, score, job_id, campaign, title, location, url, url_key "
                                           "FROM items WHERE owner=? AND state IN ('queued','qualified','needs_human',"
                                           "'hold','failed')", (owner,))]
        active = {r["id"] for r in c.execute("SELECT id FROM campaigns WHERE state='active'")}
        rej, again = [], []
        for r in rows:
            why = str(r.get("why") or "")
            if why.startswith(("Skipped by you", "Paused by you", REJECTED_BY_YOU, DUPLICATE_OF)) or MAYBE_SENT.search(why):
                continue
            cd = card(r.get("job_id") or "")
            if cd and _t.canon_stage(cd.get("stage") or "tailored") not in ("tailored", ""):
                continue                                   # he moved that card himself
            reason = _refuse(owner, r.get("title") or "", r.get("location") or "", cd.get("jd_text") or "", own, r.get("url") or cd.get("jd_url") or "") \
                or _les.title_reason(learned, r.get("title") or "", r.get("location") or "")
            if reason:
                rej.append((r, reason))
            elif not cd.get("jd_text") and (r["state"] != "queued" or r.get("campaign") not in active):
                again.append(r)
        # Pipeline cards he tailored on the Tailor page (no queue item): the same rules on their stored posting
        held = {str(r["job_id"] or "") for r in c.execute("SELECT job_id FROM items WHERE owner=?", (owner,))}
        cards = []
        try:
            for t in (_t.rows(email=owner, limit=20000) if _t else []):
                jid = str(t.get("job_id") or "")
                if not jid or jid in held or int(t.get("sent_ts") or 0) > 0 or \
                        _t.canon_stage(t.get("stage") or "tailored") != "tailored":
                    continue
                posting = card(jid)
                reason = _refuse(owner, t.get("title") or "", t.get("location") or "", posting.get("jd_text") or "", own, posting.get("jd_url") or "") \
                    or _les.title_reason(learned, t.get("title") or "", t.get("location") or "")
                if reason:
                    cards.append((jid, reason))
        except Exception as e:
            print("[autopilot] lowpay: pipeline unreadable (%s)" % type(e).__name__, flush=True)
        again = again if rescore else []                       # the daily study cleans, it starts no run
        n_tec = sum(1 for _, w in rej + cards if w.startswith("Too technical"))
        n_lng = sum(1 for _, w in rej + cards if w.startswith(("Posting in ", "Requires ", "Job in France")))
        n_low = sum(1 for _, w in rej if w.startswith("Low pay")) + sum(1 for _, w in cards if w.startswith("Low pay"))
        n_hyb = sum(1 for _, w in rej if w.startswith("Hybrid")) + sum(1 for _, w in cards if w.startswith("Hybrid"))
        n_les = sum(1 for _, w in rej + cards if w.startswith(("Like a job you rejected", "Not your role")))
        out = {"ok": True, "low_pay": n_low, "hybrid": n_hyb, "technical": n_tec, "language": n_lng, "learned": n_les, "rejected": len(rej), "cards": len(cards),
               "rescore": len(again), "campaign": "", "dry_run": dry_run,
               "examples": [{"title": r.get("title", ""), "why": w} for r, w in rej[:8]]}
        if dry_run:
            return out
        for r, reason in rej:
            try:
                sc = json.loads(r.get("score") or "{}") or {}
            except (ValueError, TypeError):
                sc = {}
            if not isinstance(sc, dict):
                sc = {}
            sc.update(verdict="rejected", why=reason, rule="his rule (Low Pay Reject): " + reason)
            c.execute("UPDATE items SET state='rejected', why=?, score=?, lease_until=0, worker='', handoff=0, updated=? "
                      "WHERE id=?", (reason, json.dumps(sc), now, r["id"]))
            _event(c, r["id"], r.get("campaign") or "", "REJECTED by his Low Pay Reject rule: %s - %s" % (r.get("title"), reason))
            if r.get("job_id") and _t:
                _t.set_stage(r["job_id"], "rejected", note=reason)
        for jid, reason in cards:
            _t.set_stage(jid, "rejected", note=reason)
        if again:
            cid = "ap-" + uuid.uuid4().hex[:10]
            c.execute("INSERT INTO campaigns VALUES (?,?,?,?,?,?)",
                      (cid, owner, now, "LOW PAY CHECK: re-score %d job(s) whose posting was never read - nothing is sent "
                       "until you press Send" % len(again),
                       json.dumps({"retailor_only": True, "lowpay": True,
                                   "from": {r["id"]: r.get("campaign") or "" for r in again}}), "active"))
            for r in again:
                c.execute("UPDATE items SET campaign=?, state='queued', stage='', attempts=0, lease_until=0, worker='', "
                          "why='', handoff=0, updated=? WHERE id=?", (cid, now, r["id"]))
            out["campaign"] = cid
    _log(evt="autopilot_lowpay", owner=owner, low_pay=n_low, hybrid=n_hyb, cards=len(cards), rescore=len(again))
    return out


def send_repaired(owner: str, cid: str) -> bool:
    """He looked at the re-tailored documents and says go: the run becomes an ordinary one and applies."""
    owner = str(owner or "").strip().lower()
    with _lock, _con() as c:
        r = c.execute("SELECT params FROM campaigns WHERE id=? AND owner=?", (cid, owner)).fetchone()
        if not r:
            return False
        try:
            p = json.loads(r["params"] or "{}") or {}
        except (ValueError, TypeError):
            p = {}
        p["retailor_only"] = False
        c.execute("UPDATE campaigns SET params=?, state='active' WHERE id=?", (json.dumps(p), cid))
        _event(c, "", cid, "SEND pressed by him: the repaired applications are sent, best score first")
    return True


def send_all_repaired(owner: str) -> int:
    """Every parked repair run of this account is released. -> qualified jobs that can go out now."""
    owner, n = str(owner or "").strip().lower(), 0
    release_brake(owner)
    with _con() as c:
        mine = [cid for cid in _no_send_campaigns(c) if c.execute("SELECT 1 FROM campaigns WHERE id=? AND owner=?", (cid, owner)).fetchone()]
        for cid in mine:
            n += c.execute("SELECT COUNT(*) FROM items WHERE campaign=? AND state='qualified'", (cid,)).fetchone()[0]
    for cid in mine:
        send_repaired(owner, cid)
    return n


def retryable(state: str, why: str, score=None) -> bool:
    """PURE. Outcomes about OUR blindness - and a model rejection made by an OLDER qualifier version
    (2026-12-11: v1 called his banking-IT experience 'not cyber/cloud'). His own Skip never is."""
    if str(why or "").startswith(("Emailed to", "Sent by email", "No longer online")):
        return False                                 # the company has his papers: never a second time through the form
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
    # 2026-12-12, his words: "All those jobs that are scored with previous feature need to be rescored
    # because its really impossible to understand the reject reason". EVERY rejection made by an older
    # qualifier is re-judged - the "first model scored 0 (< 5) - one clear no ends it" ones, the keyword
    # gate's "mentions his field 1 time(s)", and the old title vetoes (a veto costs 0 ms to redo).
    # Never: his own Skip.
    if str(why or "").startswith(("Skipped by you", "Paused by you", REJECTED_BY_YOU, DUPLICATE_OF)) or sc.get("by") == "him":
        return False
    return int(sc.get("qv") or 1) < QUALIFIER_V


def set_campaign_state(owner: str, cid: str, state: str) -> bool:
    if state not in ("active", "paused", "stopped"):
        return False
    with _lock, _con() as c:
        n = c.execute("UPDATE campaigns SET state=? WHERE id=? AND owner=?", (state, cid, owner.lower())).rowcount
        if n:
            _event(c, "", cid, "campaign %s by him" % state)
    return bool(n)


RECENT_PAGE = 50
FINAL_VIEW = ("qualified", "applied", "rejected", "hold", "needs_human", "failed")


TRACKS = ("contract", "permanent", "unstated")


def status(owner: str, events: int = 60, page: int = 0, state: str = "", track: str = "") -> dict:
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
            bl = {k: {"name": n, "chars": len(t or "")} for k, n, t in c.execute(
                "SELECT kind, name, text FROM baselines WHERE campaign=?", (cp["id"],))}
            try:
                _pp = json.loads(cp["params"] or "{}") or {}
            except (ValueError, TypeError):
                _pp = {}
            out["campaigns"].append({"id": cp["id"], "query": cp["query"], "created": cp["created"],
                                     "state": cp["state"], "counts": counts, "total": sum(counts.values()),
                                     "working": cur, "baseline": bl, "found": _pp.get("found") if isinstance(_pp, dict) else None,
                                     "parked": bool(isinstance(_pp, dict) and _pp.get("retailor_only"))})
        now = time.time()
        out["main"], out["full"] = is_main(owner), full(owner)
        try:
            from . import pool as _pool
            pv = _pool.view(owner)
        except Exception as e:
            pv = {"mode": "unknown", "why": type(e).__name__}
        out["pool"] = pv
        # ANOTHER USER SEES ONLY THEIR OWN WORKER: never his workers' names/notes, his home IP or his route
        mine = ("%s:" % pv.get("slot")) if pv.get("mode") == "slot" else None
        out["workers"] = [{"name": r["name"], "seen_s": int(now - r["seen"]), "item": r["item"], "note": r["note"],
                           "alive": now - r["seen"] < 180} for r in c.execute("SELECT * FROM workers ORDER BY seen DESC")
                          if out["main"] and not any(str(r["name"]).startswith("slot%d:" % i) for i in range(1, 10))
                          or (mine and str(r["name"]).startswith(mine))]
        if out["full"]:                            # the bridge is one for all: the main worker measures it, a member uses the same
            b = c.execute("SELECT * FROM bridge ORDER BY ts DESC LIMIT 1").fetchone()
            # NEVER RENDER "I COULD NOT LOOK" AS "OFF": no row = the twin never reported; old row = stale, said so
            out["home"] = dict(json.loads(b["state"]), age_s=int(now - b["ts"])) if b else {"state": "unknown", "why": "the twin has not reported the home bridge yet"}
            out["route"] = _route(c, owner)
        _cn = _consent(c, owner)
        out["auto_send"] = {"on": bool(_cn), "ts": _cn["granted"] if _cn else 0, "words": CONSENT_WORDS}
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
        args = [owner] + states
        # ALT EMAIL SENT (26 Dec 2026, his words): what went to the company by mail is a list of its own, whatever state the card is in
        from . import mailapply as _ma
        _ma._table(c)
        mailed = "id IN (SELECT item FROM mail_apply WHERE state IN (%s))" % ",".join("'%s'" % x for x in _ma.SHOWN)
        if state == "alt_email":
            where, args = "owner=? AND " + mailed, [owner]         # in any state, or the number on the button is not the list
        # THE CONTRACT TRACK, SEPARATELY (2026-12-18): the qualifier stores the track it scored on in the
        # score JSON (json.dumps -> '"track": "contract"'); the filter is that exact key/value pair.
        if track in TRACKS:
            where += " AND score LIKE ?"
            args.append('%%"track": "%s"%%' % track)
        total = c.execute("SELECT COUNT(*) FROM items WHERE " + where, args).fetchone()[0]
        pages = max(1, (total + RECENT_PAGE - 1) // RECENT_PAGE)
        page = min(max(0, int(page or 0)), pages - 1)
        out["recent"] = [with_labels(dict(r)) for r in c.execute(
            "SELECT id, title, company, url, state, stage, why, score, job_id, updated FROM items WHERE " + where +
            " ORDER BY updated DESC LIMIT ? OFFSET ?", args + [RECENT_PAGE, page * RECENT_PAGE])]
        tags = {r["item"]: _ma.tag(r) for r in c.execute("SELECT * FROM mail_apply WHERE item IN (%s)" % ",".join("?" * len(out["recent"])),
                                                       [r["id"] for r in out["recent"]])} if out["recent"] else {}
        for r in out["recent"]:
            if tags.get(r["id"], {}).get("state") in _ma.SHOWN:
                r["alt_email"] = dict(tags[r["id"]], **_ma.status_of(c, r["id"]))
                if r["state"] in ("hold", "needs_human", "failed") and r["alt_email"]["sent"]:      # "Not confirmed" about the form hid that the mails are out
                    r["result"] = {"state": r["state"], "short": "Emailed %d of 4" % r["alt_email"]["sent"], "tone": "ok", "why": "sent by email. The form: %s" % (r.get("why") or "")}
            elif r["state"] in ("hold", "needs_human", "failed") and letters(owner):                 # 31 Dec 2026: "on hold" without a letter never said why
                r["mail_no"] = _mail_no(c, r["id"])
        out["recent_track"] = track if track in TRACKS else ""
        out["track_counts"] = {t: c.execute("SELECT COUNT(*) FROM items WHERE owner=? AND score LIKE ?",
                                            (owner, '%%"track": "%s"%%' % t)).fetchone()[0] for t in TRACKS}
        out["recent_total"], out["recent_page"], out["recent_pages"] = total, page, pages
        out["recent_state"] = state if state in FINAL_VIEW + ("alt_email",) else ""
        out["recent_counts"] = {st: n for st, n in c.execute(
            "SELECT state, COUNT(*) FROM items WHERE owner=? AND state IN (%s) GROUP BY state"
            % ",".join("?" * len(FINAL_VIEW)), [owner] + list(FINAL_VIEW))}
        out["letters"] = letters(owner)
        if not out["main"]:
            from . import members as _mb
            out["mailbox"] = {"box": _mb.mailbox(owner), "off": _mb.mail_off(owner), "test": _mb.test_account(owner)}
        if out["letters"]:
            from . import mailrun as _mr
            out["mail_run"] = _mr.view(c, owner)
            out["idle"] = _mr.idle(c, owner)
        out["recent_counts"]["alt_email"] = c.execute("SELECT COUNT(*) FROM items WHERE owner=? AND " + mailed, (owner,)).fetchone()[0]
    return out


# --------------------------------------------------- THE BASELINE RESUME AND COVER LETTER, PER SEARCH (2026-12-13)
# His words: "for Project Manager I do not know what the system is using now as baseline resume but it's
# pure shit, and because of it all tailored cover letters and resumes are shit too ... this needs to be NEW
# per each new search". Each campaign (= one search) can carry HIS resume and HIS cover letter; the Tailor
# writes every document of that search FROM them (worker/tailor). None uploaded = the profile, as before.
BASELINE_KINDS = ("resume", "cover")


def set_baseline(owner: str, campaign: str, kind: str, name: str, text: str):
    """-> (ok, why). Owner-checked; an empty text is refused (a scan with no text is not a baseline)."""
    if kind not in BASELINE_KINDS:
        return False, "kind must be resume or cover"
    if len((text or "").strip()) < 200:
        return False, "only %d characters could be read from %s - upload a PDF/DOCX with real text" % (len((text or "").strip()), name)
    with _lock, _con() as c:
        cp = c.execute("SELECT owner FROM campaigns WHERE id=?", (campaign,)).fetchone()
        if not cp or cp["owner"] != owner:
            return False, "no such search on this account"
        c.execute("INSERT INTO baselines(campaign, kind, name, text, ts) VALUES(?,?,?,?,?) "
                  "ON CONFLICT(campaign, kind) DO UPDATE SET name=excluded.name, text=excluded.text, ts=excluded.ts",
                  (campaign, kind, str(name)[:120], text[:60000], time.time()))
    _log(evt="autopilot_baseline", campaign=campaign, kind=kind, name=str(name)[:80], chars=len(text))
    return True, ""


def baseline_of(campaign: str) -> dict:
    """{kind: {"name", "text"}} for one search - what the Tailor writes from."""
    with _lock, _con() as c:
        return {k: {"name": n, "text": t} for k, n, t in c.execute(
            "SELECT kind, name, text FROM baselines WHERE campaign=?", (str(campaign),))}


def latest_campaign(owner: str = "") -> dict:
    """The newest search (of this owner, or of anyone allowed) - where a file sent on Telegram belongs."""
    with _lock, _con() as c:
        r = c.execute("SELECT id, owner, query FROM campaigns " + ("WHERE owner=? " if owner else "") +
                      "ORDER BY created DESC LIMIT 1", ((owner,) if owner else ())).fetchone()
        return dict(r) if r else {}


def baseline_campaign(campaign: str, item_id: str = "") -> str:
    """The campaign whose baseline documents a job uses: a REPAIR run points each job back at its own search."""
    fr = (campaign_params(campaign).get("from") or {}) if campaign else {}
    return str(fr.get(item_id) or campaign or "") if isinstance(fr, dict) else str(campaign or "")


def baseline_tailor_inputs(campaign: str, profile, country: str = "") -> tuple:
    """PURE-ish. -> (profile, answers_extra, evidence) for electronic.generate. His baseline resume LEADS the
    profile (the source of claims, structure and emphasis), his facts follow; the baseline cover letter is
    handed over as the letter whose voice and claims to keep."""
    bl = baseline_of(campaign) if campaign and country != "IL" else {}          # a job in Israel is written from his Israeli baseline, not from the German file of the search
    extra, evidence = {}, []
    if bl.get("resume", {}).get("text"):
        facts = profile if isinstance(profile, str) else json.dumps(profile or {}, ensure_ascii=False)
        profile = ("BASELINE RESUME FOR THIS SEARCH - HIS OWN, the source of truth for claims, wording, structure "
                   "and emphasis (%s):\n%s\n\n---\nHIS FACTS (contact, preferences, projects):\n%s"
                   % (bl["resume"]["name"], bl["resume"]["text"], facts or ""))
    if bl.get("cover", {}).get("text"):
        extra["His baseline cover letter for this search - keep its voice, structure and claims; adapt it to this "
              "posting, never copy unrelated employer names"] = bl["cover"]["text"][:6000]
        evidence.append({"name": "baseline cover letter: " + bl["cover"]["name"], "text": bl["cover"]["text"][:12000]})
    return profile, extra, evidence


# ------------------------------------------------------------------ WHICH ADDRESS THE SITES SEE (2026-12-13)
# His order: "give me the possibility to use the IP from Tailscale or the regular IP of my server".
#   auto   - the server's address; his home address only for a site that refuses the server (the default)
#   home   - his home address (Tailscale exit node) for every site
#   server - the server's address only, never his PC
ROUTES = ("auto", "home", "server")


def _route(c, owner) -> str:
    try:
        r = c.execute("SELECT value FROM settings WHERE owner=? AND key='route'", (owner,)).fetchone()
        return r[0] if r and r[0] in ROUTES else "auto"
    except Exception:
        return "auto"


def route_for(c, owner) -> str:
    """The main account and the members may leave through his PC (the switch is each one's own); a slot of anybody else goes out from the server."""
    return _route(c, owner) if full(owner) else "server"


def route_mode(owner: str) -> str:
    with _lock, _con() as c:
        return _route(c, owner)


def set_route(owner: str, mode: str) -> bool:
    if mode not in ROUTES:
        return False
    with _lock, _con() as c:
        c.execute("INSERT INTO settings(owner, key, value) VALUES(?, 'route', ?) "
                  "ON CONFLICT(owner, key) DO UPDATE SET value=excluded.value", (owner, mode))
    _log(evt="autopilot_route", owner=owner, mode=mode)
    return True


# ----------------------------------------------------------- FIT and RESULT, two words each (2026-12-13)
# His order: the qualification was being EATEN by the later states ("needs_human", "Stuck ...") because
# both lived in one `why` column, and a long why left no room. Now FIT (did it qualify, and the two-word
# reason) and RESULT (what happened when we applied, two words) are separate; the full text is one click
# away (item_detail). FIT is read from the item's SCORE - the votes survive every later step - and never
# from `why`, which the apply steps overwrite. Pure functions, deterministic, no model.
_STOP = {"to", "of", "the", "a", "an", "and", "for", "in", "on", "at", "with", "his", "her", "is", "not"}


def short2(text: str) -> str:
    """At most TWO words: the first clause of a reason, without a 'Fits:'-style lead or a trailing stopword."""
    m = re.match(r"(?:Posting in|Requires) ([A-Z][a-z]+)|(Job in France)|(Duplicate) of", str(text or ""))      # "Posting" said nothing (29 Dec 2026)
    if m:
        return m.group(1) + " needed" if m.group(1) else m.group(2) or m.group(3)
    t = re.sub(r"^\s*(fits|fit|rejected|qualified|hold|failed|skipped|stuck|blocked)\s*[:\-]\s*", "", str(text or ""), flags=re.I)
    t = re.split(r"\s*(?:[,;(]|\s-\s|\.\s|:)\s*", t.strip(), maxsplit=1)[0]
    words = [w for w in t.split() if w][:2]
    while words and words[-1].lower() in _STOP:
        words.pop()
    out = " ".join(words)
    return (out[:1].upper() + out[1:])[:28] if out else ""


def campaign_params(campaign: str) -> dict:
    """The search a campaign was started from ({} when unknown). Never raises: a missing row is {}."""
    try:
        with _con() as c:
            r = c.execute("SELECT params FROM campaigns WHERE id=?", (str(campaign or ""),)).fetchone()
        d = json.loads(r["params"]) if r and r["params"] else {}
        return d if isinstance(d, dict) else {}
    except Exception as e:
        print("[autopilot] campaign_params(%s): %s: %s" % (campaign, type(e).__name__, str(e)[:120]))
        return {}


def engagement_of_score(sc: dict) -> dict:
    """{track, label} for the page: the track the qualifier scored it on and the one-line engagement."""
    if not isinstance(sc, dict) or not sc.get("track"):
        return {}
    try:
        from . import engagement as _e
        lab = _e.summary(sc.get("engagement") or {})
        if sc.get("region") in ("US", "CA"):          # a North American job is labelled as one (2026-12-19)
            lab = " · ".join(x for x in (lab, {"US": "US job, B2B remote", "CA": "Canada job, B2B remote"}[sc["region"]]) if x)
        return {"track": str(sc.get("track")), "label": lab, "region": str(sc.get("region") or "")}
    except Exception as e:
        return {"track": str(sc.get("track")), "label": "", "error": type(e).__name__}


def fit_of(score, state: str = "", why: str = "") -> dict:
    """{verdict, why, short}. From the stored score: its own verdict/why when the worker recorded them, else
    rebuilt from the votes (the vote that agrees with the verdict). '' verdict = not scored yet."""
    try:
        sc = json.loads(score) if isinstance(score, str) else (score or {})
    except (ValueError, TypeError):
        sc = {}
    if not isinstance(sc, dict):
        sc = {}
    verdict, fwhy = str(sc.get("verdict") or ""), str(sc.get("why") or "")
    if sc.get("by") == "him":            # HIS verdict outranks the models' (they stay in the votes)
        rs = str((sc.get("rejected") or {}).get("reason") or "")
        return {"verdict": "rejected", "by": "him", "why": ("Rejected by you: " + rs) if rs else "Rejected by you",
                "short": ("Rejected: " + (short2(rs) or rs))[:28] if rs else "Rejected by you"}
    rule = str(sc.get("rule") or "")
    if not verdict:
        if state in ("qualified", "rejected"):
            verdict = state
        elif rule.startswith("quorum"):
            verdict = "qualified"
        elif "below" in rule:
            verdict = "rejected"
        elif sc.get("votes"):
            verdict = "qualified" if state in ("applied", "needs_human", "hold", "failed", "working") else ""
    if not fwhy:
        if state in ("qualified", "rejected") and why:
            fwhy = why
        else:
            votes = [v for v in (sc.get("votes") or []) if isinstance(v, dict) and v.get("why")]
            if votes:
                pick = max if verdict == "qualified" else min
                fwhy = str(pick(votes, key=lambda v: int(v.get("score") or 0) if str(v.get("score") or "").lstrip("-").isdigit() else 0).get("why") or "")
    return dict({"verdict": verdict, "why": fwhy, "short": short2(fwhy) or ({"qualified": "Good fit", "rejected": "Not a fit"}.get(verdict, ""))},
                **engagement_of_score(sc))


_RESULT_RULES = (
    (r"^emailed to", "Alt email sent"),
    (r"^no longer online", "Job is gone"),
    (r"^the email came back", "Email came back"),
    (r"site confirmed|confirmed the submission", "Confirmed"),
    (r"did not confirm|review page", "Not confirmed"),
    (r"captcha|human check|tick", "Captcha"),
    (r"waiting for \d+ answer|answer\(s\) from you|only you", "Your answer"),
    (r"only listed on", "Board only"),
    (r"blocked|refuses this server", "Site blocked"),
    (r"failed after \d+ attempt", "Gave up"),
    (r"stuck|no progress", "Stuck"),
    (r"ai allowance", "Allowance - retries"),
    (r"models? unavailable|models down", "Models down"),
    (r"not eligible", "Not eligible"),
    (r"skipped by you", "You skipped"),
    (r"paused", "Paused"),
)


def mail_proof(job_id: str) -> dict:
    """THE EMPLOYER'S OWN EMAIL (2026-12-13, his rule: "every time a job is indeed sent it needs to send an
    email to feranicus@s4biz.io or evgeny@s4biz.io - if I don't see those emails then nothing is sent").
    -> {"n": mails filed against this application, "subject", "checked": is the mailbox being read at all,
    "why": the reason when it is not}. A mail is filed by mailwatch/mailmatch (arithmetic, never a model)."""
    out = {"n": 0, "subject": "", "checked": False, "why": ""}
    try:
        from . import gmail_read as _gm
        out["checked"] = bool(_gm.configured())
        out["why"] = "" if out["checked"] else (_gm.status().get("note") or "mail reading is off")
    except Exception as e:
        out["why"] = "mail check unavailable: %s" % type(e).__name__
    if job_id:
        try:
            from . import tracker as _tr
            ms = _tr.mails_for(job_id, limit=5)
            out["n"], out["subject"] = len(ms), (ms[0].get("subject", "") if ms else "")
        except Exception as e:
            out["why"] = out["why"] or "the mail table could not be read: %s" % type(e).__name__
    return out


def result_of(state: str, why: str = "", stage: str = "", mail: dict | None = None) -> dict:
    """{state, why, short, tone}: what happened when we APPLIED. A job still at the fit stage has no result yet.
    APPLIED IS GREEN ONLY WITH THE EMPLOYER'S EMAIL (2026-12-13): a thank-you page alone is 'Site only' (amber)
    - he got no emails for several 'Confirmed' cards, so the page alone is not proof he accepts."""
    state = str(state or "")
    if state == "applied" and str(why or "").startswith(APPLIED_BY_YOU) and not (mail or {}).get("n"):
        # HIS WORD is the evidence here (he applied himself); the employer's email still turns it 'Confirmed'
        return {"state": state, "why": str(why), "short": "Applied by you", "tone": "ok"}
    if state == "applied" and mail is not None:
        w = str(why or "")
        if mail.get("n"):
            return {"state": state, "why": "%s | the employer's email arrived: %s" % (w, mail.get("subject", "")),
                    "short": "Confirmed", "tone": "ok"}
        return {"state": state, "tone": "warn", "short": "Site only",
                "why": "%s | NO email from the employer yet - %s" % (
                    w, "not proven sent until one arrives in the mailbox you apply with" if mail.get("checked")
                    else "and the mailbox is NOT being read (%s), so it cannot be proven" % mail.get("why", ""))}
    if state == "rejected":
        w = str(why or "")
        if w.startswith(REJECTED_BY_YOU):
            return {"state": "rejected", "why": w, "short": "Rejected by you", "tone": "bad"}
        if w.startswith("Skipped by you"):
            return {"state": "rejected", "why": w, "short": "You skipped"}
        return {"state": "", "why": "", "short": "Not applied"}
    if state == "qualified":
        return {"state": "waiting", "why": "qualified - waiting for its turn to be applied", "short": "Waiting"}
    if state in ("queued", "working"):
        return {"state": state, "why": why, "short": (stage or state).capitalize()[:28]}
    w = str(why or "")
    for rx, label in _RESULT_RULES:
        if re.search(rx, w, re.I):
            return {"state": state, "why": w, "short": label}
    return {"state": state, "why": w, "short": short2(w) or state.replace("_", " ").capitalize()}


def with_labels(r: dict) -> dict:
    """A results row with FIT and RESULT attached; the raw score never goes to the page."""
    sc = r.pop("score", None)
    r["fit"] = fit_of(sc, r.get("state", ""), r.get("why", ""))
    r["result"] = result_of(r.get("state", ""), r.get("why", ""), r.get("stage", ""),
                            mail_proof(r.get("job_id", "")) if r.get("state") == "applied" else None)
    return r


def item_detail(owner: str, item_id: str) -> dict:
    """Everything about ONE job, for the screen behind a two-word label. Owner-checked: another account
    gets {known: False}, never a hint that the item exists."""
    with _lock, _con() as c:
        r = c.execute("SELECT * FROM items WHERE id=? AND owner=?", (str(item_id), owner)).fetchone()
        if not r:
            return {"known": False}
        d = dict(r)
        try:
            sc = json.loads(d.get("score") or "{}") or {}
        except (ValueError, TypeError):
            sc = {}
        ev = [dict(e) for e in c.execute("SELECT ts, line FROM events WHERE item=? ORDER BY ts DESC LIMIT 80", (str(item_id),))]
        hs = handoff_state(d, c)
        from . import mailapply as _ma
        mails = _ma.status_of(c, str(item_id))
        letters = _ma.letters_of(c, str(item_id))
        from . import mailrun as _mr
        run = _mr.of_item(c, str(item_id))
    keep = {k: d.get(k) for k in ("id", "title", "company", "url", "state", "stage", "why", "attempts",
                                  "job_id", "created", "updated", "improve", "handoff") if k in d}
    from . import countryfix as _cf
    keep["country"] = _cf.shown(owner, d)
    return dict(keep, known=True, mails=mails["mails"], letters=letters, mail_run=run, handoff_state=hs["state"], handoff_note=hs["note"], fit=fit_of(sc, d.get("state", ""), d.get("why", "")),
                result=result_of(d.get("state", ""), d.get("why", ""), d.get("stage", ""),
                                 mail_proof(d.get("job_id", "")) if d.get("state") == "applied" else None),
                votes=[{"model": str(v.get("model", "")), "score": v.get("score"), "why": str(v.get("why", ""))}
                       for v in (sc.get("votes") or []) if isinstance(v, dict)],
                rule=str(sc.get("rule") or ""), domain=sc.get("domain") or [], events=ev)


# ------------------------------------------------------------------------------- the worker's side
def home_bridge(worker: str, state: dict) -> None:
    """The twin's last MEASUREMENT of the home bridge (Tailscale exit node through his PC)."""
    keep = {k: str((state or {}).get(k) or "")[:120] for k in ("state", "ip", "direct", "why", "node")}
    with _lock, _con() as c:
        c.execute("INSERT OR REPLACE INTO bridge VALUES (?,?,?)", (str(worker)[:60], time.time(), json.dumps(keep)))


def heartbeat(worker: str, item: str = "", note: str = "") -> None:
    with _lock, _con() as c:
        c.execute("INSERT OR REPLACE INTO workers VALUES (?,?,?,?)", (str(worker)[:60], time.time(), item, str(note)[:200]))


def best_score(score) -> int:
    """PURE. The highest model score on an item (-1 when none) - the apply order."""
    try:
        sc = json.loads(score) if isinstance(score, str) else (score or {})
        return max([int(v.get("score")) for v in (sc.get("votes") or []) if isinstance(v, dict) and v.get("score") is not None] or [-1])
    except (ValueError, TypeError, AttributeError):
        return -1


def _owner_sql(owners) -> tuple:
    """None = every owner (the old single-worker behaviour, tests); a list = only these owners' jobs."""
    if owners is None:
        return "", []
    owners = [str(o).lower() for o in owners if o]
    if not owners:
        return " AND 0", []
    return " AND i.owner IN (%s)" % ",".join("?" * len(owners)), owners


def phase_for(state: str, stage: str, job_id: str) -> str:
    """PURE. screen -> tailor -> apply (his order, 2026-12-14). A qualified job without documents is
    TAILORED (and parked); one with documents is APPLIED. A job abandoned mid-way resumes where it was.
    stage 'retailor' (2026-12-19, repair): it HAS documents, but they are the bad ones - tailor again."""
    if state == "qualified" and stage == RETAILOR:
        return "tailor"
    if state == "qualified":
        return "apply" if job_id else "tailor"
    if state == "working" and stage == "applying":
        return "apply" if job_id else "tailor"
    if state == "working" and stage == "tailoring":
        return "apply" if job_id else "tailor"
    return "screen"


RETRY_HOLD_S = int(os.getenv("AUTOPILOT_RETRY_HOLD_S", "900"))
RETAILOR = "retailor"


# HIS ONE-TIME YES TO AUTOMATIC SENDING (2026-12-25, his order). Given once, kept with its time, its way in and the words he agreed
# to; taken back at any moment. A row is never changed except to close it, so the history stays readable.
CONSENT_WORDS = "Repaired and re-tailored applications are sent in my name, best score first, without asking me again."


def _consent(c, owner: str):
    return c.execute("SELECT granted, channel, words FROM consents WHERE owner=? AND revoked=0 ORDER BY granted DESC LIMIT 1", (owner,)).fetchone()


def consent(owner: str) -> dict:
    owner = str(owner or "").strip().lower()
    with _con() as c:
        r = _consent(c, owner)
        waiting = sum(c.execute("SELECT COUNT(*) FROM items WHERE campaign=? AND owner=? AND state='qualified'", (cid, owner)).fetchone()[0] for cid in _no_send_campaigns(c))
        last = c.execute("SELECT MAX(revoked) FROM consents WHERE owner=?", (owner,)).fetchone()[0] or 0
    return {"on": bool(r), "ts": r["granted"] if r else 0, "since": time.strftime("%d %b %Y %H:%M UTC", time.gmtime(r["granted"])) if r else "",
            "channel": r["channel"] if r else "", "words": CONSENT_WORDS, "revoked_ts": last, "waiting": waiting}


def set_consent(owner: str, on: bool, channel: str, now=None) -> dict:
    owner, now = str(owner or "").strip().lower(), now or time.time()
    if not owner:
        return {"on": False}
    with _lock, _con() as c:
        have = _consent(c, owner)
        if on and not have:
            c.execute("INSERT INTO consents(owner, granted, channel, words) VALUES(?,?,?,?)", (owner, now, channel[:20], CONSENT_WORDS))
        elif not on and have:
            c.execute("UPDATE consents SET revoked=?, revoked_by=? WHERE owner=? AND revoked=0", (now, channel[:20], owner))
        if bool(have) != bool(on):
            for r in c.execute("SELECT id FROM campaigns WHERE owner=? AND state='active'", (owner,)).fetchall():
                _event(c, "", r["id"], "AUTOMATIC SENDING %s by you (%s)" % ("switched ON" if on else "switched OFF", channel))
    _log(evt="autopilot_consent", owner=owner, on=bool(on), channel=channel)
    return consent(owner)


def _no_send_campaigns(c) -> set:
    """Campaigns whose documents are tailored and PARKED: the repair run sends nothing until he says so - once with 'send', or
    for good with his consent. Read at every claim, so taking the consent back holds the very next application."""
    out = set()
    yes = {r[0] for r in c.execute("SELECT owner FROM consents WHERE revoked=0")}
    for r in c.execute("SELECT id, params, owner FROM campaigns WHERE state='active'"):
        if str(r["owner"] or "").lower() in yes:
            continue
        try:
            if (json.loads(r["params"] or "{}") or {}).get("retailor_only"):
                out.add(r["id"])
        except (ValueError, TypeError):
            continue
    return out


def _mailed(c, item_id: str) -> str:
    """The addresses that already have this job's letter: a form that fails afterwards needs no second one."""
    try:
        r = c.execute("SELECT rcpt FROM mail_apply WHERE item=? AND state IN ('sent', 'unknown')", (item_id,)).fetchone()
        return r["rcpt"] if r else ""
    except Exception:                                          # no mail was ever sent here: the table is made with the first one
        return ""


def may_mail(item: dict) -> str:
    """'' or why no letter may leave for this job: the LAST question before every letter, whatever road led there (27 Dec 2026, his words: "you literary sent emails to all the jobs that were classifed as not appropriate").
    Only a job that is qualified NOW. A job he finishes himself (his button) is his own decision."""
    if int(item.get("handoff") or 0):
        return ""
    no = his_no(item)
    if no:
        return "your own rule: %s" % no
    if item.get("state") == "rejected":
        return "this job is rejected: %s" % str(item.get("why") or "")[:120]
    f = fit_of(item.get("score"), "", "")
    return "" if f["verdict"] == "qualified" else "this job is not qualified (%s)" % (f["short"] or "no verdict yet")


def _mail_no(c, item_id: str) -> str:
    """Why no email left for this job, in one line. '' = nothing is known against it."""
    try:
        from . import mailrun as _mr
        r = dict(c.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone())
        run = _mr.of_item(c, item_id)
        if run.get("state") in ("waiting", "running"):
            return "waits for its turn"
        if run.get("state") == "done" and run.get("result") not in ("", "sent", None):
            return str(run["result"])[:300]
        return may_mail(dict(r, handoff=0)) or ("" if r["job_id"] else "no resume and cover letter yet")
    except Exception as e:
        _log(evt="mail_no", err=type(e).__name__)
        return ""


def claim(worker: str, owners=None, mail: bool = False, site: bool = False) -> dict:
    """Abandoned work first (its lease expired), then SCREENING (every queued job of every active run is
    scored before anything is applied), then TAILORING every qualified job (its Pipeline card + resume +
    cover letter), then THE LETTERS of every tailored job (mailrun.py), then the FORMS, best score first.
    An item that has used MAX_ATTEMPTS fails with its last reason instead of looping forever."""
    now = int(time.time())
    # WHOSE JOBS (2026-12-13, the standby pool): his worker claims only his accounts' jobs, a slot worker
    # only its leaseholder's - decided HERE, by the route that knows which token called, never by the worker.
    osql, oargs = _owner_sql(owners)
    from . import tracker as _t
    # WHAT BROUGHT HIM INTERVIEWS GOES FIRST (26 Dec 2026, works.py): points for the ORDER only, no job is refused by them
    from . import works as _wk
    points = _wk.order(owners)
    with _lock, _con() as c:
        # A HOLD ABOUT OUR CAPACITY RETRIES BY ITSELF (2026-12-15): 'Models unavailable' / the AI allowance
        # are not facts about the job. After RETRY_HOLD_S they go back in the queue - no Start needed.
        dedupe(c, owners)                          # a duplicate is never screened, tailored or sent
        _who = ",".join(sorted(owners)) if owners else ""
        if time.time() - _REQUALIFIED.get(_who, 0.0) > 3600 and (owners is None or any(full(o) for o in owners)):
            _REQUALIFIED[_who] = time.time()
            try:
                requalify_wanted(c, owners, now)
                requalify_unfair(c, owners, now)
            except Exception as e:                 # looking back must never stop the work in front
                print("[autopilot] requalify: %s: %s" % (type(e).__name__, str(e)[:160]), flush=True)
        from .qualify import RETRY_ITSELF
        for _w in RETRY_ITSELF:
            # a job of a search that was stopped comes into the newest one that runs, else nobody would ever score it
            c.execute("UPDATE items SET campaign=COALESCE((SELECT cp.id FROM campaigns cp WHERE cp.owner=items.owner AND cp.state='active' AND cp.params NOT LIKE '%retailor_only%' ORDER BY cp.created DESC LIMIT 1), campaign), "
                      "state='queued', stage='', lease_until=0, worker='', updated=? WHERE state='hold' "
                      "AND why LIKE ? AND updated<? AND id IN (SELECT i.id FROM items i WHERE 1=1" + osql + ")",
                      [now, _w + "%", now - RETRY_HOLD_S] + oargs)
        # HE ASKED TO FINISH ONE HIMSELF (2026-12-13): it jumps the queue, whatever its campaign's state
        # handoff=2 = queued by a TICK SESSION (start_ticks): after anything he picked by hand, oldest first
        ho = c.execute("SELECT i.* FROM items i WHERE i.handoff IN (1,2,3) AND i.state='qualified'" + osql +
                       " ORDER BY i.handoff=2, i.updated LIMIT 1", oargs).fetchone()
        if ho:
            auto = int(ho["handoff"] or 0) == 3        # 3 = "Finish it automatically": filled, SENT, and shown in the live browser
            c.execute("UPDATE items SET state='working', worker=?, lease_until=?, attempts=1, handoff=?, updated=?, epoch=COALESCE(epoch,0)+1 WHERE id=?",
                      (str(worker)[:60], now + LEASE_S, 3 if auto else 1, now, ho["id"]))
            c.execute("DELETE FROM handoffs WHERE item=?", (ho["id"],))
            _event(c, ho["id"], ho["campaign"], ("AUTOMATIC: filling and sending %s - %s in the live browser" if auto else
                   "FINISH-IT-YOURSELF: refilling %s - %s in the live browser, then waiting for you") % (ho["title"], ho["company"]))
            d = dict(ho)
            d.update(state="working", attempts=1, epoch=int(ho["epoch"] or 0) + 1, phase="handoff", session=int(ho["handoff"] or 0) in (2, 3), auto=auto)
            d["route"] = route_for(c, ho["owner"])
            return {"item": d}
        # HIS BUTTON "Send alt emails" (28 Dec 2026): that one job is next, whatever is being scored
        if mail:
            from . import mailrun as _mr0
            from . import linkedin as _li0
            ml = _li0.take(c, worker, owners, time.time()) or _mr0.take(c, worker, owners, time.time(), his=True)
            if ml:
                card = _t.get(ml["job_id"]) if ml.get("job_id") else {}
                return {"item": dict(ml, jd=str((card or {}).get("jd_text") or "")[:20000], route=_route(c, ml["owner"]))}
        # FIRST COME, FIRST SERVED (1 Jan 2027, watch.py): the new jobs of a daily watch are scored, get their papers and their letters before any other search goes on
        from . import watch as _wt
        fast = sorted(_wt.lane(c, owners))
        quick = []
        if fast:
            inq = " AND i.campaign IN (%s)" % ",".join("?" * len(fast))
            quick = c.execute("SELECT i.* FROM items i WHERE (i.state='queued' OR (i.state='working' AND i.lease_until<?))" + inq + osql + " ORDER BY CASE WHEN i.state='working' THEN 0 ELSE 1 END, i.created LIMIT 20", [now] + fast + oargs).fetchall()
            good = [] if quick else c.execute("SELECT i.* FROM items i WHERE i.state='qualified'" + inq + osql, fast + oargs).fetchall()
            quick = quick or [r for r in good if not r["job_id"] or r["stage"] == RETAILOR][:20]
            if good and not quick and mail:
                from . import mailrun as _mrf
                _mrf.first(c, good, now)
                ml = _mrf.take(c, worker, owners, time.time(), only=fast)
                if ml:
                    card = _t.get(ml["job_id"]) if ml.get("job_id") else {}
                    return {"item": dict(ml, jd=str((card or {}).get("jd_text") or "")[:20000], route=_route(c, ml["owner"]))}
        rows = quick or c.execute("SELECT i.* FROM items i JOIN campaigns cp ON cp.id=i.campaign "
                         "WHERE cp.state='active' AND (i.state='queued' OR (i.state='working' AND i.lease_until<?))" + osql +
                         " ORDER BY CASE WHEN i.state='working' THEN 0 ELSE 1 END, i.created LIMIT 20", [now] + oargs).fetchall()
        if not rows:
            waiting = c.execute("SELECT i.* FROM items i JOIN campaigns cp ON cp.id=i.campaign "
                                "WHERE cp.state='active' AND i.state='qualified'" + osql, oargs).fetchall()
            # HIS ORDER (2026-12-14): 1 score every job, 2 TAILOR every qualified job (its Pipeline card and
            # documents exist before anything is sent), 3 only then send, best score first. A qualified job
            # without documents is tailored first; sending starts when none is left.
            untailored = [r for r in waiting if not r["job_id"] or r["stage"] == RETAILOR]
            # A REPAIR RUN SENDS NOTHING (2026-12-19): its jobs are re-tailored and parked until he presses Send
            parked = _no_send_campaigns(c)
            # HIS ORDER (27 Dec 2026): "1.search, 2 clasification and tailoring, 3. then all emails sent per job and only then 4. filling out forms ... because now the forms take all the time". While one letter can still go out, no form is opened
            from . import mailrun as _mr
            if mail and site:
                _mr.again(c, owners, time.time())
            if mail and not untailored:                    # only to a worker that knows this kind of job: an older one would open the form
                _mr.first(c, [r for r in waiting if r["campaign"] not in parked], now)
                ml = _mr.take(c, worker, owners, time.time())
                if ml:
                    card = _t.get(ml["job_id"]) if ml.get("job_id") else {}
                    return {"item": dict(ml, jd=str((card or {}).get("jd_text") or "")[:20000], route=_route(c, ml["owner"]))}
                left = _mr.due(c, owners, time.time())
                if left:
                    return {"item": None, "idle": "the emails go first: %d job(s) still get their letters, then the forms start" % left, "route": route_for(c, owners[0]) if owners else "auto"}
            sendable = [r for r in waiting if r["campaign"] not in parked and not braked(c, r["owner"], now)]
            # WHAT CAN GO OUT ALONE GOES FIRST (2026-12-23): a site whose recent forms all ended at a captcha is sent
            # after the others - never dropped, best score first within each group.
            slow = set() if untailored else captcha_hosts(c)
            rows = sorted(untailored or sendable, key=lambda r: (_host_of(r["url"]) in slow, -(best_score(r["score"]) + points.get(r["id"], (0,))[0]), r["created"]))[:20]
        if not rows:
            imp = [r for r in _improve_candidates(c, now)
                   if (owners is None or str(r["owner"]).lower() in [str(o).lower() for o in owners]) and not braked(c, r["owner"], now)]
            if imp:
                r = imp[0]
                rnd = int(r["improve"] or 0) + 1
                c.execute("UPDATE items SET state='working', worker=?, lease_until=?, improve=?, attempts=0, updated=?, epoch=COALESCE(epoch,0)+1 WHERE id=?",
                          (str(worker)[:60], now + LEASE_S, rnd, now, r["id"]))
                _event(c, r["id"], r["campaign"], "IMPROVING (round %d of %d): %s - %s, last time: %s" % (
                    rnd, IMPROVE_ROUNDS, r["title"], r["company"], (r["why"] or "")[:160]))
                d = dict(r)
                d.update(state="working", attempts=1, epoch=int(r["epoch"] or 0) + 1, improve=rnd, phase="improve")
                d["route"] = route_for(c, r["owner"])
                return {"item": d}
        for r in rows:
            no = his_no(dict(r)) if r["state"] == "qualified" and not int(r["handoff"] or 0) else ""
            if no:                                          # scored under older rules: it is not sent, and nobody gets a mail about it
                c.execute("UPDATE items SET state='rejected', why=?, updated=? WHERE id=?", (no, now, r["id"]))
                _event(c, r["id"], r["campaign"], "REJECTED by your rules before sending: %s - %s" % (r["title"], no))
                continue
            # an ABANDONED job first: it was already in progress, and it may be half-applied
            if r["attempts"] >= MAX_ATTEMPTS:
                c.execute("UPDATE items SET state='failed', updated=? WHERE id=?", (now, r["id"]))
                _event(c, r["id"], r["campaign"], "FAILED after %d attempts: %s - %s" % (r["attempts"], r["title"], r["why"] or "no reason reported"))
                continue
            resumed = r["state"] == "working"
            c.execute("UPDATE items SET state='working', worker=?, lease_until=?, attempts=attempts+1, updated=?, epoch=COALESCE(epoch,0)+1 WHERE id=?",
                      (str(worker)[:60], now + LEASE_S, now, r["id"]))
            _event(c, r["id"], r["campaign"], "%s %s - %s (attempt %d)%s" % (
                "RESUMED" if resumed else "claimed", r["title"], r["company"], r["attempts"] + 1,
                (" from stage %s, the previous worker's lease expired" % r["stage"]) if resumed else
                "  [order: %s]" % points[r["id"]][1] if points.get(r["id"], (0, ""))[1] else ""))
            d = dict(r)
            d.update(state="working", attempts=r["attempts"] + 1, epoch=int(r["epoch"] or 0) + 1, phase=phase_for(r["state"], r["stage"], r["job_id"]),
                     retailor=(r["state"] == "qualified" and r["stage"] == RETAILOR), mailed=_mailed(c, r["id"]))
            d["route"] = route_for(c, r["owner"])
            d["posting"] = _wt.text_of(c, r["id"]) if fast else ""      # the source gave the text: nobody has to open LinkedIn to read it
            return {"item": d}
        if owners is not None and not all(is_main(o) for o in owners):
            # a slot's log never sees anyone else's counts, and only a member's slot uses the home address
            return {"item": None, "idle": "nothing left to do for this search", "route": route_for(c, owners[0]) if owners else "server"}
        idle = _idle_reason(c, now)
        # THE SWITCH REACHES AN IDLE WORKER TOO (2026-12-13): the route travelled only on a claimed job,
        # so his "home IP for every site" did nothing to the live browser while no job was handed out.
        # One autopilot account (USERS); with several, the first one's switch is the one applied.
        route = _route(c, sorted(USERS)[0]) if USERS else "auto"
    return {"item": None, "idle": idle, "route": route}


def _idle_reason(c, now) -> str:
    """WHY claim() handed out nothing, in counts (2026-12-12: he pressed Resume, nothing ran, and neither
    side could say whether the server had no work or the worker never asked). The worker logs it when
    it changes, so 'idle' is a measured state, never a guess."""
    try:
        act = c.execute("SELECT COUNT(*) FROM campaigns WHERE state='active'").fetchone()[0]
        def n(cond, *a):
            return c.execute("SELECT COUNT(*) FROM items i JOIN campaigns cp ON cp.id=i.campaign "
                             "WHERE cp.state='active' AND " + cond, a).fetchone()[0]
        paused = c.execute("SELECT COUNT(*) FROM campaigns WHERE state='paused'").fetchone()[0]
        # 215 TAILORED JOBS WAITED FOR HIS WORD AND NOTHING SAID SO (2026-12-24): the idle line counted them as "qualified"
        held = sum(n("i.state='qualified' AND i.campaign=?", cid) for cid in _no_send_campaigns(c))
        return ("active campaigns %d (paused %d); in them: queued %d, qualified %d, working with a live lease %d%s"
                % (act, paused, n("i.state='queued'"), n("i.state='qualified'"),
                   n("i.state='working' AND i.lease_until>=?", now), "; WAITING FOR YOUR SEND: %d repaired" % held if held else "")
                + "".join("; BRAKE: sending stopped, %s" % x["kind"] for x in c.execute("SELECT * FROM brake").fetchall() if braked(c, x["owner"], now)))
    except Exception as e:
        return "idle reason unreadable: %s" % type(e).__name__


def _improve_candidates(c, now) -> list:
    """PHASE 3. Only for a run whose phases 1 and 2 are DONE - nothing queued, nothing qualified, nothing
    in progress - and never a job he already moved on his Pipeline board himself (he applied by hand:
    a second submission to a real employer is worse than none). Fewest rounds first, best score first."""
    busy = {r[0] for r in c.execute("SELECT DISTINCT campaign FROM items WHERE state IN ('queued','qualified') "
                                     "OR (state='working' AND lease_until>=?)", (now,)).fetchall()}
    rows = c.execute("SELECT i.* FROM items i JOIN campaigns cp ON cp.id=i.campaign WHERE cp.state='active' AND "
                     + IMPROVABLE_SQL + " AND i.id NOT IN (SELECT item FROM skips)", (IMPROVE_ROUNDS,)).fetchall()
    rows = [r for r in rows if r["campaign"] not in busy and not _moved_by_him(r)]
    return sorted(rows, key=lambda r: (int(r["improve"] or 0), -best_score(r["score"]), r["created"]))


def _moved_by_him(r) -> bool:
    """His Pipeline card for this job is past 'tailored' (he dragged it) -> hands off. Fails CLOSED: an
    unreadable tracker means we do not know, and not knowing never re-submits."""
    if not r["job_id"]:
        return False
    try:
        from . import tracker
        row = tracker.get(r["job_id"]) or {}
        return bool(row) and str(row.get("stage") or "tailored") != "tailored"
    except Exception as e:
        _log(evt="autopilot_tracker_unreadable", item=r["id"], err=type(e).__name__)
        return True


# ------------------------------------------------------------------ THE BRAKE (2026-12-26)
# 25 Dec: a check of mine was wrong and 23 applications in a row were refused for the same reason; nothing stopped it. Now: BRAKE_N different jobs in a
# row that end with the same kind of failure of OURS (episodes.py names it) stop the sending for that account. Scoring and tailoring go on, a job he starts
# himself goes on, and he is told once. It opens by itself with the next release, after BRAKE_S, or when he presses Start or writes 'send'.
BRAKE_N, BRAKE_S = int(os.getenv("AUTOPILOT_BRAKE_N", "3")), int(os.getenv("AUTOPILOT_BRAKE_S", "43200"))
BRAKE_KINDS = {"DOCUMENTS_REFUSED", "SITE_REFUSED", "FIELD_NOT_OPERATED", "PAGE_NOT_UNDERSTOOD", "TOO_SLOW", "UNKNOWN"}
_BUILD = {"v": None}


def build_id() -> str:
    if _BUILD["v"] is None:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "BUILD_STAMP"), encoding="utf-8") as fh:
                _BUILD["v"] = fh.read().strip()[:80]
        except OSError:
            _BUILD["v"] = "unknown"
    return _BUILD["v"]


def _outcome(c, r, state: str, kind: str, now: float) -> str:
    """One finished sending attempt. -> the kind that pulled the brake just now, or ''."""
    if state not in ("applied", "hold", "failed", "needs_human") or not (state == "applied" or kind):
        return ""
    c.execute("INSERT INTO outcomes VALUES (?,?,?,?,?,?,?)", (now, r["id"], r["owner"], r["url"], kind, 1 if state == "applied" else 0, build_id()))
    c.execute("DELETE FROM outcomes WHERE ts<?", (now - 90 * 86400,))
    if state == "applied":
        c.execute("DELETE FROM brake WHERE owner=?", (r["owner"],))
        return ""
    last = c.execute("SELECT item, kind, sent FROM outcomes WHERE owner=? AND build=? AND ts>? ORDER BY ts DESC LIMIT 40", (r["owner"], build_id(), now - 86400)).fetchall()
    row = []
    for x in last:                                    # the unbroken run of the same kind, each job once
        if x["sent"] or x["kind"] != kind:
            break
        if x["item"] not in row:
            row.append(x["item"])
    if kind not in BRAKE_KINDS or len(row) < BRAKE_N or braked(c, r["owner"], now):
        return ""
    c.execute("INSERT OR REPLACE INTO brake VALUES (?,?,?,?)", (r["owner"], now, kind, build_id()))
    return kind


def braked(c, owner: str, now: float) -> str:
    r = c.execute("SELECT ts, kind, build FROM brake WHERE owner=?", (owner,)).fetchone()
    return r["kind"] if r and r["build"] == build_id() and now - r["ts"] < BRAKE_S else ""


def release_brake(owner: str) -> None:
    with _lock, _con() as c:
        c.execute("DELETE FROM brake WHERE owner=?", (str(owner or "").strip().lower(),))
        c.execute("DELETE FROM outcomes WHERE owner=? AND sent=0 AND ts>?", (str(owner or "").strip().lower(), time.time() - 86400))


def outcome_counts(days: float = 1, now=None) -> dict:
    """For the hourly mail: {'sent': n, 'kinds': [(jobs, kind)], 'braked': [kinds]}."""
    now = now or time.time()
    with _con() as c:
        sent = c.execute("SELECT COUNT(DISTINCT item) FROM outcomes WHERE sent=1 AND ts>?", (now - days * 86400,)).fetchone()[0]
        kinds = [(x[0], x[1]) for x in c.execute("SELECT COUNT(DISTINCT item) n, kind FROM outcomes WHERE sent=0 AND ts>? GROUP BY kind ORDER BY n DESC", (now - days * 86400,)).fetchall()]
        held = [x["kind"] for x in c.execute("SELECT * FROM brake").fetchall() if x["build"] == build_id() and now - x["ts"] < BRAKE_S]
    return {"sent": sent, "kinds": kinds, "braked": held}


def report(worker: str, item_id: str, state: str = "working", stage: str = "", why: str = "",
           score=None, job_id: str = "", line: str = "", epoch: int = 0, kind: str = "") -> dict:
    """One step of one item. Refuses a worker that does not hold the lease (a resumed item has a new
    holder), a state outside STATES, and any change to an item that is already final."""
    if state not in STATES or (stage and stage not in STAGES):
        return {"ok": False, "why": "unknown state/stage"}
    now = int(time.time())
    with _lock, _con() as c:
        r = c.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        if not r:
            return {"ok": False, "why": "no such item"}
        from . import mailrun as _mr
        from . import linkedin as _li
        if _mr.holds(c, worker, item_id) or _li.holds(c, worker, item_id):                    # a letters run: its lines are kept, the job's state is not its business
            if line:
                _event(c, item_id, r["campaign"], line)
            return {"ok": True, "go": True, "stop": ""}
        if r["state"] in FINAL:
            return {"ok": False, "why": "the item is already %s" % r["state"]}
        # FENCING: a run that was given up (a restart, an expired lease) may still be alive and report into the NEW run of the same job - the worker's name is
        # the same. The number it was handed at its claim is not.
        if r["worker"] != str(worker)[:60] or r["state"] != "working" or (epoch and epoch != int(r["epoch"] or 0)):
            # 'go': False + a stop reason, so a worker still looping on it (a hand-off wait) ENDS instead of
            # waiting out its 45 minutes on an item that is no longer its own
            return {"ok": False, "go": False, "stop": "not_holder", "why": "this worker does not hold the item"}
        c.execute("UPDATE items SET state=?, stage=?, why=COALESCE(NULLIF(?,''),why), score=COALESCE(?,score), "
                  "job_id=COALESCE(NULLIF(?,''),job_id), lease_until=?, updated=?, "
                  "attempts=CASE WHEN ?='qualified' THEN 0 ELSE attempts END WHERE id=?",
                  (state, stage or r["stage"], str(why)[:500], json.dumps(score) if score is not None else None,
                   str(job_id)[:120], (now + LEASE_S) if state == "working" else 0, now, state, item_id))
        msg = line or ("%s%s: %s - %s%s" % (state.upper(), ("/" + stage) if stage else "", r["title"], r["company"],
                                              (" (%s)" % why) if why else ""))
        _event(c, item_id, r["campaign"], msg)
        owner, url, title, company, ats = r["owner"], r["url"], r["title"], r["company"], r["ats"]
        pulled = _outcome(c, r, state, str(kind or "")[:40], time.time())
        if pulled:
            _event(c, item_id, r["campaign"], "BRAKE: %d jobs in a row ended the same way (%s). No more applications go out until this is repaired; press Start to go on anyway" % (BRAKE_N, pulled))
        # PAUSE AND SKIP MUST REACH THE ENGINE (2026-12-11: he pressed Pause and the agent kept
        # browsing Jobicy for 15 minutes). Every report the worker sends gets the answer "keep going?"
        cp = c.execute("SELECT state FROM campaigns WHERE id=?", (r["campaign"],)).fetchone()
        skipped = c.execute("SELECT 1 FROM skips WHERE item=?", (item_id,)).fetchone()
        hd = c.execute("SELECT outcome FROM handoffs WHERE item=?", (item_id,)).fetchone()
        if r["handoff"]:
            # a handoff runs whatever a PAUSE says; his buttons, his Skip and his STOP end it (2026-12-14: he pressed
            # Stop and the wait went on for 35 more minutes)
            stop = ("handoff:" + hd["outcome"]) if hd else ("skipped" if skipped else (
                "stopped" if (cp and cp["state"] == "stopped") else ""))
            if state != "working":
                c.execute("UPDATE items SET handoff=0 WHERE id=?", (item_id,))
                c.execute("DELETE FROM handoffs WHERE item=?", (item_id,))
                if state == "needs_human":      # he is not there (any more): the session ends, the rest wait as before
                    if str(why).startswith(TICK_WHY):       # ...and so does this one: the next 'ticks' opens it again
                        c.execute("UPDATE items SET state='hold' WHERE id=?", (item_id,))
                    c.execute("UPDATE items SET handoff=0, state='hold', why=?, updated=? WHERE owner=? AND handoff=2",
                              (TICK_WHY + " - reply 'ticks' to open them", now, r["owner"]))
        else:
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
    if pulled:
        _log(evt="autopilot_brake", owner=owner, kind=pulled, build=build_id())
        try:
            from . import electronic_chat, notify
            text = "BRAKE: %d applications in a row ended the same way (%s), last: %s - %s: %s. Nothing more is sent until it is repaired. 'Start' goes on anyway." % (BRAKE_N, pulled, title, company, str(why)[:200])
            electronic_chat.chat_add(owner, "assistant", text)
            notify.telegram(text)
        except Exception as e:
            _log(evt="autopilot_brake", result="not_told", err=type(e).__name__)
    return {"ok": True, "go": not stop, "stop": stop}


def confirm_applied(worker: str, item_id: str, why: str = "") -> bool:
    """THE POSTMORTEM (2026-12-12): the twin re-read a saved page and found the SITE's own confirmation
    (Personio 'Vielen Dank für deine Bewerbung', Workable 'Application submitted') on a card that says
    needs_human. Only from needs_human / hold / failed; the evidence line goes on the card and the
    Pipeline row is written exactly as a live 'applied' report writes it."""
    now = int(time.time())
    with _lock, _con() as c:
        r = c.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        # + queued (2026-12-13): a failed ATTEMPT goes back to the queue, and that is exactly the Primus case -
        # the engine timed out, he finished the form himself in noVNC, the site said "Vielen Dank". The
        # evidence is the SITE's own page on the job's own URL; applied/rejected/skipped stay final.
        if not r or r["state"] not in ("hold", "needs_human", "failed", "queued", "qualified"):      # qualified: the letter to the posting's own address goes before the form
            return False
        c.execute("UPDATE items SET state='applied', lease_until=0, worker='', why=?, updated=? WHERE id=?",
                  (str(why or "the site confirmed it - seen on the saved page")[:500], now, item_id))
        _event(c, item_id, r["campaign"], "APPLIED (confirmed afterwards): %s - %s (%s)" % (r["title"], r["company"], why))
        owner, url, title, company, ats, jid = r["owner"], r["url"], r["title"], r["company"], r["ats"], r["job_id"] or ""
    try:
        from . import tracker
        tracker.record_sent(jid or ("autopilot-" + item_id), email=owner, url=url, employer=company,
                            title=title, status="applied", note="autopilot postmortem: " + str(why)[:200], ats=ats)
    except Exception as e:
        _log(evt="autopilot_tracker_error", item=item_id, err="%s: %s" % (type(e).__name__, str(e)[:160]))
    _log(evt="autopilot_confirmed_afterwards", item=item_id, why=str(why)[:160], worker=str(worker)[:60])
    return True


def requeue(worker: str, item_id: str, why: str = "") -> bool:
    """CONTINUE (2026-12-12): a job parked waiting for his answers goes back to `qualified` - the apply
    queue - once he has answered. Only from hold / needs_human / failed: an applied or rejected job never."""
    now = int(time.time())
    with _lock, _con() as c:
        r = c.execute("SELECT state, campaign, title, company FROM items WHERE id=?", (item_id,)).fetchone()
        if not r or r["state"] not in ("hold", "needs_human", "failed"):
            return False
        c.execute("UPDATE items SET state='qualified', attempts=0, lease_until=0, worker='', why=?, updated=? "
                  "WHERE id=?", (str(why or "continuing with your answers")[:300], now, item_id))
        # its run may have ended: the continuation must still be handed out
        c.execute("UPDATE campaigns SET state='active' WHERE id=? AND state='stopped'", (r["campaign"],))
        _event(c, item_id, r["campaign"], "CONTINUING: %s - %s (%s)" % (r["title"], r["company"], why or "your answers arrived"))
    _log(evt="autopilot_requeue", item=item_id, why=str(why)[:160])
    return True


TICK_WHY = "Waiting for your tick"          # the worker's own words for a parked captcha (autopilot_worker.apply)


def _host_of(url: str) -> str:
    """jobs.lever.co/x -> lever.co; acme.bamboohr.com -> bamboohr.com. One ATS = one name, whatever the employer."""
    h = re.sub(r"^https?://", "", str(url or "").lower()).split("/")[0].split(":")[0]
    return ".".join(h.split(".")[-2:])


def captcha_hosts(c, last: int = 6) -> set:
    """The sites whose last `last` finished attempts (at least 3) were ALL stopped by a human check. PURE over the rows;
    one application that went through takes the site off the list again."""
    seen = {}
    for r in c.execute("SELECT url, state, why FROM items WHERE stage='applying' AND state IN ('applied','hold','needs_human','failed') "
                       "ORDER BY updated DESC LIMIT 400").fetchall():
        seen.setdefault(_host_of(r["url"]), []).append(r["state"] != "applied" and bool(re.search(r"(?i)tick|captcha|human check", str(r["why"] or ""))))
    return {h for h, v in seen.items() if len(v[:last]) >= 3 and all(v[:last])}


def start_ticks(owner: str) -> int:
    """THE TICK SESSION: every application of his that stopped only at a captcha is queued for the live browser."""
    now, n = int(time.time()), 0
    owner = str(owner or "").strip().lower()
    with _lock, _con() as c:
        for r in c.execute("SELECT id, campaign FROM items WHERE owner=? AND state='hold' AND handoff=0 AND why LIKE ? ORDER BY updated DESC LIMIT 40",
                           (owner, TICK_WHY + "%")).fetchall():
            c.execute("UPDATE items SET state='qualified', handoff=2, attempts=0, lease_until=0, worker='', updated=? WHERE id=?", (now + n, r["id"]))
            c.execute("DELETE FROM handoffs WHERE item=?", (r["id"],))
            _event(c, r["id"], r["campaign"], "tick session: queued for the live browser")
            n += 1
    _log(evt="autopilot_ticks", owner=owner, queued=n)
    return n


HANDOFF_FROM = ("needs_human", "hold", "failed", "applied", "qualified", "queued")


def request_handoff(owner: str, item_id: str, auto: bool = False) -> dict:
    """FINISH IT YOURSELF (2026-12-13, his words: "click every link of each job and it needs to open inside
    the docker chrome with the state of what was filled ... then explicitly wait for me till I confirm").
    The job jumps the queue; the worker refills the form with everything we know (stops BEFORE Submit),
    leaves it open in the live browser and waits for his 'I submitted it' / 'Give up'. Owner-checked."""
    now = int(time.time())
    with _lock, _con() as c:
        r = c.execute("SELECT * FROM items WHERE id=? AND owner=?", (str(item_id), str(owner or "").lower())).fetchone()
        if not r:
            return {"ok": False, "why": "no such job on this account"}
        if r["handoff"]:
            # 2026-12-14: a SECOND press reset the item under a worker already waiting on it - the worker lost
            # the lease, every 'Stop' after that was refused, and it sat 'waiting for you' for 45 minutes.
            return {"ok": False, "why": "it is already handed to the live browser (%s) - use 'Stop waiting' to end it first"
                    % handoff_state(dict(r), c)["state"]}
        if auto and r["state"] == "applied":
            return {"ok": False, "why": "it is already sent - Electronic does not send the same application twice"}
        if r["state"] not in HANDOFF_FROM:
            return {"ok": False, "why": "it is %s right now - wait until the current run on it ends" % r["state"]}
        # ONE live browser: a hand-off still running on ANOTHER of his jobs is told to let go ('handoff:superseded')
        for o in c.execute("SELECT id, campaign FROM items WHERE owner=? AND handoff IN (1,3) AND id<>?",
                           (str(owner or "").lower(), str(item_id))).fetchall():
            c.execute("INSERT OR REPLACE INTO handoffs VALUES (?,?,?)", (o["id"], "superseded", time.time()))
            _event(c, o["id"], o["campaign"], "you handed off another job - the live browser lets go of this one")
        c.execute("UPDATE items SET state='qualified', handoff=?, attempts=0, lease_until=0, worker='', updated=? WHERE id=?",
                  (3 if auto else 1, now, item_id))
        c.execute("DELETE FROM handoffs WHERE item=?", (item_id,))
        c.execute("DELETE FROM skips WHERE item=?", (item_id,))
        _event(c, item_id, r["campaign"], "you asked to finish this one %s - it is next for the live browser" % ("automatically" if auto else "yourself"))
    _log(evt="autopilot_handoff", item=item_id, auto=auto)
    return {"ok": True}


def end_handoff(owner: str, item_id: str, outcome: str) -> bool:
    """His button while the form waits for him: 'submitted' (he sent it) or 'gave_up'."""
    if outcome not in ("submitted", "gave_up"):
        return False
    with _lock, _con() as c:
        r = c.execute("SELECT campaign FROM items WHERE id=? AND owner=? AND handoff IN (1,3)", (str(item_id), str(owner or "").lower())).fetchone()
        if not r:
            return False
        c.execute("INSERT OR REPLACE INTO handoffs VALUES (?,?,?)", (item_id, outcome, time.time()))
        _event(c, item_id, r["campaign"], "you pressed: %s" % ("I submitted it" if outcome == "submitted" else "Give up"))
    return True


APPLIED_BY_YOU = "Applied by you"


def mark_applied_by_him(owner: str, item_id: str, via: str = "button", record: bool = True) -> dict:
    """HE APPLIED IT HIMSELF (2026-12-14, his words: "the I had applied button gone so if I manually applied I can't
    progress any more and claim the job as truly applied"). Any state except applied: the job becomes APPLIED with
    his word as the evidence, its Pipeline row is written like any applied job, a running engine or a waiting
    hand-off lets go (worker cleared -> its next report gets stop=not_holder). -> {ok, why}."""
    now = int(time.time())
    owner = str(owner or "").strip().lower()
    with _lock, _con() as c:
        r = c.execute("SELECT * FROM items WHERE id=? AND owner=?", (str(item_id), owner)).fetchone()
        if not r:
            return {"ok": False, "why": "no such job of yours"}
        if r["state"] == "applied":
            return {"ok": False, "why": "it is already marked applied"}
        why = "%s (%s)" % (APPLIED_BY_YOU, via)
        c.execute("UPDATE items SET state='applied', stage='applying', lease_until=0, worker='', handoff=0, why=?, "
                  "updated=? WHERE id=?", (why, now, item_id))
        c.execute("DELETE FROM handoffs WHERE item=?", (item_id,))
        _event(c, item_id, r["campaign"], "APPLIED BY YOU (%s): %s - %s" % (via, r["title"], r["company"]))
        owner_, url, title, company, ats, jid = r["owner"], r["url"], r["title"], r["company"], r["ats"], r["job_id"] or ""
    if record:                                # from the Pipeline itself the row already says so (and may be LATER)
        try:
            from . import tracker
            tracker.record_sent(jid or ("autopilot-" + item_id), email=owner_, url=url, employer=company,
                                title=title, status="applied", note="applied by him: " + via, ats=ats)
        except Exception as e:
            _log(evt="autopilot_tracker_error", item=item_id, err="%s: %s" % (type(e).__name__, str(e)[:160]))
    _log(evt="autopilot_applied_by_him", item=item_id, via=via)
    return {"ok": True, "why": "marked applied - it is in your Pipeline as Applied"}


# THE PIPELINE AND JOB SCOUT ARE ONE TRUTH (2026-12-17, his words: "if I move a job in Pipeline to Applied it need
# also to change its status inside job scout that I had applied"). Any stage that means 'sent' (applied and every
# stage after it) marks the Job Scout item applied - by HIM, from the Pipeline. Rejected / tailored change nothing
# here: the Pipeline's 'rejected' is the employer's answer, not a fit verdict.
SENT_STAGES = ("applied", "hr_screen", "tech", "task", "manager", "final", "offer", "negotiation", "signed")


def sync_from_pipeline(job_id: str, stage: str, reason: str = "") -> dict:
    """-> {synced: [item ids], why}. Finds the item by the Tailor job id it carries, by the 'autopilot-<item>'
    row id, or by the posting URL - always within the row's OWN account."""
    from . import tracker as _tr
    if stage not in SENT_STAGES + ("rejected",):
        return {"synced": [], "why": "stage %s changes nothing in Job Scout" % stage}
    row = _tr.get(job_id) or {}
    owner = str(row.get("email") or "").strip().lower()
    if not owner:
        return {"synced": [], "why": "the row has no account"}
    urls = [u for u in (row.get("jd_url"), row.get("sent_url")) if u]
    iid = job_id[len("autopilot-"):] if str(job_id).startswith("autopilot-") else ""
    with _lock, _con() as c:
        hits = c.execute("SELECT id, state FROM items WHERE owner=? AND (job_id=? OR id=?"
                         + (" OR url IN (%s)" % ",".join("?" * len(urls)) if urls else "") + ")",
                         [owner, job_id, iid] + urls).fetchall()
    out = []
    for h in hits:
        if stage == "rejected":
            # HIS REJECTED COLUMN IS HIS WORD (2026-12-17): Job Scout follows it, with the reason he gave on the card
            if reject_item(owner, h["id"], reason=reason, via="Pipeline", after_applied=True).get("ok"):
                out.append(h["id"])
        elif h["state"] != "applied" and mark_applied_by_him(owner, h["id"], via="Pipeline", record=False).get("ok"):
            out.append(h["id"])
    if stage == "rejected" and not hits:
        # A CARD FROM THE TAILOR PAGE has no queue item - his reason still teaches the qualifier
        try:
            from . import lessons as _les
            _les.record(owner, row.get("title", ""), row.get("employer", ""), reason,
                        jd=row.get("jd_text") or "", via="Pipeline")
        except Exception as e:
            _log(evt="lesson_error", err="%s: %s" % (type(e).__name__, str(e)[:120]))
    return {"synced": out, "why": "" if out else "no Job Scout item for this card (or it is already applied)"}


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


def queue_note(owner: str, q) -> str:
    """WHY IT IS NOT OPEN YET, from the apply agent's own last sign of life (2026-12-25, his words: "why me ... is been
    queued": the page promised 'within a minute' for half an hour while the browser was down). `q` = one-row query."""
    if not is_main(owner):
        return "next in line: your live browser opens it when it is up"
    w = q("SELECT seen, item, note FROM workers WHERE name NOT LIKE 'slot%' ORDER BY seen DESC LIMIT 1", ())
    if not w:
        return "NOT open yet: the apply agent has never reported. It opens by itself when the agent is up"
    age, note = time.time() - float(w["seen"] or 0), str(w["note"] or "")
    if age > 180:
        return "NOT open yet: the apply agent has been silent for %d min (a restart or a release). It opens by itself when the agent is back" % (age // 60)
    if note.startswith("waiting: "):
        return "NOT open yet: %s. It opens by itself as soon as that is over" % note[9:]
    busy = q("SELECT i.title, i.company FROM items i WHERE i.state='working' AND i.worker NOT LIKE 'slot%' AND i.lease_until>? "
             "ORDER BY i.updated DESC LIMIT 1", (int(time.time()),))
    if busy:
        return "next: there is one live browser and it is finishing %s - %s first" % (busy["title"], busy["company"])
    return "next: it opens in the live browser within a minute"


def release_own(worker: str) -> int:
    """THE WORKER HAS JUST STARTED (2026-12-25): whatever is still booked on its own name belongs to its dead self. The twin
    rebooted 40 s after his job was opened; the job stayed booked for 30 min and he looked at an empty browser. A job he
    is finishing goes back to the front; any other is free at once, and the restart does not cost it an attempt."""
    now, n, mine = int(time.time()), 0, []
    with _lock, _con() as c:
        from . import mailrun as _mr
        _mr.release(c, worker)
        from . import linkedin as _li
        _li.release(c, worker)
        for r in c.execute("SELECT * FROM items WHERE state='working' AND worker=?", (str(worker)[:60],)).fetchall():
            end = c.execute("SELECT outcome FROM handoffs WHERE item=?", (r["id"],)).fetchone() if r["handoff"] else None
            if end:                                  # he pressed a button while the agent was down: his word counts, nothing reopens
                sent = end["outcome"] == "submitted"
                c.execute("UPDATE items SET state='needs_human', why='you stopped waiting', handoff=0, worker='', lease_until=0, updated=? "
                          "WHERE id=?", (now, r["id"]))
                c.execute("DELETE FROM handoffs WHERE item=?", (r["id"],))
                if sent:
                    mine.append((r["owner"], r["id"]))
                _event(c, r["id"], r["campaign"], "closed: you pressed '%s'" % ("I submitted it" if sent else "Stop waiting"))
            elif r["handoff"]:
                c.execute("UPDATE items SET state='qualified', worker='', lease_until=0, updated=? WHERE id=?", (now, r["id"]))
                _event(c, r["id"], r["campaign"], "the apply agent restarted - your job is opened again now")
            else:
                c.execute("UPDATE items SET lease_until=0, attempts=MAX(0, attempts-1), updated=? WHERE id=?", (now, r["id"]))
                _event(c, r["id"], r["campaign"], "the apply agent restarted - this job goes on now")
            n += 1
    for owner, item in mine:
        mark_applied_by_him(owner, item)            # the Pipeline card too
    return n


def handoff_state(r: dict, c=None) -> dict:
    """THE TRUTH ABOUT A HAND-OFF, for the job screen (2026-12-14: it said 'Queued: the live browser refills it
    next' while the worker had been waiting on it for 10 minutes). From the item row + its newest event:
    none | queued | refilling | waiting | ended. `c` = an open connection (caller holds _lock) or None."""
    if not r or not r.get("handoff"):
        return {"state": "none", "note": ""}
    def _q(sql, args):
        if c is not None:
            return c.execute(sql, args).fetchone()
        with _lock, _con() as cc:
            return cc.execute(sql, args).fetchone()
    hd = _q("SELECT outcome FROM handoffs WHERE item=?", (r["id"],))
    if hd:
        return {"state": "ended", "note": "%s - the worker lets go of it at its next step (within 20 s)"
                % {"submitted": "you pressed 'I submitted it'", "superseded": "you handed off another job"}.get(
                    hd["outcome"], "you pressed 'Stop waiting'")}
    if r.get("state") != "working":
        return {"state": "queued", "note": queue_note(str(r.get("owner") or ""), _q)}
    ev = _q("SELECT line FROM events WHERE item=? ORDER BY ts DESC LIMIT 1", (r["id"],))
    if ev and str(ev["line"]).startswith("waiting for you in the live browser"):
        return {"state": "waiting", "note": str(ev["line"])}
    if int(r.get("handoff") or 0) == 3:
        return {"state": "refilling", "note": "Electronic fills it in and sends it now. Watch it in the live browser; you are only needed for a human check"}
    return {"state": "refilling", "note": "the worker is filling it in the live browser right now"}


# WORDS THAT ARE NOT A JOB: the request itself, never a match key
_FIND_STOP = set("""skip reject rejected drop dont don't do not apply applying to the a an this that job jobs position
role please ok okay just it for at with and or of in on my me i you should be them him her us from one is are was
cancel remove withdraw no longer want any more anymore interested communicate back mark as please""".split())


def _toks(s: str) -> set:
    import re as _r
    return {t for t in _r.findall(r"[a-z0-9]+", str(s or "").lower()) if len(t) > 1 and t not in _FIND_STOP}


def _ntext(s: str) -> str:
    import re as _r
    return " ".join(_r.findall(r"[a-z0-9]+", str(s or "").lower()))


def same_job(hits: list) -> bool:
    """Several rows that are ONE posting (the same title + company in two searches) are one job to him."""
    return bool(hits) and len({(_ntext(h.get("title")), _ntext(h.get("company"))) for h in hits}) == 1


def find_items(owner: str, text: str, limit: int = 6) -> list:
    """WHICH OF HIS JOBS does a sentence mean? (one home: the web chat, Telegram and any future channel).
    Token overlap with the title + company of HIS OWN items, company tokens weighted double; an exact item
    id ('#it-...') wins outright. Returns the best-scoring ties (several = ask him which), [] = no match."""
    import re as _r
    owner = str(owner or "").strip().lower()
    want = _toks(text)
    m = _r.search(r"#?(it-[0-9a-f]{6,})", str(text or ""))
    with _lock, _con() as c:
        if m:
            r = c.execute("SELECT id, title, company, state FROM items WHERE id=? AND owner=?", (m.group(1), owner)).fetchone()
            return [dict(r)] if r else []
        if not want:
            return []
        rows = c.execute("SELECT id, title, company, state, updated FROM items WHERE owner=? ORDER BY updated DESC LIMIT 2000",
                         (owner,)).fetchall()
    # AN EXACT 'title - company' DECIDES (2026-12-14: "reject CRM Implementation Project Manager - Del Oro
    # Consulting please" answered '6 of your jobs match'). The whole normalized title AND the whole company in his
    # sentence is one job; token overlap is only the fallback when nothing matches exactly.
    nt = " %s " % _ntext(text)
    exact = [r for r in rows if _ntext(r["title"]) and _ntext(r["company"])
             and " %s " % _ntext(r["title"]) in nt and " %s " % _ntext(r["company"]) in nt]
    if exact:
        live = [r for r in exact if r["state"] not in ("applied",)] or exact
        return [dict(id=r["id"], title=r["title"], company=r["company"], state=r["state"]) for r in live][:limit]
    scored = []
    for r in rows:
        tt, ct = _toks(r["title"]), _toks(r["company"])
        s = len(want & tt) + 2 * len(want & ct)
        if s >= 2:
            scored.append((s, r))
    if not scored:
        return []
    # a job that can still be skipped outranks one already sent or already rejected ('skip project manager'
    # must not list the two he skipped a minute ago); only when nothing actionable matches are those shown
    live = [(s, r) for s, r in scored if r["state"] not in ("applied", "rejected")]
    scored = live or scored
    top = max(s for s, _ in scored)
    best = [dict(id=r["id"], title=r["title"], company=r["company"], state=r["state"]) for s, r in scored if s == top]
    return best[:limit]


SKIPPABLE = ("queued", "qualified", "hold", "needs_human", "failed", "rejected")


def skip_item(owner: str, item_id: str, via: str = "chat") -> dict:
    """HIS 'skip / don't apply to this one' from ANY channel. Never applied afterwards, never re-scored
    (why starts 'Skipped by you', which retryable() and rescore() leave alone). A job the engine is on right
    now is killed at its next report (request_skip); a hand-off wait ends. An APPLIED job is refused - it is sent.
    -> {ok, state_before, why}. The caller says it happened ONLY when ok is True."""
    owner = str(owner or "").strip().lower()
    now = int(time.time())
    with _lock, _con() as c:
        r = c.execute("SELECT * FROM items WHERE id=? AND owner=?", (str(item_id), owner)).fetchone()
        if not r:
            return {"ok": False, "state_before": "", "why": "no such job on this account"}
        st = r["state"]
        if st == "applied":
            return {"ok": False, "state_before": st, "why": "it was already sent to the employer - nothing to skip"}
        if st == "rejected" and str(r["why"] or "").startswith("Skipped by you"):
            return {"ok": True, "state_before": st, "why": "it was already skipped"}
        if st == "working":
            c.execute("INSERT OR REPLACE INTO skips VALUES (?,?)", (item_id, time.time()))
            if r["handoff"]:
                c.execute("INSERT OR REPLACE INTO handoffs VALUES (?,?,?)", (item_id, "gave_up", time.time()))
            _event(c, item_id, r["campaign"], "skip requested by him (%s) - the engine stops at its next step" % via)
            return {"ok": True, "state_before": st, "why": "the engine on it stops within 20 s and it is not applied"}
        if st not in SKIPPABLE:
            return {"ok": False, "state_before": st, "why": "it is %s - it cannot be skipped from here" % st}
        c.execute("UPDATE items SET state='rejected', why=?, handoff=0, lease_until=0, worker='', updated=? WHERE id=?",
                  ("Skipped by you (%s)" % via, now, item_id))
        c.execute("DELETE FROM handoffs WHERE item=?", (item_id,))
        _event(c, item_id, r["campaign"], "skipped by him (%s) - it will not be applied to" % via)
    _log(evt="autopilot_skip", item=item_id, via=via, before=st)
    return {"ok": True, "state_before": st, "why": "it will not be applied to"}


# ============================================================== REJECT = RECLASSIFY, WITH HIS REASON
# 2026-12-14, his words: "I choose reject and its skipping jobs - I need to reclassify them as rejected, in this
# case because of French ... ask me the reason and I can write: French jobs". SKIP = 'not now'. REJECT = HIS
# verdict: state rejected, the qualify verdict rewritten as his (the models' votes kept for history), never
# re-scored or re-queued, and a reason that is a RULE ('French jobs') is stored as one and offered on the rest.
REJECTED_BY_YOU = "Rejected by you"
NO_REASON_RX = re.compile(r"^\s*(no|none|no reason|nothing|skip( it| reason)?|-|n/?a|just reject( it)?)\s*[.!]*\s*$", re.I)
_REASON_LEAD_RX = re.compile(r"\b(because|since|reason\s*[:=-]?|as (it|its|it's|they|the job) (is|are|requires?|needs?))\s+(.+)$", re.I)
_REASON_FILLER = _FIND_STOP | set("""it's its thanks thank pls plz now""".split())
# what a posting TITLE looks like when the job is in / requires a language (backend copy of the shapes
# agent/flows/standing.py uses - the web image does not carry the agent; tests assert both agree on his titles)
LANG_TITLE_RX = {
    "french": re.compile(r"(?i)\b(f/h|h/f|chef de projet|confirm(é|e)e?|fran(ç|c)ais(e)?|french|charg(é|e) de|responsable de)\b"),
    "german": re.compile(r"(?i)\b(m/w/d|w/m/d|deutsch|german|projektleiter(in)?)\b"),
    "spanish": re.compile(r"(?i)\b(jefe/a|jefe de proyecto|espa(ñ|n)ol|spanish|remoto)\b"),
    "italian": re.compile(r"(?i)\b(capo progetto|italiano|italian)\b"),
    "dutch": re.compile(r"(?i)\b(projectleider|nederlands|dutch)\b"),
}


def reason_languages(reason: str) -> list:
    """The languages a reason NAMES ('French jobs', 'it is in French', 'no French') - the rule-shaped reasons."""
    try:
        from .profiles import LANG_WORDS
    except Exception:
        LANG_WORDS = list(LANG_TITLE_RX)
    t = str(reason or "").lower().replace("français", "french").replace("francais", "french")
    return [l for l in LANG_WORDS if l != "english" and re.search(r"\b%s\b" % l, t)]


def split_reason(text: str, hit: dict | None = None, exact: bool = False):
    """His reason given INLINE, or None. 'reject X because French' / 'reject X - French jobs' (after an EXACT
    title - company, the leftover words are the reason) / a language named anywhere. 'please' is not a reason."""
    t = str(text or "").strip()
    m = _REASON_LEAD_RX.search(t)
    if m:
        r = m.group(4).strip(" .!-")
        return "" if NO_REASON_RX.match(r) else r[:160]
    if hit and exact:
        left = " %s " % _ntext(t)
        for part in (hit.get("title"), hit.get("company")):
            left = left.replace(" %s " % _ntext(part), "  ")
        words = [w for w in left.split() if w not in _REASON_FILLER and not w.startswith("it-")]
        if words:
            return " ".join(words)[:160]
    langs = reason_languages(t)
    if langs:
        return "%s jobs" % langs[0].capitalize()
    return None


def reject_item(owner: str, item_id: str, reason: str = "", via: str = "chat", after_applied: bool = False) -> dict:
    """HIS 'reject' from ANY channel -> {ok, state_before, why}. An APPLIED job is refused (it is sent) - unless
    `after_applied`: his 'I rejected it' button / the Pipeline's Rejected column (2026-12-17, his words: "when I move
    the card to Rejected in Pipeline it also needs to move the job to rejected in the job scout"), where the
    application went out and the answer was no."""
    owner = str(owner or "").strip().lower()
    reason = re.sub(r"\s+", " ", str(reason or "")).strip()[:160]
    now = int(time.time())
    why = "%s: %s" % (REJECTED_BY_YOU, reason) if reason else REJECTED_BY_YOU
    with _lock, _con() as c:
        r = c.execute("SELECT * FROM items WHERE id=? AND owner=?", (str(item_id), owner)).fetchone()
        if not r:
            return {"ok": False, "state_before": "", "why": "no such job on this account"}
        st = r["state"]
        if st == "applied" and not after_applied:
            return {"ok": False, "state_before": st, "why": "it was already sent to the employer - it cannot be rejected now"}
        if st == "rejected" and after_applied:
            pass                                # re-rejecting records HIS reason over a model's / an older one
        elif st not in SKIPPABLE + ("working",) + (("applied",) if after_applied else ()):
            return {"ok": False, "state_before": st, "why": "it is %s - it cannot be rejected from here" % st}
        try:
            sc = json.loads(r["score"] or "{}") or {}
        except (ValueError, TypeError):
            sc = {}
        if not isinstance(sc, dict):
            sc = {}
        if sc.get("by") != "him":
            sc["models_verdict"] = {"verdict": sc.get("verdict", ""), "why": sc.get("why", "")}
        sc.update(verdict="rejected", why=reason or REJECTED_BY_YOU, by="him",
                  rejected={"reason": reason, "via": via, "ts": now})
        if st == "working":                     # the engine on it stops at its next report (no longer the holder)
            c.execute("INSERT OR REPLACE INTO skips VALUES (?,?)", (item_id, time.time()))
            if r["handoff"]:
                c.execute("INSERT OR REPLACE INTO handoffs VALUES (?,?,?)", (item_id, "gave_up", time.time()))
        c.execute("UPDATE items SET state='rejected', why=?, score=?, handoff=0, lease_until=0, worker='', updated=? "
                  "WHERE id=?", (why, json.dumps(sc), now, item_id))
        c.execute("DELETE FROM handoffs WHERE item=?", (item_id,))
        _event(c, item_id, r["campaign"], "REJECTED by him (%s)%s - never applied, never re-scored"
               % (via, (": " + reason) if reason else ""))
    _log(evt="autopilot_reject", item=item_id, via=via, before=st, reason=reason[:80])
    _learn(owner, dict(r), reason, via)         # 'the employer rejected me' is filtered there: not a fit lesson
    return {"ok": True, "state_before": st, "why": why}


def _learn(owner: str, item: dict, reason: str, via: str) -> None:
    """Every rejection with his reason teaches the qualifier (lessons.py). Never raises."""
    try:
        jd = ""
        if item.get("job_id"):
            from . import tracker as _tr
            jd = (_tr.get(item["job_id"]) or {}).get("jd_text") or ""
        from . import lessons as _les
        _les.record(owner, item.get("title", ""), item.get("company", ""), reason, jd=jd, via=via)
    except Exception as e:
        _log(evt="lesson_error", err="%s: %s" % (type(e).__name__, str(e)[:120]))


def reject_by_him(owner: str, item_id: str, reason: str, via: str = "button on the job screen") -> dict:
    """His 'I rejected it' button: the job is rejected WITH his reason, and its Pipeline card (if it has one) moves to
    Rejected with the same reason - one decision, both screens."""
    out = reject_item(owner, item_id, reason=reason, via=via, after_applied=True)
    if out.get("ok"):
        with _lock, _con() as c:
            r = c.execute("SELECT job_id FROM items WHERE id=?", (str(item_id),)).fetchone()
        jid = (r["job_id"] if r else "") or ""
        try:
            from . import tracker as _tr
            for k in [x for x in (jid, "autopilot-" + str(item_id)) if x]:
                if _tr.get(k):
                    _tr.set_stage(k, "rejected", note="rejected by you: %s" % (reason or "no reason given"))
                    out["pipeline"] = k
        except Exception as e:
            _log(evt="autopilot_tracker_error", item=item_id, err="%s: %s" % (type(e).__name__, str(e)[:160]))
    return out


def vetoed_by_language(owner: str, lang: str, exclude=()) -> list:
    """His OTHER not-yet-sent jobs whose title shows the language - offered for rejection, never auto-rejected."""
    rx = LANG_TITLE_RX.get(str(lang).lower()) or re.compile(r"(?i)\b%s\b" % re.escape(str(lang)))
    with _lock, _con() as c:
        rows = c.execute("SELECT id, title, company, state, why FROM items WHERE owner=? AND state IN "
                         "('queued','qualified','hold','needs_human','failed','working')", (str(owner).lower(),)).fetchall()
    out, seen = [], {}
    for r in rows:
        if r["id"] in exclude or not rx.search("%s %s" % (r["title"] or "", r["company"] or "")):
            continue
        k = (_ntext(r["title"]), _ntext(r["company"]))
        if k in seen:                       # the same posting twice: listed ONCE, but every row is rejected on yes
            seen[k]["ids"].append(r["id"])
            continue
        seen[k] = dict(id=r["id"], ids=[r["id"]], title=r["title"], company=r["company"], state=r["state"])
        out.append(seen[k])
    return out[:40]


def reject_by_text(owner: str, text: str = "", reason=None, ids=None, via: str = "chat") -> dict:
    """THE ONE IMPLEMENTATION (web chat + Telegram). -> {matched, rejected:[ids], needs_reason, reason,
    rule_saved:[langs], vetoable:[...], why}. Nothing is rejected without a reason decided (his words or
    'no reason'); a reason naming a language he will not work in is stored as a standing rule, and his other
    jobs that the rule vetoes are OFFERED (vetoable), never rejected here."""
    owner = str(owner or "").strip().lower()
    out = {"matched": [], "rejected": [], "needs_reason": False, "reason": None, "rule_saved": [], "vetoable": [], "why": ""}
    if ids:
        with _lock, _con() as c:
            rows = [c.execute("SELECT id, title, company, state FROM items WHERE id=? AND owner=?", (str(i), owner)).fetchone()
                    for i in list(ids)[:60]]
        hits, exact = [dict(r) for r in rows if r], True
    else:
        hits = find_items(owner, text)
        nt = " %s " % _ntext(text)
        exact = bool(hits) and all(" %s " % _ntext(h["title"]) in nt and " %s " % _ntext(h["company"]) in nt for h in hits)
    out["matched"] = hits
    if not hits:
        out["why"] = "no job of yours matches those words"
        return out
    if len(hits) > 1 and not same_job(hits) and not ids:
        out["why"] = "%d jobs match - say which one" % len(hits)
        out["reason"] = split_reason(text)
        return out
    if reason is None:
        reason = split_reason(text, hits[0], exact) if text else None
    if reason is None:
        out["needs_reason"] = True
        out["why"] = "why reject it?"
        return out
    reason = "" if NO_REASON_RX.match(str(reason)) else str(reason).strip()
    out["reason"] = reason
    whys = []
    for h in hits:
        r = reject_item(owner, h["id"], reason, via)
        if r["ok"]:
            out["rejected"].append(h["id"])
        else:
            whys.append(r["why"])
    out["why"] = whys[0] if whys and not out["rejected"] else (whys[0] if whys else "")
    if out["rejected"]:
        langs = reason_languages(reason)
        if langs:
            try:
                from . import profiles as _P
                for l in langs:
                    if _P.add_rule(owner, "reject_language:" + l, "rejected %s - %s: %s" % (hits[0]["title"], hits[0]["company"], reason)):
                        out["rule_saved"].append(l)
            except Exception as e:
                print("[autopilot] rule not saved: %s" % type(e).__name__, flush=True)
            for l in out["rule_saved"]:
                out["vetoable"] += [v for v in vetoed_by_language(owner, l, exclude=set(out["rejected"]))
                                    if v["id"] not in {x["id"] for x in out["vetoable"]}]
    return out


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
    "telegram": "Telegram: the whole conversation (what the bot sent you, what you replied), plus the bridge lines",
    "tailscale": "Tailscale home bridge: every check - can the worker reach it, does traffic come back, through which address, and the repair",
    "all": "Everything (docker compose logs of all four containers, interleaved)",
    "answers": "Learned answers: everything you answered on Telegram (and every answer a site accepted), used on every form after candidate.md",
    "answers_json": "Learned answers as JSON (read by python ship.py to keep candidate.md up to date)",
    "improve": "Self-improvement: every save -> learn -> continue cycle, what was missing, which tool or model filled it, what was learned",
    "improve_jobs": "Improvement per job: how many cycles each job took, runs, fields filled per tool, answers learned, result",
    "cost": "Run cost: what the last run cost - models by phase, the twin's hours, per job and per application",
    "alt_email": "Alt email sent: every application that went to the company by email because its form could not be sent - to whom, when, came back or not, and why others got none",
    "whyno": "What it learned: the daily study of the jobs you rejected - why, which new rules, what it took off your waiting list",
    "failures": "Failed forms: every job that was not sent - why, the recording of its form (questions, options, filled or empty; no answers) and the engine's last lines",
    "candidate": "candidate.md - the profile Electronic answers every form from, exactly as the twin uses it now",
}
LOG_KINDS["people"] = "Search for people: who gets email2VP, email2Head, email2HR and email2Manager - every search, model, retry, proof and refusal, per job"
COMPUTED_LOGS = ("llm", "models", "cost", "alt_email", "whyno", "people")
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


def llm_usage_text(hours: int = 48, users=None) -> str:
    """Every model call the autopilot made (his account and the twin's proxy identity), newest last.
    `users` = only these identities (the admin's per-user view: a slot's calls are charged to its leaseholder)."""
    try:
        from . import llm_meter as _m
        ids = sorted({str(u).strip().lower() for u in users if str(u).strip()}) if users is not None \
            else sorted(getattr(_m, "AUTOPILOT_IDENTITIES", set()) or set())
        con = _m._connect()                       # the meter's own connection: schema guaranteed
        try:
            q = ("SELECT ts, caller, model, tin, tout, usd, charged, estimated, ms, status, user, cached FROM calls "
                 "WHERE ts >= ? AND user IN (%s) ORDER BY ts" % ",".join("?" * len(ids))) if ids else None
            rows = con.execute(q, [time.time() - hours * 3600] + ids).fetchall() if q else []
        finally:
            con.close()
    except Exception as e:
        return "LLM usage could not be read: %s: %s\n" % (type(e).__name__, str(e)[:200])
    out = ["# LLM calls by the autopilot (identities: %s), last %dh" % (", ".join(ids) or "none", hours),
           "# time(UTC)            model                         caller                    in    out   usd       ms     status  user"]
    tot, by = 0.0, {}
    for ts, caller, model, tin, tout, usd, charged, est, ms, st, user, cached in rows:
        tot += float(charged or 0)
        b = by.setdefault(str(model), [0, 0, 0, 0.0])
        b[0], b[1], b[2], b[3] = b[0] + 1, b[1] + int(tin or 0), b[2] + int(cached or 0), b[3] + float(charged or 0)
        out.append("%s  %-28s  %-24s %5d %5d  %.5f%s %6d  %-6s  %s" % (
            time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ts)), str(model)[:28], str(caller)[:24],
            int(tin or 0), int(tout or 0), float(charged or 0), "~" if est else " ", int(ms or 0), str(st)[:6], user))
    # WHERE THE MONEY GOES (28 Dec 2026): the share read from the cache costs a fraction, a low one means a prompt whose beginning changes
    out += ["# %-28s %5d call(s)  $%.4f  %3.0f%% of the input from the cache" % (m[:28], n, usd_, 100.0 * tc / ti if ti else 0) for m, (n, ti, tc, usd_) in sorted(by.items(), key=lambda x: -x[1][3])]
    out.append("# %d call(s), $%.4f charged (~ = tokens estimated)" % (len(rows), tot))
    return "\n".join(out) + "\n"


# WHAT A RUN COST (2026-12-12, his words: "I need to see after each run ... how much all of this
# effort costed us"). Two sources, both MEASURED or labelled: the model calls from the meter (the
# same rows as the LLM log, so the two can never disagree), and the twin's running time at its
# monthly price (AUTOPILOT_TWIN_USD_MONTH - a LIST price, said so out loud). Each model call is
# attributed to the graph node that was running when it was made (graph.log, one worker = one node
# at a time); a call outside every node is shown as such, never guessed into one.
TWIN_USD_MONTH = float(os.getenv("AUTOPILOT_TWIN_USD_MONTH", "24"))
_GRAPH_LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\s+(\w+)\s+(ENTER|LEFT|RAISED)\s+(\S+)(?:.*\((\d+)ms\))?")


def graph_intervals(text: str) -> list:
    """PURE. graph.log -> [(start_ts, end_ts, node, item)] (UTC). An ENTER with no LEFT is open-ended."""
    import calendar
    out, open_ = [], {}
    for line in str(text or "").splitlines():
        m = _GRAPH_LINE.match(line)
        if not m:
            continue
        ts = calendar.timegm(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"))
        key = (m.group(2), m.group(4))
        if m.group(3) == "ENTER":
            open_[key] = ts
        elif key in open_:
            out.append((open_.pop(key), ts + 1, m.group(2), m.group(4)))
    return sorted(out)


def cost_report(camp: dict, counts: dict, tailored: int, rows: list, graph_text: str, t0: float, t1: float,
                usd_month: float = TWIN_USD_MONTH) -> str:
    """PURE. One readable page: what the run did, what it cost, per job and per application."""
    iv = [x for x in graph_intervals(graph_text) if x[1] >= t0 and x[0] <= t1]
    phase_usd, phase_n, model_usd, model_n, phase_s = {}, {}, {}, {}, {}
    for a, b, node, item in iv:
        phase_s[node] = phase_s.get(node, 0) + max(0, min(b, t1) - max(a, t0))
    total = 0.0
    for ts, caller, model, tin, tout, usd, charged, est, ms, st, user in rows:
        if not (t0 <= ts <= t1 + 60):
            continue
        c = float(charged or 0)
        total += c
        node = next((n for a, b, n, i in iv if a <= ts <= b), "outside any job step")
        phase_usd[node] = phase_usd.get(node, 0.0) + c
        phase_n[node] = phase_n.get(node, 0) + 1
        model_usd[str(model)] = model_usd.get(str(model), 0.0) + c
        model_n[str(model)] = model_n.get(str(model), 0) + 1
    hours = max(0.0, (t1 - t0) / 3600.0)
    twin = hours * usd_month / 730.0
    grand = total + twin
    n = sum(int(v or 0) for v in counts.values())
    applied = int(counts.get("applied") or 0)
    gmt = lambda t: time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(t))  # noqa: E731
    per = lambda k: ("$%.4f" % (grand / k)) if k else "n/a (none)"  # noqa: E731
    out = ["RUN COST - %s  (%s)" % (str(camp.get("query") or "search"), camp.get("state") or "?"),
           "window      %s -> %s  (%.1f h)" % (gmt(t0), gmt(t1), hours),
           "jobs        %d processed: applied %d, needs you %d, on hold %d, rejected %d, failed %d; tailored %d" % (
               n, applied, int(counts.get("needs_human") or 0), int(counts.get("hold") or 0),
               int(counts.get("rejected") or 0), int(counts.get("failed") or 0), tailored),
           "",
           "TOTAL       $%.4f   = models $%.4f + twin droplet $%.4f" % (grand, total, twin),
           "per job     %s     per tailored job %s     per application %s" % (per(n), per(tailored), per(applied)),
           "",
           "MODELS BY PHASE (each call attributed to the job step running at that moment)"]
    for k in sorted(phase_usd, key=lambda k: -phase_usd[k]):
        out.append("  %-22s %5d call(s)   $%.4f" % (k, phase_n[k], phase_usd[k]))
    if not phase_usd:
        out.append("  (no model calls recorded in this window)")
    out.append("")
    out.append("MODELS")
    for k in sorted(model_usd, key=lambda k: -model_usd[k]):
        out.append("  %-30s %5d call(s)   $%.4f" % (k, model_n[k], model_usd[k]))
    out.append("")
    out.append("TIME BY PHASE (wall clock inside each job step)")
    for k in sorted(phase_s, key=lambda k: -phase_s[k]):
        out.append("  %-22s %7.1f min" % (k, phase_s[k] / 60.0))
    if not phase_s:
        out.append("  (graph.log has not arrived from the twin for this window - time per phase NOT MEASURED)")
    out.append("")
    out.append("NOTES  the twin droplet is priced at $%.2f/month (AUTOPILOT_TWIN_USD_MONTH, a LIST price, not a bill);"
               % usd_month)
    out.append("       model prices are the meter's per-direction rates (llm_meter); '~' calls are token estimates.")
    return "\n".join(out) + "\n"


def run_cost_text() -> str:
    """The most recent campaign's cost. Never raises: a source it cannot read is SAID, not zeroed."""
    try:
        with _con() as c:
            cp = c.execute("SELECT * FROM campaigns ORDER BY created DESC LIMIT 1").fetchone()
            if not cp:
                return "no autopilot run yet\n"
            counts = {st: n for st, n in c.execute("SELECT state, COUNT(*) FROM items WHERE campaign=? GROUP BY state", (cp["id"],))}
            tailored = c.execute("SELECT COUNT(*) FROM items WHERE campaign=? AND COALESCE(job_id,'')<>''", (cp["id"],)).fetchone()[0]
            last = c.execute("SELECT MAX(ts) FROM events WHERE campaign=?", (cp["id"],)).fetchone()[0]
            camp = dict(cp)
    except Exception as e:
        return "the autopilot store could not be read: %s: %s\n" % (type(e).__name__, str(e)[:200])
    t0 = float(camp.get("created") or 0)
    t1 = time.time() if camp.get("state") == "active" else float(last or time.time())
    try:
        _ids, rows = _meter_rows(max(1, int((time.time() - t0) / 3600) + 2))
        meter_note = ""
    except Exception as e:
        rows, meter_note = [], "THE METER COULD NOT BE READ (%s) - model cost NOT MEASURED\n" % type(e).__name__
    try:
        with open(os.path.join(logs_dir(), "graph.log"), encoding="utf-8", errors="replace") as fh:
            graph_text = fh.read()
    except OSError:
        graph_text = ""
    return meter_note + cost_report(camp, counts, tailored, rows, graph_text, t0, t1)


# ------------------------------------------------------------------ EVERY USER'S LOGS (2026-12-15)
# His words: "logs exactly like we have on my page all the logs but for every user". A slot's files live on the
# twin only while the lease lasts (the wipe deletes them); the host agent uploads their tails here, keyed by the
# LEASEHOLDER, so the administrator reads them per user - also after the slot went to somebody else.
SLOT_LOG_KINDS = ("worker", "engine", "graph", "events", "chromium", "all", "answers", "improve", "improve_jobs")
USER_COMPUTED = ("llm", "candidate")
USER_LOG_KINDS = SLOT_LOG_KINDS + USER_COMPUTED


def _owner_key(owner: str) -> str:
    import hashlib as _h
    return _h.sha256(str(owner or "").strip().lower().encode()).hexdigest()[:20]


def user_logs_dir(owner: str) -> str:
    d = os.path.join(logs_dir(), "users", _owner_key(owner))
    os.makedirs(d, exist_ok=True)
    return d


def save_user_log(owner: str, kind: str, data: bytes) -> dict:
    owner = str(owner or "").strip().lower()
    if not owner or kind not in SLOT_LOG_KINDS:
        return {"ok": False, "why": "unknown owner or log kind"}
    data = bytes(data or b"")[-LOG_MAX:]
    path = os.path.join(user_logs_dir(owner), kind + ".log")
    with open(path + ".part", "wb") as fh:
        fh.write(data)
    os.replace(path + ".part", path)
    return {"ok": True, "bytes": len(data)}


def read_user_log(owner: str, kind: str, tail: int = 0) -> bytes:
    """One user's log. HIS account = the main stack's logs (read_log); anyone else = what their slot uploaded."""
    owner = str(owner or "").strip().lower()
    if is_main(owner):
        return read_log(kind, tail) if kind in LOG_KINDS else b""
    if kind == "whyno" and full(owner):
        from . import whyno as _w
        data = _w.log_text(owner).encode("utf-8")
    elif kind == "alt_email" and full(owner):
        from . import mailapply as _ma
        data = _ma.log_text(owner=owner).encode("utf-8")
    elif kind == "llm":
        data = llm_usage_text(users=[owner]).encode("utf-8")
    elif kind == "candidate":
        try:
            from . import profiles as _prof
            data = _prof.render_candidate_md(owner, owner).encode("utf-8")
        except Exception as e:
            data = ("candidate.md could not be rendered: %s\n" % type(e).__name__).encode()
    elif kind in SLOT_LOG_KINDS:
        try:
            with open(os.path.join(user_logs_dir(owner), kind + ".log"), "rb") as fh:
                data = fh.read()
        except OSError:
            data = ("(no %s log from this user's browser slot yet - it is uploaded every minute while they hold one)\n"
                    % kind).encode()
    else:
        return b""
    if tail and len(data) > tail:
        data = data[-tail:]
        nl = data.find(b"\n")
        data = data[nl + 1:] if 0 <= nl < 4096 else data
    return data


def user_kinds(owner: str) -> list:
    """The logs this account may read: the main account all, a member also its own mails, anybody else what the slot wrote."""
    return list(LOG_KINDS) if is_main(owner) else list(USER_LOG_KINDS) + (["alt_email", "whyno"] if full(owner) else [])


def user_log_index(owner: str) -> list:
    """[{kind, label, bytes, ts}] - what the admin page offers for this user (bytes None = computed on read)."""
    owner = str(owner or "").strip().lower()
    out = []
    kinds = user_kinds(owner)
    for k in kinds:
        size, ts = None, None
        if k not in COMPUTED_LOGS and k not in USER_COMPUTED:
            p = os.path.join(logs_dir(), k + ".log") if is_main(owner) else os.path.join(user_logs_dir(owner), k + ".log")
            try:
                st = os.stat(p)
                size, ts = st.st_size, int(st.st_mtime)
            except OSError:
                size, ts = 0, None
        out.append({"kind": k, "label": LOG_KINDS.get(k, k), "bytes": size, "ts": ts})
    return out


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
    if kind == "cost":
        return run_cost_text().encode("utf-8")
    if kind == "whyno":
        from . import countryfix as _cf
        _head = _cf.log_text(sorted(USERS)[0]) if USERS else ""
        from . import whyno as _w
        return (_head + _w.log_text()).encode("utf-8")
    if kind == "people":
        from . import people_search as _ps
        return _ps.log_text().encode("utf-8")
    if kind == "alt_email":
        from . import mailapply as _ma
        return _ma.log_text().encode("utf-8")
    if kind not in LOG_KINDS:
        return b""
    try:
        with open(os.path.join(logs_dir(), kind + ".log"), "rb") as fh:
            return fh.read()
    except OSError:
        return ("(no %s log has arrived from the twin yet - the worker uploads it every minute)\n" % kind).encode()
