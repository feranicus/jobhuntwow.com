"""Job scouting = two sources, one list (docs/ATS_SEARCH_PLAN.md):
  1. ats_feed  - job-board-aggregator's daily feed, indexed here: instant, ~1M jobs, last 30 days.
  2. ever_jobs - the Ever Jobs sidecar, LIVE: LinkedIn, Indeed, Glassdoor, Google Jobs and 150+
     more, plus the 39 ATS boards when a company is named. Slower (up to ~1 minute), so opt-in.
Same rules for both: nothing older than a month, only http(s) links, a source that fails is named.
The {query,count,jobs,note} shape is the contract the Scout page reads."""
from . import ats_feed, ever_jobs


def search(query: str, location: str = "", remote_only: bool = False, ats=None, limit: int = 50,
           live: bool = False, **filters):
    r = ats_feed.search(query, location, remote_only=remote_only, ats=ats, limit=limit, **filters)
    jobs, notes, total = list(r["jobs"]), ["index: " + r["note"]], r["total"]
    live_info = None
    if live:
        lv = ever_jobs.search(query, location, remote_only=remote_only, company=filters.get("company", ""),
                              include=filters.get("include", ""), exclude=filters.get("exclude", ""),
                              levels=filters.get("levels"), days=filters.get("days"), limit=limit)
        seen = {j["url"] for j in jobs}
        fresh = [j for j in lv["jobs"] if j["url"] not in seen]          # one posting, one row
        jobs += fresh
        total += len(fresh)
        notes.append("live: " + lv["note"])
        live_info = {"ok": lv["ok"], "added": len(fresh), "sources": lv.get("sources", [])}
        jobs.sort(key=lambda j: j.get("posted") or "", reverse=True)
    return {"query": query, "count": len(jobs), "total": total, "jobs": jobs,
            "note": " | ".join(notes), "index": r["index"], "live": live_info}
