"""The ATS boards directory, swept daily: 31,647 verified company job boards on 12 ATS.

Source: storesignalhq/ats-job-boards `boards.csv` (CC BY 4.0 - credited on the Sources panel):
one row per company board, each checked by them against the ATS's own public endpoint.
Readers: the 12 public, unauthenticated job-board endpoints, adapted from that repo's MIT
`fetch_jobs.py` - and changed where a nightly sweep needs more than an example does:
  * the 12 ATS are swept IN PARALLEL, one thread each, but each ATS is paced to ONE request per
    second (their example's rule; Workable rejects bursts with 429) - 12 different hosts, so ~12/s;
  * a 429 backs that ATS off for a minute instead of stopping everything; 5 in a row skips the
    rest of that ATS for tonight and says so;
  * one SQLite WRITER thread; readers only fetch;
  * the remote flag and the experience level are kept (the example drops them);
  * BambooHR, Pinpoint and Rippling publish no date: those jobs carry the date WE FIRST SAW them
    and are labelled `dated=0` - "seen since", never passed off as a posting date;
  * nothing older than ats_feed.MAX_AGE_DAYS is stored.
The result lives in its own SQLite file; ats_feed.search() reads it beside the daily feed.
Off on the staging twin (JHW_BOARDS_SWEEP=0): a 2-hour sweep has no business on a test box."""
from __future__ import annotations

import csv
import datetime as _dt
import email.utils
import hashlib
import io
import json
import os
import queue
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

try:
    from . import ats_feed
except ImportError:                       # `python backend/app/boards_sweep.py`
    import sys as _sys
    _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ats_feed                       # noqa: E402

CSV_URL = os.getenv("JHW_BOARDS_CSV", "https://raw.githubusercontent.com/storesignalhq/ats-job-boards/main/boards.csv")
ENABLED = os.getenv("JHW_BOARDS_SWEEP", "1") != "0"
PACE_S = float(os.getenv("JHW_BOARDS_PACE_S", "1.0"))          # per ATS host
EVERY_S = int(os.getenv("JHW_BOARDS_EVERY_S", str(24 * 3600)))
TIMEOUT_S = 30
UA = {"User-Agent": "jobhw.org job search (open source; +https://jobhw.org)", "Accept": "application/json"}
SOURCE = "ATS boards directory (storesignalhq/ats-job-boards, CC BY 4.0)"
SCHEMA = "1"
_state = {"running": False, "started": 0.0, "finished": 0.0, "per_ats": {}, "error": "", "boards": 0,
          "next_at": 0.0}
_lock = threading.Lock()


def db_path() -> str:
    return os.getenv("JHW_BOARDS_DB", "") or os.path.join(str(ats_feed.DATA_DIR), "boards_index.sqlite")


def _log(**k):
    ats_feed._log(**k)


# ------------------------------------------------------------------------------- readers
def _get(url, opener):
    with opener(urllib.request.Request(url, headers=UA), timeout=TIMEOUT_S) as r:
        return json.load(r)


def _get_xml(url, opener):
    h = dict(UA, Accept="application/xml, application/rss+xml, */*")
    with opener(urllib.request.Request(url, headers=h), timeout=TIMEOUT_S) as r:
        return ET.fromstring(r.read())


def _x(node, tag):
    for c in node:
        if c.tag == tag or c.tag.endswith("}" + tag):
            return (c.text or "").strip() or None
    return None


def _rem(*vals):
    return any("remote" in str(v or "").lower() for v in vals)


# each yields (title, location, url, posted_raw, remote)
def greenhouse(s, o):
    for j in _get(f"https://boards-api.greenhouse.io/v1/boards/{s}/jobs", o)["jobs"]:
        loc = (j.get("location") or {}).get("name")
        yield j["title"], loc, j["absolute_url"], j.get("first_published") or j.get("updated_at"), _rem(loc)


def lever(s, o):
    for j in _get(f"https://api.lever.co/v0/postings/{s}?mode=json", o):
        loc = (j.get("categories") or {}).get("location")
        yield j["text"], loc, j["hostedUrl"], j.get("createdAt"), j.get("workplaceType") == "remote" or _rem(loc)


def ashby(s, o):
    for j in _get(f"https://api.ashbyhq.com/posting-api/job-board/{s}", o)["jobs"]:
        yield j["title"], j.get("location"), j["jobUrl"], j.get("publishedAt"), bool(j.get("isRemote")) or _rem(j.get("location"))


def workable(s, o):
    for j in _get(f"https://apply.workable.com/api/v1/widget/accounts/{s}", o)["jobs"]:
        loc = ", ".join(x for x in (j.get("city"), j.get("country")) if x)
        yield j["title"], loc or None, j.get("url") or j.get("shortlink"), j.get("published_on"), bool(j.get("telecommuting")) or _rem(loc)


def smartrecruiters(s, o):
    for off in range(0, 1000, 100):
        page = _get(f"https://api.smartrecruiters.com/v1/companies/{s}/postings?limit=100&offset={off}", o)
        for j in page.get("content", []):
            loc = j.get("location") or {}
            place = ", ".join(x for x in (loc.get("city"), loc.get("country")) if x)
            yield j["name"], place or None, f"https://jobs.smartrecruiters.com/{s}/{j['id']}", j.get("releasedDate"), bool(loc.get("remote"))
        if off + 100 >= page.get("totalFound", 0):
            break
        time.sleep(PACE_S)


def recruitee(s, o):
    for j in _get(f"https://{s}.recruitee.com/api/offers/", o)["offers"]:
        yield j["title"], j.get("location"), j.get("careers_url"), j.get("published_at"), bool(j.get("remote")) or _rem(j.get("location"))


def personio(s, o):
    try:
        root = _get_xml(f"https://{s}.jobs.personio.de/xml", o)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        root = _get_xml(f"https://{s}.jobs.personio.com/xml", o)
    for j in root.iter("position"):
        yield _x(j, "name"), _x(j, "office"), f"https://{s}.jobs.personio.de/job/{_x(j, 'id')}", _x(j, "createdAt"), _rem(_x(j, "office"))


def teamtailor(s, o):
    for j in _get_xml(f"https://{s}.teamtailor.com/jobs.rss", o).iter("item"):
        places = []
        for loc in j.iter():
            if loc.tag.endswith("}location"):
                p = ", ".join(x for x in (_x(loc, "city"), _x(loc, "country")) if x) or _x(loc, "name")
                if p and p not in places:
                    places.append(p)
        try:
            posted = email.utils.parsedate_to_datetime(_x(j, "pubDate")).isoformat()
        except (TypeError, ValueError):
            posted = None
        yield _x(j, "title"), places[0] if places else None, _x(j, "link"), posted, _rem(*places)


def bamboohr(s, o):
    for j in _get(f"https://{s}.bamboohr.com/careers/list", o)["result"]:
        loc = j.get("location") or {}
        place = ", ".join(x for x in (loc.get("city"), loc.get("state")) if x) or None
        yield j["jobOpeningName"], place, f"https://{s}.bamboohr.com/careers/{j['id']}", None, bool(j.get("isRemote")) or _rem(place)


def breezy(s, o):
    for j in _get(f"https://{s}.breezy.hr/json", o):
        loc = (j.get("location") or {}).get("name")
        yield j["name"], loc, j["url"], j.get("published_date"), bool((j.get("location") or {}).get("is_remote")) or _rem(loc)


def pinpoint(s, o):
    for j in _get(f"https://{s}.pinpointhq.com/postings.json", o)["data"]:
        loc = (j.get("location") or {}).get("name")
        yield j["title"], loc, j["url"], None, _rem(loc, j.get("workplace_type"))


def rippling(s, o):
    for j in _get(f"https://api.rippling.com/platform/api/ats/v1/board/{s}/jobs", o):
        loc = (j.get("workLocation") or {}).get("label")
        yield j["name"], loc, j["url"], None, _rem(loc)


def careers(s, o):
    """A company's OWN careers page (slug = its URL): schema.org JobPosting data on the page, or on
    up to jsonld.MAX_JOB_PAGES single-job pages it links to. No ATS, no browser (jsonld.py)."""
    try:
        from . import jsonld
    except ImportError:                   # standalone
        import jsonld
    url = urllib.parse.unquote(s)
    if not url.startswith(("http://", "https://")):
        raise ValueError("careers slug is not a URL")
    page = _get_html(url, o)
    jobs = jsonld.extract_jobs(page, url)
    if not jobs:
        for link in jsonld.job_links(page, url):
            time.sleep(PACE_S)
            try:
                jobs += jsonld.extract_jobs(_get_html(link, o), link)
            except Exception as e:            # one dead job page costs that job
                _log(evt="careers_page", url=link[:160], err=type(e).__name__)
    seen = set()
    for j in jobs:
        if j[2] not in seen:
            seen.add(j[2])
            yield j


def _get_html(url, opener):
    h = dict(UA, Accept="text/html,application/xhtml+xml")
    with opener(urllib.request.Request(url, headers=h), timeout=TIMEOUT_S) as r:
        return r.read(2_000_000).decode("utf-8", "replace")


READERS = {f.__name__: f for f in (greenhouse, lever, ashby, workable, smartrecruiters, recruitee,
                                   personio, teamtailor, bamboohr, breezy, pinpoint, rippling, careers)}
UNDATED = {"bamboohr", "pinpoint", "rippling"}


def level_of(title: str) -> str:
    t = " %s " % str(title or "").lower()
    if any(w in t for w in (" intern", "internship", "praktik", "werkstudent", "trainee")):
        return "intern"
    if any(w in t for w in (" junior", " jr ", " jr.", "entry", "graduate", " associate ")):
        return "entry"
    if any(w in t for w in ("senior", " sr ", " sr.", " lead", "principal", "staff ", "head of",
                            "director", " vp ", "chief", "architect", "manager")):
        return "senior"
    return "mid"


# ------------------------------------------------------------------------------- the directory
def load_boards(fetch=None) -> list:
    """boards.csv -> rows. Re-downloaded only when its ETag changed; the last copy is kept on disk,
    so a GitHub outage costs nothing but freshness."""
    cache = os.path.join(os.path.dirname(db_path()) or ".", "boards.csv")
    etag_f = cache + ".etag"
    try:
        hdr = dict(UA)
        if os.path.isfile(cache) and os.path.isfile(etag_f):
            hdr["If-None-Match"] = open(etag_f, encoding="utf-8").read().strip()
        req = urllib.request.Request(CSV_URL, headers=hdr)
        with (fetch or urllib.request.urlopen)(req, timeout=60) as r:
            data = r.read()
            et = r.headers.get("ETag") if hasattr(r, "headers") and r.headers else None
        tmp = cache + ".part"
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, cache)
        if et:
            with open(etag_f, "w", encoding="utf-8") as fh:
                fh.write(et)
        _log(evt="boards_csv", result="downloaded", bytes=len(data))
    except urllib.error.HTTPError as e:
        if e.code != 304:
            _log(evt="boards_csv", result="error", err="HTTP %d" % e.code)
    except Exception as e:
        _log(evt="boards_csv", result="error", err="%s: %s" % (type(e).__name__, str(e)[:160]))
    if not os.path.isfile(cache):
        return []
    with open(cache, encoding="utf-8", newline="") as fh:
        return [r for r in csv.DictReader(fh) if r.get("ats") in READERS and r.get("slug")]


def _con():
    c = sqlite3.connect(db_path(), timeout=30)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, ats TEXT, slug TEXT, company TEXT, title TEXT,
  location TEXT, remote INTEGER, url TEXT, posted TEXT, level TEXT, recruiter INTEGER DEFAULT 0,
  dated INTEGER, first_seen TEXT);
CREATE INDEX IF NOT EXISTS jobs_board ON jobs(ats, slug);
CREATE INDEX IF NOT EXISTS jobs_posted ON jobs(posted);
CREATE TABLE IF NOT EXISTS boards(ats TEXT, slug TEXT, company TEXT, status TEXT, jobs INTEGER,
  checked TEXT, PRIMARY KEY(ats, slug));
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);""")
    c.execute("INSERT OR REPLACE INTO meta VALUES('schema', ?)", (SCHEMA,))
    return c


def _write(con, ats, slug, company, status, jobs, today):
    seen = {u: f for u, f in con.execute("SELECT url, first_seen FROM jobs WHERE ats=? AND slug=?", (ats, slug))}
    con.execute("DELETE FROM jobs WHERE ats=? AND slug=?", (ats, slug))
    cutoff = (_dt.date.fromisoformat(today) - _dt.timedelta(days=ats_feed.MAX_AGE_DAYS)).isoformat()
    n = 0
    for title, loc, url, posted_raw, remote in jobs:
        url = ats_feed._safe_url(url)
        if not url or not title:
            continue
        first = seen.get(url, today)
        d = ats_feed._date(posted_raw)
        posted = min(d.isoformat(), first) if d else first
        if posted < cutoff:
            continue
        con.execute("INSERT OR REPLACE INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?,0,?,?)", (
            "sb-" + hashlib.sha1(url.encode()).hexdigest()[:16], ats, slug, company[:200],
            str(title)[:300], str(loc or "")[:300], 1 if remote else 0, url[:1000], posted,
            level_of(title), 1 if d else 0, first))
        n += 1
    con.execute("INSERT OR REPLACE INTO boards VALUES(?,?,?,?,?,?)", (ats, slug, company, status, n, today))
    return n


def sweep(boards=None, opener=None, fetch=None, only=None) -> dict:
    """One pass over every board. Returns per-ATS counts. Never raises."""
    opener = opener or urllib.request.urlopen
    rows = boards if boards is not None else load_boards(fetch)
    if boards is None:
        # THE ISRAELI STARTUPS' OWN BOARDS (startup_db.py) join the nightly sweep; a board in both
        # lists is swept once. Best-effort: a broken found.json costs those boards, not the sweep.
        try:
            from . import startup_db
            have = {(r["ats"], r["slug"]) for r in rows}
            rows = rows + [r for r in startup_db.discovered_rows() if (r["ats"], r["slug"]) not in have]
        except Exception as e:
            _log(evt="boards_sweep", result="startupdb_rows_error", err="%s: %s" % (type(e).__name__, str(e)[:120]))
    by_ats = {}
    for r in rows:
        if only and r["ats"] not in only:
            continue
        by_ats.setdefault(r["ats"], []).append(r)
    q = queue.Queue(maxsize=200)
    today = _dt.datetime.now(_dt.timezone.utc).date().isoformat()
    per = {a: {"boards": len(v), "done": 0, "live": 0, "jobs": 0, "errors": 0, "skipped": 0} for a, v in by_ats.items()}
    with _lock:
        _state.update(running=True, started=time.time(), per_ats=per, error="", boards=len(rows))
    _log(evt="boards_sweep", phase="start", boards=sum(len(v) for v in by_ats.values()), ats=len(by_ats))

    def worker(ats, items):
        reader, streak = READERS[ats], 0
        for i, r in enumerate(items):
            if i:
                time.sleep(PACE_S)
            slug = r["slug"]
            try:
                jobs = list(reader(urllib.parse.quote(slug, safe=""), opener))
                streak = 0
                q.put((ats, slug, r.get("company_name") or slug, "live" if jobs else "empty", jobs))
            except urllib.error.HTTPError as e:
                per[ats]["errors"] += 1
                if e.code == 429:
                    streak += 1
                    if streak >= 5:
                        per[ats]["skipped"] = len(items) - i
                        _log(evt="boards_sweep", ats=ats, result="rate_limited", skipped=len(items) - i)
                        return
                    time.sleep(60)
                q.put((ats, slug, r.get("company_name") or slug, "http_%d" % e.code, []))
            except Exception as e:
                per[ats]["errors"] += 1
                q.put((ats, slug, r.get("company_name") or slug, type(e).__name__[:40], []))

    threads = [threading.Thread(target=worker, args=(a, v), daemon=True) for a, v in by_ats.items()]
    for t in threads:
        t.start()
    con = _con()
    try:
        pending = 0
        while any(t.is_alive() for t in threads) or not q.empty():
            try:
                ats, slug, company, status, jobs = q.get(timeout=1)
            except queue.Empty:
                continue
            n = _write(con, ats, slug, company, status, jobs, today)
            per[ats]["done"] += 1
            per[ats]["jobs"] += n
            if status == "live":
                per[ats]["live"] += 1
            pending += 1
            if pending >= 50:
                con.commit()
                pending = 0
        con.execute("INSERT OR REPLACE INTO meta VALUES('swept', ?)", (today,))
        con.commit()
    finally:
        con.close()
        with _lock:                  # a crashed sweep must not read as "sweeping" forever
            _state.update(running=False, finished=time.time())
    _log(evt="boards_sweep", phase="done", per_ats=per, s=int(time.time() - _state["started"]))
    return per


def status() -> dict:
    out = {"enabled": ENABLED, "source": SOURCE, "running": _state["running"], "per_ats": _state["per_ats"],
           "jobs": 0, "boards": 0, "live": 0, "swept": None}
    p = db_path()
    if os.path.isfile(p):
        try:
            c = sqlite3.connect(p)
            try:
                out["jobs"] = c.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
                out["boards"] = c.execute("SELECT COUNT(*) FROM boards").fetchone()[0]
                out["live"] = c.execute("SELECT COUNT(*) FROM boards WHERE status='live'").fetchone()[0]
                r = c.execute("SELECT v FROM meta WHERE k='swept'").fetchone()
                out["swept"] = r[0] if r else None
                out["per_ats_db"] = {a: {"boards": b, "jobs": j or 0} for a, b, j in c.execute(
                    "SELECT ats, COUNT(*), SUM(jobs) FROM boards GROUP BY ats ORDER BY SUM(jobs) DESC")}
            finally:
                c.close()
        except sqlite3.Error as e:
            out["error"] = type(e).__name__
    return out


def _loop():
    delay = max(0, int(os.getenv("JHW_BOARDS_DELAY_S", "300")))
    _state["next_at"] = time.time() + delay
    time.sleep(delay)
    while ENABLED:
        try:
            sweep()
        except Exception as e:
            _state["error"] = "%s: %s" % (type(e).__name__, str(e)[:200])
            _log(evt="boards_sweep", result="error", err=_state["error"])
        _state["next_at"] = time.time() + max(3600, EVERY_S)
        time.sleep(max(3600, EVERY_S))


def start_background():
    if ENABLED:
        threading.Thread(target=_loop, name="boards_sweep", daemon=True).start()
    else:
        _log(evt="boards_sweep", result="disabled", why="JHW_BOARDS_SWEEP=0")
