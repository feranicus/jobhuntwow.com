# JobHuntWOW

**Turn a chaotic job search into a WOW dashboard.** Zero manual data entry, KISS by design.

JobHuntWOW is two cooperating pieces:

| Component | What it is | Where it lives | Hosting |
|-----------|-----------|----------------|---------|
| **`jobhuntwow.com`** (landing + tracker) | Marketing site + the automated interview tracker: **Gmail → Google Apps Script → Google Sheets → React dashboard**. Zero app backend (Apps Script IS the backend). | repo `github.com/feranicus/jobhuntwow.com` | **Droplet** — the shared videodead Caddy serves the static build from `/srv/jobhuntwow`; deployed by `deploy_jobhuntwow_caddy.py`. (DNS A → 64.225.108.200; the repo's GitHub-Pages workflow is legacy/unused.) Data + SSO via Google Apps Script. |
| **`jobhuntwow-app`** (this folder) | The interactive cabinet: **React (Vite)** front end + **FastAPI** back end with **Hermes** chat on real **Qwen** via DigitalOcean Serverless Inference, plus Job Scout / Apply-Driver. | **this project** | Docker on the droplet at `app.jobhuntwow.com` |

This README documents **`jobhuntwow-app`**. For the tracker/landing see the `jobhuntwow.com` repo.
For the plan to split this out of the Colt monorepo into its own repo, see **[SEPARATION.md](SEPARATION.md)**.

## What it does (app)

- **Hermes chat** — streaming assistant on real Qwen (DO Serverless Inference, OpenAI-compatible).
- **Job Scout** — search jobs by query/location/remote (v0.1 returns realistic samples; the real
  LinkedIn + company-site scout plugs into `backend/app/scout.py`).
- **Pipeline** — interview pipeline board.
- **Connections** — store per-user integration settings.
- **Apply-Driver** — `/api/apply` stub where the ATS auto-apply agent lands next.

## Architecture (one breath)

```
Browser ── app.jobhuntwow.com ──> Caddy (videodead) ──> frontend (nginx :80)
                                                          │  /api/*  ──> backend (FastAPI :8000)
                                                          │                 └─> Qwen (DO Serverless Inference)
                                                          └─ static React (Vite build)
```

Full detail in **[ARCHITECTURE.md](ARCHITECTURE.md)**.

## Quick start (Docker)

```bash
cp .env.example .env         # put your doo_v1_... key in DO_INFERENCE_KEY
docker compose up --build
# app:  http://localhost:8090        api: proxied at /api
```

## Preview the GUI locally (one command)

```
python preview.py
```

Starts the real backend (127.0.0.1:8000) and Vite's React dev server (127.0.0.1:5173, hot reload),
creates a local preview account, prints its login and opens the browser. The login code is shown on
the login page (`AUTH_DEV_ECHO_OTP`, mailer off - local only). Its own data lives in
`out/preview-data/` (gitignored), never jobhw.org's. Live boards and the autopilot worker are not
available locally; the daily ATS index is. Ctrl+C stops both servers.

## Quick start (dev, hot reload)

```bash
# backend
cd backend && pip install -r requirements.txt && \
  DO_INFERENCE_KEY=doo_v1_... uvicorn app.main:app --reload   # :8000

# frontend (new terminal)
cd frontend && npm install && npm run dev                     # :5173, proxies /api
```

## Configuration (`.env`)

| Var | Meaning |
|-----|---------|
| `DO_INFERENCE_BASE_URL` | DO Serverless Inference base (`https://inference.do-ai.run/v1`) |
| `DO_INFERENCE_KEY` | your `doo_v1_...` key (**secret** — never commit) |
| `QWEN_MODEL` | exact model id, or blank to auto-pick the first `/api/models` result |
| `DATA_DIR` | backend data dir (default `/data`, a Docker volume) |
| `CORS_ORIGINS` | allowed origins (`*` in dev; lock down in prod) |

**The wallet** (see `SECURITY.md`). Every one of these has a working default; set them only to move
a limit. The gate is asked BEFORE each model call and fails open on a storage fault, closed on the
budget.

| Var | Default | Meaning |
|-----|---------|---------|
| `JHW_DAILY_USD` | `40.00` | the whole service's AI spend per UTC day, a hard stop for everybody together |
| `JHW_PEOPLE_DAILY_SEARCHES` | `1400` | web searches a day for the people a letter goes to ($0.01 each) |
| `JHW_PEOPLE_DAILY_USD` | `20.00` | their purse: the searches and their tokens |
| `JHW_USER_DAILY_USD` | `0.75` | one account's share of it (self-signup is open) |
| `JHW_USER_CALLS_PER_HOUR` | `120` | per-account rate limit |
| `JHW_CALLS_PER_HOUR` | `2500` | service-wide rate limit |
| `JHW_AUTOPILOT_CALLS_PER_HOUR` | `1500` | his account and his twin's proxy calls |
| `JHW_AUTOPILOT_DAILY_USD` | `20.00` | their daily share, for his account and for the twin each |
| `JHW_ELECTRONIC_DAILY_USD` | `5.00` | Electronic working for ONE pool user (worker/slot token only - never the chat) |
| `JHW_ELECTRONIC_CALLS_PER_HOUR` | `450` | its rate: his measured peak (374 calls in 60 min) + ~20% |
| `JHW_UNKNOWN_CALL_USD` | `0.01` | what a stream with no usage block costs against the caps |
| `JHW_METER_DB` | `$DATA_DIR/llm_meter.sqlite` | the ledger |
| `DO_API_TOKEN` | unset | lets `spend_watch` read the VENDOR's month-to-date usage. Without it that half honestly reports "unavailable" instead of 0 |
| `EXTRA_ADMIN_EMAILS` | unset | may only ADD administrators; `ADMIN_EMAILS` is committed in `auth.py` |
| `JHW_PROBE_WEBRTC` | off | the WebRTC half of the browser probe. Off at both ends on purpose |
| `JHW_VISIT_NOTIFY` | `1` | Telegram message when a signed-out person opens a page |
| `JHW_VISIT_DEDUPE_S` | `21600` | one message per visitor per 6 hours |
| `JHW_VISIT_MAX_PER_HOUR` | `30` | hard cap on visit messages per hour |


## Release  (`python ship.py`)

**ONE command releases the app.** It runs the tests, opens a pull request, merges it when it is green and follows
GitHub: build once, scan, test platform with a **reboot**, your yes, production. Production goes back by itself when the
new version does not answer:

```
python ship.py                  # the whole release
python ship.py --test           # gates only
python ship.py --rollback       # back to last-known-good, redeployed
python ship.py --canary 30      # kept browser sessions on the next 30 jobs, then a comparison (docs/BROWSER_SESSIONS.md)
```

**Automatic sending of repaired applications** is off until you agree once: `auto on`, then `yes auto` on Telegram, or the button "Automatic
sending" on Job Scout. `auto off` or the same button takes it back at once. `send` releases one batch. Every 4 hours `backend/app/botcheck.py`
reads the Telegram conversation and mails the errors in it.


This PC deploys nothing. GitHub is down? `python ship.py --direct`. (NOTE: there is no
`jhw.py deploy` subcommand; this line used to claim there was, and that sent one operator to a
command that does not exist. `python ship.py` is the deploy verb.) The check
inventory, the four-model review panel, the governance rules and how to enable the staging droplet
(one variable: `JHW_STAGING_HOST`) are documented in **[docs/CICD.md](docs/CICD.md)**.

## Deploy

Runs as Docker on the droplet behind the shared Caddy at **`app.jobhuntwow.com`**.
Step-by-step (DNS, Caddy vhost, compose) in **[DEPLOY.md](DEPLOY.md)**.

## Applying: one warm stack, many applications

`python jhw.py apply "<url>"` does everything itself, as always. What changed (2026-09-18) is that
it no longer pays for a docker build it does not need:

```powershell
cd "C:\Python SW\Linkedin Scraper\jobhuntwow-app"
python jhw.py up                      # once per session (or after a reboot)
python jhw.py apply "https://jobs.ashbyhq.com/..."
python jhw.py apply "https://jobs.ashbyhq.com/..."      # warm: no rebuild, straight to the form
```

| Switch | What it does |
|--------|--------------|
| (default) | If Chrome's CDP already answers, the build is skipped and the running stack is reused. |
| `--rebuild` / `JHW_FORCE_BUILD=1` | Force `docker compose --build` — after editing a Dockerfile or stagehand's `server.ts`. |
| `JHW_FAST=1` | Also skip the three browser self-tests. The pure-logic contracts still run, and the skip is printed. |

`agent/flows/*.py` is bind-mounted, so editing an adapter needs no rebuild at all.

**Docker Desktop is the verb's problem, not yours.** If the engine is not running, `jhw.py` starts
Docker Desktop and waits for it; if it cannot, you get one sentence and exit code 2 — never a
`CalledProcessError` traceback naming an npipe.

**`jhw.py` at the repo root is a LAUNCHER for `agent/jhw.py`.** It used to be a second copy, the two
drifted, and the copy he actually runs was the stale one (no `git`/`memory` verb, five self-test
suites unregistered, and it printed a verb that has never existed). One file, invoked from either
place.

## Every tailored resume and cover letter (2026-12-19)

The same shape for every user of jobhw.org, his Silverlink letter is the reference:

- **The header is the person.** Name, contact and location come only from the top-level lines of the
  `## identity`, `## contact` and `## links` sections of candidate.md (inline `# comments` and quotes
  stripped; `full_name` outranks any other `name:`). The line under the name is a headline written
  for THIS role. Education, certifications and languages come from candidate.md too.
- **"Application for <position> at <company>"** under the header of BOTH documents
  ("Bewerbung als ... bei ..." in German).
- **The cover letter is always the top 5** ("Top five reasons I am the best candidate for this role:"),
  numbered, each with a bold lead. **Reason 1 is the candidate's own statement, word for word**:
  `## cover_letter` -> `- signature_reason:` in candidate.md (and `signature_reason_de` for German), or the
  same question in Electronic's onboarding. Code writes it into the letter after every model round.
  Reasons 2-5 are tailored per posting, past projects from the portfolio first.
  `JHW_COVER_FORMAT=letter` is the operator's way back to prose; a request cannot choose it.
- **The banner** (`backend/app/assets/cover_banner.jpg`) heads every cover letter; a user's own
  `cover_banner.jpg|png` in their data folder replaces it, `JHW_COVER_BANNER=0` turns it off. The
  resume stays image-free for the ATS.
- **A posting written in German gets German documents** (`doclang.detect`, deterministic): German
  prompts, headings, salutation, date and closing.
- **Electronic's onboarding asks for the project portfolio** (upload PDF/Word, or paste) and the
  statement for reason 1. Both optional; both feed every letter.

### His Low Pay / Hybrid rules (`backend/app/lowpay.py`, his account only)

Rejected with a reason that starts **"Low pay:"**: consultant roles (title), jobs located in Eastern Europe or
LATAM (the LOCATION decides; a location that also names somewhere else is kept), and a posting that states a
salary in EUR or USD whose top is under 120k (hourly x 2080, daily x 220, monthly x 12; bonus, equity, funding
and other currencies are never read as salary). Rejected as **"Hybrid:"**: a job whose location, title or
work-arrangement line clearly says hybrid with no remote option ("hybrid cloud" is a skill, not a location).
The rules run in the qualifier for every job Electronic scores for him. The **Low Pay Reject** button (Job Scout,
his account only) applies them to what is already queued and on his Pipeline board: previewed with counts and
examples, then rejected (cards move to Rejected); jobs whose posting the server never read are re-scored in a
parked run that sends nothing. Applied jobs, his skips and any job whose Submit was clicked are never touched.

### US and Canadian jobs (`backend/app/usjob.py`)

`north_america(location, text)` classifies a job as US or Canadian (location first, the posting text only for a
remote/blank location). For those jobs:

- **The cover letter prints the candidate's own paragraph, word for word**, after the five reasons:
  candidate.md `## us_presence` -> `us_cover_letter_note` (his: CyberGod LLC in Delaware, AWS / Red Hat /
  NetApp, based in Germany, B2B freelancer since 2019, US or Canadian hours, no visa needed). The writer is
  told not to write its own version of it.
- **The qualifier refuses, by code, what a remote B2B freelancer cannot give**: living in the US/Canada,
  citizenship, a security clearance, W2-only / no C2C, and on-site or hybrid work with no remote option.
  Everything else is scored by the models with that basis in the prompt, and the score is labelled
  "US job, B2B remote" / "Canada job, B2B remote".
- A US job's FORMS still get his US contact block (`region()`); Canada has no contact block of its own.

### Repairing documents made before a fix (Job Scout -> "Repair: re-score + re-tailor unsent jobs")

One button, previewed before it runs: every job the models qualified that is NOT applied (waiting, needs
you, on hold, failed) is fetched again, re-scored by today's qualifier and re-tailored IN PLACE (same
Pipeline card, the old files removed); every job with no verdict (Models disagree / unavailable) is
re-scored; Pipeline cards made on the Tailor page that are still at Tailored and have a posting link are
included. Left alone: applied jobs, rejections (the models' and yours), your skips, cards you moved past
Tailored, and any job whose Submit was clicked but never confirmed (it may already be with the employer).
**Nothing is sent** until you press "Send the repaired ones" on that run. `POST /api/autopilot/repair`
(`?dry_run=true` previews), `POST /api/autopilot/campaign/<id>/send`.

## Contract and freelance work (`backend/app/engagement.py`)

Job Scout's **Engagement** selector searches by the kind of engagement, the way contract desks (Hays,
Robert Walters, Michael Page, GULP, freelancermap) split their boards:

| Option | Keeps |
|---|---|
| Any engagement | everything (each row still shows its badge) |
| All contract & temporary | contract, freelance, interim, fixed-term, contract-to-hire |
| Freelance / contractor | freelance, contract, interim (B2B, day rate, IR35) |
| Interim management | interim |
| Contract-to-hire | contract-to-hire / temp-to-perm |
| Fixed-term / temporary | fixed-term, maternity cover, temporary, ANUE |
| Permanent only | stated permanent + jobs that do not say (the market labels every contract) |

- **Code decides the kind, never a model.** `engagement.classify()` reads the title, the description,
  the board's own `jobType`, the ATS `employmentType`, a daily/hourly compensation and the source
  (Upwork, Freelancer.com). Only engagement PHRASES count: "Contract Manager" or "vendor contracts" is
  never a contract. EN/DE/FR/NL/ES/IT/PL vocabulary (day rate, IR35, initial 6 months, freiberuflich,
  Tagessatz, Laufzeit, TJM, portage salarial, ZZP, inhuur, umowa B2B ...). Rate, duration and IR35 are
  extracted when the posting states them, never guessed.
- **The daily index has titles only**, so a contract is found there when its title says so. Tick
  *Also keep jobs that don't state their type* to keep the rest; the full posting is classified again
  before anything is applied. Live boards are also asked for their own **Contract** job type.
- **A separate contract track.** The qualifier gates a contract by CODE against *My contract terms*
  (open to contract, minimum day rate + currency, shortest contract): a stated rate below the floor or
  a too-short term is skipped without a model call; an unstated one is never refused; another
  currency is never converted. Then the models score it with the contract desk's rubric (hands-on
  match, recency, day-one delivery) against `AUTOPILOT_CONTRACT_MIN_SCORE` (default 6). The stored
  score carries `track` and `engagement`; the autopilot results have a **Track: contracts** filter.
- **My contract terms** (Job Scout button, or Electronic's profile questions) are profile-bank answers,
  rendered into `candidate.md` as `## contract_preferences`. A hand-written candidate.md without that
  section gets the bank's section appended at qualify time. The card shown under the terms is what a
  company looking for a contractor would read - the first step towards companies finding contractors;
  it is not published anywhere yet. `GET /api/profile/contract` (owner only).

## What the files are called

`resume.pdf` is what every application used to produce, so four downloads later the folder holds
`resume (1).pdf` … and the file you attach to an employer is a guess. Now:

```
resume_cisco_project-manager.pdf
cover_letter_cisco_project-manager.pdf
resume_cisco_project-manager_2.pdf      # a SECOND Cisco project-manager posting
```

The rule is `backend/app/docnames.py` (stdlib only, so it is testable anywhere). The number comes
from how many times that employer **and** role have already been tailored — counted from the
manifests on disk, so it survives a restart — and "Cisco Systems Inc." and "cisco systems" are the
same employer. Asking Electronic to revise a draft rewrites the SAME filenames; it never numbers the
same job twice. Older jobs keep their old names and still download.

## Who is using it, and who is a bot

**Telegram, as it happens** (`backend/app/alerts.py::usage`): every **sign-in** (user, address,
agent) and every **new job description** (employer, role, the posting link or the pasted size, the
files produced, how many that user has done today). This is a feed, not an alert, so it does NOT
use the alert cooldown — the second sign-in is exactly the event you want to see. Ceiling:
`JHW_USAGE_CAP_PER_HOUR` (40), and suppressions are logged. Off with `JHW_USAGE_FEED=0`.

**Three buckets, never two** (`backend/app/visitors.py`, `GET /api/visitors?hours=24`):

    VISITOR    the record carried evidence and nothing contradicted itself
    CLIENT     self-identified bot, or the record contradicted itself
    UNJUDGED   the record did not carry the fields to look at — a real answer, not a rounding error

Evidence, cheapest to most expensive: the UA table (labelling only), fetch-metadata **presence**
(`Sec-Fetch-*`, per-engine floors, never the values), and the protocol version — which only counts
when `X-Client-Proto` proves it is the CLIENT's version and not the proxy hop. Precedence runs one
way: an address seen once as a client stays one for the window.

**The browser probe** (`frontend/src/probe.js` → `POST /api/probe`) reports whether HTTP/3 and
WebRTC actually worked. It raises confidence for a real browser and flags headless/cloud ones —
it can never see a scraper (no JavaScript runs), so it is evidence, never a gate. The address
WebRTC reveals is compared on the server and dropped; only the boolean is kept. `no UDP` is
UNJUDGED, because that is what a corporate firewall looks like.

## Why nothing ever alerted, and what now does

Measured over 24 hours on 2026-09-21: **4002 requests, 320 attack-shaped, 0 alerts**, while the
sibling site fired 25 on a quarter of the traffic. The rules were fine. The server was not.

**The SPA catch-all answered HTTP 200 to every unknown path**, including `/.env`,
`/wp-login.php` and `/phpmyadmin/`. The two rules that catch scanners (`path_probe`,
`dir_bruteforce`) are gated on `status in (404, 403)`, so they were structurally unable to fire.
The same behaviour also told `perseus_client` that this app has a catch-all, which permanently
disarmed the local shield, and told every scanner that `/wp-login.php` exists.

**`backend/app/spa_guard.py`** now answers **404** to a probe-shaped path that is not a route we
serve. It is conservative by construction, because a wrong 404 here is a real person on a dead
page:

* the judgement is `perseus_client.probe_shape()`, the estate's one home for it, never a second
  path table;
* a declared client-side route is never refused, whatever its shape or its query string;
* a file that exists on disk is never refused;
* if `perseus_client` cannot be imported, or anything raises, the SPA is served;
* `JHW_PROBE_404=0` turns it off with a container restart and no deploy;
* every refusal emits `evt=spa_probe_404` with the path and the reason.

`CLIENT_ROUTES` mirrors `frontend/src/App.jsx` because the image ships the built bundle and cannot
read the router at runtime. `tests/test_spa_guard.py` parses App.jsx and fails if the two disagree,
so add a route to the router and the suite tells you before your users do.

**Security headers** (`backend/app/security_headers.py`) - the site had none while serving other
people's CVs behind a login. Ten now, installed outermost so they also decorate the refusals. The
CSP is written from what this site actually loads, not copied: the cabinet gets
`script-src 'self'` (the built shell has zero inline script, so this is free), and the public
landing one-pager, whose 162 KB of JavaScript is one inline block, is permitted by SHA-256 of that
exact block instead. `tests/test_security_headers.py` recomputes the hash from the served file and
reads both HTML shells and every `fetch()` in `frontend/src`, failing if the policy is missing an
origin the site uses **or** carries one it does not.

**Delivery is plain text.** Alert bodies carry attacker-controlled strings - the probed path, the
User-Agent - and one stray `_` or `*` under `parse_mode=Markdown` makes Telegram reject the whole
message with a 400. `notify.py` learned that in 2026-09; `observability.py`, the path actually
wired to the HTTP rules, had not.

**One line per request.** `perseus_client` and `observability` were both writing `evt=http` into
the same events log, doubling every count. `PERSEUS_OBSERVE_HTTP=0` silences the sidecar's write
only, and its evidence (`bot`, `sf`, `hv`, `hvs`, `av`) is merged into the surviving line rather
than dropped.

**The exfiltration rule points at the real payload.** `ALERT_DOWNLOAD_MARKER` defaulted to
`/deck/`, a route this site has never served. It is now `/api/electronic/artifacts/`, where the
candidate resumes, cover letters and photographs are.

**Proven, not assumed.** `tests/test_alert_chain.py` runs the rules in process - three probe-shaped
404s from one address must produce a `security_alert` tagged `jhw-web`, and the same three as 200s
must produce nothing. The staging gate then fires the real thing at the real container and asserts
the event appears there too (`probe_paths_are_refused`, `security_alert_fires`). The twin never
pages: the gate ships `ALERT_DELIVERY=0`, which suppresses the send and leaves a line saying so.

All of it runs inside `python ship.py`. There is no second command.

## Extra domains (jobhw.org)

`python domains.py` — read-only. It reads the hostnames out of the Caddy block we ship, prints the
exact DNS records to set at the registrar, then MEASURES whether each name points at the droplet and
whether the redirect actually answers. It says plainly when it cannot measure (no DNS on this
machine) instead of reporting a finding.

Order: **DNS first, then `python ship.py`.** Caddy asks Let's Encrypt for the certificate the moment
a hostname is in its config, and that only succeeds once the name resolves to the droplet.
`jobhw.org` and `www.jobhw.org` redirect to `https://jobhuntwow.com` in one hop, carrying the path
and the query — **and the redirect is issued by the application, not by Caddy**. A `redir` upstream
is one line and means the request never reaches the only process that writes an event, so nobody who
typed the short domain appeared anywhere in the record. They are proxied here, observed with
`host=jobhw.org`, and then bounced (`backend/app/hosts.py`). They show up as their own row on the
Security page.

## The project portfolio, and the Top-5 cover letter

**Portfolio.** Write each project once on the Tailor page — title, client, role, period, stack,
what it was, and the achievements with their numbers — **or import the portfolio you already have**
as PDF, Word, txt or md (`POST /api/electronic/portfolio/upload`). The file is split into projects
deterministically: a short title line starts a project, `Stack:` / `Role:` / `Client:` lines go to
their own fields, bullets become achievements, a date range becomes the period, and every proposed
value is a substring of your own file. The import **proposes**, it never saves — the projects land
in the editor, you fix whatever the layout confused, and your Save is what writes them. A
scanned/image-only PDF says so (`only N characters of text could be read`) instead of quietly
proposing nothing. It is stored per account
(`GET|PUT /api/electronic/portfolio`) and read by every tailoring run afterwards, so the same case
studies never have to be re-attached.

For each posting the server picks the projects **that posting actually asks for**, by counting the
posting's own words against each project's stack, tags and title. That selection is arithmetic:
instant, free, explainable, and structurally incapable of inventing a project. Every selected
project is shown with the posting terms that matched it, and **"Which of these fit this posting?"**
(`POST /api/electronic/portfolio/preview`) shows the selection before anything is generated. A
posting none of them fit adds **nothing** — padding a cover letter with irrelevant work is the
behaviour this replaces. The manifest records which projects went in and why.

**Top 5 reasons.** A radio button on the Tailor page next to the classic letter. It writes the
cover letter as five ranked reasons to hire you for that role, each answering a *different*
requirement in the posting and each backed by a real achievement from your profile or portfolio.
The contract enforces the format: exactly five, each carrying proof, or the draft is rejected and
the next model in the chain is asked — and a later audit round may not quietly turn the five back
into prose. It renders as five numbered points in the DOCX and the PDF.

## The run log — what the platform did, while it does it

Every tailoring run streams a console on the Tailor page: the job description it read, the projects
the posting selected and the words that matched them, the model chain, **which model authored each
document and whether the draft was accepted or rejected with the depth measured and the reason**,
which model audited it (and that it was not the author), every revision applied or refused, the
truth-check result, the files written, and what the run cost against the daily cap.

The browser mints a `run_id`, sends it with the run and polls `GET /api/electronic/runlog/<run_id>`
while the run is in flight — polling, not SSE, because the run is 15-45s behind a buffering proxy
and a poll that cannot half-work beats a stream that silently stalls. The log is **owner-checked**:
another account gets `known: false`, an anonymous caller gets 401.

The same lines are written to the job folder as `run-log_<employer>_<role>.txt` and listed with the
DOCX and the PDF, so the record outlives the browser tab.

## Security and observability (`/security`)

`SECURITY.md` is the whole picture. The short version: one JSON event per request (carrying the
hostname), 22 attack-shape classes, three visitor buckets (never two), a reversible shield, twelve
alert rules with a cooldown and a storm cap, ten security headers, a probe-shaped 404, a budget and
a rate limit in front of every paid model call, and an hourly watcher that compares our own ledger
against DigitalOcean's balance.

**"A person just opened jobhuntwow.com."** A signed-out visitor opening any page sends one
Telegram message carrying the host (jobhuntwow.com or jobhw.org), the page, the address and country,
the client, the referrer and the language — the same shape cybergod.ai has sent for months, which
jobhuntwow never had: it fed Telegram on sign-in and on a new job description, both of which need an
account, so an anonymous visit was invisible. One message per visitor per 6 hours, its own hourly
cap so it can never silence a security alert, and it is sent on a background thread so Telegram's
latency never reaches the person opening the page. A signed-in visit stays silent, because the
sign-in feed already covers it. **Every suppression writes down its reason** and the Security page
lists them, so "why did I get no message" is answerable instead of guessed at.

The operator's console is the **Security** page in the sidebar (administrators only, enforced
server-side on every request, not by hiding the menu entry). It shows who is knocking on each
hostname, what they asked for, what the defences did about it, whether anybody was actually told,
and what the models cost — and it renders an unreadable source as an em dash with a reason, never
as a zero.

```
python authz_audit.py     # every route, every method, asked anonymously. A gate inside ship.py
```

## Manuals (Russian)

`docs/manuals/` — **JobHuntWOW_QIG_RU.docx** (4 pages: sign in → tailor → pipeline → digest) and
**JobHuntWOW_Manual_RU.docx** (8 pages: every page and field, how the employer is resolved, what the
file names mean, what is still preview). PDF copies sit beside them.

## The Pipeline board

`/pipeline` reads the same rows. The columns are the real lifecycle:

    Tailored → Applied → HR screen → Technical → Task / presentation → Hiring manager
             → Final panel → Offer → Contract negotiation → Signed   (Rejected from any)

`Applied` and `Submitted` used to be two columns for one event. The engine's "submitted" means the
SITE confirmed the send — evidence about that event, not a next step — so it is a ✓ on the card and a
line in the digest. Old rows migrate themselves: `submitted` → Applied with the tick, `interview` →
HR screen. Every name we have ever used (including anything the local apply engine sends) still
resolves to a real column.

**Drag a card into another column to move it** — the card moves
immediately, the change is saved, and if the server refuses it goes back where it was and says why.
A `move to …` dropdown on each card does the same thing for keyboard and touch. (The one-click
`rejected` link is gone: one mis-click is how a live application ended up in Rejected.)

**Click a card to open it**: the whole job description, the exact creation and send times (full date,
time and timezone), the stage, the ATS, the documents as download links, and where the employer came
from. Two fields are editable — the employer and the role — because a person can know those better
than a derivation; everything else on a row is evidence and stays read-only. **Re-read the posting**
runs the employer ladder again for cards written before the parser understood how postings are
worded.

**Who the job is with** is answered by a ladder, most certain first:

1. the ATS/JSON-LD parser, or the pasted text's own header — `Fireblocks is looking for …`,
   `Senior PM at Cisco Systems`, `About Acme Robotics`, `At Monzo, we …`, `Company: Zalando SE`;
2. the model, reading the posting — and its answer is accepted **only if the name appears verbatim
   in the posting**, so an invented employer cannot reach a card, a filename or the record;
3. the posting's own address — `app.civi.co.il` becomes `civi`, so a file is
   `resume_civi_product-manager.pdf` rather than `resume_job_35.pdf`.

Which rung answered is stored as `company_source` (`jd` / `llm` / `url` / `none`), and none of it
ever reaches the resume or the cover letter — those are written from the job description. Cards
already in your pipeline are fixed on read, from the text they already hold.

## Your applications: the correlation, and the digest

Every tailored document set is recorded as ONE row that says **which job description** (the link you
gave, or the text you pasted) produced **which resume and cover letter** — and the same row is
updated when the application is actually sent, by the portal or by the local apply engine.

* `backend/app/tracker.py` — the store (`DATA_DIR/tracker.sqlite`) and `GET /api/applications`,
  `PATCH /api/applications/{job_id}` (stage moves). The **Pipeline** page reads it; it used to render
  invented companies.
* `backend/app/digest.py` — the e-mail. The evening of **any day an application was sent** you get a
  digest of what went out; a week with **nothing** sent gets one message saying exactly that, and
  nothing in between. `JHW_DIGEST_HOUR` (UTC, default 19), `DIGEST_EMAIL`, `JHW_DIGEST=0` to disable.
* `python jhw.py digest --now` prints and sends the same mail the scheduler would, so it can be
  proven rather than trusted. `--force` sends even when nothing is due.

A row that cannot prove the correlation — a job description with no document, or documents with no
job description — is **named** in the digest and flagged on the Pipeline card. It is never counted
as a success.

## Repo map

| Path | Purpose |
|------|---------|
| `backend/app/main.py` | FastAPI routes: `/api/health,/models,/connections,/chat,/scout,/apply` |
| `backend/app/qwen.py` | DO Serverless Inference client (model list + streaming chat) |
| `backend/app/scout.py` | Job scout (v0.1 samples; real scraper plugs in here) |
| `backend/app/store.py` · `settings.py` | JSON store + env config |
| `frontend/src/pages/` | `Dashboard` · `Hermes` · `Pipeline` · `Scout` · `Connections` |
| `docker-compose.yml` | backend (`:8000`) + frontend nginx (`8090:80`, proxies `/api`) |
| `Caddy-snippet.txt` | the `app.jobhuntwow.com` reverse-proxy block for the droplet Caddy |

## License

See the `jobhuntwow.com` repo `LICENSE` (same project, open source).

## Gmail: reading the mailbox and correlating it with the pipeline

**Why this way.** The app already talks to the Gmail API with a **service account that has
domain-wide delegation**, impersonating `GMAIL_SENDER`, scope `gmail.send` (that is how sign-in
codes and the daily digest go out; SMTP is blocked on the droplet). Reading is the same mechanism
with **one more scope** — no OAuth consent screen, no refresh token to store and rotate, no browser
round trip for a server that has none.

**The one step only you can do** (a domain admin, in the Workspace console — no script can):

> Admin console → Security → Access and data control → API controls → Domain-wide delegation →
> the existing client ID → add `https://www.googleapis.com/auth/gmail.readonly`

Then set `JHW_MAIL_READ=1` on the droplet. Reading is **opt-in and read-only**: `gmail.modify`
would let this code label, archive and delete real mail, and nothing here needs that.

| Var | Default | Meaning |
|-----|---------|---------|
| `JHW_MAIL_READ` | off | switch the read side on |
| `JHW_MAIL_EVERY_S` | `600` | how often the mailbox is polled |
| `JHW_MAIL_LOOKBACK_DAYS` | `14` | how far back each pass reads |
| `JHW_MAIL_QUERY` | excludes chats, drafts, from:me, promotions, social | the Gmail search this reads |
| `JHW_MAIL_MAX` | `60` | messages per pass |

**Polling, not Pub/Sub push.** Push delivers in seconds and needs a public endpoint, a topic, a
subscription and a verified URL — new infrastructure and new attack surface for a product where a
five-minute delay costs nothing. The push path can plug in behind the same seam later.

**The correlation is arithmetic, not a model** (`backend/app/mailmatch.py`). Each message is scored
against your applications: the posting's own id in the text (5) · the sender's domain being the
employer's or the ATS you applied through (3–4) · the employer's name in the from/subject/body (3) ·
three significant words of the role in the subject (2) · arriving after you applied (1). The floor
is 5, so **a newsletter that merely names the employer never matches**, and two applications that
score equally leave the message **unfiled with the reason** rather than being filed under the wrong
one. Every match carries its evidence, and the card shows it.

**It never moves a card.** `classify()` labels a message *rejection / interview / offer / task /
acknowledgement* from the subject line and that label is displayed, never acted on. You drag your
own cards. Messages the engine looked at and did not file are kept with `why_not` and listed on the
Security page, so "why is this reply not on my card" is readable rather than guessed at.

## Updates on a pipeline card

Open any card on **Pipeline** and there is now an **Updates** box. Type what happened — *second
interview with the hiring manager*, *they asked for references* — pick a kind (note · interview ·
call · task · follow-up · offer) and, optionally, **the date the update is about** (the interview is
on Thursday; you are writing this on Tuesday). Newest first, and each one can be removed.

Two things it deliberately does **not** do:

- **It never merges with the email below it.** Your updates are in their own table under their own
  heading. What you wrote is testimony; a correlated email is evidence the mailbox found and scored.
  A board that cannot tell those apart is one you cannot trust, so the panel never blends them.
- **It never moves the card.** A note saying *they rejected me* leaves the card where you put it —
  you drag your own cards. Same rule as the mail labels.

A date it cannot parse is stored as **no date** and the panel says so, rather than quietly using
today. Both endpoints (`POST /api/applications/{job_id}/notes`, `DELETE …/notes/{note_id}`) require
your session, like every other route.

**Emails about this application** is now always shown, even with nothing in it — and it says which
kind of nothing: *no email has matched this yet* or *the mailbox is not connected*. Those are
opposite facts and they used to look identical, because the heading was hidden when the list was
empty.

## Files for one application — transcripts, decks, take-home tasks

The card's **Files for this application** box takes what you *received or recorded*, as opposed to
**Documents**, which are the resume and cover letter the platform generated. Drop in an interview
transcript (`.txt` `.vtt` `.srt`), the deck they sent (`.pptx`), a task description (`.pdf` `.docx`),
a sheet (`.xlsx`) or a photo of a whiteboard. Up to 25 MB each, 40 per application.

**The text is read out of the file once, at upload**, and stored beside it — so a `.vtt` transcript
is searchable immediately, and a `.pptx` is its slides *and its speaker notes* rather than a pile of
bytes. `GET /api/applications/{job_id}/attachments/{name}?text=1` returns that plain text; without
the flag you get the file itself.

Three things it does on purpose:

- **A file it cannot read is still kept, and it says why.** A scanned PDF with no text layer, an
  image, a corrupt deck — the file is yours and stays; what's missing is the *text*, and the reason
  is printed beside the file. "No text" and "we failed to read it" are different facts.
- **The filename is ours, not the browser's.** `../../etc/passwd`, `C:\Users\you\secret.txt` and a
  name with a NUL in it all reduce to one safe segment with an allowlisted extension. Uploading the
  same name twice gives you `notes_2.txt` — an upload never overwrites a file you already have.
- **Executables and scripts are refused by allowlist**, with the reason, as a 400 and not a 500.

Attaching a file never moves the card, and every attachment route resolves the folder through an
ownership check rather than trusting the job id.

New Python dependencies: `python-pptx` (slides and speaker notes) and `openpyxl` (spreadsheet
values). Both are in `backend/requirements.txt`, so the droplet build picks them up.

## Autopilot form filling: schema first

Greenhouse, Ashby and Rippling publish each job's complete application form. `agent/flows/formschema.py`
reads that schema and answers every field from his facts (`candidate.md`, `us_presence`, recordings,
learned answers). Whatever is left goes to ONE validated model call. Salary and self-declarations
never reach a model. Those three ATS skip Stagehand.

The qualifier judges each posting against `agent/userdata/project_portfolio.md`, his project list.
Ads and trackers are aborted in the apply browser (`agent/flows/adblock.py`). A re-claimed job reuses
its posting, verdict and documents.

Details and his plan, point by point: `docs/FORM_FILLING_PLAN.md`.

**Run cost** (a button in the live window, also downloadable) shows what the last run cost. Model
calls are split by job step and by model; the twin's hours are priced at `AUTOPILOT_TWIN_USD_MONTH`
(default $24, a list price). The figures are per job and per application.

**Re-score old rejections** re-judges every job an older qualifier rejected. No model rejects a job
alone: deepseek judges first, and a rejection needs two models.

The plan for the next ten sprints is in `docs/AUTOPILOT_10_SPRINTS.md`.

**Jev + Playwright form filling (every form).** On each page, the required fields go through
`agent/flows/intents.py`:

1. **Tier 1** is a signature cache: the same field on the same site is filled instantly.
2. **Tier 2** is ONE Jev call that maps each question to one of YOUR stored answers (candidate.md,
   plus everything you answered before). Jev never writes a value.
3. **Tier 3** is the old ladder, and you on Telegram. Your answer becomes a new reusable intent.

Lever forms are read from their own embedded definition and filled by input name, then read back.
Stagehand is off (`JHW_STAGEHAND=1` turns it on).

**Jev picks each step.** Each step of the form ("Apply", "Next", a dropdown option) is chosen by one
Jev call over the page's numbered elements (`agent/flows/jevstep.py`, the policy of browser-use's
MIT jev-ultrafast). When Jev chooses a text field, the value is your stored answer. If you have none, jev-ultrafast's
text helper writes that one field from your facts (never a salary, a self-declaration or a
password), and Playwright types it. When Jev is unsure, the old text-model step runs.
`JHW_JEVSTEP=0` turns it off.

**candidate.md is kept up to date.** `python ship.py` merges every answer the autopilot learned (your
Telegram answers, answers a site accepted) into `agent/userdata/candidate.md` under
`## learned_answers` (`learned_sync.py`).
- It only adds lines. Edit or delete a line and your version wins.
- Israel jobs use `## il_presence`; US jobs use `## us_presence`.

**Unfinished forms are saved, learned from, and continued.** When a form is left unfinished, the
worker saves the page (HTML, a screenshot, and the empty required fields and errors) onto the
Pipeline card.
- Any field your stored answers cover is filled by continuing on the open form.
- Anything else becomes ONE numbered Telegram question. Your reply is remembered for every future
  form, and the job continues by itself (`agent/flows/snapshot.py`).

**Screen first.** Every job of a run is scored before any is tailored or applied to. Qualified jobs
wait as `qualified`. Then every one of them gets its emails (jobs@/info@, VP or Head, HR, manager), and only when no email is left to send are the forms filled, best score first.

**Jev.** DigitalOcean's Jev (`typesafe-jev-1.13.0`, `/v1/systemone`) needs its own model access key,
`JEV_API_KEY`; the general DO key does not work for it.
- `python ship.py` asks for it once, after the tests: hidden input, proved with one tiny call, then
  saved to the gitignored `.env`. It does the same for the Tailscale key with `--autopilot`
  (`keyprompt.py`).
- The qualifier asks Jev first; it is one vote and never decides alone.
- If the account's tier refuses this third-party model, the error is logged as `evt=jev_refused`,
  Jev pauses for an hour, and the other models carry on.

**Home bridge (Tailscale).** For sites that block the server's address (CloudFront, Cloudflare):

1. On your PC, in the Tailscale menu choose Exit node → Run exit node.
2. In the admin console, approve it under Machines → your PC → Edit route settings → Use as exit
   node. Disable key expiry for your PC, and keep it from sleeping.
3. Create a pre-approved auth key: Settings → Keys → Generate auth key. Make it not reusable;
   tagging it is optional.
4. Set `JHW_EXIT_NODE=<your PC's Tailscale IP>` in `agent/.env`.
5. Run `python ship.py --autopilot` and paste the auth key when it asks. Job Scout then shows
   "home bridge: active · exit IP …".
Nothing extra to run: `python ship.py --autopilot` deploys it.

## Job Scout - ATS search
`POST /api/scout` searches an index of job-board-aggregator's daily ATS feed (Workday, Greenhouse,
Lever, Ashby, BambooHR, iCIMS, Workable, Paylocity, JOIN), held in `DATA_DIR/ats_index.sqlite` and
refreshed by a background thread in `jhw-web` (`backend/app/ats_feed.py`). Env: `JHW_ATS_FEED_ENABLED=0`
switches it off, `JHW_ATS_FEED` points at another feed, `JHW_ATS_FEED_CHECK_S` sets the check interval.
Ticking "Also search live" adds the Ever Jobs sidecar (`docker-compose.everjobs.yml`, ever-co/jobs pinned in
`deploy_direct.EVER_JOBS_SHA`): LinkedIn, Indeed, Glassdoor, Google Jobs and 150+ more, plus a named
company's ATS. The deploy builds and starts it best-effort and mints its API key on the droplet
(`/opt/jobhuntwow/everjobs.env`). Plan, sources, licences and next iterations: `docs/ATS_SEARCH_PLAN.md`. Ships with `python ship.py`.

The **ATS boards directory** (`backend/app/boards_sweep.py`) adds 31,647 verified company boards on 12 ATS from
storesignalhq/ats-job-boards (CC BY 4.0): `boards.csv` is re-downloaded by ETag, every board's public endpoint is
read once a day (one request per second per ATS, 12 ATS in parallel, roughly 2 hours) into
`DATA_DIR/boards_index.sqlite`, and the Scout search reads it beside the daily feed. `JHW_BOARDS_SWEEP=0` switches it
off (the staging twin does), `JHW_BOARDS_PACE_S` sets the pace. Roadmap for the remaining ATS: `docs/ATS_COMPANY_DISCOVERY.md`.

**Israeli startups** (`backend/app/startup_db.py`) - tensorspace-ai/startup-db (Apache-2.0) is a company
database (~1,900 profiles), not a job feed. Weekly, and only when the repo changed, its tarball is read for each
company's `website`; the site and up to 3 career links are scanned for a job-board link; a board is kept only if
that ATS's own endpoint answers, and its jobs are stored at once and join the daily boards sweep. Funds and acquired
companies are skipped. Comeet/Workday/iCIMS boards are counted as "seen but not readable". Each company is re-checked
every 30 days. `JHW_STARTUPDB=0` (or `JHW_BOARDS_SWEEP=0`) switches it off; `JHW_STARTUPDB_WORKERS` (4) sets parallelism.

**Company careers pages** (`backend/app/jsonld.py`, reader `careers` in `boards_sweep.py`) - when a company's site
links to no ATS we can read, its own careers page is read for schema.org `JobPosting` data (on the list page, or on up
to 25 single-job pages it links to), plain HTTP, paced like every reader. No JobPosting data = no jobs (never a guessed
title); a page that builds its list in JavaScript is counted as `js_careers_page` on the Data status card.

**Israeli tech map** (`backend/app/techmap.py`) - mluggy/techmap (ODbL 1.0, by Michael Lugassy) publishes the open
jobs of the Israeli companies on its map every day as `jobs/*.csv`, including Comeet boards. Every 2 days (`JHW_TECHMAP_EVERY_S`) one
GitHub API call lists the files; only changed files are downloaded; rows are stored under `techmap:<company>`.
`JHW_TECHMAP=0` switches it off. The Data status card lists every CSV file: rows, newest job, last downloaded, last checked.

**Stapply** (`backend/app/stapply.py`) - the free daily CC0 dataset of ~9M postings from 101 sources (Workday,
SuccessFactors, Phenom, iCIMS, Oracle, EURES, Bundesagentur, Jobs.ch ...), read with DuckDB over HTTP range requests
from `all.parquet` (only the kept columns and rows - never the 5 GB file), filtered to the EU27 + Israel + Switzerland,
Norway, Iceland, Liechtenstein and the UK (`JHW_STAPPLY_COUNTRIES` overrides), last 30 days, not stale. Rebuilt every
2 days only when the manifest's `parquet_sha256` changed, into `DATA_DIR/stapply_index.sqlite` by an atomic swap.
`JHW_STAPPLY_MAX_ROWS` (3,000,000) caps disk use and is reported when hit. DuckDB's `httpfs` extension is installed at
image build (`Dockerfile.web`). `JHW_STAPPLY=0` switches it off.

**Job title in other languages** (`backend/app/titles.py`) - a known role ("project manager", "software engineer",
"data engineer", ... 20 roles) is also matched in German, French, Dutch, Spanish, Italian, Polish, Hebrew, Swedish,
Danish, Norwegian, Finnish and common English variants; other typed words stay required. A fixed list, no model; the
search log prints every form searched and how many returned jobs each matched. The "Also match the job title in other
languages" checkbox turns it off. **Leaving Job Scout keeps the search:** it runs on the server; the page keeps its
form/results across navigation and, after a reload, re-attaches to the user's latest run (`GET /api/scout/run/latest`).

**Autopilot - "Start Qualifying & Applying"** (for `AUTOPILOT_USERS`, default feranicus@gmail.com). After a Job
Scout search the button hands every job to a durable queue on jobhw.org (`backend/app/autopilot.py`,
`DATA_DIR/autopilot.sqlite`). The worker on the staging twin (`agent/autopilot_worker.py`, deployed by
`python ship.py --autopilot` via `autopilot_deploy.py`, compose `agent/docker-compose.autopilot.yml`) claims one
job at a time over a token API (`AUTOPILOT_TOKEN`, Bearer), reads the posting, asks jobhw.org to qualify it
(`backend/app/qualify.py`: title veto -> domain gate -> 2-of-3 vendor vote, decided in code), tailors with the
same Tailor (his documents, his Pipeline row), applies with the existing engine (`agent.py apply <url>`, every ATS
driver unchanged), and reports `applied` (Pipeline -> Applied), `rejected` (with why), `hold`, `needs_human` or
`failed`. A dead worker's job is resumed after its lease (30 min); 3 attempts, then failed with the reason. New
form questions go to Telegram first; after 3 minutes of silence the models answer from his resume - never salary
or self-declarations (`agent/flows/answer_ladder.py`, `JHW_AUTOPILOT=1`). The twin runs the full stack: Chromium + noVNC, Stagehand,
the worker (a LangGraph graph: per-node retries, a checkpoint per job, a stall watchdog that kills a silent engine
after 7 minutes, resets the browser and retries) and the Telegram bridge. Watch it live with **NoVNC Live Browser** on
Job Scout: jobhw.org serves `/novnc/` to his signed-in session and relays it over the DigitalOcean VPC to the twin's
private address (`backend/app/novnc.py`, `NOVNC_UPSTREAM`, default http://10.114.0.3:9090) - no tunnel, no public port.

**What the worker does with a posting (2026-12-11).** It reads the page in the twin's real browser, waiting up to
20 s for it to render, and on a job BOARD (Himalayas, Welcome to the Jungle, ...) it finds the employer's ATS link and
applies THERE. A page it cannot read is NOT sent to you: the models judge it on its title and employer, and the engine
opens the page itself. Form questions are answered by the models at once from your resume; you are asked only for
salary or a self-declaration that `candidate.md` does not already hold. Telegram carries only "APPLIED". The Tailor is
given the posting's title, employer and URL. **Logs**: Job Scout -> "Download logs: Everything | Worker | LangGraph |
Playwright engine | Engine events | 4 models: health | LLM calls | Stagehand | Chromium | Telegram" ("Everything" =
`docker compose logs` of all four containers, what `jhw.py logs` showed locally; "4 models: health" = per model calls,
failures by status, median/p95 latency, cost, last failure, verdict OK/FLAKY/DOWN) (`GET /api/autopilot/logs/<kind>`, his account only). The twin uploads its files every
minute (`/api/autopilot/worker/logs`); the host watchdog collects the container logs the worker cannot read; the LLM
log is built from jobhw.org's own meter.

Full architecture and diagram: `docs/AUTOPILOT_ARCHITECTURE.md` (+ `docs/autopilot_architecture.svg/.png`).

**Steering it, and what it will not do (2026-12-11).**
- *Pause / Skip on Job Scout* and *stop / pause / next / skip / cancel* typed in Telegram stop the running engine
  (its whole process group) within seconds. Pause puts the job back in the queue; Skip moves on.
- His ATS-account password: `JHW_ATS_PASSWORD` in `agent/.env` (gitignored), shipped to the twin's `autopilot.env`;
  `/password <value>` in Telegram overrides it. `agent/flows/atscreds.py` uses it for every NEW account. A model never
  types a password; logs show `***`.
- Sign-in emails, in order: `login_emails:` in `agent/userdata/candidate.md`; the driver moves to the next one when a site rejects it.
- **It never applies on a job board** (Jobicy, Himalayas, ...): it applies on the employer's own posting, found in our ATS index
  (`backend/app/resolve.py`) or by a web X-ray search restricted to ATS hosts. If neither finds it, the job goes On hold, with the reason.
- A human check (Cloudflare tick box, CAPTCHA) is ticked by him, never by code: ONE Telegram line with the live-browser
  link, the page is held `AUTOPILOT_CHECK_WAIT_S` (300 s); untouched, the job is parked On hold ("waiting for your tick")
  and the next Start resumes it. An engine with no field filled and no page advanced for `AUTOPILOT_NO_PROGRESS_S` (240 s)
  is stopped and the job is put On hold.
- The Why column is one plain line ("Construction site PM, not tech"). The scores and the rule that decided it are kept in the log.
- Raw Playwright recordings (`playrecord/`, `agent/recordings/`) are gitignored. `tests/test_no_recorded_passwords.py` fails
  the build if any tracked file types a literal into a password box.

**How `python ship.py --autopilot` releases it - nothing is deployed after the checks.** tests -> commit ->
staging gate (website on the twin, 27 checks, reboot, 27 again, panel) -> **3b: autopilot gate** - the worker stack is
built on the twin as a detached unit (a dropped ssh cannot kill it; the log is followed live and resumed from its
offset) and checked: containers healthy, no restarts, Chrome's CDP answers, Stagehand /health, noVNC on loopback AND
the VPC address, every published port loopback/VPC only, the token present, the LangGraph graph compiles in the image;
then the twin is REBOOTED and every check runs again. Any red = NO-GO, production untouched. -> production deploy ->
verify -> **the worker must reach the released jobhw.org** (a heartbeat row newer than the check, read from
production's own `autopilot.sqlite`) -> only then the safe-point tag. On failure the twin's own evidence is printed
(uptime, memory, kernel OOM lines, recent reboots, build log).

**Credits** (`backend/app/credits.py`, public page `/credits`, `GET /api/credits` public by design): every third-party
source with its licence and the attribution text that licence asks for; linked from the landing page, the sidebar and
Job Scout. Adding a source = one entry there (`tests/test_credits.py` fails if a fetching module is not credited).

**Data status (always on the Job Scout page).** A card at the top shows, per source (daily ATS
index, ATS boards directory, live search) and per ATS inside the directory: when it was last
updated, whether it is updating now, % done / % left, the time left at the measured rate, and when
the next update runs. Backend: `backend/app/datastatus.py`, `GET /api/scout/status` (signed-in).
A value that cannot be read is shown as unknown with the reason, never as 0.

## Release logs - every `python ship.py` run is saved and sent

`release_log.py` (called by `ship.py` itself, nothing to run separately) saves the WHOLE console of
every ship - tests, docker builds, the gate, the panel - to `release-logs/ship-YYYYMMDD-HHMMSS.log`
(gitignored, newest 60 kept), then emails it as an attachment to feranicus@s4biz.io and sends it to
Telegram as a document, using the same Gmail service account and bot the site uses (read through
`sync_secrets.collect()`, never printed). A `--test` run is saved, not sent. Off in CI; `SHIP_LOG=0`
turns it off. Delivery never changes ship.py's exit code; a failed send says why in the last lines.

## Electronic learns from your rejections

Reject a job WITH a reason (Pipeline -> Rejected, "I rejected it myself", the chat, Telegram) and
`backend/app/lessons.py` stores it for your account. A skill you say you lack ("I do not know SAP",
"no Salesforce experience") - and only if that word was in the rejected job - rejects every new job
with that word in its TITLE, by code, with your own words as the reason. Every reason is also shown
to the scoring models as overriding their calibration, so similar jobs score low. "The employer
rejected me" teaches nothing. Job Scout -> "What Electronic learned" lists them, each with Forget.
"Low Pay Reject" applies them to the jobs already queued and on the board as well.

US and Canadian jobs: the letter carries your `us_cover_letter_note` paragraph and BOTH documents carry
your US contact block from `## us_presence` (company, street, city, state, ZIP, US phone). Locations like
"US - East Coast", "US Remote", "North America" or "Remote (EST)" count as US. After every tailor, the
rendered files are read back; a missing paragraph or address is named on the card (`region_check`).

## Old documents are rebuilt automatically

`backend/app/rebuild.py`: every 30 minutes jobhw.org rebuilds, in place, the documents of every UNSENT Pipeline
card still at Tailored that was made before the current rules (name/"Application for" header, top-5 letter, US
paragraph + US address on US/Canadian jobs). The Pipeline page shows how many are left and has a "Rebuild them
now" button. Nothing is sent; sent, moved and Submit-clicked cards are never touched. Off on the staging twin.


## Dependencies are exact pins

`backend/requirements.txt` pins every package (direct and transitive) exactly; the frontend and the Stagehand service build their committed lockfiles with `npm ci`. `tests/test_vuln_floors.py` refuses ranges and the known-vulnerable versions (starlette, pypdf, vite, postcss, undici...).

## Full members

`backend/app/members.py` names the people who get every feature with their own things: `nick@s4biz.io` and `evgeny@s4biz.io` (the test account). More: `JHW_MEMBERS` in `.env`. Their first visit asks for their profile; no search and no mail starts before it is complete. Mails leave from the member's own address after the member's yes. The page Users shows for each mailbox if Google lets us send. Test: `tests/test_members.py`.

## Baseline resume

One resume per account leads every tailored resume and cover letter (`backend/app/baseline.py`). Israel has its own: `agent/userdata/baseline_resume_IL.pdf`; every other country uses `baseline_resume.pdf`. "Wrong country resume" on a job (`countryfix.py`) corrects the country and writes both again; "Send alt emails" (`mailrun.one`) sends the letters of that job now. The roles he named (presales, director, innovation, senior business development, telecom projects) qualify by code in `backend/app/wanted.py`; his facts for them are `## role_focus` in `agent/userdata/candidate.md`. "Restart Tailscale" on Job Scout restarts only the home bridge. "LinkedIn: ask for a referral" (`backend/app/linkedin.py`) lists, per open application, the people he knows there and the people responsible, with a finished message; he sends it himself. `backend/app/truth.py` takes out what his facts do not say and prints the WhatsApp line, links and minimum salary from `## letter_header`. `backend/app/firsthand.py` keeps letters in the first person and the address right for the country. Its job titles, employers and dates are kept exactly by code; only the wording is tailored. His file is `agent/userdata/baseline_resume.pdf` (gitignored) and `python ship.py` sends it to jobhw.org when it changes; anyone can upload theirs on the Pipeline page. A new baseline makes every unsent card old, and the automatic rebuild redoes them.

- **Cover letter layout** (2026-12-20): his example letters (CNT, and Quantexa for a US job) are the only layout. `electronic.cover_shape()` checks every delivered .docx against it; an older or different letter is rebuilt automatically. Test: `tests/test_cover_layout.py`.

- **Known answers and the form agent** (2026-12-23): `agent/flows/known.py` answers every question candidate.md covers, in any wording, before a model or his phone is asked. `agent/flows/formagent.py` (role `form`, NVIDIA Nemotron 3.5 Super VL) plans the fields still open on a page from one screenshot. Switches: `JHW_KNOWN=0`, `JHW_FORMAGENT=0`. Test: `tests/test_known_and_formagent.py`.
- **Connect my email** (2026-12-29): every user sends letters from their own Gmail or Outlook, or presses Send themselves. Set-up and rules: `docs/EMAIL_CONNECT.md`. Keys: `GOOGLE_OAUTH_CLIENT_ID/_SECRET`, `MS_OAUTH_CLIENT_ID/_SECRET`. Test: `tests/test_mailconnect.py`.
- **Architecture diagram**: `python docs/build_architecture_svg.py` rewrites `docs/autopilot_architecture.svg` only when something changed and says CHANGED or UNCHANGED. Model names, budgets and limits are read from the code. `tests/test_architecture_docs.py` stops a release whose code has a new part (module, use of Jev, container, worker route, budget) that the drawing or `docs/onboarding/FACTS.md` does not name.
- **Captcha queue** (2026-12-23): while he is away a captcha page is held 25 s and parked. One Telegram message in 3 h lists them; `ticks` on Telegram, or "Tick the captchas now" on Job Scout, fills each form again and holds its captcha; he only ticks, the engine submits. Sites that always end at a captcha are sent last. Tests: `tests/test_tick_queue.py`, `tests/test_captcha_session.py`. Plan: `docs/CAPTCHA_ARCHITECTURE.md`. Why no Postgres/Redis: `docs/ARCHITECTURE_REVIEW_2026-12-23.md`.
- **When a form does not take it** (2026-12-24): the employer's own posting is tried, then a mail with this job's resume and cover letter (`agent/flows/employer_mail.py` finds the address, `backend/app/mailapply.py` sends it once). Sender: `AUTOPILOT_EMAIL_FROM`, else `GMAIL_SENDER`. Off: `AUTOPILOT_EMAIL_APPLY=0`. Limits: `AUTOPILOT_EMAIL_DAY_MAX` (20), `AUTOPILOT_EMAIL_COMPANY_MAX` (2 a week).
- **Before every job** (2026-12-24): `preflight()` checks the browser and the home connection; if one is down the queue waits and says so once. Open questions of all parked jobs come as one list. `python ship.py` deploys Electronic by itself whenever `agent/` changed. Test: `tests/test_plan_b.py`.
- **Answer book** (2026-12-23): `agent/flows/answerbook.py` answers open questions from his documents and keeps page trouble off his phone. His facts live in `agent/userdata/candidate.md` (`## quick_answers`); private ones in `candidate_private.md` and his LinkedIn export in `candidate_linkedin.md`, both never in git. Switch: `JHW_ANSWERBOOK=0`.
