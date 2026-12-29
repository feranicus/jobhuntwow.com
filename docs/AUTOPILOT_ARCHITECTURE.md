# jobhw.org 24/7 Autopilot: architecture (sections 2 to 14 as built 2026-12-11, drawing and section 1 current)

> **Newer and complete: read [onboarding/SYSTEM-DEEP-DIVE.md](onboarding/SYSTEM-DEEP-DIVE.md).** This page describes the
> autopilot as built on 2026-12-11. The deep dive covers the system as of 2026-12-14 (the agent is now called
> Electronic; screen, tailor, apply and improve phases; Jev, PlayJev and jev-step; the learning loop to the profile
> store on DO; the web chat; the standby pool; hand-off with saved state; the restart button), and every number in it
> is traced in [onboarding/FACTS.md](onboarding/FACTS.md). Where the two disagree, the deep dive is right.

![architecture](autopilot_architecture.png)

*(Vector version: `autopilot_architecture.svg`. Every box names the file that implements it.)*

## 1. What it is

He runs one search on **Job Scout** and presses **Start Qualifying & Applying**. From then on the
autopilot works through the results, one job at a time, around the clock:

| Step | What happens | AI used | Who decides |
|---|---|---|---|
| 1 Find | Job Scout searches boards and the companies' own systems | none | he presses Start |
| 2 Sort out + score | doubles, languages, France, low pay leave the list; then the vote | Jev, DeepSeek, Mistral, Nemotron, Kimi | code counts: 2 yes or 2 no |
| 3 Tailor | resume and cover letter from his baseline resume | DeepSeek writes, another vendor checks | code refuses a bad draft |
| 4 Find the company and its people | website, address, VP or Head, HR, manager | Exa.ai search through DigitalOcean | code: no proof, no mail |
| 5 Emails | up to 4 letters from the person's own mailbox, before any form | none | `may_mail` |
| 6 LinkedIn | finished messages to contacts and to the found people | none | HE presses Send |
| 7 Forms | the employer's own ATS in a real browser | stored answers first, then Jev, Nemotron, DeepSeek | code presses Submit |
| 8 Proof | the site's confirmation, then the employer's mail | none | the employer's words |
| 9 Learn | repair rounds; daily: why rejected, what brought interviews | three vendors propose | code |

Steps 2 and 3 are finished for all jobs before 4 starts. LinkedIn and the home address: main account and named members. Letters: they, and every user who connected a mailbox (`docs/EMAIL_CONNECT.md`).

He watches it live (noVNC), steers it from the page or from Telegram, and is messaged only when it truly
needs him, or when an application was confirmed submitted.

## 2. Scope: how we treat it

| In scope | Out of scope (deliberately) |
|---|---|
| Postings Job Scout found, queued as a campaign | Mass-applying to anything unqualified |
| Applying on the **employer's own ATS** | Applying on job boards / aggregators (Jobicy, WTTJ, Indeed...) |
| His facts from `agent/userdata/candidate.md` + his recordings | A model inventing salary, race, gender, veteran, disability |
| Asking him only for what nothing else can answer | Defeating CAPTCHAs / bot protection, rotating proxies |
| His one ATS password (from `agent/.env`, never git) | Passwords chosen by a model, passwords in any log |

The rules that decide everything else:

- **Models advise, code decides.** A model scores, writes and fills; deterministic code decides
  qualified / rejected / applied.
- **APPLIED means the site confirmed it.** That is a confirmation page, or an application id the site
  minted. Filled-to-Review is "needs you".
- **Salary and self-declarations** come only from what he wrote, or from him.
- **One home per fact:** his data in `candidate.md`, credentials in `atscreds`, applications in `tracker.py`.

## 3. Topology

| Where | What runs there | How it is released |
|---|---|---|
| **Production droplet 64.225.108.200** | `jhw-web` (FastAPI + React) behind the shared Caddy: Job Scout, the autopilot **control plane**, qualifier, Tailor, Pipeline, LLM proxy + budget gate, logs, noVNC proxy | `python ship.py` |
| **Staging twin 165.245.244.174** | the release gate's copy of the website **and** the 24/7 apply agent, compose project `jhw-autopilot` (4 containers) | `python ship.py` (when `agent/` changed) |
| **DigitalOcean Serverless Inference** | 4 models, one per vendor: `deepseek-v4.1-flash-1214`, `mistral-3-14B`, `openai-gpt-oss-120b`, `kimi-k2.6` (`backend/app/llm.py` is the one home) | - |
| **Telegram** | his phone <-> `jhw_bot` (one poller, on the twin) | with the twin |

**The state lives on jobhw.org; the work runs on the twin.**

- If the twin crashes, reboots or is rebuilt, it costs at most one 30-minute lease. The next claim
  resumes the job at the node it was in.
- Every model call goes through jobhw.org's metered proxy: one ledger, and a daily gate ($40 for the service, $20 of it his own work) checked
  *before* each call.

## 4. Components

### 4.1 On jobhw.org (production)

| Block | File | Job |
|---|---|---|
| Job Scout | `scout.py`, `scout_run.py` + sources | One search over the ATS boards directory, the daily ATS feed, Stapply (EU), TechMap, Israeli startup-db, and the ever-jobs sidecar (150+ live boards) |
| Control plane | `autopilot.py` -> `DATA_DIR/autopilot.sqlite` | Tables: campaigns, items, events, workers, skips. A lease is the checkpoint. `report()` answers **go/stop** (Pause, Skip) |
| Worker API | `main.py` `/api/autopilot/worker/*` | claim, heartbeat, report, qualify, tailor, resolve, attach, artifact, logs, pause. Bearer `AUTOPILOT_TOKEN` |
| Qualifier | `qualify.py` | See below |
| Tailor | `electronic.py` + `resume_consensus.py` | His resume + cover letter, as DOCX, PDF and run log. The auditor is never the author's vendor. US job: adds his US paragraph |
| US rules | `usjob.py` | `is_us(location, text)`; reads `## us_presence` |
| Posting resolver | `resolve.py` | Job board -> the same company + same title in our ATS index (exact, one match or none) |
| Pipeline | `tracker.py` | One row per application; Applied only on the site's confirmation, with proof attached |
| LLM proxy + budget | `proxy.py`, `llm_meter.py` | $40/day for the service, $20 for his own work, $20 for the people search; gated before the call. Every call is recorded, failures included (models-health log) |
| Live window + logs | Scout page, `/api/autopilot/logs/<kind>` | worker, LangGraph, engine, events, chromium, stagehand, telegram, all, LLM calls, 4-models health |
| noVNC proxy | `novnc.py` | `/novnc/live`, his account only -> the twin's VPC address. Never public |

The qualifier works in three steps:

1. **Title veto**, no model (for example "Clinical role, not tech").
2. **"No tech in the posting"**, no model. Only judged on a posting it actually read (at least 1,500
   characters).
3. **Model vote**, cheapest model first; a quorum of 2 of 3 scoring >= 6 qualifies. The Why column is one
   plain line ("Construction site PM, not tech").

### 4.2 On the twin (compose `jhw-autopilot`)

| Container | Role |
|---|---|
| `jhw-ap-worker` (`agent/autopilot_worker.py`) | The LangGraph loop: claim -> graph -> report. Runs the engine under watchdogs, uploads logs every 60 s, publishes the job on screen for the bot, redacts passwords |
| Engine (`agent/agent.py apply <url>`, same container) | 1) **his recorded flows** per ATS (Workday, Ashby, Greenhouse, Phenom, iCIMS ...) 2) **Stagehand** for an unknown ATS 3) **`flows/llm_driver.py`**, the generic DOM driver with the answer ladder |
| `jhw-ap-browser` | **Google Chrome (headed) in Xvfb**, CDP 127.0.0.1:9222, x11vnc + noVNC :9090 bound to 127.0.0.1 + VPC 10.114.0.3 only, persistent profile, 1.5 GB cap |
| `jhw-ap-stagehand` | act / observe / extract over the same CDP, `:8081`; reconnects after a Chrome reset |
| `jhw-ap-bot` (`agent/jhw_bot.py`) | The only Telegram poller; routes his messages (section 7) |
| Host `jhw-ap-watchdog.timer` (60 s) | Restarts a hung Chrome, removes leftovers of an interrupted recreate, writes the container logs. Does nothing while a deploy build (`jhw-ap-build`) or any `docker compose` call is running; the pool agent also skips starts, wipes and restarts during a build |

**Shared volume `./out`** holds every hand-off between these containers:

- the tailored PDFs;
- `asks/` (engine question -> his answer);
- `guidance/` (his instructions -> the form-filler);
- `autopilot.control` (next / skip / pause);
- `autopilot.current.json` (the job on screen);
- `ats_accounts.json` (mode 600);
- the logs and the LangGraph checkpoint DB.

## 5. One job, end to end (the graph)

```
(the graph of the worker; the letters, steps 4 to 6, run between tailor and browser_ok as their own phase: letters() -> people_graph.py)
fetch -> qualify -> tailor -> browser_ok -> apply -> finish
                                   ^          |
                                   '- reset_browser (stalled: retry once in a clean browser)
```

- **fetch**: plain HTTP, then the real browser if the page is thin. It finds the employer's ATS link on a
  board page, and recognises a CloudFront/WAF block page.
- **qualify / tailor**: decided and produced on jobhw.org. A US job gets the US paragraph.
- **apply**:
  - a board URL is never applied on: it uses the employer's own posting (our index, then a web X-ray
    search restricted to ATS hosts and verified on the page), or the job goes on hold;
  - the engine runs under the watchdogs in section 8.
- **finish**: reports the outcome; attaches `final-screen.png` and the run log to the Pipeline card;
  sends Telegram only for APPLIED.

LangGraph `SqliteSaver` checkpoints after every node, and `RetryPolicy` covers the network nodes.

| Outcome | Shown as | Retried on next Start? |
|---|---|---|
| Site confirmed the submission | **applied** -> Pipeline "Applied" | never |
| Filled to the Review page only | needs you | yes |
| Model rejected (with the short why) | rejected | no |
| No progress for 4 min | on hold ("Stuck") | yes |
| Human check (tick box) not ticked within 5 min | on hold ("Waiting for your tick") | yes |
| Only on a job board, employer posting not found | on hold | yes |
| Site blocks the server's IP (CloudFront 403) | on hold, documents on the card | yes |
| He pressed Skip / typed next | rejected ("Skipped by you") | no |
| He pressed Pause / typed stop | campaign paused, job back in queue | resumes |
| Crash / silence / wall | failed attempt -> retried, max 3 attempts | automatic |

## 6. Where answers come from (the ladder)

For every required field, in this order:

1. His own **recording** of this ATS (`flows/knowledge/<ats>.json`)
2. **Learned**: what the site accepted before
3. **candidate.md** facts and `## screening_defaults` (EEO, notice, sponsorship, how-heard ...)
4. **US job** (`JHW_JOB_REGION=US`): `## us_presence` gives CyberGod LLC, 16192 Coastal Highway, Lewes, DE
   19958; +1 302 515 7794; $130,000 minimum; sponsorship No; residence box = Delaware. The cover letter
   says he works from Europe via B2B.
5. **Models**: a 3-model panel for closed lists, essays from his CV for free text
6. **Him**, only for salary and self-declarations nothing above answers, and never for a widget word like
   "textbox"

Fixed rules:

- Passwords: always from `atscreds`. His one password comes from `JHW_ATS_PASSWORD` in `agent/.env`, or
  `/password` in Telegram. Logs show `***`.
- Login emails: `login_emails:` in candidate.md, tried in order when a site rejects one.
- Labels are read the way the browser exposes them: `aria-labelledby`, then `<label>`, then a meaningful
  aria-label/placeholder, then the nearest question text. Measured on a live Rippling form: 24 of 24 fields.
- Typeaheads never pick "No results found". Self-declaration and residence lists never take the first row.
- Documents are attached on every new page, each to the box that names it (Résumé / Cover letter).

## 7. Him in the loop: Telegram as a conversation

| He writes | What happens |
|---|---|
| next / skip / cancel | The engine (whole process group) is stopped; the next job starts |
| stop / pause | Campaign paused; the job goes back to the queue |
| `/password <x>` | His password for new ATS accounts; the message is deleted |
| A question ("what is the question?") | A model answers him from the job, the open question and the run's last 40 lines; the open question stays open |
| An instruction ("use 130k USD, pick the closest band") | Dropped in `guidance/`. The form-filler puts it at the top of its facts at its next step, then reports back what it did |
| The answer to a field question | Goes into that field. If it is a sentence, it is treated as an instruction instead |

The agent messages him for only three things:

- a field only he can answer;
- **TICK NEEDED**: a human check, with the live-browser link. The page is held 5 minutes, then the job is
  parked.
- **APPLIED**.

## 8. Guards and watchdogs

| Guard | Where | Trips on |
|---|---|---|
| Pause / Skip from the page | `report()` -> worker | every `BEAT_S` (20 s) |
| next / stop from Telegram | `autopilot.control` | within 2 s |
| No progress | worker, `NO_PROGRESS_S=240` | no field filled, page advanced or file attached |
| Human check | worker `CAPTCHA` pattern | the engine's own ask/blocked lines |
| Silence / wall | `STALL_S=420`, `APPLY_TIMEOUT_S` | no output / too long |
| Hung Chrome | host watchdog | 3 minutes without CDP |
| Budget | `llm_meter` | $20/day his work, $40/day the service, before the call |
| Repeat-breaker | `llm_driver` | the same action 3x on the same page |

## 9. Security

- **Secrets:** `.env` / `autopilot.env` (mode 600), never in git.
- `playrecord/` and `agent/recordings/` are gitignored. `tests/test_no_recorded_passwords.py` fails the
  build on any tracked file that types a literal into a password box.
- **Network:**
  - noVNC is never on 0.0.0.0 (VPC + loopback; gated by `ap_novnc_not_public`);
  - Chrome CDP is loopback only;
  - the worker API needs the token;
  - the log routes are his account only.
- `cap_drop: ALL` + `no-new-privileges` on stagehand, worker and bot, and a memory cap on every container.
- The models never see a credential.

## 10. Observability

The live window on Job Scout is the event stream, switchable to any full log. Downloads:

- **Everything:** `docker compose logs` of all 4 containers.
- **Worker**
- **LangGraph:** every node ENTER / LEFT / RAISED.
- **Playwright engine:** every line of every run.
- **Engine events**
- **4 models health:** OK / FLAKY / DOWN, failures by status, p95.
- **LLM calls:** every call, user-attributed.
- **Stagehand, Chromium, Telegram**

## 11. Release and operations: one command

`python ship.py --autopilot`:

1. tests (56 suites)
2. commit + push
3. **staging gate**: the website on the twin, 27 checks, **reboot**, 27 again, a 4-model advisory panel
4. **3b autopilot gate**: worker stack built detached (`systemd-run`), 13 checks including
   `ap_engine_imports`, **reboot**, 13 again
5. production deploy + verify
6. the twin's worker must reach the released jobhw.org
7. safe-point tag

Nothing is deployed after the checks.

## 12. Known limits (honest list)

- **One job at a time.** There is no parallel session pool yet; the twin is a 4 GB droplet.
- **Datacenter IP.** Some sites (Breezy, Welcome to the Jungle via CloudFront) refuse the twin's address,
  whatever the browser. Those jobs are parked with documents for him. The fix is to route the browser
  through his own home connection, which needs an always-on device at home. Rotating residential
  proxies are not used.
- **Stagehand's agent mode** answers "Method Not Allowed" (our /v1 proxy serves chat completions and
  model listing only). The engine falls back to the DOM driver.
- **The web X-ray search** has not been exercised from the twin yet; its parser and its page
  verification are tested.
- **US eligibility:** "authorized to work in the US" is answered **No**, as written in candidate.md.

## 13. Differences from the earlier sketch

| Sketch | As built |
|---|---|
| www.jobh.org | **jobhw.org** |
| LangGraph / Agno | **LangGraph** only |
| 2-4 parallel Chromium sessions | **one** job at a time, one Chrome |
| Headless Chromium | **Headed Google Chrome** in Xvfb (watchable over noVNC) |
| Unknown question -> Telegram, LLM answers after 3 min | **Models answer at once**. He is asked only for salary/self-declarations nothing else covers; messages are a conversation with the agent |
| Rejected: admin "junk" | A title veto, a no-tech gate and a 3-vendor vote, each with a plain one-line why |

## 14. File map

`backend/app/`: autopilot.py · qualify.py · electronic.py · resume_consensus.py · resolve.py · usjob.py ·
tracker.py · llm.py · llm_meter.py · proxy.py · novnc.py · main.py (routes)

`agent/`: autopilot_worker.py · agent.py · jhw_bot.py · ask.py · flows/llm_driver.py ·
flows/answer_ladder.py · flows/atscreds.py · flows/<ats>.py · userdata/candidate.md ·
docker-compose.autopilot.yml · stagehand-svc/server.ts

Operations: `autopilot_deploy.py` (twin build, gate, watchdog) · `ship.py` (the one command) ·
`docs/decisions/2026-12.md` (every incident behind these rules)

## Update 2026-12-11 (late): schema-first filling

The engine has a new rung 0. For Greenhouse, Ashby and Rippling it reads the form the ATS
publishes, answers all fields up front, and needs at most one model call. Those three skip Stagehand.
Other details:

- the qualifier reads his project list (`project_portfolio.md`);
- the idle poll is 10 s;
- WAF pages skip the browser render;
- a resumed job reuses its posting, verdict and documents;
- ads and trackers are blocked.

See `docs/FORM_FILLING_PLAN.md`.


## Update 2026-12-26: replay, brake, fence, the employer's page

From his paper "Form Automation RCA & Improved Architecture", checked against the logs first.

Measured (12 to 26 Dec, his account): 1,003 engine runs, 36 confirmed by the site (3.6%); 281 different jobs, 34 confirmed (12%). 42% of the 1,546 jobs seen came
from job boards (Himalayas alone 373), where nobody can apply.

| Paper | What was built | Where |
|---|---|---|
| 5.4 replay and regression gate | 13 forms that once beat the engine, 5 of them traps, filled by the real drivers in a real browser, no internet, models replaced by silence or by a wrong one. In CI and on the twin (`ap_forms_replayed`): a wrong form stops the release and the old version comes back | `agent/flows/bench.py`, `tests/test_replay.py` |
| 5.2 failure episodes | one record per failed run: kind (decided by code), step, page hash, open questions, slow models. No answers | `agent/flows/episodes.py` |
| 4.1 lease fencing | `epoch` +1 at every claim, sent with every report; an old run is refused although the worker has the same name | `autopilot.report`, `main._ap_item_held` |
| 5.4.5 auto stop | THE BRAKE: 3 jobs in a row with the same fault of ours stop the sending of that account until the next release, his Start or 12 h | `autopilot._outcome` |
| 4.3 breaker | a driver model that timed out is not asked again for 5 min; one wait is 25 s, not 60 | `llm_driver._llm` |
| 4.5 trace | `trace` = item + epoch in every episode | `episodes.build` |
| 5.3 scheduled reflection | the hourly cloud task (Claude), propose only | `docs/SCHEDULED_BOT_CHECK.md` |
| 4.6 SVG | `<title>` and `<desc>`; its labels were text already | `docs/build_architecture_svg.py` |

Not taken over, and why:
- "Route work authorization and visa questions to another model when Jev abstains": against his rule. A declaration comes from his file or from him.
- 10% canary traffic for 24 h: at about ten applications a day that measures nothing. The replay before the release and the brake after it do the job.
- A second reflection model on DigitalOcean every 6 h: the cloud task reads the same records and can write and test code.

The employer's page: `resolve.live()` asks the public job lists of twelve ATS for a board with exactly the company's name, when our index does not know it. It runs when a
job is READ, so the posting is also read there. Measured on 35 Himalayas jobs: 8 found. The rest is closed, on an ATS without a public list, or under another name.
