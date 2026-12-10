# Job Scout: searching EVERY ATS board without typing a company - A-to-Z design + 12 sprints

Status: DESIGN, researched 2026-12-09. Nothing below is built yet.
Every source in section 2 was opened and read on that date. Numbers marked (approx) come from file sizes,
not row counts. Anything marked VERIFY is checked in the sprint that uses it, before any code depends on it.

Use case: an open-source, free, non-commercial job-search tool. Every source used is public and free to use.
We only read public job-board endpoints that the employers themselves publish so their jobs get embedded elsewhere.
No logins, no bypassing blocks, and we pace requests politely.

---------------------------------------------------------------------------------------------------
## 1. The problem in one paragraph

ATS boards are per company (`boards.greenhouse.io/<slug>`, `<slug>.recruitee.com`, `<tenant>.wdN.myworkdayjobs.com/<site>`).
No ATS lets you list all of its customers, and Ever Jobs takes ONE `companySlug` per request.
So "search all ATS" (the `*.*` idea) cannot happen at search time. It has to be built as three things, kept fresh every day:

1. a **REGISTRY**: every known (ats, slug) pair;
2. a **SWEEP**: read every live board daily;
3. an **INDEX**: what Job Scout already searches.

The good news from the research: most of the registry already exists as open, regularly refreshed GitHub data.

---------------------------------------------------------------------------------------------------
## 2. Open sources found - RE-VERIFIED 2026-12-10 (every link opened; corrections marked)

### 2a. ATS slug lists (the registry seed)
| Source | What (as opened) | Size | Refresh (evidence) | Licence | Used? |
|---|---|---|---|---|---|
| [storesignalhq/ats-job-boards](https://github.com/storesignalhq/ats-job-boards) `boards.csv` | ats, slug, company, board/api url; each row checked against the public endpoint | **31,647 boards** on 12 ATS, 877,152 open jobs (README, verified 2026-12-04) | ~monthly; pushed 2026-12-08 | CC BY 4.0 | **YES** - `boards_sweep.py`, daily |
| [Riley-Dorrington/job-board-aggregator](https://github.com/Riley-Dorrington/job-board-aggregator) `data/` | company lists for ashby, bamboohr, greenhouse, icims, lever, paylocity, workday | **CORRECTED:** ~2.2 MB of files; the "~95,000" in the first draft is the README's count of slugs its harvester FINDS, not what `data/` holds - not counted yet | pushed 2026-11-02 | code MIT, `data/` CC BY-NC 4.0 | daily JOBS feed yes (`ats_feed.py`); company lists not yet |
| [Perufitlife/workday-jobs-api](https://github.com/Perufitlife/workday-jobs-api) | 880 Workday career sites (README) | 880 | one snapshot 2026-11-16 | **no licence file** - not reusable by default | no |
| [7bshiup/ats-career-boards](https://github.com/7bshiup/ats-career-boards) | 488 checked boards on 8 ATS (28 Workday) | 488 | one commit 2026-11-24, never refreshed | CC BY 4.0 | no (tiny) |
| [datakit457/ats-company-slugs](https://github.com/datakit457/ats-company-slugs) | 843 boards (Ashby 509, Greenhouse 236, Lever 91, Workable 7) | 843 | **CORRECTED:** says weekly, last refresh 2026-11-13 | CC0 (README) | no (tiny) |
| [Kayvan-Zahiri/state-of-ats-2026](https://github.com/Kayvan-Zahiri/state-of-ats-2026) | **CORRECTED:** 738 rows (704 verified), "a selected employer dataset", NOT the Fortune 500; first pass AI-compiled | 738 | last check 2026-08-13 | MIT | no |
| [ConorsCode/open-jobs-data](https://github.com/ConorsCode/open-jobs-data) | ~378 companies incl. **Workday tenant/site/shard triples**, ~37k jobs | ~37k jobs | daily Action, pushed 2026-12-09 | MIT | next (Workday seed) |

Reference for the public endpoints (opened 2026-12-10, verified live by its author 2026-08-04):
[conorscode.github.io/ats-api-reference](https://conorscode.github.io/ats-api-reference/). Personio answers a non-customer
with a 307 and BambooHR with a 302 instead of a 404 - our readers treat the unparsable marketing page as "not a board".

### 2a+. Ready-made JOB feeds (verified 2026-12-10)
| Source | What | Size (measured) | Refresh (evidence) | Terms | Used? |
|---|---|---|---|---|---|
| [mluggy/techmap](https://github.com/mluggy/techmap) `jobs/*.csv` | Israeli tech jobs, one CSV per field: company, title, level, city, url, updated - incl. **Comeet** boards | 20 files | "new jobs" commit every day (last 2026-12-06) | ODbL 1.0, credit Michael Lugassy | **YES** - `techmap.py`, every 6 h |
| [JobTech JobSearch/JobStream](https://jobtechdev.se/en/components/jobstream) (Sweden) | all Platsbanken ads, snapshot + change stream | 42,425 today | real time | not verified (docs robots-blocked) | next |
| [Bundesagentur Jobsuche](https://github.com/bundesAPI/jobsuche-api) (Germany) | all BA ads; public header key | ~976k | live | unofficial documentation | next |
| [NAV pam-stilling-feed](https://navikt.github.io/pam-stilling-feed/) (Norway) | all shareable Norwegian vacancies | - | continuous | accept NAV API terms; token by email | later |
| [USAJOBS API](https://developer.usajobs.gov/guides/terms-of-service) | US federal jobs | - | live | open licence, free key | later |
| [Himalayas API](https://himalayas.app/jobs/api) | remote jobs | 120,255 | live | keep the apply link; NOT into JobPosting markup | later |
| [HN "Who is hiring" via Algolia](https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring) | monthly startup posts | 281 in Dec 2026 | monthly | HN content | later |
| [Stapply](https://www.stapply.ai) ([manifest](https://storage.stapply.ai/jobhive/v1/manifest.json), scrapers [kalil0321/ats-scrapers](https://github.com/kalil0321/ats-scrapers) MIT) | 9.05M postings, 193,641 companies, 101 sources (Workday 1.08M, EURES 1.87M, Bundesagentur 994k, Phenom 350k, SuccessFactors 466k, ...) | 5 GB Parquet | daily (site: updated Dec 9 14:30 UTC) | **CORRECTED: CC0 1.0** per stapply.ai | **YES** - `stapply.py`, EU+IL+CH/NO/IS/LI/GB, every 2 days |

### 2b. Company lists, used to find NEW boards via each company's careers page
| Source | What | Refresh | Licence |
|---|---|---|---|
| [yc-oss/api](https://yc-oss.github.io/api/meta.json) `companies/all.json` | 6,415 launched YC companies (meta.json, updated 2026-12-10) | daily | **no licence file** |
| Wikidata (`P856` official website) dumps / SPARQL | companies with websites - NOT opened this session, size unmeasured | weekly dumps | CC0 |
| [herrrickshaw/company-database](https://github.com/herrrickshaw/company-database) | **CORRECTED:** build scripts only - the 18.17M rows (FR/UK/NO/EE/IN, no US) are NOT in git, ~2.6 GB to rebuild | rebuild script | Apache-2.0 (code) |
| [companydatacom/public-datasets](https://github.com/companydatacom/public-datasets) | per-country/per-city company samples | ? | CC0 |
| [pvalyou/ise-data](https://github.com/pvalyou/ise-data) | Israeli startup monitor (JSON snapshots); the data files could not be opened, contents unverified | frequent commits | CC BY-NC 4.0 |
| [tensorspace-ai/startup-db](https://github.com/tensorspace-ai/startup-db) | **USED** (`startup_db.py`): ~1,900 Israeli company profiles (README: 1,925 records) - websites -> boards / careers pages | pushed 2026-10-22 | Apache-2.0 |
| GLEIF LEI golden copy | every legal entity with an LEI, by country (no websites) | daily | CC0 |
| startup-map.berlin, IVC / Start-Up Nation Finder, Crunchbase | richest, but Dealroom / Crunchbase terms forbid bulk scraping | - | licence only - NOT used |

### 2c. Discovery engines we run ourselves
- **Common Crawl URL index (CDX)**: `index.commoncrawl.org/<crawl>-index?url=*.recruitee.com&output=json`.
  This is how both storesignal and job-board-aggregator built their lists. It is the source for the ATS that no list covers yet
  (jobvite, comeet, jobylon, jobscore, inhire, manatal, phenom, taleo, successfactors, adp, ukg, jazzhr, loxo).
- **Certificate Transparency (crt.sh)** for subdomain-style ATS: `*.recruitee.com`, `*.teamtailor.com`, `*.bamboohr.com`,
  `*.breezy.hr`, `*.pinpointhq.com`, `*.jobs.personio.de`. A new customer shows up the day its certificate is issued.
- **Our own traffic.** Every live result from LinkedIn, Indeed or Google that links to an ATS URL is a free, confirmed slug.

---------------------------------------------------------------------------------------------------
## 3. The 39 ATS: what is reachable, and how

The reader for every row is **Ever Jobs itself**, which we already run: `siteType=[ats]`, `companySlug=<slug>`, list mode.
We do not write 39 scrapers.

| Group | ATS | Public board endpoint? | Where the slugs come from |
|---|---|---|---|
| A. Lists exist (12) | greenhouse, lever, ashby, workable, smartrecruiters, recruitee, personio, teamtailor, bamboohr, breezyhr, pinpoint, rippling | yes (storesignal table) | storesignal + Riley + CT logs |
| B. Lists exist (3) | workday (`tenant\|wdN\|site`), icims, paylocity | yes | Riley + Perufitlife + Common Crawl |
| C. Need discovery (13) | jobvite, successfactors, taleo, adp, ukg, jazzhr, comeet, manatal, phenom, jobylon, jobscore, inhire, loxo | yes per the Ever Jobs README (VERIFY each) | Common Crawl CDX on each ATS host pattern + careers-page fingerprinting |
| D. Need the EMPLOYER's API key (11) | freshteam, bullhorn, trakstar, hiringthing, fountain, deel, homerun, talentlyft, crelate, ismartrecruit, recruiterflow | **no** - the Ever Jobs README lists Bearer / Basic / API-key auth. These keys belong to each employer; a job seeker cannot get them | not searchable through Ever Jobs. Sprint 10 checks each one for a public careers page (e.g. Homerun, TalentLyft) - VERIFY |

**15 company career sites** (amazon, apple, ...): these need no slug and already run on every live search.
More big employers come in through their ATS: most Fortune-500 companies are on Workday, SuccessFactors or Taleo
(state-of-ats-2026), and those are groups B and C.

---------------------------------------------------------------------------------------------------
## 4. Architecture

```
                  ┌────────────────────────── GitHub Actions (free for a public repo, 6 h per job) ──────────────────────────┐
 OPEN DATA        │ 1 SYNC (daily 01:00)          2 DISCOVER (weekly)            3 VERIFY (daily)        4 SWEEP (daily 02:00) │
 storesignal ─────┼▶ download ONLY files whose     Common Crawl CDX per ATS        one call per NEW or      matrix: 1 job per ATS group, │
 Riley data/ ─────┼▶ git blob sha changed (GitHub  crt.sh per subdomain-ATS        stale (ats,slug) via     each runs the Ever Jobs      │
 Perufitlife ─────┼▶ API /contents) -> normalise   careers-page fingerprint of     Ever Jobs -> live /      container + sweeper.py:      │
 yc-oss, Wikidata ┼▶ -> registry.sqlite            yc-oss / Wikidata / country     empty / dead, open_jobs  every LIVE board, list mode, │
 our live results ┼▶ (provenance per row)          lists -> candidates                                      polite pacing -> chunks      │
                  └───────────────────────────────────────────────────────────────────────────────┬──────────────────────────────────┘
                                                                                                   ▼
                                     data repo `jobhw-ats-data` (GitHub Pages): registry.csv + jobs_chunk_N.json.gz + jobs_manifest.json
                                                                                                   │ SAME format as job-board-data
                                                                                                   ▼
                    jobhw.org: ats_feed.py reads TWO feeds (Riley + ours), dedups by URL -> one index -> Job Scout (instant)
                               the Sources panel shows registry counts per ATS, measured; live Ever Jobs search stays as it is
```

Why GitHub Actions and not our droplet:
- The droplet has 4 GB and is shared with five projects.
- 30k-100k board reads a day is what Actions is for, and job-board-aggregator already runs exactly this pattern there.
- Our site only downloads the finished chunks, with the same code that runs today.

### 4a. Registry (SQLite in the data repo, plus a CSV export)
```
boards(ats, slug, company, domain, country, sources[], first_seen, last_checked, status, open_jobs, fail_count)
  status: candidate | live | empty | dead          (dead = 3 failures in a row; re-checked monthly, never deleted)
source_files(repo, path, blob_sha, fetched_at, rows)   -- "fetch only what changed"
```

### 4b. "Only files that changed" (your request)
- The GitHub contents API returns each file's blob `sha`.
- SYNC compares it with `source_files.blob_sha` and downloads only on change, so an unchanged source costs one API call.
- Authenticated `GITHUB_TOKEN` rate limit inside Actions: VERIFY the number before relying on it.

### 4c. Sweep budget (the honest arithmetic)
- Concurrency per ATS is copied from job-board-aggregator's published numbers: 50 Workday, 30 Greenhouse/Lever/iCIMS,
  10 BambooHR, 5 Ashby/Paylocity.
- Example: 6,645 BambooHR boards at 10 in flight × about 1.5 s each = about 17 minutes. Greenhouse 5,591 at 30 = about 5 minutes.
- Workday is the heavy one: 20 jobs per page, a 2,000-job cap per list, HTTP 429 on bursts (Perufitlife README).
  It gets its own job and its own budget.
- All groups A+B (about 45k boards) fit in a few parallel matrix jobs inside 6 hours. Measured in Sprint 4 before it is promised.

---------------------------------------------------------------------------------------------------
## 5. Twelve sprints (one week each; each ends with something measurable on jobhw.org or in the data repo)

| # | Sprint | Delivers | Done when (measured) |
|---|---|---|---|
| 1 | **Registry + SYNC** | `jobhw-ats-data` repo; `sync.py` pulls storesignal + Riley + Perufitlife + 7bshiup by blob sha; registry.sqlite + registry.csv; provenance per row | registry row counts per ATS printed and committed; a second run downloads 0 unchanged files |
| 2 | **Verify via Ever Jobs** | Ever Jobs container in Actions; `verify.py` calls it with `siteType=[ats]`, `companySlug`; slug formats per ATS read from Ever Jobs' plugin source (`packages/plugins/source-ats-*`), incl. Workday's tenant/wdN/site | ≥95% of storesignal rows answer `live`; each ATS's slug format written down with the file it came from |
| 3 | **Sweep group A (12 ATS)** | `sweep.py` matrix per ATS, polite pacing, writes chunks + manifest in job-board-data's format | about 30k boards read in one scheduled run, under 6 h; job count per ATS published |
| 4 | **jobhw.org reads two feeds** | `ats_feed.py`: list of feed URLs, dedup by URL, provenance kept; Sources panel shows registry counts | Job Scout index grows by the new feed's jobs; old feed still works; gate green |
| 5 | **Workday, iCIMS, Paylocity (group B)** | dedicated Workday sweep (20-per-page paging, facet split above 2,000, 429 back-off) | 880+ Workday sites swept; jobs carry the estimated posted date, labelled as estimated |
| 6 | **Self-learning from our traffic** | every live result URL matching an ATS pattern -> registry candidate (`source=jobhw-live`) | "new boards learned this week" shown on the Sources panel |
| 7 | **Common Crawl discovery (group C)** | `discover_cc.py`: CDX query per ATS host pattern, newest crawl, slug extraction per ATS | candidates found for each of the 13 group-C ATS; those that verify move to `live` |
| 8 | **CT-log discovery** | `discover_ct.py`: crt.sh for subdomain ATS, new certificates since the last run | new boards appear within a day of their certificate |
| 9 | **Company lists -> careers-page fingerprinting** | `fingerprint.py`: for each company website (yc-oss first, then Wikidata by country), fetch /careers once, detect the ATS link or script -> candidate | yield measured per source (companies fetched -> boards found) |
| 10 | **Country lists + group D check** | Israel (ise-data, startup-db) and DACH via Wikidata/registers; group-D ATS checked for any public careers page | per-country registry counts; group-D verdict written per ATS (searchable / not, with the reason) |
| 11 | **Search by country / industry / company size** | registry fields reach the index; Job Scout filters "country of employer", "industry" | filters work on the index; counts shown |
| 12 | **Operations** | registry health page (live/empty/dead per ATS, last run, failures); alert when a sweep fails; monthly re-check of dead boards; README + CLAUDE.md lines | a failed sweep pages the operator once; health page matches the data repo |

Order of value:
- Sprints 1-4 alone take Job Scout from 9 ATS to 12+ (31k+ verified boards on top of today's index).
- Sprint 5 adds the big-enterprise Workday world.
- Sprints 6-9 keep the registry growing without anyone typing a company.

---------------------------------------------------------------------------------------------------
## 6. What stays honest
- A board that verifies `empty` is not deleted; companies pause hiring.
- A source's licence is recorded per row (CC BY 4.0 requires credit: the Sources panel names every list).
- Group D is not "integrated" until someone shows a public endpoint: a job seeker cannot hold an employer's API key.
- Every number on the Sources panel is counted from the registry, never typed in.
