"""Job scouting = two sources, one list (docs/ATS_SEARCH_PLAN.md):
  1. ats_feed  - job-board-aggregator's daily feed, indexed here: instant, ~1M jobs, last 30 days.
  2. ever_jobs - the Ever Jobs sidecar, LIVE: LinkedIn, Indeed, Glassdoor, Google Jobs and 150+
     more, plus the 39 ATS boards when a company is named. Slower (up to ~1 minute), so opt-in.
Same rules for both: nothing older than a month, only http(s) links, a source that fails is named.
The {query,count,jobs,note} shape is the contract the Scout page reads."""
from . import ats_feed, boards_sweep, ever_jobs, scout_run, stapply, startup_db, techmap


def sources() -> dict:
    """Where Job Scout's jobs come from, said plainly - for the Sources panel. The index half is
    MEASURED from the database on disk; the live half is Ever Jobs' own list at the pinned commit."""
    st = ats_feed.status()
    return {
        "index": {
            "name": "job-board-aggregator (Riley Dorrington)",
            "repos": ["https://github.com/Riley-Dorrington/job-board-aggregator",
                      "https://github.com/Riley-Dorrington/job-board-data"],
            "how": "a daily GitHub Actions scrape of ~20,000 companies' public ATS job boards, "
                   "published as gzip chunks; we download it once a day and index it here",
            "limits": ["updated once a day, so a posting from this morning may not be in it yet",
                       "nine ATS only: Greenhouse, Lever, Ashby, BambooHR, iCIMS, Paylocity, Workday, "
                       "Join, Workable - LinkedIn/Indeed are NOT in it",
                       "only companies its harvester discovered (Common Crawl), not every employer",
                       "jobs older than 30 days are pruned upstream, and we drop undated ones",
                       "the code is MIT; its company lists are CC BY-NC 4.0 (non-commercial)"],
            "loaded": st.get("loaded"), "jobs": st.get("jobs"), "feed_date": st.get("version"),
            "per_ats": ats_feed.ats_counts(),
        },
        "boards": {
            "name": "ATS boards directory (storesignalhq/ats-job-boards, CC BY 4.0)",
            "repos": ["https://github.com/storesignalhq/ats-job-boards"],
            "how": "31,647 company job boards on 12 ATS (Greenhouse, Lever, Ashby, Workable, "
                   "SmartRecruiters, Recruitee, Personio, Teamtailor, BambooHR, Breezy, Pinpoint, "
                   "Rippling), each verified by them; we read every board's own public endpoint "
                   "once a day, one request per second per ATS",
            "limits": ["BambooHR, Pinpoint and Rippling publish no date: their jobs show the day we "
                       "first saw them ('seen since'), never a made-up posting date",
                       "the directory is refreshed about monthly upstream; new companies arrive then",
                       "SmartRecruiters is read up to 1,000 jobs per company"],
            **{k: v for k, v in boards_sweep.status().items() if k in ("jobs", "boards", "live", "swept",
                                                                          "running", "enabled", "per_ats_db")},
        },
        "startups": {
            "name": "Israeli startups (tensorspace-ai/startup-db, Apache-2.0)",
            "repos": [startup_db.REPO_URL],
            "how": "a public database of ~1,900 Israeli and Israeli-founded companies; it has no jobs, so "
                   "we open each company's own website, follow its careers link, and keep a job board "
                   "only if that ATS's own endpoint answers for it. Found boards join the daily sweep",
            "limits": ["funds and acquired companies are skipped (an acquired company's website is its buyer's)",
                       "Comeet, the ATS many Israeli companies use, needs a per-company token only the "
                       "employer's admin has - those companies are COUNTED, not read",
                       "a careers page built entirely in JavaScript can hide its board link from us",
                       "each company is re-checked every %d days; the repo is re-read when it changes"
                       % startup_db.RECHECK_DAYS],
            **{k: v for k, v in startup_db.status().items() if k in (
                "enabled", "companies", "eligible", "checked", "with_board", "boards_per_ats",
                "seen_not_read", "running")},
        },
        "techmap": {
            "name": "Israeli tech map (mluggy/techmap, ODbL 1.0, by Michael Lugassy)",
            "repos": [techmap.REPO_URL],
            "how": "its author publishes the open jobs of the Israeli companies on his map every day, as CSV "
                   "files - including Comeet boards, which we cannot read ourselves. We re-read only the files "
                   "that changed, every %d days" % max(1, techmap.EVERY_S // 86400),
            "limits": ["Israel only; the city is often written in Hebrew",
                       "the date is the day the author's scraper last saw the job, not always the posting date",
                       "LinkedIn links open on LinkedIn"],
            **{k: v for k, v in techmap.status().items() if k in ("enabled", "jobs", "companies", "newest")},
        },
        "stapply": {
            "name": "Stapply job dataset (CC0 1.0, public domain)",
            "repos": [stapply.SITE, stapply.REPO_URL],
            "how": "a free daily dataset of ~9M postings from 101 sources (Workday, SuccessFactors, Phenom, iCIMS, "
                   "Oracle, EURES, Bundesagentur, Arbetsförmedlingen, Jobs.ch, ...). We keep ONLY jobs in the EU, "
                   "Israel, Switzerland, Norway, Iceland, Liechtenstein and the UK, from the last %d days, and "
                   "re-read it every %d days when the file changed" % (ats_feed.MAX_AGE_DAYS, max(1, stapply.EVERY_S // 86400)),
            "limits": ["the country is Stapply's own field; a job with no country is not kept",
                       "a job with no posting date shows the day Stapply first fetched it ('seen since')",
                       "one file for all sources: a source Stapply stops collecting disappears here too"],
            **{k: v for k, v in stapply.status().items() if k in ("enabled", "jobs", "countries", "per_country", "built_at")},
        },
        "live": {
            "name": "Ever Jobs (ever-co/jobs), self-hosted beside the site",
            "repos": ["https://github.com/ever-co/jobs"],
            "how": "on every search with 'Also search live' ticked, one request fans out to the boards "
                   "below at that moment; nothing is stored",
            "limits": ["up to %d results PER BOARD per search (Ever Jobs' own cap, "
                       "EVER_JOBS_MAX_RESULTS_WANTED, which we set)" % scout_run.PER_BOARD,
                       "boards are searched %d at a time in chunks of %d; after %d s no new chunk "
                       "starts and you can Continue with the boards that are left, or Stop at any "
                       "time and keep what was found" % (scout_run.PARALLEL, scout_run.CHUNK, scout_run.BUDGET_S),
                       "a board that is still searching when you press Stop gives nothing (Ever Jobs "
                       "discards a cut search) - it is kept for Continue",
                       "many boards ignore 'posted within', so older jobs come back and we drop them",
                       "big boards (LinkedIn, Indeed, Glassdoor) can block automated searches - a "
                       "blocked board is NAMED in the note, never silently empty",
                       "the %d ATS boards only run when you fill in Company" % len(ever_jobs.SITES_ATS)],
            "configured": bool(ever_jobs._key()),
            "boards": ever_jobs.SITES_SEARCH, "ats": ever_jobs.SITES_ATS,
            "company_sites": ever_jobs.SITES_COMPANY,
        },
    }


def search(query: str, location: str = "", remote_only: bool = False, ats=None, limit: int = 50,
           live: bool = False, engagement: str = "any", engagement_unknown: bool = False, **filters):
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
    # THE SAME ENGAGEMENT RULE AS THE RUN (scout_run.engagement_drop - one home)
    ep = {"engagement": engagement, "engagement_unknown": engagement_unknown}
    kept = [j for j in jobs if not scout_run.engagement_drop(j, ep)]
    if len(kept) != len(jobs):
        notes.append("engagement: %d of %d kept" % (len(kept), len(jobs)))
    jobs = kept
    return {"query": query, "count": len(jobs), "total": total, "jobs": jobs,
            "note": " | ".join(notes), "index": r["index"], "live": live_info}
