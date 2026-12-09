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
## 2. Open sources found (opened 2026-12-09)

### 2a. ATS slug lists (the registry seed)
| Source | What | Size | Refresh | Licence |
|---|---|---|---|---|
| [storesignalhq/ats-job-boards](https://github.com/storesignalhq/ats-job-boards) `boards.csv` | ats, slug, company, open_jobs, board_url, **api_url**; every row was checked against the public endpoint | **31,647 boards** across 12 ATS: greenhouse 5,591 · bamboohr 6,645 · ashby 3,440 · workable 3,375 · personio 2,974 · recruitee 2,133 · teamtailor 2,191 · breezy 1,771 · rippling 1,566 · smartrecruiters 1,513 · lever 301 · pinpoint 147 | about monthly (last checked 2026-12-04) | CC BY 4.0 |
| [Riley-Dorrington/job-board-aggregator](https://github.com/Riley-Dorrington/job-board-aggregator) `data/*_companies.json` | slug lists for greenhouse, lever, ashby, bamboohr, icims, **workday as `tenant\|wdN\|site`**, paylocity | ~95,000 identifiers in total (its README); workday file 398 KB (approx 13k tenant/site rows) | daily pipeline | CC BY-NC 4.0 (fine for our non-commercial use) |
| [Perufitlife/workday-jobs-api](https://github.com/Perufitlife/workday-jobs-api) `workday-career-sites.csv` | 880 Workday career sites with open jobs: company, tenant, URL | 880 | snapshot 2026-11-16 | VERIFY licence |
| [7bshiup/ats-career-boards](https://github.com/7bshiup/ats-career-boards) | 488 verified boards on 8 ATS, incl. workday, personio, recruitee | 488 | snapshot | CC BY 4.0 |
| [datakit457/ats-company-slugs](https://github.com/datakit457/ats-company-slugs) | greenhouse/lever/ashby/workable boards | 843 | weekly | VERIFY |
| [Kayvan-Zahiri/state-of-ats-2026](https://github.com/Kayvan-Zahiri/state-of-ats-2026) | 743 Fortune-500 employers and which ATS each uses (AI-compiled, unverified) | 743 | one-off | VERIFY |
| Our own daily index (job-board-aggregator chunks) | every job URL carries its board slug | 1.15M jobs | daily | as above |

Reference for every public endpoint: [conorscode.github.io/ats-api-reference](https://conorscode.github.io/ats-api-reference/).
The storesignal README also lists the endpoint for each of its 12 ATS.

### 2b. Company lists, used to find NEW boards via each company's careers page
| Source | What | Refresh | Licence |
|---|---|---|---|
| [yc-oss/api](https://yc-oss.github.io/api/meta.json) `companies/all.json` | every public Y Combinator company with its website | daily (GitHub Actions) | VERIFY |
| Wikidata (`P856` official website) dumps / SPARQL | 100k+ companies with websites, filterable by country and industry | weekly dumps | CC0 |
| [herrrickshaw/company-database](https://github.com/herrrickshaw/company-database) | 18M companies, 132 countries, rebuilt from open registers (SIRENE, Companies House, ...) | rebuild script | VERIFY |
| [companydatacom/public-datasets](https://github.com/companydatacom/public-datasets) | per-country/per-city company samples | ? | CC0 |
| [pvalyou/ise-data](https://github.com/pvalyou/ise-data) | Israeli startup ecosystem monitor, JSON with a manifest | ? | VERIFY |
| [tensorspace-ai/startup-db](https://github.com/tensorspace-ai/startup-db) | Israeli startups, funding, CSV export | ? | VERIFY |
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
