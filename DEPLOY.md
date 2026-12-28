# Deploying JobHuntWOW

One command, since 24 December 2026 the same for everybody. Why it changed: `docs/CICD_ONE_ROAD_MIGRATION.md`.

```
python ship.py
```

| Where | What | Stops the release |
|---|---|---|
| this PC | tests; learned answers and his resume go into candidate.md | a red test |
| this PC | branch `ship/...`, pull request, wait for `quality-and-secrets` and every other check, merge | a red check, somebody's open question |
| GitHub | build `jhw-web` once, beside the gate; sign it | the build |
| GitHub | Ever Jobs: built only when its commit or our pins changed | never (the servers keep the one they run) |
| GitHub | scan with Trivy, read the signature | a CRITICAL finding, a foreign image |
| twin | deploy the same image, 28 checks, REBOOT, 28 checks, the panel | one missing or red check |
| owner's PC | new `.env` lines to the server (names printed, values never); Electronic deployed and tested on the twin when `agent/` changed | a red agent |
| GitHub | the owner's yes. `python ship.py` gives it for him | no yes |
| production | `ship.py --promote`: newest commit only, backup, keep the running version, pull, check, **go back by itself** | anything |
| GitHub | `ship.py --aftercare`: safe point, every page, security counts, the log to the owner | nothing, it reports |
| owner's PC | the worker reaches the new site, resume pushed, the key's old copy deleted | |

Run it again at any time: it picks up the open branch, pull request or run. Two merges close together: the older waiting run
is cancelled. A commit that did not get a yes in time can never replace a newer one.

**Emergency, GitHub is down:** `python ship.py --direct`. This PC deploys to the twin and to production and the servers compile,
as every release did until 24 Dec 2026. The commit carries `[direct]`, so GitHub does not deploy it again.

**Going back:** `python ship.py --rollback [TAG]` from the PC, or on GitHub: Actions, pipeline, Run workflow, the older tag
(first 12 characters of the commit). The data is not touched. Backups: `/var/backups/jhw/<time>/` on production, the last seven;
every SQLite file is opened and counted after copying. They are on the same server: a copy elsewhere is still missing.

**A second developer:** `python ship.py --add-developer LOGIN`. He clones, runs `gh auth login` and `python ship.py`. He gets no
server key and no `.env`; from then on a change needs a review.

| Rule | Where it is written |
|---|---|
| main: a pull request and a green gate; from two people on a review | `deploy/pipeline/shipflow.py` `protection()` |
| environment `production`: waits for the owner | `governance()`, applied by the owner's own run |
| environment `droplets`: holds `DROPLET_SSH_KEY`, only for main | `governance()`; `ci_key.py` finds or makes the key |
| who must review what | `.github/CODEOWNERS` |
| one release per server at a time | `teamlock.py`: production's lock is shared with herkos.net and s4biz.io, the twin has its own |

Actions logs are public. `--promote` and `--aftercare` print only their verdict there; the whole log is kept on production in
`/opt/jobhuntwow/release-logs/` and sent by mail and Telegram.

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

## What must exist once

* The GitHub CLI, signed in: `gh auth login`.
* The server key. `python ship.py` puts it into the environment `droplets` by itself; `python ship.py --fix-ci-key` makes and
  proves a new one.
* `/opt/jobhuntwow/.env` on the server. The owner's PC keeps it current; GitHub never holds it.

### DNS - the ONE irreducible human step

At the registrar for `jobhuntwow.com`:

```
A    @      ->  <droplet public IP>      (64.225.108.200 at the time of writing)
A    www    ->  <droplet public IP>
```

Only the domain owner can do this; no script can mint DNS credentials. Until both records point at
the droplet, Caddy cannot issue a certificate and `https://www.jobhuntwow.com` will not answer - the
deploy still succeeds and prints a warning.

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

| Want to change... | Edit this, then `python ship.py` |
|---|---|
| The app itself (API, cabinet, chat) | `backend/app/**`, `frontend/src/**` |
| The image (deps, build, entrypoint, SPA serving) | `Dockerfile.web` |
| The container (limits, env, volumes, network) | `docker-compose.web.yml` |
| The vhost / reverse proxy / TLS | `deploy/caddy/jobhuntwow.caddy` |
| The pipeline | `.github/workflows/pipeline.yml` |
| Runtime secrets | `.env` on the owner's PC (never in git) |

## Security posture (enforced in the files above)

- Non-root `USER jhw` (uid 10001); `no-new-privileges:true`; `cap_drop: [ALL]`.
- No published ports at all - nothing on `0.0.0.0`.
- `mem_limit: 1g`, `cpus: 1.0`; `json-file` logs capped at 3 x 10 MB.
- `HEALTHCHECK` on `/api/health` in the image *and* in compose.
- Secrets only in `/opt/jobhuntwow/.env` (chmod 600). Never `COPY`d into
  a layer, never printed. `.env` is gitignored.
- Not enabled (deliberately, and honestly): read-only root filesystem. It was not verified against
  this backend's write paths, and an unverified control is worse than a documented gap.

## Diagnostics (read-only SSH only - never fix anything by hand)

```bash
docker compose -p jobhuntwow -f /opt/jobhuntwow/docker-compose.web.yml ps
docker logs --tail 100 jhw-web
docker inspect jhw-web -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}'   # must be ONE
```

To change anything you found: edit the committed file and run `python ship.py`.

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

Three things deploy to and REBOOT the staging twin: the staging job of `pipeline.yml`, the check of
Electronic on the owner's PC (before the yes), and herkos.net's staging gate (since 24 Dec 2026). Both take ONE lock
on the twin, `teamlock.TWIN_LOCK` = `/opt/jobhuntwow/.staging.lock`:

- `ship.py` takes it for the check of Electronic only (with `--direct`: before the push) and releases it in a `finally`.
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
  it never gets his Telegram, his candidate.md, his templates or his ATS password. His home address
  (Tailscale) and letters by email only for a full member he named (`backend/app/members.py`). Each user's noVNC shows only their own slot (VPC ports 9091 / 9092).
- **Check it:** `journalctl -u jhw-ap-pool` on the twin; the gate's `ap_pool_ready` check.
  Tests: `tests/test_pool.py`.
