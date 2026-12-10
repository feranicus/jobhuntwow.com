"""Job Scout's DATA STATUS - one always-visible answer to "how fresh is what I am searching?".

Per source (the daily index, the boards directory, live search) and per ATS inside the directory:
when it was last updated, whether it is updating NOW, how far along (%), and an ETA.

Every number is MEASURED from the store on disk or the updater's in-memory counters. When a value
cannot be read it is None with a reason - never a zero (a broken read and an empty store look alike).
"""
import os
import sqlite3
import time

from . import ats_feed, boards_sweep, ever_jobs, stapply, startup_db, techmap

_HEALTH = {"at": 0.0, "ok": None}


def eta_s(done, total, elapsed):
    """Seconds left at the rate measured so far, or None when there is no rate yet. Pure."""
    try:
        done, total, elapsed = float(done), float(total), float(elapsed)
    except (TypeError, ValueError):
        return None
    if done <= 0 or total <= 0 or elapsed <= 0 or done >= total:
        return 0 if total > 0 and done >= total else None
    return int(elapsed * (total - done) / done)


def pct(done, total):
    try:
        done, total = float(done), float(total)
    except (TypeError, ValueError):
        return None
    if total <= 0:
        return None
    return round(min(100.0, max(0.0, 100.0 * done / total)), 1)


def _index(now):
    st = ats_feed._state
    out = {"key": "index", "name": "Daily ATS index (job-board-aggregator)", "enabled": ats_feed.ENABLED,
           "state": "off" if not ats_feed.ENABLED else "updating" if st.get("building") else "ready",
           "jobs": None, "updated_at": None, "feed_date": None, "checked_at": st.get("checked_at") or None,
           "next_at": st.get("next_at") or None, "pct": None, "eta_s": None, "error": st.get("error") or "",
           "progress": st.get("progress") or ""}
    if st.get("building"):
        done, total = st.get("done") or 0, st.get("total") or 0
        out["pct"] = pct(done, total)
        out["eta_s"] = eta_s(done, total, now - (st.get("checked_at") or now))
    p = ats_feed.db_path()
    if not os.path.isfile(p):
        if out["state"] == "ready":
            out["state"] = "empty"
        out["why"] = "no index on disk yet"
        return out
    try:
        con = sqlite3.connect(p)
        try:
            m = dict(con.execute("SELECT k, v FROM meta").fetchall())
        finally:
            con.close()
        if m.get("schema") != ats_feed.SCHEMA:
            out["why"] = "the index on disk is from an older version and is being rebuilt"
        else:
            out["jobs"] = int(m.get("jobs") or 0)
            out["feed_date"] = m.get("last_updated")
            out["updated_at"] = int(m["built_at"]) if str(m.get("built_at") or "").isdigit() else None
    except sqlite3.Error as e:
        out["why"] = "could not read the index: %s" % type(e).__name__
    if out["error"] and out["state"] == "ready":
        out["state"] = "error"
    return out


def _boards(now):
    st = boards_sweep._state
    running = bool(st.get("running"))
    out = {"key": "boards", "name": "ATS boards directory (storesignal, 12 ATS)", "enabled": boards_sweep.ENABLED,
           "state": "off" if not boards_sweep.ENABLED else "updating" if running else "ready",
           "jobs": None, "boards": None, "live": None, "updated_at": st.get("finished") or None,
           "swept": None, "started_at": st.get("started") or None, "next_at": st.get("next_at") or None,
           "pct": None, "eta_s": None, "error": st.get("error") or "", "per_ats": []}
    mem = st.get("per_ats") or {}
    db = {}
    p = boards_sweep.db_path()
    if os.path.isfile(p):
        try:
            c = sqlite3.connect(p, timeout=5)
            try:
                # techmap's rows share this file but are their own source (own row below)
                out["jobs"] = c.execute("SELECT COUNT(*) FROM jobs WHERE slug NOT LIKE 'techmap:%'").fetchone()[0]
                out["boards"] = c.execute("SELECT COUNT(*) FROM boards WHERE slug NOT LIKE 'techmap:%'").fetchone()[0]
                out["live"] = c.execute("SELECT COUNT(*) FROM boards WHERE status='live' AND slug NOT LIKE 'techmap:%'").fetchone()[0]
                r = c.execute("SELECT v FROM meta WHERE k='swept'").fetchone()
                out["swept"] = r[0] if r else None
                for a, b, j, lv, ck in c.execute(
                        "SELECT ats, COUNT(*), COALESCE(SUM(jobs),0), SUM(status='live'), MAX(checked) "
                        "FROM boards WHERE slug NOT LIKE 'techmap:%' GROUP BY ats"):
                    db[a] = {"stored_boards": b, "jobs": j, "live": lv or 0, "last_checked": ck}
            finally:
                c.close()
        except sqlite3.Error as e:
            out["why"] = "could not read the directory store: %s" % type(e).__name__
    elif out["state"] == "ready":
        out["state"] = "waiting"
        out["why"] = "the first sweep has not started yet"
    elapsed = now - (st.get("started") or now)
    T = D = 0
    for a in sorted(set(mem) | set(db)):
        m, d = mem.get(a) or {}, db.get(a) or {}
        total = int(m.get("boards") or 0)
        done = int(m.get("done") or 0) + int(m.get("skipped") or 0)
        T, D = T + total, D + done
        row = {"ats": a, "jobs": d.get("jobs"), "live": d.get("live"), "stored_boards": d.get("stored_boards"),
               "last_checked": d.get("last_checked"), "boards": total or None, "done": done if total else None,
               "errors": m.get("errors"), "skipped": m.get("skipped"),
               "state": "updating" if running and total and done < total else
                        "rate_limited" if m.get("skipped") else "done" if total and done >= total else "idle"}
        if running and total:
            row["pct"] = pct(done, total)
            row["eta_s"] = eta_s(done, total, elapsed)
        out["per_ats"].append(row)
    out["per_ats"].sort(key=lambda r: -(r["jobs"] or 0))
    # "READY" MUST SAY WHAT IT MEANS (2026-12-10: he read "idle" as "not searched"). Every search
    # reads ALL of these stored jobs; this row is about the once-a-day REFRESH of the store.
    if out["state"] == "ready" and out["jobs"] is not None:
        out["why"] = ("every search reads all %s stored jobs; 'live' = boards with at least one open job. "
                      "The store is refreshed by a daily sweep of every board" % format(out["jobs"], ","))
    if running:
        out["pct"] = pct(D, T)
        out["eta_s"] = eta_s(D, T, elapsed)
        out["done"], out["total"] = D, T
    return out


def _startups(now):
    st = startup_db.status()
    running = bool(st.get("running"))
    out = {"key": "startups", "name": "Israeli startups (tensorspace startup-db)", "enabled": st["enabled"],
           "state": "off" if not st["enabled"] else "updating" if running else
                    "ready" if st["checked"] else "waiting",
           "jobs": None, "updated_at": st.get("finished") or st.get("last_checked"),
           "next_at": st.get("next_at") or None, "pct": None, "eta_s": None, "error": st.get("error") or ""}
    rows = {(r["ats"], r["slug"]) for r in startup_db.discovered_rows()}
    p = boards_sweep.db_path()
    if rows and os.path.isfile(p):
        try:
            c = sqlite3.connect(p, timeout=5)
            try:
                out["jobs"] = sum(n or 0 for a, s, n in c.execute("SELECT ats, slug, jobs FROM boards")
                                  if (a, s) in rows)
            finally:
                c.close()
        except sqlite3.Error as e:
            out["why"] = "could not read the directory store: %s" % type(e).__name__
    other = st.get("seen_not_read") or {}
    out["detail"] = ("%d companies, %d checked, %d with a job board we read (%d boards)%s" % (
        st["eligible"], st["checked"], st["with_board"], len(rows),
        ("; seen but not readable: " + ", ".join("%s %d" % kv for kv in sorted(other.items(), key=lambda x: -x[1])))
        if other else ""))
    if not out.get("why"):
        out["why"] = "company websites -> their own ATS boards, verified; their jobs are searched with the boards directory"
    if running:
        out["pct"] = pct(st["done"], st["total"])
        out["eta_s"] = eta_s(st["done"], st["total"], now - (st.get("started") or now))
        out["done"], out["total"] = st["done"], st["total"]
    return out


def _techmap(now):
    st = techmap.status()
    return {"key": "techmap", "name": "Israeli tech map (mluggy/techmap)", "enabled": st["enabled"],
            "state": "off" if not st["enabled"] else "updating" if st.get("running") else
                     "error" if st.get("error") and not st.get("jobs") else "ready" if st.get("jobs") else "waiting",
            "jobs": st.get("jobs"), "updated_at": st.get("finished") or None, "next_at": st.get("next_at") or None,
            "feed_date": st.get("newest"), "pct": None, "eta_s": None, "error": st.get("error") or "",
            "detail": ("%s companies; Comeet, LinkedIn, Greenhouse, Lever and Breezy jobs, rebuilt daily by its author"
                       % (st.get("companies") if st.get("companies") is not None else "-")
                       + "; checked every %d days, only changed files downloaded" % max(1, techmap.EVERY_S // 86400)),
            "why": st.get("why") or "",
            "per_file": st.get("per_file") or [],
            **({"pct": pct(st.get("done"), st.get("total")), "done": st.get("done"), "total": st.get("total")}
               if st.get("running") else {})}


def _stapply(now):
    st = stapply.status()
    running = bool(st.get("running"))
    state = ("off" if not st["enabled"] else "updating" if running else
             "error" if st.get("error") and st.get("jobs") is None else "ready" if st.get("jobs") is not None else "waiting")
    pc = st.get("per_country") or {}
    ps = st.get("per_source") or {}
    detail = "%d countries: %s" % (len(st["countries"]), ", ".join(st["countries"]))
    if st.get("capped"):
        detail += "; ROW CAP HIT - jobs beyond JHW_STAPPLY_MAX_ROWS were not stored"
    if running:
        detail += "; %s rows written so far" % format(st.get("rows") or 0, ",")
    return {"key": "stapply", "name": "Stapply dataset (EU, Israel, CH, NO, IS, LI, UK)", "enabled": st["enabled"],
            "state": state, "jobs": st.get("jobs"), "updated_at": st.get("built_at"),
            "feed_date": (st.get("generated_at") or "")[:16] or None, "next_at": st.get("next_at") or None,
            "pct": None, "eta_s": None, "error": st.get("error") or "", "detail": detail,
            "why": "one 5 GB Parquet file read over HTTP - only these countries' rows and the columns we keep",
            "per_country": sorted(({"country": k, "jobs": v} for k, v in pc.items()), key=lambda r: -r["jobs"]),
            "per_source": sorted(({"source": k, "jobs": v} for k, v in ps.items()), key=lambda r: -r["jobs"])}


def _live(now, health=None):
    configured = bool(ever_jobs._key())
    if configured and now - _HEALTH["at"] > 60:
        _HEALTH.update(at=now, ok=(health or ever_jobs._health)())
    ok = _HEALTH["ok"] if configured else None
    return {"key": "live", "name": "Live search (Ever Jobs)", "enabled": configured,
            "state": "off" if not configured else "ready" if ok else "down" if ok is False else "unknown",
            "updated_at": None, "checked_at": _HEALTH["at"] or None,
            "why": "nothing is stored: it is asked at the moment you search with 'Also search live'",
            "boards": len(ever_jobs.SITES_SEARCH) + len(ever_jobs.SITES_COMPANY)}


def snapshot(health=None) -> dict:
    """Never raises: one source failing to report costs that source's row, not the card."""
    now = time.time()
    out = {"now": int(now), "sources": []}
    for fn in (_index, _boards, _startups, _techmap, _stapply, lambda t: _live(t, health)):
        try:
            out["sources"].append(fn(now))
        except Exception as e:
            out["sources"].append({"key": "?", "state": "error",
                                   "why": "status unreadable: %s: %s" % (type(e).__name__, str(e)[:120])})
    out["updating"] = any(s.get("state") == "updating" for s in out["sources"])
    return out
