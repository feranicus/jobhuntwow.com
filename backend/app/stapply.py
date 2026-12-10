"""Stapply's free daily job dataset (CC0 1.0), filtered to the EU + Israel + the high-salary
non-EU European countries. Source: https://www.stapply.ai (scrapers: kalil0321/ats-scrapers, MIT).

The dataset is one Parquet file (`all.parquet`, ~5 GB, ~9M postings from 101 sources: Workday,
SuccessFactors, Phenom, iCIMS, Oracle, EURES, Bundesagentur, Arbetsförmedlingen, Jobs.ch, ...).
We never download it whole: DuckDB reads it over HTTP RANGE requests and fetches only the columns
we select, from the row groups the country filter keeps (`httpfs`, preinstalled in the image).

  * countries: COUNTRIES below (EU27 + IL + CH + NO + IS + LI + GB) - his choice, 2026-12-10;
    `JHW_STAPPLY_COUNTRIES` overrides it with a comma list of ISO-2 codes;
  * age: the same 30-day window as every other source; rows Stapply marks `is_stale` are dropped;
  * a row with no posting date is kept only if Stapply fetched it inside the window, labelled
    `dated=0` ("seen since"), never given a made-up posting date;
  * change detection: the manifest's `parquet_sha256` - an unchanged file is never re-read;
  * the build goes to a temp SQLite file that REPLACES the live one only when complete (the same
    swap as ats_feed), so a failed run leaves yesterday's jobs searchable;
  * a hard row cap (JHW_STAPPLY_MAX_ROWS) protects the droplet's disk, and hitting it is REPORTED.
Every 2 days. Off where the boards sweep is off (the staging twin), or with JHW_STAPPLY=0."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import sqlite3
import threading
import time
import urllib.request

try:
    from . import ats_feed, boards_sweep
except ImportError:                       # standalone
    import sys as _sys
    _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ats_feed  # noqa: E402
    import boards_sweep  # noqa: E402

SITE = "https://www.stapply.ai"
REPO_URL = "https://github.com/kalil0321/ats-scrapers"
MANIFEST_URL = os.getenv("JHW_STAPPLY_MANIFEST", "https://storage.stapply.ai/jobhive/v1/manifest.json")
SOURCE = "Stapply job dataset (CC0 1.0)"
ENABLED = boards_sweep.ENABLED and os.getenv("JHW_STAPPLY", "1") != "0"
EVERY_S = int(os.getenv("JHW_STAPPLY_EVERY_S", str(2 * 24 * 3600)))
MAX_ROWS = int(os.getenv("JHW_STAPPLY_MAX_ROWS", "3000000"))
SCHEMA = "1"
UA = {"User-Agent": "jobhw.org job search (open source; +https://jobhw.org)"}

NAMES = {"AT": "Austria", "BE": "Belgium", "BG": "Bulgaria", "HR": "Croatia", "CY": "Cyprus", "CZ": "Czechia",
         "DK": "Denmark", "EE": "Estonia", "FI": "Finland", "FR": "France", "DE": "Germany", "GR": "Greece",
         "IE": "Ireland", "IT": "Italy", "LV": "Latvia", "LT": "Lithuania", "LU": "Luxembourg", "MT": "Malta",
         "NL": "Netherlands", "PL": "Poland", "PT": "Portugal", "RO": "Romania", "SK": "Slovakia",
         "SI": "Slovenia", "ES": "Spain", "SE": "Sweden",                                   # EU27
         "IL": "Israel", "CH": "Switzerland", "NO": "Norway", "IS": "Iceland", "LI": "Liechtenstein",
         "GB": "United Kingdom"}
ALPHA3 = {"AUT": "AT", "BEL": "BE", "BGR": "BG", "HRV": "HR", "CYP": "CY", "CZE": "CZ", "DNK": "DK", "EST": "EE",
          "FIN": "FI", "FRA": "FR", "DEU": "DE", "GRC": "GR", "IRL": "IE", "ITA": "IT", "LVA": "LV", "LTU": "LT",
          "LUX": "LU", "MLT": "MT", "NLD": "NL", "POL": "PL", "PRT": "PT", "ROU": "RO", "SVK": "SK", "SVN": "SI",
          "ESP": "ES", "SWE": "SE", "ISR": "IL", "CHE": "CH", "NOR": "NO", "ISL": "IS", "LIE": "LI", "GBR": "GB",
          "EL": "GR", "UK": "GB"}
_env = [c.strip().upper() for c in os.getenv("JHW_STAPPLY_COUNTRIES", "").split(",") if c.strip()]
COUNTRIES = [c for c in (_env or list(NAMES)) if c in NAMES]

_state = {"running": False, "started": 0.0, "finished": 0.0, "error": "", "next_at": 0.0, "rows": 0}
_lock = threading.Lock()


def db_path() -> str:
    return os.getenv("JHW_STAPPLY_DB", "") or os.path.join(str(ats_feed.DATA_DIR), "stapply_index.sqlite")


def _log(**k):
    ats_feed._log(**k)


def codes() -> list:
    """Every spelling of our countries the dataset may use: ISO-2, ISO-3, EL/UK."""
    return sorted(set(COUNTRIES) | {a for a, two in ALPHA3.items() if two in COUNTRIES})


def to_iso2(c) -> str:
    c = str(c or "").strip().upper()
    return ALPHA3.get(c, c)


def build_sql(columns, source: str, cutoff: str) -> tuple:
    """-> (sql, params). Selects only what we store; adapts to the columns the file HAS, and refuses
    a file without the three it cannot do without. PURE."""
    have = {c.lower() for c in columns}
    for need in ("url", "title", "country_iso"):
        if need not in have:
            raise ValueError("the dataset has no '%s' column (has: %s)" % (need, ", ".join(sorted(have))[:300]))

    def col(name, cast="VARCHAR"):
        return "CAST(%s AS %s)" % (name, cast) if name in have else "NULL"
    posted = "left(%s, 10)" % col("posted_at") if "posted_at" in have else "NULL"
    fetched = "left(%s, 10)" % col("fetched_at") if "fetched_at" in have else "NULL"
    where = ["upper(CAST(country_iso AS VARCHAR)) IN (%s)" % ",".join("?" * len(codes()))]
    params = list(codes())
    if "is_stale" in have:
        where.append("coalesce(lower(CAST(is_stale AS VARCHAR)), 'false') NOT IN ('true', '1')")
    # dated inside the window, or undated but fetched inside it
    where.append("(coalesce(%s, '') >= ? OR (%s IS NULL AND coalesce(%s, '') >= ?))" % (posted, posted, fetched))
    params += [cutoff, cutoff]
    sql = ("SELECT %s, %s, %s, %s, %s, CAST(country_iso AS VARCHAR), %s, %s, %s FROM read_parquet(?) WHERE %s"
           % (col("url"), col("title"), col("company"), col("ats_type"), col("location"), col("is_remote"),
              posted, fetched, " AND ".join(where)))
    return sql, [source] + params


def _row(r, today):
    url, title, company, ats, loc, country, remote, posted, fetched = r
    if not url or not title or not str(url).startswith(("http://", "https://")):
        return None
    iso = to_iso2(country)
    name = NAMES.get(iso, iso)
    loc = (loc or "").strip()
    if name and name.lower() not in loc.lower():
        loc = (loc + ", " + name) if loc else name                 # "Germany" must find a Berlin job
    dated = 1 if posted else 0
    when = posted or fetched or today
    rem = str(remote or "").lower() in ("true", "1") or "remote" in loc.lower()
    return ("sp-" + hashlib.sha1(str(url).encode()).hexdigest()[:16], str(ats or "stapply")[:40], "stapply",
            str(company or "?")[:200], str(title)[:300], loc[:300], 1 if rem else 0, str(url)[:1000], when,
            boards_sweep.level_of(title), 0, dated, fetched or today)


def manifest(fetch=None) -> dict:
    fetch = fetch or (lambda req: urllib.request.urlopen(req, timeout=60))
    with fetch(urllib.request.Request(MANIFEST_URL, headers=UA)) as r:
        m = json.load(r)
    a = m.get("all") or {}
    if not str(a.get("parquet", "")).startswith("https://"):
        raise ValueError("manifest has no all.parquet url")
    return {"parquet": a["parquet"], "sha": a.get("parquet_sha256") or "", "rows": a.get("rows"),
            "generated_at": m.get("generated_at")}


def _duck():
    import duckdb                         # imported here: the app must boot even if it is missing
    con = duckdb.connect()
    ext = os.getenv("JHW_DUCKDB_EXT", "")
    if ext and os.path.isdir(ext):        # preinstalled at image build (Dockerfile.web)
        con.execute("SET extension_directory='%s'" % ext.replace("'", ""))
    con.execute("SET memory_limit='400MB'")
    con.execute("SET threads=1")
    try:
        con.execute("LOAD httpfs")
    except Exception:                     # preinstalled in the image; outside it, fetch it once
        con.execute("INSTALL httpfs")
        con.execute("LOAD httpfs")
    return con


def refresh(fetch=None, source=None, force=False, duck=None) -> dict:
    """Never raises. `source` (a local parquet path) and `duck` are for tests."""
    if not _lock.acquire(blocking=False):
        return {"result": "busy"}
    _state.update(running=True, started=time.time(), error="", rows=0)
    tmp = db_path() + ".building"
    try:
        man = {"parquet": source, "sha": "local:" + str(source), "rows": None} if source else manifest(fetch)
        if not force and man["sha"] and man["sha"] == _meta("sha"):
            return {"result": "current", "sha": man["sha"][:12]}
        today = _dt.date.today().isoformat()
        cutoff = (_dt.date.today() - _dt.timedelta(days=ats_feed.MAX_AGE_DAYS)).isoformat()
        dk = duck or _duck()
        cols = [r[0] for r in dk.execute("DESCRIBE SELECT * FROM read_parquet(?)", [man["parquet"]]).fetchall()]
        sql, params = build_sql(cols, man["parquet"], cutoff)
        cur = dk.execute(sql, params)
        os.makedirs(os.path.dirname(tmp) or ".", exist_ok=True)
        if os.path.exists(tmp):
            os.remove(tmp)
        con = sqlite3.connect(tmp)
        con.execute("CREATE TABLE jobs(id TEXT PRIMARY KEY, ats TEXT, slug TEXT, company TEXT, title TEXT, location TEXT,"
                    " remote INTEGER, url TEXT, posted TEXT, level TEXT, recruiter INTEGER DEFAULT 0, dated INTEGER,"
                    " first_seen TEXT)")
        con.execute("CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT)")
        n, capped, per_country, per_source = 0, False, {}, {}
        while True:
            batch = cur.fetchmany(20000)
            if not batch:
                break
            pairs = [(x, to_iso2(r[5])) for x, r in ((_row(r, today), r) for r in batch) if x]
            if n + len(pairs) > MAX_ROWS:
                pairs = pairs[: MAX_ROWS - n]
                capped = True
            rows = [x for x, _ in pairs]
            for x, c in pairs:                       # counted AFTER the cap: what is stored, not what was read
                per_country[c] = per_country.get(c, 0) + 1
                per_source[x[1]] = per_source.get(x[1], 0) + 1
            con.executemany("INSERT OR IGNORE INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            n += len(rows)
            _state["rows"] = n
            if capped:
                break
        con.execute("CREATE INDEX jobs_posted ON jobs(posted)")
        con.execute("CREATE INDEX jobs_ats ON jobs(ats)")
        con.executemany("INSERT INTO meta VALUES (?,?)", [
            ("schema", SCHEMA), ("sha", man["sha"]), ("built_at", str(int(time.time()))), ("rows", str(n)),
            ("generated_at", str(man.get("generated_at") or "")), ("capped", "1" if capped else "0"),
            ("countries", ",".join(COUNTRIES)), ("per_country", json.dumps(per_country)),
            ("per_source", json.dumps(per_source))])
        con.commit()
        con.close()
        os.replace(tmp, db_path())                 # the swap is the only moment the index changes
        out = {"result": "rebuilt", "rows": n, "capped": capped, "countries": len(per_country),
               "sources": len(per_source), "s": round(time.time() - _state["started"], 1)}
        _log(evt="stapply_refresh", **out)
        if capped:
            _log(evt="stapply_refresh", result="CAPPED", why="hit JHW_STAPPLY_MAX_ROWS=%d - jobs beyond it were NOT stored" % MAX_ROWS)
        return out
    except Exception as e:
        _state["error"] = "%s: %s" % (type(e).__name__, str(e)[:240])
        _log(evt="stapply_refresh", result="error", err=_state["error"])
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return {"result": "error", "why": _state["error"]}
    finally:
        _state.update(running=False, finished=time.time())
        _lock.release()


def _meta(k):
    p = db_path()
    if not os.path.isfile(p):
        return None
    try:
        c = sqlite3.connect(p)
        try:
            r = c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
            return r[0] if r else None
        finally:
            c.close()
    except sqlite3.Error:
        return None


def status() -> dict:
    out = {"enabled": ENABLED, "source": SOURCE, "site": SITE, "repo": REPO_URL, "countries": COUNTRIES,
           "jobs": None, "built_at": None, "capped": False, "per_country": {}, "per_source": {},
           **{k: _state[k] for k in ("running", "started", "finished", "error", "next_at", "rows")}}
    if _meta("schema") == SCHEMA:
        out["jobs"] = int(_meta("rows") or 0)
        b = _meta("built_at")
        out["built_at"] = int(b) if b and b.isdigit() else None
        out["capped"] = _meta("capped") == "1"
        out["generated_at"] = _meta("generated_at")
        for k in ("per_country", "per_source"):
            try:
                out[k] = json.loads(_meta(k) or "{}")
            except ValueError:
                pass
    return out


def _loop():
    delay = max(0, int(os.getenv("JHW_STAPPLY_DELAY_S", "600")))
    _state["next_at"] = time.time() + delay
    time.sleep(delay)
    while ENABLED:
        refresh()
        _state["next_at"] = time.time() + max(3600, EVERY_S)
        time.sleep(max(3600, EVERY_S))


def start_background():
    if ENABLED:
        threading.Thread(target=_loop, name="stapply", daemon=True).start()
    else:
        _log(evt="stapply_refresh", result="disabled", why="JHW_STAPPLY=0 or JHW_BOARDS_SWEEP=0")
