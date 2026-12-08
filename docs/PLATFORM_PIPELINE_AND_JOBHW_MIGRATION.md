# JobHW: platforms, release pipeline, the four models, tests, and the jobhw.org move

Written 8 December 2026 for the jobhw.org project. It explains how the cybergod.ai side releases
code (staging twin, production, GitHub), how JobHW does it today, where the two differ, and every
change made when the product moved from jobhuntwow.com to jobhw.org.

Everything here was read from the code or measured on 6 and 7 December 2026. Where something is a
proposal rather than a fact, it says so.

---

## 1. The platforms

| | Production | Staging twin |
|---|---|---|
| Droplet | `64.225.108.200`, FRA1 | `165.245.244.174`, FRA1 |
| Size | 4 GB / 2 AMD vCPU / 80 GB | same size, image and region, on purpose |
| Name in the DO console | `ubuntu-s-1vcpu-1gb-fra1-01` (the name lies: it is the size it was CREATED at) | `ubuntu-s-2vcpu-4gb-amd-fra1` |
| Cost (Nov 2026 invoice) | $28.00 / month | $28.00 / month |
| What runs there | every live site behind ONE shared Caddy (`videodead-caddy-1`, owns :443) | `colt-web` + a throwaway `staging-caddy`, synthetic data only |

Why the twin is the same size: the staging gate REBOOTS it. The 2026-08-07 outage was a config that
was valid on disk but only re-read at the next kernel reboot, which took every domain down at once.
Production can never be rebooted as a test, so the twin is rebooted instead, on every release.

**Twin drift is checked on every ship.** The 7 Dec ship printed:
`TWIN DRIFT: staging kernel 6.8.0-151-generic != production 6.8.0-155-generic` - the reboot test is
then validating a kernel that will not ship. Patch the twin to match.

### JobHW today

* JobHW runs on the **production droplet** as `jhw-web`, behind the same shared Caddy.
* JobHW's own staging gate (`deploy/stagegate/gate.py`) exists and is complete, but it only runs
  when `JHW_STAGING_HOST=<ip>` is set. With no value it prints `SKIP` and the release continues
  UNVALIDATED (it says so out loud). There is no hardcoded default on purpose.
* JobHW deploys **directly from the PC**: the image is built on the droplet by `deploy_direct.py`.
  GitHub is the source of truth for code and is pushed on every ship, but it is **not in the deploy
  path** (no GHCR, no CI deploy). cybergod moved past that in October; see section 5.

---

## 2. The one command

Both projects follow the same rule: **one orchestrator, one command**. Flags narrow it, they never
split it. Every other script is a building block the orchestrator calls.

```
cd "C:\Python SW\Linkedin Scraper\jobhuntwow-app"
python ship.py
```

| Stage | cybergod.ai `ship.py` | JobHW `ship.py` |
|---|---|---|
| 1 | TESTS (engine gates, node gates, pytest, authz audit, deck quality) | TESTS (requirements parse, compile + null-byte scan, ruff F821/F811/F822, the suites) |
| 2 | COMMIT + PUSH (refuses off `main`, refuses a tree behind origin, shows every path it adds) | COMMIT + PUSH (always pushes; verifies `origin` is `feranicus/jobhuntwow.com`) |
| - | bill check (`cost_report.py --reconcile`), model catalogue check, deploy lock (`teamlock.py`) | - |
| 3 | STAGING GATE on the twin, with reboot | STAGING GATE (only if `JHW_STAGING_HOST` is set) |
| 4 | DEPLOY WEB (`deploy_web_direct.py`, same commit bytes as staging) | DEPLOY WEB (`deploy_direct.py`, one ssh session) |
| 5 | DEPLOY BOTS, VERIFY (engine hashes inside containers, bot-404 gate, security headers, Caddy guard, backups, log shipping, patch posture) | VERIFY (public site + sha256 of the code inside the running container) |
| 6 | SAFE POINT (`last-known-good` + dated `good-*` tag), RELEASE NOTES by 4 models, sent by Gmail + Telegram | SAFE POINT (`last-known-good` + `good-*` tag) |

Useful flags (JobHW): `--test` (stop after tests), `--no-stage`, `--no-reboot`,
`--rollback [TAG]`, `-m "message"`, and `OVERRIDE_PANEL=1` to promote through a panel halt.

---

## 3. The staging gate

`stagegate.py` (cybergod) and `deploy/stagegate/gate.py` (JobHW) do the same thing:

```
deploy to the twin (same function production uses) -> health checks
  -> REBOOT the twin -> health checks again -> completeness -> 4-model review panel -> GO / NO-GO
```

* **The reboot is real.** `reboot_recovery` requires `/proc/sys/kernel/random/boot_id` to CHANGE.
  Waiting for ssh to answer again is not a reboot test.
* **Every check runs twice**, before and after the reboot, compared by name. cybergod ran 47/47 on
  7 Dec (22 checks x 2, plus reboot and completeness).
* **The gate knows what it expects.** A committed `EXPECTED` list is compared against both passes. If
  the post-reboot run was cut short, that is MISSING EVIDENCE, never a smaller pass.
* **Deterministic checks decide.** The model panel writes a verdict and its reasons; it never
  overrides a check, in either direction.

JobHW's 21 in-twin checks (full table in `docs/CICD.md` section 1) include `api_auth` (401 with no
cookie), `app_served` with a browser User-Agent, `chat_stream_delivers` (counts streamed bytes),
`job_completes` + `job_artifacts_rendered` (a real generate job, files on disk, each at least 6 KB),
`auditor_not_author`, `engine_fresh` (sha256 of the code inside the container), `events_written`,
`runs_as_nonroot`, `no_published_ports`, `secret_not_baked_into_image`.

What the JobHW gate does NOT prove (stated so nobody infers it): the vhost, TLS and SSE buffering
through Caddy (the twin has no shared proxy), the ATS apply drivers (they run on the PC), and the
frontend bundle by hash.

---

## 4. The four models

### The chain

One home for the order: `enrich._FALLBACKS` in the cybergod engine. Four models from **four vendors**,
so a provider outage or a model-family blind spot cannot take the product down:

```
deepseek-v4.1-flash-1017  ->  openai-gpt-oss-120b  ->  mistral-3-14B  ->  kimi-k2.6
       (DeepSeek)                  (OpenAI)              (Mistral)         (Moonshot)
```

All four are called through DigitalOcean Serverless Inference with ONE key (sha256 prefix
`b4bb02748df6`, held under two names, `OPENAI_API_KEY` and `DO_INFERENCE_KEY`). JobHW uses the
same key.

### Where they are used

| Use | How the four models are used |
|---|---|
| cybergod engine | writes the deck prose; findings are split into shards across all four; an ungrounded paragraph is rejected |
| Staging panel | 2 "soldiers" (did it work?) + 2 "auditors" (what did we miss?), split from the chain, writing a verdict on the gate's evidence |
| Release notes | all four write the notes; FIXED / NEW / NEXT; sent by Gmail API and Telegram |
| Perseus SOC | four-vendor consensus on live incidents; proposes detection rules, code decides (capped at 12 incidents / $0.30 a day) |
| JobHW tailoring | `backend/app/resume_consensus.py` runs its own four-model chain |

### Rules that came from incidents

* **Listed is not callable.** `modelcheck.py` calls each chain model before deploy and prints
  `usable` per model. A marketing name from a pricing page once sat at the head of the chain and
  404'd on every assessment for days.
* **A suffix is a different model** (`-v4.1-flash` vs `-v4.1-flash-1017`).
* **Instruct models only.** Reasoning models break the strict-JSON contract.
* **Repair what the server names.** kimi demands `temperature=0.6`; the 400 body says so and the retry
  sends exactly that. Never strip fields until something works.
* **Deprecations are dated.** DO retired `llama-4-maverick` and `gemma-4-31B-it` on 9 Nov and
  `deepseek-3.2` on 23 Nov 2026. See `docs/decisions/2026-11-deepseek-deprecation.md` (cybergod).

> **Open defect found while writing this:** JobHW's `resume_consensus.CHAIN` still starts with
> `deepseek-3.2`, and `deploy/stagegate/quorum.py` falls back to `deepseek-3.2` too. That model was
> retired on 23 Nov. JobHW should take the same chain as cybergod (DeepSeek V4.1 Flash 1017 head).

---

## 5. GitHub: the cybergod pipeline

cybergod has a full CI/CD path in GitHub Actions. JobHW does not have this yet.

### `ci.yml`: `quality-and-secrets` (the required check)

* Builds `Dockerfile.ci` (the pinned toolchain) and runs **`python ship.py --test`**: the operator's
  own test phase, never a YAML copy of it.
* Gets **no secrets** and runs with **`--network none`**. The checkout is mounted read-only and the
  gate works on its own copy.
* gitleaks scans for secrets. The repo is PUBLIC; real keys are gitignored and asserted untracked.

### `pipeline.yml`: one automatic path on every push to `main`

```
gate (waits for quality-and-secrets)
  -> build + sign the artifacts (colt-web, colttechbot, cassandra; built ONCE, tagged by commit SHA, attested)
  -> scan the artifacts (Trivy, pinned; a CRITICAL finding stops the promotion)
  -> staging + reboot gate (stagegate.py against the SAME image; full log uploaded as an artifact)
  -> production (environment `production` = a human approves; takes the deploy lock;
                 pulls the scanned image, never builds on production; then checks the shared proxy)
```

Run #60 on 7 Dec 2026: all six jobs green, 20 min 12 s.

* **One artifact.** Staging and production run the same bytes. Promotion picks a tag; it never
  rebuilds.
* **CI calls the repo's scripts** (`stagegate.py`, `deploy_web_direct.py`, `deploy.py`,
  `teamlock.py`). Re-implementing a deploy in YAML is how two writers end up on one Caddyfile.
* **One droplet, one deploy.** Every droplet job is in the `production-droplet` concurrency group
  AND takes `teamlock` (a `mkdir` lock on the droplet), because a concurrency group cannot see a
  laptop. Stale locks clear after 45 minutes.
* **Rollback:** `workflow_dispatch` with a commit SHA, or `python ship.py --rollback`.

### Why `Bypassed rule violations` appears on every direct push

A required status check cannot be satisfied by a direct push (the commit has no check runs yet).
`python ship.py --pr` (`shipflow.py`) is the clean path: branch -> push -> PR -> wait for the gate ->
squash-merge. The merge is the deploy, so PR mode stops there.

### Other workflows

`finops-daily.yml` (06:20 UTC bill check against DigitalOcean), `uptime.yml` (off-box probes),
`security.yml`, `codeql.yml`, `provision-patchwatch.yml`, `import-dashboards.yml`. `deploy.yml` and
`web-deploy.yml` are manual only, so one push cannot produce two deploys.

### Secrets

Never in git. They live only as GitHub Actions secrets and in `chmod 600` env files on the droplet.
`python set_secret.py NAME` reads the value on stdin. The CI deploy key is a dedicated key with no
passphrase, proven by `ci_key.py` (shape, `ssh-keygen -y`, one real ssh) before it is uploaded.

### Proposal: bring JobHW to the same shape

Not done yet. In order:

1. Set `JHW_STAGING_HOST=165.245.244.174` so JobHW's existing gate actually runs (the twin is already
   paid for). Today every JobHW release is unvalidated.
2. Add `quality-and-secrets` to the JobHW repo running `python ship.py --test` in a pinned image.
3. Build the `jhw-web` image once in CI, scan it, and have staging and production pull it.
4. Put JobHW's AI calls through the cost meter (see section 8).

---

## 6. Tests

### cybergod, every ship

| Layer | What runs |
|---|---|
| Engine regression gates | `test_ca_pivot.py`, `test_recall.py` (255 checks), `test_brand_rarity.py` |
| Build checks | GEOPOL HTML in 3 languages, clarify questions, impressum, no undefined names, deck quality, `authz_audit.py --local` (every non-public route refuses an anonymous caller) |
| Frontend gates (node) | `api_contract`, `canvas_smoke`, `header_layout` (6 languages fit), `contrast_gate`, `partners_gate`, `i18n_catalogue --check`, `run_i18n_audit`, `shipped_shell` (no source maps, secrets or comments shipped) |
| pytest | 1,652 passed, 46 skipped on the operator's PC on 7 Dec (1,681 in the Linux sandbox, where fewer tests skip) |

### JobHW, every ship

Requirements parse, compile + null-byte scan, ruff F821/F811/F822, then the suites:
`tests/` (alert chain, open-wallet chat, employer ladder, frontend symbols, gate governance, gate
integrity, LLM event writes, pipeline drag-and-drop, portfolio/top-5, security console, security
headers, SPA guard, CLAUDE.md size) and `backend/tests/test_resume_consensus.py`.

### How tests are written here (both repos)

* Prove the test can fail: break the thing it guards and watch it go red (mutation check), then
  restore byte-for-byte.
* Run the baseline first; a red suite scores every mutation as "caught".
* Assert the property, never a string the error text also contains.
* Tests never reach the internet.
* When a rule changes, the test is rewritten and the old reasoning is kept beside it.

---

## 7. jobhuntwow.com -> jobhw.org

### What happened

`jobhuntwow.com` expired and is now parked by GoDaddy on somebody else's server. `jobhw.org` (DNS at
GoDaddy, console only, no API credential in the repo) became the product's address. The first ship
after the DNS change failed in a way that mattered: every visitor who typed `www.jobhw.org` was 301'd
to `jobhuntwow.com`, a domain we no longer hold. The redirect had the right shape and the wrong
**direction**; every test passed while computing the wrong destination.

### Live state, measured 7 Dec 2026

```
https://jobhw.org/             200  259,898 bytes (the real landing page)
https://www.jobhw.org/         301 -> https://jobhw.org/
https://jobhw.org/login        the React app
TLS jobhw.org                  69 days left
```

### Changes in the JobHW repo

| File | Change |
|---|---|
| `backend/app/hosts.py` | `CANONICAL = "jobhw.org"` (overridable by `JHW_CANONICAL_HOST`). `REDIRECT_HOSTS = {"www.jobhw.org"}`. New `DEPARTING = {"jobhuntwow.com", "www.jobhuntwow.com"}`: names we are leaving and must NEVER redirect to. `canonical_is_sane()` + a derived self-test refuse a canonical in `DEPARTING`. The redirect is issued by the app, not by Caddy, so every request is logged first. Target host is a constant, never read from the request (no open redirect, CWE-601). `/.well-known/` is never redirected (ACME) |
| `backend/app/main.py` | CORS origins derived from `hosts.py`, not typed |
| `domains.py` | `CANON` derived from `hosts.py`; a derived name may never equal the canonical |
| `deploy/caddy/jobhuntwow.caddy` | `jobhw.org` is the canonical site block; `www.jobhw.org` is proxied to the app, which issues the 301 |
| `frontend/public/.well-known/security.txt` | updated to the new domain |
| `ship.py` | `_public_ok()` derives the host from `hosts.py` and checks the LANDING page (status, bytes, banner), not just "something answered" |
| `deploy_direct.py` | `CANON` from one place (8 literals removed) |
| `deploy/fix_caddy.py` | `OURS` read from the committed snippet |
| `tests/test_gate_integrity.py`, `test_security_console.py`, `test_alert_chain.py` | updated to the new domain |

### Changes on the cybergod side (it runs the shared proxy and the fleet view)

| File | Change |
|---|---|
| `estate.py` | the ONE list of live and retired sites. `jobhuntwow.com` + `www` added to `RETIRED` (6 Dec 2026); `DEPARTING`, `owned_hosts()`, `landing_ok()`, owner routing (`owner_of()`, `repair_command()`), so a JobHW fault names JobHW's repair command instead of failing cybergod's CI |
| `recover.py` | `probe_landing()` reads the FIRST response and does not follow redirects. A probe that follows redirects reported a parked domain as healthy |
| `caddyguard.py` | outside view uses `probe_landing`; certificate expiry hosts DERIVED from live sites, so a retired domain no longer fails the certificate check |
| `deploy/caddyguard/agent.py` | expected vhost fallback no longer lists jobhuntwow.com |
| `deploy_jobhuntwow_caddy.py`, `deploy_jobhuntwow_obs.py`, `incident_report.py` | literals moved to jobhw.org |
| `perseus.py` | the rollout entry is now labelled `jobhw.org` |
| `fleet.py` (CLI and web) | the JobHW row is named `jobhw.org` |
| `tests/test_domain_transition.py` | 21 tests guarding the direction, the departing set and the probe |

### Lessons that are now rules

1. A redirect to a name you do not control is worse than a dead link: whoever registers it next
   inherits your traffic.
2. Check the departing set FIRST; an "owned hosts" check masked it once (one guard hiding another).
3. A health probe must read the first response, not the end of a redirect chain.
4. A retired domain must leave every list that probes it: certificate checks, the fleet page, the
   Perseus rollout. `estate.RETIRED` is the one place to retire a site; tests derived from it now
   fail the build if a retired site is still in the rollout or on a fleet page.
5. Test the live site in a browser before calling it done.

---

## 8. Open items for JobHW (measured, not yet fixed)

| Item | Why it matters |
|---|---|
| Model chain head `deepseek-3.2` is retired (section 4) | calls to a retired model fail and fall through the chain |
| `events_log_unwritable PermissionError(13)` in `jhw-web` | JobHW's AI calls are not recorded, so the daily DigitalOcean bill check cannot see JobHW's spend on the shared key |
| JobHW AI calls are not metered | same key as cybergod; part of the $0.18 gap between DigitalOcean's December AI charge ($0.66) and our meter ($0.48) on 7 Dec |
| Landing page text still says jobhuntwow.com | brand decision, not a code defect |
| `docs/CICD.md` panel table still lists `deepseek-3.2 / llama-4-maverick / gemma-4-31B-it` | stale; three of those are retired |
| `JHW_STAGING_HOST` unset | every JobHW release skips the staging gate |
