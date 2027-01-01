# jobhw.org - the traced fact inventory

This file is the single source for the architecture diagram (`docs/autopilot_architecture.svg`),
`docs/onboarding/DEVELOPER-ONBOARDING.md` and the S4biz onboarding deck. Every line names where it was
read: a file and symbol, or the command whose output was measured. Nothing here is remembered or
estimated. "Code default" means the value in the source; "deployed" means the value the compose file or
deploy script sets. Where something was not measured, it says so.

Names: the product is **jobhw.org** (the cabinet is branded *JobHunt WOW*). The AI agent is called
**Electronic** (after the Soviet children's sci-fi robot boy). In code, routes and file names it is still
`autopilot` (`backend/app/autopilot.py`, `/api/autopilot/*`, `agent/autopilot_worker.py`); the rename was
deliberately done in user-facing text only, because `/api/*` is a contract (`tests/test_mobile_layout.py` §4).

---

## 1. The estate

| fact | value | source |
|---|---|---|
| production droplet | `64.225.108.200`, FRA1 | `estate.py::PRODUCTION` |
| staging twin | `165.245.244.174`, FRA1, same size/image/region | `estate.py::STAGING` |
| twin override | `JHW_STAGING_HOST` (or the sibling's `STAGING_HOST`); `none/off/0/skip/-` switches the gate off | `estate.py::STAGING_ENV`, `OFF` |
| twin == production | refused by the gate (`NO-GO`) | `estate.py::twin_is_production`, `tests/test_gate_integrity.py` §9 |
| reverse proxy | the shared Caddy owned by the sibling estate (`videodead-caddy-1`); jobhw.org adds ONE marker-scoped vhost block | `deploy/fix_caddy.py`, root `CLAUDE.md` |

### 1.1 Production: the website (`docker-compose.web.yml`)

One service, measured with `yaml.safe_load`:

| service | container | image | ports | memory / cpu | healthcheck | hardening |
|---|---|---|---|---|---|---|
| `jhw-web` | `jhw-web` | `jhw-web:local` (the local name of the image pulled from GHCR; built on the droplet only with `--direct`) | none published (exposed only; Caddy reaches it on `appnet`) | `mem_limit 1g`, `cpus 1.0` | `curl -fsS http://127.0.0.1:8000/api/health` | `cap_drop: [ALL]`, `no-new-privileges:true`, runs as uid 10001 (`Dockerfile.web`, gate check `runs_as_nonroot`) |

- Volumes: `jhw_data:/data` (every SQLite store and artifact), `jhw_events:/var/log/jhw`, `colt_events:/var/log/colt` (the shared events log promtail ships).
- Environment set in compose: `DATA_DIR=/data`, `EVENTS_LOG=/var/log/colt/events.log`, `SERVICE=jhw-web`, `PERSEUS_OBSERVE_HTTP=0` (one `evt=http` writer), `JHW_PROBE_404=1`, `EVER_JOBS_URL=http://ever-jobs:3001`, `JHW_MAIL_READ=1`, `JHW_MAIL_BOXES=feranicus@s4biz.io,evgeny@s4biz.io`.
- `env_file`: `.env` (secrets, written by the deploy, chmod 600) and optional `everjobs.env`.

### 1.2 Production: the Ever Jobs sidecar (`docker-compose.everjobs.yml`)

| service | image | memory | user | rootfs | notes |
|---|---|---|---|---|---|
| `ever-jobs` | `ever-jobs:${EVER_JOBS_SHA}` built from `ever-co/jobs` pinned to `9ef12fdb32726f4ea1ab31801e9975bd3470a41d` | `1g`, cpus 1.0 | `1000:1000` | read-only | no published port, API-key auth on, key minted on the box (`tests/test_ever_jobs_sidecar.py`) |

### 1.3 Other compose files in the repo

| file | services | where it runs |
|---|---|---|
| `docker-compose.yml` | `backend` (1g), `frontend` (256m, `127.0.0.1:8090:80`) | local development (`README`) |
| `docker-compose.obs.yml` | `loki 3.0.0` (512m), `promtail 3.0.0` (256m), `grafana 11.1.0` (512m, `127.0.0.1:3000`) | optional local stack; production ships to the sibling's single Loki (`videodead-loki-1`, root `CLAUDE.md`) - not measured from here |

### 1.4 The staging twin: Electronic's runtime (`agent/docker-compose.autopilot.yml`, project `jhw-autopilot`, root `/opt/jhw-autopilot`)

Nine services, measured with `yaml.safe_load`:

| service | container | image | network | published ports | memory / cpu | profile | healthcheck |
|---|---|---|---|---|---|---|---|
| `jhw-browser` | `jhw-ap-browser` | `jhw-agent:twin` | own | `127.0.0.1:9090` + `${AP_PRIVATE_IP}:9090` (VPC only) | 1536m / 1.0 | always | CDP `curl 127.0.0.1:9222/json/version` |
| `jhw-stagehand` | `jhw-ap-stagehand` | `jhw-stagehand:twin` | `service:jhw-browser` | none | 768m / 0.75 | always | `fetch(127.0.0.1:8081/health)` |
| `jhw-autopilot` | `jhw-ap-worker` | `jhw-agent:twin` | `service:jhw-browser` | none | 768m / 0.75 | always | python import of the graph; `init: true` (reaps zombies) |
| `jhw-bot` | `jhw-ap-bot` | `jhw-bot:twin` | own | none | 256m / 0.25 | always | `import httpx` |
| `jhw-tailscale` | `jhw-ap-tailscale` | `tailscale/tailscale:v1.104.7` | own | none | 192m / 0.25 | `home` | `tailscale status` |
| `jhw-slot1-browser` | `jhw-ap-slot1-browser` | `jhw-agent:twin` | own | `127.0.0.1:9091` + VPC `:9091` | 1024m / 0.75 | `pool` | CDP |
| `jhw-slot1-worker` | `jhw-ap-slot1-worker` | `jhw-agent:twin` | `service:jhw-slot1-browser` | none | 512m / 0.5 | `pool` | python import |
| `jhw-slot2-browser` | `jhw-ap-slot2-browser` | `jhw-agent:twin` | own | `127.0.0.1:9092` + VPC `:9092` | 1024m / 0.75 | `pool` | CDP |
| `jhw-slot2-worker` | `jhw-ap-slot2-worker` | `jhw-agent:twin` | `service:jhw-slot2-browser` | none | 512m / 0.5 | `pool` | python import |

- Volumes: `ap_browser_profile`, `slot1_profile`, `slot2_profile`, `ap_tailscale_state`.
- Every worker, the bot, stagehand and tailscale run `cap_drop: [ALL]` (the browsers do not).
- The worker's CODE is bind-mounted read-only per file (`agent.py`, `autopilot_worker.py`, `ask.py`, `obs.py`, `tailor.py`, `stealth.py`, `flows/`, `templates/`, `userdata/`), so its image rarely changes; the deploy therefore force-recreates it every release (`autopilot_deploy.py::BUILD_SH`, `up -d --no-deps --force-recreate jhw-autopilot`), and a test asserts every module the worker imports is both shipped and mounted (`tests/test_autopilot.py` §39).
- Every worker uses `JHW_ASK_CHANNEL=bridge` (his and both slots), asserted in `tests/test_autopilot.py`.
- noVNC is never on `0.0.0.0` (asserted: `tests/test_autopilot.py`, gate check `ap_novnc_not_public`). The VPC address is read from `eth1` at deploy (`autopilot_deploy.py::script`).
- The home bridge is a compose PROFILE: `COMPOSE_PROFILES=home` is written to `.env` only when `autopilot.env` carries `TS_AUTHKEY`.

### 1.5 Systemd on the twin (written by `autopilot_deploy.py::script`)

| unit | what | interval |
|---|---|---|
| `jhw-ap-watchdog.timer` -> `/usr/local/bin/jhw-ap-watchdog.sh` | restarts a HUNG Chrome (alive, CDP silent), then worker + stagehand (they share its network namespace); repairs leftovers of an interrupted recreate; writes the chromium / stagehand / telegram / all logs | `OnBootSec=3min`, `OnUnitActiveSec=60s` |
| `jhw-ap-pool.timer` -> `python3 /opt/jhw-autopilot/pool_agent.py` | starts leased slots, wipes released ones, executes restart requests | `OnBootSec=2min`, `OnUnitActiveSec=30s` |
| `jhw-ap-build` (transient, `systemd-run`) | runs `build.sh` DETACHED so a dropped ssh cannot kill the image build; followed from a byte offset | per deploy |
| swap | 4 GB `/swapfile` added if none | per deploy |

---

## 2. The website (`backend/app`, FastAPI + `frontend/`, React/Vite)

### 2.1 Backend modules (`ls backend/app/*.py`; line counts of 14 Dec 2026)

| module | lines | role |
|---|---|---|
| `main.py` | 1203 | every route not in a router, auth dependencies (`require_user`, `require_admin`, `require_worker`, `_main_worker_only`, `_ap_scoped`) |
| `auth.py` / `users.py` | 574 / 206 | open self-signup, password + 6-digit email OTP on every login; logout releases a pool slot |
| `autopilot.py` | 1254 | Electronic's CONTROL PLANE: campaigns, items, claim/lease, phases, hand-off, mail proof, skip, find_items, logs, restart requests |
| `pool.py` | 308 | the standby pool: slots, leases, scoped tokens, waitlist, kit |
| `profiles.py` / `profile_routes.py` | 494 / 133 | per-user answer store on DO + onboarding bank + `render_candidate_md` |
| `electronic_chat.py` | 368 | the in-site chat: web asks, history, deterministic actions, claim guard |
| `qualify.py` | 247 | the qualifier: title veto, keyword gate, model votes, quorum |
| `jev.py` | 132 | Jev (TypeSafe System One) as a calibrated scorer |
| `electronic.py` | 1193 | the Tailor: JD in -> tailored resume + cover out |
| `resume_consensus.py` | 1421 | 4-model author / different-vendor auditor consensus, floors, contracts |
| `documents.py` / `docnames.py` | 551 / 272 | DOCX + PDF rendering; what a document is called |
| `portfolio.py` | 518 | project portfolio, arithmetic per-posting selection |
| `jd_ingest.py` | 774 | any job input -> clean JD text + metadata, employer ladder |
| `tracker.py` | 1235 | one row per application (the Pipeline/CRM), notes, attachments, mail |
| `attach.py` | 389 | files on a card, text extracted once |
| `gmail_read.py` / `mailmatch.py` / `mailwatch.py` | 311 / 287 / 237 | read the mailbox, correlate to an application, file it |
| `digest.py` / `daily_report.py` | 285 / 219 | daily/weekly "what went out" mail; usage report |
| `scout.py` / `scout_run.py` | 123 / 344 | Job Scout search; a search as a run with Stop/Continue |
| `ats_feed.py`, `boards_sweep.py`, `stapply.py`, `techmap.py`, `startup_db.py`, `jsonld.py`, `ever_jobs.py` | - | the job sources (§3) |
| `titles.py` | 177 | one role, many languages (fixed word list, never a model) |
| `resolve.py` | 91 | a board-listed job -> the employer's own posting in our ATS index |
| `usjob.py` | 107 | is this a US job; his US-presence answers |
| `datastatus.py` | 230 | Job Scout's data-status card |
| `credits.py` | 77 | every third-party source + licence |
| `llm.py` | 278 | role -> model routing |
| `llm_meter.py` / `llm_events.py` / `spend_watch.py` | 472 / 144 / 313 | the wallet, per-call events, spend anomaly watch |
| `proxy.py` | 294 | the `/v1` OpenAI-compatible proxy + `/v1/systemone` (Jev) |
| `qwen.py` | 92 | async chat-stream client (name kept; serves the chain, not Qwen) |
| `novnc.py` | 132 | `/novnc/*` proxy to the twin's VPC noVNC (his: 9090, slot N: 9090+N) |
| `observability.py`, `telemetry.py`, `alerts.py`, `notify.py`, `threat_intel.py`, `abuse_report.py` | - | events, alerts, Telegram + email |
| `security.py`, `security_headers.py`, `spa_guard.py`, `visitors.py`, `hosts.py`, `geoip.py`, `admin_users.py` | - | operator console, CSP/headers, SPA 404 guard, visitor buckets, canonical host |
| `perseus_client.py` | 2048 | the estate's shield client (copied file, stdlib only) |
| `store.py`, `settings.py` | 49 / 24 | small JSON store, settings |

### 2.1b The other backend modules (29 Dec 2026, first sentence of each file)

| module | role |
|---|---|
| `approach.py` | the letter opens with the employer's most important task and one case of his for it |
| `baseline.py` | HIS BASELINE RESUME, for EVERY job. |
| `botcheck.py` | every hour: errors of the Telegram bot, new failed forms, and is anything going out? |
| `countryfix.py` | "WRONG COUNTRY RESUME": he says which country a job is in, and the papers follow. |
| `coverguard.py` | code takes out of a letter what speaks against him |
| `doclang.py` | THE DOCUMENT'S LANGUAGE AND ITS FIXED WORDING. |
| `engagement.py` | WHAT KIND OF ENGAGEMENT IS THIS JOB? |
| `firsthand.py` | A LETTER SPEAKS AS "I", FROM THE RIGHT HOME. |
| `lessons.py` | Electronic LEARNS from every job he rejects, with his reason. |
| `linkedin.py` | WHO CAN OPEN THE DOOR: for every open application the people he already knows at that company, and the people who are responsible for the job, each with a finished person |
| `mailcare.py` | MAIL HEALTH, daily: why letters came back, blocklists (each proven with its own test entry), SPF, DKIM, DMARC; an appeal he sends himself |
| `mailconnect.py` | "Connect my email": Gmail and Outlook of any user (send only), or "I send it myself"; `docs/EMAIL_CONNECT.md` |
| `netguard.py` | a page address typed by a person is opened on the public internet only: the door is at the connection, so redirects and changing names pass it too |
| `lowpay.py` | his reject rules: low-pay countries, consultants, hybrid, languages he does not speak, France |
| `members.py` | FULL MEMBERS: named people who get every feature the main account has, each with THEIR OWN things. |
| `names.py` | a web address that is gone is never printed in a document |
| `network.py` | his LinkedIn contacts (his export) at the company of a job, with texts to copy |
| `rebuild.py` | every unsent Pipeline card whose documents are OLD is rebuilt, in place, on jobhw.org itself. |
| `samejob.py` | is this the job he already has? words first, Jev when they are not sure |
| `ship_log.py` | the log of a release step that ran on GitHub, sent to the owner as a file (email + Telegram). |
| `truth.py` | WHAT THE PAPERS CLAIM STANDS IN HIS OWN FACTS, AND THEY ARE CLEAN TEXT. |
| `vault.py` | THE CREDENTIAL VAULT - ATS accounts only. |
| `vault_routes.py` | The vault's doors (backend/app/vault.py holds the rules). |
| `wanted.py` | the roles he asked for by name (presales, director ...) |
| `whyno.py` | ONCE A DAY: WHY DID HE REJECT THESE JOBS, AND WHICH NEW ONES ARE THE SAME? |
| `works.py` | which applications brought interviews; those go first |

### 2.2 The route table

Measured with `authz_audit.iter_api_routes(main.app)` -> **177 routes** (29 Dec 2026) (`/api/*`, `/v1/*`, `/novnc/*`).
`authz_audit.PUBLIC_OK` names the 7 public ones; every other route answers 401 to an anonymous caller
(the `authz` phase of `python ship.py --test`, "every non-public route refuses an anonymous caller").

| area | routes | auth |
|---|---|---|
| public | `GET /api/health` (stranger gets only `{ok:true}`), `POST /api/auth/signup`, `/login`, `/verify`, `/logout`, `POST /api/probe`, `GET /api/credits` | anonymous by design |
| account | `GET /api/me`, `GET|POST /api/connections`, `GET /api/models` | session |
| Tailor | 15 under `/api/electronic/*` (profile/evidence/photo upload, portfolio CRUD/upload/preview, `jd`, `generate`, `revise`, `applied`, `jobs`, `artifacts/{job_id}[/{filename}]`, `runlog/{run_id}`) | session (owner-scoped) |
| chat | `POST /api/chat` (stream) | session |
| Job Scout | `POST /api/scout`, `/api/scout/run` + `latest`, `{run_id}`, `results`, `stop`, `continue`, `GET /api/scout/sources`, `GET /api/scout/status` | session |
| Pipeline | 9 under `/api/applications/*` (list, detail, patch, notes, attachments, reread) | session |
| Electronic chat | `GET /api/electronic-chat/questions`, `POST .../questions/{qid}/answer`, `GET .../jobs`, `GET .../history`, `POST .../say` | session |
| | `POST /api/electronic-chat/worker/ask`, `GET .../worker/answers` | worker token (scoped) |
| profile | `GET /api/profile`, `POST /api/profile/answer`, `POST /api/profile/skip`, `DELETE /api/profile/answer/{key}`, `GET /api/profile/candidate.md` | session |
| | `GET|POST /api/autopilot/worker/learned` | worker token (scoped) |
| Electronic (user) | `GET /api/autopilot/status`, `POST /start`, `/rescore`, `/campaign/{campaign}/{action}`, `/baseline/{campaign}`, `GET /item/{id}`, `POST /item/{id}/letters` (Send alt emails), `/item/{id}/country` (Wrong country resume), `POST /item/{id}/skip`, `/item/{id}/handoff`, `/item/{id}/handoff/{outcome}` | session (owner-scoped) |
| Electronic (his account only) | `GET /api/autopilot/logs/{kind}`, `POST /api/autopilot/route`, `POST|GET /api/autopilot/restart` | session + `autopilot.is_main` checked in the handler |
| worker API | `claim`, `heartbeat`, `report`, `qualify`, `tailor`, `attach`, `artifact/{item}/{filename}`, `resolve`, `pause`, `requeue`, `confirm`, `kit`, `skip-by-text`, `gone`, `fresh-docs`, `consent`, `send-repaired`, `reject-by-text`, `applied-by-text` | worker token (`require_worker` -> identity `main` or `slotN`; items scoped by `_ap_scoped`) |
| worker API, his token only: the letters (27 Dec 2026) | `worker/email`, `email-people`, `people-search`, `people-cache`, `people-done`, `employer`, `mail-done` | `_main_worker_only` |
| Electronic chat, two windows | `POST /api/electronic-chat/bot/sync`, `GET .../bot/file/{fid}` (his worker only), `POST .../worker/say` (scoped); `GET .../unread`, `GET .../file/{fid}`, `POST .../upload` (session) | see left |
| worker API, his token only | `worker/logs`, `worker/baseline`, `worker/account-baseline`, `worker/answers`, `worker/home`, `pool/desired`, `pool/wiped`, `pool/restarted` | `_main_worker_only` |
| my email | `GET /api/mail`, `POST /api/mail/connect/{provider}`, `GET /api/mail/callback/{provider}`, `POST /api/mail/disconnect`, `/test`, `/i-sent-it` | session |
| admin | `GET /api/security/overview`, `GET /api/admin/users`, `/api/admin/users/{email}`, `/api/admin/users/{email}/artifacts/{job_id}/{filename}` | `require_admin` |
| other | `GET /api/visitors` (session), `POST /api/apply` (session), `GET /novnc/{path}` (session; his browser or his slot's) | |
| LLM proxy | `GET /v1/models`, `POST /v1/chat/completions`, `POST /v1/systemone` | agent proxy token (`proxy._check_auth`) or slot-derived token; charged to the caller |

### 2.3 Frontend (`frontend/src`, React 18 + Vite)

- Pages (11): `Dashboard`, `Scout`, `Pipeline`, `Tailor`, `Electronic`, `Connections`, `Security`, `Users`, `Credits`, `Login`, `Signup` (`ls frontend/src/pages`).
- Components: `ElectronicChat.jsx` (+ `.css`, the floating robot chat), `ProfileBanner.jsx`, `Sidebar.jsx`, `ErrorBoundary.jsx` (wraps both route trees).
- `api.js`: plain `fetch` with `credentials:'include'`; all calls same-origin (CSP `connect-src 'self'`, `tests/test_security_headers.py`).
- Phone layout (<= 768px): top app bar, slide-in drawer, bottom tab bar, safe-area insets, 16px inputs, 44px targets; the Pipeline board is its own viewport-bound scroll area with 244px columns (`tests/test_mobile_layout.py`).
- `tests/test_frontend_symbols.py` checks every bare call a page makes is declared or imported (the white-screen class).

---

## 3. Job Scout: where the jobs come from

| source | module | cadence (code default) | licence (`credits.py`) |
|---|---|---|---|
| ATS boards directory, swept | `boards_sweep.py` - "31,647 verified company job boards on 12 ATS" (its docstring); readers for greenhouse, lever, ashby, workable, smartrecruiters, recruitee, personio, teamtailor, bamboohr, breezy, pinpoint, rippling (+ `careers` pages) | `JHW_BOARDS_EVERY_S` 24 h, 1 s pace per ATS host | storesignalhq, CC BY 4.0 (data) + code licence |
| daily ATS feed | `ats_feed.py` (job-board-aggregator) | checked every 6 h | riley entry in `credits.py` |
| Stapply dataset (EU + IL + CH/NO/IS/LI/GB) | `stapply.py` (DuckDB + httpfs) | 2 days | CC0 1.0 |
| Israeli Tech Map | `techmap.py` (mluggy/techmap) | 2 days | ODbL 1.0 |
| Israeli startups -> their own boards | `startup_db.py` (tensorspace-ai/startup-db) | 7 days | Apache-2.0 |
| company careers pages (JSON-LD) | `jsonld.py` | in the sweep | - |
| LIVE: Ever Jobs sidecar | `ever_jobs.py` - 100 results per board; board lists from the pinned README: 107 job boards, 39 ATS, 15 other (`ever_jobs.py` selftest "(100, 107, 39, 15)") | per search | MIT |

- A search is a RUN (`scout_run.py`): 122 boards without a company, 161 with one (the 39 ATS added), in chunks so Stop keeps what was found (`tests/test_scout_run.py`).
- Only the last 30 days, aged by the OLDEST date seen (`ats_feed.py`, `ever_jobs.py` selftests).
- Titles are searched in 32 forms across languages for "project manager" (`titles.py`, `tests/test_titles_and_resume.py`).
- Credits: 7 entries (`storesignal`, `storesignal-code`, `riley`, `startupdb`, `techmap`, `stapply`, `everjobs`); `GET /api/credits` is public because the licences require attribution.

---

## 4. Electronic - the agent

### 4.1 The control plane (`backend/app/autopilot.py`, SQLite `autopilot.sqlite` under `DATA_DIR`)

- Item STATES: `queued, working, qualified, applied, rejected, hold, needs_human, failed`; FINAL: `applied, rejected, failed`; STAGES: `fetching, qualifying, tailoring, applying`.
- Lease = checkpoint: `AUTOPILOT_LEASE_S` 30 min; `AUTOPILOT_MAX_ATTEMPTS` 3; `AUTOPILOT_IMPROVE_ROUNDS` 3.
- THE ORDER (his, 2026-12-14), `phase_for(state, stage, job_id)` + `claim()`:
  1. hand-offs he asked for jump the queue (even in a paused search);
  2. abandoned work (lease expired) resumes where it was;
  3. **screen** every queued job of every active run - nothing is tailored or sent while any job is unscored;
  4. **tailor** every qualified job (its Pipeline card + resume + cover letter) - rejected jobs get no card and no documents;
  5. **email** every tailored job (`mailrun.first`), then **apply** the forms, best score first (his order, 27 Dec 2026). No form is opened while a letter can still go out; Google's limit or the brake for guessed addresses lets the forms go on. A mail to the address the posting itself names is the application (`applied`), no form follows;
  6. **improve**: up to 3 rounds on an unfinished job (`fixplan.py`), never one he moved on his Pipeline (an unreadable tracker counts as moved).
- Result labels (`_RESULT_RULES`, `result_of`): Confirmed, Not confirmed, Captcha, Your answer, Board only, Site blocked, Gave up, Stuck, Models down, Not eligible, You skipped, Paused, plus **Site only** (amber).
- **Mail proof** (`mail_proof`): green *Confirmed* needs a mail FILED against that application by `mailwatch`/`mailmatch`; a site thank-you page alone is *Site only*; a mailbox that is not being read says so.
- Route switch `ROUTES = (auto, home, server)` (`set_route`, his account only): auto = his home IP only for a site that blocks the server; home = always; server = never.
- `rescore(owner)`: re-queues rejections made by an older qualifier version; his Skip and a current-rules rejection stay.
- Hand-off (`request_handoff`, `end_handoff`, `HANDOFF_FROM`): one at a time; a second press on a waiting job is refused with the reason; stopping the search, skipping it, "Stop waiting" or handing off another job ends the wait (`report()` returns `stop` = `stopped` / `handoff:gave_up` / `handoff:superseded`; a worker that lost the job gets `not_holder`).
- `find_items(owner, text)` + `skip_item(owner, item_id, via)`: one owner-scoped resolver behind the chat's "skip <job>" and Telegram's `skip-by-text`; a skip is a rejection "Skipped by you (...)" that Start and Re-score never bring back; an applied job is refused.
- Logs the twin uploads (`LOG_KINDS`, 21 kinds): worker, engine, chromium, stagehand, llm*, models*, graph, events, telegram, tailscale, all, answers, answers_json, improve, improve_jobs, cost*, alt_email*, whyno*, people*, failures, candidate (`*` = computed on the server: `COMPUTED_LOGS`). `candidate` is the candidate.md the twin uses right now, downloaded as `candidate-<ts>.md`.
- Restart requests: `POST /api/autopilot/restart {"what": "worker"|"browser"|"all"}` (his account) stores ONE pending request; `GET /api/autopilot/pool/desired` carries `restart:{id,what}`; the host agent answers `POST /api/autopilot/pool/restarted {id,ok,out}`.

### 4.2 The worker (`agent/autopilot_worker.py`, LangGraph + SqliteSaver checkpoint `out/autopilot_graph.sqlite`)

- Graph nodes (`add_node`): `fetch -> qualify -> tailor -> browser_ok -> apply -> finish`, with `apply -> reset_browser -> browser_ok` once on a stall; `RetryPolicy` on the network nodes.
- Loop constants (code defaults): idle poll `AUTOPILOT_IDLE_S` 10 s; outage back-off capped `AUTOPILOT_BACKOFF_MAX_S` 60 s; engine timeout 1800 s; silence kill `AUTOPILOT_STALL_S` 420 s; no-progress cap `AUTOPILOT_NO_PROGRESS_S` 240 s; human-check hold `AUTOPILOT_CHECK_WAIT_S` 300 s; beat 20 s; apply tries 2; browser recycle every 10 jobs; loop watchdog dumps every thread and exits after 600 s without a tick; log upload every 60 s; postmortem pass time-boxed to 20 s; live-tab confirmation every 20 s; hand-off wait capped at 15 min (`HANDOFF_WAIT_MAX_S`).
- First statement of every pass: `learn_sync()` (push + pull of learned answers), then the claim.
- `board_redirect()` / `BOARD_HOSTS`: a job that lives only on a board (Jobicy, Himalayas, Indeed sign-in, ...) is never signed into or applied on; the employer's own posting is resolved first (`resolve.py` index, then a DuckDuckGo X-ray that counts a hit only if the page names the company and every word of the title).
- `apply_chrome_route()`: writes `out/route/chrome_proxy`; `run-chrome.sh` relaunches Chrome with `--proxy-server` (Tailscale) when the route is `home`.
- `upload_logs()` sends 15 kinds (`UPLOAD_KINDS`); slots upload none.
- Slot mode (`JHW_SLOT`): no Telegram, no home IP, no log upload, kit-written candidate.md, a different owner in the same container -> refused and the worker exits.

- `letters()` (claim phase `mail`): one job's emails, without the graph and without a browser. `flows/gone.py` answers "is there still a job behind this link" at fetch and right before the form; `POST worker/gone` -> letters or rejected.

### 4.2b The letters (26-27 Dec 2026)

- `mailapply.py`: from the account's own Gmail mailbox (main account and members); up to 4 letters a job (jobs@/info@ or the posting's address, VP or Head, HR, manager); `AUTOPILOT_EMAIL_DAY_MAX` 1900 mails in 24 h.
- `mailrun.py`: the queue (`mail_run` in `autopilot.sqlite`), one job at a time, `GAP_S` 15 s apart; `autopilot.may_mail()` is asked before every letter.
- `flows/people_graph.py`: a second LangGraph, `remembered -> own_pages -> web -> prove -> (web again, `JHW_PEOPLE_ROUNDS` 3) -> classic -> address`. A model is not a proof.
- `people_search.py`: DigitalOcean's `web_search` tool (Exa), $10 per 1,000 searches, `JHW_PEOPLE_DAILY_SEARCHES` 1400, 30 days of memory per company, country and field.

### 4.3 The apply engine (`agent/agent.py` -> drivers), routing order (read from `agent.py` around lines 545-760)

1. resume tab (`JHW_RESUME_TAB=1`, a continuation on the open form) -> `llm_driver`
2. LinkedIn Easy Apply -> `flows/easyapply.py`
3. GE Vernova Workday -> `flows/workday_gevernova.py`
4. Greenhouse -> `flows/greenhouse.py` (built from two real recordings)
5. Ashby -> `flows/ashby.py`
6. iCIMS -> `flows/icims.py`
7. Workday -> `flows/workday_wd.py` (`flows/workday.py` only with `JHW_WD_EXPERIMENTAL=1`)
8. schema-first ATS (Greenhouse API, Ashby GraphQL, Rippling, Lever baseTemplate) -> `llm_driver` with `formschema` (Stagehand skipped)
9. anything else -> Stagehand only if `JHW_STAGEHAND=1` (default 0: "its agent fails on every run"), then `flows/llm_driver.py` (generic text-DOM driver)

ATS-specific modules in `agent/flows` (56 files): ashby, greenhouse, icims, workday (+ `workday_wd`, `workday_smart`, `workday_questions`, `workday_upload`, `workday_gevernova`), easyapply, linkedin, linkedin_search, phenom.

### 4.4 Inside `llm_driver.run()` - per page, in this order (`flows/llm_driver.py` ~2360-2400)

1. **schema prefill** (`_schema_prefill` -> `formschema.py`): read the ATS's own published form, answer deterministic fields from his facts, everything else in ONE batched model call; self-declarations are never in the prompt.
0. **known answers** (`flows/known.py`, 23 Dec 2026): candidate.md in any wording, by code, no model, about 1 ms. Inside the router, every option ladder, the radio groups (`fill_radios`) and `ask.ask_human` - the one door to his phone.
2. **intents** (`_intent_prefill` -> `intents.py`): Jev routes each required question to one of HIS stored answers; code types it.
3. **PlayJev** (`_playjev_fill` -> the stagehand sidecar `@filed/playjev 0.1.0`): Jev places values, Playwright fills and reads back; a self-declaration value is never sent.
4. **the answer ladder** (`_ladder_fill`), per field (`_text_answer`, pure): US-presence -> place -> salary (candidate.md, base + bonus where the form has room) -> languages (`standing.language_answer`) -> 1 recorded knowledge (`recordings.py`) -> 2 learned (`learned.recall`) -> computed start date (`standing.start_date`) -> 4 written facts (`essay.deterministic`) -> profile; closed lists: rule -> 3-LLM panel (`choose.py`) -> the human; free text: written from his documents (`essay.py`). `_model_may_answer` returns False for anything in `choose.SENSITIVE` (salary, gender, race, veteran, disability, visa, clearance ...).
4b. **form agent** (`flows/formagent.py`, role `form` = nemotron-3.5-super-vl): with two or more required fields still open, one screenshot with numbered marks -> one short plan, vetted and executed by the driver. Never submits, never writes a salary or a self-declaration.
4c. **answer book** (`flows/answerbook.py`): what still has no answer is written from his documents (candidate.md, portfolio, LinkedIn, cover letter) before his phone rings; page trouble is parked, never asked. All page readers cross shadow roots (`flows/deepdom.py`).
5. **jev-step** (`jevstep.py`, jev-ultrafast's policy): Jev picks the next action; the text model runs only when Jev abstains.
6. the text model (`DRIVER_LADDER`: `jhw-driver` then fallbacks `jhw-driver2,jhw-driver3` via the proxy).
- Submit only on a recognised submit button (`confirm.py`: "Bewerbung senden", "Submit application", ...); the SITE's words decide (`confirm.py`); a captcha after Submit is held and re-read.
- `snapshot.py`: an unfinished run saves URL, filled values (passwords as `***`) and that site's cookies/localStorage (chmod 600, `out/`); `restore()` reopens it for "Finish it myself".
- `docstore.py` (his documents for upload boxes), `adblock.py` (ad/tracker networks aborted, never a captcha), `presubmit.py` (last audit), `escalate.py` (3 vendors when stuck), `vision.py` / `som.py` / `seers.py` (other page readers), `mailcode.py` (verification codes from the mailbox), `atscreds.py` (one ATS password store, redacted from every log).

### 4.5 Standing rules (`agent/flows/standing.py`, ONE home)

- Languages from candidate.md `## languages`; **French veto**: a posting that requires French, or is written in French, or whose title is French (F/H, H/F, Chef de projet, Confirmé ...) is rejected before any model, tailor or apply - and again at hand-off.
- Standing rules typed on Telegram ("never apply to French jobs") are stored in `out/rules.json` and feed the veto.
- **Start date** `start_date()` = today + the user's `notice_period` (2 weeks -> 14, 1 month -> 30, 3 months -> 90, immediately -> 7; none written -> `JHW_START_DAYS` 30); written in the field's format (dd.mm.yyyy on German forms). `agent.py` and `escalate.py` call it (`tests/test_autopilot.py` §45).
- **Salary has one home**: `learned.is_junk` refuses to learn any salary question (`SALARY_Q_RX`), so candidate.md's figure always wins; `llm_driver._salary_answer` by region (EU / IL / US) and "base salary ..., plus bonus" only when the label names a bonus, variable pay, OTE or the package and `salary_plus_bonus: Yes`.

### 4.6 People in the loop

| channel | how | source |
|---|---|---|
| Telegram | `jhw-ap-bot` (`agent/jhw_bot.py`) relays engine questions from `out/asks/*.json`, rewrites them in plain words (a model may rephrase, never answer), takes files as answers (`docstore`), commands `next/skip/stop/pause`, `/password`, standing rules, and "reject <job>" -> `POST /api/autopilot/worker/skip-by-text` | `jhw_bot.py` |
| ask bridge | `agent/ask.py`, `JHW_ASK_CHANNEL=bridge`, one open question at a time; late answers kept for the re-ask (`JHW_LATE_S` 1800 s) | `ask.py`, `jhw_bot.py` |
| two windows | `jhw_bot.site_loop()` syncs with `/api/electronic-chat/bot/sync` every 3 s: a message from the site runs through the same `on_text()` as Telegram, and everything Telegram shows stands in the site chat; bot silent for `BOT_ALIVE_S` 30 s -> the site answers by itself | `jhw_bot.py`, `electronic_chat.py` |
| web chat | `agent/flows/web_ask.py` relays the same ask files to `/api/electronic-chat/worker/ask` every 5 s; first answer (web or Telegram) wins | `web_ask.py`, `electronic_chat.py` |
| Electronic chat | history stored per user on the server (`CHAT_CAP` 500 messages) so PC and phone show one conversation; deterministic actions BEFORE any model ("skip/reject/don't apply <job>", pause, resume, stop); `CLAIM_RX` rewrites a model reply that claims an action when none ran | `electronic_chat.py` |
| live browser | `/novnc/live` -> his noVNC or his slot's; "Finish it myself", "I submitted it", "Give up", "Stop waiting" | `novnc.py`, `Scout.jsx` |

### 4.7 The learning loop (2026-12-14)

```
answer (Telegram / form / web)  -> out/memory.sqlite on the twin (memory.remember; only source='human' or site-confirmed)
memory.sqlite -> learnsync.push (every 60 s) -> POST /api/autopilot/worker/learned -> profiles.sqlite on DO (per user)
profiles.sqlite -> learnsync.pull -> memory.sqlite (source 'server') + out/rules.json
profiles.sqlite -> profiles.render_candidate_md -> slot kit (a new slot starts knowing everything)
profiles.sqlite -> learned_sync.py at `python ship.py` -> his agent/userdata/candidate.md (## learned_answers, add-only)
web onboarding / chat answer -> profiles.learn (source 'onboarding' / 'web')
```
- A model's form value is stored as `model:<via>` and is never synced as his answer (`llm_driver`, `tests/test_profiles.py`).
- One junk rule, four doors (`learned.is_junk`): widget words, start dates, salaries, ID numbers, questions back.

### 4.8 Onboarding Q&A for other users (`profiles.BANK`)

- 38 questions, 22 required, 10 sensitive; groups: Contact 10, Work authorization 6, Self-declaration 6, Experience 5, Compensation 4, Preferences 3, Availability 2, Languages 2 (measured from `profiles.BANK`).
- Salary and self-declarations ARE asked here, each self-declaration with "Prefer not to say"; stored as the user's own answer, used verbatim, never generated.
- A non-main user cannot Start before the profile is complete: `409 {"detail":"profile_incomplete", ...}`; his account is exempt (`/api/profile` returns `complete:true` for `is_main`).

### 4.9 The standby pool (`backend/app/pool.py` + `agent/pool_agent.py`)

- `AUTOPILOT_SLOTS` 2 (slot1, slot2), asleep until leased (compose profile `pool`).
- Released after `AUTOPILOT_IDLE_RELEASE_S` 600 s idle, or after `AUTOPILOT_MAX_LEASE_S` 2 h when someone waits; logout / pause / stop releases too; then a waitlist in order.
- Slot tokens are DERIVED: `HMAC(AUTOPILOT_TOKEN, "worker:slotN")[:48]`, proxy `HMAC(AGENT_PROXY_TOKEN, "proxy:slotN")[:48]`; asserted equal on both sides (`tests/test_pool.py` §1).
- A slot gets only its leaseholder's facts (kit) and is charged to its leaseholder's budget; never his tokens, Telegram, Tailscale, candidate.md, templates, ATS password or logs (`tests/test_pool.py`).
- Wipe = containers removed, profile volume removed, folders and lease deleted, leftovers MEASURED before `pool/wiped` is posted; a dirty slot is wiped before a new lease starts.
- Restart executor (`pool_agent.do_restart`): worker -> force-recreate the worker; browser -> browser, then stagehand + worker; all -> the main stack recreated (never the slots, never `--remove-orphans`); each id runs once.

---

### 4.10 The company, its people and LinkedIn (28-29 Dec 2026)

- `flows/employer_mail.py`: the website and address of the company. Order: the posting's own address, the applicant system's record, a link on the posting, a guess proven by the text of the site, then ONE Exa.ai search (`by_search`, kind `site`). `uncover` looks for the employer behind an agency. No proof, no mail.
- `backend/app/resolve.py::true_employer`: the employer out of "X at Deepgram - Jobicy". `BOARD_NAME`: a job board is never the employer.
- `mailrun.fill` (button "Send all missing emails", `POST /api/autopilot/alt-email/missing-preview|missing-start|missing-start-all`): jobs without emails or with a part of them, in any search, also paused; LinkedIn people too. `mailrun.idle`: the sentence that says why nothing runs.
- `arbeitsamt.py` (button "Print report to Arbeitsagentur" on the Pipeline, main account only, `GET /api/applications/report/arbeitsagentur?days=`): German PDF of every application: date, company, position, emails, status. "Absage" only when the employer said no.
- `mailapply.late`: a second letter to the same person goes out when their seven days are over (mailbox pass, three letters to one person in 30 days at most).
- `lowpay.far_east`: good Asia-Pacific countries (Singapore, Hong Kong, Japan, China, Korea, Taiwan, Australia, New Zealand, Pacific islands) are welcome when the title is senior; a stated salary there is converted and compared with the floor. India, the Philippines, Vietnam, Malaysia and the like stay refused.
- `watch.py`, THE DAILY WATCH (main account and nick@s4biz.io): job titles + places, every 24, 12 or 6 hours. LinkedIn through Ever Jobs, the own index, and an X-ray of linkedin.com/jobs/view through Exa.ai (`people_search.ask`, kind `jobs`, at most 8 questions a pass). Tables `watches`, `li_ids`, `postings` in `autopilot.sqlite`. New jobs go into one campaign with `params.watch`; `autopilot.claim` serves it before every other search. Routes `GET/POST /api/watch`, `POST /api/watch/{id}/on|off|run|delete`. `JHW_WATCH=0` switches it off. Fourth source: LinkedIn's own job alert mails in the mailbox (`from_mail`). Its own log: table `watch_log`, live on the card, `/api/watch/log.txt`.
- A FAIR NO (1 Jan 2027): `autopilot_worker.own_data()` reads Comeet's page data; the longer text of a page stays; `qualify.FAIR`, `NO_TEXT` and `NO_REASON` say what is no reason; `autopilot.requalify_unfair()` scores those jobs of 30 days again, once.
- `reuse.py`: his finished papers are the cache. `take()` answers in the shape of `resume_consensus.tailor`: the closest resume, four of his reviewed reasons chosen by arithmetic, at most one small model call. `JHW_REUSE=0` switches it off, "Write new ones" (`GenerateReq.fresh`) goes around it. `job.json` keeps it under `reused`.
- `mailrun.again`: jobs without an address have one more turn; `mailrun.employer`: the name an agency had hidden.
- `backend/app/linkedin.py` + `network.py`: people he knows at the company and the proven people, each with a finished message. HE presses Send; nothing signs in to LinkedIn to write. One person once in 21 days.
- `backend/app/members.py`: who has letters, home address and LinkedIn: the main account and the named members, each from their own mailbox after a yes. Everybody else: letters after they connected a mailbox.
- `backend/app/mailconnect.py`: any user connects Gmail or Outlook (send only, the permission encrypted), or chooses "I send it myself". `members.route(owner)` decides the road, never the From line. 100 mails a day per mailbox, 10 jobs with letters per user, 100 for all connected users.
- `backend/app/samejob.py` (Jev: the same job?) and `lowpay.py` (languages, France, low pay; Jev: is the language needed?) run before scoring.

### 4.11 The files of the engine (`agent/flows/*.py`, `agent/*.py`; first sentence of each file not named above)

| module | role |
|---|---|
| `answer_ladder.py` | Answer ladder for closed-list and short-text ATS questions. |
| `answerbook.py` | THE ANSWER BOOK: a question his file has no line for is ANSWERED FROM HIS DOCUMENTS, not sent to his phone. |
| `ashby.py` | ASHBY — deterministic driver for jobs.ashbyhq.com. |
| `ashby_form.py` | THE WHOLE ASHBY FORM, QUESTION BY QUESTION. |
| `autofill.py` | Generic ATS autofill — the 'password-manager' engine, done ours + open. |
| `bench.py` | EVERY FORM THAT ONCE BEAT US IS FILLED AGAIN BEFORE A RELEASE. |
| `canary.py` | one line per application, and a comparison of kept browser sessions with new ones |
| `conduct.py` | CONDUCT — how this engine behaves TOWARD a target site, and when it must stop and hand over. |
| `converse.py` | A REAL CONVERSATION WITH CLEAR ACTIONS — not a password prompt with nowhere to go. |
| `deepdom.py` | ONE home for reading a page that is built from web components. |
| `easyapply.py` | Deterministic LinkedIn EASY APPLY — built from a REAL codegen recording (agent/recordings/easyapply.py). |
| `employer_mail.py` | WHERE CAN THIS EMPLOYER BE WRITTEN TO?. |
| `episodes.py` | ONE FAILED RUN, ONE RECORD, WITH ITS KIND DECIDED BY CODE. |
| `failures.py` | THE FAILED APPLICATIONS IN ONE FILE. |
| `formagent.py` | THE FORM AGENT: NVIDIA Nemotron 3.5 Super VL looks at the page ONCE and plans every field still open on it. |
| `gone.py` | IS THERE A JOB BEHIND THIS LINK AT ALL? |
| `google_in.py` | "SIGN IN WITH GOOGLE" WITH THE SESSION HE OPENED HIMSELF. |
| `greenhouse.py` | GREENHOUSE — written from two REAL human recordings, not from guesses. |
| `icims.py` | Deterministic iCIMS apply — built from a REAL codegen recording (agent/recordings/icims.py, Atlassian). |
| `improve.py` | THE SELF-IMPROVEMENT LEDGER. |
| `known.py` | WHAT HE HAS ALREADY TOLD US, ANSWERED BY CODE. |
| `learned.py` | LEARNED ANSWERS — what the human told us once, reused forever. |
| `learnsync.py` | LEARN ONCE, KNOW EVERYWHERE. |
| `linkedin.py` | Deterministic LinkedIn navigation + login via Playwright (connect to the running Chrome over CDP). |
| `linkedin_search.py` | Deterministic LinkedIn job SEARCH — built from a REAL Playwright codegen recording (agent/recordings/linkedin_search.py), not from guesses. |
| `llm_driver.py` | Server-side text-DOM LLM driver — 'page-agent, but ours' (no CDN, no screenshots, no vision). |
| `memory.py` | MEMORY — one SQLite database: the audit trail, and everything the engine learns from it. |
| `onefile.py` | ONE UPLOAD BOX = ONE FILE WITH BOTH. |
| `page_agent.py` | Alibaba page-agent integration — https://github.com/alibaba/page-agent |
| `people_graph.py` | FIND THE PEOPLE, PROVE THEM, TRY AGAIN. |
| `people_mail.py` | WHO DECIDES THERE? |
| `people_text.py` | the JSON object of a model's answer, with or without words around it. |
| `phenom.py` | deterministic helpers for Phenom People career sites (see skills/ats-phenom). |
| `probe.py` | Ground-truth DOM inspector — connect to the sandbox Chrome over CDP and dump the REAL form fields, buttons, and data-automation-ids of whatever ATS page is currently open |
| `question_class.py` | Classify ATS screening questions by TEXT, not by control name or employer. |
| `quickfill.py` | A PLAIN FORM IS FILLED IN SECONDS, WITHOUT A MODEL. |
| `recorder.py` | RECORD THE FORM OF A FAILED JOB WITH PLAYWRIGHT. |
| `session_keep.py` | THE BROWSER REMEMBERS ITS SESSIONS. |
| `speaker.py` | THE FOURTH MODEL — the one that talks to the candidate, and only that. |
| `stagehand.py` | AI fallback layer of the apply stack — thin client for the Stagehand sidecar. |
| `tabs.py` | ONE JOB, ONE TAB. |
| `testbrowser.py` | ONE home for "how does a DOM self-test get a browser", and why it must not be the one you watch. |
| `workday.py` | Deterministic Workday driver — built on VERIFIED research (see agent/RESEARCH_ATS_AUTOMATION.md). |
| `workday_gevernova.py` | GE Vernova Workday adapter — DETERMINISTIC, built from the real recording (recordings/workday_gevernova.py). |
| `workday_questions.py` | Application-question fill for Workday (dates, salary). |
| `workday_smart.py` | Workday Application Questions — smart fill for ANY tenant. |
| `workday_upload.py` | hands-off resume upload for Workday apply flows. |
| `workday_wd.py` | Workday adapter (see userdata/skills/ats-workday/SKILL.md). |
| `apply_all.py` | ONE command, every job. |
| `gitops.py` | GIT AS A SECOND SOURCE OF TRUTH — and a guard so it can never leak the candidate. |
| `pool_agent.py` | THE STANDBY POOL'S HOST AGENT - runs ON THE TWIN (systemd timer, every 30 s), never in a container. |
| `scrape_job.py` | Scrape a LinkedIn job posting by ID, using the candidate's real logged-in session. |

## 5. Models

| what | value | source |
|---|---|---|
| provider | DigitalOcean Serverless Inference (OpenAI-compatible) | `llm.py`, `proxy.py` |
| tailor chain (4 vendors) | `deepseek-v4.1-flash-1214`, `mistral-3-14B`, `openai-gpt-oss-120b`, `kimi-k2.6` | `resume_consensus.CHAIN` |
| retired, data | `deepseek-3.2` (23 Nov), `gemma-4-31B-it`, `llama-4-maverick` (9 Nov) | `resume_consensus.RETIRED_MODELS`, `tests/test_model_chain.py` |
| roles | answer / driver / extract / content / chat / fast / search = deepseek-v4.1-flash-1214; answer2 / driver2 / extract_fb / content_fb = mistral-3-14B; vision, form (the form agent), fast2, search2 = nemotron-3.5-super-vl; answer3 / driver3 / search3 / confirm / speak = kimi-k2.6 | `llm.py` role table |
| qualifier | title veto + keyword gate (free), then votes: deepseek first, mistral, kimi on a split; 2 yes win, 2 no reject, one model never decides alone; bar `AUTOPILOT_MIN_SCORE` 6, `AUTOPILOT_TECH_MIN_SCORE` 5 for a technical title | `qualify.py::decide` |
| release gate panel | 2 soldiers (deepseek, mistral) + 2 auditors (gpt-oss-120b, kimi); advisory; HALTS a green gate only when >= 2 dissent incl. >= 1 NO-GO; `OVERRIDE_PANEL=1` | `deploy/stagegate/quorum.py::decide_from_verdict` |

### 5.1 Jev

- What: TypeSafe's "System One" scorer on DigitalOcean - `POST https://inference.do-ai.run/v1/systemone`, model `typesafe-jev-1.13.0` (code default `JEV_MODEL`); it answers typed questions (yes/no, choice, score) with calibrated confidence and cannot return text (`jev.py` docstring).
- Key: `JEV_API_KEY`, his own, asked by `keyprompt.py` at `python ship.py`; no key = OFF, said once.
- A Jev verdict is a VOTE: confidence below `JEV_MIN_CONFIDENCE` 0.6 is an abstention; timeout 8 s.
- Breaker: a 401/402/403/404 pauses Jev for `JEV_BREAK_S` 3600 s, `evt=jev_refused`.
- Price: `$0.042` per million input tokens, output free; key prefix `jev` / `typesafe-jev` (`llm_events.py`).
- The engine reaches it only through `jobhw.org/v1/systemone` (token required, metered) (`proxy.py::systemone`).
- Uses: the same job? (`samejob.py`), a language he does not speak needed? (`qualify.py`, `lowpay.py`), qualifier vote (`qualify.py`), intents routing (`flows/intents.py`), PlayJev placement (`@filed/playjev 0.1.0` in `agent/stagehand-svc/package.json`), next-step policy (`flows/jevstep.py`, from browser-use/jev-ultrafast, MIT).

### 5.2 The wallet (`llm_meter.py`)

- Gated BEFORE the call, recorded after, at four chokepoints: `llm.chat`, `llm.complete`, `qwen.chat_stream`, `proxy.chat_completions` (`tests/test_security_console.py`).
- Caps (code defaults): `JHW_DAILY_USD` 40.00 global (his `JHW_AUTOPILOT_DAILY_USD` 20.00; companies and people `JHW_PEOPLE_DAILY_USD` 20.00; a pool user's Electronic work `JHW_ELECTRONIC_DAILY_USD` 5.00 and 450 calls/h); `JHW_USER_DAILY_USD` 0.75 per user; `JHW_USER_CALLS_PER_HOUR` 120; his account and the twin's proxy calls `JHW_AUTOPILOT_CALLS_PER_HOUR` 1500 and the whole $10; the people search has its own purse `JHW_PEOPLE_DAILY_USD` 14.00; unknown tokens charged `JHW_UNKNOWN_CALL_USD` 0.01 and marked `estimated`.
- Fails OPEN on a storage fault, CLOSED on the budget; a refusal is 429 + `Retry-After`, `evt=llm_budget_refused`.
- `spend_watch.py`: our ledger says who, DO's balance says whether; median baseline excluding today; a model seen for the first time today is itself a finding.

---

## 6. The Tailor (`electronic.py` + `resume_consensus.py`)

- An AUTHOR drafts resume + cover; an auditor of a DIFFERENT model AND vendor reviews (`pick_auditor`; refused rather than faked when none is left).
- Depth floors: resume `JHW_TAILOR_MIN_RESUME` 900, cover `JHW_TAILOR_MIN_COVER` 700, top-5 cover `JHW_TAILOR_MIN_COVER_TOP5` 500 characters of prose; a thin draft moves to the next model.
- Revision contracts: a revision that drops an employer, loses > 20 % of the prose or empties a section is refused; an all-flags audit round (> 60 % of bullets condemned) is refused whole; every refusal is recorded and shown as a warning.
- Top-5 cover letter: exactly five reasons, each with proof; 4 or 6 is a rejected draft.
- Portfolio: selection is arithmetic (posting words vs project stack/tags/title), labelled `matched`; nothing selected when nothing matches.
- Names: `resume_<employer>_<role>[_N].pdf`, numbered from disk (`docnames.py`).
- Run log: streamed to the page while it runs and written beside the documents (`runlog.py`).

---

## 7. Pipeline, mail and digest

- Stages: `tailored, applied, hr_screen, tech, task, manager, final, offer, negotiation, signed, rejected` (`tracker.STAGES`); drag-and-drop is optimistic and REVERTS on refusal.
- Mail reading: `gmail.readonly` only, domain-wide delegation of the sending service account, `JHW_MAIL_READ=1`; boxes = code default `[GMAIL_SENDER, evgeny@s4biz.io]`, deployed `feranicus@s4biz.io,evgeny@s4biz.io` (`gmail_read.BOXES`, compose).
- `mailmatch.py`: `MIN_SCORE = 5`; a tie leaves the mail unfiled with `why_not`; a label never moves a card.
- `digest.py`: one mail per day with sends, a weekly one after a quiet week.

---

## 8. Release

### 8.0 `python ship.py` since 24 Dec 2026: the one road (`ship.py::do_road`, `deploy/pipeline/`)

The PC opens a pull request, waits for the gate, merges and follows `pipeline.yml`: gate + build side by side, scan + signature,
the twin with a reboot (section 8.1, step 6 names the checks), the owner's yes, `ship.py --promote` (backup, pull, check, goes back by itself), `ship.py --aftercare`.
Before the yes the owner's PC sends new `.env` lines and runs phase 7 below when `agent/` changed. Table: `docs/CICD.md`, part 0.

### 8.1 `python ship.py --direct` (the emergency road; every release until 24 Dec 2026), phases in order

1. `1/6 TESTS` - `do_tests()`: compile (the files named in its list), ruff F821/F811/F822, then every suite and selftest; `authz` (every non-public route 401).
2. learned answers merged into candidate.md (`learned_sync.py`), keys asked (`keyprompt.py`: Jev, Tailscale) - never under `--test`.
3. `2a/6 TWIN LOCK` - `teamlock.TWIN_LOCK` `/opt/jobhuntwow/.staging.lock` on the TWIN, 90 min staleness, waits up to 3600 s; fails open if the twin is unreachable.
4. `2/6 COMMIT + PUSH` (GitHub is the source of truth for code, not in the deploy path).
5. twin snapshot BEFORE anything touches it (`autopilot_deploy.snapshot`, saved to `out/twin-before-*.txt`, gitignored).
6. `3/6 STAGING GATE` - deploy the website to the twin, 29 checks, REBOOT (boot_id must change), the same 29 again, completeness, then the 4-model panel: **61 expected checks** = 29 + `reboot_recovery` + 29 `post_reboot_*` + 2 `evidence_complete` (`deploy/stagegate/gate.py::EXPECTED` = 29).
7. `3b/6 STAGING GATE - AUTOPILOT` - deploy the agent stack (detached build), 16 checks (`autopilot_deploy.GATE_NAMES`), reboot, checks again.
8. `4/6 DEPLOY WEB` - `deploy_direct.deploy()`: ONE ssh session, tarball, the image is BUILT ON THE DROPLET, `up -d --force-recreate`, Caddy block, verify. No Docker on his PC.
9. `5/6 VERIFY` - the public site and the code inside the container; then the twin's worker must reach the released jobhw.org.
10. `6/6 SAFE POINT` - tag, only after verification.

Gate checks (website, 29): container_running, container_healthy, restart_count, no_published_ports, runs_as_nonroot, secret_not_baked_into_image, api_health, api_auth, app_served, spa_shell, spa_assets_served, html_nocache, api_404_is_json, datadir_writable, data_persists, chat_stream_delivers, agent_proxy_path, job_session_minted, job_completes, job_artifacts_rendered, auditor_not_author, engine_fresh, image_is_current, frontend_fresh, events_written, probe_paths_are_refused, security_alert_fires, disk, memory.

Gate checks (agent, 16): ap_browser_healthy, ap_stagehand_healthy, ap_worker_running, ap_bot_running, ap_no_restarts, ap_cdp_answers, ap_stagehand_health, ap_novnc_local, ap_novnc_vpc, ap_novnc_not_public, ap_worker_has_token, ap_worker_graph_builds, ap_engine_imports, ap_forms_replayed, ap_tailscale_up, ap_pool_ready.

### 8.2 The test battery

- 136 files named in `do_tests()` (3 of them compile/attribute targets: `ship.py`, `jhw.py`, `deploy_direct.py`); 2365 `ck(` assertion call sites across `tests/*.py` + `backend/tests/*.py` (`grep -c "^\s*ck("`) - a lower bound, not the run-time count.
- Tests run offline and without Playwright on the ship machine (his `C:\Python313` has no playwright package; the gate image neither): `snapshot.restore` needs no import when a browser is injected; `test_profiles` stubs it.

### 8.3 CI (`.github/workflows`, 3 files)

| workflow | trigger | jobs |
|---|---|---|
| `ci.yml` (CI) | push, pull_request, workflow_dispatch | `quality-and-secrets` - runs `python ship.py --test` in `Dockerfile.ci`, no secrets, `--network none`, read-only checkout |
| `pipeline.yml` | push, workflow_dispatch | `gate -> build -> scan (CRITICAL stops) -> staging -> production` (approval environment, teamlock) |
| `codeql.yml` | push, weekly | `analyze` |

- gitleaks allowlist: 9 of at most 9 paths (`tests/test_secret_scan.py::MAX`).
- `CLAUDE.md`: 39,934 bytes of a 40,000-byte budget (`tests/test_claude_md_size.py::BUDGET`); the history lives in `docs/decisions/`.

---

## 9. Observability and security

- One JSON event per line (`ts, service, evt, ...`) to `/var/log/colt/events.log` (shared volume) -> promtail -> Loki -> Grafana; one `evt=http` writer per request, nominated in `main.py`.
- Alerts (`alerts.py`): sliding-window rules -> Telegram (plain text by default) + email; `ALERT_DELIVERY=0` on the twin.
- Perseus shield client (`perseus_client.py`): HTTP-layer only, never iptables; an authenticated session is never blocked.
- Security headers (`security_headers.py`): HSTS, nosniff, DENY framing, strict CSP (`script-src 'self'`; the landing page by hash), COOP/CORP; `/api/` is `no-store`.
- `spa_guard.py`: a probe-shaped unknown path gets 404, a real route the SPA.
- Visitors: three buckets (visitor, client, unjudged), gated on the path, never the user agent (`visitors.py`).
- Operator console `/security` and `/users`: admin-only, server-side, an unreadable source shows `None`, never 0.

---

## 10. The rules that hold everywhere

1. Models advise; deterministic code decides every side effect (what is stored, applied, sent, skipped, restarted).
2. APPLIED only on the SITE's own confirmation; green *Confirmed* needs the employer's email filed against that application.
3. Salary and self-declarations come only from the user's own answer, never from a model.
4. Never apply on a job board; find the employer's own posting or skip.
5. A reply never claims an action that did not run.
6. Secrets never in git, never in a log, never in argv; the repository `feranicus/jobhuntwow.com` is PUBLIC.
7. One home per value; a test derives the homes.
8. One command per product: `python ship.py` (website + `--autopilot` for the agent); `python jhw.py` is the local apply sandbox.

---

## 11. Glossary

| name | meaning |
|---|---|
| Electronic | the AI agent (in code: `autopilot`) and the in-site chat robot |
| twin | the staging droplet `165.245.244.174`; Electronic lives there; the release gate reboots it |
| control plane | `autopilot.py` on jobhw.org: decides what the worker does next |
| worker | `jhw-ap-worker`, the LangGraph loop that claims one job at a time |
| claim / lease | taking a job for 30 min; an expired lease is the checkpoint a new worker resumes from |
| screen / tailor / apply / improve | the four phases, in that order |
| hand-off | "Finish it myself": the job refilled (or restored) in the live browser and held for him |
| ladder | the per-field answer order inside `llm_driver` |
| Jev | TypeSafe's System One scorer on DigitalOcean |
| PlayJev | `@filed/playjev`: Jev selects page nodes, Playwright fills them |
| jev-step | Jev choosing the driver's next action (`jevstep.py`) |
| intents | Jev routing a form question to one of his stored answers |
| quorum | 2 of 3 vendors agreeing (qualifier, choose panel); 2-dissent halt rule on the gate panel |
| panel | the 4 reviewers of a staging run (2 soldiers, 2 auditors) |
| slot | a standby Chrome + worker stack leased to another user |
| kit | the leaseholder's facts a slot writes into its own candidate.md |
| standing rule | something said once that must never be asked again (`standing.py`, `rules.json`) |
| home bridge | Tailscale to his PC, so blocked sites see his home IP |
| route | auto / home / server: which address the sites see |
| board only | a job listed only on a job board; never applied on there |
| Site only / Confirmed | thank-you page only / plus the employer's email |
| safe point | the git tag written only after a verified release |

---

Measured on 2026-12-14 at git HEAD `c3e416c` ("ship 2026-12-14 20:40"); `git status --porcelain` was empty when measured (the working tree matched HEAD).
