"""Israeli startups -> their own job boards. Source: tensorspace-ai/startup-db (Apache-2.0).

That repository is a COMPANY database (~1,900 profiles - README: 1,925 records - TOML), not a job feed: it has no jobs and
no ATS field. What it has is each company's own `website`. So this module turns companies into
job boards, deterministically, with no model anywhere:

  1. download the repo once per commit (one tarball; the commit SHA is checked first, so an
     unchanged repo costs one small request);
  2. read only the top-level `name`, `website`, `headquarters`, `entity_type` of each profile
     (funds and acquired assets are skipped: an acquired company's website is its BUYER's);
  3. for each company, fetch its home page and up to 3 career links on it, and look for links to
     a job board we can read (the same 12 ATS readers as the boards directory);
  4. a found board is kept ONLY if its ATS's own public endpoint answers for that slug - the
     same read that stores its jobs. A link on a page is a lead, the endpoint is the evidence;
  5. ATS we can SEE but cannot read (Comeet needs a per-company token that only the employer's
     admin holds; Workday, iCIMS, ...) are counted and shown, never guessed at.

Found boards join the daily boards sweep, so their jobs are searched like every other board.
Each company is re-checked every JHW_STARTUPDB_RECHECK_DAYS (30). Off where the boards sweep is
off (the staging twin), or with JHW_STARTUPDB=0."""
from __future__ import annotations

import io
import json
import os
import queue
import re
import tarfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

try:
    from . import ats_feed, boards_sweep
except ImportError:                       # standalone
    import sys as _sys
    _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ats_feed  # noqa: E402
    import boards_sweep  # noqa: E402

REPO = "tensorspace-ai/startup-db"
REPO_URL = "https://github.com/" + REPO
SHA_URL = "https://api.github.com/repos/%s/commits/main" % REPO
TAR_URL = "https://codeload.github.com/%s/tar.gz/%%s" % REPO
SOURCE = "Israeli startups (tensorspace-ai/startup-db, Apache-2.0)"
ENABLED = boards_sweep.ENABLED and os.getenv("JHW_STARTUPDB", "1") != "0"
EVERY_S = int(os.getenv("JHW_STARTUPDB_EVERY_S", str(7 * 24 * 3600)))
RECHECK_DAYS = int(os.getenv("JHW_STARTUPDB_RECHECK_DAYS", "30"))
WORKERS = int(os.getenv("JHW_STARTUPDB_WORKERS", "4"))
TIMEOUT_S = 12
PAGE_CAP = 1_500_000
HTML_UA = {"User-Agent": "Mozilla/5.0 (compatible; jobhw.org job search; open source; +https://jobhw.org)",
           "Accept": "text/html,application/xhtml+xml"}
SKIP_TYPES = ("acquired", "fund", "investor", "redirect", "vc", "accelerator")

_state = {"running": False, "started": 0.0, "finished": 0.0, "total": 0, "done": 0, "found": 0,
          "error": "", "next_at": 0.0, "sha": ""}
_lock = threading.Lock()


def _dir() -> str:
    d = os.getenv("JHW_STARTUPDB_DIR", "") or os.path.join(str(ats_feed.DATA_DIR), "startupdb")
    os.makedirs(d, exist_ok=True)
    return d


def _log(**k):
    ats_feed._log(**k)


def _save(path, obj):
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)
    os.replace(tmp, path)


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


# ------------------------------------------------------------------------------- the profiles
_KV = re.compile(r'^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*"((?:[^"\\]|\\.)*)"\s*$')


def top_level(text: str) -> dict:
    """The profile's top-level basic-string keys. Stdlib only (no tomllib before 3.11): stops at the
    first [table], and never reads a line INSIDE a triple-quoted block - prose can contain `x = "y"`."""
    out, in_block = {}, False
    for line in text.splitlines():
        if in_block:
            if '"""' in line:
                in_block = False
            continue
        if line.startswith("["):
            break
        if line.count('"""') == 1:
            in_block = True
            continue
        m = _KV.match(line)
        if m:
            try:
                out[m.group(1)] = json.loads('"' + m.group(2) + '"')
            except ValueError:
                continue
    return out


def eligible(c: dict) -> bool:
    t = str(c.get("type") or "").lower()
    w = str(c.get("website") or "")
    return w.startswith(("http://", "https://")) and not any(s in t for s in SKIP_TYPES)


def parse_tarball(data: bytes) -> list:
    out = []
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as tf:
        for m in tf.getmembers():
            if not (m.isfile() and "/data/startups/" in m.name and m.name.endswith(".toml")):
                continue
            f = tf.extractfile(m)
            if f is None:
                continue
            d = top_level(f.read(400_000).decode("utf-8", "replace"))
            if not d.get("name"):
                continue
            out.append({"id": m.name.rsplit("/", 1)[-1][:-5], "name": d["name"][:200],
                        "website": (d.get("website") or "").strip()[:300], "hq": d.get("headquarters", "")[:120],
                        "type": d.get("entity_type", "")})
    return out


def load_companies(fetch=None) -> dict:
    """{sha, companies}. One small request when the repo is unchanged; the last copy is kept, so a
    GitHub outage costs freshness, never the list."""
    fetch = fetch or (lambda req: urllib.request.urlopen(req, timeout=120))
    path = os.path.join(_dir(), "companies.json")
    have = _load(path, {"sha": "", "companies": []})
    try:
        with fetch(urllib.request.Request(SHA_URL, headers={"Accept": "application/vnd.github.sha",
                                                            "User-Agent": HTML_UA["User-Agent"]})) as r:
            sha = r.read().decode("ascii", "replace").strip()[:64]
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise ValueError("not a commit sha: %r" % sha[:20])
        if sha == have.get("sha") and have.get("companies"):
            return have
        with fetch(urllib.request.Request(TAR_URL % sha, headers={"User-Agent": HTML_UA["User-Agent"]})) as r:
            comps = parse_tarball(r.read())
        if len(comps) < 50:                                 # a broken download must not empty the list
            raise ValueError("only %d profiles in the tarball" % len(comps))
        have = {"sha": sha, "fetched": int(time.time()), "companies": comps}
        _save(path, have)
        _log(evt="startupdb_repo", result="downloaded", sha=sha[:10], companies=len(comps))
    except Exception as e:
        _log(evt="startupdb_repo", result="error", err="%s: %s" % (type(e).__name__, str(e)[:160]),
             kept=len(have.get("companies") or []))
    return have


# ------------------------------------------------------------------------------- detection
_SLUG = r"([A-Za-z0-9][A-Za-z0-9_.%-]{0,80})"
_SUB = r"([a-z0-9][a-z0-9-]{0,62})"
PATTERNS = [
    ("greenhouse", re.compile(r"greenhouse\.io/embed/job_board(?:/js)?\?for=" + _SLUG, re.I)),
    ("greenhouse", re.compile(r"(?:boards|job-boards)\.greenhouse\.io/(?!embed\b)" + _SLUG, re.I)),
    ("lever", re.compile(r"(?<!eu\.)jobs\.lever\.co/" + _SLUG, re.I)),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/" + _SLUG, re.I)),
    ("workable", re.compile(r"apply\.workable\.com/(?:j/)?" + _SLUG, re.I)),
    ("smartrecruiters", re.compile(r"(?:jobs|careers)\.smartrecruiters\.com/" + _SLUG, re.I)),
    ("recruitee", re.compile(r"//" + _SUB + r"\.recruitee\.com", re.I)),
    ("personio", re.compile(r"//" + _SUB + r"\.jobs\.personio\.(?:de|com)", re.I)),
    ("teamtailor", re.compile(r"//" + _SUB + r"\.teamtailor\.com", re.I)),
    ("bamboohr", re.compile(r"//" + _SUB + r"\.bamboohr\.com", re.I)),
    ("breezy", re.compile(r"//" + _SUB + r"\.breezy\.hr", re.I)),
    ("pinpoint", re.compile(r"//" + _SUB + r"\.pinpointhq\.com", re.I)),
    ("rippling", re.compile(r"ats\.rippling\.com/" + _SLUG, re.I)),
]
# Seen, NOT read: no public unauthenticated board endpoint we can call for them (yet).
OTHER = [
    ("comeet", re.compile(r"comeet\.(?:com|co)/(?:jobs|careers-api)", re.I)),
    ("workday", re.compile(r"\.myworkdayjobs\.com", re.I)),
    ("lever_eu", re.compile(r"jobs\.eu\.lever\.co/", re.I)),
    ("icims", re.compile(r"\.icims\.com", re.I)),
    ("jobvite", re.compile(r"jobs\.jobvite\.com", re.I)),
    ("hibob", re.compile(r"\.careers\.hibob\.com", re.I)),
    ("successfactors", re.compile(r"successfactors\.(?:com|eu)", re.I)),
]
STOP = {"embed", "js", "www", "api", "app", "jobs", "careers", "v1", "static", "assets", "widget",
        "apply", "boards", "job_board", "cdn", "j", "en", "de", "api-docs", "help", "support", "login"}


def detect(html: str) -> tuple:
    """-> ({(ats, slug)}, {other_ats}). PURE."""
    found, other = set(), set()
    for ats, rx in PATTERNS:
        for m in rx.finditer(html or ""):
            slug = urllib.parse.unquote(m.group(1)).strip(".-").split("?")[0]
            if slug and slug.lower() not in STOP:
                found.add((ats, slug if ats not in ("recruitee", "personio", "teamtailor", "bamboohr",
                                                     "breezy", "pinpoint") else slug.lower()))
    for name, rx in OTHER:
        if rx.search(html or ""):
            other.add(name)
    return found, other


_HREF = re.compile(r"""href\s*=\s*["']([^"'#\s]{1,500})["']""", re.I)
_CAREER = re.compile(r"(career|jobs|join[-_]?us|/join\b|positions|open[-_]roles|hiring|work[-_]with[-_]us|vacanc)", re.I)


def career_links(html: str, base: str, limit: int = 3) -> list:
    out = []
    for h in _HREF.findall(html or ""):
        if not _CAREER.search(h) or h.lower().startswith(("mailto:", "javascript:", "tel:")):
            continue
        u = urllib.parse.urljoin(base, h)
        if u.startswith(("http://", "https://")) and u not in out and u.rstrip("/") != base.rstrip("/"):
            out.append(u)
        if len(out) >= limit:
            break
    return out


def _page(url, opener):
    with opener(urllib.request.Request(url, headers=HTML_UA), timeout=TIMEOUT_S) as r:
        return r.read(PAGE_CAP).decode("utf-8", "replace"), (r.geturl() if hasattr(r, "geturl") else url)


def check_company(c: dict, opener=None) -> dict:
    """One company -> {boards:[{ats,slug,jobs:[...]}], other:[...], pages, why}. Never raises."""
    opener = opener or urllib.request.urlopen
    res = {"id": c["id"], "name": c["name"], "website": c["website"], "checked": int(time.time()),
           "boards": [], "other": [], "pages": 0, "why": ""}
    found, other, seen, career_pages = set(), set(), set(), []
    try:
        home, final = _page(c["website"], opener)
        res["pages"] = 1
        f, o = detect(home)
        found |= f
        other |= o
        links = career_links(home, final) or [urllib.parse.urljoin(final, "/careers")]
        for u in links:
            # a link that IS a job board was already read off the page; its endpoint is the test
            if u in seen or any(rx.search(u) for _, rx in PATTERNS + OTHER):
                continue
            seen.add(u)
            try:
                html, final_u = _page(u, opener)
                res["pages"] += 1
                career_pages.append(final_u)
                f, o = detect(html)
                found |= f
                other |= o
            except Exception as e:                    # one dead career link costs that link
                res["why"] = res["why"] or "career page %s: %s" % (u[:80], type(e).__name__)
    except Exception as e:
        res["why"] = "website unreachable: %s" % type(e).__name__
        return res
    # THE ENDPOINT IS THE EVIDENCE: a slug in a link is kept only if its ATS answers for it.
    for ats, slug in sorted(found):
        try:
            jobs = list(boards_sweep.READERS[ats](urllib.parse.quote(slug, safe=""), opener))
            res["boards"].append({"ats": ats, "slug": slug, "jobs": jobs})
        except Exception as e:
            res["why"] = res["why"] or "%s/%s linked but its endpoint refused: %s" % (ats, slug, type(e).__name__)
    # NO ATS BOARD: READ THE COMPANY'S OWN CAREERS PAGE (schema.org JobPosting, jsonld.py).
    if not res["boards"]:
        for u in career_pages[:2]:
            try:
                jobs = list(boards_sweep.READERS["careers"](urllib.parse.quote(u, safe=""), opener))
            except Exception as e:
                res["why"] = res["why"] or "careers page %s: %s" % (u[:80], type(e).__name__)
                continue
            if jobs:
                res["boards"].append({"ats": "careers", "slug": u, "jobs": jobs})
                break
        if not res["boards"] and career_pages and not other:
            other.add("js_careers_page")          # a page we fetched, with no data we can read
    res["other"] = sorted(other)
    if not res["boards"] and not res["other"] and not res["why"]:
        res["why"] = "no job-board link found on %d page(s)" % res["pages"]
    return res


# ------------------------------------------------------------------------------- the run
def found_path() -> str:
    return os.path.join(_dir(), "found.json")


def discovered_rows() -> list:
    """Boards found this way, in boards.csv's row shape - what the daily sweep merges in."""
    rows = []
    for r in (_load(found_path(), {}) or {}).values():
        for b in r.get("boards") or []:
            if b.get("ats") in boards_sweep.READERS and b.get("slug"):
                rows.append({"ats": b["ats"], "slug": b["slug"], "company_name": r.get("name") or b["slug"]})
    return rows


def run(fetch=None, opener=None, force=False) -> dict:
    """One pass. Never raises. Stores each verified board's jobs immediately (no day's wait)."""
    if not _lock.acquire(blocking=False):
        return {"result": "busy"}
    try:
        repo = load_companies(fetch)
        comps = [c for c in repo.get("companies") or [] if eligible(c)]
        found = _load(found_path(), {})
        cutoff = time.time() - RECHECK_DAYS * 86400
        todo = [c for c in comps if force or c["id"] not in found or found[c["id"]].get("checked", 0) < cutoff
                or found[c["id"]].get("website") != c["website"]]
        _state.update(running=True, started=time.time(), total=len(todo), done=0, found=0, error="",
                      sha=str(repo.get("sha", ""))[:10])
        _log(evt="startupdb_run", phase="start", companies=len(comps), todo=len(todo))
        q_in, q_out = queue.Queue(), queue.Queue()
        for c in todo:
            q_in.put(c)

        def worker():
            while True:
                try:
                    c = q_in.get_nowait()
                except queue.Empty:
                    return
                q_out.put(check_company(c, opener))

        threads = [threading.Thread(target=worker, daemon=True) for _ in range(max(1, WORKERS))]
        for t in threads:
            t.start()
        today = time.strftime("%Y-%m-%d", time.gmtime())
        con = boards_sweep._con()
        try:
            n = 0
            while any(t.is_alive() for t in threads) or not q_out.empty():
                try:
                    r = q_out.get(timeout=1)
                except queue.Empty:
                    continue
                for b in r["boards"]:
                    boards_sweep._write(con, b["ats"], b["slug"], r["name"], "live" if b["jobs"] else "empty",
                                        b["jobs"], today)
                    _state["found"] += 1
                found[r["id"]] = {k: v for k, v in r.items() if k != "boards"}
                found[r["id"]]["boards"] = [{"ats": b["ats"], "slug": b["slug"], "jobs": len(b["jobs"])}
                                            for b in r["boards"]]
                _state["done"] += 1
                n += 1
                if n % 25 == 0:
                    con.commit()
                    _save(found_path(), found)
            con.commit()
        finally:
            con.close()
            _save(found_path(), found)
        out = {"result": "done", "checked": len(todo), "boards": _state["found"]}
        _log(evt="startupdb_run", phase="done", **out)
        return out
    except Exception as e:
        _state["error"] = "%s: %s" % (type(e).__name__, str(e)[:200])
        _log(evt="startupdb_run", result="error", err=_state["error"])
        return {"result": "error", "why": _state["error"]}
    finally:
        _state.update(running=False, finished=time.time())
        _lock.release()


def status() -> dict:
    repo = _load(os.path.join(_dir(), "companies.json"), {})
    comps = repo.get("companies") or []
    found = _load(found_path(), {})
    per_ats, other = {}, {}
    with_board = 0
    for r in found.values():
        if r.get("boards"):
            with_board += 1
        for b in r.get("boards") or []:
            per_ats[b["ats"]] = per_ats.get(b["ats"], 0) + 1
        for o in r.get("other") or []:
            other[o] = other.get(o, 0) + 1
    return {"enabled": ENABLED, "source": SOURCE, "repo": REPO_URL, "sha": (repo.get("sha") or "")[:10],
            "companies": len(comps), "eligible": sum(1 for c in comps if eligible(c)), "checked": len(found),
            "with_board": with_board, "boards_per_ats": per_ats, "seen_not_read": other,
            "last_checked": max((r.get("checked", 0) for r in found.values()), default=0) or None,
            **{k: _state[k] for k in ("running", "started", "finished", "total", "done", "found", "error", "next_at")}}


def _loop():
    delay = max(0, int(os.getenv("JHW_STARTUPDB_DELAY_S", "900")))
    _state["next_at"] = time.time() + delay
    time.sleep(delay)
    while ENABLED:
        run()
        _state["next_at"] = time.time() + max(3600, EVERY_S)
        time.sleep(max(3600, EVERY_S))


def start_background():
    if ENABLED:
        threading.Thread(target=_loop, name="startup_db", daemon=True).start()
    else:
        _log(evt="startupdb_run", result="disabled", why="JHW_STARTUPDB=0 or JHW_BOARDS_SWEEP=0")
