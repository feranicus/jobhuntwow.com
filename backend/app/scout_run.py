"""A Job Scout search as a RUN: a live log, a progress bar, Stop, and Continue.

Why a run and not one request: the live half (Ever Jobs) is a fan-out to 160+ boards that can take
minutes, and one blocking POST showed nothing until it ended - and Ever Jobs DISCARDS a whole result
when the client disconnects (README, Streaming NDJSON). So the boards are searched in CHUNKS of
CHUNK boards, each one its own NDJSON stream, 2 at a time:
  * every chunk that finishes is KEPT, so Stop loses at most the chunks in flight;
  * the log names each chunk's boards, its progress lines, and per board: jobs, kept, or why not;
  * after BUDGET_S no new chunk is started; the run ends with the boards still unsearched, and
    Continue searches exactly those, with a fresh budget.
The daily index is searched first and is instant. Same filters as everywhere: every word of the
title, the place (or open to it), last 30 days, http(s) links only.

State is in memory (a search is not a record), owner-checked, capped in count and age."""
from __future__ import annotations

import datetime as _dt
import json
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait as _wait_futs

from . import ats_feed, engagement, ever_jobs, runlog

BUDGET_S = int(os.getenv("JHW_SCOUT_BUDGET_S", "180"))        # 3 minutes, then ask the person
CHUNK = int(os.getenv("JHW_SCOUT_CHUNK", "8"))                 # boards per NDJSON stream
PARALLEL = int(os.getenv("JHW_SCOUT_PARALLEL", "2"))           # streams at once (sidecar has 1 GB)
PER_BOARD = int(os.getenv("JHW_SCOUT_PER_BOARD", "1000"))      # resultsWanted, per board
READ_TIMEOUT_S = int(os.getenv("JHW_SCOUT_READ_TIMEOUT_S", "45"))  # progress lines come every ~10 s
MAX_RUNS = 30
_runs: dict = {}
_lock = threading.Lock()


def _log(**k):
    try:
        print(json.dumps(k), flush=True)
    except Exception as e:
        print("scout_run log failed: %s" % type(e).__name__, flush=True)


def _chunks(boards):
    return [boards[i:i + CHUNK] for i in range(0, len(boards), CHUNK)]


def _stream(body, should_stop, opener=None):
    """Yield parsed NDJSON lines from the sidecar. Closing early is how Stop works."""
    req = urllib.request.Request(ever_jobs._url() + "/api/jobs/search?format=ndjson",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json",
                                          "x-api-key": ever_jobs._key()}, method="POST")
    r = (opener or urllib.request.urlopen)(req, timeout=READ_TIMEOUT_S)
    try:
        for raw in r:
            if should_stop():
                return
            raw = raw.strip()
            if raw:
                try:
                    yield json.loads(raw)
                except ValueError:
                    continue
    finally:
        try:
            r.close()
        except Exception as e:
            _log(evt="scout_stream_close_error", err=type(e).__name__)


def _body(p, boards, ats=False):
    max_days = ats_feed.MAX_AGE_DAYS if not p.get("days") else max(1, min(int(p["days"]), ats_feed.MAX_AGE_DAYS))
    # NO TITLE BUT INCLUDE WORDS -> ASK THE BOARDS FOR THEM. With searchTerm empty Ever Jobs runs in
    # LIST mode: every board returns its newest jobs of ANY kind, and our "include" filter then
    # throws almost all of them away (2026-12-09: "cloud" -> 2,620 found, 145 kept). The first
    # include word becomes the search term; the ANY-of-include filter still runs on what comes back.
    term = str(p.get("query") or "").strip() or (ats_feed._kw(p.get("include")) or [""])[0]
    b = {"searchTerm": term or None, "resultsWanted": PER_BOARD,
         "hoursOld": max_days * 24, "descriptionFormat": "plain", "siteType": list(boards)}
    if str(p.get("location") or "").strip():
        b["location"] = p["location"].strip()
    if p.get("remote_only"):
        b["isRemote"] = True
    if ats and str(p.get("company") or "").strip():
        b["companySlug"] = p["company"].strip().lower().replace(" ", "")
    ex = ats_feed._kw(p.get("exclude"))
    if ex:
        b["excludeTitleTerms"] = ex
    # CONTRACT SEARCH ASKS THE BOARD'S OWN FILTER (2026-12-18): LinkedIn/Indeed's "Contract" job type is
    # exactly what a contract desk ticks. Boards without the filter ignore it, and OUR classifier
    # (engagement.py) still judges every listing that comes back - the board's label is one signal.
    # Not for fixed-term: the boards' "contract" type is not "temporary employment".
    if engagement.mode(p.get("engagement")) in ("contract", "freelance", "interim", "contract_to_hire"):
        b["jobType"] = "contract"
    return b, max_days


# Why a found job was not kept, in words the log can show.
WHY = {"title": "title lacks your words", "include": "no include word in the title",
       "exclude": "an exclude word in the title", "level": "other experience level", "place": "outside the location",
       "not_remote": "not remote", "too_old": "older than the date window", "undated": "no date",
       "no_url_or_title": "no link", "engagement": "other engagement type (contract / permanent)"}


def engagement_drop(job, p) -> str:
    """'' to keep, or 'engagement'. Index rows carry only a title, so they are classified HERE from it -
    always, so every row can show its badge, filtered only when an engagement was chosen."""
    if not isinstance(job.get("engagement"), dict):
        job["engagement"] = engagement.small(engagement.classify(job.get("role") or job.get("title") or ""))
    if engagement.mode(p.get("engagement")) == "any":
        return ""
    return engagement.matches(job["engagement"], p.get("engagement"), bool(p.get("engagement_unknown")))


def _drop(run, ps, why):
    run["dropped"][why] = run["dropped"].get(why, 0) + 1
    ps["why"][why] = ps["why"].get(why, 0) + 1


def _run_chunk(run, boards, ats, opener=None):
    rid, p = run["id"], run["params"]
    body, max_days = _body(p, boards, ats)
    cutoff = (_dt.datetime.now(_dt.timezone.utc).date() - _dt.timedelta(days=max_days)).isoformat()
    tag = ", ".join(boards)
    runlog.line(rid, "[live] -> asking %s (up to %d each)" % (tag, PER_BOARD))
    per = {b: {"got": 0, "kept": 0, "why": {}} for b in boards}
    end, n_lines = None, 0
    t0 = time.monotonic()
    try:
        for ln in _stream(body, lambda: run["stop"], opener):
            n_lines += 1
            t = ln.get("type")
            if t == "progress" and not ln.get("sourcesTotal"):
                continue                       # the 0/0 header line says nothing
            if t == "progress":
                runlog.line(rid, "[live]    %s: %s/%s boards done, %s jobs so far (%ds)" % (
                    boards[0] + ("+%d" % (len(boards) - 1) if len(boards) > 1 else ""),
                    ln.get("sourcesDone"), ln.get("sourcesTotal"), ln.get("jobs"),
                    int(time.monotonic() - t0)))
            elif t == "job":
                j = ln.get("data") or {}
                site = str(j.get("site") or j.get("atsType") or "?")
                ps = per.setdefault(site, {"got": 0, "kept": 0, "why": {}})
                ps["got"] += 1
                job, why = ever_jobs.to_job(j, cutoff)
                if job is None:
                    _drop(run, ps, why)
                    continue
                if p.get("remote_only") and not job["remote"]:
                    _drop(run, ps, "not_remote")
                    continue
                why = ever_jobs._keep(job, p.get("include"), p.get("exclude"), p.get("levels"),
                                      p.get("location"), p.get("query")) or engagement_drop(job, p)
                if why:
                    _drop(run, ps, why)
                    continue
                with _lock:
                    if job["url"] not in run["jobs"]:
                        run["jobs"][job["url"]] = job
                        per[site]["kept"] += 1
            elif t == "end":
                end = ln
            elif t == "error":
                runlog.line(rid, "[live] !! %s: the search failed mid-stream: %s" % (tag, str(ln.get("message"))[:200]))
    except urllib.error.HTTPError as e:
        runlog.line(rid, "[live] !! %s: HTTP %d%s" % (tag, e.code, " (key refused)" if e.code in (401, 403) else ""))
        return
    except Exception as e:
        alive = ever_jobs._health()
        runlog.line(rid, "[live] !! %s: %s after %ds - %s" % (
            tag, type(e).__name__, int(time.monotonic() - t0),
            "the Ever Jobs service is down or restarting" if alive is False else "the service is up; this stream was cut"))
        return
    if run["stop"] and end is None:
        # Not lost: put back, so Continue searches it. Ever Jobs discards a cut stream.
        with _lock:
            run["requeue"].append((boards, ats))
        runlog.line(rid, "[live] stopped: %s abandoned in flight - kept for Continue" % tag)
        return
    probs = {str(x.get("site")): str(x.get("reason")) for x in ((end or {}).get("problemSources") or [])
             if isinstance(x, dict)}
    for b in boards:
        s = per.get(b, {"got": 0, "kept": 0, "why": {}})
        why = probs.get(b, "")
        top = sorted(s["why"].items(), key=lambda kv: -kv[1])[:3]
        dropped = ("  dropped: " + ", ".join("%s %d" % (WHY.get(k, k), n) for k, n in top)) if top else ""
        runlog.line(rid, "[live]    %-18s %4d found, %4d kept%s%s" % (b, s["got"], s["kept"],
                    ("  - " + why) if why else "", dropped))
    if end is None:
        runlog.line(rid, "[live] !! %s: the stream ended without its 'end' line - treated as incomplete" % tag)
    elif end.get("complete") is False:
        runlog.line(rid, "[live] !! %s: incomplete (%s), %s board(s) never ran" % (tag, end.get("stopReason"), end.get("sourcesSkipped")))
    with _lock:
        run["boards_done"] += len(boards)


def _work(run, opener=None):
    rid, p = run["id"], run["params"]
    t0 = time.monotonic()
    try:
        if not run["index_done"]:
            runlog.progress(rid, 2, "searching the daily ATS index")
            r = ats_feed.search(p.get("query", ""), p.get("location", ""), remote_only=p.get("remote_only"),
                                ats=p.get("ats") or None, limit=1000, company=p.get("company", ""),
                                include=p.get("include", ""), exclude=p.get("exclude", ""),
                                levels=p.get("levels"), days=p.get("days"),
                                hide_recruiters=p.get("hide_recruiters"), translate=p.get("translate", True))
            n_eng = 0
            with _lock:
                for j in r.get("jobs") or []:
                    if engagement_drop(j, p):
                        n_eng += 1
                        run["dropped"]["engagement"] = run["dropped"].get("engagement", 0) + 1
                        continue
                    run["jobs"].setdefault(j["url"], j)
            run["index_total"] = r.get("total", 0)
            runlog.line(rid, "[index] " + str(r.get("note")))
            md = engagement.mode(p.get("engagement"))
            if md != "any":
                runlog.line(rid, "[engagement] %s: %d index job(s) kept, %d dropped - the index has TITLES only, so a "
                                 "contract is found when its title says so%s" % (
                                     engagement.MODES[md][0], len(r.get("jobs") or []) - n_eng, n_eng,
                                     "; jobs that don't say are kept (checked again from the full posting)"
                                     if p.get("engagement_unknown") and md != "permanent" else ""))
                if md in ("contract", "freelance", "interim", "contract_to_hire") and p.get("live"):
                    runlog.line(rid, "[engagement] live boards are asked for their own 'Contract' job type, and every "
                                     "listing is judged again from its description, rate and duration")
            tv = r.get("title_variants")
            if tv:
                runlog.line(rid, "[title] " + tv["searched"])
                runlog.line(rid, "[title] of the %d job(s) returned, matched by: %s" % (
                    len(r.get("jobs") or []), ", ".join("%s %d" % kv for kv in tv["matched"]) or "none"))
            run["index_done"] = True
        if not p.get("live"):
            return
        if not ever_jobs._key():
            runlog.line(rid, "[live] not configured on this server (no EVER_JOBS_API_KEY) - index only")
            return
        todo = list(run["todo"])
        total = run["boards_total"]
        runlog.line(rid, "[live] %d board(s) to search in chunks of %d, %d at a time, budget %ds" % (
            sum(len(c[0]) for c in todo), CHUNK, PARALLEL, BUDGET_S))
        futs = {}
        with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
            while todo or futs:
                while todo and len(futs) < PARALLEL and not run["stop"] and time.monotonic() - t0 < BUDGET_S:
                    boards, ats = todo.pop(0)
                    futs[pool.submit(_run_chunk, run, boards, ats, opener)] = (boards, ats)
                if not futs:
                    break
                done = [f for f in futs if f.done()]
                for f in done:
                    futs.pop(f)
                with _lock:
                    run["todo"] = list(todo)
                pct = 5 + int(90 * run["boards_done"] / max(1, total))
                key = (run["boards_done"], len(run["jobs"]))
                if key != run.get("_last") or time.monotonic() - run.get("_last_t", 0) >= 15:
                    run["_last"], run["_last_t"] = key, time.monotonic()
                    runlog.progress(rid, min(pct, 95), "%d/%d boards searched, %d jobs kept, %ds" % (
                        run["boards_done"], total, len(run["jobs"]), int(time.monotonic() - t0)))
                # Wake the moment a chunk finishes (or Stop is pressed mid-chunk) instead of a blind
                # 1 s nap per tick: the nap made Stop take 5-6 s and the Stop test a coin flip.
                if futs:
                    _wait_futs(list(futs), timeout=0.25, return_when=FIRST_COMPLETED)
        with _lock:
            todo = run["requeue"] + todo
            run["requeue"] = []
            run["todo"] = list(todo)
        if todo and not run["stop"]:
            runlog.line(rid, "[live] budget of %ds reached: %d board(s) not searched yet - Continue to search them"
                        % (BUDGET_S, sum(len(c[0]) for c in todo)))
    except Exception as e:
        runlog.line(rid, "!! the search failed: %s: %s" % (type(e).__name__, str(e)[:200]))
        _log(evt="scout_run_error", err="%s: %s" % (type(e).__name__, str(e)[:200]))
    finally:
        left = sum(len(c[0]) for c in run["todo"])
        if run["dropped"]:
            runlog.line(rid, "[summary] live jobs found but not kept: " + ", ".join(
                "%s %d" % (WHY.get(k, k), n) for k, n in sorted(run["dropped"].items(), key=lambda kv: -kv[1])))
        if p.get("remote_only"):
            runlog.line(rid, "[summary] 'Remote only' keeps only jobs the source MARKS remote - many boards never mark it; untick it to see the rest")
        run["running"] = False
        msg = ("stopped by you" if run["stop"] else "finished") + ": %d jobs, %d board(s) left" % (len(run["jobs"]), left)
        runlog.done(rid, msg)
        _log(evt="scout_run", run=rid, jobs=len(run["jobs"]), boards_done=run["boards_done"], left=left,
             stopped=run["stop"], s=int(time.monotonic() - t0), user=run["owner"])


def start(owner: str, params: dict, opener=None, wait=False) -> str:
    rid = "scout-" + uuid.uuid4().hex[:12]
    company = str(params.get("company") or "").strip()
    todo = [(c, False) for c in _chunks(ever_jobs.SITES_SEARCH + ever_jobs.SITES_COMPANY)]
    if company:   # the ATS boards need a company (Ever Jobs skips them without companySlug)
        todo += [(c, True) for c in _chunks(ever_jobs.SITES_ATS)]
    run = {"id": rid, "owner": owner, "params": dict(params), "jobs": {}, "dropped": {}, "todo": todo,
           "boards_total": sum(len(c[0]) for c in todo), "boards_done": 0, "index_done": False,
           "index_total": 0, "requeue": [], "stop": False, "running": True, "started": time.time()}
    with _lock:
        if len(_runs) >= MAX_RUNS:
            for k in sorted(_runs, key=lambda k: _runs[k]["started"])[:len(_runs) - MAX_RUNS + 1]:
                _runs.pop(k, None)
        _runs[rid] = run
    runlog.start(rid, owner, "JOB SCOUT: %r" % str(params.get("query") or ""))
    th = threading.Thread(target=_work, args=(run, opener), daemon=True)
    th.start()
    if wait:
        th.join()
    return rid


def latest(owner: str) -> dict:
    """This user's most recent search, so the page can come back to it after he navigated away or
    reloaded: the run keeps going on the server whatever the browser does. Owner-checked."""
    with _lock:
        mine = [r for r in _runs.values() if r["owner"] == owner]
    if not mine:
        return {"known": False}
    r = max(mine, key=lambda r: r["started"])
    return {"known": True, "run_id": r["id"], "params": dict(r["params"]), "running": r["running"],
            "started": int(r["started"])}


def _get(rid, owner):
    r = _runs.get(str(rid))
    return r if r and r["owner"] == owner else None


def stop(rid, owner) -> bool:
    r = _get(rid, owner)
    if r:
        r["stop"] = True
        runlog.line(rid, "[you] Stop pressed - finishing with what has been found")
    return bool(r)


def resume(rid, owner, opener=None, wait=False) -> bool:
    r = _get(rid, owner)
    if not r or r["running"] or not r["todo"]:
        return False
    r["stop"], r["running"] = False, True
    with runlog._lock:
        x = runlog._runs.get(rid)
        if x:
            x["done"] = False
    runlog.line(rid, "[you] Continue pressed - searching the remaining boards for another %ds" % BUDGET_S)
    th = threading.Thread(target=_work, args=(r, opener), daemon=True)
    th.start()
    if wait:
        th.join()
    return True


def state(rid, owner, after=0) -> dict:
    lines, nxt, st = runlog.read(rid, after, owner=owner)
    r = _get(rid, owner)
    if not r:
        return {"lines": lines, "next": nxt, "known": False}
    return {"lines": lines, "next": nxt, **st, "running": r["running"], "jobs": len(r["jobs"]),
            "index_total": r["index_total"], "boards_done": r["boards_done"],
            "boards_total": r["boards_total"], "boards_left": sum(len(c[0]) for c in r["todo"]),
            "dropped": dict(r["dropped"])}


def results(rid, owner) -> dict:
    r = _get(rid, owner)
    if not r:
        return {"known": False, "jobs": []}
    jobs = sorted(r["jobs"].values(), key=lambda j: j.get("posted") or "", reverse=True)
    kinds = {}
    for j in jobs:
        k = str((j.get("engagement") or {}).get("kind") or "unknown")
        kinds[k] = kinds.get(k, 0) + 1
    return {"known": True, "jobs": jobs, "count": len(jobs), "engagement_counts": kinds, "index_total": r["index_total"],
            "boards_done": r["boards_done"], "boards_left": sum(len(c[0]) for c in r["todo"]),
            "dropped": dict(r["dropped"]), "running": r["running"]}
