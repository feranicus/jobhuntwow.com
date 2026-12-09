# Job Scout - ATS search: plan and iterations

Source brief: `ats-job-search-architecture.md` (the Russian architecture doc). This file is the
plan as it applies to THIS repo, and records what each iteration actually shipped.

## What the three suggested projects turned out to be (checked 9 Dec 2026)

| Project | What it is | Licence | How we use it |
|---|---|---|---|
| Riley-Dorrington/job-board-aggregator | Python scraper for Greenhouse, Lever, Ashby, BambooHR, iCIMS, Paylocity, Workday, Workable, JOIN. Publishes its daily result as `jobs_manifest.json` + gzipped chunks (measured: 47 chunks, 1,151,113 jobs, updated 2026-12-08). | Code MIT. Company lists in `data/` CC BY-NC 4.0. The data repo (`job-board-data`) declares no licence. | Iteration 1: read the published feed. |
| ever-co/jobs | **Ever Jobs**: a NestJS/TypeScript monorepo that searches 160+ sources (109 search-based boards such as LinkedIn, Indeed, Glassdoor, Arbeitnow, plus ATS boards and company career APIs) behind one REST API, GraphQL, CLI or MCP server. (Corrected 9 Dec: my first check read a stale copy of the repo and called it a hiring page; the operator's screenshot of the live README is the ground truth.) | MIT | Iteration 2: TypeScript cannot be imported into our Python backend, so it runs as its own container and Scout calls its REST API. |
| vipulbehl/ats-scrapers | Fork (0 stars) of `kalil0321/ats-scrapers`: MIT, on PyPI as `ats-scrapers` 0.3.0, Python >= 3.11, 60+ sources incl. Workday, Personio, SuccessFactors, Taleo, Phenom, BambooHR, Ashby. | MIT; its hosted dataset CC0. | Iteration 2: live per-company search and the ATS the aggregator does not cover. Use the upstream package, not the fork. |

**Licence note.** The aggregator's job feed carries no licence and its company lists are
non-commercial. Reading it for a personal job search is the use it is published for. Before
jobhw.org is offered to other users as a product, iteration 2 (ats-scrapers, MIT + CC0) should
become the primary source.

## Architecture as it fits this repo (and where it departs from the brief)

The brief proposes Postgres + Redis + RQ worker + scheduler + a separate React app. None of that
is needed at this scale, and CLAUDE.md's container rule says a moving part that removes no
measured risk is skipped. So:

- **Store:** one SQLite file, `DATA_DIR/ats_index.sqlite`. Measured on a synthetic 1.15M-row
  table: built in 4.2 s, 106 MB, a two-term LIKE search in 0.18 s.
- **Worker:** one daemon thread in the existing `jhw-web` container (`ats_feed.start_background`),
  waiting 90 s after boot and checking the manifest every 6 h. It rebuilds only when
  `last_updated` changes.
- **API:** the existing `POST /api/scout`, keeping its `{query,count,jobs,note}` shape, plus
  `total` and `index`.
- **UI:** the existing Job Scout page.

Postgres, a worker container or Meilisearch return only if SQLite measurably fails.

## Iterations

1. **Shipped:** the aggregator's daily feed is downloaded and searched.
   - Search: keywords (every word in the title), location substring, remote-only, ATS filter.
   - Safety: the index is swapped atomically, and a feed with fewer than half of its jobs is
     refused while the old index stays.
   - Honesty: a `javascript:` URL from the feed is dropped. "Not built yet" is reported as
     such, never as zero results.
   - Contracts: `python backend/app/ats_feed.py`.
   **1b (9 Dec): last 30 days only, plus the original site's filters.**
   - Age: a job is as old as the OLDEST date we have for it, the ATS date or the
     aggregator's `first_seen`. An edit that bumps Greenhouse's `updated_at` does not make an
     August posting new.
   - Dropped at ingest: jobs with no date at all. Ashby, BambooHR and Lever send none, so
     `first_seen` is their only date.
   - The 30-day cap is applied again at search time. `JHW_ATS_MAX_AGE_DAYS` sets it.
   - Filters added: company, include keywords (any), exclude keywords (none), experience level
     (intern/entry/mid/senior), date posted (24h/3/7/14/30 days), hide recruiter-posted.
   - Not added: salary, which needs the aggregator's CC BY-NC salary tables. Status and applied
     tracking already live on the Pipeline board.
   **1c (9 Dec): Ever Jobs integrated, every source included (operator's decision).**
   - Sidecar container `ever-jobs` (`docker-compose.everjobs.yml`), built on the droplet from
     ever-co/jobs pinned at `6782fc6` (`deploy_direct.EVER_JOBS_SHA`).
   - Private and bounded: no published port, API key minted on the box (`everjobs.env`),
     non-root, read-only, 1 GB / 1 CPU.
   - Best-effort: a failed build prints `EVER_JOBS_DEPLOY_FAILED` and the site still ships.
   - Scout's "Also search live" box calls it with every category (LinkedIn, Indeed, Glassdoor,
     Google Jobs and the rest). A Company name becomes `companySlug`, which switches on its 39
     ATS boards.
   - Same 30-day / undated / http(s) rules as the index, merged by URL. A source that fails is
     named in the note.
   - LinkedIn, Indeed and Glassdoor forbid scraping in their terms, and it runs from the
     droplet's IP: the operator chose to include them.
   - Also fixed: an index built by older code was trusted because its feed date matched
     (500 "no such column"). The index now carries `SCHEMA`, and a search never 500s.
2. **Live and wider: Ever Jobs as a sidecar, then `ats-scrapers` for what is still missing.**
   - Add the ATS the feed lacks: Personio, SuccessFactors, Taleo, Phenom, Oracle RC,
     SmartRecruiters.
   - Add a "refresh this company now" path for postings fresher than the daily feed.
   - Seed tenants from its CC0 company inventories.
   - The package installs on the droplet at build time; this sandbox cannot reach PyPI, so it is
     unverified here.
3. **Normalisation and recall.**
   - Country detection: Germany = Deutschland = DE = Berlin/München/Hamburg...
   - DE/EN title synonyms: project manager = Projektleiter = Projektmanager(in).
   - De-duplication across sources.
4. **The loop with the rest of JobHuntWOW.**
   - "Tailor" and "Apply" straight from a Scout row: the JD goes to the Tailor, and the posting
     URL goes to the apply sandbox.
   - Saved searches with "new since last look", reported in the daily digest.
5. **Only if a measurement asks for it:** Postgres FTS, a worker container, Playwright for
   browser-only boards.
