"""test_secret_scan.py - the guard on the gitleaks allowlist.

AN ALLOWLIST IS A NEW HOLE. Every path excluded from the secret scanner is a file where a real
credential could be committed and nothing would say so. So the list ships with this: a check that
the excluded files contain only code ABOUT secrets, that every entry is documented and still
matches something, and that the list has not quietly grown.

The entries exist because the scanner cannot tell a credential from a test fixture for one:
`agent/gitops.py` IS this project's own secret detector, and its `_selftest()` carries the
synthetic tokens a detector must catch. Deleting them would leave the scanner untested; hiding
them from gitleaks by obfuscation would teach the next person to hide a real one the same way.

WHAT IS NOT CLAIMED: this does not re-implement gitleaks. It asserts the PROPERTIES of the
exclusion - which is the part gitleaks, by construction, can no longer see.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CONFIG = os.path.join(ROOT, ".gitleaks.toml")

FAILS = []


def check(ok, msg, extra=""):
    print(("  ok    " if ok else "  FAIL  ") + msg + (("   " + str(extra)[:140]) if extra else ""))
    if not ok:
        FAILS.append(msg)


def allow_paths(src: str) -> list:
    """The allowlist, parsed without a TOML library (the gate image carries no tomli)."""
    m = re.search(r"\[allowlist\](.*?)(?=\n\[|\Z)", src, re.S)
    if not m:
        return []
    return re.findall(r"'''(.*?)'''", m.group(1), re.S)


def tracked() -> list:
    """git ls-files -z: tracked paths here contain SPACES, and .split() shreds them."""
    r = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return [p for p in (r.stdout or "").split("\0") if p]


print("=" * 78)
print("secret scan: the allowlist is small, documented, current, and holds no real credential")
print("=" * 78)

src = open(CONFIG, encoding="utf-8").read()
paths = allow_paths(src)
check(bool(paths), "the allowlist was parsed", paths)

# ---- 1. it has not quietly grown -------------------------------------------------------------
MAX = 8
check(len(paths) <= MAX,
      "the allowlist is still small (%d of at most %d entries)" % (len(paths), MAX), paths)

# ---- 2. every entry is DOCUMENTED and still matches something ---------------------------------
files = tracked()
check(bool(files), "git listed the tracked files", "%d tracked" % len(files))
stale = []
for pat in paths:
    rx = re.compile(pat)
    if not any(rx.search(f) for f in files):
        stale.append(pat)
check(not stale,
      "no STALE entry - an exclusion that matches nothing is a hole nobody is watching",
      stale or "none")
# A GROUP COMMENT IS A WRITTEN REASON. The first version demanded a comment
# immediately above every single entry, which failed three .md paths that share one
# explanation - a check measuring formatting rather than the property. The property
# is "a reader can find out why this is here": a comment within the six lines above.
body_lines = src[src.index("[allowlist]"):].splitlines()
undocumented = []
for pat in paths:
    idx = [k for k, ln in enumerate(body_lines) if ("'''" + pat + "'''") in ln]
    if not idx:
        undocumented.append(pat)
        continue
    window = body_lines[max(0, idx[0] - 6):idx[0]]
    if not any(ln.strip().startswith('#') for ln in window):
        undocumented.append(pat)
check(not undocumented, "every entry carries a written reason (its own or its group's)",
      undocumented or "none")

# ---- 3. nothing excluded is a REAL credential -------------------------------------------------
# Not by re-implementing the scanner: by requiring every line that LOOKS like a credential inside
# an allowlisted source file to declare itself, in the file, with the standard pragma. A real key
# pasted by accident carries no pragma and fails here.
SHAPES = (
    re.compile(r"\b[0-9]{8,12}:AA[A-Za-z0-9_\-]{30,}"),            # telegram bot token
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),                           # aws key id
    re.compile(r"\bsk-[A-Za-z0-9\-]{20,}"),                        # openai-style
    re.compile(r"\bdoo_v1_[A-Za-z0-9]{16,}"),                      # digitalocean inference
    re.compile(r"BEGIN (RSA |OPENSSH |EC )?PRIVATE KEY"),
)
# TWO DECLARATIONS ARE VALID, because two tools read them: `pragma: allowlist secret` is the
# detect-secrets convention this repo's own scanner uses, and `gitleaks:allow` is gitleaks' own
# inline marker. Demanding only the first flagged a line that was already correctly declared.
PRAGMAS = ("pragma: allowlist secret", "gitleaks:allow")
# A PLACEHOLDER IS NOT A CREDENTIAL. `.env.example` exists to show the SHAPE of a value; a body
# that is a run of x's or an obvious stand-in carries no secret and never has.
PLACEHOLDER = __import__("re").compile(
    r"(xxxx|XXXX|0000|CHANGEME|change[-_]?me|your[-_]?|<[^>]+>|\.\.\.)")
offenders = []
scanned = 0
for pat in paths:
    rx = re.compile(pat)
    for rel in files:
        if not rx.search(rel) or not rel.endswith((".py", ".toml", ".example")):
            continue
        full = os.path.join(ROOT, rel)
        if not os.path.isfile(full):
            continue
        scanned += 1
        for i, line in enumerate(open(full, encoding="utf-8", errors="replace"), 1):
            if not any(s.search(line) for s in SHAPES):
                continue
            if any(d in line for d in PRAGMAS) or PLACEHOLDER.search(line):
                continue
            offenders.append("%s:%d" % (rel, i))
check(not offenders,
      "every credential-shaped line in an allowlisted FILE declares itself, or is a visible "
      "placeholder (%d file(s) scanned)" % scanned, offenders or "none")
check(scanned > 0,
      "...and at least one allowlisted source file was actually read - a scan of nothing is "
      "not a clean scan", scanned)

# ---- 4. the guard can fail --------------------------------------------------------------------
# A credential-shaped line with no pragma MUST be caught. Proved on a throwaway string, so the
# proof costs nothing and leaves nothing behind.
# THE FIXTURE IS PROVEN FIRST. My first one contained "0000", which the placeholder rule
# legitimately matches - so the negative test failed against a correct guard, which is a test of
# the fixture, not of the code.
#
# MY SECOND ONE WAS A WELL-FORMED TELEGRAM BOT TOKEN, AND GITHUB'S OWN SECRET SCANNING FLAGGED IT
# (push protection and the repo's secret alerts do not read `.gitleaks.toml`, and nothing should
# expect them to - a platform scanner that honoured a file in the repo it is scanning would be
# useless). The repair is NOT to hide it: it is to stop minting a realistic credential for a test
# that never needed one. A `BEGIN ... PRIVATE KEY` HEADER CARRIES NO KEY MATERIAL - there is no
# body, no modulus, nothing to rotate - and it exercises exactly the same code path: one of
# SHAPES matches, no pragma, no placeholder. Same property, no credential anywhere on disk.
fake = 'blob = "-----BEGIN OPENSSH PRIVATE KEY-----"'
check(any(s.search(fake) for s in SHAPES)
      and not any(d in fake for d in PRAGMAS) and not PLACEHOLDER.search(fake),
      "NEGATIVE: an undeclared, non-placeholder credential-shaped line IS caught")
check(not any(s.search("key = hashlib.sha1(x).hexdigest()[:16]") for s in SHAPES),
      "...and ordinary code that merely says 'key' is not")

# ---- 4b. every file that DECLARES a secret must be excluded, or the scan fails the gate --------
# This is the property removing an entry breaks. A file carrying `pragma: allowlist secret` or
# `gitleaks:allow` is announcing that it holds credential-shaped test data; if it is not in the
# allowlist, gitleaks flags it and the required check goes red - which is exactly how the 8 Dec
# run died, on agent/gitops.py. DERIVED from the tree, never a list typed here.
declaring, uncovered = [], []
for rel in files:
    if not rel.endswith((".py", ".toml", ".example")):
        continue
    full = os.path.join(ROOT, rel)
    if not os.path.isfile(full):
        continue
    try:
        txt = open(full, encoding="utf-8", errors="replace").read()
    except Exception:
        continue
    if not any(d in txt for d in PRAGMAS):
        continue
    # ...and it really does carry a credential SHAPE, not just the word.
    if not any(sh.search(txt) for sh in SHAPES):
        continue
    declaring.append(rel)
    if not any(re.compile(pat).search(rel) for pat in paths) and rel != os.path.relpath(__file__, ROOT).replace("\\", "/"):
        uncovered.append(rel)
check(bool(declaring),
      "at least one tracked file declares credential-shaped test data (%s)" % ", ".join(declaring))
check(not uncovered,
      "every file that DECLARES credential-shaped data is in the allowlist - otherwise the "
      "required check goes red on every push", uncovered or "none")

# ---- 5. the real secrets are NOT tracked ------------------------------------------------------
NEVER = ("gmail_sa.json", ".env", "agent/.env", "userdata/atscreds.json")
leaked = [f for f in files if os.path.basename(f) in NEVER or f.endswith("/.env")]
check(not leaked, "no real credential file is tracked by git", leaked or "none")

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
