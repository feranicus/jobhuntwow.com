#!/usr/bin/env python3
"""ship.py - THE one command that releases JobHuntWOW. Everything else is a building block.

    python ship.py          THE ROAD, the same for every developer (24 Dec 2026)

    on this PC     tests - branch - pull request - the green gate - merge - then it follows GitHub
    on GitHub      build once - scan + signature - test platform with REBOOT - the owner's yes - production - aftercare
    on this PC     (owner) before the yes: new settings to the server, the apply agent on the twin
                   (owner) after it: his resume, the worker reaches the site, the server key leaves the repository

This PC deploys nothing. Production goes back to the version before by itself when the new one does not answer.
Run it again at any time: it picks up the branch, the pull request or the run that is open.

Flags NARROW it; they never split it (CLAUDE.md operating principle: one orchestrator, one command).
    --test             stop after the tests
    --no-local-tests   skip the tests here (GitHub runs the same ones before the merge)
    --override-panel   promote a GREEN test platform although the review panel says no
    --direct           EMERGENCY: GitHub is down. This PC deploys to the twin and to production, as before 24 Dec 2026
    --no-stage --no-reboot   only with --direct
    --rollback [TAG]   reset to last-known-good (or TAG) and redeploy that exact state from this PC
    --add-developer X  invite the GitHub user X
    --canary N|report|off   kept browser sessions on the next N jobs, compared with the N before (docs/BROWSER_SESSIONS.md)
    -m "message"       commit message
Used by pipeline.yml, never by hand: --promote TAG [--going-back], --aftercare

WHY GITHUB DEPLOYS NOW. Until 24 Dec 2026 this PC deployed every commit and GitHub deployed it a second time, hours later.
The images were compiled on production, and nothing went back by itself. docs/CICD_ONE_ROAD_MIGRATION.md
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.abspath(os.path.dirname(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "deploy", "stagegate"))

OWNED = ["ship.py", "deploy/stagegate/gate.py", "deploy/stagegate/quorum.py"]


def say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def hr(title):
    say("\n" + "=" * 78)
    say(title)
    say("=" * 78)


def run(cmd, cwd=HERE, timeout=None, env=None):
    """Stream a subprocess and return its RETURN CODE (an int).

    It returns an int, not a CompletedProcess. That is stated because the sibling project called
    `.returncode` on the equivalent helper and got `AttributeError: 'int' object has no attribute
    'returncode'` - read the helper before calling it.
    """
    say("  $ " + " ".join(cmd[:8]) + (" ..." if len(cmd) > 8 else ""))
    try:
        return subprocess.run(cmd, cwd=cwd, timeout=timeout,
                              env=env or os.environ.copy()).returncode
    except subprocess.TimeoutExpired:
        say("  [X] timed out after %ss" % timeout)
        return 124
    except FileNotFoundError:
        say("  [X] not found: %s" % cmd[0])
        return 127


def git(*args):
    r = subprocess.run(["git"] + list(args), cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return (r.stdout or "").strip(), r.returncode


# ============================================================================ 1/6 tests
def _pyfiles():
    out = []
    for base in ("deploy/stagegate", "tests"):
        d = os.path.join(HERE, base)
        for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if f.endswith(".py"):
                out.append(os.path.join(base, f))
    out.append("ship.py")
    return out


# THE GATE ALSO RUNS THE AUTOPILOT WORKER'S GRAPH (tests/test_autopilot.py drives a real
# LangGraph StateGraph), but langgraph is an AGENT dependency, declared in agent/requirements.txt,
# not a website one. 2026-12-11 the suite died `No module named 'langgraph'` on the operator's PC:
# the same "declared but never installed where the tests run" defect as the 2026-09-06 httpx one.
# Only the NAMES live here; the pins are read from agent/requirements.txt (ONE HOME), and
# Dockerfile.ci installs the same lines. playwright/browser-use are NOT pulled in - the gate never
# drives a browser.
GATE_AGENT_DEPS = ("langgraph", "langgraph-checkpoint-sqlite")


def gate_requirement_lines():
    """backend/requirements.txt + the GATE_AGENT_DEPS lines of agent/requirements.txt."""
    out = []
    for rel, only in ((("backend", "requirements.txt"), None),
                      (("agent", "requirements.txt"), GATE_AGENT_DEPS)):
        path = os.path.join(HERE, *rel)
        if not os.path.exists(path):
            continue
        for raw in open(path, encoding="utf-8"):
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            name = line
            for sep in ("[", "<", ">", "=", "!", "~", ";", " "):
                name = name.split(sep, 1)[0]
            if only is None or name.strip().lower() in only:
                out.append(line)
    return out


def ensure_app_requirements(py=None):
    """Install any DECLARED runtime dependency the operator's Python is missing, once.

    WHY, measured on the operator's machine 2026-09-06:
        FAILED: section 12 could not run: No module named 'docx'
        FAILED: section 13 could not run: No module named 'httpx'
        FAILED: section 14 could not run: No module named 'httpx'
    Three tests reported FAILED while printing SKIP -- and neither was a code defect. Those
    packages are declared in backend/requirements.txt and installed on the DROPLET by the
    Dockerfile; nothing ever installed them on the machine that runs the tests. A check that
    cannot run on the invoking platform is not a check, and one that fails on working code is
    worse: it trains you to ignore the suite.

    The fix is NOT to tell the operator to run pip -- that is a manual step (operating principle 1)
    and it will be forgotten by whoever clones this next. This is the SAME helper the sibling repo
    already uses, ported rather than reinvented.

    DELIBERATELY NARROW: only packages MISSING ENTIRELY are installed, never upgraded. A blanket
    `pip install -r requirements.txt` on a developer machine can move fastapi or starlette
    underneath whatever else lives in that interpreter. Version drift is answered by the image
    build, which installs from a clean base every time.
    """
    py = py or sys.executable
    specs = []
    for line in gate_requirement_lines():
        # "fastapi==0.141.*" / "starlette>=1.3.1" / "uvicorn[standard]==0.30.*" -> the dist name.
        # No regex: this helper is defined above ship.py's own imports, and depending on `re`
        # being bound at that point is the kind of assumption the F821 gate exists to catch — it
        # caught exactly that here.
        name = line
        for sep in ("[", "<", ">", "=", "!", "~", ";", " "):
            name = name.split(sep, 1)[0]
        name = name.strip()
        # AN ENVIRONMENT MARKER IS PART OF THE REQUIREMENT (2026-12-20, exact pins): `colorama==0.4.6 ;
        # sys_platform == 'win32'` is NOT missing on Linux, and `uvloop ... ; sys_platform != 'win32'` is not
        # missing on his PC - judged as plain names, the offline CI gate refused a correct image. Asked of the
        # interpreter that runs the tests, like the probe below.
        if ";" in line:
            try:
                r0 = subprocess.run([py, "-c", "import sys\nfrom packaging.requirements import Requirement\n"
                                     "print(Requirement(sys.argv[1]).marker.evaluate())", line],
                                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
                if r0.returncode == 0 and (r0.stdout or "").strip() == "False":
                    continue
            except Exception:
                pass
        if name:
            specs.append((name, line))
    if not specs:
        return

    # ASK THE INTERPRETER THAT WILL RUN THE TESTS, not this one. The first version of this helper
    # used importlib.metadata HERE, which measures ship.py's own environment — a different subject.
    # A negative test in a clean venv proved it: it reported a package missing that was only missing
    # locally, and MISSED python-multipart, which was the entire point. Same defect class as a
    # validator run against a temp copy instead of the mounted file.
    probe = ("import sys\n"
             "from importlib import metadata as m\n"
             "out = []\n"
             "for n in sys.argv[1:]:\n"
             "    try:\n"
             "        m.distribution(n)\n"
             "    except Exception:\n"
             "        out.append(n)\n"
             "print('\\n'.join(out))\n")
    r = subprocess.run([py, "-c", probe] + [n for n, _ in specs],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    if r.returncode != 0:
        return                                    # a probe we cannot run must not block the ship
    absent = {ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()}
    missing = [(n, spec) for n, spec in specs if n in absent]
    if not missing:
        return
    print("  %d declared dependency(ies) missing from this Python: %s"
          % (len(missing), ", ".join(n for n, _ in missing)))
    # OFFLINE (the CI gate runs with --network none, on purpose: a gate that can reach the
    # internet can be changed by the internet). pip would spend its retries and then print a
    # connection traceback, which reads like a code fault and is not one. Say the real thing in
    # one sentence and let the caller fail: the fix is in Dockerfile.ci, not in this run.
    if os.environ.get("SHIP_GATES_OFFLINE") == "1":
        print("  [X] OFFLINE GATE: these are declared in backend/requirements.txt but are not in")
        print("      this image, and the gate has no network to fetch them. The image is wrong,")
        print("      not the code. Add them to Dockerfile.ci's dependency layer and rebuild.")
        raise SystemExit(1)
    print("  installing them so the tests exercise the same stack the image builds...")
    for name, spec in missing:
        r = subprocess.run([py, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                            spec], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        if r.returncode != 0:
            print((r.stdout or "") + (r.stderr or ""))
            sys.exit("[X] could not install %s, which backend/requirements.txt declares. "
                     "The tests import the app and would fail for a reason that is not a code "
                     "defect. Install it and re-run: python ship.py" % spec)
        print("    installed %s" % spec)


ENGINE_FILES = ["scripts/shodan_recon.py", "scripts/run_assessment.py", "scripts/enrich.py",
                "scripts/compliance_assess.py", "scripts/compliance_enrich.py",
                "scripts/creed.js", "scripts/group_discovery.py", "scripts/engine_config.py",
                "scripts/enrich_parallel.py", "scripts/attribution.py",
                "scripts/model_probe.py", "scripts/demo_build.py",
                # scope_deny.py is the authoritative shortener/social/platform denylist. It is a
                # SCOPE-CORRECTNESS file: a container running an older copy would happily admit
                # wa.me again (the abakus-tk.de failure), so its hash has to be proved deployed.
                "scripts/scope_deny.py", "scripts/psl.py", "scripts/asn_sources.py", "scripts/clarify.py",
                # THE TRANSLATION LAYER. None of it was hash-verified, so a stale copy on the
                # droplet was invisible — and a stale pack is exactly what an English label inside a
                # German deck looks like. The engine i18n GATE proves the packs are complete in this
                # repo; only these hashes prove the container is running the packs the gate checked.
                "scripts/i18n/i18n.py", "scripts/i18n/de.json", "scripts/i18n/ru.json",
                "scripts/i18n/deck_i18n.js",
                # White Label. proteus.py decides what a partner's artifacts LOOK like and brand.js
                # is what applies it at the render boundary; a container running an older copy of
                # either would silently ship the wrong branding — or our colours — to a partner's
                # customer, with every check still green. Same reasoning as scope_deny.py: prove
                # the hash is deployed rather than assuming the image picked it up.
                # pptx_preview renders the partner's real cover on the White Label page. It is the
                # ONLY thing standing between a wrong reading and a customer-facing deck, so a
                # container running a stale copy would show a preview that is not what it builds.
                "scripts/proteus.py", "scripts/brand.js", "scripts/pptx_preview.py"]
ENGINE_LOCAL = os.path.join(HERE, "hermes-skills", "shodan-assessment")
ENGINE_REMOTE = "/opt/shodan-skill"


def do_tests() -> bool:
    hr("1/6  TESTS")
    ok = True
    # WHAT BROKE, NAMED AT THE END. A green run prints ~1700 lines, so when the phase fails the
    # one thing the operator (or a CI log reader) needs is WHICH suite - and it was last seen
    # 1400 lines earlier, indistinguishable from the ok lines around it. Every failure below
    # appends here and the list is reprinted as the final word of the phase. Defect class:
    # "a tail shows whatever was noisiest, not whatever failed".
    failed = []
    ensure_app_requirements()

    # (a) pip would fail on the droplet three minutes into the build; catching it here is free.
    #
    # THIS USED TO CALL `jhw._check_requirements()`, WHICH HAS NEVER EXISTED. jhw.py defines
    # `ensure_prereqs()` and nothing else of that shape, so ship.py crashed with AttributeError on
    # its very first step and this project could not be released at all. An assumed helper name,
    # the same defect class this codebase's sibling has recorded repeatedly -- and it was invisible
    # because nothing exercised do_tests() until somebody actually ran a release.
    #
    # The check is now implemented HERE, where it is used, rather than pointing at a function in
    # another module that may or may not exist. `packaging` is what pip itself parses with; if it
    # is not installed the check SKIPS AND SAYS SO rather than passing silently -- a check that
    # cannot run must never look like a check that passed.
    req = os.path.join(HERE, "backend", "requirements.txt")
    try:
        from packaging.requirements import Requirement, InvalidRequirement
    except Exception:
        say("  backend/requirements.txt NOT parsed (packaging not installed here)   SKIPPED")
    else:
        bad = []
        try:
            for n, raw in enumerate(open(req, encoding="utf-8").read().splitlines(), 1):
                line = raw.split("#", 1)[0].strip()
                if not line or line.startswith("-"):     # -r / -e / --flags are pip's, not ours
                    continue
                try:
                    Requirement(line)
                except InvalidRequirement as e:
                    bad.append("line %d: %s  (%s)" % (n, line[:60], e))
        except OSError as e:
            bad.append("cannot read %s: %s" % (req, e))
        if bad:
            for b in bad:
                say("  [X] requirements.txt: %s" % b)
            ok = False
            failed.append("backend/requirements.txt does not parse the way pip parses it")
        else:
            say("  backend/requirements.txt parses the way pip parses it       OK")

    # (b) syntax. Cheap, and this repo has a documented history of files being shipped truncated
    #     or null-padded by an editor.
    bad = []
    for rel in _pyfiles():
        p = os.path.join(HERE, rel)
        try:
            raw = open(p, "rb").read()
            if b"\x00" in raw:
                bad.append(rel + " CONTAINS NULL BYTES (an editor truncation signature)")
                continue
            compile(raw.decode("utf-8"), rel, "exec")
        except Exception as e:
            bad.append("%s: %s" % (rel, e))
    if bad:
        ok = False
        failed.append("%d python file(s) do not compile or contain null bytes" % len(bad))
        for b in bad:
            say("  [X] " + b)
    else:
        say("  %d python file(s) compile, none contain null bytes       OK" % len(_pyfiles()))

    # (c) UNDEFINED NAMES. This is the gate that matters most: a NameError takes production down
    #     while every unit test passes, because unit tests exercise helpers and nothing executes the
    #     failing line. F-rules only (real bugs, never style); F401 is excluded because an unused
    #     import is not an outage.
    #     A CHECK THAT SILENTLY SKIPS IS NOT A CHECK, so if ruff is absent we try ONCE to install it
    #     (no manual step for the operator) and, failing that, say NOT CHECKED loudly rather than
    #     printing a reassuring line.
    rc = run([sys.executable, "-m", "ruff", "--version"], timeout=60)
    if rc != 0:
        say("  ruff is not installed - installing it once (a gate you have to remember is not a gate)")
        run([sys.executable, "-m", "pip", "install", "--quiet", "ruff"], timeout=300)
        rc = run([sys.executable, "-m", "ruff", "--version"], timeout=60)
    if rc == 0:
        rc = run([sys.executable, "-m", "ruff", "check", "--select", "F821,F811,F822",
                  "--quiet", "deploy", "tests", "backend", "ship.py", "jhw.py",
                  "deploy_direct.py"], timeout=300)
        if rc == 0:
            say("  ruff F821/F811/F822: no undefined or redefined names       OK")
        else:
            ok = False
            failed.append("ruff F821/F811/F822: undefined or redefined names")
            say("  [X] ruff found undefined/duplicate names (see above)")
    elif os.environ.get("SHIP_GATES_OFFLINE") == "1":
        # IN THE GATE, A CHECK THAT CANNOT RUN IS A FAILURE. On the operator's own machine a
        # missing ruff is a nuisance he can fix in ten seconds, so it stays a warning there. In
        # CI there is nobody to tell, the image is supposed to carry it, and "NOT CHECKED"
        # printed on every run is how a gate becomes decoration.
        ok = False
        failed.append("ruff is missing from the gate image - F821/F811/F822 never ran")
        say("  [X] ruff is MISSING FROM THE GATE IMAGE - F821/F811/F822 was not checked, and in")
        say("      CI that is a failure, not a note. Add it to Dockerfile.ci.")
    else:
        say("  [!] ruff COULD NOT BE INSTALLED - F821 WAS NOT CHECKED THIS RUN. Undefined names")
        say("      would reach the droplet unnoticed. Fix by hand: python -m pip install ruff")

    # (d) the suites. Standalone scripts, stdlib only, no pytest: they must run on the operator's
    #     own machine with no setup, which is the platform five wasted ships were spent relearning.
    for rel in ("tests/test_gate_governance.py", "tests/test_gate_integrity.py",
                # THE RELEASE PIPELINE ITSELF. One automatic deploy path, the gate carries no
                # secrets and no network, both droplet jobs take the lock, production PULLS the
                # image CI scanned rather than compiling its own. Derived from the workflows.
                "tests/test_pipeline_architecture.py",
                # A model id is an EXTERNAL FACT. deepseek-3.2 was retired on 23 Nov 2026 and
                # stayed the head of the chain and of five roles in llm.py for a fortnight,
                # costing a 404 on every call. This derives every home from the tree.
                "tests/test_model_chain.py",
                # THE GUARD ON THE GITLEAKS ALLOWLIST. Every excluded path is a file where a real
                # credential could land unseen, so the exclusion ships with its own check.
                "tests/test_secret_scan.py",
                # estate.py is the one home for both droplet addresses.
                "estate.py", "ghcr.py",
                # CLAUDE.md is re-injected on every turn: its size is a correctness property.
                "tests/test_claude_md_size.py",
                # the board he drags cards on, and the endpoint the drop calls (real HTTP)
                "tests/test_pipeline_dnd.py", "tests/test_mobile_layout.py", "tests/test_onboarding_ui.py",
                # who the job is with: the ladder, and the guard on its model rung
                "tests/test_employer_ladder.py", "backend/app/jd_ingest.py",
                # visitors against bots: three buckets, what each signal may prove, AND the visit
                # feed ("a person just opened jobhuntwow.com") with the rules that keep a scanner
                # wearing a browser user agent out of it.
                "backend/app/visitors.py",
                # WHY THE CATCH-ALL ANSWERED 200 TO EVERYTHING AND NOTHING EVER ALERTED.
                # The probe-shaped 404 and its route mirror; the ten security headers and the CSP
                # measured against what this site actually loads; the alert chain end to end
                # (plain-text delivery, the real artifact route, observe_http's caller, one
                # evt=http line per request, and the fleet page's count).
                "backend/app/spa_guard.py",
                # Job Scout's ATS index: the aggregator feed is ingested, a half-arrived feed never
                # replaces a good index, a javascript: URL never reaches the page, no network.
                "backend/app/ats_feed.py",
                # The LIVE half of Job Scout: the Ever Jobs sidecar (LinkedIn, Indeed, Glassdoor and
                # 150+ more). Mapping, 30-day rule, named failures; and its container is pinned,
                # private, bounded and unable to stop a deploy.
                "backend/app/ever_jobs.py", "tests/test_ever_jobs_sidecar.py",
                "tests/test_spa_guard.py",
                "tests/test_security_headers.py",
                "tests/test_alert_chain.py",
                "tests/test_chat_open_wallet.py", "tests/test_llm_events_write.py",
                # every model jobhw.org can call has the invoice's rate (19 Dec 2026: the chain head
                # had none, and the estate bill check read UNEXPLAINED)
                "tests/test_model_rates.py",
                "backend/tests/test_resume_consensus.py",
                # The Tailor correlation and the digest that reports it. Standalone, stdlib only,
                # and they write to a temp database -- never to his real pipeline.
                "backend/app/tracker.py", "backend/app/digest.py", "backend/app/docnames.py",
                # THE WALLET, after the 2026-09 LLM-jacking. The budget gate and its four rules,
                # the canonical-host redirect the APPLICATION now owns (so the short domain's
                # visitors are observed rather than answered upstream), the operator's console and
                # its refusal to render "I could not look" as a zero, and the wiring check that
                # proves the gate runs BEFORE the spend at every chokepoint.
                "backend/app/llm_meter.py", "backend/app/hosts.py", "backend/app/resolve.py", "backend/app/usjob.py", "backend/app/security.py",
                "backend/app/spend_watch.py", "tests/test_security_console.py", "tests/test_admin_users.py", "tests/test_scout_run.py", "tests/test_boards_sweep.py", "tests/test_data_status.py", "tests/test_startup_db.py", "tests/test_careers_pages.py", "tests/test_techmap.py", "tests/test_credits.py", "tests/test_stapply.py", "tests/test_titles_and_resume.py", "tests/test_fixtures_tracked.py", "tests/test_twin_lock.py", "tests/test_road.py", "tests/test_browser_sessions.py", "tests/test_auto_send.py", "tests/test_handoff_resume.py", "tests/test_ashby_form.py", "tests/test_planet_form.py", "tests/test_fresh_documents.py", "tests/test_us_job.py", "tests/test_one_tab.py", "tests/test_recorder.py", "tests/test_personio_form.py", "tests/test_replay.py", "tests/test_brake.py", "tests/test_board_button.py", "tests/test_workday_login.py", "tests/test_google_in.py", "tests/test_account_page.py", "tests/test_autopilot.py", "tests/test_pool.py", "tests/test_electronic_chat.py", "tests/test_electronic_actions.py", "tests/test_fleet.py", "tests/test_electronic_allowance.py", "tests/test_duplicates.py", "tests/test_vault.py", "tests/test_session_stable.py", "backend/app/engagement.py", "tests/test_engagement.py", "backend/app/doclang.py", "tests/test_tailor_format.py", "tests/test_repair.py", "tests/test_north_america.py", "backend/app/lowpay.py", "tests/test_lowpay.py", "tests/test_lessons.py", "tests/test_rebuild.py", "tests/test_baseline.py", "tests/test_cover_layout.py", "tests/test_hooks_order.py", "tests/test_vuln_floors.py", "tests/test_profiles.py", "tests/test_no_recorded_passwords.py", "release_log.py",
                # the ATS's OWN published form schema (Greenhouse API / Ashby GraphQL / Rippling page
                # data, fixtures captured live) and the one ad/tracker list the apply browser aborts
                "agent/flows/formschema.py", "agent/flows/adblock.py", "agent/flows/intents.py", "agent/flows/jevstep.py", "agent/flows/snapshot.py", "agent/flows/docstore.py", "agent/flows/improve.py", "agent/flows/confirm.py", "agent/flows/fixplan.py", "agent/flows/standing.py", "agent/flows/deepdom.py", "agent/flows/known.py", "agent/flows/formagent.py", "agent/flows/answerbook.py", "tests/test_known_and_formagent.py", "tests/test_tick_queue.py", "tests/test_captcha_session.py", "tests/test_plan_b.py", "agent/flows/employer_mail.py", "agent/flows/people_mail.py", "tests/test_four_emails.py", "tests/test_mailrun.py", "tests/test_country.py", "tests/test_wanted.py", "tests/test_linkedin.py", "tests/test_papers.py", "tests/test_members.py", "tests/test_samejob.py", "tests/test_employer_site.py", "tests/test_architecture_docs.py", "tests/test_mailconnect.py", "tests/test_strangers.py", "tests/test_arbeitsamt.py", "tests/test_reuse.py", "tests/test_watch.py", "tests/test_fair.py", "tests/test_mailcare.py", "tests/test_memory.py", "tests/test_people_search.py", "agent/flows/gone.py", "tests/test_gone.py", "tests/test_two_windows.py", "tests/test_approach.py", "backend/app/mailapply.py", "backend/app/coverguard.py", "tests/test_cover_guard.py", "tests/test_whyno.py",
                # The project portfolio (his projects, picked per posting by arithmetic) and the
                # TOP-5 cover letter he asked for by name: the five must BE five, must survive the
                # audit round, and must reach the rendered file.
                "backend/app/portfolio.py", "tests/test_portfolio_and_top5.py",
                # PARSE IS NOT RUN. One undefined identifier inside a template literal shipped a
                # white screen: esbuild parsed it, the browser threw on it, React unmounted the
                # whole cabinet. This asks whether every function a page CALLS actually exists.
                "tests/test_frontend_symbols.py",
                # THE MAILBOX: which application an email is about (arithmetic, with evidence),
                # how the Gmail read path parses and bounds itself, and the loop that files a
                # message once and never moves a card on its own.
                "backend/app/mailmatch.py", "backend/app/gmail_read.py", "backend/app/mailwatch.py",
                # The run log: live in the browser while a run happens, and a .txt kept
                # beside the documents afterwards.
                "backend/app/runlog.py",
                # Files attached to ONE application - a transcript, a deck, the take-home task:
                # the name is ours not the browser's, a collision is numbered, and the text is
                # extracted once at upload so the file is searchable rather than a pile of bytes.
                "backend/app/attach.py"):
        p = os.path.join(HERE, rel)
        if not os.path.exists(p):
            say("  [X] MISSING test file %s - a suite that is absent cannot pass" % rel)
            ok = False
            failed.append("%s is MISSING" % rel)
            continue
        if run([sys.executable, p], timeout=900, env=dict(os.environ, JHW_OUT=tempfile.mkdtemp(prefix="jhw_out_"), JHW_GONE_LOOK="0", JHW_TEST="1")) != 0:
            say("  [X] FAILED: %s" % rel)
            ok = False
            failed.append(rel)
        else:
            say("  %s  OK" % rel)

    # (d2) THE DEPLOY LOCK. Its contracts need a flag (its bare entry point is the CLI that talks
    #      to a real droplet), so it gets its own line rather than a special case in the loop.
    # (d3) ci_key.py is the SIBLING'S file, copied one-to-one (one line of delta: the repo), so
    #      its contracts are proven in cybergod.ai's suite and are not re-run here. It is covered
    #      by the compile/null-byte pass above, and `python ship.py --fix-ci-key` exercises it.

    # (d4) the keys he gives once at `python ship.py` (Jev, Tailscale): proved, never printed. Its bare
    #      entry point PROMPTS, so like teamlock it runs with a flag on its own line.
    if run([sys.executable, os.path.join(HERE, "learned_sync.py"), "--selftest"], timeout=60) != 0:
        say("  [X] FAILED: learned_sync.py")
        ok = False
        failed.append("learned_sync.py --selftest")
    else:
        say("  learned_sync.py  OK")

    if run([sys.executable, os.path.join(HERE, "keyprompt.py"), "--selftest"], timeout=60) != 0:
        say("  [X] FAILED: keyprompt.py")
        ok = False
        failed.append("keyprompt.py --selftest")
    else:
        say("  keyprompt.py  OK")

    if run([sys.executable, os.path.join(HERE, "teamlock.py"), "--selftest"], timeout=120) != 0:
        say("  [X] FAILED: teamlock.py")
        ok = False
        failed.append("teamlock.py --selftest")
    else:
        say("  teamlock.py  OK")

    # (e) AUTHORISATION, MEASURED ON THE RESPONSE. Every route of this app, every method, driven
    #     in-process and asked anonymously. Incident finding #11 was "no authorisation audit
    #     existed"; this is it, and it is a GATE rather than a report, because opt-in
    #     authorisation eventually ships a route whose author forgot. rc=1 stops the ship. rc=2
    #     means the audit could not reach its subject, which is BLIND, NOT CLEAN -- said out loud
    #     and never counted as a pass.
    #     CISA/NSA Secure-by-Design · NIST SP 800-53 AC-3 · OWASP API Top 10 API1/API5 · BSI
    #     IT-Grundschutz APP.3.1 (deny by default, verified).
    try:
        az = subprocess.run([sys.executable, os.path.join(HERE, "authz_audit.py")],
                            capture_output=True, text=True, encoding="utf-8", errors="replace",
                            timeout=300)
    except subprocess.TimeoutExpired:
        say("  [X] the authorisation audit HUNG (300s) - that is a failure, not a pass")
        return False
    if az.returncode == 1:
        say((az.stdout or "") + (az.stderr or ""))
        say("  [X] A ROUTE SERVED CONTENT TO AN ANONYMOUS CALLER - do not ship")
        ok = False
        failed.append("authz_audit.py: a route served content to an anonymous caller")
    elif az.returncode != 0:
        # BLIND IS NOT CLEAN, AND IT IS NOT A SHIP EITHER. The sibling project printed a warning
        # here and let the deploy proceed; after an incident whose root cause was six days of
        # believing a blind tool, "we could not check" stops this one. Re-run it, or fix it.
        say("  [X] the authorisation audit could not run (rc=%s) - BLIND, NOT CLEAN" % az.returncode)
        say((az.stdout or "")[-600:])
        ok = False
        failed.append("authz_audit.py could not run (rc=%s) - blind, not clean" % az.returncode)
    else:
        say("  authz: every non-public route refuses an anonymous caller")

    if failed:
        say("")
        say("  WHAT FAILED IN THIS PHASE (%d):" % len(failed))
        for f in failed:
            say("    x %s" % f)
    return ok


def unshipped_summary() -> str:
    """What is in this tree that the LAST deploy did not carry, in one line per file.

    WHY: he looked at the live page for two features that had been written AFTER his last ship and
    reasonably concluded they were missing. The deploy is the only place that knows the difference,
    so it says it out loud before it starts rather than leaving him to guess from the UI.
    """
    try:
        last = subprocess.run(["git", "log", "-1", "--format=%h %cd", "--date=format:%Y-%m-%d %H:%M"],
                              cwd=HERE, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=20)
        chg = subprocess.run(["git", "status", "--porcelain"], cwd=HERE, capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=20)
    except Exception as e:
        return "  (could not ask git what is unshipped: %r)" % (e,)
    head = (last.stdout or "").strip() or "no commits"
    files = [ln[3:].strip() for ln in (chg.stdout or "").splitlines() if ln.strip()]
    out = ["  last deploy carried: %s" % head]
    if files:
        out.append("  NOT on the live site until this run finishes (%d file(s)):" % len(files))
        out += ["    %s" % f for f in files[:25]]
        if len(files) > 25:
            out.append("    ... and %d more" % (len(files) - 25))
    else:
        out.append("  nothing has changed since that deploy - this ship is a no-op for the site")
    return "\n".join(out)


# ============================================================================ 2/6 git
DIRECT_MARK = "[direct]"            # pipeline.yml does not deploy a commit that carries it


def do_git(message: str) -> bool:
    """The emergency road's commit. The road itself never pushes to main (deploy/pipeline/shipflow.py)."""
    hr("2/6  COMMIT + PUSH   (--direct: marked %s, so GitHub does not deploy it a second time)" % DIRECT_MARK)
    message = "%s %s" % (message, DIRECT_MARK)
    ahead, _ = git("rev-list", "--count", "@{u}..HEAD")
    if ahead and ahead != "0":
        say("  %s local commit(s) were not on the remote before this run" % ahead)
    # `jhw._commit_and_push` HAS NEVER EXISTED. jhw.py has no git helper at all -- ship.py was
    # written against an imagined API and crashed here on every run. Implemented with the `git()`
    # helper defined at the top of this file, which is the only git in this project.
    #
    # THE PUSH IS UNCONDITIONAL, per the module docstring: a commit that never leaves the PC is not
    # a backup, and the droplet has no independent history. Push is idempotent; skipping it when
    # there is nothing new to commit is what let the sibling's PC silently drift ahead of origin.
    remote, rc = git("remote", "get-url", "origin")
    if rc != 0 or not remote:
        say("  [X] no `origin` remote - refusing to continue with an unbacked-up commit")
        return False
    say("  origin: %s" % remote)
    dirty0, _ = git("status", "--porcelain")
    if dirty0:
        _o, rc = git("add", "-A")
        if rc != 0:
            say("  [X] git add failed")
            return False
        out, rc = git("commit", "-m", message)
        if rc != 0:
            say("  [X] git commit failed: %s" % out[:300])
            return False
        say("  committed: %s" % message)
    else:
        say("  nothing to commit - pushing anyway (push is idempotent; skipping it breaks the "
            "source-of-truth promise)")
    # A red gate leaves the PC on its ship/ branch; what this road deploys must still be on main.
    out, rc = git("push", "origin", "HEAD:main")
    if rc != 0:
        say("  [X] git push failed: %s" % out[:300])
        return False
    say("  pushed to origin")
    dirty, _ = git("status", "--porcelain")
    if dirty:
        say("  [!] the tree is STILL dirty after commit+push:")
        for ln in dirty.splitlines()[:10]:
            say("      " + ln)
    head, _ = git("rev-parse", "--short", "HEAD")
    say("  HEAD = %s" % head)
    return True


# ================================================================= the mid-flight identity guard
AGENT_LIVE = os.path.join(HERE, "out", "agent-live.json")      # gitignored: which agent/ the twin runs


def agent_fingerprint() -> str:
    """sha256 over exactly what autopilot_deploy packs."""
    import hashlib
    import autopilot_deploy as _apd
    h = hashlib.sha256()
    for rel in _apd.SHIP:
        p = os.path.join(_apd.AGENT, rel)
        for f in ([p] if os.path.isfile(p) else sorted(os.path.join(d, x) for d, _, xs in os.walk(p) for x in xs)):
            name = os.path.relpath(f, _apd.AGENT).replace(os.sep, "/")
            if _apd._keep(name):
                with open(f, "rb") as fh:
                    h.update(name.encode() + b"\0" + _apd.lf(name, fh.read()))        # as it is packed: line ends are no change
    return h.hexdigest()[:16]


def agent_needs_deploy(a) -> bool:
    """ELECTRONIC SHIPS WITH EVERY RELEASE THAT CHANGED IT (2026-12-24). On 24 Dec he ran `python ship.py` without the flag;
    the fixes for his questions stayed on this PC and the old agent asked him the same things all day. Unknown = deploy."""
    if getattr(a, "autopilot", False) or a.no_stage or os.environ.get("SHIP_GATES_OFFLINE") == "1":
        return False
    try:
        import json as _j
        with open(AGENT_LIVE, encoding="utf-8") as fh:
            live = str((_j.load(fh) or {}).get("fp") or "")
    except (OSError, ValueError):
        live = ""
    return live != agent_fingerprint()


def agent_is_live() -> None:
    try:
        import json as _j
        os.makedirs(os.path.dirname(AGENT_LIVE), exist_ok=True)
        with open(AGENT_LIVE, "w", encoding="utf-8") as fh:
            _j.dump({"fp": agent_fingerprint(), "ts": int(time.time())}, fh)
    except Exception as e:
        say("  [!] could not note which agent is live (%s) - the next ship deploys it again" % type(e).__name__)


def search_works() -> bool:
    """THE REAL SEARCH FOR PEOPLE, BEFORE EVERY RELEASE, for his two companies, Nvidia and Microsoft (27 Dec 2026: every offline test was green and 88 of 90 real searches gave nothing). Here, because only this PC has the
    key. When the search itself changed, the best way to ask each model is measured first, and nobody found stops the release. When it did not change, a bad day at DigitalOcean is said loudly and stops nothing."""
    files = ["backend/app/people_search.py", "agent/flows/people_graph.py", "agent/flows/people_mail.py", "backend/app/llm.py"]
    try:
        r = subprocess.run(["git", "diff", "--name-only", "origin/main", "--"] + files, cwd=HERE, capture_output=True, timeout=60)
        changed = r.stdout.strip() if r.returncode == 0 else b"unknown"
    except (OSError, subprocess.SubprocessError):
        changed = b"unknown"
    kept = os.path.join(HERE, "backend", "app", "people_ways.json")
    fresh = os.path.exists(kept) and all(os.path.getmtime(kept) > os.path.getmtime(os.path.join(HERE, f)) for f in files)
    try:
        with open(os.path.join(HERE, ".env"), encoding="utf-8", errors="replace") as fh:
            env = dict(ln.strip().split("=", 1) for ln in fh if ln.strip() and not ln.lstrip().startswith("#") and "=" in ln)
    except OSError:
        env = {}
    key = env.get("DO_INFERENCE_KEY", "").strip().strip("'\"")
    if not key:
        say("  live search test: NOT MEASURED, no DO_INFERENCE_KEY in .env")
        return True
    hr("LIVE SEARCH TEST   (real searches at DigitalOcean for Nvidia and Microsoft, 1 to 4 minutes, up to $1)")
    tmp = tempfile.mkdtemp(prefix="jhw_trial_")
    os.makedirs(os.path.join(HERE, "release-logs"), exist_ok=True)
    e = dict(os.environ, DO_INFERENCE_KEY=key, DATA_DIR=tmp, AUTOPILOT_DB=os.path.join(tmp, "a.sqlite"), JHW_METER_DB=os.path.join(tmp, "m.sqlite"), EVENTS_LOG=os.path.join(tmp, "e.jsonl"), ALERTS_ENABLED="0", ALERT_DELIVERY="0",
             PYTHONIOENCODING="utf-8", JHW_TRIAL_RAW=os.path.join(HERE, "release-logs", "search-trial.json"))
    if env.get("DO_INFERENCE_BASE_URL"):
        e["DO_INFERENCE_BASE_URL"] = env["DO_INFERENCE_BASE_URL"].strip().strip("'\"")
    try:
        t0 = time.time()
        with subprocess.Popen([sys.executable, "-u", "-m", "app.people_search", "--trial"] + (["--measure"] if changed and not fresh else []), cwd=os.path.join(HERE, "backend"), env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              encoding="utf-8", errors="replace") as r:
            stop = threading.Timer(900, r.kill)
            stop.start()
            for ln in r.stdout:                             # each line when it happens, with the seconds: he sees that it works
                if ln.strip() and not ln.startswith("{"):
                    say("%4ds %s" % (time.time() - t0, ln.rstrip()))
            r.wait()
            stop.cancel()
        good = r.returncode == 0
    except (OSError, subprocess.SubprocessError) as x:
        say("  the live search test did not finish: %s" % type(x).__name__)
        good = False
    if good:
        return True
    if changed:
        say("\n[X] THE SEARCH DID NOT FIND ENOUGH PEOPLE. Nothing was released. The full answers are in release-logs/search-trial.json")
        return False
    say("\n[!] TO REPAIR: the search for people did not find enough people today. It did not change in this release, so the release goes on.")
    return True


def tree_mark() -> str:
    """A mark of every file git would commit, except his profile and the build stamp, which a ship writes itself."""
    import hashlib
    h = hashlib.sha256()
    try:
        names = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=HERE, capture_output=True, timeout=60).stdout.split(b"\0")
    except (OSError, subprocess.SubprocessError):
        return ""
    for n in sorted(set(x for x in names if x)):
        p = n.decode("utf-8", "replace")
        if p.startswith("agent/userdata/") or p.endswith("BUILD_STAMP"):
            continue
        try:
            with open(os.path.join(HERE, p), "rb") as fh:
                h.update(n + b"\0" + hashlib.sha256(fh.read()).digest())
        except OSError:
            h.update(n + b" missing")
    return h.hexdigest()


def tested() -> bool:
    """WHAT IS COMMITTED IS WHAT WAS TESTED (2026-12-27: files were edited during the six minutes of tests; the PC was green, GitHub red). Changed meanwhile = tested again, twice at most."""
    for _ in range(3):
        mark = tree_mark()
        if not do_tests():
            return False
        if tree_mark() == mark:
            return True
        say("\n  [!] files were changed while the tests ran (somebody is still editing). The tests start again with the new files.")
    say("\n[X] the files keep changing. Wait until the work is finished, then again: python ship.py")
    return False


def pack_fingerprint() -> str:
    """sha256 over the EXACT file set deploy_direct ships, using ITS OWN filter.

    WHY: one release on the sibling project produced three different artefacts from "the same"
    commit, because the working tree was read several times and an editor changed it mid-flight.
    Staging then validated one thing and production received another, which makes a green staging
    run meaningless.

    The correct fix there was to pack `git archive HEAD` instead of the working tree. That is a
    behavioural change to deploy_direct.py, which is the deploy ENGINE and is deliberately not
    touched here (see docs/CICD.md "known gaps"). What this does instead is close the same hole from
    outside: fingerprint the shipped set before staging and again before production and REFUSE to
    promote if a single byte moved in between.

    THE DEPLOY'S OWN STAMP IS NOT THE SOURCE. deploy_direct writes backend/app/BUILD_STAMP into
    the tree every time it packs, and that file is inside SHIP_DIRS. The staging gate deploys to
    the twin, so by the time this runs again the stamp has moved - and the guard accused the deploy
    of being the editor it exists to catch. It skips the stamp, by the name deploy_direct declares,
    never one retyped here.
    """
    import deploy_direct as dd
    h = hashlib.sha256()
    stamp = os.path.normpath(dd.STAMP_REL)
    for item in sorted(dd.SHIP_FILES + dd.SHIP_DIRS):
        p = os.path.join(HERE, item)
        if os.path.isfile(p):
            h.update(item.encode()); h.update(open(p, "rb").read())
            continue
        for root, dirs, files in os.walk(p):
            dirs[:] = sorted(d for d in dirs if d not in dd.SKIP_DIRS)
            for f in sorted(files):
                if os.path.splitext(f)[1] in dd.SKIP_EXT or f.endswith(".env"):
                    continue
                fp = os.path.join(root, f)
                rel = os.path.relpath(fp, HERE)
                if os.path.normpath(rel) == stamp:
                    continue
                h.update(rel.replace("\\", "/").encode())
                h.update(open(fp, "rb").read())
    return h.hexdigest()[:16]


# ============================================================================ 3/6 staging
def do_stage(reboot_test=True):
    """-> (gate, digest). 'SKIP' when no twin is configured: that is reported, never treated as GO."""
    hr("3/6  STAGING GATE   (deploy -> health -> REBOOT -> health -> completeness -> AI panel)")
    import gate
    try:
        return gate.run(reboot_test=reboot_test)
    except Exception as e:
        import traceback
        traceback.print_exc()
        # Until 24 Dec 2026 this said SKIP and production got the release untested. A gate that crashed has not said yes.
        return "NO-GO", ("The staging gate itself raised %s, so the change is UNVALIDATED. That is a "
                         "defect in deploy/stagegate/gate.py, not a verdict on the release. In an emergency: --no-stage"
                        % type(e).__name__)


# ============================================================================ 4/6 + 5/6
def do_deploy() -> bool:
    hr("4/6  DEPLOY WEB   (deploy_direct.py: ONE ssh session, built on the droplet)")
    # `jhw.cmd_deploy` HAS NEVER EXISTED either -- and `deploy` is not one of jhw.py's 22
    # subcommands, which is the same fact from the other side. The real deploy ENGINE is
    # deploy_direct.py, which this file already imports for the fingerprint check, so nothing is
    # reimplemented: it is called directly instead of through a verb that was never wired up.
    import deploy_direct as dd
    try:
        dd.deploy(with_caddy=True)
    except SystemExit as e:
        if e.code:
            say("  [X] deploy failed: %s" % e)
            return False
    except Exception as e:
        say("  [X] deploy raised %r" % (e,))
        return False
    return True


ENGINE_DIR_IN_CONTAINER = "/app/app"
ENGINE_DIR_ON_DROPLET = "/opt/jobhuntwow/backend/app"


def engine_is_current() -> tuple:
    """(ok, detail) - is the RUNNING container serving the code we just shipped?

    A LIVENESS PROBE IS NOT A DEPLOY PROOF. A three-day-old container answers /api/health and 401s
    /api/me perfectly happily; the sibling project shipped a fix three times over a container that
    never changed and every verifier said DONE. So compare the sha256 of every backend python file
    INSIDE the container against the sources on the droplet, in ONE ssh session.
    """
    import deploy_direct as dd
    script = (
        "set +e\n"
        "IN=$(docker exec jhw-web sh -c 'cd %s 2>/dev/null && find . -name \"*.py\" "
        "-not -path \"*__pycache__*\" | LC_ALL=C sort | xargs sha256sum 2>/dev/null | sha256sum' "
        "| cut -d' ' -f1)\n"
        "NI=$(docker exec jhw-web sh -c 'cd %s 2>/dev/null && find . -name \"*.py\" "
        "-not -path \"*__pycache__*\" | wc -l' | tr -d ' ')\n"
        "ON=$(cd %s 2>/dev/null && find . -name \"*.py\" -not -path \"*__pycache__*\" "
        "| LC_ALL=C sort | xargs sha256sum 2>/dev/null | sha256sum | cut -d' ' -f1)\n"
        "NO=$(cd %s 2>/dev/null && find . -name \"*.py\" -not -path \"*__pycache__*\" | wc -l "
        "| tr -d ' ')\n"
        "echo \"ENGINE $IN $NI $ON $NO\"\n"
        "echo \"STATE $(docker inspect -f '{{.State.Status}} {{.RestartCount}}' jhw-web 2>/dev/null)\"\n"
        % (ENGINE_DIR_IN_CONTAINER, ENGINE_DIR_IN_CONTAINER, ENGINE_DIR_ON_DROPLET,
           ENGINE_DIR_ON_DROPLET))
    r = subprocess.run(dd.SSH + [dd.TGT, "bash -s"], input=script.encode(),
                       capture_output=True, timeout=180)
    out = (r.stdout or b"").decode("utf-8", "replace")
    eng = [ln.split() for ln in out.splitlines() if ln.startswith("ENGINE ")]
    state = [ln[len("STATE "):].strip() for ln in out.splitlines() if ln.startswith("STATE ")]
    if not eng or len(eng[0]) < 5:
        return False, ("could not read the engine hashes over ssh (rc=%s, out=%r) - a check that "
                       "cannot see its subject is not a pass" % (r.returncode, out[:200]))
    _, a, na, b, nb = eng[0][:5]
    st = state[0] if state else "?"
    if int(na or 0) < 6 or int(nb or 0) < 6:
        return False, ("could not enumerate the sources (container=%s files, droplet=%s) - not a "
                       "match, just no evidence" % (na, nb))
    if a != b:
        return False, ("STALE CONTAINER: container=%s (%s files) vs shipped=%s (%s files); "
                       "state=%s" % (a, na, b, nb, st))
    return True, "container runs the shipped backend python (%s files, %s), state=%s" % (na, a, st)


def _public_ok() -> bool:
    """Is the live site actually serving? CODE **AND** BYTES.

    A 200 with an empty body is exactly what a dead upstream behind a healthy proxy looks like --
    that shape cost the sibling project two "successful" deploys over a blank site. And a browser
    UA is required: the bot gate serves an unrecognised agent a 404, so a curl-shaped probe would
    record a working app as broken.

    AND IT MUST BE OUR DOMAIN THAT ANSWERS (6 Dec 2026).

    These two URLs were hardcoded to jobhuntwow.com. That name EXPIRED and is now a GoDaddy
    parking page offering it for sale - which answers 200 and is comfortably over the 200-byte
    floor. So this verifier would have graded a stranger's advert as a healthy deploy, on every
    ship, indefinitely. The code-and-bytes rule above was written against exactly this class of
    failure and still could not see it, because the SUBJECT was wrong, not the measurement.

    The host now comes from its one home (backend/app/hosts.py) and the probe asserts WHERE IT
    LANDED: urlopen follows redirects, so the old app 301ing jobhw.org -> jobhuntwow.com would
    otherwise have been graded by whatever answered at the end of that hop. That is the whole bug
    the operator reported, and this is the check that would have caught it at deploy time.
    """
    import os as _os
    import sys as _sys
    import urllib.request
    _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "backend"))
    from app import hosts as _h
    canon = _h.CANONICAL

    sane, why = _h.canonical_is_sane()
    say("  canonical host %-22s %s" % (canon, "OK" if sane else "REFUSED: " + why))
    if not sane:
        return False

    ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/125.0 Safari/537.36")
    allok = True
    for path, want in (("/api/health", 200), ("/", 200)):
        url = "https://%s%s" % (canon, path)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua})
            with urllib.request.urlopen(req, timeout=25) as r:
                body = r.read() or b""
                landed = (r.geturl() or url)
                host = landed.split("//", 1)[-1].split("/")[0].split(":")[0].lower()
                on_us = host == canon
                # /api/health answers a stranger with exactly {"ok":true} (11 bytes) since 2026-12-13 - it is
                # judged by its JSON; a page is still judged by having a real body.
                if path == "/api/health":
                    try:
                        body_ok = json.loads(body.decode("utf-8", "replace")).get("ok") is True
                    except Exception:
                        body_ok = False
                else:
                    body_ok = len(body) > 200
                good = r.status == want and body_ok and on_us
                note = ""
                if not on_us:
                    note = "   <-- LANDED ON %s, NOT OURS" % host
                elif not body_ok:
                    note = "   <-- NOT {\"ok\": true}" if path == "/api/health" else "   <-- EMPTY BODY"
                say("  %-38s %s  %d bytes%s" % (url, r.status, len(body), note))
                allok = allok and good
        except Exception as e:
            say("  %-38s FAILED  %r" % (url, e))
            allok = False
    return allok


def do_verify() -> bool:
    hr("5/6  VERIFY   (the public site AND the code actually inside the container)")
    # `jhw.cmd_status` EXISTS but is the wrong subject twice over: it takes an argument
    # (`def cmd_status(_)`), so calling it with none is a TypeError, and it prints the LOCAL docker
    # sandbox plus a noVNC URL -- it returns None and says nothing about the public site. So
    # `bool(public and ok)` could never have been True. Probe the real thing instead.
    public = _public_ok()
    ok, detail = engine_is_current()
    say("  engine_fresh   %s  %s" % ("OK  " if ok else "FAIL", detail))
    if not public:
        say("  [X] the public site did not assert clean (see the three lines above)")
    return bool(public and ok)


# ============================================================================ 6/6 safe point
def tag_known_good() -> str:
    hr("6/6  SAFE POINT")
    stamp = time.strftime("good-%Y%m%d-%H%M%S")
    git("tag", "-f", "last-known-good")
    git("tag", stamp)
    for ref in ("last-known-good", stamp):
        _, rc = git("push", "-f", "origin", ref)
        say("  pushed tag %s%s" % (ref, "" if rc == 0 else " [!] push failed"))
    say("  rollback with:  python ship.py --rollback            (or --rollback %s)" % stamp)
    return stamp


def do_rollback(target: str) -> int:
    hr("ROLLBACK -> %s" % target)
    git("fetch", "--tags", "--force", "origin")       # the safe points are written by GitHub now
    _, rc = git("rev-parse", "--verify", target)
    if rc != 0:
        say("  [X] no such tag/commit: %s" % target)
        return 1
    dirty, _ = git("status", "--porcelain")
    if dirty:
        say("  parking local changes in `git stash` (nothing is discarded)")
        git("stash", "push", "-u", "-m", "ship.py rollback %s" % time.strftime("%Y%m%d-%H%M%S"))
    git("reset", "--hard", target)
    head, _ = git("rev-parse", "--short", "HEAD")
    say("  the PC is now at %s (%s)" % (head, target))
    with _deploy_lock() as got:
        rc = 2 if not got else 0 if do_deploy() and do_verify() else 1
    if rc == 0:
        say("  main on GitHub is still the newer version: the next `python ship.py` brings this PC up to it and ships from there.")
    return rc


# ============================================================================ the road (24 Dec 2026)
def _flow():
    sys.path.insert(0, os.path.join(HERE, "deploy", "pipeline"))
    import shipflow
    return shipflow


def _deploy_lock():
    """Production's lock, for the two emergency verbs that deploy from this PC. GitHub, herkos.net and s4biz.io take it too."""
    import contextlib
    import teamlock

    @contextlib.contextmanager
    def lock():
        ok, info = teamlock.wait_acquire(wait_s=3000, say=lambda m: say(m.replace("twin lock", "deploy lock")))
        try:
            yield ok
        finally:
            if ok and info.get("RESULT") == "acquired":
                teamlock.release()
    return lock()


def update_from_main() -> bool:
    """Somebody else's merge comes in first, by itself. A conflict stops here and nothing is lost."""
    br, _ = git("rev-parse", "--abbrev-ref", "HEAD")
    git("fetch", "origin", "main")
    if br != "main":
        say("  on branch %s%s" % (br, " - an earlier run left it open and it goes on" if br.startswith("ship/") else ""))
        return True
    behind, rc = git("rev-list", "--count", "HEAD..origin/main")
    if rc != 0 or behind in ("", "0"):
        return True
    out, rc = git("pull", "--rebase", "--autostash", "origin", "main")
    left, _ = git("diff", "--name-only", "--diff-filter=U")
    if rc != 0 or left:
        if rc != 0:
            git("rebase", "--abort")
        say("  [X] GitHub has %s newer change(s) and they touch the same lines as yours%s." % (
            behind, ": " + ", ".join(left.splitlines()[:5]) if left else ""))
        say("      Yours are safe (%s). Nothing was shipped." % ("in the files, marked <<<<<<<, and in `git stash`" if left else "unchanged"))
        return False
    say("  took %s newer change(s) from GitHub first" % behind)
    return True


def his_resumes_first() -> None:
    """28 Dec 2026: production had the wrong resume and the first release that should repair it stopped at a red test. So the resumes go before the tests: they are data, not code, and the main one is sent last, which is safe on any server."""
    try:
        import learned_sync
        if learned_sync._env("AUTOPILOT_TOKEN"):
            learned_sync.push_baseline(say=say)
    except Exception as e:
        say("  [!] baseline resume not sent: %s: %s" % (type(e).__name__, str(e)[:120]))


def do_road(a, flow=None) -> int:
    """Branch, pull request, gate, merge; GitHub does the rest and this window shows it. This PC deploys nothing."""
    hr("THE ROAD   (pull request -> gate -> merge -> GitHub: build, scan, twin + reboot, your yes, production)")
    flow = flow or _flow()
    owner = flow.is_admin()
    if not update_from_main():
        return 2
    import autopilot_deploy as apd
    import deploy_direct as dd
    if owner:
        flow.governance()
        apd.ensure_token()
        try:
            import estate
            if estate.staging_host() and not estate.twin_is_production():
                dd.sync_env(estate.staging_host(), dd.TWIN_ENV)
        except (Exception, SystemExit) as e:
            say("  [!] settings for the test platform not compared (%s) - it keeps its own" % type(e).__name__)
    ok, info = flow.run(a.message or "ship %s" % time.strftime("%Y-%m-%d %H:%M"))
    if not ok:
        say("\n[X] %s" % info.get("error", "the pull request did not get through"))
        if info.get("url"):
            say("    Your work is safe on GitHub: %s" % info["url"])
            say("    Fix what is named above, then again: python ship.py")
        return 2
    agent = {"due": bool(a.autopilot), "asked": False}

    def check_agent() -> bool:
        """The apply agent lives on the twin: tested there after GitHub's gate and before production (11 Dec 2026)."""
        hr("STAGING GATE - AUTOPILOT   (deploy worker -> checks -> REBOOT -> checks)")
        twin = None
        try:
            twin = _twin_lock_take(a)
            if not _twin_lock_retake(a):
                return False
            apd.snapshot(say)
            good = apd.stage(say, reboot_test=not a.no_reboot)
        except (Exception, SystemExit) as e:
            say("  [X] %s: %s" % (type(e).__name__, str(e)[:200]))
            good = False
        finally:
            _twin_lock_release(twin or _TWIN["retaken"])
        say("\nAUTOPILOT GATE: %s" % ("GO" if good else "NO-GO"))
        if good:
            agent["due"] = False
            agent_is_live()
        return good

    def before_yes() -> bool:
        agent["asked"] = True
        try:
            dd.sync_env()                                # new settings arrive before the container that reads them starts
        except (Exception, SystemExit) as e:
            say("  [!] settings not compared (%s) - the server keeps its own" % type(e).__name__)
        return check_agent() if agent["due"] else True

    inputs = {"override_panel": "true"} if a.override_panel else None
    rc = flow.follow(info.get("merge_sha") or flow.current_sha(), before_yes if owner else None, inputs)
    if rc not in (0, flow.LIVE_NOT_CLEAN) or not owner:
        return rc
    # It IS on production: what this PC does after a release is due either way.
    if agent["due"] and not agent["asked"]:
        say("\n  GitHub did not stop for a yes, so the apply agent is tested now, after the site.")
        if not check_agent():
            rc = 1
    if a.autopilot and rc != 1 and not apd.worker_reached_production(say):
        say("\n[X] jobhw.org is live, but the apply agent has not reached it.")
        rc = 1
    flow.isolate_keys()
    try:
        import learned_sync
        learned_sync.push_baseline(say=say)
        learned_sync.mailboxes(say=say)
    except Exception as e:
        say("  [!] baseline resume not sent: %s: %s" % (type(e).__name__, str(e)[:120]))
    if rc == 0:
        say("\n[OK] RELEASED and VERIFIED: https://jobhw.org")
    elif rc == flow.LIVE_NOT_CLEAN:
        say("\n[!] RELEASED: https://jobhw.org runs the new version. A step AFTER it failed, named above.")
    return rc


def do_promote(tag, going_back=False) -> int:
    """pipeline.yml, on GitHub, while it holds the deploy lock."""
    sys.path.insert(0, os.path.join(HERE, "deploy", "pipeline"))
    import re

    import deploy_direct as dd
    import promote
    if not re.fullmatch(r"[0-9a-f]{12}", tag):
        say("  [X] %r is not an image tag (12 characters of a commit)" % tag[:40])
        return 2

    def ssh(script, timeout):
        try:
            r = subprocess.run(dd.SSH + [dd.TGT, "bash -s"], input=script.encode(), capture_output=True, timeout=timeout)
        except (OSError, subprocess.SubprocessError) as e:
            say("  [!] the server did not answer: %s" % type(e).__name__)
            return promote.NO_SERVER
        out = (r.stdout + r.stderr).decode("utf-8", "replace")
        say(out)
        if r.returncode == 255:                          # ssh's own code: the connection, not the script
            return promote.NO_SERVER
        return out if r.returncode == 0 else "FAILED " + re.sub(r"[A-Z]+_OK", "", out)          # half an answer is no yes, only a reason

    def verify():
        # An older image never equals this checkout, so going back is judged by the public site alone. Three looks: one
        # lost request from a runner far away must not take a good version off production.
        for n in range(3):
            if (_public_ok if going_back else do_verify)():
                return True
            if n < 2:
                time.sleep(15)
        return False
    return promote.go(tag, verify, ssh, going_back)


CVE_COUNT = r"""
import glob, json, os, re
for want in ("jhw-web", "ever-jobs"):
    fs = [p for p in glob.glob("/var/lib/cvewatch/reports/*.json") if re.search(r"(^|_)%s_" % want, os.path.basename(p))]
    if not fs:
        print("CVE %s not measured yet" % want)
        continue
    p = max(fs, key=os.path.getmtime)
    n = {}
    for r in json.load(open(p)).get("Results") or []:
        for v in r.get("Vulnerabilities") or []:
            n[v.get("Severity")] = n.get(v.get("Severity"), 0) + 1
    print("CVE %s critical=%d high=%d" % (want, n.get("CRITICAL", 0), n.get("HIGH", 0)))
"""


def _pages() -> list:
    """[(path, words)] of pages that did not answer with content. The list comes from the router itself."""
    import re
    import urllib.request
    sys.path.insert(0, os.path.join(HERE, "backend"))
    from app import hosts
    with open(os.path.join(HERE, "frontend", "src", "App.jsx"), encoding="utf-8") as fh:
        paths = sorted(set(re.findall(r'path="(/[^"*:]*)"', fh.read())))
    bad = []
    for p in paths:
        try:
            req = urllib.request.Request("https://%s%s" % (hosts.CANONICAL, p), headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"})
            with urllib.request.urlopen(req, timeout=25) as r:
                n = len(r.read())
                if r.status != 200 or n < 200:
                    bad.append((p, "%s, %d bytes" % (r.status, n)))
        except Exception as e:
            bad.append((p, type(e).__name__))
    say("  pages: %d of %d answer with content" % (len(paths) - len(bad), len(paths)))
    return bad if paths else [("App.jsx", "no page was found in the router")]


def aftercare() -> int:
    """pipeline.yml, after production said LIVE. The server-wide work (backups off the server, CVE repair) stays in herkos.net."""
    import deploy_direct as dd
    say("  safe point: %s" % tag_known_good())
    bad = _pages()
    for p, words in bad:
        say("  [!] TO REPAIR: the page %s (%s)" % (p, words))
    try:
        r = subprocess.run(dd.SSH + [dd.TGT, "python3 -"], input=CVE_COUNT.encode(), capture_output=True, timeout=60)
        lines = [ln[4:] for ln in r.stdout.decode("utf-8", "replace").splitlines() if ln.startswith("CVE ")]
    except (OSError, subprocess.SubprocessError):
        lines = []
    for ln in lines or ["security findings: could not be read"]:
        say("  %s" % ln)
        if "critical=" in ln and "critical=0 " not in ln:
            say("  [!] TO REPAIR: a CRITICAL finding in %s - herkos.net's critfix repairs it" % ln.split()[0])
    try:                                     # one real question to the paid web search: a refusal is seen here, not after 200 jobs
        r = subprocess.run(dd.SSH + [dd.TGT, "docker exec jhw-web python -m app.people_search"], capture_output=True, timeout=150)
        got = [ln[7:] for ln in r.stdout.decode("utf-8", "replace").splitlines() if ln.startswith("SEARCH ")]
    except (OSError, subprocess.SubprocessError):
        got = []
    word = got[-1] if got else "could not be asked"
    say("  web search for people: %s" % word if word.startswith("works") else "  [!] TO REPAIR: web search for people: %s" % word)
    say("  DONE")
    return 0


# ============================================================================ main
def main() -> int:
    ap = argparse.ArgumentParser(
        description="Release JobHuntWOW. ONE command; the flags narrow it, they never split it.")
    ap.add_argument("--test", action="store_true", help="stop after the tests")
    ap.add_argument("--no-stage", action="store_true", help="skip the staging gate (say so out loud)")
    ap.add_argument("--no-reboot", action="store_true", help="staging gate without the reboot test")
    ap.add_argument("--autopilot", action="store_true",
                    help="deploy + gate the 24/7 qualify-and-apply worker on the staging twin BEFORE production; the release is confirmed only when the worker reaches jobhw.org")
    ap.add_argument("--override-panel", action="store_true",
                    help="promote a GREEN gate even if the review panel dissents (sets OVERRIDE_PANEL=1)")
    ap.add_argument("--rollback", nargs="?", const="last-known-good", default=None,
                    metavar="TAG", help="reset to last-known-good (or TAG) and redeploy it")
    ap.add_argument("-m", "--message", default="", help="commit message")
    ap.add_argument("--direct", action="store_true", help="EMERGENCY, GitHub is down: this PC deploys")
    ap.add_argument("--no-local-tests", action="store_true", help="GitHub runs the same tests before the merge")
    ap.add_argument("--canary", nargs="?", const="report", metavar="N|report|off", help="try the kept browser sessions on the next N jobs and compare")
    ap.add_argument("--add-developer", metavar="LOGIN", help="invite a GitHub user to this repository")
    ap.add_argument("--promote", metavar="TAG", help="(pipeline) deploy this scanned image, go back if it fails")
    ap.add_argument("--going-back", action="store_true", help="(pipeline) TAG is an older version on purpose")
    ap.add_argument("--aftercare", action="store_true", help="(pipeline) after production said LIVE")
    ap.add_argument("--fix-ci-key", action="store_true",
                    help="authorize the CI deploy key on every droplet, prove it, and write it "
                         "into every secret scope - then ship normally")
    a = ap.parse_args()

    if a.promote:
        return do_promote(a.promote.strip(), a.going_back)
    if a.aftercare:
        return aftercare()
    if a.canary:
        import autopilot_deploy
        return autopilot_deploy.canary(a.canary, say)
    if a.add_developer:
        return _flow().add_developer(a.add_developer)
    if a.rollback:
        return do_rollback(a.rollback)
    if (a.no_stage or a.no_reboot) and not (a.direct or a.test):
        say("[X] --no-stage and --no-reboot belong to the emergency road: python ship.py --direct --no-stage")
        return 2

    if a.fix_ci_key:
        # THE SIBLING'S BLOCK, same order and same reasons. ci_key.py here IS cybergod.ai's file
        # (one line of delta: the repository), so the mechanism, the key and the failure modes are
        # the ones already paid for there.
        import ci_key
        say("\n" + "-" * 74)
        say("  CI DEPLOY KEY - prove it, then set the secret from it")
        say("-" * 74)
        kp = ci_key.find_key()
        # ALWAYS RE-AUTHORIZE, never infer the droplet's state from this laptop's own login:
        # check() proves THIS MACHINE can log in, which says nothing about whether the runner's
        # public half is still in the droplet's authorized_keys. Idempotent by construction.
        if kp and ci_key.parses(kp)[0] is True:
            _ok, rows = ci_key.authorize_everywhere(kp)
            for label, _host, row_ok, detail in rows:
                say("  %s authz: %-10s %s" % ("[ok]" if row_ok else "[X] ", label, detail))
        ok_key = bool(kp) and ci_key.check(kp)
        if not ok_key:
            if not kp:
                say("  no private key found in %s" % ", ".join(ci_key.CANDIDATES))
            # Authorize before minting: rotating a working credential to repair one missing line
            # in an authorized_keys file is a far bigger act than the fault.
            ok_key, kp = ci_key.ensure_usable(kp)
        if not ok_key:
            say("\n  [X] no key could be made usable by GitHub Actions. The secret was NOT")
            say("      touched and nothing was shipped.")
            return 2
        scopes = ci_key.scopes()
        if scopes:
            say("  %s is defined in: %s" % (ci_key.SECRET, ", ".join(sc for sc, _ in scopes)))
            say("  (GitHub: the LOWEST level wins -> %s)" % scopes[-1][0])
        else:
            say("  scopes could not be read from GitHub - writing every scope the workflows use")
        ok_push, details = ci_key.push_everywhere(kp)
        for label, pok, d in details:
            say("  %s %-22s %s" % ("[ok]" if pok else "[X] ", label, d))
        if not ok_push:
            return 2
        say("  continuing with the normal ship.")

    # SAY WHAT THIS DEPLOY CARRIES THAT THE LIVE SITE DOES NOT, before anything else. "I do not see
    # the feature on the page" and "that feature has not been deployed yet" look identical from a
    # browser, and only this command can tell them apart.
    say(unshipped_summary())

    if not (a.test or a.direct):
        his_resumes_first()
    if not (a.test or a.direct) and not search_works():       # first: it takes a minute, the tests take six; and it writes a file the tests must see
        return 2
    if a.no_local_tests and not (a.test or a.direct):
        say("  tests: not here (--no-local-tests). GitHub runs the same ones and merges nothing red.")
    elif not (do_tests() if a.test else tested()):
        say("\n[X] TESTS FAILED - nothing was committed, pushed or deployed.")
        return 1
    if a.test:
        say("\n[OK] tests only (--test). Nothing was deployed.")
        return 0

    if agent_needs_deploy(a):
        a.autopilot = True
        say("\n  Electronic (agent/) changed since it was last deployed - it ships with this release, no flag needed.")

    # KEYS HE GIVES ONCE (2026-12-12): his Jev key, and with --autopilot the Tailscale auth key - asked
    # here, on his console only, proved before they are written to the gitignored .env (keyprompt.py).
    # Before the deploy, so THIS ship already carries them. Never fatal: a skipped key is a feature off.
    try:
        import keyprompt
        if keyprompt.interactive():
            keyprompt.ask_all(autopilot=bool(getattr(a, "autopilot", False)), say=say)
    except Exception as e:
        say("  [!] key prompt failed: %s: %s - continuing without it" % (type(e).__name__, str(e)[:120]))

    # candidate.md IS KEPT UP TO DATE (2026-12-12, his order): every answer the autopilot learned (his
    # Telegram answers, answers a site accepted) is merged into `## learned_answers` - BEFORE the commit,
    # so the file in git and on the twin is the current one. Never fatal (learned_sync.py).
    try:
        import learned_sync
        say("\n" + "-" * 74 + "\n  candidate.md - merging the answers the autopilot learned\n" + "-" * 74)
        learned_sync.sync(say=say)
        # ...and ONE TO ONE with his baseline resume (work_experience, certifications) - before the commit
        learned_sync.sync_candidate_from_baseline(say=say)
        if os.environ.get("SHIP_GATES_OFFLINE") != "1":
            learned_sync.sync_documents(say=say)
    except Exception as e:
        say("  [!] learned answers not merged: %s: %s" % (type(e).__name__, str(e)[:120]))
    if not a.autopilot and agent_needs_deploy(a):
        a.autopilot = True                # his files just changed: Electronic reads them on the twin
        say("  your files changed - Electronic ships with this release")

    if not a.direct:
        return do_road(a)
    say("\n  [!] --direct: this PC deploys. GitHub sees the commit marked %s and does not deploy it again." % DIRECT_MARK)

    # THE TWIN'S LOCK, BEFORE THE PUSH (2026-12-12). The push starts GitHub's pipeline, whose staging
    # job ALSO deploys and REBOOTS the twin. Without one lock for both, this ship's reboot cut the
    # pipeline's pre-reboot pass (21:21:46, ssh rc=255) and the other way round. Taken before the
    # push so the pipeline always finds it held and WAITS; released after the last twin check.
    twin = _twin_lock_take(a)
    try:
        return _ship_rest(a)
    finally:
        _twin_lock_release(twin or _TWIN["retaken"])


_TWIN = {"pending": False, "retaken": None}
_LOCK_RETRIES = int(os.environ.get("SHIP_TWIN_LOCK_RETRIES", "3"))
_LOCK_RETRY_S = int(os.environ.get("SHIP_TWIN_LOCK_RETRY_S", "15"))


def _twin_lock_retake(a) -> bool:
    """The lock could not be checked before the push: take it NOW, before this ship touches the
    twin. The pipeline needs minutes (gate, build, scan) to reach its staging job, so asking again
    here wins the race; if the pipeline got there first, WAIT for it. False = do not touch the twin."""
    if not _TWIN["pending"]:
        return True
    _TWIN["pending"] = False
    try:
        _TWIN["retaken"] = _twin_lock_take(a)
    except SystemExit as e:
        say(str(e).replace("nothing was pushed or deployed", "the commit is pushed, nothing was deployed"))
        return False
    return True


def _twin_lock_take(a):
    """(runner, owner) when held by us, else None. Never fatal: an unknown fails OPEN, out loud."""
    if a.no_stage or os.environ.get("SHIP_GATES_OFFLINE") == "1":
        return None                       # no twin touched, or a network-less gate run
    try:
        import estate
        import teamlock
        host = estate.staging_host()
        if not host or estate.twin_is_production():
            return None
        hr("2a/6  TWIN LOCK   (one release at a time may deploy + reboot the twin)")
        runner, owner = teamlock.runner_for(host), teamlock.who()
        ok, info = teamlock.wait_acquire(owner, runner, lock=teamlock.TWIN_LOCK,
                                         stale_s=teamlock.TWIN_STALE_S, wait_s=3600, say=say,
                                         own_takeover=True)
        # AN UNKNOWN IS RETRIED, AND IF IT STAYS UNKNOWN THE LOCK IS TAKEN AGAIN BEFORE THE FIRST TWIN
        # STEP (2026-12-20). One ssh rc=255 here failed OPEN, the push started the pipeline, the
        # pipeline took the lock nobody held and rebooted the twin under this ship's autopilot gate
        # (boot_id "CHANGED AGAIN") while this ship's reboot cut the pipeline's pre-reboot pass.
        n = 0
        while ok and info.get("RESULT") == "unknown" and n < _LOCK_RETRIES:
            n += 1
            say("  twin lock: unanswered - asking again in %ds (%d of %d)" % (_LOCK_RETRY_S, n, _LOCK_RETRIES))
            time.sleep(_LOCK_RETRY_S)
            ok, info = teamlock.wait_acquire(owner, runner, lock=teamlock.TWIN_LOCK,
                                             stale_s=teamlock.TWIN_STALE_S, wait_s=3600, say=say,
                                             own_takeover=True)
        if not ok:
            raise SystemExit("[X] the twin is busy with another release (%s) - nothing was pushed or "
                             "deployed; run again when it finishes" % info.get("HOLDER", "?"))
        if info.get("RESULT") == "unknown":
            _TWIN["pending"] = True
            say("  twin lock: still unanswered - it will be taken BEFORE the first step that touches the twin")
        return (runner, owner) if info.get("RESULT") == "acquired" else None
    except SystemExit:
        raise
    except Exception as e:
        say("  [!] twin lock not taken: %s: %s - continuing, failing OPEN" % (type(e).__name__, str(e)[:120]))
        return None


def _twin_lock_release(twin):
    if not twin:
        return
    try:
        import teamlock
        # RELEASE IS IDEMPOTENT (owner-checked rm), SO IT MAY RETRY. 2026-12-14 it came back
        # 'unknown' once and the lock sat there; say WHY, try again, and the next ship from this
        # machine takes its own lock over anyway (own_takeover).
        for n in range(3):
            info = teamlock.release(twin[1], twin[0], lock=teamlock.TWIN_LOCK)
            if info.get("RESULT") != "unknown":
                break
            say("  twin lock: release attempt %d unanswered (%s)%s" % (
                n + 1, (info.get("ERROR") or "no parseable reply")[:100],
                " - retrying in 10s" if n < 2 else ""))
            if n < 2:
                time.sleep(10)
        say("  twin lock: %s" % info.get("RESULT")
            + ("" if info.get("RESULT") != "unknown" else
               " - left in place; the next ship from THIS machine takes it over at once"))
    except Exception as e:
        say("  [!] twin lock not released: %s - it goes stale by itself" % type(e).__name__)


def _ship_rest(a):
    if not do_git(a.message or ("ship %s" % time.strftime("%Y-%m-%d %H:%M"))):
        return 1

    fp_before = pack_fingerprint()
    say("  shipped-file fingerprint: %s" % fp_before)

    if getattr(a, "autopilot", False):
        # THE TOKEN FIRST: jobhw.org must carry AUTOPILOT_TOKEN before the worker presents it, and
        # the website deploy below reads it from .env (sync_secrets.WANT).
        import autopilot_deploy as _apd
        _apd.ensure_token()
    if getattr(a, "override_panel", False):
        os.environ["OVERRIDE_PANEL"] = "1"
        say("\n[!] --override-panel: a panel halt will NOT stop a green gate this run. The deterministic")
        say("    checks still decide; a failed check still refuses the release.")
    if a.no_stage:
        say("\n[!] STAGING GATE SKIPPED (--no-stage). This change is going to production")
        say("    UNVALIDATED: no health checks ran, it was never rebooted, and no panel read it.")
    else:
        if not _twin_lock_retake(a):
            return 2
        # THE EVIDENCE FIRST: a stuck worker is erased by this ship's own reboot (2026-12-12).
        if os.environ.get("SHIP_GATES_OFFLINE") != "1":
            import autopilot_deploy as _apd0
            _apd0.snapshot(say)
        gate_res, digest = do_stage(reboot_test=not a.no_reboot)
        say("\n" + (digest or "").rstrip())
        say("\nSTAGING GATE: %s" % gate_res)
        if gate_res == "NO-GO":
            say("\n[X] REFUSING TO PROMOTE. Nothing on production was touched.")
            say("    Either a deterministic check failed, or every check passed and the panel HALTED it")
            say("    (>= 2 reviewers dissent incl. >= 1 NO-GO - see PANEL RULE above). For a panel halt,")
            say("    read their reasons - twice that has meant a CHECK IS LYING - then, to promote anyway:")
            say("        python ship.py --override-panel")
            return 2
        if gate_res == "SKIP":
            say("\n[!] The staging gate did not run. Continuing to production UNVALIDATED.")
    if getattr(a, "autopilot", False):
        # THE WORKER IS PART OF THE RELEASE, SO IT IS GATED LIKE THE REST OF IT (2026-12-11). It used
        # to be deployed AFTER production was released - the operator: "why do we deploy anything
        # after all our tests and checks?" Now it is deployed to the twin, checked, rebooted and
        # checked again HERE, and a red result means production is never touched.
        hr("3b/6  STAGING GATE - AUTOPILOT   (deploy worker -> checks -> REBOOT -> checks)")
        import autopilot_deploy as _apd
        if a.no_stage:
            say("\n[X] --autopilot needs the staging gate: the worker LIVES on the twin. Nothing was deployed.")
            return 2
        if not _apd.stage(say, reboot_test=not a.no_reboot):
            say("\nAUTOPILOT GATE: NO-GO")
            say("\n[X] REFUSING TO PROMOTE. Nothing on production was touched. The failing check is")
            say("    named above with the twin's own evidence.")
            return 2
        say("\nAUTOPILOT GATE: GO")
        agent_is_live()

    fp_after = pack_fingerprint()
    if fp_after != fp_before:
        say("\n[X] THE SOURCE CHANGED MID-FLIGHT: %s -> %s" % (fp_before, fp_after))
        say("    Staging validated one artefact and production would receive a different one, which")
        say("    makes the green staging run meaningless. Commit the change and re-run.")
        return 2

    with _deploy_lock() as got:
        if not got:
            say("\n[X] another release holds the server. Nothing on production was touched; run it again later.")
            return 2
        if not do_deploy():
            say("\n[X] DEPLOY FAILED. No safe-point tag was written.")
            return 1
        verified = do_verify()
    if not verified:
        # NEVER PRINT DONE ON A PATH WHERE A SUB-STEP RETURNED NON-ZERO.
        say("\n[X] VERIFY FAILED - the deploy is NOT confirmed and no safe point was tagged.")
        say("    Next:  python jhw.py diagnose")
        return 1
    if getattr(a, "autopilot", False):
        say("  -- autopilot: the twin's worker must now reach the released jobhw.org --")
        import autopilot_deploy as _apd
        if not _apd.worker_reached_production(say):
            say("\n[X] VERIFY FAILED - jobhw.org is deployed but the autopilot worker never reached it, so")
            say("    this release is NOT confirmed and no safe point was tagged.")
            return 1
    # HIS BASELINE RESUME FOR EVERY JOB (2026-12-20): agent/userdata/baseline_resume.* (gitignored) -> jobhw.org,
    # AFTER the verified deploy (the route is new in a release), only when it changed; never fails the release.
    if os.environ.get("SHIP_GATES_OFFLINE") != "1":
        try:
            import learned_sync as _ls2
            _ls2.push_baseline(say=say)
            _ls2.mailboxes(say=say)
        except Exception as e:
            say("  [!] baseline resume not sent: %s: %s" % (type(e).__name__, str(e)[:120]))
    tag_known_good()
    # THE BANNER NAMES THE HOST THAT WAS ACTUALLY VERIFIED. It said jobhuntwow.com while
    # _public_ok() probed jobhw.org - the one line the operator reads, naming a domain the
    # company no longer owns (class 26).
    import sys as _s3
    _s3.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend"))
    from app import hosts as _h3
    say("\n[OK] RELEASED and VERIFIED: https://%s  (fingerprint %s)" % (_h3.CANONICAL, fp_after))
    return 0


if __name__ == "__main__":
    # EVERY RUN IS SAVED AND SENT (2026-12-20): release-logs/ship-*.log, emailed + sent to Telegram.
    import release_log
    sys.exit(release_log.wrap(main, sys.argv[1:], os.path.abspath(__file__)))
