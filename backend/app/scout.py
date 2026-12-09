"""Job scouting. Iteration 1 of docs/ATS_SEARCH_PLAN.md: search the ATS index built from
job-board-aggregator's daily feed (ats_feed.py), last 30 days only. The {query,count,jobs,note}
shape is the contract the Scout page reads, so it stays; `total` and `index` are additions.

The old hardcoded SAMPLE jobs are gone on purpose: four invented postings rendered as search
results is the page lying to the person using it."""
from . import ats_feed


def search(query: str, location: str = "", remote_only: bool = False, ats=None, limit: int = 50, **filters):
    r = ats_feed.search(query, location, remote_only=remote_only, ats=ats, limit=limit, **filters)
    return {"query": query, "count": len(r["jobs"]), "total": r["total"], "jobs": r["jobs"],
            "note": r["note"], "index": r["index"]}
