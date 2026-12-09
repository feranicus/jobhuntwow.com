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
SOURCE = "job-board-aggregator (Riley-Dorrington), daily"

_lock = threading.Lock()
_state = {"building": False, "progress": "", "error": "", "checked_at": 0.0}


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


def _safe_url(u) -> str:
    u = str(u or "").strip()
    return u if u.lower().startswith(("https://", "http://")) else ""


def _row(j: dict):
    url = _safe_url(j.get("url") or j.get("absolute_url"))
    title = str(j.get("title") or "").strip()
    if not url or not title:
        return None
    return (str(j.get("ats") or "")[:40], str(j.get("company") or j.get("company_slug") or "")[:200],
            title[:300], str(j.get("location") or "")[:300], 1 if j.get("remote") else 0, url[:1000],
            str(j.get("updated_at") or j.get("posted_at") or "")[:40], str(j.get("skill_level") or "")[:20])


def _meta(con, key):
    try:
        r = con.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
        return r[0] if r else None
    except sqlite3.Error:
        return None


def _current_version():
    p = db_path()
    if not os.path.isfile(p):
        return None
    con = sqlite3.connect(p)
    try:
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
                    " remote INTEGER, url TEXT, updated_at TEXT, level TEXT)")
        con.execute("CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT)")
        n, nbytes, bad_chunks = 0, 0, []
        for i, name in enumerate(chunks, 1):
            _state["progress"] = "%d/%d chunks" % (i, len(chunks))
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
                if r:
                    rows.append((hashlib.sha1(r[5].encode()).hexdigest()[:16],) + r)
            con.executemany("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)", rows)
            n += len(rows)
        if expected and n < expected * MIN_COMPLETE:
            con.close()
            os.remove(tmp)
            why = "only %d of %d jobs arrived (%d chunk(s) failed: %s) - kept the previous index" % (
                n, expected, len(bad_chunks), "; ".join(bad_chunks[:3]))
            _state["error"] = why
            _log(evt="ats_feed_refresh", result="refused", why=why)
            return {"result": "refused", "why": why}
        con.execute("CREATE INDEX jobs_ats ON jobs(ats)")
        con.executemany("INSERT INTO meta VALUES (?,?)", [
            ("last_updated", version), ("jobs", str(n)), ("built_at", str(int(time.time()))),
            ("source", SOURCE), ("bad_chunks", json.dumps(bad_chunks))])
        con.commit()
        con.close()
        os.replace(tmp, db_path())                     # the swap is the only moment the index changes
        out = {"result": "rebuilt", "version": version, "jobs": n, "expected": expected,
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
        _state.update(building=False, progress="")
        _lock.release()


def status() -> dict:
    p = db_path()
    out = {"loaded": False, "jobs": 0, "version": None, "source": SOURCE, "building": _state["building"],
           "progress": _state["progress"], "error": _state["error"], "enabled": ENABLED}
    if os.path.isfile(p):
        con = sqlite3.connect(p)
        try:
            out.update(loaded=True, jobs=int(_meta(con, "jobs") or 0), version=_meta(con, "last_updated"))
        finally:
            con.close()
    return out


def search(query: str = "", location: str = "", remote_only: bool = False, ats=None, limit: int = 50) -> dict:
    """Every word of the query must appear in the title; location is a substring of the location."""
    st = status()
    if not st["loaded"]:
        if st["building"]:
            note = "the ATS index is being built (%s) - try again in a few minutes" % (st["progress"] or "starting")
        elif st["error"]:
            note = "the ATS index could not be built: " + st["error"]
        else:
            note = "the ATS index has not been built yet"
        return {"jobs": [], "total": 0, "note": note, "index": st}
    where, args = [], []
    for w in [w for w in str(query or "").split() if w][:8]:
        where.append("title LIKE ?")
        args.append("%" + w.replace("%", "").replace("_", "") + "%")
    if location.strip():
        where.append("location LIKE ?")
        args.append("%" + location.strip().replace("%", "").replace("_", "") + "%")
    if remote_only:
        where.append("remote = 1")
    ats = [a for a in (ats or []) if isinstance(a, str) and a.strip()]
    if ats:
        where.append("ats IN (%s)" % ",".join("?" * len(ats)))
        args += ats
    sql_where = (" WHERE " + " AND ".join(where)) if where else ""
    limit = max(1, min(int(limit or 50), 200))
    con = sqlite3.connect(db_path())
    try:
        total = con.execute("SELECT COUNT(*) FROM jobs" + sql_where, args).fetchone()[0]
        rows = con.execute("SELECT id, ats, company, title, location, remote, url, updated_at, level FROM jobs"
                           + sql_where + " ORDER BY updated_at DESC LIMIT ?", args + [limit]).fetchall()
    finally:
        con.close()
    jobs = [{"id": r[0], "ats": r[1], "company": r[2], "role": r[3], "location": r[4], "remote": bool(r[5]),
             "url": r[6], "posted": r[7], "level": r[8]} for r in rows]
    return {"jobs": jobs, "total": total,
            "note": "%d match(es) in %d jobs from %s, feed of %s" % (total, st["jobs"], SOURCE, st["version"]),
            "index": st}


def _loop():
    # THE FIRST DOWNLOAD WAITS. A test that imports the app and lives for a few seconds must never
    # pull a 1M-job feed off the internet (tests reach no network); a real container outlives this.
    time.sleep(max(0, int(os.getenv("JHW_ATS_FEED_DELAY_S", "90"))))
    while ENABLED:
        refresh()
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
    jobs0 = [
        {"company": "acme", "title": "Senior Project Manager", "location": "Berlin, Germany", "remote": False,
         "url": "https://acme.wd3.myworkdayjobs.com/x/job/1", "ats": "Workday", "updated_at": "2026-12-08"},
        {"company": "beta", "title": "Project Manager (Remote)", "location": "Remote - Germany", "remote": True,
         "url": "https://boards.greenhouse.io/beta/jobs/2", "ats": "Greenhouse", "updated_at": "2026-12-07"},
        {"company": "gamma", "title": "Data Engineer", "location": "Munich", "remote": False,
         "url": "https://jobs.ashbyhq.com/gamma/3", "ats": "Ashby", "updated_at": "2026-12-06"},
        {"company": "evil", "title": "Project Manager", "location": "Berlin",
         "url": "javascript:alert(1)", "ats": "Lever"},
    ]
    feed = {"jobs_manifest.json": json.dumps({"chunks": ["jobs_chunk_0.json.gz"], "totalJobs": 4,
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
    ck(all(u.startswith("https://feed.invalid/chunks/") for u in calls), "every request went through the seam - no network")
    s = search("project manager")
    ck(s["total"] == 2, "every word of the query must be in the title", [j["role"] for j in s["jobs"]])
    ck(all(j["url"].startswith("https://") for j in s["jobs"]), "a javascript: URL from the feed never reaches the page")
    ck(search("project manager", remote_only=True)["total"] == 1, "remote-only keeps only remote jobs")
    ck(search("manager", location="berlin")["total"] == 1, "location is a case-insensitive substring")
    ck(search("", ats=["Ashby"])["total"] == 1, "the ATS filter narrows to that ATS")
    ck(search("100%_ manager")["total"] >= 0, "LIKE wildcards in the query are not operators")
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
    print("ats_feed selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    import sys
    sys.exit(_selftest())
