#!/usr/bin/env python3
"""test_gate_integrity.py - the gate must not be able to LIE. These are checks about the CHECKS.

    python3 tests/test_gate_integrity.py

NO NETWORK, NO DROPLET, NO API KEY, NO pytest. Everything is either a pure function, a stubbed
subprocess, or a property of the RENDERED remote script.

Every rule here exists because a green gate once lied somewhere:
  1  the rendered shell PARSES (and `bash -n` too, when bash exists on this machine)
  2  no branch may score an UNKNOWN answer as a PASS - one `*) chk ... yes` wildcard took a real
     NO-GO to "33/33 green"
  3  EXPECTED and the script cannot drift apart, in either direction
  4  page routes are probed with a BROWSER user agent
  5  the run must reach a terminal SENTINEL, and the ssh return code is never discarded
  6  the CHECK| protocol has exactly ONE emitter, and its runaway guard sits far above real details
  7  the embedded verdict helper compiles, and its names are declared
  8  the PANEL CANNOT SET THE GATE: the gate is recomputed from the checks after the panel answers
  9  the twin is configured BY DEFAULT; switching it off is deliberate and loud
 10  the reboot test cannot pass without a reboot
 11  ship.py refuses to promote on NO-GO, and calls the gate BEFORE the deploy
 12  ship.py does not reimplement the deploy, and never publishes a port or removes orphans
 13  engine_is_current fails CLOSED when it cannot read its subject

Source assertions strip COMMENTS first. A check that matches its own explanatory comment cannot
fail; that mistake has been made four separate times in the sibling project.

THE EXIT GATE IS THE LAST STATEMENT IN THIS FILE.
"""
import ast
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
SG = os.path.join(ROOT, "deploy", "stagegate")
sys.path.insert(0, SG)
sys.path.insert(0, ROOT)

import gate      # noqa: E402
import quorum    # noqa: E402

RUN = [0]
FAILS = []


def _code_only(src):
    """Strip # comments before grepping. A check that matches its own explanatory comment cannot
    fail -- this repository family has been caught by that four separate times."""
    return "\n".join(ln.split("#")[0] for ln in src.splitlines())


def check(cond, what):
    RUN[0] += 1
    print("  %s  %s" % ("ok  " if cond else "FAIL", what))
    if not cond:
        FAILS.append(what)


def nocomments(src, hash_comments=True):
    """Strip comments so a rule cannot be satisfied by the prose that explains it."""
    out = []
    for ln in src.splitlines():
        s = ln.strip()
        if hash_comments and s.startswith("#"):
            continue
        out.append(ln)
    return "\n".join(out)


def heredoc_balance(script):
    r"""Every heredoc opened must be closed. Returns a list of complaints.

    THIS IS DELIBERATELY THE ONLY STRUCTURAL PROPERTY CHECKED IN PURE PYTHON, and the first version
    of this function is why. It also counted quote parity per line and if/fi, case/esac, do/done
    keywords - and it FAILED SIX TIMES on a script `bash -n` calls clean:
      * an apostrophe inside a COMMENT ("docker's OWN healthcheck") is odd-but-fine;
      * a comment quoting a phrase across two lines is odd-but-fine;
      * `sed -n 's/..."\([^"]*\)".../\1/p'` is odd-but-fine;
      * a backslash line continuation splits a quoted string across lines, legally;
      * `if [ x ]; then a; else b; fi` puts `fi` at the END of the line, so a line-anchored `fi`
        counter reads +1 forever.
    Shell needs a real lexer, and a checker that false-positives on a correct file is worse than no
    checker: it trains you to ignore it. An UNTERMINATED HEREDOC, by contrast, is unambiguous and is
    the failure that silently swallows the rest of a script - so that is what is checked here, and
    `bash -n` below is the real syntax check whenever bash exists on this machine.
    """
    bad, heredoc = [], None
    for i, ln in enumerate(script.splitlines(), 1):
        if heredoc:
            if ln.strip() == heredoc:
                heredoc = None
            continue
        m = re.search(r"<<-?'([A-Za-z0-9_]+)'|<<-?\"([A-Za-z0-9_]+)\"|<<-?([A-Za-z0-9_]+)\s*$", ln)
        if m:
            heredoc = m.group(1) or m.group(2) or m.group(3)
    if heredoc:
        bad.append("unterminated heredoc: %s" % heredoc)
    return bad


HEALTH = gate.health_script()
PROV = gate.provision_script()
GATE_SRC = io.open(os.path.join(SG, "gate.py"), encoding="utf-8").read()
QUORUM_SRC = io.open(os.path.join(SG, "quorum.py"), encoding="utf-8").read()
SHIP_SRC = io.open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()

# ============================================================== 1  the rendered shell parses
print("\n[1] the rendered remote scripts are structurally sound")
for name, sc in (("health", HEALTH), ("provision", PROV),
                 ("verdict-shipper+health", gate.ship_verdict_py() + HEALTH)):
    bad = heredoc_balance(sc)
    check(not bad, "%s: every heredoc is closed (%s)" % (name, "; ".join(bad) or "balanced"))
check(bool(heredoc_balance("cat > f <<'EOF'\nline\n")),
      "NEGATIVE: an unterminated heredoc IS detected (the one structural fault that silently "
      "swallows the rest of a script)")

def _bash_n(script):
    """Syntax-check a script by piping it to `bash -n` on STDIN, never via a PATH.

    THE DEFECT THIS FIXES, seen on the operator's machine:
        /bin/bash: C:UsersferanAppDataLocalTemptmpv9srpgars.sh: No such file or directory
    The scripts were valid the whole time. The harness wrote a temp file and passed its PATH, and
    the bash on a Windows box cannot resolve a Windows drive path -- the backslashes are eaten and
    it gets `C:UsersferanAppData...`, exit 127. So the ONE real syntax check in this file has been
    reporting a false failure on the only machine that runs it, which is worse than not having it:
    a check that fails on working code trains you to ignore it.

    stdin has no path to mangle, so it behaves identically everywhere. BYTES, not text: Python's
    text mode on Windows rewrites every \\n into \\r\\n and bash then chokes on the \\r -- the same
    CRLF trap already recorded for the ssh payloads and for `git archive`.

    (The sibling repo hit and fixed this exact thing in tests/test_decommission.py. It was never
    carried across. Same rule, both projects: a check that cannot run on the invoking platform is
    not a check.)
    """
    r = subprocess.run(["bash", "-n"], input=script.encode("utf-8"),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return r.returncode, r.stderr.decode("utf-8", "replace")


if shutil.which("bash"):
    for name, sc in (("health", gate.ship_verdict_py() + HEALTH), ("provision", PROV),
                     ("daemon", gate.DAEMON), ("daemon-prev", gate.DAEMON_PREV)):
        rc, err = _bash_n(sc)
        check(rc == 0, "%s: bash -n says the shell is valid (%s)"
              % (name, (err or "clean").strip()[:150]))
    rc, _err = _bash_n("if true; then\n  echo x\n")
    check(rc != 0,
          "NEGATIVE: bash -n rejects an unbalanced script, so the two passes above are real")
else:
    check(True, "[!] bash is NOT on this machine, so `bash -n` DID NOT RUN this time. Only the "
                "heredoc check above ran. Saying so beats implying a syntax check happened.")

# ============================================================== 2  no wildcard scores a pass
print("\n[2] no branch may score an UNKNOWN answer as a PASS")
wild = []
for i, ln in enumerate(HEALTH.splitlines(), 1):
    s = ln.strip()
    if s.startswith("*)") and re.search(r"\bchk\s+\S+\s+yes\b", s):
        wild.append("line %d: %s" % (i, s[:90]))
check(not wild, "no `*) chk <name> yes` catch-all in the health script (%s)"
      % ("; ".join(wild) or "none"))
cases = re.findall(r"^\s*\*\)\s*chk\s+(\S+)\s+(yes|no)", HEALTH, re.M)
check(cases and all(v == "no" for _, v in cases),
      "every case fallback arm scores NO (%d fallback arm(s): %s)"
      % (len(cases), ", ".join("%s=%s" % c for c in cases)))
# THE MUTATION IS BUILT FROM WHAT THE SCRIPT ACTUALLY CONTAINS, not from one check's name. It
# named `no_published_ports`, and the day that check stopped being a `case` (it now asks docker
# for the bindings instead of matching four string spellings) the mutation became a no-op and the
# negative test reported a detector that had detected nothing. A mutation that changes nothing
# proves nothing - so take the first REAL fallback arm and flip that one.
_arms = re.findall(r"^\s*\*\)\s*chk\s+(\S+)\s+no\b", HEALTH, re.M)
check(bool(_arms), "the script still HAS a case fallback arm to mutate (%d found)" % len(_arms))
# ...and SUBSTITUTED BY REGEX, because the real arms are column-aligned with runs of spaces
# (`*)        chk container_healthy no`). A literal built with single spaces matched nothing and
# the "mutation" silently left the script untouched - the second way this same line measured
# nothing today. The assertion below that `mutant != HEALTH` is what caught both.
mutant = (re.sub(r"(^\s*\*\)\s*chk\s+%s\s+)no\b" % re.escape(_arms[0]), r"\1yes",
                 HEALTH, count=1, flags=re.M) if _arms else HEALTH)
check(_arms and mutant != HEALTH and any(
    ln.strip().startswith("*)") and re.search(r"\bchk\s+\S+\s+yes\b", ln)
    for ln in mutant.splitlines()),
    "NEGATIVE: the wildcard detector finds a reintroduced `*) chk ... yes` (mutated %s)"
    % (_arms[0] if _arms else "nothing"))

# ============================================================== 3  EXPECTED cannot drift
print("\n[3] EXPECTED and the script cannot drift apart")


def emitted_names(health, verdict_py):
    shell = set(re.findall(r"\bchk\s+([a-z0-9_]+)\s+(?:yes|no)\b", health))
    py = set(re.findall(r'^\s*out\("([a-z0-9_]+)"', verdict_py, re.M))
    for grp in re.findall(r"for n in \(([^)]*)\)", verdict_py):
        py |= {x.strip().strip('"').strip("'") for x in grp.split(",") if x.strip()}
    return {x for x in (shell | py) if x}


emit = emitted_names(HEALTH, gate.VERDICT_PY)
exp = set(gate.EXPECTED)
check(emit == exp, "every emitted name is EXPECTED and every EXPECTED name is emitted "
                   "(%d names; missing=%s extra=%s)"
      % (len(exp), sorted(exp - emit) or "-", sorted(emit - exp) or "-"))
check(len(gate.EXPECTED) == len(set(gate.EXPECTED)), "EXPECTED has no duplicate names")
check(len(gate.EXPECTED) >= 15, "at least 15 deterministic checks (%d) - a panel with thin "
                                "evidence produces confident nonsense" % len(gate.EXPECTED))
drifted = HEALTH + '\nchk brand_new_check yes "added without declaring it"\n'
check(emitted_names(drifted, gate.VERDICT_PY) != exp,
      "NEGATIVE: adding a chk line without declaring it in EXPECTED is caught")
check(emitted_names(HEALTH, gate.VERDICT_PY) - {"disk"} != exp,
      "NEGATIVE: removing a name from the emitted set is caught")
for n in ("engine_fresh", "api_auth", "app_served", "chat_stream_delivers", "job_completes",
          "container_running", "restart_count"):
    check(n in exp, "the check that transfers directly from the sibling design is present: %s" % n)

# ============================================================== 4  browser user agent
print("\n[4] page routes are probed with a BROWSER user agent")
check("Mozilla/5.0" in HEALTH and "UA='Mozilla" in HEALTH, "a browser UA is defined")
PAGE_ROUTES = ("http://127.0.0.1:8000/", "http://127.0.0.1:8000/login")
for route in PAGE_ROUTES:
    pat = re.compile(re.escape(route) + r"(?=[\s>)\'\"]|$)")
    hits = [ln for ln in HEALTH.splitlines() if pat.search(ln) and "curl" in ln]
    check(bool(hits) and all('-A "$UA"' in h for h in hits),
          "all %d curl(s) to the PAGE route %s carry -A \"$UA\" (a curl-shaped UA gets the 404 a bot "
          "gate exists to return, and the check would then record a broken app)"
          % (len(hits), route))
_api = [ln for ln in HEALTH.splitlines() if "127.0.0.1:8000/api/" in ln and "curl" in ln]
check(len(_api) >= 4, "the API routes are probed too (%d curl(s)) - they need no browser UA, which "
                      "is why the rule above is scoped to page routes" % len(_api))

# ============================================================== 5  sentinel + rc
print("\n[5] the run must reach a terminal sentinel, and the ssh rc is never discarded")
check(HEALTH.rstrip().endswith('echo "#### HEALTH_END"'),
      "the health script's LAST statement is the terminal sentinel")
g = nocomments(GATE_SRC)
check('"#### HEALTH_END" not in out' in g and '"#### HEALTH_END" not in out2' in g,
      "BOTH passes assert the sentinel - partial ssh output is never counted as a complete run")
check(g.count("out, err, rc = ssh_script(ship_verdict_py() + health_script()") >= 1
      and "rc=%s" in g,
      "the ssh return code is captured and printed into the failure detail")
check("health_run_complete" in g, "a cut-short run produces a NAMED failing check")

# ============================================================== 6  one emitter, sane guard
# ---- 5b. A PASS DETAIL MUST NOT CARRY FAILURE VOCABULARY -------------------------------------
# The demoter is right and stays: a check that says PASS while its detail describes a failure is a
# defect in the check. But it reads the WORDS, so an honest limitation written with the wrong noun
# gets demoted too - "a semantically broken script would still pass" and "random password, never
# printed" both turned green checks red on the 8 Dec run, and each cost a full staging cycle plus
# a reboot to discover. The demotion belongs where it is; what was missing is finding out HERE,
# in a suite that runs in seconds, rather than on the twin six minutes in.
# DERIVED from the script, through the gate's OWN self_contradictory() - never a second copy of
# the word list.
print("\n[5b] a PASS detail must survive the gate's own self-contradiction demoter")
_pass_details = re.findall(r'chk\s+(\w+)\s+yes\s+"([^"]*)"', HEALTH)
check(len(_pass_details) >= 10,
      "the PASS details were found at all (%d) - otherwise the next assertion is vacuous"
      % len(_pass_details))
_demoted = [(n, gate.self_contradictory({"ok": True, "detail": d})) for n, d in _pass_details]
_demoted = [(n, w) for n, w in _demoted if w]
check(not _demoted,
      "no PASS detail trips the demoter (%s)"
      % ("; ".join("%s: %s" % (n, w) for n, w in _demoted)
         or "all %d clean" % len(_pass_details)))
_mut = gate.self_contradictory({"ok": True, "detail": "everything is fine and nothing is broken"})
check(bool(_mut),
      "NEGATIVE: the demoter still catches failure vocabulary in a PASS detail (%s)" % _mut)

print("\n[6] the CHECK| protocol: one emitter, newline/pipe squashed, runaway guard far above real")
check(HEALTH.count("printf 'CHECK|") == 1,
      "exactly ONE emitter of the protocol in the whole script (%d)" % HEALTH.count("printf 'CHECK|"))
m = re.search(r"tr '\\n\|' '  '.*cut -c1-(\d+)", HEALTH)
check(bool(m), "the emitter squashes newlines AND pipes before printing")
check(m and int(m.group(1)) >= 1000,
      "the runaway guard is >= 1000 chars (%s) - the sibling had it at 200 and silently amputated "
      "every long detail AT SOURCE for weeks" % (m.group(1) if m else "absent"))
check("out(name, ok, detail)" in gate.VERDICT_PY and '.replace("|", " ")' in gate.VERDICT_PY,
      "the python helper squashes pipes too, because its text becomes a CHECK| field")

# ============================================================== 7  the embedded helper
print("\n[7] the embedded verdict helper")
try:
    compile(gate.VERDICT_PY, "jhw_verdict.py", "exec")
    check(True, "VERDICT_PY compiles")
except SyntaxError as e:
    check(False, "VERDICT_PY does not compile: %s" % e)
check('"""' not in gate.VERDICT_PY,
      "VERDICT_PY contains no triple quote (one there terminates gate.py's own r-string - it did)")
check("py_compile /tmp/jhw_verdict.py" in gate.ship_verdict_py(),
      "the droplet compiles the helper before use, so a broken helper says so instead of printing "
      "nothing and losing three checks to 'missing evidence'")

# ============================================================== 8  the panel cannot set the gate
print("\n[8] the PANEL CANNOT SET THE GATE")
run_src = nocomments(g[g.index("def run(reboot_test"):])
i_panel = run_src.index("ask_panel(")
i_gate = run_src.index("quorum.gate_from_checks(")
i_set = run_src.index('verdict["gate"] = gate')
check(i_panel < i_gate < i_set,
      "run() asks the panel, THEN recomputes the gate from the checks, THEN overwrites whatever the "
      "panel claimed (order: ask=%d recompute=%d overwrite=%d)" % (i_panel, i_gate, i_set))
check("advisory" in run_src.lower() or "advisory" in g.lower(),
      "the code says out loud that the panel is advisory")
q = nocomments(QUORUM_SRC)
check("def gate_from_checks" in q and "def decide_from_verdict" in q,
      "the rule lives in ONE place and is imported by the caller, not duplicated")
check(quorum.tuning_is_wired() is False,
      "the panel is wired to tune NOTHING (section 7.2 step 5 is not earned yet)")
check("BOUNDS = {}" in q, "BOUNDS is committed and empty; adding a key is a reviewable diff")

# ============================================================== 9  unconfigured host SKIPS loudly
print("\n[9] the twin is configured BY DEFAULT, and can only be switched off deliberately")
# DOCTRINE CORRECTED 2026-12-08, and the old reasoning is kept here because deleting it loses WHY.
#
#   WAS: "there is NO hardcoded staging IP - the host is a parameter or it does not exist", and
#        "an unset JHW_STAGING_HOST returns SKIP". The intent was good - no surprise droplet, and
#        a gate that cannot run must say so rather than pass.
#   WHY IT WAS WRONG: it made the UNSET state the common state, so the gate printed SKIP on every
#        machine that had not exported the variable and every release shipped UNVALIDATED. It said
#        so out loud, which is why this was a known gap rather than a silent one - but a safety
#        net that is off by default on every machine is a note, not a net. The twin is paid for,
#        same size/image/region as production on purpose, and it has exactly one address.
#   NOW: estate.py is the ONE HOME for both addresses (an IP is not a credential; the key that
#        opens it is, and that is never in git). "" is reachable only by TYPING the off switch.
#
# What is still asserted from the old rule: gate.py itself holds no address, and a gate that is
# switched off must say plainly that nothing was validated and must touch no droplet.
check(not re.search(r'JHW_STAGING_HOST"\s*,\s*"\d', GATE_SRC) and
      not re.search(r"^STAGING\s*=\s*[\"']\d", GATE_SRC, re.M),
      "gate.py still holds NO address of its own - estate.py is the one home")
check("import estate" in GATE_SRC and "estate.staging_host()" in GATE_SRC,
      "...and it reads that one home rather than the environment directly")

import estate as _estate

_keep = {n: os.environ.pop(n, None) for n in ("JHW_STAGING_HOST", "STAGING_HOST")}
try:
    check(gate.staging_host() == _estate.STAGING,
          "an UNSET environment now yields the committed twin (%s), not '' - every release is "
          "validated by default" % _estate.STAGING)
except Exception as e:                                   # pragma: no cover
    check(False, "staging_host() raised with an unset environment: %r" % e)
finally:
    for _n, _v in _keep.items():
        if _v is not None:
            os.environ[_n] = _v

_old_ssh, _old_env = gate.ssh_script, os.environ.get("JHW_STAGING_HOST")
os.environ["JHW_STAGING_HOST"] = "none"


def _boom(*a, **k):
    raise AssertionError("a gate that was switched off must not touch any droplet")


gate.ssh_script = _boom
try:
    res, digest = gate.run()
    check(res == "SKIP", "switching it OFF returns SKIP, not GO and not NO-GO (%r)" % res)
    check("NOT CONFIGURED" in digest and "JHW_STAGING_HOST" in digest,
          "the SKIP prints the ONE line that re-enables it")
    check("SKIP, not a pass" in digest,
          "the SKIP states plainly that nothing was validated - a check that cannot run must say so")
except AssertionError as e:
    check(False, "the switched-off gate reached out anyway: %s" % e)
finally:
    gate.ssh_script = _old_ssh
    os.environ.pop("JHW_STAGING_HOST", None)
    if _old_env is not None:
        os.environ["JHW_STAGING_HOST"] = _old_env

# A GATE THAT REBOOTS PRODUCTION IS AN OUTAGE WITH A VERDICT ATTACHED.
_old_env = os.environ.get("JHW_STAGING_HOST")
os.environ["JHW_STAGING_HOST"] = _estate.PRODUCTION
gate.ssh_script = _boom
try:
    res, digest = gate.run()
    check(res == "NO-GO", "pointing the twin at PRODUCTION is refused (%r)" % res)
    check(_estate.PRODUCTION in digest and "REBOOTS" in digest,
          "...and the refusal names the address and says why")
except AssertionError as e:
    check(False, "it tried to reboot production: %s" % e)
finally:
    gate.ssh_script = _old_ssh
    os.environ.pop("JHW_STAGING_HOST", None)
    if _old_env is not None:
        os.environ["JHW_STAGING_HOST"] = _old_env

# ============================================================== 10  the reboot test needs a reboot
print("\n[10] the reboot test cannot pass without a reboot")
_ob = gate.boot_id
try:
    gate.boot_id = lambda host="", quiet=False: ["SAME-BOOT-ID", "6.8.0-1", "999"]
    import time as _t
    _os_sleep = _t.sleep
    _t.sleep = lambda *_a: None
    got = gate.wait_for_reboot("203.0.113.9", ["SAME-BOOT-ID", "6.8.0-1", "10"], timeout=1)
    check(got == (None, None),
          "ssh answering INSTANTLY with the SAME boot_id is NOT a reboot (an earlier version of this "
          "test reported a 1-second reboot and passed)")
    gate.boot_id = lambda host="", quiet=False: ["NEW-BOOT-ID", "6.8.0-2", "5"]
    secs, now = gate.wait_for_reboot("203.0.113.9", ["SAME-BOOT-ID", "6.8.0-1", "10"], timeout=120)
    check(secs is not None and now[0] == "NEW-BOOT-ID",
          "a CHANGED boot_id is what counts as a reboot")
finally:
    gate.boot_id = _ob
    _t.sleep = _os_sleep
check("boot_id" in nocomments(GATE_SRC) and "random/boot_id" in GATE_SRC,
      "the identity compared is /proc/sys/kernel/random/boot_id, regenerated by the kernel on boot")

# ============================================================== 11-12  ship.py governance
print("\n[11-12] ship.py: the gate gates, and the deploy is not reimplemented")
sh = nocomments(SHIP_SRC)
# 24 Dec 2026: `python ship.py` alone goes through GitHub (tests/test_road.py). These are the promises of the emergency
# road, `python ship.py --direct`, which is the code every release used until then.
check(re.search(r"if not a\.direct:\s+return do_road\(a\)", sh), "without --direct this PC deploys nothing")
main_src = sh[sh.index("def main("):]
i_stage = main_src.index("do_stage(")
i_deploy = main_src.index("do_deploy()", i_stage)
check(i_stage < i_deploy, "the staging gate runs BEFORE the production deploy")
check('return 2' in main_src[i_stage:i_deploy] and 'gate_res == "NO-GO"' in main_src,
      "a NO-GO returns exit 2 before the deploy is reached")
# ---- THE CLASS, not the instance -------------------------------------------------------------
# THE OLD ASSERTION HERE WAS `check("jhw.cmd_deploy" in sh, ...)` -- it grepped ship.py's SOURCE
# for a string. `jhw.cmd_deploy` HAS NEVER EXISTED, so that check passed for years while the line
# it "verified" crashed on every run. FOUR of the five `jhw.<attr>` references in ship.py were
# imaginary: _check_requirements, _commit_and_push, cmd_deploy, py. This project's ONE command had
# never once run to completion, and nothing noticed because the only tests of it were greps.
#
# So: RESOLVE every attribute ship.py reaches for against what jhw.py actually DEFINES. A grep
# proves a string is present; this proves the call can be made.
_jhw_src = io.open(os.path.join(ROOT, "jhw.py"), encoding="utf-8").read()
_jhw_tree = ast.parse(_jhw_src)
_defined = {n.name for n in _jhw_tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
_defined |= {t.id for n in _jhw_tree.body if isinstance(n, ast.Assign)
             for t in n.targets if isinstance(t, ast.Name)}
# AST, NOT REGEX. The first version matched `jhw.py` inside the STRING LITERAL "jhw.py" (a
# filename in a file list) and reported it as a missing attribute -- a check aimed at the wrong
# subject, which is the very defect this block exists to catch. An AST walk sees attribute
# ACCESSES on the name `jhw` and nothing else.
def _attrs_on(src, varname):
    out = set()
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == varname:
            out.add(n.attr)
    return sorted(out)

_refs = _attrs_on(sh, "jhw")
_ghosts = [r for r in _refs if r not in _defined]
check(not _ghosts,
      "every jhw.<attr> ship.py calls EXISTS in jhw.py (refs=%s%s)"
      % (", ".join(_refs) or "-", "" if not _ghosts else "  MISSING: " + ", ".join(_ghosts)))

# ...and the same for deploy_direct, which is now the real deploy engine.
_dd_tree = ast.parse(io.open(os.path.join(ROOT, "deploy_direct.py"), encoding="utf-8").read())
_dd = {n.name for n in _dd_tree.body
       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
_dd |= {t.id for n in _dd_tree.body if isinstance(n, ast.Assign)
        for t in n.targets if isinstance(t, ast.Name)}
_ddrefs = _attrs_on(sh, "dd")
_ddghosts = [r for r in _ddrefs if r not in _dd]
check(not _ddghosts,
      "every deploy_direct.<attr> ship.py calls EXISTS (refs=%s%s)"
      % (", ".join(_ddrefs) or "-", "" if not _ddghosts else "  MISSING: " + ", ".join(_ddghosts)))

check("dd.deploy(" in sh, "the deploy is delegated to the deploy ENGINE (deploy_direct.deploy), "
                          "not reimplemented")
check("docker compose" not in sh and "tarfile" not in sh and "scp" not in sh,
      "ship.py does NOT reimplement any part of the deploy")
check("--remove-orphans" not in SHIP_SRC and "--remove-orphans" not in GATE_SRC,
      "nothing here ever passes --remove-orphans (it would delete the neighbours' containers on the "
      "shared host)")
check("-p 8000" not in HEALTH and "0.0.0.0:" not in HEALTH,
      "the gate never publishes a port to probe the app; it uses docker exec")
check("git(\"push\"" in _code_only(sh) and "git(\"commit\"" in _code_only(sh),
      "commit+push is implemented HERE with the one git() helper - jhw.py has NO git helper at "
      "all, and asserting it did is what let `jhw._commit_and_push` crash on every run")
check("nothing to commit - pushing anyway" in sh,
      "the push is UNCONDITIONAL: a commit that never leaves the PC is not a backup, and the "
      "droplet has no independent history")
check("tag_known_good" in sh and "last-known-good" in sh and "--rollback" in SHIP_SRC,
      "a verified release writes a safe point, and there is a rollback path to it")
check(main_src.index("tag_known_good()") > main_src.index("do_verify()"),
      "the safe point is tagged only AFTER verification (never tag an unverified state)")

# NO-GO must actually stop the release. Functional, with the expensive stages stubbed out.
sys.path.insert(0, ROOT)
import ship  # noqa: E402
calls = []
_saved = (ship.do_tests, ship.do_git, ship.do_stage, ship.do_deploy, ship.do_verify,
          ship.pack_fingerprint, ship.tag_known_good, sys.argv)
# A suite never takes the REAL twin lock (it would ssh the twin from his PC) - stubbed, restored below.
_saved_twin = ship._twin_lock_take
ship._twin_lock_take = lambda a: None
_saved_dlock = ship._deploy_lock
ship._deploy_lock = lambda: __import__("contextlib").nullcontext(True)      # nor production's
import autopilot_deploy as _apd_snap  # noqa: E402
_saved_snap = _apd_snap.snapshot
# 28 Dec 2026: this block really sent his resumes to jobhw.org and wrote into candidate.md, from a TEST
import learned_sync as _lsync  # noqa: E402
_saved_ls = (_lsync.sync, _lsync.sync_candidate_from_baseline, _lsync.sync_documents, _lsync.push_baseline)
_real = []
_lsync.sync = _lsync.sync_candidate_from_baseline = _lsync.sync_documents = _lsync.push_baseline = lambda *a_, **k_: _real.append(1)
_apd_snap.snapshot = lambda say, runner=None: ""      # nor photograph the real twin over ssh
try:
    ship.do_tests = lambda: True
    # a test must never decide to deploy the real agent, nor note one as live (2026-12-24)
    ship.agent_needs_deploy, ship.agent_is_live = (lambda a: False), (lambda: None)
    ship.do_git = lambda m: True
    ship.pack_fingerprint = lambda: "fp"
    ship.do_deploy = lambda: calls.append("deploy") or True
    ship.do_verify = lambda: calls.append("verify") or True
    ship.tag_known_good = lambda: calls.append("tag") or "t"
    sys.argv = ["ship.py", "--direct"]

    ship.do_stage = lambda reboot_test=True: ("NO-GO", "the twin failed 3 checks")
    rc = ship.main()
    check(rc == 2 and not calls,
          "NO-GO: ship.main() exits 2 and NOTHING was deployed, verified or tagged (calls=%r)" % calls)

    calls.clear()
    ship.do_stage = lambda reboot_test=True: ("SKIP", "no twin configured")
    rc = ship.main()
    check(rc == 0 and calls == ["deploy", "verify", "tag"],
          "SKIP: the release continues (loudly unvalidated) - an unprovisioned twin must not block "
          "the operator (calls=%r)" % calls)

    calls.clear()
    ship._deploy_lock = lambda: __import__("contextlib").nullcontext(False)
    rc = ship.main()
    check(rc == 2 and not calls, "production held by another release: nothing is deployed (calls=%r)" % calls)
    ship._deploy_lock = lambda: __import__("contextlib").nullcontext(True)

    calls.clear()
    ship.do_stage = lambda reboot_test=True: ("GO", "clean")
    ship.do_verify = lambda: calls.append("verify") or False
    rc = ship.main()
    check(rc == 1 and "tag" not in calls,
          "a FAILED verify returns non-zero and writes NO safe point - never print DONE on a path "
          "where a sub-step failed (calls=%r)" % calls)

    calls.clear()
    ship.do_verify = lambda: calls.append("verify") or True
    fps = iter(["before", "AFTER-AN-EDIT"])
    ship.pack_fingerprint = lambda: next(fps)
    rc = ship.main()
    check(rc == 2 and "deploy" not in calls,
          "the source changing MID-FLIGHT stops the promotion: staging validated one artefact and "
          "production would receive another (calls=%r)" % calls)

    # --autopilot: THE WORKER IS GATED BEFORE PRODUCTION (2026-12-11). It used to be deployed after
    # the release, so nothing that went live had validated it.
    import autopilot_deploy as _apd
    _ap_saved = (_apd.ensure_token, _apd.stage, _apd.worker_reached_production)
    try:
        _apd.ensure_token = lambda: "t" * 32
        ship.pack_fingerprint = lambda: "fp"
        ship.do_stage = lambda reboot_test=True: ("GO", "clean")
        sys.argv = ["ship.py", "--direct", "--autopilot"]
        calls.clear()
        _apd.stage = lambda say, reboot_test=True: calls.append("ap_stage") or False
        _apd.worker_reached_production = lambda say: calls.append("ap_reach") or True
        rc = ship.main()
        check(rc == 2 and calls == ["ap_stage"],
              "a RED autopilot gate stops the release BEFORE production: nothing deployed, verified or tagged (calls=%r)" % calls)
        calls.clear()
        _apd.stage = lambda say, reboot_test=True: calls.append("ap_stage") or True
        _apd.worker_reached_production = lambda say: calls.append("ap_reach") or False
        rc = ship.main()
        check(rc == 1 and calls == ["ap_stage", "deploy", "verify", "ap_reach"],
              "a worker that never reaches the released site means NO safe point (calls=%r)" % calls)
        calls.clear()
        _apd.worker_reached_production = lambda say: calls.append("ap_reach") or True
        rc = ship.main()
        check(rc == 0 and calls == ["ap_stage", "deploy", "verify", "ap_reach", "tag"],
              "green: the worker is gated FIRST, production after it, the tag LAST - nothing is deployed after the checks (calls=%r)" % calls)
        calls.clear()
        sys.argv = ["ship.py", "--direct", "--autopilot", "--no-stage"]
        rc = ship.main()
        check(rc == 2 and "deploy" not in calls,
              "--autopilot with --no-stage is refused: the worker lives on the twin (calls=%r)" % calls)
    finally:
        (_apd.ensure_token, _apd.stage, _apd.worker_reached_production) = _ap_saved
finally:
    ship._twin_lock_take = _saved_twin
    ship._deploy_lock = _saved_dlock
    _apd_snap.snapshot = _saved_snap
    (_lsync.sync, _lsync.sync_candidate_from_baseline, _lsync.sync_documents, _lsync.push_baseline) = _saved_ls
    (ship.do_tests, ship.do_git, ship.do_stage, ship.do_deploy, ship.do_verify,
     ship.pack_fingerprint, ship.tag_known_good, sys.argv) = _saved

# ============================================================== 13  engine_is_current fails closed
# ---- 12b. the mid-flight guard must not accuse the DEPLOY of editing the source ----------------
# deploy_direct writes backend/app/BUILD_STAMP into the tree every time it packs, and that file is
# inside SHIP_DIRS. The staging gate deploys to the twin, so the stamp has always moved by the time
# ship.py re-fingerprints - and on the FIRST run that ever reached a green gate the guard refused
# the promotion, naming the deploy's own artefact as a mid-flight edit. The guard is right to exist
# and must keep its teeth, so this asserts BOTH halves: the stamp is ignored, a real source byte is
# not. Behavioural, not a grep - and the stamp is generated by the next deploy anyway.
print("\n[12b] the fingerprint ignores the deploy's own stamp, and NOTHING else")
import deploy_direct as _dd
check(bool(getattr(_dd, "STAMP_REL", "")),
      "deploy_direct DECLARES the file it writes (one home: %r)" % getattr(_dd, "STAMP_REL", None))
_stamp_abs = os.path.join(os.path.dirname(HERE), *_dd.STAMP_REL.split("/")) \
    if os.path.basename(HERE) == "tests" else os.path.join(HERE, *_dd.STAMP_REL.split("/"))
_src_abs = os.path.join(os.path.dirname(_stamp_abs), "hosts.py")
_had = os.path.exists(_stamp_abs)
_old_stamp = open(_stamp_abs, "rb").read() if _had else b""
_old_src = open(_src_abs, "rb").read()
try:
    base = ship.pack_fingerprint()
    with open(_stamp_abs, "wb") as fh:
        fh.write(b"deadbee 2099-01-01 00:00 UTC\n")
    check(ship.pack_fingerprint() == base,
          "a NEW build stamp does not change the fingerprint (the deploy is not an editor)")
    with open(_src_abs, "ab") as fh:
        fh.write(b"\n# mid-flight\n")
    check(ship.pack_fingerprint() != base,
          "NEGATIVE: a real source byte DOES change it, so the guard still has teeth")
finally:
    open(_src_abs, "wb").write(_old_src)
    if _had:
        open(_stamp_abs, "wb").write(_old_stamp)
    elif os.path.exists(_stamp_abs):
        os.remove(_stamp_abs)
check(ship.pack_fingerprint() == base, "...and the tree was restored byte for byte")

print("\n[13] engine_is_current fails CLOSED when it cannot see its subject")


class _R:
    def __init__(self, out, rc=0):
        self.stdout, self.returncode, self.stderr = out.encode(), rc, b""


_orun = subprocess.run
try:
    subprocess.run = lambda *a, **k: _R("ENGINE aaa 21 aaa 21\nSTATE running 0\n")
    ok, detail = ship.engine_is_current()
    check(ok is True and "21 files" in detail, "matching hashes over 21 files -> current")
    subprocess.run = lambda *a, **k: _R("ENGINE aaa 21 bbb 21\nSTATE running 0\n")
    ok, detail = ship.engine_is_current()
    check(ok is False and "STALE CONTAINER" in detail,
          "different hashes -> STALE (a liveness probe is not a deploy proof)")
    subprocess.run = lambda *a, **k: _R("", 255)
    ok, detail = ship.engine_is_current()
    check(ok is False and "cannot see its subject" in detail,
          "an ssh failure is reported as NO EVIDENCE, never as a match")
    subprocess.run = lambda *a, **k: _R("ENGINE '' 0 '' 0\nSTATE absent\n")
    ok, detail = ship.engine_is_current()
    check(ok is False and "not a" in detail,
          "two EMPTY file lists are equal and must NOT be read as a match")
finally:
    subprocess.run = _orun

# ====================================== THE WEBSITE DEPLOY MUST NOT NEED DOCKER ON THIS MACHINE
# `python ship.py` ships jobhuntwow.com: the tarball travels in ONE ssh session and the DROPLET
# builds the image. The LOCAL apply sandbox (Chromium + noVNC, for Workday/Ashby) is a different
# product driven by `python jhw.py`, and on 2026-09-18 its verbs learned to demand — and start — a
# Docker daemon. deploy_direct.py was calling that orchestrator's `cmd_status` at the end, so a
# WEBSITE deploy would have finished by demanding Docker Desktop for no reason at all.
import ast as _ast2

with open(os.path.join(ROOT, "deploy_direct.py"), encoding="utf-8") as _fh:
    _ddsrc = _fh.read()
_ddt = _ast2.parse(_ddsrc)
_ddcalls = {c.func.id if isinstance(c.func, _ast2.Name) else c.func.attr
            for c in _ast2.walk(_ddt) if isinstance(c, _ast2.Call)
            and isinstance(c.func, (_ast2.Name, _ast2.Attribute))}
check("cmd_status" not in _ddcalls,
      "the web deploy does not call the apply sandbox's status verb")
check("spec_from_file_location" not in _ddcalls,
      "...and does not load agent/jhw.py at all")
# Every `docker` in this file must be part of the REMOTE script, never a local subprocess.
_ddlocal = [c for c in _ast2.walk(_ddt) if isinstance(c, _ast2.Call)
            and isinstance(c.func, _ast2.Attribute) and c.func.attr in ("run", "Popen", "call")
            and any(isinstance(a, _ast2.Constant) and "docker" in str(a.value) for a in c.args)]
check(not _ddlocal, "no local `docker ...` subprocess in the website deploy path")
_shipsrc = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
_shipt = _ast2.parse(_shipsrc)
_shiplocal = [c for c in _ast2.walk(_shipt) if isinstance(c, _ast2.Call)
              and isinstance(c.func, _ast2.Attribute) and c.func.attr in ("run", "Popen", "call")
              and any(isinstance(a, _ast2.Constant) and str(a.value).startswith("docker")
                      for a in ([c.args[0]] if c.args else []))]
check(not _shiplocal, "ship.py never runs docker on the operator's machine either")
# And the suites ship.py runs must be plain python, so the website can be tested with nothing
# installed but Python — that is what makes "no Docker for the web" true rather than hopeful.
check('[sys.executable, p]' in _shipsrc,
      "ship.py runs its suites with this interpreter, not inside a container")

# ================================ EVERY HOSTNAME WE SERVE MUST ALSO BE ONE WE CLAIM
# `deploy/caddy/jobhuntwow.caddy` says what Caddy serves; `fix_caddy.OURS` says which hostnames the
# deploy STRIPS from any other block on that droplet. A name in the first and not the second is
# half-wired: we serve it while somebody else's vhost can still claim it — which is exactly how the
# old one-pager kept jobhuntwow.com for six "successful" deploys.
import domains as _dom
import importlib.util as _ilu

_fc_spec = _ilu.spec_from_file_location("fix_caddy", os.path.join(ROOT, "deploy", "fix_caddy.py"))
_fc = _ilu.module_from_spec(_fc_spec)
_fc_spec.loader.exec_module(_fc)

sys.path.insert(0, os.path.join(ROOT, 'backend'))
from app import hosts as _hosts_for_block          # noqa: E402  (one home for the host set)
_served = set(_dom.hostnames())
# WAS `len(_served) >= 4` until 6 Dec 2026. That floor meant "the block is not empty", but it
# encoded the four-name estate of the day it was written - jobhuntwow.com, its www, jobhw.org and
# its www. When the first two were retired (the domain expired and is no longer ours) the block
# correctly named two hostnames and this check read it as a broken block (class 17).
#
# The real property is not a COUNT: it is that Caddy serves exactly the canonical host and the
# aliases the app redirects, with nothing missing and nothing extra. Derived from the app's own
# one home, so retiring or adding a name needs no edit here.
_claimed = {_hosts_for_block.CANONICAL} | set(_hosts_for_block.REDIRECT_HOSTS)
check(bool(_served), "the managed Caddy block names some hostname at all (%s)"
      % (", ".join(sorted(_served)) or "NONE - an empty block serves nobody"))
check(_served == _claimed,
      "the block serves exactly what the app claims (served=%s claimed=%s)"
      % (", ".join(sorted(_served)), ", ".join(sorted(_claimed))))
check(_served <= set(_fc.OURS),
      "every hostname we serve is one the deploy also claims (fix_caddy.OURS)")
check(_dom.CANON in _served, "the canonical host is one of them")

# THE DOCTRINE CHANGED ON 2026-09-21, AND THIS CHECK CHANGED WITH IT.
# It used to read: "every `redir` in the Caddy block points at the canonical host, one hop", because
# www.jobhuntwow.com and jobhw.org were redirected BY CADDY. That was correct about hops and wrong
# about visibility: a request answered by the proxy never reaches the only process that writes an
# event, so nobody who typed the short domain appeared anywhere in our record and the operator's
# question -- "show me everyone trying to enter jobhw.org" -- had no answer at all. The redirect now
# happens in the APPLICATION (backend/app/hosts.py), after the request has been observed.
# The property is unchanged and is now checked where it actually lives: every hostname we serve is
# either the canonical host or one the app redirects, in ONE hop, to the canonical host.
_blk = open(os.path.join(ROOT, "deploy", "caddy", "jobhuntwow.caddy"), encoding="utf-8").read()
_targets = re.findall(r"redir\s+(https://[^\s{]+)", _blk)
# `all([])` is True, so this line alone could no longer fail once the redirects left the proxy.
# It is kept only as the belt for a redirect somebody re-adds, and the braces are the two checks
# below it, which are falsifiable (proven by removing a hostname from _hosts.REDIRECT_HOSTS).
check(all(t == "https://" + _dom.CANON for t in _targets),
      "any redirect left in the proxy still points at the canonical host, one hop (%s)"
      % (", ".join(sorted(set(_targets))) or "none - the app owns the redirect now"))
check(bool(_targets) or "reverse_proxy" in _blk,
      "the block either redirects or proxies - an empty block would pass every check above it")

sys.path.insert(0, os.path.join(ROOT, "backend"))
from app import hosts as _hosts                                          # noqa: E402
check(_hosts.CANONICAL == _dom.CANON,
      "the app and the deploy agree on which host is canonical (%s)" % _hosts.CANONICAL)
_unclaimed = sorted(h for h in _served if h != _dom.CANON and h not in _hosts.REDIRECT_HOSTS)
check(not _unclaimed,
      "every hostname Caddy serves is either canonical or redirected by the app (%s)"
      % (", ".join(_unclaimed) or "none unclaimed"))
_hops = {h: _hosts.target(h, "/pipeline", "a=1") for h in _hosts.REDIRECT_HOSTS}
check(all(v == "https://" + _dom.CANON + "/pipeline?a=1" for v in _hops.values()),
      "and each of them lands on the canonical host in ONE hop, path and query intact")
check(_hosts.target(_dom.CANON, "/") is None,
      "the canonical host is never itself redirected (that is an infinite loop)")
check(_hosts.target("evil.example", "/") is None,
      "a hostname we do not own is served, never bounced on its own say-so (no open redirect)")

# ============================================================== 14  history cannot pass a check
# 2026-12-13, kimi on the CI panel (it HALTED the release, rightly): events_written and
# security_alert_fires counted lines in a SHARED, cumulative log, so an app that stopped writing
# passed on the lines of earlier runs. Both must now measure what THIS pass wrote.
print("\n[14] events_written and security_alert_fires measure THIS pass, not the log's history")
_ev = HEALTH.split("chk events_written no \"EVENTS_LOG is not set", 1)[1].split("# THE ALERT CHAIN", 1)[0]
check("NONCE=" in _ev and "grep -c '$NONCE'" in _ev and "grep -c 'jhw-web'" not in _ev
      and _ev.index("curl") < _ev.index("grep -c '$NONCE'"),
      "events_written makes a request with a fresh nonce and finds THAT line - a count of old lines cannot pass it")
_al = HEALTH.split("#### ALERTCHAIN", 1)[1]
check("AL_0F=" in _al and _al.index("AL_0F=") < _al.index("for PP in") and "AL_N=$(( ${AL_1:-0} - ${AL_0F:-0} ))" in _al
      and "AL_N=$(( ${AL_1:-0} - ${AL_0D:-0} ))" in _al,
      "security_alert_fires counts BEFORE the probes and passes only on the DIFFERENCE, from either source")

# ============================================================== 15  the CI panel's 2026-12-13 halt, acted on
# kimi + gpt-oss (HALT): character counts pass filler text; engine_fresh cannot see the container came from
# the image just built; data_persists never measured the container REPLACEMENT a deploy does.
print("\n[15] what the documents SAY, which image runs, and data across the recreate")
import subprocess as _sp15, tempfile as _tf15  # noqa: E402
_d15 = _tf15.mkdtemp()
_vp = os.path.join(_d15, "v.py")
io.open(_vp, "w", encoding="utf-8").write(gate.VERDICT_PY)
io.open(os.path.join(_d15, "m.json"), "w").write('{"files":["a","b","c","d"],"job_id":"J","models":{"resume":"a","auditor":"b"}}')
io.open(os.path.join(_d15, "sz.txt"), "w").write("resume_x.docx 40000\ncover_x.docx 40000\nresume_x.pdf 3000\ncover_x.pdf 3000\n")
io.open(os.path.join(_d15, "ch.txt"), "w").write("resume_x.docx 1900\ncover_x.docx 1500\nresume_x.pdf 1900\ncover_x.pdf 1500\n")


def _verdict15(says):
    p = os.path.join(_d15, "says.txt")
    io.open(p, "w").write(says)
    r = _sp15.run([sys.executable, _vp, "200", os.path.join(_d15, "m.json"), os.path.join(_d15, "sz.txt"),
                   os.path.join(_d15, "ch.txt"), p], capture_output=True, text=True)
    return [ln for ln in r.stdout.splitlines() if ln.startswith("job_artifacts_rendered|")][0]


_good = "".join("%s name presales,sase\n" % f for f in ("resume_x.docx", "cover_x.docx", "resume_x.pdf", "cover_x.pdf"))
check(_verdict15(_good).startswith("job_artifacts_rendered|yes|"), "documents that name the candidate and carry job terms PASS")
check(_verdict15(_good.replace("cover_x.docx name presales,sase", "cover_x.docx NONAME NOTERMS")).startswith("job_artifacts_rendered|no|"),
      "a document of filler text (XXXX...) - no name, no job term - FAILS, whatever its character count")
check(_verdict15("").startswith("job_artifacts_rendered|no|"), "documents whose content could not be read are NOT a pass")
check(gate.self_contradictory({"ok": True, "detail": _verdict15(_good).split("|", 2)[2]}) == "",
      "the PASS detail survives the gate's own demoter")
_al15 = HEALTH
check("chk image_is_current yes" in _al15 and "docker image inspect -f '{{.Id}}' \"$IMG_REF\"" in _al15
      and '[ "$IMG_RUN" = "$IMG_TAG" ]' in _al15, "image_is_current compares the container's image id with the tag this deploy built")
_pre = _al15.split("THE REPLACEMENT, NOT ONLY THE REBOOT", 1)[1].split("# ---- A REAL JOB", 1)[0]
check("PREVIOUS release's job" in _pre and "a redeploy loses data" in _pre and "VAGE" in _pre,
      "pre-reboot data_persists needs the PREVIOUS release's job through the recreated container (or a volume NEW this deploy)")
_py15 = HEALTH[HEALTH.index("$IN python -c \"\nimport os, sys"):]
_py15 = _py15[len("$IN python -c \""):_py15.index("\" > /tmp/jhw_pdftext.txt")]
check('"' not in _py15, "the in-container document reader holds NO double quote (it lives inside a shell \"...\" string - one in a comment broke it)")
_q15 = io.open(os.path.join(SG, "quorum.py"), encoding="utf-8").read()
check(all(n in _q15 for n in ("image_is_current", "replacement, not only reboot", "filler text fails")),
      "the panel's briefing says what the three checks now measure")

# ============================================================== 16  the CI panel's 2026-12-14 halt, acted on
# kimi (NO-GO): from ONE source the shield answered 429 after 3 probes, so half the paths never asked
# the app for its 404. gpt-oss (UNSURE): a 5-byte "ready" does not prove a stream. RUN the probe block
# against a stubbed container so the verdict is measured, not grepped.
print("\n[16] the app's 404 is asked per path from a fresh source; the chat must stream a sequence")
_al16 = HEALTH.split("#### ALERTCHAIN", 1)[1]
check("F404=0" in _al16 and _al16.index("F404=0") < _al16.index("P404=0; P200=0")
      and 'FIP="198.51.100.$FO"' in _al16 and 'X-Forwarded-For: $FIP' in _al16,
      "each probe path is first asked ONCE from its own documentation address, BEFORE the one-source alert pass")
_a16 = _al16.index("F404=0; F200=0"); _b16 = _al16.index("fi\n", _al16.index('chk probe_paths_are_refused no "only')) + 3
_blk16 = _al16[_a16:_b16]


def _probe16(cases):
    stub = ('chk(){ echo "$1|$2|$3"; }\nIN(){ url="${@: -1}"; xff=$(printf "%%s\\n" "$@" | grep X-Forwarded-For | cut -d" " -f2)\n'
            '  case "$url" in %s esac; }\nIN=IN\n') % cases
    import shutil as _sh16
    if not _sh16.which("bash"):
        return "SKIP"
    r = _sp15.run(["bash", "-c", stub + _blk16], capture_output=True, text=True)
    return (r.stdout.strip().splitlines() or ["?"])[-1]


if _probe16("*) echo 404;;") != "SKIP" and os.name != "nt":
    check(_probe16("*) echo 404;;").startswith("probe_paths_are_refused|yes|the APP answered 404 to all 6"),
          "six app-404s from fresh sources PASS")
    check(_probe16("*.env*) echo 200;; *) echo 404;;").startswith("probe_paths_are_refused|no|"),
          "one 200 (the SPA catch-all) FAILS")
    check(_probe16("*wp-login*) echo 404;; *phpmyadmin*) echo 404;; *) echo 429;;").startswith("probe_paths_are_refused|no|"),
          "4 of 6 refused 429 from fresh sources = the app asked on only 2 paths - FAILS")
check("Count from 1 to 12" in HEALTH and "grep -q '12'" in HEALTH and '[ "${SB:-0}" -ge 20 ]' in HEALTH,
      "chat_stream_delivers needs the counted sequence, the word and >= 20 bytes - a 5-byte 'ready' no longer passes")
_q16 = io.open(os.path.join(SG, "quorum.py"), encoding="utf-8").read()
check("own fresh source" in _q16.lower() and "count 1..12" in _q16, "the panel's briefing says what the two checks now measure")

# ============================================================== 17  the CI panel's 2026-12-15 halt, acted on
# kimi (NO-GO): the run log was never opened; the job_artifacts_rendered detail was cut by the panel's own
# width and hid the 4th document; equal DOCX/PDF counts 'look like' one source; a stream that says 'ready'
# and then hangs would pass. Each is now MEASURED - run through the shipped verdict helper, not grepped.
print("\n[17] the run log is read, the pair must agree, the detail fits, the stream must close")
import json  # noqa: E402
_d17 = _tf15.mkdtemp()
_v17 = os.path.join(_d17, "v.py")
io.open(_v17, "w", encoding="utf-8").write(gate.VERDICT_PY)
_f17 = ["resume_jobhw-gate_presales.docx", "resume_jobhw-gate_presales.pdf", "cover_letter_jobhw-gate_presales.docx",
        "cover_letter_jobhw-gate_presales.pdf", "run-log-job-role.txt"]
io.open(os.path.join(_d17, "m.json"), "w").write(json.dumps({"files": _f17, "job_id": "J", "models": {"resume": "a", "auditor": "b"}}))
_sz17 = "".join("%s %d\n" % (f, 40000 if f.endswith("docx") else 3000 if f.endswith("pdf") else 2700) for f in _f17)
_ch17 = "".join("%s 1500\n" % f for f in _f17[:4])
_sa17 = "".join("%s name presales,sase\n" % f for f in _f17[:4])


def _v17run(ch, sa):
    for n, c in (("sz.txt", _sz17), ("ch.txt", ch), ("sa.txt", sa)):
        io.open(os.path.join(_d17, n), "w").write(c)
    r = _sp15.run([sys.executable, _v17, "200", os.path.join(_d17, "m.json")] + [os.path.join(_d17, x) for x in ("sz.txt", "ch.txt", "sa.txt")],
                  capture_output=True, text=True)
    return [ln for ln in r.stdout.splitlines() if ln.startswith("job_artifacts_rendered|")][0]


_g17 = _v17run(_ch17, _sa17 + "run-log-job-role.txt runlog clean\n")
check(_g17.startswith("job_artifacts_rendered|yes|") and "run log: clean" in _g17, "four documents that agree + a run log that says COMPLETE PASS")
check(len(_g17.split("|", 2)[2]) <= 320 and all(x in _g17 for x in ("resume.pdf", "resume.docx", "cover_letter.pdf", "cover_letter.docx")),
      "the detail fits the panel's 320-char width with ALL FOUR documents in it (it was cut at the 4th)")
check(gate.self_contradictory({"ok": True, "detail": _g17.split("|", 2)[2]}) == "", "the PASS detail survives the demoter")
for _st in ("TRACEBACK", "NOTDONE", "EMPTY"):
    check(_v17run(_ch17, _sa17 + "run-log-job-role.txt runlog %s\n" % _st).startswith("job_artifacts_rendered|no|"),
          "a run log that is %s FAILS" % _st)
check(_v17run(_ch17, _sa17).startswith("job_artifacts_rendered|no|") and "LISTED BUT NOT READ" in _v17run(_ch17, _sa17),
      "a run log the manifest lists but nobody read FAILS - absence is not a pass")
check(_v17run(_ch17.replace("cover_letter_jobhw-gate_presales.pdf 1500", "cover_letter_jobhw-gate_presales.pdf 600"),
              _sa17 + "run-log-job-role.txt runlog clean\n").startswith("job_artifacts_rendered|no|"),
      "a DOCX/PDF pair more than 25% apart FAILS (one renderer lost a section)")
_blk17 = HEALTH[HEALTH.index("$IN python -c \"\nimport os, sys"):HEALTH.index("\" > /tmp/jhw_pdftext.txt")]
check("'TAILORING COMPLETE' in lt" in _blk17 and "'Traceback (most recent' in lt" in _blk17 and "runlog" in _blk17,
      "the in-container reader OPENS the run log and grades it")
check('"run_id":"gate-tailor-run"' in HEALTH, "the gate's tailor call carries a run_id, so its run log has lines to read")
_cs17 = HEALTH.split("CRC=$(", 1)[1].split("chk chat_stream_delivers yes", 1)[0]
check("echo \\$?" in _cs17 and 'elif [ "${CRC:-x}" != "0" ]; then' in _cs17,
      "chat_stream_delivers needs curl exit 0 (the server CLOSED the stream) before it can pass")

# ============================================================== 18  the CI panel's 2026-12-17 halt, acted on
print("\n[18] kimi: 'a 40% shorter resume passes' + 'nothing exercises the /v1 agent door'")


def _jc18(quality):
    m = {"files": ["a", "b", "c", "d"], "job_id": "J", "models": {"resume": "a", "auditor": "b"}}
    if quality is not None:
        m["quality"] = quality
    io.open(os.path.join(_d17, "m18.json"), "w").write(json.dumps(m))
    r = _sp15.run([sys.executable, _v17, "200", os.path.join(_d17, "m18.json")], capture_output=True, text=True)
    return [ln for ln in r.stdout.splitlines() if ln.startswith("job_completes|")][0]


_ok18 = _jc18({"resume_chars": 1043, "cover_chars": 1435, "resume_thin": False, "cover_thin": False})
check(_ok18.startswith("job_completes|yes|"), "a run above the tailor's own depth floor PASSES (length differs run to run by design): " + _ok18[:80])
check(gate.self_contradictory({"ok": True, "detail": _ok18.split("|", 2)[2]}) == "", "...and its PASS detail survives the demoter")
check("warning" not in _ok18.lower() and "not part of this verdict" in _ok18, "a PASS does not say 'warning' about itself: mistral read that as a contradiction (26 Dec 2026)")
check(_jc18({"resume_thin": True, "cover_thin": False}).startswith("job_completes|no|") and "DEPTH FLOOR" in _jc18({"resume_thin": True, "cover_thin": False}),
      "a THIN resume fails job_completes (the app's own floor, 900 prose chars)")
check(_jc18(None).startswith("job_completes|no|"), "a manifest that does not report its quality is NOT a pass")
check("agent_proxy_path" in gate.EXPECTED and "chk agent_proxy_path yes" in HEALTH
      and 'PXW="gate-wrong-token-' in HEALTH and "Bearer $PXW" in HEALTH and '$AGENT_PROXY_TOKEN' in HEALTH,
      "agent_proxy_path is expected and runs: no token, a wrong token, then the deployment's own token")
_v28 = _sp15.run([sys.executable, _v17, "200", os.path.join(_d17, "m28.json")], capture_output=True, text=True) if io.open(os.path.join(_d17, "m28.json"), "w").write(json.dumps({"files": _f17[:3] + ["run-log-job-role.txt"], "quality": {"resume_thin": False, "cover_thin": False}})) else None
check("job_completes|no|" in _v28.stdout and "3 documents (4 needed) and 1 run log" in _v28.stdout, "28 Dec 2026: three documents and a run log are not four documents (gpt-oss: 5 files named, 4 expected)")
check(_v17run(_ch17, _sa17.replace("resume_jobhw-gate_presales.pdf name presales,sase", "resume_jobhw-gate_presales.pdf BROKEN NOTERMS") + "run-log-job-role.txt runlog clean\n").startswith("job_artifacts_rendered|no|"), "a broken file FAILS (kimi)")
import docx as _dx28  # noqa: E402
from reportlab.pdfgen import canvas as _cv28  # noqa: E402
_o28 = os.path.join(_d17, "data", "JOB28")
os.makedirs(_o28)
_t28 = "Jane Gate presales SASE ZTNA " * 30
_dd28 = _dx28.Document()
_dd28.add_paragraph(_t28)
_dd28.save(os.path.join(_o28, "resume_ok.docx"))
_pp28 = _cv28.Canvas(os.path.join(_o28, "resume_ok.pdf"))
_pp28.drawString(50, 700, _t28[:90])
_pp28.save()
_r28 = io.open(os.path.join(_o28, "resume_ok.pdf"), "rb").read()
io.open(os.path.join(_o28, "resume_cut.pdf"), "wb").write(_r28[:-40])
io.open(os.path.join(_o28, "resume_cut.docx"), "wb").write(io.open(os.path.join(_o28, "resume_ok.docx"), "rb").read()[:-200])
_s28 = os.path.join(_d17, "says28.txt")
_c28 = _py15.replace("\\\\n", "\\n").replace("'/data'", repr(os.path.join(_d17, "data"))).replace("'$JID'", "'JOB28'").replace("'/tmp/jhw_doc_says.txt'", repr(_s28))
_sp15.run([sys.executable, "-c", _c28], capture_output=True, text=True)
_g28 = dict(ln.split(" ", 1) for ln in io.open(_s28, encoding="utf-8").read().splitlines())
check(_g28.get("resume_ok.pdf", "").startswith("name") and _g28.get("resume_ok.docx", "").startswith("name") and _g28.get("resume_cut.pdf", "").startswith("BROKEN") and _g28.get("resume_cut.docx", "").startswith("BROKEN"),
      "the reader that runs in the container: whole files pass, a cut PDF and a cut DOCX are BROKEN  %s" % _g28)
_qb18 = io.open(os.path.join(SG, "quorum.py"), encoding="utf-8").read()
check(all(x in _qb18 for x in ("job_completes length", "agent_proxy_path", "secrets in SOURCE", "engine_fresh scope")),
      "the panel's briefing answers all four 2026-12-17 objections")
# RUN the shell block with a stub docker: the verdict branches, not just their spelling
import shutil as _sh18
if os.name != "nt" and _sh18.which("bash"):
    _blk18 = HEALTH[HEALTH.index("# ---- THE APPLY AGENT'S DOOR"):]
    _blk18 = _blk18[:_blk18.index("\nfi\n") + 4]
    _t18 = _tf15.mkdtemp()

    def _px18(anon, bad, okc, body):
        stub = os.path.join(_t18, "docker")
        io.open(stub, "w", newline="\n").write(
            "#!/bin/bash\ncase \"$*\" in *gate-wrong-token*) printf %s " + bad + ";; *AGENT_PROXY_TOKEN*) printf %s " + okc
            + ";; *'cat /tmp/px_out'*) printf '%s' '" + body + "';; *) printf %s " + anon + ";; esac\n")
        os.chmod(stub, 0o755)
        sc = 'IN="docker exec c"\nchk(){ echo "$1|$2"; }\n' + _blk18
        r = _sp15.run(["bash", "-c", sc], capture_output=True, text=True, env=dict(os.environ, PATH=_t18 + os.pathsep + os.environ["PATH"]))
        return r.stdout.strip()
    check(_px18("401", "401", "200", '{"choices":[1]}') == "agent_proxy_path|yes", "RUN: 401/401/200+choices PASSES")
    check(_px18("200", "401", "200", '{"choices":[1]}') == "agent_proxy_path|no", "RUN: an OPEN door (anonymous 200) FAILS")
    check(_px18("401", "401", "429", '{"detail":"budget"}') == "agent_proxy_path|no", "RUN: the right token refused FAILS")
    check(_px18("401", "401", "NOTOKEN", "") == "agent_proxy_path|no", "RUN: no AGENT_PROXY_TOKEN in the container FAILS")
else:
    print("  SKIP the bash run of agent_proxy_path (no POSIX bash here); the CI gate runs it")

check("json.loads(sys.stdin.read())" in HEALTH and "promtail's json stage would drop it" in HEALTH,
      "events_written parses the nonce line as ONE JSON object with an evt field (kimi 2026-12-17)")
check(all(x in io.open(os.path.join(SG, "quorum.py"), encoding="utf-8").read()
          for x in ("IS the container-restart test", "claims invented", "test_resume_consensus.py")),
      "the briefing answers the second 2026-12-17 halt (restart = data_persists pre-reboot; audit flag counts)")

# ============================================================== THE GATE (LAST STATEMENT)
print("\n%s\n%d checks run, %d failed" % ("=" * 74, RUN[0], len(FAILS)))
for f in FAILS:
    print("  FAILED: %s" % f)
sys.exit(1 if FAILS else 0)
