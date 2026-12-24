# CI/CD: everything that changed on herkos.net, and how to move it to jobhw.org

Written 24 December 2026. Source: the code of both repositories, the ship logs, and GitHub's own run times. Where
something is a proposal and not a fact, it says so.

This file replaces section 5 of `PLATFORM_PIPELINE_AND_JOBHW_MIGRATION.md` (8 December), which describes an older road.
The staging gate itself (checks, panel, governance) stays documented in `CICD.md`.

| Part | What is in it | Read it when |
|---|---|---|
| 1 | The result in one page | first |
| 2 | What was wrong | you want to know why |
| 3 | The new road, stage by stage | you build or debug it |
| 4 | Every optimisation, numbered: faster, more accurate, safer | you decide what to take over |
| 5 | What broke while we built it | before you repeat it |
| 6 | jobhw.org today, measured | before you start |
| 7 | What must NOT be copied one to one | before you start |
| 8 | The migration, step by step, with code | you do the work |
| 9 | Acceptance list, way back, open decisions | at the end |

---

## 1. The result in one page

One command, `python ship.py`, for every developer. The PC deploys nothing. GitHub does.

```mermaid
flowchart LR
  A[python ship.py] --> B[branch + pull request]
  B --> C[gate + CodeQL]
  C --> D[merge to main]
  D --> E[gate again]
  D --> F[build once + sign]
  E --> G[scan + check signature]
  F --> G
  G --> H[test platform<br/>deploy, check, REBOOT, check]
  H --> I["the owner's yes<br/>given by ship.py"]
  I --> J[production<br/>same bytes, checked]
  J -->|ok| K[aftercare]
  J -->|not ok| L[goes back by itself]
```

| herkos.net | Before (23 Dec, 16:36) | After (24 Dec, 11:18, commit a2f62ae) |
|---|---|---|
| Ways to production | 2 (the PC and GitHub, same commit, same servers) | 1, plus an emergency road |
| Where the internet-facing image is compiled | on the production server | on GitHub, once |
| Times the same commit is built and tested on the twin | 2 | 1 |
| From the command to live | 14 minutes on the PC, then GitHub built and tested the same commit again | 16 minutes, 12 of them after the merge, and then nothing is repeated |
| Everything done, reports included | 30 minutes, PC busy | 39 minutes, PC free after 10 (it gives the yes) |
| A bad release | a person runs a rollback | goes back by itself (proven in tests, not yet needed on the live server) |
| Who can ship | only the PC that holds the server key | any developer, without a key |
| Security fixes | swapped live, checked with a health URL | tried on restored data first, page by page |

So the clock on the wall did not get faster. What got better: one pass instead of two, the tested bytes are the
running bytes, and nobody has to sit beside it.

Stage times of that run: gate and build 2 min, scan under 1, twin with reboot 4, yes at once, production 6, aftercare 23.

---

## 2. What was wrong

1. **Two roads for one commit.** The PC built the image on production and deployed it. The push started `pipeline.yml`,
   which built, scanned and tested the same commit again. Two builds are two different sets of bytes.
2. **A question blocked the queue.** The production job waited for approval while it held the concurrency group of the
   server. Run 85 waited more than a day; run 86 was cancelled and 87 never started.
3. **An old yes was dangerous.** Pressing "approve" on run 85 a day later would have put yesterday's version over today's.
4. **A broken gate meant "continue".** `ship.py` printed "the staging gate could not run, continuing to production".
5. **The required check checked nobody.** A direct push has no check runs yet, so GitHub can only bypass the rule. A
   second developer would have been refused at the end of his ship.
6. **The server key was readable from every branch.** A repository secret can be printed by any workflow file on any
   branch a collaborator pushes.
7. **Files that never travelled.** On the image road the compose files stayed behind. A changed compose file never
   reached the server, and nobody was told.
8. **The security repair broke the CRM for a day.** A patched library went live because `/api/health` said OK. Every page
   that used it was an error.
9. **The disk filled up.** Every image has its commit as tag, and `docker image prune` keeps tagged images. At 0 GB free
   two databases stopped.
10. **Green while something was dead.** The final line said "everything is live" because it was decided before the last
    steps ran.

---

## 3. The new road, stage by stage

File names are in the herkos.net repository (`feranicus/electronic`).

### 3.1 The developer's side: `ship.py` and `shipflow.py`

`ship.do_road()` does, in this order:

1. **Owner only:** `shipflow.governance()` compares the repository's rules with the code and repairs differences (3.8).
   It also prints who has access to the repository, on every ship.
2. **Owner only:** the architecture documents are made again from the code, so the commit carries them.
3. `collaboration_guards()`: is the tree behind GitHub, and which files are about to be committed.
4. `shipflow.run()`:
   * makes the branch `ship/<user>-<time>-<words>`, commits, pushes, opens a pull request
   * waits for `quality-and-secrets`. States: pass, fail, pending, missing, unknown. Only **pass** is a pass
   * `other_checks()` waits for every other check (CodeQL, security) and stops on a red one
   * `merge_pr()` squash-merges and deletes the branch
5. `shipflow.follow()` prints each stage of the pipeline as it happens, says yes for the owner, and ends with LIVE or
   with the name of the step that failed and what production runs now.

Important properties:

* **It continues where it stopped.** Standing on a `ship/` branch means "resume": same branch, same pull request.
  Closing the window stops nothing on GitHub; only the yes then waits for you, on GitHub's page or the next `ship.py`.
* **Nothing to commit is fine.** It then follows the newest commit on main.
* **GitHub names the merge commit**, not the PC. Another developer may have merged a second later.
* **A failed or missing run is started again once** (`workflow_dispatch`), never in a loop.
* **The owner's own change needs no second person** (`may_waive_review()`), but the merge never goes over "changes
  requested", over an open question by a person, or over somebody else's pull request.
* **Four results:** 0 live, 1 failed, 2 unknown, 3 live but something after it failed (`LIVE_NOT_CLEAN`). With 0 and 3 the
  PC does its own part after the release.

### 3.2 Cancel older runs that only wait (`supersede`)

First job. It cancels older runs in the states waiting, queued, pending, requested. It never touches one that is
deploying. There is no workflow-wide `concurrency`, because GitHub's own version cannot make that difference.

### 3.3 Gate and build, side by side

* `gate` waits for `quality-and-secrets` on the merge commit. That job is `ci.yml`: gitleaks, then a pinned toolchain
  image (`Dockerfile.ci`), then `python ship.py --test` with `--network none`, no secrets, the checkout read-only.
  It is the operator's own test phase, not a copy in YAML.
* `build` starts at the same moment. Nothing built can reach a server before the gate is green, because `staging` needs
  both. This saves the shorter of the two, 2 minutes here.
* Images are tagged with 12 characters of the commit, cached with `type=gha`, one cache scope per image, and signed
  (`attest-build-provenance`).

### 3.4 Scan the artifact and read the signature

* Trivy, pinned to a version **and** a checksum written in the repository (not downloaded next to the binary).
* A CRITICAL with a fix stops the release. A HIGH is printed.
* `gh attestation verify --signer-workflow .../pipeline.yml`: an image that this workflow did not build stops here. Before,
  the signature was made and nobody read it.

### 3.5 Test platform with reboot

`stagegate.py` pulls the scanned image to the twin, checks it, **reboots the twin** and checks everything again. The reboot
is the test production can never run. On 7 August a config that was valid on disk took every domain down at the next
restart.

### 3.6 The owner's yes is a job of its own

```yaml
approve:
  environment: production      # the required reviewer
  # no concurrency here
```

A question holds nothing. `follow()` answers it for the owner after the twin said GO, because whoever types
`python ship.py` has asked for exactly this commit. For another developer it waits and shows the link.

### 3.7 Production: `deploy/pipeline/promote.py`

Under the deploy lock on the server:

1. `newest()`: is this commit the head of main? If not, or if it cannot be read: nothing starts.
2. Keep the running images as `colt-rollback/<name>:previous` and the compose files in `.previous/`. If that fails:
   nothing starts, because there would be no way back.
3. Pull and start the scanned images. `--no-build`, so a missing image fails instead of being compiled.
4. Check the live site and the code inside the container.
5. On any failure: the kept images start again, are checked, and the job is red with both facts.

Before it, `ship.py --predeploy` makes room on the disk, checks the databases, the model chain and DNS. Production is
refused when the disk is almost full.

### 3.8 The repository's rules are code: `shipflow.governance()`

| Rule | Value |
|---|---|
| main | only by pull request, `quality-and-secrets` required, no force push, no deletion |
| from the second person on | one review, code owners for critical paths, all questions answered |
| `strict` (branch must be up to date) | off. With three people it means rebasing in circles; main is gated again after the merge |
| admins | not bound, so the emergency road works when GitHub is the problem |
| environment `production` | waits for the owner, only from main |
| environment `droplets` | holds the server key, only from main |

`isolate_keys()` deletes the repository copy of the key, but only after a run that worked with the environment's copy, and
only when no job still reads the old one.

### 3.9 Aftercare: `ship.py --aftercare`

Runs after production is verified, on GitHub: proxy guard, database backup with a restore test, log archive, Tasks and
CRM, patch state of both servers, model chain, the safe-point tag, release notes by four models, the CVE scan, the
security repair, Grafana, the storage report.

Two kinds of bad news (24 Dec):

* `VERIFY_FAILURES`: something is down or a backup failed. The job is red.
* `TO_REPAIR`: a dashboard is broken, nothing is down. The job is green, the mail names it, and `follow()` prints it on
  the PC through a GitHub annotation.

### 3.10 Public logs

The repository is public, so its Actions logs are too. `shiplog.tee(quiet=True)` prints only verdict lines, with
addresses masked. The full log goes to the owner by mail and Telegram.

### 3.11 The emergency road: `python ship.py --direct`

Tests on the PC, twin, production, like before. The commit is marked `[direct]`, and `pipeline.yml` skips it, so nothing is
deployed twice.

### 3.12 Security repair that is tested like a release: `critfix`

Every ship, and every morning on GitHub (`cve-daily.yml`, `ship.py --remediate`):

1. Scan every running container.
2. Make a better image: newer tag, patched packages, or a Go program built again with a fixed Go (`go-rebuild.yml`, built
   on GitHub because the server has 4 GB of memory).
3. **Rehearse** (`rehearse()`): a closed Docker network without a way out, the project's database restored from a fresh dump,
   the image of today and the new one started there, page by page compared.
4. Swap only when the new one is not worse. Look at the live pages. If a page breaks: back, and the image is banned.
5. One live failure that the rehearsal did not see stops the whole run.

First real run on 24 Dec: loki, prometheus, node-exporter and caddy went from 31 HIGH to 0. All pages answered before and
after.

### 3.13 Storage: `deploy/estate/storage.py`

Every ship and every night at 02:20, on both servers: used images stay, one previous version stays, rollback tags stay,
older versions go. Build cache is limited to 5 GB. Volumes and folders that may hold data are only reported. An HTML report
with history is sent.

---

## 4. Every optimisation, numbered

"jobhw" says what jobhw.org has today: **yes**, **part**, **no**.

### Faster

| # | What | Why it helps | jobhw |
|---|---|---|---|
| F1 | One road instead of two | the same commit is no longer built and rebooted twice | no |
| F2 | Gate and build side by side | saves the shorter of the two, 1 to 2 min | no, `build` needs `gate` |
| F3 | Build on GitHub, pull on the server | no compiler on a 4 GB server that serves customers | part: only on GitHub's road |
| F4 | One cache scope per image | a text change builds in about a minute | yes |
| F5 | Older waiting runs are cancelled | nothing queues behind an old question | no |
| F6 | The yes is given by the command | no hunting for a button | no |
| F7 | Rarely changing programs built only when their key changes | Go rebuilds, CRM image | no: Ever Jobs is built on both servers |
| F8 | The PC is free after the yes | production and aftercare run without it | no |

### More accurate

| # | What | Why it helps | jobhw |
|---|---|---|---|
| A1 | One artifact, by commit | twin and production run the same bytes | part |
| A2 | Unknown, missing and skipped are not a pass | a check that did not run says nothing | yes |
| A3 | A gate that cannot run stops the release | before: "continuing" | no: a crash becomes `SKIP` and goes on |
| A4 | `newest()` | an old yes cannot replace a new version | no |
| A5 | All checks count, not only the required one | CodeQL had 5 high findings behind a green gate | no CodeQL |
| A6 | Compose files travel with the image | the server runs what the repository says | yes |
| A7 | The page is opened, not only the health URL | the CRM was broken behind a healthy container | part |
| A8 | The final verdict is decided after the last step | no "everything is live" over a failure | yes |
| A9 | Red and "to repair" are different | a warning that comes every day is not read | no |
| A10 | Rules, documents and diagrams are made from the code | they cannot become old | no |

### Safer

| # | What | Why it helps | jobhw |
|---|---|---|---|
| S1 | Goes back by itself | nobody has to be awake | no |
| S2 | No way back means no start | the old version is kept before the new one moves | no |
| S3 | Data is backed up and the backup is opened | a copy nobody opened is not a backup | **no backup found in the code** |
| S4 | Server key only in an environment that main may use | a branch cannot read it | no |
| S5 | Every foreign action pinned to a commit | a tag can be moved by its owner | no, `@v4` everywhere |
| S6 | Scanner pinned by checksum in the repository | the scanner is a dependency too | part: checksum comes from the same download |
| S7 | Signature is verified, not only made | only our workflow's images start | no, and an unsigned image goes on |
| S8 | Branch protection as code | nobody can forget it | no protection on main |
| S9 | Code owners for deploy, keys, workflows | the critical 5% needs the owner | no |
| S10 | Public log shows the verdict only | our logs named the inside of our servers | no |
| S11 | Security fixes are rehearsed on restored data | the CRM day | covered by herkos.net, see 7.6 |
| S12 | Disk check before a build or pull | a full disk stops databases | part: 3 GB stop |

---

## 5. What broke while we built it

Take these over as tests. Each one cost a run.

| What happened | Cause | Rule |
|---|---|---|
| First run stopped at the merge | the code looked for the word "review"; GitHub says "the base branch policy prohibits the merge". The test had an invented answer | put GitHub's real words into the test |
| 5 high CodeQL findings and the ship said nothing | it only knew the required check | wait for all checks |
| "no usable key on this PC" | the key made for GitHub, `colt_ci`, was missing in the list of places | look for the right key first; the owner's key has a passphrase |
| Aftercare red, production fine | one dashboard query made a series per address that scanners typed, more than 500 | never use what a visitor types as a label |
| 15 minutes of silence before the twin | most likely the queue place of a run that was cancelled 8 seconds before. It did not come back in the next run | say when a job waits longer than 2 minutes |
| The PC skipped its own part after a red aftercare | "failed" and "live, but" were one result | result 3, `LIVE_NOT_CLEAN` |
| `i_key.py` in the list of files | the output of `git status` was stripped, the first name lost a letter | split on spaces, do not cut at a position |
| Size test red on Windows, green on GitHub | Windows adds one byte per line on checkout | count bytes as committed |
| `python deploy.py --ghcr` started an old bot | the compose file did not travel | A6 |
| Two orchestrators | new root scripts | a test holds the list of root scripts |

---

## 6. jobhw.org today, measured on 24 December 2026

| Fact | Value | Where from |
|---|---|---|
| Repository | `feranicus/jobhuntwow.com`, public | GitHub API |
| Protection on main | none, no rulesets | GitHub API |
| Environments | `production` (owner's yes, any branch), `staging` (no rule) | GitHub API |
| Roads to production | 3: PC (`ship.py`), `pipeline.yml`, `web-deploy.yml` (by hand) | the code |
| Site image | built on production by the PC; built on GitHub by the pipeline | `deploy_direct.py`, `pipeline.yml` |
| Ever Jobs | compiled on the twin **and** on production, on both roads | `everjobs_lines()` |
| Twin gate | 29 checks, twice with a reboot between, 61 results | log of 24 Dec |
| GitHub: push to twin GO | 9.5 minutes (run 84) | GitHub API |
| Production job on GitHub | 47 seconds (run 81), after 90 minutes waiting for a yes | GitHub API |
| Last 20 pipeline runs | 10 good, 9 failed, 1 waiting | GitHub API |

### Two examples from the last two days

**The same commit, two verdicts.** 274fbe3, 23 Dec. On the PC the twin said NO-GO at 18:31 because one line was missing in
the event log. GitHub tested the same commit on the same twin minutes later and said GO at 18:34. Run 84 has been
waiting for a yes since then. Two roads give two truths.

**A program that is not ours stopped the release.** 24 Dec, 07:50. The twin said GO, 61 of 61. Production then compiled Ever
Jobs, that build used up the 30 minutes of the whole session, and the release failed after 36 minutes. The site
was not touched, but the fix did not go live either. A limit of 15 minutes for that build is prepared in the working
tree. It makes the damage smaller; step 3 below removes the cause.

> **Before anything else: decide run 84.** It is the head of main and it passed every check. A yes makes it live. But its
> production job also compiles Ever Jobs on the server with the old 30-minute limit, so it can fail the same way. Do not
> leave it waiting: it holds the queue of the server.

---

## 7. What must NOT be copied one to one

jobhw.org is not a second herkos.net. These seven points need their own answer.

### 7.1 The twin is alive

There is one twin for both projects. For herkos.net it is only a test machine. For jobhw.org it also runs the autopilot
around the clock: worker, browsers, two slots. Every reboot, by either project, interrupts an application. So:

* keep the twin lock (`/opt/jobhuntwow/.staging.lock` on the twin, stale after 90 minutes, wait up to 60)
* **herkos.net does not take that lock today.** Its `stagegate.py` reboots the same twin. This is an open hole in the
  herkos.net repository and part of step 1
* let the worker finish: ask it to pause and wait for the current application, with a limit, before the reboot (proposal)

### 7.2 The PC owns things GitHub must not have

| Thing | Where it lives | On the new road |
|---|---|---|
| Profile, baseline resume, ATS accounts | the owner's PC, not for a public runner | stays on the PC, sent straight to the twin or the site |
| Learned answers (`learned_sync.sync`) | the site's database, merged into a file | runs on the PC before the commit, as today |
| `.env` of the site (`sync_secrets.collect`) | made on the PC from four files | see 7.3 |
| Tokens of the worker | `agent/.env` on the PC | stays on the PC |

A second developer has none of these. Every one of these steps must therefore be "owner only, and silently absent for
everybody else". Files with personal data should not be in a public repository at all; that is a decision for the owner
before a second developer gets access.

### 7.3 New environment variables would stop arriving

Today the PC writes the site's `.env` on each deploy. The pipeline uses `JHW_ENV_KEEP=1` and leaves the server's file alone.
Correct, but on the new road **nobody writes it any more**: a feature with a new variable goes live without it.

Answer: an owner-only step `sync_env()` before the yes. It compares names and hashes over one ssh session, prints only
names, writes changed values to a new file, moves it into place, and never touches `SESSION_SECRET` or the vault key.
A variable that the code reads and the server does not have is a red check in `--predeploy`.

### 7.4 The autopilot must pass before production, not after

This is a standing rule of the owner (11 Dec). With `--autopilot` the worker is deployed to the twin, checked, rebooted and
checked again. On the new road the right moment is between "twin GO" and "yes":

```text
GitHub: gate, build, scan, twin GO, waits for yes
PC:     takes the twin lock, autopilot stage(), GO -> says yes; NO-GO -> says no and stops
GitHub: production
```

So `follow()` gets one more argument, `before_yes`, a function that returns True or False (8, step 5). Later the worker's
images can be built on GitHub too, and only profile and tokens come from the PC (step 8, optional).

### 7.5 Data

The site writes several SQLite files in the `jobhuntwow_jhw_data` volume: users, tracker, autopilot queue, lessons, model
costs. I found no backup of them in either repository: `dbbackup` covers the herkos.net files, and patchwatch only the
volumes of `colt-stack`. **This is the first thing to fix, before the road changes.** The code in step 2 makes one before
every deploy, opens it and counts the rows. A daily copy to Spaces belongs into `dbbackup` as well.

Going back to an older image does not take a database change back. Only add columns, never rename or drop them in the same
release that stops using them.

### 7.6 One security repair for the whole server, not two

`critfix` runs from the herkos.net repository and already scans `jhw-web` and `ever-jobs`. Do not copy it. When both images come
from GitHub, add `jobhuntwow` to `PIPELINE_PROJECTS` there: then the fix is made in the Dockerfile and by the pins, and critfix
only reports. Grafana, storage and the CVE scan also stay in one place.

### 7.7 One server, three repositories

GitHub's `concurrency` sees one repository. The lock on the server (`/opt/colt-stack/.deploy.lock`) sees all of them and the
PCs. Keep `teamlock.py --acquire --wait 3000`. On herkos.net a held lock stops the job; on jobhw.org it waits, which is
better, because the other release ends by itself.

---

## 8. The migration, step by step

Each step is one release with the road that exists at that moment. Nothing depends on a later step, so you can stop after
any of them.

| Step | What | Gives | Risk |
|---|---|---|---|
| 1 | One lock for the twin in both repositories | no more reboot in the middle of a test | low |
| 2 | Backup of the data, `promote.py`, way back | S1, S2, S3, A4 | low |
| 3 | Ever Jobs built on GitHub | F7, ends the 24 Dec failure | medium |
| 4 | New `pipeline.yml` | F2, F5, S5, S6, S7 | medium |
| 5 | `ship.py` follows GitHub, the PC deploys nothing | F1, F6, F8, A3 | medium |
| 6 | Rules, key isolation, code owners, CodeQL | S4, S8, S9, A5 | low |
| 7 | Aftercare and quiet logs | A9, S10 | low |
| 8 | Autopilot images from GitHub (optional) | faster twin stage | high |

### Step 1. One lock for the twin

* herkos.net, `stagegate.run()`: take `teamlock.TWIN_LOCK` on the twin before the first command, wait up to 60 minutes,
  release in `finally`. Today `teamlock.py` there knows only one lock path and never waits. Take over `lock=`,
  `runner_for()`, `wait_acquire()` and `own_takeover` from the jobhw.org version, which is the better one.
* Test: both repositories name the same path; the lock is taken before the first command that changes the twin.

### Step 2. Keep, promote, go back

New file `deploy/pipeline/promote.py`. Not in the main folder.

```python
"""promote - put one scanned jhw-web on production, prove it, go back by itself when it does not work.

A BUILDING BLOCK: pipeline.yml runs `python ship.py --promote TAG` while it holds the deploy lock.
  1. refuse a commit that is not the head of main
  2. keep what runs now: images, compose files, and a backup of every SQLite file, opened and counted
  3. deploy_direct.py --ghcr TAG: the bytes that were scanned and that ran on the twin
  4. verify the public site and the code inside the container
  5. anything wrong: the kept images start again and are checked; the job fails and says both facts
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = "/opt/jobhuntwow"
KEEP = "jhw-rollback/jhw-web:previous"

# Runs on the droplet. The SQLite online backup API is safe while the site writes; a plain copy is not.
BACKUP = r'''
import glob, os, sqlite3, subprocess, sys, time
src = subprocess.run(["docker", "inspect", "-f", '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}', "jhw-web"],
                     capture_output=True, text=True).stdout.strip()
if not src:
    sys.exit("NO_DATA_VOLUME")
out = "/var/backups/jhw/" + time.strftime("%Y%m%d-%H%M%S")
os.makedirs(out, mode=0o700)
def count(p):
    c = sqlite3.connect("file:%s?mode=ro" % p, uri=True)
    names = [r[0] for r in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
    return c.execute("pragma integrity_check").fetchone()[0], len(names), sum(c.execute('select count(*) from "%s"' % n).fetchone()[0] for n in names)
n = 0
for p in sorted(glob.glob(src + "/**/*", recursive=True)):
    if not os.path.isfile(p) or p.endswith("_index.sqlite"):      # the job indexes are rebuilt every day and are large
        continue
    with open(p, "rb") as fh:
        if fh.read(16) != b"SQLite format 3\0":
            continue
    to = os.path.join(out, os.path.relpath(p, src).replace("/", "__"))
    a, b = sqlite3.connect("file:%s?mode=ro" % p, uri=True), sqlite3.connect(to)
    a.backup(b); b.close(); a.close()
    ok, tables, rows = count(to)
    print("backup %s: %s, %d tables, %d rows" % (os.path.basename(to), ok, tables, rows))
    if ok != "ok":
        sys.exit("BACKUP_BAD")
    n += 1
for old in sorted(os.listdir("/var/backups/jhw"))[:-7]:
    subprocess.run(["rm", "-rf", "/var/backups/jhw/" + old])
print("BACKUP_OK %d" % n if n else "BACKUP_NOTHING_FOUND")
'''

REMEMBER = "\n".join([
    "set -e", "cd " + APP, "mkdir -p .previous",
    "id=$(docker inspect -f '{{.Image}}' jhw-web 2>/dev/null || true)",
    "[ -n \"$id\" ] || { echo NOTHING_RUNS; exit 1; }",
    "docker tag \"$id\" " + KEEP,
    "ej=$(docker inspect -f '{{.Image}}' ever-jobs 2>/dev/null || true); [ -z \"$ej\" ] || docker tag \"$ej\" ever-jobs:previous",
    "for f in docker-compose.web.yml docker-compose.everjobs.yml; do [ ! -f $f ] || cp -p $f .previous/$f; done",
    "python3 - <<'PY'", BACKUP.strip(), "PY",
    "echo KEPT_OK"])

BACK = "\n".join([
    "set -e", "cd " + APP,
    "docker tag %s jhw-web:local" % KEEP,
    "docker compose -p jobhuntwow --project-directory %s -f .previous/docker-compose.web.yml "
    "up -d --no-build --pull never --force-recreate" % APP,
    "if docker image inspect ever-jobs:previous >/dev/null 2>&1 && [ -f .previous/docker-compose.everjobs.yml ]; then "
    "EVER_JOBS_SHA=previous docker compose -p jobhuntwow-everjobs --project-directory %s "
    "-f .previous/docker-compose.everjobs.yml up -d --no-build --pull never || echo '[!] ever-jobs did not go back'; fi" % APP,
    "for i in $(seq 1 24); do docker exec jhw-web curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1 && { echo BACK_OK; exit 0; }; sleep 5; done",
    "echo 'jhw-web does not answer'; exit 1"])


def newest(run=subprocess.run):
    """-> (True | False, words). Unknown is not a yes."""
    def out(*a):
        r = run(["git"] + list(a), cwd=ROOT, capture_output=True, text=True, timeout=60)
        return (r.stdout or "").split()[0] if r.returncode == 0 and (r.stdout or "").strip() else ""
    here, main = out("rev-parse", "HEAD"), out("ls-remote", "origin", "refs/heads/main")
    if not here or not main:
        return False, "it could not be read which commit is the newest"
    return here == main, "this is commit %s, main is at %s" % (here[:7], main[:7])


def go(tag, verify, ssh, going_back=False, run=subprocess.run):
    """-> 0 live, 1 went back, 2 not started, 3 broken and the way back failed too. The caller holds the deploy lock."""
    if not going_back:
        ok, words = newest(run)
        if not ok:
            print("  [X] NOT DEPLOYED: %s. A newer version exists; approve that one." % words)
            return 2
    kept = ssh(REMEMBER, 900)
    if "KEPT_OK" not in kept or "BACKUP_OK" not in kept:
        print("  [X] NOT DEPLOYED: the running version or its data could not be kept, so there would be no way back.")
        return 2
    broken = "" if run([sys.executable, "deploy_direct.py", "--ghcr", tag], cwd=ROOT).returncode == 0 else "the deploy"
    if not broken and not verify():
        broken = "the check of the live site"
    if not broken:
        print("  LIVE: %s" % tag)
        return 0
    print("  [X] %s failed - going back to the version that ran before" % broken)
    back = "BACK_OK" in ssh(BACK, 600)
    print("  %s" % ("the previous version runs again and answers" if back else
                    "[X] THE WAY BACK FAILED TOO. On the owner's PC: python ship.py --rollback"))
    return 1 if back else 3
```

In `ship.py`:

```python
ap.add_argument("--promote", metavar="TAG", help="(pipeline) deploy this scanned image, go back if it fails")
ap.add_argument("--going-back", action="store_true", help="(pipeline) TAG is an older version on purpose")

def do_promote(tag, going_back=False):
    sys.path.insert(0, os.path.join(HERE, "deploy", "pipeline"))
    import promote, deploy_direct as dd
    def ssh(script, timeout):
        r = subprocess.run(dd.SSH + [dd.TGT, "bash -s"], input=script.encode(), capture_output=True, timeout=timeout)
        out = (r.stdout + r.stderr).decode("utf-8", "replace")
        print(out)
        return out if r.returncode == 0 else ""      # half an answer is no answer
    # An older image never equals this checkout, so going back is judged by the public site alone.
    return promote.go(tag, _public_ok if going_back else do_verify, ssh, going_back)
```

Checked for this document: the five outcomes, both shell scripts with `bash -n`, and the backup against a real SQLite file
in WAL mode. **Not** checked: a run on the server.

### Step 3. Ever Jobs is built once, on GitHub

It is a foreign program at a pinned commit plus our pins. Its key is made of both, so most releases build nothing.
The build steps are in the workflow of step 4; add them (the five steps from
"Is this Ever Jobs already built?") and the second scan line to today's `pipeline.yml` first.

In `deploy_direct.everjobs_lines()`: when `EVER_JOBS_TAG` is set, replace the source download, pins and build with:

```python
"IMG=%s/ever-jobs:%s" % (image_owner, os.environ["EVER_JOBS_TAG"]),
"docker pull $IMG && docker tag $IMG ever-jobs:%s "
"&& EVER_JOBS_SHA=%s docker compose -p jobhuntwow-everjobs -f docker-compose.everjobs.yml up -d --no-build "
"|| echo '  [!] EVER_JOBS_DEPLOY_FAILED: Job Scout keeps its daily index'" % (sha[:12], sha[:12]),
```

* It moves **after** the GHCR login and after the site is up. A side program never comes before the site.
* The minted key (`everjobs.env`) and the "drop an old critfix patch" lines stay.
* The staging gate gets `EVER_JOBS_TAG` too, otherwise the twin still compiles.
* Once both servers pull: the source folder and its build cache can go (storage report shows them).

### Step 4. The pipeline

Two jobs keep their steps of today (`gate`, `staging`); they are marked. Passed `actionlint` for this document.

```yaml
name: pipeline
# cancel older -> gate + build side by side -> scan -> twin with reboot -> the owner's yes -> production -> aftercare
on:
  push:
    branches: [main]
  workflow_dispatch:
    inputs:
      tag:
        description: "Go back to this image tag (12 characters of a commit). Blank = deploy main."
        required: false
        default: ""

permissions:
  contents: read
# No workflow-wide concurrency on purpose: `supersede` decides, and it never cancels a run that is deploying.

env:
  IMAGE_OWNER: ghcr.io/${{ github.repository }}
  DROPLET_HOST: ${{ vars.DROPLET_HOST || '64.225.108.200' }}
  STAGING_HOST: ${{ vars.STAGING_HOST || '165.245.244.174' }}

jobs:
  supersede:
    name: cancel older runs that only wait
    if: ${{ !contains(github.event.head_commit.message || '', '[direct]') }}
    runs-on: ubuntu-latest
    timeout-minutes: 5
    permissions: { actions: write }
    steps:
      - uses: actions/github-script@f28e40c7f34bde8b3046d885e986cb6290c5673b # v7
        with:
          script: |
            for (const status of ['waiting', 'queued', 'pending', 'requested']) {
              const { data } = await github.rest.actions.listWorkflowRuns({
                ...context.repo, workflow_id: 'pipeline.yml', status, per_page: 50 });
              for (const run of data.workflow_runs) {
                if (run.run_number >= context.runNumber) continue;
                try { await github.rest.actions.cancelWorkflowRun({ ...context.repo, run_id: run.id }); }
                catch (e) { core.warning(`run ${run.run_number}: ${e.message}`); }
              }
            }

  gate:
    name: gate (quality-and-secrets must be green)
    if: ${{ !contains(github.event.head_commit.message || '', '[direct]') }}
    # ... the step of today, unchanged
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - run: echo "keep the existing step"

  build:
    name: build + sign the artifacts
    # Beside the gate, not after it. Nothing leaves this job for a server until both are green (staging.needs).
    if: ${{ !github.event.inputs.tag && !contains(github.event.head_commit.message || '', '[direct]') }}
    runs-on: ubuntu-latest
    timeout-minutes: 60
    permissions: { contents: read, packages: write, id-token: write, attestations: write }
    outputs:
      tag: ${{ steps.meta.outputs.tag }}
      everjobs: ${{ steps.ej.outputs.key }}
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
      - uses: docker/setup-buildx-action@8d2750c68a42422c14e847fe6c8ac0403b4cbd6f # v3
      - uses: docker/login-action@c94ce9fb468520275223c153574b00df6fe4bcc9 # v3
        with: { registry: ghcr.io, username: "${{ github.actor }}", password: "${{ secrets.GITHUB_TOKEN }}" }
      - id: meta
        run: echo "tag=${GITHUB_SHA::12}" >> "$GITHUB_OUTPUT"
      - name: Build jhw-web
        id: web
        uses: docker/build-push-action@10e90e3645eae34f1e60eeb005ba3a3d33f178e8 # v6
        with:
          context: .
          file: Dockerfile.web
          push: true
          tags: ${{ env.IMAGE_OWNER }}/jhw-web:${{ steps.meta.outputs.tag }}
          cache-from: type=gha,scope=web
          cache-to: type=gha,scope=web,mode=max
          provenance: true
          sbom: true
      - uses: actions/attest-build-provenance@ef244123eb79f2f7a7e75d99086184180e6d0018 # v1
        with: { subject-name: "${{ env.IMAGE_OWNER }}/jhw-web", subject-digest: "${{ steps.web.outputs.digest }}", push-to-registry: true }

      # Ever Jobs is somebody else's program at a pinned commit plus our pins. Its image changes only when one of the
      # two does, so the key is made from them and a release that touches neither builds nothing.
      - name: Is this Ever Jobs already built?
        id: ej
        run: |
          set -euo pipefail
          SHA=$(sed -n 's/^EVER_JOBS_SHA = "\([0-9a-f]\{40\}\)".*/\1/p' deploy_direct.py)
          [ -n "$SHA" ] || { echo "::error::EVER_JOBS_SHA was not found in deploy_direct.py"; exit 1; }
          KEY="${SHA::12}-$(sha256sum deploy/everjobs_pins.py | cut -c1-8)"
          { echo "sha=$SHA"; echo "key=$KEY"; } >> "$GITHUB_OUTPUT"
          if docker manifest inspect "$IMAGE_OWNER/ever-jobs:$KEY" >/dev/null 2>&1; then echo "build=0"; else echo "build=1"; fi >> "$GITHUB_OUTPUT"
      - name: Fetch the pinned source and apply our pins
        if: steps.ej.outputs.build == '1'
        run: |
          set -euo pipefail
          mkdir ever-jobs-src
          curl -fsSL "https://codeload.github.com/ever-co/jobs/tar.gz/${{ steps.ej.outputs.sha }}" | tar xz -C ever-jobs-src --strip-components=1
          python3 deploy/everjobs_pins.py ever-jobs-src
      - name: Build ever-jobs
        id: ejimg
        if: steps.ej.outputs.build == '1'
        uses: docker/build-push-action@10e90e3645eae34f1e60eeb005ba3a3d33f178e8 # v6
        with:
          context: ever-jobs-src
          push: true
          tags: ${{ env.IMAGE_OWNER }}/ever-jobs:${{ steps.ej.outputs.key }}
          cache-from: type=gha,scope=everjobs
          cache-to: type=gha,scope=everjobs,mode=max
          provenance: true
          sbom: true
      - uses: actions/attest-build-provenance@ef244123eb79f2f7a7e75d99086184180e6d0018 # v1
        if: steps.ej.outputs.build == '1'
        with: { subject-name: "${{ env.IMAGE_OWNER }}/ever-jobs", subject-digest: "${{ steps.ejimg.outputs.digest }}", push-to-registry: true }

  scan:
    name: scan the artifacts (CRITICAL stops the promotion)
    needs: [build]
    runs-on: ubuntu-latest
    timeout-minutes: 30
    permissions: { contents: read, packages: read, attestations: read }
    strategy:
      fail-fast: false
      matrix:
        include:
          - image: jhw-web:${{ needs.build.outputs.tag }}
          - image: ever-jobs:${{ needs.build.outputs.everjobs }}
    steps:
      - uses: docker/login-action@c94ce9fb468520275223c153574b00df6fe4bcc9 # v3
        with: { registry: ghcr.io, username: "${{ github.actor }}", password: "${{ secrets.GITHUB_TOKEN }}" }
      - name: Trivy (pinned, checksum-verified)
        env:
          IMG: ${{ env.IMAGE_OWNER }}/${{ matrix.image }}
        run: |
          set -euo pipefail
          # version, checksum, URL: the same values as TRIVY in the herkos repository, deploy/critfix/agent.py
          V=0.77.0
          S=c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6
          curl -sfL -o trivy.tgz "https://github.com/aquasecurity/trivy/releases/download/v${V}/trivy_${V}_Linux-64bit.tar.gz"
          echo "$S  trivy.tgz" | sha256sum -c -
          tar xzf trivy.tgz trivy && sudo install -m0755 trivy /usr/local/bin/trivy
          trivy image --scanners vuln --severity HIGH     --ignore-unfixed --exit-code 0 --skip-version-check --timeout 10m "$IMG" | tail -40
          trivy image --scanners vuln --severity CRITICAL --ignore-unfixed --exit-code 1 --skip-version-check --timeout 10m "$IMG"
      - name: Was it built by this workflow, from this repository?
        env:
          GH_TOKEN: ${{ github.token }}
        run: |
          gh attestation verify "oci://$IMAGE_OWNER/${{ matrix.image }}" \
            --repo "$GITHUB_REPOSITORY" --signer-workflow "$GITHUB_REPOSITORY/.github/workflows/pipeline.yml"

  staging:
    name: test platform + reboot
    needs: [gate, build, scan]
    runs-on: ubuntu-latest
    timeout-minutes: 110
    environment: droplets
    concurrency: { group: jhw-droplet, cancel-in-progress: false }
    permissions: { contents: read, packages: read }
    # steps as today: ssh-key, twin lock --wait 3600, gate.py, release always(), full log
    steps:
      - run: echo "keep the existing steps"

  approve:
    name: the owner's yes
    needs: [gate, staging]
    if: ${{ always() && !cancelled() && needs.gate.result == 'success' && (needs.staging.result == 'success' || github.event.inputs.tag && needs.staging.result == 'skipped') }}
    runs-on: ubuntu-latest
    timeout-minutes: 5
    environment: production          # the required reviewer. NO concurrency here: a question must never hold the queue
    steps:
      - run: echo "approved"

  production:
    name: production
    needs: [build, scan, approve]
    if: ${{ always() && !cancelled() && needs.approve.result == 'success' }}
    runs-on: ubuntu-latest
    timeout-minutes: 75
    environment: droplets
    concurrency: { group: jhw-droplet, cancel-in-progress: false }
    permissions: { contents: read, packages: read }
    env:
      SSH_KEY: /home/runner/.ssh/deploy_key
      DROPLET_USER: ${{ secrets.DROPLET_USER || 'root' }}
      GHCR_TOKEN: ${{ secrets.GITHUB_TOKEN }}
      GHCR_USER: ${{ github.actor }}
      EVER_JOBS_TAG: ${{ needs.build.outputs.everjobs }}
      JHW_ENV_KEEP: "1"
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with: { fetch-depth: 0 }
      - uses: actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065 # v5
        with: { python-version: '3.12' }
      - uses: ./.github/actions/ssh-key
        with: { key: "${{ secrets.DROPLET_SSH_KEY }}" }
      - name: Take the deploy lock (shared with herkos.net and s4biz.io)
        run: python3 teamlock.py --acquire --wait 3000
      - name: Deploy, check, go back if it fails
        env:
          BACK_TO: ${{ github.event.inputs.tag }}
          NEW: ${{ needs.build.outputs.tag }}
        run: |
          if [ -n "$BACK_TO" ]; then python ship.py --promote "$BACK_TO" --going-back
          else python ship.py --promote "$NEW"; fi
      - name: Release the deploy lock
        if: always()
        run: python3 teamlock.py --release

  aftercare:
    name: aftercare (backup, safe point, notes)
    needs: [production]
    if: ${{ always() && !cancelled() && needs.production.result == 'success' && !github.event.inputs.tag }}
    runs-on: ubuntu-latest
    timeout-minutes: 30
    environment: droplets
    permissions: { contents: write }
    env:
      SSH_KEY: /home/runner/.ssh/deploy_key
      DROPLET_USER: ${{ secrets.DROPLET_USER || 'root' }}
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with: { fetch-depth: 0 }
      - uses: actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065 # v5
        with: { python-version: '3.12' }
      - uses: ./.github/actions/ssh-key
        with: { key: "${{ secrets.DROPLET_SSH_KEY }}" }
      - run: python ship.py --aftercare
```

Notes:

* The two tries for the signature (Sigstore was down on 11 Dec) stay, but the second one must be allowed to fail the job.
  An unsigned image cannot pass the scan job any more. When Sigstore is down for long, there is `--direct`.
* `web-deploy.yml` is deleted. It is a third road, and it writes the shared Caddyfile with `sed -i`.
* The `droplets` environment must exist **with the key in it** before this file is merged. Step 6 creates it, or do that part
  first by hand: Settings, Environments, New environment, "Selected branches: main".
* Images are public or private in GHCR. With private, `packages: read` and the token are needed on both jobs, as above.

These tests describe the old shape and must be rewritten in the same release, with the reason beside them:
`test_pipeline_architecture.py` ("build waits for the gate", "production takes the environment production", "always() not in
production"), `test_twin_lock.py` (steps of `ship.py`), `test_gate_integrity.py` parts 11 and 12 (order of `ship.main()`).

### Step 5. The PC follows

Copy `shipflow.py` to `deploy/pipeline/shipflow.py` (no new file in the main folder). Differences:

| In the file | herkos.net | jobhw.org |
|---|---|---|
| `REPO` | `feranicus/electronic` | `feranicus/jobhuntwow.com` |
| `HERE` | the main folder | two folders up |
| `governance()` | also moves the billing token | remove that part |
| `follow()` | says yes when it waits | asks `before_yes()` first |

```python
def follow(sha, before_yes=None, sleep=time.sleep, now=time.time):
    ...
        if run["status"] == "waiting" and not asked:
            asked = True
            if before_yes and not before_yes():
                print("  production: NOT approved, the check on this PC said no. Production was not touched.")
                _write("repos/%s/actions/runs/%s/cancel" % (REPO, run["id"]), "POST")
                return 1
            print("  production: %s" % ("approved" if approve(run["id"]) else "waits for the owner: %s" % run["html_url"]))
```

`ship.py` after the tests and the two "learned answers" steps:

```python
if not a.direct:
    sys.exit(do_road(a))

def do_road(a):
    sys.path.insert(0, os.path.join(HERE, "deploy", "pipeline"))
    import shipflow as flow
    owner = flow.is_admin()
    if owner:
        flow.governance()
    ok, info = flow.run(a.message or "ship")
    if not ok:
        say("[X] %s" % info.get("error")); return 2

    def before_yes():                         # owner's PC only: what GitHub must not hold
        sync_env()                            # names printed, values never
        if not a.autopilot:
            return True
        twin = _twin_lock_take(a)
        try:
            import autopilot_deploy
            return autopilot_deploy.stage(say, reboot_test=not a.no_reboot)
        finally:
            _twin_lock_release(twin)

    rc = flow.follow(info["merge_sha"], before_yes if owner else None)
    if rc in (0, flow.LIVE_NOT_CLEAN) and owner:
        flow.isolate_keys()
        import learned_sync
        learned_sync.push_baseline(say=say)
        if a.autopilot:
            import autopilot_deploy
            autopilot_deploy.worker_reached_production(say)
    return rc
```

Also in this step:

* `do_stage()`: a gate that crashes returns `NO-GO`, not `SKIP`. `SKIP` stays only for `--no-stage`.
* `--direct` is the code of today, with `[direct]` in the commit message.
* The tests on the PC become optional. GitHub runs them anyway, in the same toolchain.
* `ci_key.CANDIDATES` gets `~/.ssh/colt_ci` as the first entry (5).

### Step 6. Rules, key, owners

* From the herkos.net `ci_key.py`: `ENV = "droplets"`, `secret_names(env=)`, `push(env=)`, `jobs_without_environment()`, `why()`,
  `places()`. The two files differ in about 80 lines today; make them equal except for `REPO`.
* `.github/CODEOWNERS`: `/.github/`, `/deploy/`, `/ship.py`, `/deploy_direct.py`, `/autopilot_deploy.py`, `/teamlock.py`, `/ci_key.py`,
  `/sync_secrets.py`, `/estate.py`, `/Dockerfile.*`, `/.gitleaks.toml`, `/CLAUDE.md`, and the login and vault code in `backend/app/`.
* `codeql.yml` for python and javascript. Expect findings in the first run. Fix them before the check counts.
* `dependabot.yml` for `github-actions`, `pip`, `npm`, `docker`: pinned actions need somebody who raises them.
* GitHub Pages is on and builds with every push for nothing. Turn it off: Settings, Pages, Source: None.

The order protects you from locking yourself out:

1. environment and key exist, 2. a complete run works with them, 3. protection on main is switched on, 4. the repository copy
of the key is deleted.

### Step 7. Aftercare and quiet logs

`ship.py --aftercare` for jobhw.org is short, because the server-wide work stays in herkos.net:

1. the safe-point tag `last-known-good` and `good-<time>`
2. does every page of the site answer with content (list from `frontend/src/App.jsx`)
3. release notes and the log to the owner
4. ask critfix's report for `jhw-web` and `ever-jobs` and print the counts

Quiet logs: `release_log.py` is off on runners today (`CI` is set). Take `public_lines()` and `quiet=True` from the herkos.net
`shiplog.py`. The runner has no mail account, so the log is sent through the container on the server, as herkos.net does.

### Step 8. Autopilot images from GitHub (optional, later)

`jhw-agent`, `jhw-stagehand` and `jhw-bot` are compiled on the twin today, beside the running worker. `jhw-agent` alone is 3 GB.
Built on GitHub and pulled, a twin stage should need minutes less. Measure first. Before that, the public image must not
contain profile data: `agent/userdata` has to come from a mounted folder, never from `COPY`.

---

## 9. Acceptance, way back, open decisions

### It is done when each of these was seen, not assumed

| # | Test | Expected |
|---|---|---|
| 1 | `python ship.py` with a changed word on a page | pull request, green, live, the word is on the page |
| 2 | Run it again without a change | "nothing to ship", follows main |
| 3 | A commit that breaks `/api/health` | the twin says NO-GO, production untouched |
| 4 | Force the live check to fail once (test flag, quiet hour) | the old version runs again, job red, both facts said |
| 5 | Merge twice quickly | the older waiting run is cancelled |
| 6 | Say yes to an old run | "NOT DEPLOYED: a newer version exists" |
| 7 | herkos.net and jobhw.org shipped at the same time | one waits for the other, twin and production |
| 8 | `docker history` on production | no compiler ran there; both images come from GHCR |
| 9 | Restore the newest backup into an empty folder | same tables, same rows |
| 10 | A workflow on a branch that prints the length of the key | 0 |
| 11 | `--autopilot` with a broken worker | the PC says no, production untouched |
| 12 | A new variable in `.env` | arrives before the container starts |

Expected time, estimated from today's numbers and not measured: merge to twin GO about 8 minutes (9.5 today, minus the
build that now runs beside the gate), production about 1 to 3 minutes including the backup.

### The way back from the migration itself

* `python ship.py --direct` stays until ten releases went through the new road without it.
* Every step is one commit. `git revert` plus `--direct` restores the road of before.
* `python ship.py --rollback` works from the PC as today. For GitHub: run `pipeline.yml` by hand with an older tag.

### Decisions for the owner

1. Run 84: yes, or cancel it and ship the prepared fix.
2. May `ship.py` say yes for you, as on herkos.net? Recommended. The twin has already said GO at that point.
3. How long may a running application hold up a reboot of the twin? Proposal: 10 minutes.
4. Is the repository to stay public? Public costs nothing on GitHub Actions, but logs, code and every tracked file are
   readable by everybody.
5. Should `shipflow.py`, `ci_key.py` and `teamlock.py` live once and be used by all three repositories? Today they are copies
   and they have already drifted apart. Proposal: after step 6, one small shared repository, used by commit.

### Where to look in the herkos.net repository

| Subject | File |
|---|---|
| The road, decisions and both first runs | `docs/decisions/2026-12-one-road.md` |
| Security repair | `docs/decisions/2026-12-critfix.md`, `deploy/critfix/agent.py` |
| Older pipeline history | `docs/decisions/2026-10-pipeline-architecture.md` |
| For a new developer | `docs/CONTRIBUTING.md` |
| Diagram | `docs/architecture/herkos_delivery.svg` |
| Tests to take over | `tests/test_road.py`, `tests/test_shipflow.py`, `tests/test_pipeline_architecture.py`, `tests/test_critfix_pages.py` |
