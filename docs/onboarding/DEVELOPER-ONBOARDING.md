# Joining this project

You are being added as a collaborator on `feranicus/jobhuntwow.com`, the code behind **jobhw.org** and
**Electronic**, the agent that qualifies, tailors and applies to jobs around the clock.
This page is everything you need for your first day and most days after that.

Read `README.md` first for what the product is, then [SYSTEM-DEEP-DIVE.md](SYSTEM-DEEP-DIVE.md) for how
every part of it works. This page is only about how you work on it. Every number here comes from
[FACTS.md](FACTS.md), which names the file it was read from.

---

## What you get, and what you will never be given

You get write access to the repository. That is the whole list.

You will not be given the droplet SSH key, the production `.env`, `agent/.env`, the twin's
`autopilot.env`, the DigitalOcean model key, the Jev key, the Telegram bot token, the Tailscale auth key,
the Gmail service account or any ATS password. Those exist in the droplets' own `chmod 600` env files,
in the operator's local `.env` files (gitignored) and in encrypted GitHub Actions secrets. Every extra
copy is another place one can leak from.

The repository is **public**. That makes the discipline load bearing, and it extends past credentials:
the candidate's phone numbers, street addresses, salary history and self-declarations are personal data
and never belong in a commit, a fixture or a log line either.

You do not need any of it to do your work. The full gate battery runs with no secrets and no network.

If you ever find yourself needing a production credential to get work done, that is a design problem
worth raising rather than a credential worth copying.

---

## Day one

### 1. Accept the invitation

You will get a GitHub invitation by email. Accept it. You get the **write** role: push branches, open
pull requests. You cannot change repository settings, secrets or branch protection.

### 2. Install the toolchain

| tool | version | why |
|---|---|---|
| Python | 3.12 | `Dockerfile.ci` is `python:3.12-slim` and `pipeline.yml` pins 3.12 |
| ruff | any current | `ship.py` runs ruff F821/F811/F822 before anything else; the CI image installs it by name |
| Node.js | 20 | only to build the React frontend locally; `Dockerfile.web` builds it in `node:20-slim`, and no gate needs Node |
| Git | any current | |
| GitHub CLI (`gh`) | any current | reading CI runs |
| Docker Desktop | current | only for `python jhw.py` (the local apply sandbox); never needed for the website |

On Windows:

```
winget install Python.Python.3.12
winget install OpenJS.NodeJS.LTS
winget install Git.Git
winget install GitHub.cli
pip install ruff
```

### 3. Authenticate the CLI

```
gh auth login
```

Choose GitHub.com, HTTPS, and authenticate in the browser. This is the only credential you set up, and
it is yours.

### 4. Clone and check your setup

```
git clone https://github.com/feranicus/jobhuntwow.com.git
cd jobhuntwow.com
python ship.py --test
```

That last command runs every gate: compile checks over 77 files, ruff, then every suite and selftest,
then the authorisation audit that proves each of the 102 routes refuses an anonymous caller unless it
is one of the 7 public ones. It needs no secrets and no network. If it ends with
`[OK] tests only (--test). Nothing was deployed.`, your machine is set up.

Playwright is not needed for this. The tests are written to pass on a Python that does not have the
Playwright package, because the operator's ship Python does not, and neither does the CI image.

---

## Two products, two commands

This repository ships two things that run in different places. Name the product before the command.

| product | runs on | command | needs |
|---|---|---|---|
| the **website** (jobhw.org: Job Scout, Pipeline, Tailor, the Electronic chat) | production droplet `64.225.108.200` | `python ship.py` | nothing local; the image is built on the droplet |
| **Electronic** (the 24/7 apply agent) + the website | staging twin `165.245.244.174` + production | `python ship.py --autopilot` | nothing local |
| the **local apply sandbox** (Chromium + noVNC on a PC) | your machine | `python jhw.py local` | Docker Desktop |

`python ship.py` never needs Docker on the machine running it. Every Docker command travels inside one
SSH session to the droplet, and `tests/test_gate_integrity.py` asserts that.

---

## The one command

```
python ship.py --autopilot
```

That is the interface for a release. There is no second script to remember. In order it will:

1. **Test.** Every suite and selftest. Nothing proceeds if anything fails.
2. **Merge learned answers.** The answers Electronic learned are written into `agent/userdata/candidate.md`
   (add only), and missing keys (Jev, Tailscale) are asked for once.
3. **Take the twin lock.** One lock file on the twin, `teamlock.TWIN_LOCK`, so a CI run and a laptop
   never reboot the twin at the same time.
4. **Commit and push.** GitHub is the source of truth for code. It is not in the deploy path.
5. **Snapshot the twin** before anything touches it, into `out/twin-before-*.txt` (gitignored).
6. **Staging gate, website.** Deploy to the twin, 28 checks, reboot the twin (the boot id must change),
   the same 28 again, then a four-model review panel. 59 expected checks in total.
7. **Staging gate, Electronic.** Deploy the agent stack to the twin with a detached build, 15 checks,
   reboot, the checks again.
8. **Deploy the website.** One SSH session: tarball, image built on the droplet, recreate, Caddy block,
   verify.
9. **Verify.** The public site, the code inside the running container, and the twin's worker reaching the
   released jobhw.org.
10. **Safe point.** A tag, written only after verification.

Use a message when the change deserves one:

```
python ship.py --autopilot -m "French veto at hand-off too"
```

### Useful narrower forms

| command | when |
|---|---|
| `python ship.py --test` | the gates, nothing committed or deployed |
| `python ship.py` | a website-only change (no agent code touched) |

Everything else (`--no-stage`, `--no-reboot`, `--rollback`, `--override-panel`, `--fix-ci-key`) belongs
to the maintainer. Each one skips or weakens a protection that exists because something went wrong
once. `--autopilot --no-stage` is refused outright, because the agent lives on the twin.

---

## CI

| workflow | starts on | what it does |
|---|---|---|
| `ci.yml` | push, pull request | `quality-and-secrets`: runs `python ship.py --test` in `Dockerfile.ci`, no secrets, `--network none`, read-only checkout, gitleaks first |
| `pipeline.yml` | push, manual | gate, build once, scan (a CRITICAL finding stops it), staging on the twin, production behind an approval environment, all under the same lock |
| `web-deploy.yml` | manual only | the old single deploy; kept manual so one push never deploys twice |

`quality-and-secrets` is the name the branch ruleset requires. It runs the operator's own test phase,
never a YAML copy of it.

---

## When the gate fails

It will, and that is the gate doing its job.

- **A test fails.** The phase ends with `WHAT FAILED IN THIS PHASE` and the failing file names. Run that
  one file on its own; every suite prints `ok` / `FAIL` lines with the evidence beside each.
- **A twin check fails.** The check's own detail line carries the twin's evidence (state, exit code, last
  log lines). The snapshot taken before the ship, `out/twin-before-<time>.txt`, shows what the twin was
  doing before this release touched it. Look there first: a twin left broken by the previous release
  (a crash loop, a restart count above zero) is inherited by the next gate unless the deploy resets it.
- **The panel halts a green gate.** The four reviewers are advisory. They can only halt a green gate when
  at least two dissent and at least one of them says NO-GO. Twice that meant a check was lying. Read
  their reasons; if they are wrong, the maintainer can promote with `python ship.py --override-panel`.
- **Nothing on production is touched** while any of this is red.

To read a CI failure:

```
gh run list --repo feranicus/jobhuntwow.com --limit 5
gh run view <run-id> --log-failed
```

---

## How to write a change that passes

The gates encode a long list of incidents. These will catch you early, so they are worth knowing first.

**Write files with a bash heredoc or a read, assert, replace, write step, then verify.** The editor
tools have silently truncated and null-padded files in this repo. After every write: `py_compile`, a
null-byte count of zero, and a look at the last line. A file that looks right is not evidence.

**A value has one home.** If a value exists in code, nothing else restates it. The start date lives in
`agent/flows/standing.py::start_date`, the salary in `candidate.md`, the model chain in
`resume_consensus.CHAIN`. A value with two homes drifts, and the stale one wins.

**Prove a new check can fail.** Break the thing it guards on a copy of the tree and watch the check go
red. A check that cannot fail is not a check.

**Keep tests offline and off SSH.** `do_tests()` makes no SSH calls, which is what lets it run on a pull
request with no secrets. A test must never read or write the operator's real memory or pipeline; point
`JHW_MEMORY` and `JHW_TRACKER_DB` at a temp dir.

**The laptop is not the runner.** The CI image has no Playwright, no Node and no secrets, and the
operator's ship Python has no Playwright package either. A test that imports Playwright at module level,
or needs a browser to pass, fails there. Inject the browser or stub the import.

**For anything Electronic runs, check three things before you ship.**

1. *Run the changed path.* Execute the branch you changed, including the idle and empty ones, with stubs.
   A test that only greps the source missed a crash on an idle claim and took the worker down for a
   release.
2. *Make sure the deploy replaces what is running.* The worker's code is bind-mounted, so its image rarely
   changes and Compose would leave the old container in place. The deploy force-recreates the worker on
   every release. Any new module the worker imports must live under `agent/flows/`, which is shipped and
   mounted; a test derives the imports and fails otherwise.
3. *Make sure each gate check measures this release.* Restart counts and log counts carry over from the
   previous release unless the container is recreated or the check compares before and after.

**Never commit a credential or anything shaped like one.** gitleaks runs on every push. Its allowlist is
at its limit of 9 and has its own guard, so the answer to a finding is to fix the content.

`CLAUDE.md` in the repository root has the full list with the reason behind each. It is long because each
line was paid for, and its size is capped at 40,000 bytes by a test.

---

## Things not to do

- Do not let Electronic submit on a job board (Indeed, Jobicy, Himalayas and the like). It finds the
  employer's own posting or skips the job.
- Do not let a model answer a salary, a self-declaration (gender, race, veteran, disability) or a
  password. Those come only from the user's own answer.
- Do not write a reply, a log line or a status that claims an action which did not run. The chat has a
  guard for exactly this, because a model once told the operator a job was skipped when nothing was.
- Do not mark anything applied without the site's own confirmation. Green *Confirmed* additionally needs
  the employer's email filed against that application.
- Do not pass `--remove-orphans` to anything on a droplet. The proxy and its neighbours belong to other
  projects on the same host.
- Do not publish a port on `0.0.0.0`. noVNC is bound to loopback and the private VPC address only.
- Do not put a personal datum in the repository: no phone numbers, addresses, salary or self-declaration
  answers in fixtures, docs or test names.
- Do not deploy from your machine.

---

## If you need an account on the platform itself

Anyone can sign up at jobhw.org: email, password and a six-digit code by email on every login. A new
account goes through Electronic's onboarding questions (38 questions, 22 required) before it can start
applying. Administrator pages (`/security`, `/users`) are checked on the server; ask Evgeny if you need
one.

---

## Where things are written down

| file | what it holds |
|---|---|
| `README.md` | what the product is and how to run it |
| [SYSTEM-DEEP-DIVE.md](SYSTEM-DEEP-DIVE.md) | how every part works, end to end |
| [FACTS.md](FACTS.md) | the traced numbers, each with its source |
| `CLAUDE.md` | standing rules, settled facts, the recurring defect classes |
| `docs/decisions/` | the narrative behind every rule: what broke, what was measured |
| `DEPLOY.md`, `SECURITY.md` | the deploy path and the security stack |
| `.github/workflows/` | CI as it really runs |

When a rule in `CLAUDE.md` matters and you want the story, search `docs/decisions/` for a phrase from it.

---

## Quick reference

```
python ship.py --test          gates only, nothing committed
python ship.py                 the website: test, push, twin gate, deploy, verify, tag
python ship.py --autopilot     the website and Electronic
python ship.py --autopilot -m "msg"   the same, with a commit message
python jhw.py local            the local apply sandbox (Docker Desktop)
python jhw.py doctor           diagnose the local sandbox
gh run list --limit 5          recent CI runs
gh run view <id> --log-failed  why one failed
```
