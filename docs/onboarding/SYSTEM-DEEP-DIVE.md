# jobhw.org and Electronic: the system, end to end

This is the document to read after [DEVELOPER-ONBOARDING.md](DEVELOPER-ONBOARDING.md) when you want to
understand how every part works and why it is built that way. Every number matches [FACTS.md](FACTS.md),
which was measured from the code at git HEAD `c3e416c` on 2026-12-14 and names its source for each line.
Where something was never measured, this page says so.

Contents

1. What the product is
2. The estate
3. The website
4. Job Scout: where the jobs come from
5. Electronic: the control plane
6. Electronic: the worker and its graph
7. The apply engine and the answer ladder
8. Standing rules
9. Confirmation, mail proof and the Pipeline
10. Finish it myself: hand-off and saved state
11. People in the loop: Telegram, the web chat, the live browser
12. The learning loop
13. Onboarding other users
14. The standby pool
15. The home bridge and the route switch
16. Models, Jev and the wallet
17. The Tailor
18. Release: ship.py, the gates, CI
19. Observability and security
20. The rules that hold everywhere
21. Known limits and what is not built
22. Glossary

---

## 1. What the product is

jobhw.org (the cabinet is branded *JobHunt WOW*) is a FastAPI and React site where a job seeker searches
open roles, gets a tailored resume and cover letter per posting, tracks applications on a CRM board, and
hands the whole run to **Electronic**, an agent that qualifies every job, tailors documents for the ones
that fit, and fills and submits the employer's own application form in a real Chrome.

The agent was called *autopilot* in its first weeks. It was renamed **Electronic** (after the Soviet
children's sci-fi robot boy) in user-facing text only. In code, routes and file names it is still
`autopilot` (`backend/app/autopilot.py`, `/api/autopilot/*`, `agent/autopilot_worker.py`), because
`/api/*` is a contract the frontend depends on.

```
 candidate --> jobhw.org (production)  --claim/report-->  Electronic worker (staging twin)
                  |  control plane                          | real Chrome, LangGraph
                  |  wallet + /v1 proxy  <-- every model call goes through here
                  v                                          v
          DigitalOcean Serverless Inference        employer ATS (Workday, Greenhouse, Ashby ...)
```

---

## 2. The estate

| what | where | source |
|---|---|---|
| production droplet | `64.225.108.200`, FRA1 | `estate.py::PRODUCTION` |
| staging twin | `165.245.244.174`, FRA1, same size, image and region | `estate.py::STAGING` |
| reverse proxy | the shared Caddy owned by the sibling estate; jobhw.org adds one marker-scoped vhost block | `deploy/fix_caddy.py` |

The twin is not only staging. It is where Electronic runs every day, and it is also the box the release
gate deploys to and reboots. That double role is why a lock (`teamlock.TWIN_LOCK`) serialises every
writer and why the gate snapshots the twin before touching it.

### 2.1 Production

| service | image | ports | limits | hardening |
|---|---|---|---|---|
| `jhw-web` (`docker-compose.web.yml`) | `jhw-web:local`, pulled from GHCR (built on the droplet only with `--direct`) | none published; Caddy reaches it on the shared network | 1g, 1 cpu | `cap_drop: [ALL]`, `no-new-privileges`, uid 10001 |
| `ever-jobs` (`docker-compose.everjobs.yml`) | `ever-co/jobs` pinned to commit `9ef12fdb...` | none published | 1g, 1 cpu | user 1000:1000, read-only rootfs, API key minted on the box |

Volumes: `jhw_data:/data` holds every SQLite store and artifact; the shared `colt_events` volume carries
`/var/log/colt/events.log` to the estate's promtail. Compose sets `DATA_DIR=/data`,
`PERSEUS_OBSERVE_HTTP=0` (one `evt=http` writer), `JHW_MAIL_READ=1` and the two mailboxes to read.

### 2.2 The twin: Electronic's runtime

Compose project `jhw-autopilot` in `/opt/jhw-autopilot` (`agent/docker-compose.autopilot.yml`), nine
services:

| service | container | network | ports | memory | profile |
|---|---|---|---|---|---|
| `jhw-browser` | `jhw-ap-browser` | own | noVNC `127.0.0.1:9090` + VPC `:9090` | 1536m | always |
| `jhw-stagehand` | `jhw-ap-stagehand` | browser's | none | 768m | always |
| `jhw-autopilot` | `jhw-ap-worker` | browser's | none | 768m | always |
| `jhw-bot` | `jhw-ap-bot` | own | none | 256m | always |
| `jhw-tailscale` | `jhw-ap-tailscale` | own | none | 192m | `home` |
| `jhw-slot1-browser` / `jhw-slot1-worker` | `jhw-ap-slot1-*` | own / slot browser's | `127.0.0.1:9091` + VPC | 1024m / 512m | `pool` |
| `jhw-slot2-browser` / `jhw-slot2-worker` | `jhw-ap-slot2-*` | own / slot browser's | `127.0.0.1:9092` + VPC | 1024m / 512m | `pool` |

Things to know about this file:

- The worker and Stagehand share the browser's network namespace, so Chrome's CDP is `127.0.0.1:9222`
  for both. A restarted browser therefore needs the worker and Stagehand restarted after it, and every
  restart path (watchdog, restart button) does them in that order.
- The worker's code is bind-mounted read-only, file by file. Its image rarely changes, so
  `docker compose up --build` would leave the old container running with the old code in memory. The
  deploy force-recreates the worker on every release (`autopilot_deploy.py::BUILD_SH`). A test derives
  every module the worker imports and fails if one is not both shipped and mounted
  (`tests/test_autopilot.py` section 39). That test exists because a new module was once written, tested
  and wired and would never have reached the twin.
- The worker runs under `init: true`. Before that, 40 defunct Chrome and Node processes were measured
  after four hours.
- noVNC is never bound to `0.0.0.0`. The VPC address is read from `eth1` at deploy time.
- The home bridge is a Compose profile: `COMPOSE_PROFILES=home` is written only when the twin's
  `autopilot.env` has a Tailscale auth key.

### 2.3 Systemd on the twin

| unit | what it does | interval |
|---|---|---|
| `jhw-ap-watchdog.timer` | restarts a hung Chrome (process alive, CDP silent) and then the worker and Stagehand; repairs leftovers of an interrupted recreate; writes the chromium, stagehand, telegram and all logs | 60 s, first run 3 min after boot |
| `jhw-ap-pool.timer` | runs `pool_agent.py`: starts leased slots, wipes released ones, executes restart requests | 30 s, first run 2 min after boot |
| `jhw-ap-build` | transient unit from `systemd-run`; the image build runs detached so a dropped SSH session cannot kill it, and the deploy follows its log from a byte offset | per deploy |
| swap | 4 GB `/swapfile` if none exists | per deploy |

---

## 3. The website

Backend: 61 modules in `backend/app`. Frontend: 11 pages and 4 components in `frontend/src`.

### 3.1 The modules that matter most

| module | role |
|---|---|
| `main.py` | every route outside a router; the auth dependencies `require_user`, `require_admin`, `require_worker`, `_main_worker_only`, `_ap_scoped` |
| `auth.py`, `users.py` | open signup; password plus a six-digit email code on every login; logout releases a pool slot |
| `autopilot.py` | Electronic's control plane (section 5) |
| `pool.py` | the standby pool (section 14) |
| `profiles.py`, `profile_routes.py` | per-user answer store on DO, onboarding bank, `render_candidate_md` |
| `electronic_chat.py` | the in-site chat: questions from running applications, history, deterministic actions, claim guard |
| `qualify.py`, `jev.py` | the qualifier and Jev as a scorer |
| `electronic.py`, `resume_consensus.py`, `documents.py`, `docnames.py`, `portfolio.py`, `jd_ingest.py` | the Tailor (section 17) |
| `tracker.py`, `attach.py` | the Pipeline: one row per application, notes, attachments |
| `gmail_read.py`, `mailmatch.py`, `mailwatch.py`, `digest.py` | mail reading, correlation, filing, daily digest |
| `scout.py`, `scout_run.py` and the source modules | Job Scout (section 4) |
| `llm.py`, `llm_meter.py`, `llm_events.py`, `spend_watch.py`, `proxy.py`, `qwen.py` | model routing, the wallet, the `/v1` proxy |
| `novnc.py` | `/novnc/*` proxy to the twin's VPC noVNC: his browser on 9090, slot N on 9090 + N |
| `observability.py`, `alerts.py`, `notify.py`, `security.py`, `security_headers.py`, `spa_guard.py`, `visitors.py`, `hosts.py`, `admin_users.py`, `perseus_client.py` | events, alerts, console, headers, probe 404s, visitor buckets, canonical host, shield |

`qwen.py` keeps its old name but serves the current model chain, not Qwen.

### 3.2 The route table

177 routes (`authz_audit.iter_api_routes`). Seven are public by design (`authz_audit.PUBLIC_OK`): health,
signup, login, verify, logout, the browser probe and the credits page. Every other route answers 401 to
an anonymous caller, and the `authz` phase of `python ship.py --test` proves that on every run.

| area | auth | examples |
|---|---|---|
| account, Job Scout, Tailor, Pipeline, chat, profile | session, owner-scoped | `/api/scout/run`, `/api/electronic/generate`, `/api/applications/*`, `/api/profile` |
| Electronic, user side | session, owner-scoped | `/api/autopilot/status`, `/start`, `/item/{id}/skip`, `/item/{id}/handoff` |
| Electronic, his account only | session plus `autopilot.is_main` in the handler | `/api/autopilot/logs/{kind}`, `/route`, `/restart` |
| worker API | worker token; identity `main` or `slotN`; items scoped by `_ap_scoped` | `claim`, `report`, `qualify`, `tailor`, `kit`, `skip-by-text`, `learned` |
| worker API, his token only | `_main_worker_only` | `worker/email`, `worker/email-people`, `worker/people-search`, `worker/mail-done`, `worker/logs`, `worker/answers`, `worker/home`, `pool/desired`, `pool/wiped`, `pool/restarted` |
| admin | `require_admin` | `/api/security/overview`, `/api/admin/users/*` |
| model proxy | agent proxy token or a slot-derived token, charged to the caller | `/v1/chat/completions`, `/v1/systemone`, `/v1/models` |

### 3.3 Frontend

React 18 and Vite, plain `fetch` with `credentials:'include'`, every call same-origin (the CSP has
`connect-src 'self'`). `ErrorBoundary` wraps both route trees so one page's render error cannot white-screen
the cabinet, and `tests/test_frontend_symbols.py` checks that every bare call a page makes is declared or
imported, which is the class of bug that once did.

On a phone (768px and below) the cabinet behaves like an app: a top bar, a slide-in drawer, a bottom tab
bar, safe-area insets, 16px inputs so iOS does not zoom, 44px touch targets. The Pipeline board is its own
scroll area sized to the viewport, with 244px columns, so the sideways scrollbar is always on screen
(`tests/test_mobile_layout.py`).

The floating robot (`ElectronicChat.jsx`) is the Electronic chat on every page. `ProfileBanner.jsx` asks
other users to finish their profile; it never shows for the main account.

---

## 4. Job Scout: where the jobs come from

| source | module | refresh (code default) | licence |
|---|---|---|---|
| verified ATS company boards, swept: 31,647 boards on 12 ATS (greenhouse, lever, ashby, workable, smartrecruiters, recruitee, personio, teamtailor, bamboohr, breezy, pinpoint, rippling) plus careers pages | `boards_sweep.py`, `jsonld.py` | 24 h, 1 s pace per ATS host | storesignalhq, CC BY 4.0 |
| daily ATS feed | `ats_feed.py` | 6 h | job-board-aggregator |
| Stapply (EU, Israel, CH, NO, IS, LI, GB) | `stapply.py` (DuckDB + httpfs) | 2 days | CC0 1.0 |
| Israeli Tech Map | `techmap.py` | 2 days | ODbL 1.0 |
| Israeli startups to their own boards | `startup_db.py` | 7 days | Apache-2.0 |
| live search: Ever Jobs sidecar, 107 job boards, 39 ATS, 15 other sites, 100 results per board | `ever_jobs.py` | per search | MIT |

A search is a run (`scout_run.py`): 122 boards without a company name, 161 with one (the 39 ATS boards are
added and asked with the company slug), searched in chunks so Stop keeps what was already found and
Continue picks up the rest. Only postings from the last 30 days are kept, aged by the oldest date ever seen
for them, because an edit does not make a posting new. A title like "project manager" is searched in 32
forms across languages from a fixed word list (`titles.py`), never a model. The credits page lists all 7
sources and is public because the licences require attribution.

---

## 5. Electronic: the control plane

`backend/app/autopilot.py` on jobhw.org decides what happens next. The worker on the twin only asks.

### 5.1 States and phases

- **States:** `queued, working, qualified, applied, rejected, hold, needs_human, failed`. Final:
  `applied, rejected, failed`.
- **Stages:** `fetching, qualifying, tailoring, applying`.
- **Lease:** a claimed job is leased for 30 minutes (`AUTOPILOT_LEASE_S`). An expired lease is the
  checkpoint a new worker resumes from. 3 attempts per job, 3 improvement rounds.

The order of work is the candidate's own process, encoded in `phase_for()` and `claim()`:

```
 0  hand-offs he asked for jump the queue (even in a paused search)
 1  abandoned work (lease expired) resumes where it stopped
 2  SCREEN   every queued job of every active run      nothing is tailored or sent while one is unscored
 3  TAILOR   every qualified job                        its Pipeline card + resume + cover letter;
                                                        rejected jobs get no card and no documents
 4  EMAILS   every tailored job: find the company's website and three people (Exa.ai), then up to 4 letters
             LINKEDIN: finished messages to the same people and to his contacts there; HE sends them
 5  FORMS    the employer's own system, best score first; only when no letter can still go out
 6  IMPROVE  up to 3 rounds on an unfinished job        never one he moved on his Pipeline himself;
                                                        an unreadable tracker counts as moved
```

### 5.2 What the results page shows

`result_of()` turns a state and its reason into a short label: Confirmed, Not confirmed, Captcha, Your
answer, Board only, Site blocked, Gave up, Stuck, Models down, Not eligible, You skipped, Paused, and
**Site only** in amber. Section 9 explains the difference between Confirmed and Site only.

### 5.3 Other control-plane functions

- `rescore(owner)` re-queues rejections made by an older qualifier version. His own skips and
  current-rules rejections stay rejected.
- `find_items(owner, text)` and `skip_item(owner, item_id, via)` are the one resolver behind "skip that
  job" in the web chat and on Telegram. A skip is a rejection with the reason "Skipped by you (...)", so
  Start and Re-score never bring it back. An applied job cannot be skipped and the reply says so.
- `set_route()` stores the route switch (section 15).
- Restart requests: `POST /api/autopilot/restart {"what": "worker"|"browser"|"all"}` stores one pending
  request; the host agent picks it up from `GET /api/autopilot/pool/desired` and answers on
  `POST /api/autopilot/pool/restarted`.
- 21 log kinds can be downloaded from Job Scout (`LOG_KINDS`). Six are computed on the server
  (`llm`, `models`, `cost`, `alt_email`, `whyno`, `people`); the rest are uploaded by the twin every 60 s. `candidate` is the
  `candidate.md` the twin is using at that moment.

---

## 6. Electronic: the worker and its graph

`agent/autopilot_worker.py` runs in `jhw-ap-worker`. Each job is a LangGraph run with a SQLite checkpoint
(`out/autopilot_graph.sqlite`), so a crashed job resumes at the node it reached.

```
 fetch --> qualify --> tailor --> browser_ok --> apply --> finish
                                      ^            |
                                      +-- reset_browser  (once, on a stall)
```

| node | what it does |
|---|---|
| `fetch` | reads the posting over HTTP, then a real browser if the page is thin; a CloudFront/WAF block page is recognised and the browser render skipped; resolves a board listing to the employer's own posting |
| `qualify` | calls `/worker/qualify`; the server decides (section 16) |
| `tailor` | calls `/worker/tailor`; documents come back and are placed for upload; skipped when the job already has them |
| `browser_ok` | Chrome answers on CDP |
| `apply` | runs the apply engine under watchdogs (section 7) |
| `finish` | reports the outcome, attaches the final screenshot, sends the APPLIED Telegram line |

The loop around the graph (code defaults):

| setting | value |
|---|---|
| idle poll | 10 s (`AUTOPILOT_IDLE_S`) |
| outage back-off cap | 60 s (`AUTOPILOT_BACKOFF_MAX_S`); it was once long enough to sleep through the release check |
| engine timeout | 1800 s |
| silence kill | 420 s with no output (`AUTOPILOT_STALL_S`) |
| no-progress cap | 240 s of printing without filling anything (`AUTOPILOT_NO_PROGRESS_S`) |
| human-check hold | 300 s (`AUTOPILOT_CHECK_WAIT_S`) |
| hand-off wait | capped at 15 min (`HANDOFF_WAIT_MAX_S`) |
| loop watchdog | after 600 s without a tick it dumps every thread's stack and exits so Docker restarts it |
| log upload | every 60 s, 15 kinds (`UPLOAD_KINDS`); slots upload none |

The first statement of every pass is `learn_sync()` (section 12), then the claim. An idle claim still
carries the route switch, so the switch works with nothing queued; reading the route off an idle claim is
also where a release once crashed the worker (`item["route"]` on a `None` item), and the test that now
runs `loop()` through an idle claim exists because of it.

**Job boards are never applied on.** `board_redirect()` and `BOARD_HOSTS` stop a run that lands on a
board or a board's sign-in (Jobicy, Himalayas, Indeed sign-in and similar) and file it as *Board only*.
Before that the employer's own posting is looked for: first in our ATS index (`resolve.py`), then with a
DuckDuckGo X-ray search that counts a hit only if the page names the company and every word of the title.

**The letters come before the forms (27 Dec 2026).** When every qualified job has its papers, `claim()` hands out
letters jobs (phase `mail`, `mailrun.py`): no graph, no browser. Up to four emails leave from the account's own mailbox
(`mailapply.py`): the general or posting address, the VP or Head, HR, the manager. `autopilot.may_mail()` is asked before
every one. The people are found by a second LangGraph, `flows/people_graph.py` (remembered, own_pages, web, prove, up to
three rounds, classic, address), which searches through jobhw.org's `people_search.py` (DigitalOcean's web search tool,
Exa behind it). A model is not a proof: the page, the profile in the results or a second vendor must confirm the person.

**No job behind the link.** `flows/gone.py` is asked when the posting is read and right before the form. A dead posting
gets no form: with papers and a fitting verdict the company gets the letters, else the job is rejected.

**Slot mode** (`JHW_SLOT`) turns off Telegram, the home IP and log uploads, writes `candidate.md` from the
leaseholder's kit, and makes the worker exit if a different owner appears in the same container.

---

## 7. The apply engine and the answer ladder

`agent/agent.py apply <url>` routes to a driver in this order:

| # | when | driver |
|---|---|---|
| 1 | a continuation on the open form (`JHW_RESUME_TAB=1`) | `flows/llm_driver.py` |
| 2 | LinkedIn Easy Apply | `flows/easyapply.py` |
| 3 | GE Vernova Workday | `flows/workday_gevernova.py` |
| 4 | Greenhouse | `flows/greenhouse.py` (built from two real recordings) |
| 5 | Ashby | `flows/ashby.py` |
| 6 | iCIMS | `flows/icims.py` |
| 7 | Workday | `flows/workday_wd.py` (`flows/workday.py` only with `JHW_WD_EXPERIMENTAL=1`) |
| 8 | Greenhouse API, Ashby GraphQL, Rippling, Lever baseTemplate | `llm_driver` with `formschema`, Stagehand skipped |
| 9 | anything else | Stagehand only if `JHW_STAGEHAND=1` (default off: its agent failed on every run), then `llm_driver` |

### 7.1 Inside `llm_driver`, per page, in this order

```
 1 schema prefill   formschema.py   read the ATS's own published form; deterministic fields from his facts,
                                    everything else in ONE batched model call; self-declarations never in the prompt
 2 intents          intents.py      Jev routes each required question to one of HIS stored answers; code types it
 3 PlayJev          stagehand sidecar @filed/playjev 0.1.0: Jev places values, Playwright fills and reads back
 4 the ladder       _ladder_fill    per field, below
 5 jev-step         jevstep.py      Jev picks the next action; the text model runs only when Jev abstains
 6 text model       DRIVER_LADDER   jhw-driver, then jhw-driver2, jhw-driver3, through the /v1 proxy
```

The ladder, per field (`_text_answer`, a pure function), stops at the first rung that answers:

1. US-presence answers on a US job, Israeli ones on an Israeli job
2. the place (city and country from `candidate.md`, never a list's first row)
3. salary from `candidate.md` by region, "base salary ..., plus bonus" only where the field has room for it
4. languages (`standing.language_answer`)
5. recorded knowledge (`flows/recordings.py`, compiled from Playwright codegen recordings)
6. learned answers (`learned.recall`)
7. the computed start date (`standing.start_date`)
8. written facts (`essay.deterministic`)
9. the profile
10. for a closed list: a rule, then the 3-model panel (`choose.py`), then the human
11. for free text: written from his own documents (`essay.py`)

`_model_may_answer()` returns False for anything in `choose.SENSITIVE` (salary, gender, race, veteran,
disability, visa, clearance and similar). Those come from the user's answer or they are asked, never
generated.

### 7.2 Around the ladder

| module | job |
|---|---|
| `confirm.py` | submit only on a recognised submit button ("Bewerbung senden", "Submit application" and similar); after Submit the site's own words decide; a captcha after Submit is held and the page read again |
| `snapshot.py` | an unfinished run saves URL, filled values (passwords as `***`) and that site's cookies and local storage, chmod 600 under `out/`; `restore()` reopens it (section 10) |
| `fixplan.py` | improvement rounds: round 1 from his answers, round 2 from a 2-of-3 panel, salary never in a prompt; a plan that ends in a site-confirmed submission becomes that site's playbook |
| `docstore.py` | his documents for upload boxes (a reference letter he sent on Telegram goes into the next Arbeitszeugnis box) |
| `adblock.py` | ad and tracker networks aborted in both browsers, never a captcha |
| `presubmit.py`, `escalate.py` | last audit before Submit; three vendors when stuck |
| `vision.py`, `som.py`, `seers.py` | other page readers |
| `mailcode.py` | verification codes from the mailbox |
| `atscreds.py` | the one ATS password store, redacted from every log line |

---

## 8. Standing rules

`agent/flows/standing.py` is the one home for things said once that must never be asked again.

- **Languages** come from `candidate.md ## languages`. A posting that requires French, is written in
  French, or has a French title (F/H, H/F, Chef de projet, Confirmé and similar) is rejected before any
  model, tailor or apply, and checked again at hand-off. A French job was handed off and refilled once
  because the check ran only at qualify, and its page returned nothing but a firewall page.
- **Rules typed on Telegram** ("never apply to French jobs") are stored in `out/rules.json` and feed the
  same veto. The bot catches them before they can become a form answer.
- **Start date** = today plus the user's `notice_period`: 2 weeks gives 14 days, 1 month 30, 3 months
  90, immediately 7 (a form wants a future date); nothing written gives 30 (`JHW_START_DAYS`). It is
  written in the field's format, dd.mm.yyyy on German forms. `agent.py` and `escalate.py` both call it.
- **Salary has one home.** `learned.is_junk` refuses to learn any salary question, so `candidate.md`'s
  figure always wins. A learned "EUR 150.000" once outranked the profile's figure, which is why.

---

## 9. Confirmation, mail proof and the Pipeline

An application is APPLIED only on the site's own confirmation: a thank-you page with the form gone, a
confirmation URL, an application id the site minted. A click that throws no error is not a submission.

That is still not enough for green. **Confirmed** needs an email from the employer filed against that
application; a thank-you page alone is **Site only**, in amber. Mail is read with `gmail.readonly` only,
through domain-wide delegation of the sending service account (`JHW_MAIL_READ=1`); the deployed boxes are
the two in `docker-compose.web.yml`. `mailmatch.py` scores a mail against each application (floor
`MIN_SCORE = 5`): the posting id, the sender's domain, the employer's name, the role in the subject, the
timing. A tie leaves it unfiled with the reason. A mail label never moves a card; he drags his own cards.

The Pipeline (`tracker.py`) has one row per application and these stages: `tailored, applied, hr_screen,
tech, task, manager, final, offer, negotiation, signed, rejected`. A drag is optimistic and reverts if the
server refuses. A card carries the job description, the exact documents sent, his notes, attachments read
once at upload, and the correlated mail, under separate headings: what a person said and what we found are
never one list.

`digest.py` sends one mail on a day with sends and a weekly one after a quiet week.

---

## 10. Finish it myself: hand-off and saved state

When a run stops unfinished (captcha, his "next", a pause, stuck, needs a human, a failed attempt),
`snapshot.py` saves the page: URL, filled values, and that one site's cookies and local storage.

"Finish it myself in the live browser" on a job's screen queues a hand-off. It jumps the queue even in a
paused search. The worker then:

```
 saved state?  -- yes --> restore(): put the session back in the live Chrome, open the saved URL,
      |                   put the saved values back, no model call; tell him how many were restored
      no
      v
 refill: put the tailored documents back, run the engine with Submit disabled (JHW_AUTOSUBMIT=0)
      v
 ONE Telegram line with the live-browser link, then wait (at most 15 min) for:
   his "I submitted it"   the site's thank-you on that tab    "Stop waiting" / "Give up"
   a skip                 the search stopped                   a hand-off of another job
```

Only one hand-off waits at a time; a second press on a waiting job is refused with the reason, because
that once reset the job under the waiting worker so nothing could stop it. File uploads are not replayed
on restore. The job screen shows the real hand-off state (queued, being filled, waiting for you, ended)
from the server, never a stale promise.

---

## 11. People in the loop

| channel | how it works |
|---|---|
| Telegram (his only) | `jhw-ap-bot` (`agent/jhw_bot.py`) relays engine questions from `out/asks/*.json`, rewritten in plain words with the job named (a model may rephrase, never answer). It takes files as answers, the commands `next`, `skip`, `stop`, `pause`, `/password`, standing rules, and rejects: "reject 87seconds", "skip the Del Oro job", "this job is French, reject it" go to `POST /api/autopilot/worker/skip-by-text`. It says "Skipped" only when something was. |
| the ask bridge | `agent/ask.py`, `JHW_ASK_CHANNEL=bridge` on every worker; one open question at a time; a late answer is kept for the re-ask (`JHW_LATE_S` 1800 s) |
| two windows, one conversation | the bot syncs with jobhw.org every 3 s (`/api/electronic-chat/bot/sync`). What he writes on the site runs through the same `on_text()` as Telegram, and what Telegram shows also stands on the site. With the bot silent for 30 s the site answers by itself. |
| the web chat | `agent/flows/web_ask.py` relays the same ask files to `/api/electronic-chat/worker/ask` every 5 s; the first answer, web or Telegram, wins. This is how users without Telegram answer. |
| the Electronic chat | history stored per user on the server (500 messages), so PC and phone show one conversation. "skip / reject / don't apply <job>", pause, resume and stop are recognised by fixed rules and performed before any model replies. The model is told it cannot act, and `CLAIM_RX` replaces any reply that claims an action when none ran. |
| the live browser | `/novnc/live` opens his noVNC or his slot's; "Finish it myself", "I submitted it", "Give up", "Stop waiting" |

The claim guard exists because the chat once answered "Done, marked as skipped" when the chat had no way
to skip anything.

---

## 12. The learning loop

Every answer a user gives is stored once and used everywhere after that.

```
 answer (Telegram / form / web)
      -> out/memory.sqlite on the twin      only source 'human' or values a site confirmed
      -> learnsync.push every 60 s          POST /api/autopilot/worker/learned
      -> profiles.sqlite on DO              per user, the durable home
      -> learnsync.pull                     back into memory.sqlite (source 'server') + out/rules.json
      -> profiles.render_candidate_md       a new slot starts knowing everything
      -> learned_sync.py at python ship.py  his agent/userdata/candidate.md, ## learned_answers, add only

 onboarding or chat answer -> profiles.learn (source 'onboarding' / 'web')
```

- A value a model put into a form is stored as `model:<via>` and is never synced as the user's answer.
  Before that change, a model's guess would have reached his `candidate.md` as if he had said it.
- One junk rule, four doors (`learned.is_junk`, used by the store, the reader, the intents router and the
  sync): widget words, start dates, salaries, ID numbers, and questions asked back are never learned.
- The profile store normalises questions with a copy of the agent's normaliser and secret rule, and a test
  asserts both give the same result on 20 real questions.

---

## 13. Onboarding other users

The main account answers from his own `candidate.md`. Everyone else builds theirs through a question and
answer session with Electronic in the chat (`profiles.BANK`):

| group | questions |
|---|---|
| Contact | 10 |
| Work authorization | 6 |
| Self-declaration | 6 |
| Experience | 5 |
| Compensation | 4 |
| Preferences | 3 |
| Availability | 2 |
| Languages | 2 |
| **total** | **38, of which 22 required and 10 sensitive** |

The bank was ranked from what forms actually asked in the twin's logs ("Verfügbar ab" alone 20 times).
Salary and self-declarations are asked here, each self-declaration with "Prefer not to say": they are the
user's own answer, used verbatim, never generated. The start date is not asked; the notice period is, and
the date is computed from it. A non-main user who presses Start before the profile is complete gets
`409 {"detail":"profile_incomplete", ...}` and a button back into the Q&A. `GET /api/profile` returns
`complete: true` for the main account, so the banner and the badge never show for him.

---

## 14. The standby pool

Two extra Chrome and worker stacks (`slot1`, `slot2`) sit on the twin, defined but asleep (Compose profile
`pool`: no containers, no CPU, no RAM) until another user starts a search.

- **Lease.** `pool.acquire` gives the user a free slot or a place on the waitlist. A lease is released after
  600 s idle, after 2 h when someone is waiting, or when the user logs out, pauses or stops.
- **Tokens.** Each slot gets derived tokens: `HMAC(AUTOPILOT_TOKEN, "worker:slotN")[:48]` and
  `HMAC(AGENT_PROXY_TOKEN, "proxy:slotN")[:48]`. jobhw.org and the host agent derive them with one
  formula, asserted equal in `tests/test_pool.py`. A slot token claims only its leaseholder's jobs, and
  its model calls are charged to the leaseholder's budget.
- **Isolation.** A slot never receives his master token, Telegram, Tailscale, `candidate.md`, templates,
  ATS password or logs. Its `candidate.md` is the leaseholder's rendered profile (the kit).
- **Wipe.** `pool_agent.py` removes the slot's containers and browser-profile volume, deletes its folders
  and lease, then measures what is left before it reports `pool/wiped`. A wipe that left something is not
  reported and the slot stays out of service. A slot still holding the last user's files is wiped before a
  new lease starts.
- **Restart.** The same host agent executes the restart button: `worker` force-recreates the worker;
  `browser` restarts the browser, then Stagehand and the worker; `all` recreates the main stack (never the
  slots, never with `--remove-orphans`). Each request id runs once and the result is posted back.

Not measured: RAM with his stack and both slots active at the same time.

---

## 15. The home bridge and the route switch

Some sites block the server's address (CloudFront "Request blocked"). `jhw-ap-tailscale` joins his
tailnet and uses his PC as an exit node, so traffic can leave through his home IP.

The route switch on Job Scout (his account only) has three positions (`autopilot.ROUTES`):

| route | what the sites see |
|---|---|
| `auto` (default) | the server's address; his home IP only for a site that blocks the server |
| `home` | his home IP for every site, including every tab in the live browser |
| `server` | the server's address only |

The worker reads the route from every claim, idle ones included, and applies it before a job starts. For
`home` it writes `out/route/chrome_proxy`, and `run-chrome.sh` relaunches Chrome with `--proxy-server`.
The bridge is reported as on only when the address it leaves from differs from the twin's; a bridge that
answers but leaves from the twin's own address is reported as having no exit node. Every application
records which address the site saw.

---

## 16. Models, Jev and the wallet

All models run on DigitalOcean Serverless Inference (OpenAI-compatible), and every call from the twin goes
through jobhw.org's `/v1` proxy so the wallet sees it.

| what | value |
|---|---|
| the chain, four vendors so no shared failure domain | `deepseek-v4.1-flash-1214`, `mistral-3-14B`, `openai-gpt-oss-120b`, `kimi-k2.6` (`resume_consensus.CHAIN`) |
| retired, kept as data | `deepseek-3.2`, `gemma-4-31B-it`, `llama-4-maverick` (`RETIRED_MODELS`; `tests/test_model_chain.py` finds every home of a model id) |
| roles (`llm.py`) | answer, driver, extract, content, chat, fast: deepseek; fallbacks: mistral; vision, `fast2` and the form agent (`form`): `nemotron-3.5-super-vl`; speak: kimi; people search (`search`, `search2`, `search3`): deepseek, nemotron, kimi, `confirm`: kimi |
| qualifier (`qualify.py`) | free title veto and keyword gate first, then votes: deepseek, mistral, kimi on a split; two yes qualify, two no reject, one model never decides alone; bar 6, or 5 for a technical title |
| release panel (`deploy/stagegate/quorum.py`) | 2 soldiers (deepseek, mistral) and 2 auditors (gpt-oss, kimi); advisory; halts a green gate only when at least 2 dissent including at least 1 NO-GO |

### 16.1 Jev

Jev is TypeSafe's System One scorer on DigitalOcean: `POST /v1/systemone`, model `typesafe-jev-1.13.0`
(code default `JEV_MODEL`). It answers typed questions (yes/no, a choice, a score) with a calibrated
confidence and cannot return free text (`backend/app/jev.py`).

- Its key is his own `JEV_API_KEY`, asked once by `keyprompt.py` during `python ship.py`. No key means
  Jev is off, and it says so once. The general DigitalOcean key is never reused for it.
- Confidence below 0.6 (`JEV_MIN_CONFIDENCE`) is an abstention, not a vote. Timeout 8 s.
- A 401, 402, 403 or 404 trips a breaker for 3600 s (`JEV_BREAK_S`, `evt=jev_refused`).
- Price $0.042 per million input tokens, output free (`llm_events.py`).
- The engine reaches it only through `jobhw.org/v1/systemone`, token required and metered.

Jev is used in four places: a qualifier vote, intents routing (which stored answer fits this question),
PlayJev placement (which page element gets which value, `@filed/playjev 0.1.0` in
`agent/stagehand-svc/package.json`), and jev-step (the driver's next action, adapted from
browser-use/jev-ultrafast, MIT).

### 16.2 The wallet

`llm_meter.py` gates every paid call before it is made and records it after, at four chokepoints:
`llm.chat`, `llm.complete`, `qwen.chat_stream`, `proxy.chat_completions` (`tests/test_security_console.py`).

| cap | code default |
|---|---|
| service per day | $40.00 (`JHW_DAILY_USD`), $20 of it for the search for companies and people - his account $20, each pool user's Electronic work $5 / 450 calls per hour |
| per user per day | $0.75 (`JHW_USER_DAILY_USD`) |
| per user per hour | 120 calls |
| his account and the twin's proxy calls | the whole $10 and 1500 calls an hour |
| a call whose tokens are unknown | charged $0.01 and marked `estimated` |

It fails open on a storage fault and closed on the budget. A refusal is a 429 with `Retry-After`, never a
500. `spend_watch.py` compares our ledger (who spent) with DigitalOcean's month-to-date (whether), against
a median baseline that excludes today; a model called for the first time today is itself a finding.

---

## 17. The Tailor

`electronic.py` and `resume_consensus.py` turn a job description into a tailored resume and cover letter.

- An author model drafts both; an auditor of a different model and a different vendor reviews
  (`pick_auditor`). With no distinct auditor left, the audit is refused, not faked.
- A draft must clear a depth floor (resume 900, cover 700, top-5 cover 500 characters of prose) or the next
  model writes it.
- A revision is refused if it drops an employer, loses more than 20 % of the prose or empties a section; an
  audit round that condemns more than 60 % of bullets is refused whole. Every refusal is recorded and shown
  as a warning.
- The top-5 cover letter is exactly five reasons, each with proof.
- Projects come from his portfolio by arithmetic (posting words against each project's stack, tags and
  title), never a model, and the match is labelled.
- Files are named `resume_<employer>_<role>[_N].pdf`, numbered from what is on disk (`docnames.py`). Every
  run streams a log to the page and writes it beside the documents.
- The employer is read from the posting first, from a model only if the name appears verbatim in the
  posting, then from the URL, and the source is recorded.

---

## 18. Release: ship.py, the gates, CI

### 18.0 `python ship.py`: the one road, since 24 December 2026

The PC opens a pull request, waits for the gate, merges and follows GitHub: gate and build side by side, scan and signature, the
twin with a reboot, the owner's yes, production (backup, pull, check, back by itself), aftercare. Electronic is tested on the twin
before the yes when `agent/` changed; no flag is needed. The table is in `docs/CICD.md`, part 0.

### 18.1 `python ship.py --direct`: the emergency road

```
 1/6  TESTS          files compiled, ruff F821/F811/F822, every suite and selftest, authz audit
      learned answers merged into candidate.md; Jev / Tailscale keys asked once (never under --test)
 2a/6 TWIN LOCK      /opt/jobhuntwow/.staging.lock on the twin, 90 min staleness, waits up to 3600 s
 2/6  COMMIT + PUSH  GitHub holds the code; it is not in the deploy path
      twin snapshot  out/twin-before-<time>.txt, before anything touches the twin
 3/6  STAGING GATE   website on the twin: 29 checks, REBOOT (boot id must change), 29 again,
                     completeness, 4-model panel  ->  61 expected checks
 3b/6 AUTOPILOT GATE agent stack on the twin (detached build, worker force-recreated): 16 checks
 4/6  DEPLOY WEB     deploy_direct.deploy(): ONE ssh session, image built on the droplet, Caddy block
 5/6  VERIFY         public site + code hash inside the container; then the twin's worker must reach it
 6/6  SAFE POINT     tag, only after verification
```

The 29 website checks: container_running, container_healthy, restart_count, no_published_ports,
runs_as_nonroot, secret_not_baked_into_image, api_health, api_auth, app_served, spa_shell,
spa_assets_served, html_nocache, api_404_is_json, datadir_writable, data_persists, chat_stream_delivers,
agent_proxy_path, job_session_minted, job_completes, job_artifacts_rendered, auditor_not_author, engine_fresh,
image_is_current, frontend_fresh, events_written, probe_paths_are_refused, security_alert_fires, disk,
memory (`deploy/stagegate/gate.py::EXPECTED`). The gate proves a check by its own evidence: a document
must name the candidate and carry the job's terms, not just have a byte count; `events_written` looks for a
nonce this pass created; `security_alert_fires` counts the difference before and after its own probes.

The 16 agent checks: ap_browser_healthy, ap_stagehand_healthy, ap_worker_running, ap_bot_running,
ap_no_restarts, ap_cdp_answers, ap_stagehand_health, ap_novnc_local, ap_novnc_vpc, ap_novnc_not_public,
ap_worker_has_token, ap_worker_graph_builds, ap_engine_imports, ap_forms_replayed, ap_tailscale_up, ap_pool_ready
(`autopilot_deploy.py::GATE_NAMES`).

A missing check is a failure, not a smaller pass. The panel can only halt a green gate, never pass a red
one, and the maintainer can override a halt with `python ship.py --override-panel`.

### 18.2 The test battery

136 files are named in `do_tests()`, and the `tests/` and `backend/tests/` suites carry 2365 `ck(` assertion
sites (a lower bound; the run-time count is higher). The suites run offline, without SSH, and without the
Playwright package. Guards worth knowing about: `tests/test_secret_scan.py` (the gitleaks allowlist, 9 of
at most 9), `tests/test_claude_md_size.py` (`CLAUDE.md` at 39,934 of 40,000 bytes),
`tests/test_model_chain.py`, `tests/test_chat_open_wallet.py` (every route locked), and the
`tests/test_autopilot.py` sections that run the worker loop, the hand-off and the deploy scripts.

### 18.3 CI

| workflow | trigger | jobs |
|---|---|---|
| `ci.yml` | push, pull request, manual | `quality-and-secrets`: `python ship.py --test` in `Dockerfile.ci` (Python 3.12, ruff, no Node, no Playwright), no secrets, `--network none`, read-only checkout |
| `pipeline.yml` | push, manual | cancel older waiting runs, gate, build once, Ever Jobs, scan + signature, staging on the twin, the owner's yes, production, aftercare |
| `codeql.yml` | push, weekly | code scanning, results under Security |

---

## 19. Observability and security

- **Events.** One JSON object per line (`ts, service, evt, ...`) to `/var/log/colt/events.log`, shipped by
  the estate's promtail to its single Loki and Grafana. One `evt=http` writer per request, nominated in
  `main.py`.
- **Alerts.** `alerts.py` sliding-window rules to Telegram (plain text) and email; delivery is off on the
  twin (`ALERT_DELIVERY=0`) so a synthetic gate run never pages anyone.
- **Shield.** `perseus_client.py` works at the HTTP layer only, never the firewall; an authenticated
  session is never blocked.
- **Headers.** HSTS, nosniff, framing denied, a strict CSP (`script-src 'self'`, the landing page's one
  inline script by hash), COOP and CORP; everything under `/api/` is `no-store`.
- **Probes.** `spa_guard.py` gives a probe-shaped unknown path a 404 instead of the SPA shell, which is what
  lets the alert rules see scanners at all.
- **Visitors.** Three buckets (visitor, client, unjudged), decided by the path, never the user agent.
- **Console.** `/security` and `/users` are admin-only on the server; a source that cannot be read shows
  `None` with a caveat, never 0.

---

## 20. The rules that hold everywhere

1. Models advise; deterministic code decides every side effect: what is stored, applied, sent, skipped,
   restarted.
2. APPLIED only on the site's own confirmation; green Confirmed also needs the employer's email.
3. Salary and self-declarations come only from the user's own answer.
4. Never apply on a job board; find the employer's own posting or skip.
5. A reply never claims an action that did not run.
6. Secrets never in git, a log line or argv; the repository is public.
7. One home per value, and a test derives the homes.
8. One command per product: `python ship.py` (and `--autopilot` for the agent); `python jhw.py` for the
   local sandbox.

---

## 21. Known limits and what is not built

These are recorded in `docs/decisions/2026-12.md` as not verified or not built at the time of writing.

| area | limit |
|---|---|
| saved state | restoring a session was tested against a fake browser, not a real ATS; uploaded files are not replayed on restore |
| restart button | the host agent's executor is tested with injected commands; not yet seen running on the twin |
| standby pool | RAM with his stack and both slots active at once was not measured |
| mail proof | depends on `gmail.readonly` domain-wide delegation in the Workspace admin console; until it is granted every card says the mailbox is not being read |
| standing rules | a free-text "never apply to X" is stored, but only the language part is enforced by code |
| Stagehand | off by default; its agent failed on every run |
| Workday | the generic `flows/workday.py` path is experimental and off (`JHW_WD_EXPERIMENTAL`) |
| visuals | the phone layout and the Pipeline board were built and tested by source checks and a bundle build, not rendered in a browser from the build sandbox |
| site blocks | sites that block the server's address need the home bridge, which needs his PC awake |

---

## 22. Glossary

| name | meaning |
|---|---|
| Electronic | the AI agent (in code `autopilot`) and the in-site chat robot |
| twin | the staging droplet `165.245.244.174`; Electronic lives there and the release gate reboots it |
| control plane | `autopilot.py` on jobhw.org; decides what the worker does next |
| worker | `jhw-ap-worker`, the LangGraph loop that claims one job at a time |
| claim, lease | taking a job for 30 min; an expired lease is where a new worker resumes |
| screen, tailor, apply, improve | the four phases, in that order |
| hand-off | "Finish it myself": the job restored or refilled in the live browser and held for him |
| ladder | the per-field answer order inside `llm_driver` |
| Jev | TypeSafe's System One scorer on DigitalOcean |
| PlayJev | `@filed/playjev`: Jev picks the page elements, Playwright fills them |
| jev-step | Jev choosing the driver's next action |
| intents | Jev routing a form question to one of his stored answers |
| quorum | 2 of 3 vendors agreeing (qualifier, choice panel) |
| panel | the 4 reviewers of a staging run |
| slot | a standby Chrome and worker stack leased to another user |
| kit | the leaseholder's facts written into a slot's `candidate.md` |
| standing rule | something said once that must never be asked again |
| home bridge | Tailscale to his PC, so blocked sites see his home IP |
| route | auto, home or server: which address the sites see |
| Board only | a job listed only on a job board; never applied on there |
| Site only, Confirmed | thank-you page only; plus the employer's email |
| safe point | the git tag written only after a verified release |
