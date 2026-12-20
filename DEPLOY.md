# Deploying JobHuntWOW ("Electronic")

## ONE command (PowerShell)

```powershell
cd "C:\Python SW\Linkedin Scraper\jobhuntwow-app"
python ship.py
```

That is the whole deploy. It does, by itself:

1. **preflight** — one SSH to the droplet (key auto-detected from `%USERPROFILE%\.ssh`).
2. **ship** — tars the build context (`backend/`, `frontend/`, `Dockerfile.web`, `index.html`,
   `docker-compose.web.yml`, `deploy/caddy/`) and scp's it to `/opt/jobhuntwow`.
   `node_modules`, `dist`, `__pycache__`, `.git` and any `.env` are excluded.
3. **secrets** — writes `/opt/jobhuntwow/.env` (chmod 600) over **stdin**, never in argv.
4. **build ON THE DROPLET** — `docker compose -p jobhuntwow -f docker-compose.web.yml build`.
   No registry, no GitHub, no CI wait.
5. **start** — `up -d --force-recreate` (never `--remove-orphans`: shared host).
6. **Caddy** — runs `deploy/fix_caddy.py` on the droplet: it parses the shared Caddyfile,
   expands `{$DOMAIN}`, strips our hostnames out of any block that is not ours (this is what
   removes the old static one-pager), re-appends our managed block, validates and reloads.
   Other vhosts (videodead, cybergod.ai) are never touched; a timestamped `.bak` is kept.
7. **verify** — tags the request and greps jhw-web's access log to PROVE public traffic reaches
   the container, then asserts `/api/health` is JSON, `/` is the landing, `/login` is the SPA.

**GitHub is not involved.** `python ship.py` commits and pushes for source control as part of the ship; it is not
part of deploying. Other verbs:

- `python jhw.py status` — is the public site our app?
- `python diagnose_web.py` — who serves the domain, and how do events reach Grafana (section G)
- `python probe_models.py` — ask the live endpoint which models answer, with status + timing
- `python deploy/mailcheck.py --to you@x` — ask Google why OTP mail fails
- `python jhw.py obs` — verify events reach Loki and install the Grafana dashboard
- `python jhw.py logs --grep otp` — tail jhw-web


---

# JobHuntWOW ("Electronic") — how www.jobhuntwow.com is built and deployed

**Single source of truth. Everything below is code in this repo; GitHub builds it and ships it to the
droplet. Nothing is built on the droplet. Nothing on the droplet is hand-edited.**

## The one command

```bash
cd "C:\Python SW\Linkedin Scraper\jobhuntwow-app"
python ship_web.py
```

That does all of it: preflight (git + `gh` + repo/remote, bootstrapping them if missing) -> refuse to
push if a secret file got staged -> commit + push -> trigger and stream the deploy workflow -> verify
`https://www.jobhuntwow.com/api/health` returns `200`. It is idempotent: re-run it any time.

Requirement, once: the GitHub CLI installed and logged in (`gh auth login`).

## Architecture (one host, one image)

```
Browser --HTTPS--> www.jobhuntwow.com  (A-record -> droplet)
                      |
              shared Caddy container   (already owns :80/:443, auto-TLS via Let's Encrypt)
                      |  reverse_proxy jhw-web:8000     <- deploy/caddy/jobhuntwow.caddy
                      v
                  jhw-web   ONE container: FastAPI backend + the built React SPA
                            (Dockerfile.web, uvicorn serve:app, non-root, no published port)
```

- **One image, not two.** `Dockerfile.web` stage 1 builds `frontend/` with vite; stage 2 runs the
  FastAPI app and serves `dist/` from the same process. There is no nginx container in production and
  no `/api` proxy hop inside the pod: `/api/*` routes win over the SPA catch-all by registration order.
- **No published ports.** `docker-compose.web.yml` publishes nothing. The only way in is the shared
  Caddy, over the shared Docker network, by container name.
- **One network.** `jhw-web` is defined in exactly one compose file on exactly one network. A container
  on two networks makes Docker DNS hand the proxy an unreachable IP -> intermittent 502. The deploy
  asserts the container is on exactly ONE network and fails if not.
- **Isolation.** VideoDead / Amnezia / colt-stack are never modified. Our vhost is a separate block
  delimited by `# jhw:jobhuntwow BEGIN/END` markers.

## The pipeline (`.github/workflows/web-deploy.yml`)

Runs on push to `main` touching `backend/**`, `frontend/**`, `Dockerfile.web`,
`docker-compose.web.yml`, `deploy/caddy/**`, or the workflow itself - or via "Run workflow".

1. **build** (`permissions: packages: write`) - GitHub builds `Dockerfile.web` and pushes
   `ghcr.io/<owner>/jhw-web:latest` and `:<sha>` to GHCR, labelled
   `org.opencontainers.image.source` so GHCR links the package to the repo (no "make public" click
   needed; the deploy also `docker login`s with the workflow token).
2. **deploy** (`permissions: packages: read`) - optional Tailscale hop, then SSH to the droplet to:
   - `scp` `docker-compose.web.yml` + `deploy/caddy/jobhuntwow.caddy` to `/opt/jobhuntwow/`,
   - write `/opt/jobhuntwow/.env` (chmod 600) from the `JHW_ENV_B64` secret, or keep the existing one
     and fail loudly if there is none,
   - `docker compose -p jobhuntwow -f docker-compose.web.yml pull && up -d --force-recreate`
     (**never** the remove-orphans flag - it has deleted live sibling services in this fleet),
   - strip the `# jhw:jobhuntwow BEGIN/END` block from the shared Caddyfile, re-append the committed
     snippet, `caddy validate`, then `caddy reload --force` (restores the backup and fails if validate
     fails, so a bad config can never take the site down),
   - verify: image, single network, and the real proxy hop `caddy -> jhw-web:8000/api/health`
     (**fatal** if it fails), then the public vhost (**warning only** - it depends on the DNS step).

Every `ssh`/`scp` carries `-o ConnectTimeout=10 -o BatchMode=yes -o ServerAliveInterval=15
-o ServerAliveCountMax=4 -o StrictHostKeyChecking=accept-new`. A missing timeout once hung a deploy
for 40 minutes.

Rollback: re-run the workflow from an older commit, or set `WEB_TAG=<sha>` in `/opt/jobhuntwow/.env`
and re-run. The `jhw_data` volume persists across image changes.

## What you must set (once)

### GitHub secrets - Settings -> Secrets and variables -> Actions -> *Secrets*

| Secret | Required | What it is |
|---|---|---|
| `DROPLET_SSH_KEY` | **yes** | Private SSH key (PEM, whole file) that can log into the droplet. |
| `DROPLET_HOST`    | yes*    | Droplet address for SSH, e.g. `64.225.108.200`. *Not needed if you set the `TAILNET_HOST` variable. |
| `DROPLET_USER`    | no      | SSH user. Defaults to `root`. |
| `JHW_ENV_B64`     | **yes** (first deploy) | **Base64 of your runtime `.env`** (`DO_INFERENCE_KEY`, `AGENT_PROXY_TOKEN`, `QWEN_MODEL`, ...). It is written to `/opt/jobhuntwow/.env` chmod 600 and never echoed. Omit it later to keep whatever is on the droplet. |
| `TS_AUTHKEY`      | no      | Tailscale auth key, only if the droplet's `:22` is not reachable from GitHub runners. The step is skipped when empty. |

`GITHUB_TOKEN` is built in - you do not create it.

Make the base64 (do not paste the raw file into the secret box):

```bash
# macOS/Linux:  base64 -w0 .env
# Windows PowerShell:
[Convert]::ToBase64String([IO.File]::ReadAllBytes(".env"))
```

### GitHub variables - same page, *Variables* tab (optional)

| Variable | Default | What it is |
|---|---|---|
| `TAILNET_HOST` | (unset) | Tailscale IP of the droplet; used instead of `DROPLET_HOST` when set. |
| `JHW_NETWORK`  | `videodead_appnet` | The **existing external** Docker network the shared Caddy is on. |

### DNS - the ONE irreducible human step

At the registrar for `jobhuntwow.com`:

```
A    @      ->  <droplet public IP>      (64.225.108.200 at the time of writing)
A    www    ->  <droplet public IP>
```

Only the domain owner can do this; no script can mint DNS credentials. Until both records point at
the droplet, Caddy cannot issue a certificate and `https://www.jobhuntwow.com` will not answer - the
deploy still succeeds and prints a warning, and `ship_web.py`'s final check will report it.

**Remove any GitHub-Pages A-records (185.199.108-111.153) and the `www` CNAME to GitHub.** A domain
half-claimed by GitHub Pages while DNS caches expire is exactly the 404/502 flip-flop that cost days
on the sibling project.

## Keys minted on the box, never sent from the PC (2026-12-17)

Three files in `/opt/jobhuntwow` are created by the deploy ONCE and never rotated by a release
(each `chmod 600`, none in git, none in the payload):

| File | Holds | Why it must not change |
|---|---|---|
| `session.env` | `SESSION_SECRET` | signs every login cookie - a new one logs every user out |
| `vault.env` | `JHW_VAULT_KEY` | encrypts stored ATS passwords - a new one makes them unreadable |
| `everjobs.env` | the Ever Jobs API key | shared by jhw-web and the sidecar |

`session.env` is seeded from the `SESSION_SECRET` the live `.env` already had, so the release that
introduced it logged nobody out. To log everyone out on purpose (a leaked key), delete
`session.env` on the droplet and ship. Back these files up with the data volume.
`tests/test_session_stable.py`

## Known collision to check before the first deploy

The droplet already serves the **static** `jobhuntwow.com` one-pager through the same shared Caddy
(legacy `deploy_jobhuntwow_caddy.py`, and the cabinet previously lived at `app.jobhuntwow.com`).
Caddy refuses a config with the **same site address in two blocks**. If an apex `jobhuntwow.com {...}`
block already exists, `caddy validate` fails, the deploy restores the backup and exits non-zero -
safe, but it will not go live. Fix one of:

- remove the legacy apex block from the droplet's Caddyfile (preferred: this repo's block becomes the
  only owner of the name), or
- drop `jobhuntwow.com,` from `deploy/caddy/jobhuntwow.caddy` and serve only `www.jobhuntwow.com`.

Either way the change is a **committed file + a re-run**, never an SSH edit.

## Files - what to edit for what

| Want to change... | Edit this, then `python ship_web.py` |
|---|---|
| The app itself (API, cabinet, chat) | `backend/app/**`, `frontend/src/**` |
| The image (deps, build, entrypoint, SPA serving) | `Dockerfile.web` |
| The container (limits, env, volumes, network) | `docker-compose.web.yml` |
| The vhost / reverse proxy / TLS | `deploy/caddy/jobhuntwow.caddy` |
| The pipeline | `.github/workflows/web-deploy.yml` |
| Runtime secrets | the `JHW_ENV_B64` GitHub secret (never a file in git) |

## Security posture (enforced in the files above)

- Non-root `USER jhw` (uid 10001); `no-new-privileges:true`; `cap_drop: [ALL]`.
- No published ports at all - nothing on `0.0.0.0`.
- `mem_limit: 1g`, `cpus: 1.0`; `json-file` logs capped at 3 x 10 MB.
- `HEALTHCHECK` on `/api/health` in the image *and* in compose.
- Secrets only in `/opt/jobhuntwow/.env` (chmod 600) and GitHub Actions secrets. Never `COPY`d into
  a layer, never printed. `.env` is gitignored, and `ship_web.py` aborts if one is ever staged.
- Not enabled (deliberately, and honestly): read-only root filesystem. It was not verified against
  this backend's write paths, and an unverified control is worse than a documented gap.

## Diagnostics (read-only SSH only - never fix anything by hand)

```bash
docker compose -p jobhuntwow -f /opt/jobhuntwow/docker-compose.web.yml ps
docker logs --tail 100 jhw-web
docker inspect jhw-web -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}'   # must be ONE
```

To change anything you found: edit the committed file and run `python ship_web.py`.

## Backups

All app state is JSON on the `jobhuntwow_jhw_data` Docker volume:

```bash
docker run --rm -v jobhuntwow_jhw_data:/d -v "$PWD":/b alpine tar czf /b/jhw_data_backup.tgz -C /d .
```

## Adding another domain (worked example: jobhw.org)

1. **Caddy** — add the hostnames to `deploy/caddy/jobhuntwow.caddy` and to `fix_caddy.OURS`
   (`tests/test_gate_integrity.py` fails the build if the two disagree, because a hostname we serve
   but do not claim can still be taken by another vhost on that droplet).
2. **DNS at the registrar** — `python domains.py` prints the records. For Squarespace: Domains ->
   DNS -> DNS Settings, **delete the "Squarespace Defaults" preset** (its four A records, the
   `www` CNAME and the HTTPS/SVCB row keep the name pointing at Squarespace and win over anything
   added underneath), then add two A records, `@` and `www`, both to the droplet IP. No CNAME, no
   HTTPS record, no URL-forwarding rule — Caddy does the redirect with its own certificate.
3. **Wait for DNS**, then `python ship.py`. The certificate is issued on the first request.
4. `python domains.py` again to confirm: every name resolves here and every redirect answers 301
   to the canonical host.

## The twin's lock (2026-12-12)

Two things deploy to and REBOOT the staging twin: `python ship.py` on the operator's PC, and the
staging job of `.github/workflows/pipeline.yml` (started by ship.py's own push). Both take ONE lock
on the twin, `teamlock.TWIN_LOCK` = `/opt/jobhuntwow/.staging.lock`:

- `ship.py` takes it BEFORE the push and releases it after the last twin check (in a `finally`).
- The pipeline WAITS for it (`teamlock.py --acquire --wait 3600`) instead of rebooting the twin
  under a running ship. Expect the pipeline's staging job to show "HELD by <you>@<pc> - waiting"
  while your ship runs; that is the lock working.
- A lock older than 90 minutes is stale and broken automatically (a killed run cannot clean up).
- An unreachable twin fails OPEN, out loud. Nothing to run by hand. `tests/test_twin_lock.py`.

**An unanswered lock check is not a free twin (2026-12-20).** One `ssh rc=255` at lock time used to
fail OPEN for the whole ship: the push started the pipeline, the pipeline took the lock nobody held,
and the two rebooted the twin under each other (local: boot_id "CHANGED AGAIN"; GitHub: pre-reboot
pass cut at rc=255, panel 4 NO-GO). Now `ship.py` asks again (3 x 15 s); if it is still unanswered it
takes the lock BEFORE its first twin step (`_twin_lock_retake`), and waits if the pipeline got there
first. `tests/test_twin_lock.py` asserts it.

## The standby pool - the autopilot for other users (2026-12-13)

Any signed-in account can now press **Start Qualifying & Applying**. His account keeps its own stack
(`jhw-ap-*`). Everyone else gets one of two **standby slots** on the twin (`jhw-ap-slot1-*`,
`jhw-ap-slot2-*`: Chrome + noVNC + worker), or a place in a queue when both are taken.

- **Asleep until leased.** The slots are compose services behind profile `pool`: `python ship.py
  --autopilot` installs them but starts nothing. `pool_agent.py` (systemd `jhw-ap-pool.timer`, every
  30 s, on the twin itself) asks jobhw.org which slots are leased and starts only those.
- **Wiped between users.** Pause/Stop with nothing else running, log out, 10 minutes with nothing
  left to do, or a 2-hour lease while someone waits: the slot goes to `wiping`. The agent removes the
  containers, the browser-profile volume and every slot folder, measures that nothing is left, and only
  then reports `wiped`. A slot that will not wipe stays out of service.
- **Isolated by construction.** Each slot holds its own HMAC-derived tokens (never the master ones):
  it can claim only its leaseholder's jobs, its model calls are charged to that user's own budget, and
  it never gets his Telegram, his home IP (Tailscale), his candidate.md, his templates or his ATS
  password. Each user's noVNC shows only their own slot (VPC ports 9091 / 9092).
- **Check it:** `journalctl -u jhw-ap-pool` on the twin; the gate's `ap_pool_ready` check.
  Tests: `tests/test_pool.py`.
