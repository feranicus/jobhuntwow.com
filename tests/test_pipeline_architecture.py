"""test_pipeline_architecture.py - the release pipeline, asserted as PROPERTIES.

This repo deploys to the SAME droplet as the sibling (cybergod.ai), behind the SAME shared Caddy
that owns :443 for every site on it. So "how we release" is not a local style question: two
pipelines that disagree about locking, or about whether production builds its own image, collide
on one box.

WHAT IS ASSERTED HERE IS DERIVED FROM THE FILES, never from a list somebody typed:
  * the workflows are PARSED, and the properties that matter are read off the parse - one
    automatic deploy path, the gate carries no secrets and no network, both droplet jobs take the
    lock, production PULLS.
  * the gate's dependencies are DERIVED from what `ship.py --test` actually runs, so the day a
    suite starts needing node, this says so instead of CI dying on MODULE_NOT_FOUND.
  * the BUILD path of deploy_direct.py is compared against itself with and without a tag, because
    "I refactored the deploy while adding the pull" is how a working path breaks in silence.

A note on what is NOT claimed: none of this proves the pipeline RAN. It proves the pipeline says
what it means to say. The evidence that it ran is the staging gate's own log.
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

FAILS = []


def check(ok, msg, extra=""):
    print(("  ok    " if ok else "  FAIL  ") + msg + (("   " + str(extra)[:150]) if extra else ""))
    if not ok:
        FAILS.append(msg)


try:
    import yaml
except Exception:                                  # pragma: no cover
    print("  [!] pyyaml is not installed; the workflow checks CANNOT RUN, which is not a pass.")
    sys.exit(1)

WF = os.path.join(ROOT, ".github", "workflows")


def load(name):
    with open(os.path.join(WF, name), encoding="utf-8") as fh:
        return yaml.safe_load(fh), fh.name


def triggers(doc):
    # PyYAML parses a bare `on:` key as the boolean True. Read both spellings or every trigger
    # check silently measures nothing.
    return doc.get("on") or doc.get(True) or {}


print("=" * 78)
print("pipeline architecture: one gate, one artifact, one deploy, one lock")
print("=" * 78)

names = sorted(f for f in os.listdir(WF) if f.endswith((".yml", ".yaml")))
check(bool(names), "the workflows were found", names)

# ---- 1. ONE automatic deploy path -----------------------------------------------------------
auto = []
for n in names:
    doc, _ = load(n)
    t = triggers(doc)
    if "push" not in t:
        continue
    # A workflow DEPLOYS if one of its RUN LINES executes a deploy script. Read off the parse,
    # never off the raw text: ci.yml's own comments mention ship.py while being the one workflow
    # that deploys nothing, and matching a word a comment also contains measures nothing. (That
    # is how this check read on its first run.)
    runs = []
    for j in (doc.get("jobs") or {}).values():
        for st in (j.get("steps") or []):
            if st.get("run"):
                runs.append(st["run"])
    body = "\n".join(runs)
    deploys = re.search(r"deploy_direct\.py", body) or re.search(r"ship\.py(?!\s+--test)", body)
    if deploys:
        auto.append(n)
check(len(auto) == 1, "exactly ONE workflow deploys on a push to main", auto or "none")
check(auto == ["pipeline.yml"], "...and it is pipeline.yml", auto)

# web-deploy.yml was kept as a manual road until 24 Dec 2026. It wrote the shared Caddyfile with `sed -i`, which is how
# six deploys once changed a file Caddy never read. A third road is one too many.
check(not os.path.exists(os.path.join(WF, "web-deploy.yml")), "the old web-deploy.yml is gone")
_loose = [(n, m) for n in names for m in re.findall(r"uses:\s*(\S+)", open(os.path.join(WF, n), encoding="utf-8").read())
          if not m.startswith("./") and not re.search(r"@[0-9a-f]{40}$", m)]
check(not _loose, "every action of somebody else is pinned to a commit, not to a name that can move", _loose)

# ---- 2. the gate: no secrets, no network, the operator's own phase ---------------------------
ci_src = open(os.path.join(WF, "ci.yml"), encoding="utf-8").read()
ci, _ = load("ci.yml")
job = ci["jobs"]["quality-and-secrets"]
check("quality-and-secrets" in ci["jobs"],
      "the required check keeps its name - the branch ruleset points at this string")
# ASSERT THE PROPERTY, not the word: "secrets" is in the job's own NAME and in its comments. A
# secret ENTERS a workflow only through a ${{ secrets.X }} expression.
check(not re.search(r"\$\{\{\s*secrets\.", ci_src),
      "the gate is given NO secrets", re.findall(r"\$\{\{\s*secrets\.(\w+)", ci_src) or "none")
gate_step = [s for s in job["steps"] if "ship.py --test" in (s.get("run") or "")]
check(len(gate_step) == 1, "the gate runs the operator's OWN phase, once", len(gate_step))
run = gate_step[0]["run"] if gate_step else ""
check("--network none" in run, "...with the network OFF")
check(":ro" in run, "...against a READ-ONLY checkout")
check("$GATE_WORKDIR" in run or "GATE_WORKDIR" in run,
      "...copied into a workspace the gate user owns (py_compile writes beside the source)")
step_names = [(s.get("name") or s.get("uses") or "") for s in job["steps"]]
gl = [i for i, n in enumerate(step_names) if "gitleaks" in n.lower()]
bl = [i for i, n in enumerate(step_names) if "Dockerfile.ci" in n]
check(gl and bl and gl[0] < bl[0],
      "the secret scan runs BEFORE anything is built - a secret must not reach a build log")

# ---- 3. the gate image carries what the gate actually needs ----------------------------------
dci = open(os.path.join(ROOT, "Dockerfile.ci"), encoding="utf-8").read()
check("backend/requirements.txt" in dci,
      "the gate installs the SAME requirements the shipping image does")
check(re.search(r"pip install[^\n]*\bruff\b", dci),
      "ruff is in the image - ship.py's F821 pass is not optional in CI")
check("USER gates" in dci and "10001" in dci, "the gate runs non-root")

# DERIVED: does anything ship.py --test runs actually need node?
ship_src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
seg = ship_src[ship_src.index("def do_tests("):ship_src.index("def do_git(")]
suites = sorted(set(re.findall(r'"((?:tests|backend|deploy|agent)/[^"]+\.py|\w+\.py)"', seg)))
needs_node = []
for rel in suites:
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
        continue
    s = open(p, encoding="utf-8", errors="replace").read()
    # An INVOCATION, not the word: `for node in ast.walk(...)` is not a dependency on Node.js.
    if re.search(r"""["'](?:npx|node)["']|subprocess\.\w+\(\s*\[\s*["']node""", s) or ".mjs\"" in s:
        needs_node.append(rel)
# A DENOMINATOR OF ZERO IS NOT A CLEAN RESULT. If the markers that slice do_tests() ever move,
# `suites` is empty, `needs_node` is empty, and this would have reported "none" while measuring
# nothing - the count was printed but never asserted.
check(len(suites) >= 20,
      "the gate's file list was actually READ before being judged (%d suites)" % len(suites),
      "slice markers in ship.py still resolve" if suites else "MEASURED NOTHING")
check(not needs_node,
      "NO gate-run file invokes node, so Dockerfile.ci correctly omits it (%d suites measured)"
      % len(suites), needs_node or "none")
check(("nodejs" in dci) == bool(needs_node),
      "...and the image agrees with that measurement rather than with a guess")

# ---- 4. one artifact: production PULLS, it does not build ------------------------------------
pl_src = open(os.path.join(WF, "pipeline.yml"), encoding="utf-8").read()
pl, _ = load("pipeline.yml")
jobs = pl["jobs"]
check({"supersede", "gate", "build", "everjobs", "scan", "staging", "approve", "production", "aftercare"} == set(jobs),
      "the stages are present, and no other", sorted(jobs))
# REWRITTEN 24 Dec 2026. "build waits for the gate" cost 3 minutes per release and protected nothing: what counts is that
# nothing reaches a SERVER before the gate and the scan are green, and that is staging's `needs`, with no `if` around it.
check(set(jobs["staging"]["needs"]) >= {"gate", "build", "scan"} and "if" not in jobs["staging"],
      "nothing reaches a server before gate, build and scan are green (no `if` can defeat it)", jobs["staging"].get("if"))
# `always()` defeats `needs:`. It is needed on the jobs after staging, because on the way back to an older tag build and
# staging are skipped. So each of them must name the results it stands on. The old test forbade always() altogether.
yes_if = " ".join((jobs["approve"].get("if") or "").split())
prod_if = " ".join((jobs["production"].get("if") or "").split())
check("needs.gate.result == 'success'" in yes_if and "needs.staging.result == 'success'" in yes_if
      and "github.event.inputs.tag && needs.staging.result == 'skipped'" in yes_if,
      "the question is asked only after a green gate and a green twin, or for an older tag", yes_if)
check("needs.approve.result == 'success'" in prod_if and "approve" in jobs["production"]["needs"], "production stands on the owner's yes", prod_if)
check("needs.production.result == 'success'" in (jobs["aftercare"].get("if") or ""), "the aftercare runs only after a good production")
check(all("!cancelled()" in (jobs[j].get("if") or "") for j in ("approve", "production", "aftercare")), "a cancelled run does not go on")
check(all("[direct]" in (jobs[j].get("if") or "") for j in ("supersede", "gate", "build", "everjobs")),
      "a commit the emergency road already deployed is not deployed again")
check("production" not in str(jobs["supersede"].get("needs")) and "in_progress" not in pl_src.split("  gate:")[0].split("jobs:")[1],
      "a newer release cancels the ones that wait, never one that is deploying")
prod_runs = " ".join(s.get("run") or "" for s in jobs["production"]["steps"])
check("ship.py --promote" in prod_runs, "production goes through promote.py: keep, deploy the scanned image, check, go back")
_pm = open(os.path.join(ROOT, "deploy", "pipeline", "promote.py"), encoding="utf-8").read()
check('"deploy_direct.py", "--ghcr", tag' in _pm, "...and promote.py PULLS the scanned image")
_ej = jobs["everjobs"]["steps"]
check(all(s.get("continue-on-error") for s in _ej if s.get("id") in ("ej", "src", "img", "ok")) and _ej[-1]["id"] == "done"
      and "--severity CRITICAL" in [s for s in _ej if s.get("id") == "ok"][0]["run"],
      "Ever Jobs is built, scanned and signed too, and whatever fails there never stops the site")
check("gh attestation verify" in " ".join(s.get("run") or "" for s in jobs["scan"]["steps"]), "the signature is read, not only written")
check(str(jobs["build"]["steps"][-1].get("continue-on-error")) == "None" and "attest-build" in jobs["build"]["steps"][-1]["uses"],
      "...and an image that could not be signed stops the build")
check("docker build" not in prod_runs and "compose" not in prod_runs,
      "...and never builds its own")
stag_env = dict(jobs["staging"].get("env") or {})
for s in jobs["staging"]["steps"]:
    stag_env.update(s.get("env") or {})
check("WEB_TAG" in stag_env,
      "staging rehearses the SAME tag, so both run the same bytes", sorted(stag_env))
check(stag_env.get("EVER_JOBS_TAG") == (jobs["production"].get("env") or {}).get("EVER_JOBS_TAG") != None,
      "...and the same Ever Jobs", stag_env.get("EVER_JOBS_TAG"))
scan_run = " ".join(s.get("run") or "" for s in jobs["scan"]["steps"])
check("--severity CRITICAL" in scan_run and "--exit-code 1" in scan_run,
      "a CRITICAL finding STOPS the promotion")
check(re.search(r"S=[0-9a-f]{64}", scan_run) and "sha256sum -c" in scan_run and "checksums.txt" not in scan_run,
      "...and the scanner is checked against a checksum written HERE (one downloaded beside it proves nothing)")

# ---- 5. one droplet, one deploy --------------------------------------------------------------
groups = {n: (j.get("concurrency") or {}).get("group") for n, j in jobs.items()
          if (j.get("concurrency") or {}).get("group")}
check(len(set(groups.values())) == 1 and set(groups) == {"staging", "production"},
      "both droplet jobs share ONE concurrency group, and the question holds none", groups)
lock_of = {}
for name in ("staging", "production"):
    runs = [s.get("run") or "" for s in jobs[name]["steps"]]
    acq = [i for i, s in enumerate(jobs[name]["steps"])
           if "teamlock.py --acquire" in (s.get("run") or "")]
    rel = [i for i, s in enumerate(jobs[name]["steps"])
           if "teamlock.py --release" in (s.get("run") or "")]
    check(len(acq) == 1, "%s takes a lock (a concurrency group cannot see the sibling repo or a "
                         "laptop)" % name)
    check(bool(rel) and jobs[name]["steps"][rel[0]].get("if") == "always()",
          "...and %s releases it even when the job fails" % name,
          "release step present: %s" % bool(rel))
    if acq:
        e = dict(jobs[name].get("env") or {}, **(jobs[name]["steps"][acq[0]].get("env") or {}))
        lock_of[name] = (e.get("DEPLOY_LOCK", "<default>"), e.get("DROPLET_HOST", ""))

# EACH JOB LOCKS THE BOX IT TOUCHES. Staging reboots the TWIN; holding production's lock across
# that would block the sibling repo's deploys for up to the 45-minute staleness window over work
# that never goes near production.
check(lock_of.get("staging", ("", ""))[0] != lock_of.get("production", ("", ""))[0],
      "staging and production take DIFFERENT locks - each on the box it actually touches",
      lock_of)
check("STAGING_HOST" in lock_of.get("staging", ("", ""))[1],
      "...and staging's lock lives on the twin", lock_of.get("staging"))
# Until 24 Dec 2026 the production job carried this environment. Waiting for the answer it held the server's queue: run 84
# waited, and every later release behind it.
check(jobs["approve"].get("environment") == "production" and "concurrency" not in jobs["approve"],
      "the owner's yes is a job of its own, behind the environment with the required reviewer")
_keyed = sorted(n for n, j in jobs.items() if "secrets.DROPLET_SSH_KEY" in str(j))
check(_keyed == ["aftercare", "production", "staging"] and all(jobs[n].get("environment") == "droplets" for n in _keyed),
      "every job that holds the server key takes it from the environment only main may use", _keyed)

# PORTABILITY IS A PROPERTY OF THIS APP, AND IT IS ASSERTED. jobhw.org shares a droplet with the
# sibling TODAY; it must move to another droplet or another cloud with a docker compose and a DNS
# record, not a code change. So the lock PATH is derived from the box rather than baked in.
import teamlock
check(teamlock.lock_path(lambda sc, timeout=60: (0, "SHARED")) == teamlock.SHARED_LOCK,
      "sharing a box with the sibling takes the SIBLING'S lock - one box, one lock")
check(teamlock.lock_path(lambda sc, timeout=60: (0, "OWN")) == teamlock.OWN_LOCK,
      "...and on its OWN droplet it takes its own, so the move is config, not code",
      teamlock.OWN_LOCK)

# NOTHING ELSE IN THE DEPLOY PATH MAY NAME THE SIBLING'S STACK. One grep over the files that
# actually run a deploy: if the sibling's name appears outside teamlock's derived default, the
# app has grown a second thing to unpick before it can move.
_sib = re.compile(r"colt-stack|colt_events|videodead")
_coupled = []
for rel in ("deploy_direct.py", "ship.py", "estate.py", "ghcr.py"):
    _src = open(os.path.join(ROOT, rel), encoding="utf-8").read()
    _hits = []
    for i, ln in enumerate(_src.splitlines()):
        code = ln.split("#", 1)[0]                      # a trailing comment is prose, not code
        if not _sib.search(code):
            continue
        # OVERRIDABLE IS PORTABLE. Both spellings count: python's os.environ/getenv, and the
        # shell's `${VAR:-default}` inside the remote script. The first version of this check
        # knew only the python one and flagged `${JHW_EVENTS_VOLUME:-colt-stack_colt_events}`,
        # which is precisely the shape it exists to ask for.
        if ("os.environ" in code or "getenv" in code
                or re.search(r"\$\{[A-Z_]+:-[^}]*(colt-stack|colt_events|videodead)", code)):
            continue
        _hits.append(i + 1)
    if _hits:
        _coupled.append("%s:%s" % (rel, _hits))
check(not _coupled,
      "the deploy scripts name the sibling's stack only through an env var with a default - "
      "moving the app does not mean editing them", _coupled or "none")

# ---- 6. the build path was not disturbed while the pull was added ----------------------------
import deploy_direct as dd
build_only = dd.remote_script(False, "")
pull_only = dd.remote_script(False, "abc123")
check("docker-compose.web.yml build" in build_only,
      "with no tag, the droplet still BUILDS exactly as it always did")
check("docker-compose.web.yml build" not in pull_only and "docker pull" in pull_only,
      "with a tag, it PULLS and does not build")
check("--no-build" in pull_only,
      "...explicitly, so a missing image FAILS instead of quietly compiling production")
check("docker logout ghcr.io" in pull_only,
      "the pull forgets any stale login first - a stale credential denies a public image")
# ssh DOES NOT FORWARD ENV VARS. A GHCR_TOKEN set on the runner is absent on the droplet, so the
# pull would be silently anonymous and fail on a private package - the default for a new one.
check(re.search(r"^GHCR_TOKEN=", pull_only, re.M),
      "the GHCR credential is assigned INSIDE the payload, because ssh forwards no environment")
check("$GHCR_TOKEN" not in " ".join(
          l for l in pull_only.splitlines() if l.startswith("docker login")),
      "...and never appears in a command's arguments, where the droplet's own `ps` shows it")

# THE DROPLET'S .env IS A STORE. A deploy from a runner that has none of the secrets must not
# rewrite it with defaults and a fresh SESSION_SECRET.
keep = dd.full_script("Yg==", None, False, "t1")
check("cat > .env" not in keep and "NO_ENV_ON_DROPLET" in keep,
      "with JHW_ENV_KEEP the deploy LEAVES the droplet's .env alone, and refuses if it is absent")
# AND deploy() MUST ACTUALLY PASS None. Asserting that full_script CAN be told to keep the file
# measures full_script; the defect would be deploy() never telling it. Read the call site.
import inspect
_dep = inspect.getsource(dd.deploy)
check(re.search(r"env_body\s*=\s*None\s+if\s+os\.environ\.get\(", _dep)
      and "JHW_ENV_KEEP" in _dep,
      "...and deploy() is what decides that, from JHW_ENV_KEEP - the call site, not the helper")
_renv = inspect.getsource(dd.runtime_env)
check("GITHUB_ACTIONS" in _renv and "REFUSING TO WRITE .env" in _renv,
      "...while a runner with none of the secrets REFUSES rather than writing defaults over them")
prod_env = dict(jobs["production"].get("env") or {})
for s_ in jobs["production"]["steps"]:
    prod_env.update(s_.get("env") or {})
check(str(prod_env.get("JHW_ENV_KEEP")) == "1",
      "...and the production job sets it, so CI can never overwrite the live secrets", prod_env.get("JHW_ENV_KEEP"))
for s in (build_only, pull_only):
    check(s.count("EVENTS_LOG_UNWRITABLE") == 1,
          "both paths still GATE on the event log being writable")

# ---- 7. the twin is real, and it is not production -------------------------------------------
import estate
check(estate.staging_host() and estate.staging_host() != estate.production_host(),
      "the staging twin has an address and it is not production's",
      "%s vs %s" % (estate.staging_host(), estate.production_host()))

# ---- 7b. the deploy key is PROVEN in CI, by the sibling's composite action -------------------
# ONE-TO-ONE with feranicus/electronic: `.github/actions/ssh-key/action.yml` is that repo's file,
# copied byte for byte, and these are its own assertions ported here. It has survived the whole
# 2026-10 key saga - the CRLF upload that only Linux OpenSSH refuses, the environment secret that
# beat a correct repository secret, the key with a passphrase a runner can never type - and the
# shape of its answer is: NAME the key (the fingerprint is public, it is in authorized_keys), then
# let OpenSSH itself decide whether it is usable, with a closed stdin so it cannot prompt.
# My own version called ci_key.py from inside the action instead. That was an invention: it makes
# the action depend on a checkout and a python3 at that point in the job, for a verdict OpenSSH
# already gives, and it is the fourth thing I rewrote this week that the sibling had working.
_act = os.path.join(ROOT, ".github", "actions", "ssh-key", "action.yml")
check(os.path.exists(_act), "the ssh-key composite action is there", _act)
if os.path.exists(_act):
    _ad = yaml.safe_load(open(_act, encoding="utf-8"))
    _steps = (_ad.get("runs") or {}).get("steps") or []
    _body = "\n".join(str(st.get("run") or "") for st in _steps)
    # STRIP COMMENTS AND ECHOES BEFORE GREPPING. A previous version of this check passed against a
    # mutant that had removed the call entirely, because the action's own comment and its error
    # text named the same thing it was looking for - a check matching its own explanation.
    _live = [ln for ln in _body.splitlines()
             if ln.strip() and not ln.strip().startswith("#")
             and not ln.strip().startswith(("echo ", 'echo"', "echo\t"))]
    _live_txt = "\n".join(_live)
    check("ssh-keygen -l -f" in _live_txt,
          "the action NAMES the key it installed - a public fingerprint is the difference between "
          "'the secret is wrong' and 'the secret is THIS key'")
    check("ssh-keygen -y" in _live_txt and '-P ""' in _live_txt,
          "...and OpenSSH ITSELF decides whether it is usable, with no prompt on a keyboardless "
          "runner (the sibling's two assertions, verbatim)")
    check("exit 1" in _body,
          "...and a bad key FAILS the job rather than being carried to the first ssh")
    check("$DEPLOY_KEY" not in _body.split("printf", 1)[0],
          "the key value is never echoed before it is written, and never passed in argv")
    check("printf '%s\\n' \"$DEPLOY_KEY\"" in _live_txt,
          "the secret travels as BYTES through an env var - a CRLF-mangled upload cost a day, and "
          "Windows OpenSSH reads the same bytes happily, so it looked healthy everywhere")
    _hosts = [h for h in (estate.production_host(), estate.staging_host())
              if h and h not in _body]
    check(not _hosts,
          "both droplets' host keys are trusted by the action, so neither job stops on an "
          "unknown host", _hosts or "production and staging both present")

# ---- 8. the test phase must NAME what broke ---------------------------------------------------
# A green --test run prints ~1700 lines. When it fails in CI the only thing worth reading is WHICH
# suite, and that line was last seen 1400 lines earlier, formatted exactly like the ok lines around
# it: "[X] TESTS FAILED" at the bottom said nothing. do_tests() now collects every failure and
# reprints them as the final word of the phase - so this check DERIVES the failure sites from the
# AST rather than trusting that somebody remembered to add the append next to the tenth one.
import ast as _ast
_ship_src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
_do_tests = [n for n in _ast.walk(_ast.parse(_ship_src))
             if isinstance(n, _ast.FunctionDef) and n.name == "do_tests"]
check(len(_do_tests) == 1, "do_tests() was found in ship.py", len(_do_tests))
if _do_tests:
    _fn = _do_tests[0]
    _sites = [n.lineno for n in _ast.walk(_fn) if isinstance(n, _ast.Assign)
              and any(isinstance(t, _ast.Name) and t.id == "ok" for t in n.targets)
              and isinstance(n.value, _ast.Constant) and n.value.value is False]
    _appends = [n.lineno for n in _ast.walk(_fn) if isinstance(n, _ast.Call)
                and isinstance(n.func, _ast.Attribute) and n.func.attr == "append"
                and isinstance(n.func.value, _ast.Name) and n.func.value.id == "failed"]
    check(len(_sites) >= 8, "the phase still has failure sites to name (otherwise this is vacuous)",
          len(_sites))
    _orphans = [l for l in _sites if not any(abs(a - l) <= 3 for a in _appends)]
    check(not _orphans,
          "EVERY way this phase can fail is named in the summary - a silent one is a 1700-line hunt",
          "unnamed at line(s): %s" % (_orphans or "none"))
    check("WHAT FAILED IN THIS PHASE" in _ast.get_source_segment(_ship_src, _fn),
          "...and the summary is actually printed at the end of the phase")

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
