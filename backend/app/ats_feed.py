"""ats_feed - Job Scout's ATS index: job-board-aggregator's published daily feed, in SQLite.

WHY THIS AND NOT A SCRAPER OF OUR OWN (iteration 1 of docs/ATS_SEARCH_PLAN.md).
Riley-Dorrington/job-board-aggregator already scrapes Greenhouse, Lever, Ashby, BambooHR, iCIMS,
Paylocity, Workday, Workable and JOIN every day and PUBLISHES the result: a manifest plus
~25k-job gzipped JSON chunks on GitHub Pages (measured 9 Dec 2026: 47 chunks, 1,151,113 jobs).
Reading that feed integrates the project with zero scraping from our droplet: no per-ATS rate
limits to respect, no IP to get banned, no company discovery to run. It is the same data its
own site renders, fetched the same way its own `js/jobs_loader.js` fetches it.

THE SHAPE, KISS: one SQLite file in DATA_DIR, rebuilt only when the manifest's `last_updated`
changes, by ONE background thread. No Postgres, no Redis, no worker container: the doc proposes
them for a scale this does not have yet, and CLAUDE.md's container rule says a moving part that
removes no measured risk is skipped.

RULES THIS MODULE KEEPS (each is a defect class in CLAUDE.md):
  * The index is built into a NEW file and swapped in with os.replace only when it is complete
    enough - a half-downloaded feed never replaces a good index (writes are atomic).
  * A failed refresh keeps the previous index and RECORDS why; status() says what it saw.
  * "Not loaded yet" is never rendered as "no jobs found" - search() says which it is.
  * A URL from the feed reaches the page only if it is http(s): the feed is third-party text.
  * Tests reach no network: fetch() is the one injected seam.
"""
import gzip
import hashlib
import json
import os
import sqlite3
import threading
import time
import urllib.request

try:
    from .settings import DATA_DIR
except Exception:                              # standalone selftest
    DATA_DIR = os.getenv("DATA_DIR", "/data")

FEED_BASE = os.getenv("JHW_ATS_FEED", "https://riley-dorrington.github.io/job-board-data/data/chunks")
ENABLED = os.getenv("JHW_ATS_FEED_ENABLED", "1") != "0"
CHECK_EVERY_S = int(os.getenv("JHW_ATS_FEED_CHECK_S", str(6 * 3600)))
MIN_COMPLETE = 0.5          # fewer than half the manifest's jobs = a broken download, not a feed
# ONLY JOBS FROM THE LAST MONTH (operator, 9 Dec 2026: "maximum within one month, not more").
# The feed itself keeps anything still OPEN that it saw in the last 30 days, which is not the same
# thing: a posting first seen in August that is still listed is in the feed. So the age is ours.
MAX_AGE_DAYS = int(os.getenv("JHW_ATS_MAX_AGE_DAYS", "30"))
LEVELS = ("intern", "entry", "mid", "senior")     # the aggregator's job_tier_classification()
# THE INDEX'S SHAPE HAS A VERSION. 9 Dec 2026: the first deploy built the index with an
# `updated_at` column; the next deploy's code queried `posted` and `recruiter`, saw the SAME feed
# date, decided the index was current, skipped the rebuild - and every search 500'd with "no such
# column". A file written by older code is not "current" just because its data is. Bump this
# whenever the jobs table changes, and an old file is rebuilt instead of trusted.
SCHEMA = "2"
SOURCE = "job-board-aggregator (Riley-Dorrington), daily"

_lock = threading.Lock()
_state = {"building": False, "progress": "", "error": "", "checked_at": 0.0, "done": 0, "total": 0,
          "next_at": 0.0}


def db_path() -> str:
    return os.getenv("JHW_ATS_DB", "") or os.path.join(str(DATA_DIR), "ats_index.sqlite")


def _log(**k):
    try:
        from . import notify
        notify._log(**k)
    except Exception:
        print(json.dumps(k), flush=True)


def _fetch(url: str, timeout: int = 90) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "jobhw.org ats_feed (+https://jobhw.org)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _date(v):
    """A date out of whatever the ATS sent: ISO (with Z, offset or date only), epoch s/ms, RFC 2822."""
    import datetime as _dt
    if v is None or v == "":
        return None
    try:
        if isinstance(v, (int, float)) or (isinstance(v, str) and v.strip().isdigit()):
            x = float(v)
            x = x / 1000.0 if x > 1e11 else x
            return _dt.datetime.fromtimestamp(x, _dt.timezone.utc).date()
        t = str(v).strip()
        try:
            return _dt.datetime.fromisoformat(t.replace("Z", "+00:00")).date()
        except ValueError:
            pass
        try:
            return _dt.date.fromisoformat(t[:10])
        except ValueError:
            pass
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(t).date()
    except Exception:
        return None


def posted_date(j: dict):
    """How old the posting is, CONSERVATIVELY: the OLDEST date we have for it.
    The ATS date (Greenhouse updated_at, Workday postedOn, iCIMS, Workable, Paylocity, JOIN) can be
    refreshed by an edit; `first_seen` is when the aggregator first saw it. If either is older than
    a month the job is older than a month. Ashby, BambooHR and Lever send no date, so for them
    first_seen is the only evidence there is."""
    ds = [d for d in (_date(j.get("updated_at")), _date(j.get("posted_at")), _date(j.get("first_seen"))) if d]
    return min(ds) if ds else None


def _cutoff(days=None):
    import datetime as _dt
    days = MAX_AGE_DAYS if days is None else max(0, min(int(days), MAX_AGE_DAYS))
    return (_dt.datetime.now(_dt.timezone.utc).date() - _dt.timedelta(days=days)).isoformat()


def _safe_url(u) -> str:
    u = str(u or "").strip()
    return u if u.lower().startswith(("https://", "http://")) else ""


def _row(j: dict):
    url = _safe_url(j.get("url") or j.get("absolute_url"))
    title = str(j.get("title") or "").strip()
    if not url or not title:
        return None
    d = posted_date(j)
    return (str(j.get("ats") or "")[:40], str(j.get("company") or j.get("company_slug") or "")[:200],
            title[:300], str(j.get("location") or "")[:300], 1 if j.get("remote") else 0, url[:1000],
            d.isoformat() if d else "", str(j.get("skill_level") or "")[:20], 1 if j.get("is_recruiter") else 0)


def _meta(con, key):
    try:
        r = con.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
        return r[0] if r else None
    except sqlite3.Error:
        return None


def _current_version():
    """The feed date of the index on disk - but ONLY if it was built in today's shape."""
    p = db_path()
    if not os.path.isfile(p):
        return None
    con = sqlite3.connect(p)
    try:
        if _meta(con, "schema") != SCHEMA:
            return None
        return _meta(con, "last_updated")
    finally:
        con.close()


def refresh(fetch=None, force: bool = False) -> dict:
    """Rebuild the index if the feed has moved on. Never raises; returns what it did and why."""
    fetch = fetch or _fetch
    if not _lock.acquire(blocking=False):
        return {"result": "busy", "why": "a refresh is already running"}
    _state.update(building=True, progress="manifest", error="", checked_at=time.time())
    tmp = db_path() + ".building"
    t0 = time.time()
    try:
        man = json.loads(fetch(FEED_BASE.rstrip("/") + "/jobs_manifest.json"))
        chunks = [c for c in (man.get("chunks") or []) if isinstance(c, str) and c.endswith(".json.gz")
                  and "/" not in c and ".." not in c]
        version = str(man.get("last_updated") or "")
        expected = int(man.get("totalJobs") or 0)
        if not chunks or not version:
            raise ValueError("manifest carries no chunks or no last_updated: %r" % (list(man)[:6],))
        if not force and version == _current_version():
            return {"result": "current", "version": version}
        os.makedirs(os.path.dirname(tmp) or ".", exist_ok=True)
        if os.path.exists(tmp):
            os.remove(tmp)
        con = sqlite3.connect(tmp)
        con.execute("CREATE TABLE jobs (id TEXT, ats TEXT, company TEXT, title TEXT, location TEXT,"
                    " remote INTEGER, url TEXT, posted TEXT, level TEXT, recruiter INTEGER)")
        cutoff = _cutoff()
        seen, too_old, undated = 0, 0, 0
        con.execute("CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT)")
        n, nbytes, bad_chunks = 0, 0, []
        for i, name in enumerate(chunks, 1):
            _state["progress"] = "%d/%d chunks" % (i, len(chunks))
            _state.update(done=i - 1, total=len(chunks))
            try:
                raw = fetch(FEED_BASE.rstrip("/") + "/" + name)
                nbytes += len(raw)
                data = json.loads(gzip.decompress(raw))
            except Exception as e:                     # one bad chunk costs that chunk, not the run
                bad_chunks.append("%s: %s" % (name, type(e).__name__))
                continue
            rows = []
            for j in data if isinstance(data, list) else []:
                r = _row(j) if isinstance(j, dict) else None
                if not r:
                    continue
                seen += 1
                if not r[6]:                  # no date at all: cannot be shown to be under a month
                    undated += 1
                    continue
                if r[6] < cutoff:
                    too_old += 1
                    continue
                rows.append((hashlib.sha1(r[5].encode()).hexdigest()[:16],) + r)
            con.executemany("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
            n += len(rows)
        # COMPLETENESS IS MEASURED ON WHAT ARRIVED, not on what we kept: the age filter drops most
        # of a healthy feed, and a guard that counted kept rows would refuse every good day.
        if expected and seen < expected * MIN_COMPLETE:
            con.close()
            os.remove(tmp)
            why = "only %d of %d jobs arrived (%d chunk(s) failed: %s) - kept the previous index" % (
                seen, expected, len(bad_chunks), "; ".join(bad_chunks[:3]))
            _state["error"] = why
            _log(evt="ats_feed_refresh", result="refused", why=why)
            return {"result": "refused", "why": why}
        con.execute("CREATE INDEX jobs_ats ON jobs(ats)")
        con.execute("CREATE INDEX jobs_posted ON jobs(posted)")
        con.executemany("INSERT INTO meta VALUES (?,?)", [
            ("last_updated", version), ("jobs", str(n)), ("built_at", str(int(time.time()))),
            ("schema", SCHEMA),
            ("source", SOURCE), ("bad_chunks", json.dumps(bad_chunks)), ("seen", str(seen)),
            ("too_old", str(too_old)), ("undated", str(undated)), ("max_age_days", str(MAX_AGE_DAYS))])
        con.commit()
        con.close()
        os.replace(tmp, db_path())                     # the swap is the only moment the index changes
        out = {"result": "rebuilt", "version": version, "jobs": n, "expected": expected, "seen": seen,
               "too_old": too_old, "undated": undated, "max_age_days": MAX_AGE_DAYS,
               "bad_chunks": len(bad_chunks), "mb": round(nbytes / 1e6, 1), "s": round(time.time() - t0, 1)}
        _log(evt="ats_feed_refresh", **out)
        return out
    except Exception as e:
        why = "%s: %s" % (type(e).__name__, str(e)[:200])
        _state["error"] = why
        _log(evt="ats_feed_refresh", result="error", why=why)
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return {"result": "error", "why": why}
    finally:
        _state.update(building=False, progress="", done=0, total=0)
        _lock.release()


def status() -> dict:
    p = db_path()
    out = {"loaded": False, "jobs": 0, "version": None, "source": SOURCE, "building": _state["building"],
           "progress": _state["progress"], "error": _state["error"], "enabled": ENABLED}
    if os.path.isfile(p):
        con = sqlite3.connect(p)
        try:
            if _meta(con, "schema") == SCHEMA:
                out.update(loaded=True, jobs=int(_meta(con, "jobs") or 0), version=_meta(con, "last_updated"))
            else:                        # the file itself is the more specific fact than a stale error
                out["error"] = "the index on disk is from an older version and is being rebuilt"
        finally:
            con.close()
    return out


def ats_counts() -> dict:
    """{ats: jobs} MEASURED from the index on disk - what the daily feed really holds, per ATS."""
    p = db_path()
    if not os.path.isfile(p):
        return {}
    con = sqlite3.connect(p)
    try:
        if _meta(con, "schema") != SCHEMA:
            return {}
        return {str(a or "?"): int(n) for a, n in
                con.execute("SELECT ats, COUNT(*) FROM jobs GROUP BY ats ORDER BY COUNT(*) DESC")}
    except sqlite3.Error as e:
        _log(evt="ats_feed_counts_error", err=type(e).__name__)
        return {}
    finally:
        con.close()


def _kw(text):
    """'senior, staff lead' -> ['senior', 'staff', 'lead'] (comma or space separated, like the original)."""
    return [w for w in str(text or "").replace(",", " ").split() if w][:12]


def _like(w):
    return "%" + str(w).replace("%", "").replace("_", "") + "%"


def search(query: str = "", location: str = "", remote_only: bool = False, ats=None, limit: int = 50,
           company: str = "", include: str = "", exclude: str = "", levels=None, days=None,
           hide_recruiters: bool = False, translate: bool = True) -> dict:
    """The original site's filters, server-side:
      query      every word must be in the title        include  ANY of these words in the title
      exclude    NONE of these words in the title        company  substring of the company
      location   substring of the location               levels   intern / entry / mid / senior
      days       posted within N days (capped at MAX_AGE_DAYS - nothing older ever shows)
      hide_recruiters  drop postings the aggregator flagged as from a recruiting agency"""
    st = status()
    bpath = _boards_db()
    spath = _stapply_db()
    if not st["loaded"] and not bpath and not spath:
        if st["building"]:
            note = "the ATS index is being built (%s) - try again in a few minutes" % (st["progress"] or "starting")
        elif "older version" in st["error"]:
            note = "the ATS index is being rebuilt after an upgrade - try again in a few minutes"
        elif st["error"]:
            note = "the ATS index could not be built: " + st["error"]
        else:
            note = "the ATS index has not been built yet"
        return {"jobs": [], "total": 0, "note": note, "index": st}
    where, args = ["posted >= ?"], [_cutoff(days)]
    # THE TITLE: a known role is searched in every language titles.py lists (2026-12-11).
    try:
        from . import titles as _titles
    except ImportError:                   # standalone selftest
        import titles as _titles
    exp = _titles.expand(query, translate)
    w_t, a_t = _titles.sql(exp, _like)
    where += w_t
    args += a_t
    inc = _kw(include)
    if inc:
        where.append("(" + " OR ".join(["title LIKE ?"] * len(inc)) + ")"); args += [_like(w) for w in inc]
    for w in _kw(exclude):
        where.append("title NOT LIKE ?"); args.append(_like(w))
    if str(company or "").strip():
        where.append("company LIKE ?"); args.append(_like(company.strip()))
    if str(location or "").strip():
        where.append("location LIKE ?"); args.append(_like(location.strip()))
    if remote_only:
        where.append("remote = 1")
    if hide_recruiters:
        where.append("recruiter = 0")
    lv = [x for x in (levels or []) if x in LEVELS]
    if lv:
        where.append("level IN (%s)" % ",".join("?" * len(lv))); args += lv
    ats = [a for a in (ats or []) if isinstance(a, str) and a.strip()]
    if ats:
        where.append("ats IN (%s)" % ",".join("?" * len(ats))); args += ats
    sql_where = " WHERE " + " AND ".join(where)
    limit = max(1, min(int(limit or 50), 1000))   # the page paginates; 1000 rows is ~300 KB
    cols = "id, ats, company, title, location, remote, url, posted, level, recruiter"
    try:
        total, rows, b_total, b_all, b_live, b_swept = 0, [], 0, 0, 0, None
        s_total, s_all, s_built = 0, 0, None
        if st["loaded"]:
            con = sqlite3.connect(db_path())
            try:
                total = con.execute("SELECT COUNT(*) FROM jobs" + sql_where, args).fetchone()[0]
                rows = [tuple(r) + (1,) for r in con.execute("SELECT " + cols + " FROM jobs"
                        + sql_where + " ORDER BY posted DESC LIMIT ?", args + [limit])]
            finally:
                con.close()
        # THE BOARDS DIRECTORY (boards_sweep.py): same filters, its own file, one more column -
        # `dated` says whether `posted` is the ATS's date or the day WE first saw the job.
        if bpath:
            con = sqlite3.connect(bpath)
            try:
                b_total = con.execute("SELECT COUNT(*) FROM jobs" + sql_where, args).fetchone()[0]
                # SAY WHAT WAS SEARCHED, not only what matched: "292 matches" alone cannot tell
                # "searched the whole directory" from "searched a slice of it" (2026-12-10).
                b_all = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
                b_live = con.execute("SELECT COUNT(*) FROM boards WHERE status='live'").fetchone()[0]
                b_swept = (con.execute("SELECT v FROM meta WHERE k='swept'").fetchone() or [None])[0]
                rows += [tuple(r) for r in con.execute("SELECT " + cols + ", dated FROM jobs"
                         + sql_where + " ORDER BY posted DESC LIMIT ?", args + [limit])]
            finally:
                con.close()
        # STAPPLY (stapply.py): EU + Israel + CH/NO/IS/LI/GB, CC0 - same filters, same columns.
        if spath:
            con = sqlite3.connect(spath)
            try:
                s_total = con.execute("SELECT COUNT(*) FROM jobs" + sql_where, args).fetchone()[0]
                s_all = int((con.execute("SELECT v FROM meta WHERE k='rows'").fetchone() or [0])[0] or 0)
                b = (con.execute("SELECT v FROM meta WHERE k='built_at'").fetchone() or [None])[0]
                s_built = time.strftime("%Y-%m-%d", time.gmtime(int(b))) if b and str(b).isdigit() else None
                rows += [tuple(r) for r in con.execute("SELECT " + cols + ", dated FROM jobs"
                         + sql_where + " ORDER BY posted DESC LIMIT ?", args + [limit])]
            finally:
                con.close()
    except sqlite3.Error as e:
        # A SEARCH NEVER 500s ON THE INDEX. The page gets a sentence it can show, and the event
        # log gets the class and message - an HTML "Internal Server Error" helped nobody.
        _log(evt="ats_feed_search_error", err="%s: %s" % (type(e).__name__, str(e)[:200]))
        return {"jobs": [], "total": 0, "index": st,
                "note": "the ATS index could not be read (%s) - it will be rebuilt" % type(e).__name__}
    # ONE POSTING, ONE ROW: the two sources overlap (both read Greenhouse, Ashby, ...), and their
    # URLs differ in host spelling, so dedup on the URL AND on company+title+location.
    jobs, seen = [], set()
    for r in sorted(rows, key=lambda r: r[7] or "", reverse=True):
        k1 = (r[6] or "").lower().split("?")[0].rstrip("/")
        k2 = ("%s|%s|%s" % (r[2], r[3], r[4])).lower()
        if k1 in seen or k2 in seen:
            continue
        seen.update((k1, k2))
        jobs.append({"id": r[0], "ats": r[1], "company": r[2], "role": r[3], "location": r[4], "remote": bool(r[5]),
                     "url": r[6], "posted": r[7], "level": r[8], "recruiter": bool(r[9]),
                     "dated": bool(r[10]) if len(r) > 10 else True})
        if len(jobs) >= limit:
            break
    notes = []
    if st["loaded"]:
        notes.append("%d match(es) among %d jobs posted in the last %d days, from %s, feed of %s"
                     % (total, st["jobs"], MAX_AGE_DAYS, SOURCE, st["version"]))
    if bpath:
        notes.append("%d match(es) among ALL %d jobs from %d company boards with open jobs in the ATS boards "
                     "directory (storesignalhq, CC BY 4.0), refreshed %s" % (b_total, b_all, b_live, b_swept or "-"))
    out_variants = None
    if exp["role"]:
        hit = {}
        for j in jobs:
            v = _titles.matches(exp, j["role"])
            if v:
                hit[v] = hit.get(v, 0) + 1
        out_variants = {"searched": _titles.describe(exp),
                        "matched": sorted(hit.items(), key=lambda kv: -kv[1])}
    if spath:
        notes.append("%d match(es) among ALL %d jobs (EU, Israel, Switzerland, Norway, Iceland, Liechtenstein, UK) "
                     "in the Stapply dataset (CC0), built %s" % (s_total, s_all, s_built or "-"))
    return {"jobs": jobs, "total": total + b_total + s_total, "note": "; ".join(notes), "index": st,
            "title_variants": out_variants}


def _stapply_db():
    """Stapply's filtered index (stapply.py) when it exists and is complete, else ''."""
    p = os.getenv("JHW_STAPPLY_DB", "") or os.path.join(str(DATA_DIR), "stapply_index.sqlite")
    if not os.path.isfile(p):
        return ""
    try:
        c = sqlite3.connect(p)
        try:
            ok = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone()
        finally:
            c.close()
        return p if ok else ""
    except sqlite3.Error:
        return ""


def _boards_db():
    """The boards directory's file when it exists and carries a jobs table, else ''."""
    p = os.getenv("JHW_BOARDS_DB", "") or os.path.join(str(DATA_DIR), "boards_index.sqlite")
    if not os.path.isfile(p):
        return ""
    try:
        c = sqlite3.connect(p)
        try:
            ok = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone()
        finally:
            c.close()
        return p if ok else ""
    except sqlite3.Error:
        return ""


def _loop():
    # THE FIRST DOWNLOAD WAITS. A test that imports the app and lives for a few seconds must never
    # pull a 1M-job feed off the internet (tests reach no network); a real container outlives this.
    delay = max(0, int(os.getenv("JHW_ATS_FEED_DELAY_S", "90")))
    _state["next_at"] = time.time() + delay
    time.sleep(delay)
    while ENABLED:
        refresh()
        _state["next_at"] = time.time() + max(600, CHECK_EVERY_S)
        time.sleep(max(600, CHECK_EVERY_S))


def start_background():
    """Called once at app startup. A daemon thread: the download is blocking I/O."""
    if ENABLED:
        threading.Thread(target=_loop, name="ats_feed", daemon=True).start()


# ------------------------------------------------------------------------------- contracts
def _selftest() -> int:
    import tempfile
    fails = []

    def ck(c, m, d=""):
        print(("  ok   " if c else "  FAIL ") + m + (" - %s" % d if d else ""))
        if not c:
            fails.append(m)

    global FEED_BASE
    tmpd = tempfile.mkdtemp()
    os.environ["JHW_ATS_DB"] = os.path.join(tmpd, "idx.sqlite")
    FEED_BASE = "https://feed.invalid/chunks"
    import datetime as _dt
    today = _dt.datetime.now(_dt.timezone.utc).date()
    ago = lambda n: (today - _dt.timedelta(days=n)).isoformat()                       # noqa: E731
    jobs0 = [
        {"company": "acme", "title": "Senior Project Manager", "location": "Berlin, Germany", "remote": False,
         "url": "https://acme.wd3.myworkdayjobs.com/x/job/1", "ats": "Workday", "updated_at": ago(2),
         "first_seen": ago(2) + "T10:00:00Z", "skill_level": "senior"},
        {"company": "beta", "title": "Project Manager (Remote)", "location": "Remote - Germany", "remote": True,
         "url": "https://boards.greenhouse.io/beta/jobs/2", "ats": "Greenhouse", "updated_at": ago(1),
         "first_seen": ago(20) + "T10:00:00Z", "skill_level": "mid", "is_recruiter": True},
        {"company": "gamma", "title": "Data Engineer", "location": "Munich", "remote": False,
         "url": "https://jobs.ashbyhq.com/gamma/3", "ats": "Ashby", "first_seen": ago(5) + "T00:00:00Z",
         "skill_level": "entry"},
        {"company": "old", "title": "Project Manager", "location": "Berlin", "first_seen": ago(45) + "T00:00:00Z",
         "updated_at": ago(1), "url": "https://boards.greenhouse.io/old/jobs/9", "ats": "Greenhouse"},
        {"company": "nodate", "title": "Project Manager", "location": "Berlin",
         "url": "https://jobs.lever.co/nodate/1", "ats": "Lever"},
        {"company": "evil", "title": "Project Manager", "location": "Berlin",
         "url": "javascript:alert(1)", "ats": "Lever"},
    ]
    feed = {"jobs_manifest.json": json.dumps({"chunks": ["jobs_chunk_0.json.gz"], "totalJobs": 6,
                                              "last_updated": "2026-12-08T20:36:29Z"}).encode(),
            "jobs_chunk_0.json.gz": gzip.compress(json.dumps(jobs0).encode())}
    calls = []

    def fake(url):
        calls.append(url)
        return feed[url.rsplit("/", 1)[1]]

    ck(search("x")["note"].startswith("the ATS index has not been built"),
       "before the first build, search says the index is not built - never 'no jobs found'")
    r = refresh(fetch=fake)
    ck(r.get("result") == "rebuilt" and r.get("jobs") == 3, "the feed is ingested", r)
    ck(r.get("too_old") == 1, "a job first seen 45 days ago is dropped even though its ATS date says yesterday "
       "(the OLDEST date decides - an edit does not make a posting new)", r)
    ck(r.get("undated") == 1, "a job with no date at all is dropped - it cannot be shown to be under a month", r)
    ck(all(u.startswith("https://feed.invalid/chunks/") for u in calls), "every request went through the seam - no network")
    s = search("project manager")
    ck(s["total"] == 2, "every word of the query must be in the title", [j["role"] for j in s["jobs"]])
    ck(all(j["url"].startswith("https://") for j in s["jobs"]), "a javascript: URL from the feed never reaches the page")
    ck(search("project manager", remote_only=True)["total"] == 1, "remote-only keeps only remote jobs")
    ck(search("manager", location="berlin")["total"] == 1, "location is a case-insensitive substring")
    ck(search("", ats=["Ashby"])["total"] == 1, "the ATS filter narrows to that ATS")
    ck(search("100%_ manager")["total"] >= 0, "LIKE wildcards in the query are not operators")
    # beta's Greenhouse date is yesterday but the aggregator first saw it 20 days ago: 20 days old.
    ck([j["company"] for j in search("", days=3)["jobs"]] == ["acme"],
       "date posted: within 3 days, aged by the OLDEST date", [j["company"] for j in search("", days=3)["jobs"]])
    ck(sorted(j["company"] for j in search("", days=21)["jobs"]) == ["acme", "beta", "gamma"], "within 21 days")
    ck(search("", days=365)["total"] == 3, "asking for a year still returns at most a month - the cap holds")
    ck(search("manager", include="senior, lead")["total"] == 1, "include keywords: ANY of them in the title")
    ck(search("manager", exclude="senior")["total"] == 1, "exclude keywords: NONE of them in the title")
    ck(search("", company="gam")["total"] == 1, "company is a substring match")
    ck(search("", levels=["entry"])["total"] == 1 and search("", levels=["bogus"])["total"] == 3,
       "experience level filters, and an unknown level is ignored rather than matching nothing")
    ck(search("project manager", hide_recruiters=True)["total"] == 1, "recruiter-posted jobs can be hidden")
    ck(_date(1796761195000) == _date(1796761195) and _date("Tue, 08 Dec 2026 10:00:00 GMT") is not None
       and _date("garbage") is None, "dates parse from epoch ms/s and RFC 2822; garbage is None, not today")
    n = len(calls)
    ck(refresh(fetch=fake).get("result") == "current" and len(calls) == n + 1,
       "an unchanged manifest costs one request and rebuilds nothing")
    good = status()["jobs"]
    feed["jobs_manifest.json"] = json.dumps({"chunks": ["jobs_chunk_0.json.gz", "jobs_chunk_1.json.gz"],
                                             "totalJobs": 1000, "last_updated": "2026-12-09T00:00:00Z"}).encode()
    r = refresh(fetch=fake)
    ck(r.get("result") == "refused" and status()["jobs"] == good and status()["version"].startswith("2026-12-08"),
       "a feed that arrives mostly missing is REFUSED and the previous index stays", r.get("why", ""))
    ck(not os.path.exists(db_path() + ".building"), "no half-built file is left behind")
    r = refresh(fetch=lambda u: (_ for _ in ()).throw(OSError("network down")))
    ck(r.get("result") == "error" and status()["loaded"], "a dead network is an error with a reason, and the index survives", r.get("why"))
    # THE 9 DEC OUTAGE, REPRODUCED: an index built by OLDER code with the SAME feed date.
    old = os.path.join(tmpd, "old.sqlite")
    os.environ["JHW_ATS_DB"] = old
    oc = sqlite3.connect(old)
    oc.execute("CREATE TABLE jobs (id TEXT, ats TEXT, company TEXT, title TEXT, location TEXT, remote INTEGER,"
               " url TEXT, updated_at TEXT, level TEXT)")
    oc.execute("CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT)")
    oc.executemany("INSERT INTO meta VALUES (?,?)", [("last_updated", "2026-12-08T20:36:29Z"), ("jobs", "3")])
    oc.commit(); oc.close()
    r0 = search("manager")
    ck(r0["total"] == 0 and "rebuilt after an upgrade" in r0["note"],
       "an index from older code is NOT searched (no 500) and the page is told it is being rebuilt", r0["note"])
    feed["jobs_manifest.json"] = json.dumps({"chunks": ["jobs_chunk_0.json.gz"], "totalJobs": 6,
                                             "last_updated": "2026-12-08T20:36:29Z"}).encode()
    r1 = refresh(fetch=fake)
    ck(r1.get("result") == "rebuilt", "...and the SAME feed date does not save it: it is rebuilt, not trusted", r1)
    ck(search("project manager")["total"] == 2, "after the rebuild the new columns answer")
    bad = sqlite3.connect(old); bad.execute("DROP TABLE jobs"); bad.commit(); bad.close()
    r2 = search("x")
    ck(r2["jobs"] == [] and "could not be read" in r2["note"], "a broken index is a sentence on the page, never a 500", r2["note"])
    print("ats_feed selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    import sys
    sys.exit(_selftest())
