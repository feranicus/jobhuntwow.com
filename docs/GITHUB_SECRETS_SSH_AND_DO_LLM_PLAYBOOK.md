# GitHub, secrets, SSH deploy keys and the DigitalOcean LLM API: how cybergod.ai does it

A copy-paste reference, written 8 December 2026 from the code in `feranicus/electronic`. Every file
name, secret name and command below exists in that repo today. Nothing here is a suggestion of how
it *could* be done; it is how it *is* done. Use it to set up any sibling project (jobhw.org, s4biz.io)
the same way.

**Rule zero: no secret value is ever written into this file, a commit, a chat or a log.** Only
names, and sha256 prefixes when you need to prove which key is where.

---

## 1. The whole picture

```
 Operator PC (Windows)                         GitHub (repo is PUBLIC)                 DigitalOcean
 ---------------------                         -----------------------                 ------------
 python ship.py  ── tests ─ commit ─ push ──▶  ci.yml  quality-and-secrets  (no secrets,
   │                                                   --network none, ship.py --test)
   │                                           pipeline.yml  gate → build → scan →
   │                                                   staging → production (approval)
   │  ssh (own key)                                     │  ssh (DROPLET_SSH_KEY secret)
   ▼                                                    ▼
 Staging twin 165.245.244.174  ◀────────────────────────┤
 Production   64.225.108.200   ◀────────────────────────┘
   /opt/colt-stack/assess-bot/.env     chmod 600  ── OPENAI_API_KEY, DO_INFERENCE_KEY, DO_API_TOKEN, ...
   /opt/colt-stack/cassandra-bot/.env  chmod 600  ── OPENAI_API_KEY, bot token, ...
        │ env_file:
        ▼
   containers ── HTTPS ──▶  https://inference.do-ai.run/v1   (DO Serverless Inference, 4 models)
```

Three kinds of secret, three homes:

| Kind | Home | Never |
|---|---|---|
| Deploy SSH key (CI → droplet) | GitHub Actions secret `DROPLET_SSH_KEY` | in git, in an env file on the droplet |
| Runtime secrets (LLM key, bot tokens, Spaces keys) | the droplet's `*.env` files (chmod 600), plus the gitignored local copies on the PC | in git, in compose files, in argv |
| Account tokens used by CI only (`DO_API_TOKEN`, Spaces, Grafana) | GitHub Actions secrets | printed, in a URL |

---

## 2. What is in GitHub

### Secrets (encrypted, Settings → Secrets and variables → Actions)

Counted from `.github/` on 8 Dec 2026:

| Secret | Used for |
|---|---|
| `DROPLET_SSH_KEY` | the private half of the dedicated CI deploy key (section 3) |
| `DROPLET_USER` | ssh user, defaults to `root` when unset |
| `GITHUB_TOKEN` | automatic, per run. Used to push/pull images on GHCR (`packages: read/write`) |
| `DO_API_TOKEN` | the daily bill check (`finops-daily.yml`) reads DigitalOcean billing |
| `SPACES_KEY`, `SPACES_SECRET` | Spaces (S3) for backups / logs |
| `TG_BOT_TOKEN`, `PATCH_TG_CHAT` | Telegram alerts from patch automation |
| `GRAFANA_TOKEN` | dashboard import |

### Variables (not secret, Settings → Variables)

`DROPLET_HOST` (default `64.225.108.200`), `STAGING_HOST` (default `165.245.244.174`),
`SPACES_REGION`, `SPACES_BUCKET`, `GRAFANA_URL`. Addresses are not secrets.

### Scopes: a secret has several homes and GitHub picks

Repository secrets are read when a run is QUEUED; environment secrets (`staging`, `production`) are
read when the JOB starts, and the lowest level wins. A job with `environment: production` can read a
different value than the one you just set at repo level. `ci_key.scopes()` MEASURES where a secret is
defined and `ci_key.push_everywhere()` writes every scope the workflows use. Do not guess.

---

## 3. The CI deploy key (`DROPLET_SSH_KEY`)

### The rule

The CI key is a **dedicated** key, `~/.ssh/colt_ci` on the PC, with **no passphrase** (a runner has no
keyboard). The operator's personal key is never read, copied or uploaded.

### The one command that sets it up or repairs it

```
cd "C:\Python SW\Linkedin Scraper"
python ship.py --fix-ci-key
```

What `ci_key.py` does, in order, and it stops at the first failure:

1. **SHAPE.** Reads the file as BYTES and names the problem in words: a PuTTY `.ppk`, the `.pub` half,
   a passphrase (detected from the cipher name inside the key, because modern OpenSSH keys have no
   `ENCRYPTED` header), CRLF line endings, a missing trailing newline.
2. **PARSES.** `ssh-keygen -y -P "" -f <key> </dev/null`. OpenSSH's own verdict. It never prompts.
3. **AUTHORIZES** the public half on EVERY deploy host (production AND staging, the list derived from
   the code, not retyped) with `grep -qxF ... || echo >> authorized_keys`, then proves it on the box.
4. **WORKS.** One real `ssh -o BatchMode=yes` login per host.
5. **UPLOADS** with `gh secret set DROPLET_SSH_KEY`, the value on **stdin as bytes**, to every scope
   the workflows read.

Nothing is uploaded unless 1-4 passed. Only the FINGERPRINT is printed (public by construction).

### Why every one of those steps exists (real incidents)

| Incident | Rule |
|---|---|
| Oct 2026: every CI deploy died with `error in libcrypto` for weeks | the uploaded key was never proven to be a key. Prove before writing |
| The real cause was a passphrase | check the cipher name; a check must never prompt |
| Python `subprocess.run(input=str, text=True)` turned `\n` into `\r\n` on Windows | a private key is BYTES. Linux OpenSSH rejects a stray `\r`; Windows OpenSSH accepts it, so the PC can never catch this. `key_shape()` rejects any `\r` itself |
| CI deployed production but never staging for four runs | `-i <key>` was silently dropped by a second ssh helper reading a different env var. ONE home: `recover.ssh_identity()`, and a named key is always passed |
| The key was authorized on production only | authorize on every host the pipeline touches |

### The workflow side (copy this)

`.github/actions/ssh-key/action.yml`, the one place every workflow installs the key:

```yaml
name: Install the droplet deploy key
inputs:
  key:  { description: The DROPLET_SSH_KEY secret, required: true }
  path: { required: false, default: /home/runner/.ssh/deploy_key }
runs:
  using: composite
  steps:
    - shell: bash
      env:
        DEPLOY_KEY: ${{ inputs.key }}
      run: |
        set -euo pipefail
        mkdir -p "$(dirname '${{ inputs.path }}')" && chmod 700 "$(dirname '${{ inputs.path }}')"
        printf '%s\n' "$DEPLOY_KEY" > '${{ inputs.path }}'      # bytes via env var, not a template in argv
        chmod 600 '${{ inputs.path }}'
        ssh-keygen -l -f '${{ inputs.path }}' 2>/dev/null || echo "(no fingerprint: not a key)"
        if ! ssh-keygen -y -f '${{ inputs.path }}' -P "" >/dev/null 2>&1 </dev/null; then
          echo "::error::DROPLET_SSH_KEY is not a usable OpenSSH private key. Fix: python ship.py --fix-ci-key"
          exit 1
        fi
        ssh-keyscan -H "${DROPLET_HOST:-64.225.108.200}"  >> /home/runner/.ssh/known_hosts 2>/dev/null || true
        ssh-keyscan -H "${STAGING_HOST:-165.245.244.174}" >> /home/runner/.ssh/known_hosts 2>/dev/null || true
```

A job uses it like this, and passes the path to the scripts as `SSH_KEY`:

```yaml
    steps:
      - uses: actions/checkout@v4
      - uses: ./.github/actions/ssh-key
        with: { key: "${{ secrets.DROPLET_SSH_KEY }}" }
      - name: Deploy
        env:
          SSH_KEY: /home/runner/.ssh/deploy_key
          DROPLET_USER: ${{ secrets.DROPLET_USER || 'root' }}
          DROPLET_HOST: ${{ vars.DROPLET_HOST || '64.225.108.200' }}
        run: python deploy_web_direct.py --ghcr "${{ github.sha }}"
```

Every script reads `SSH_KEY` and passes `-i "$SSH_KEY"` explicitly, with `BatchMode=yes`,
`StrictHostKeyChecking=accept-new`, `ConnectTimeout=10`.

---

## 4. Runtime secrets on the droplet

### Where they live

```
/opt/colt-stack/assess-bot/.env       chmod 600   (colt-web and the assess bot read it via env_file:)
/opt/colt-stack/cassandra-bot/.env    chmod 600   (the Cassandra bot)
```

The list of files is ONE home in code: `deploy.BOTS_SECRETS = ["assess-bot/.env", "cassandra-bot/.env"]`.
The PC keeps gitignored copies at the same relative paths, because `deploy.py --reuse` packs the
LOCAL files and extracts them over the droplet's. A secret written only on the droplet is wiped by
the next bot deploy, so both are always written.

### The one command to add or rotate a secret

```
cd "C:\Python SW\Linkedin Scraper"
python set_secret.py OPENAI_API_KEY        # prompts with hidden input
python set_secret.py --list                # which secret NAMES exist (no values)
python set_secret.py --audit               # which key each env file / container holds, sha256 prefix only
```

What it does:

* Reads the value with `getpass` and sends it over ssh on **stdin**, never in argv (argv is visible
  in `ps` and shell history).
* Writes it to **every** env file that already holds that name, local and droplet. Twin names are
  written together: `TWINS = {"OPENAI_API_KEY", "DO_INFERENCE_KEY"}` (two names for one LLM key).
* **Recreates** (not restarts) every container that consumes it. A container's environment is
  baked at creation; `docker restart` keeps the old key and gives you an accurate 403.
* Only touches compose project `colt-stack`. Never VideoDead, Amnezia VPN or joplin.
* Verifies per container by **sha256 prefix**, never the value.
* `VALIDATORS` prove some keys before writing (e.g. Shodan: refuse what the vendor rejects).

### What keeps secrets out of git

* `.gitignore`: `**/.env`, `*.env`, `*_sa.json`, `gmail_sa.json`, `golive.secrets.env`, `*.sqlite`.
* `gitleaks` runs in `ci.yml` (`.gitleaks.toml` allowlists only files whose job is to contain
  secret-SHAPED text, and `tests/test_secret_scan.py` proves those contain no real key).
* A test asserts the real key files are untracked via `git ls-files -z`.
* Compose files never restate a secret or the model chain (`environment:` beats `env_file:`).

---

## 5. The DigitalOcean LLM API (Serverless Inference)

### Endpoint and key

```
Base URL : https://inference.do-ai.run/v1          (OpenAI-compatible: POST /chat/completions)
Key      : OPENAI_API_KEY  == DO_INFERENCE_KEY      (one credential, two names; sha256 prefix b4bb02748df6)
Override : OPENAI_BASE_URL                           (defaults to the URL above)
```

The key is a DigitalOcean **model access key**, minted in the DO console (Agent Platform / Serverless
Inference). It lives only in the droplet env files and their gitignored local copies. It is never in
GitHub: CI does not call models.

`enrich.py` reads both names and warns out loud if they differ in a file. One key is shared by
cybergod.ai, the bots and jobhw.org.

### The model chain, one home

`hermes-skills/shodan-assessment/scripts/enrich.py::_FALLBACKS`:

```
deepseek-v4.1-flash-1017  ->  openai-gpt-oss-120b  ->  mistral-3-14B  ->  kimi-k2.6
```

Four vendors so one outage cannot stop the product. Compose must not restate it; `ship.py` fails the
deploy if `- ENRICH_MODELS=` reappears and deletes `ENRICH_MODEL(S)` from the droplet env.

### Before every deploy

`modelcheck.py` **calls** each chain model with the deployed key and prints `usable` per model.
Listed in `/models` is not the same as callable with your key, and a suffix is a different model.

### Rules learned from real failures

* Instruct models only. Reasoning models break the strict-JSON contract.
* A 4xx body says what the server wants: repair exactly that (kimi requires `temperature=0.6`).
* On this gateway `max_tokens` and `response_format: json_object` are mutually exclusive. Keep JSON,
  drop the ceiling.
* Every call goes through ONE chokepoint, `enrich._call`, which calls `llm_meter` (per-direction
  pricing, budget checked BEFORE the request). A caller that bypasses it is invisible to the bill
  check.
* Deprecations are dated by DO email (llama-4-maverick and gemma-4-31B-it on 9 Nov, deepseek-3.2 on
  23 Nov 2026). Take the new id from the API, not from a pricing page.

### `DO_API_TOKEN` (a different credential)

A DigitalOcean **account API token** (`dop_v1_...`), used to READ billing, not to call models. It is
in the droplet env files (the in-container spend watcher), in the gitignored `.do.env` on the PC,
and in the GitHub secret `DO_API_TOKEN` for `finops-daily.yml`. `ship.py` uploads it to GitHub from
`.do.env` if the repo lacks it (`ci_key.push_value`, value on stdin).

---

## 6. The GitHub workflows

| Workflow | Trigger | Secrets it gets |
|---|---|---|
| `ci.yml` (`quality-and-secrets`) | push, pull_request | **none**. Builds `Dockerfile.ci`, runs `python ship.py --test` with `--network none` and the checkout read-only; gitleaks |
| `pipeline.yml` | push to `main` | `DROPLET_SSH_KEY`, `DROPLET_USER`, `GITHUB_TOKEN` (GHCR) |
| `finops-daily.yml` | 06:20 UTC daily | `DO_API_TOKEN`, `DROPLET_SSH_KEY` |
| `uptime.yml`, `security.yml`, `codeql.yml` | schedule / push | as needed |
| `deploy.yml`, `web-deploy.yml` | manual only | so one push cannot produce two deploys |

`pipeline.yml`: gate → build + sign (images built ONCE, tagged by commit SHA, attested) → Trivy scan
(CRITICAL stops it) → staging + reboot gate (`stagegate.py`) → production (`environment: production`
requires a human approval, takes `teamlock.py`, pulls the scanned image, never builds on production).

GHCR pulls on the droplet: the token goes to `docker login ghcr.io --password-stdin`; the anonymous
path runs `docker logout ghcr.io` first, because a stale login is worse than none (GHCR answers an
unauthorised pull of a private image with 404, not 401).

---

## 7. Setting up a sibling project the same way (checklist)

1. Copy `.github/actions/ssh-key/action.yml` verbatim.
2. Reuse the SAME dedicated CI key: run `python ship.py --fix-ci-key` from the cybergod repo with
   `REPO=feranicus/<other-repo>` set, so it proves the key and uploads `DROPLET_SSH_KEY` there too.
   (The public half is already authorized on both droplets.)
3. Add the variables `DROPLET_HOST` and `STAGING_HOST`.
4. Runtime secrets: put them in the project's own env file on the droplet (chmod 600), loaded by
   `env_file:`, with a gitignored local copy. Do not invent a new secret store.
5. LLM: reuse `OPENAI_API_KEY` / `DO_INFERENCE_KEY` and the base URL above. Route every call
   through one function that meters it.
6. Copy `.gitignore` lines and `.gitleaks.toml`; add gitleaks to that repo's CI.
7. Make the required check run the project's own `python ship.py --test`, with no secrets.

## 8. Things that must never happen

* A key or token in a commit, a compose file, a workflow file, a log line or a chat.
* A secret passed as a command-line argument.
* A secret written in text mode from Windows (CRLF).
* A personal SSH key uploaded to GitHub.
* `docker restart` after a secret change (use recreate).
* A second list of env files or a second copy of the model chain in another file.
