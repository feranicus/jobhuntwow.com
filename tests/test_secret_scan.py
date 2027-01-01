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
import shutil
import subprocess
import tempfile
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
# 9 since 2026-12-08: ci_key.py, the sibling's key-delivery script copied one-to-one, names the
# PEM delimiters its own detector matches on. The number only ever moves with a reason written
# beside the entry in .gitleaks.toml, and the entry must still earn its place below.
MAX = 9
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
# Built at runtime from parts: this file is NOT allowlisted and must never carry a literal
# credential shape (the sibling learned this twice - see the self-check at the end).
fake = 'token = ' + '1234567890' + ':AA' + 'b' * 33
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

# ---- 4c. A PEM BLOCK IS JUDGED BY OpenSSH, NOT BY A PRAGMA -----------------------------------
# COPIED ONE-TO-ONE from the sibling repo (feranicus/electronic tests/test_secret_scan.py). It
# met this exact finding on its PR #19 and settled it then; re-deriving an answer here is how the
# two repos drift. The delta is that this suite is a standalone script (no pytest in this repo's
# gate), so the pytest functions become check() calls. The reasoning below is the sibling's, kept
# verbatim because it is the lesson:
#
#   A regex cannot tell a synthetic fixture from a real key; OpenSSH can. Every PEM block in an
#   exempted file is extracted and handed to `ssh-keygen -y`. If one of them is a usable private
#   key this FAILS - which is the protection gitleaks can no longer give once a path is
#   allowlisted. That is why ci_key.py needs no pragma and no local edit: its five delimiter
#   constants have no body, so no block is produced at all.
#
#   key_blocks() was REWRITTEN after its first version let a mutation through, and that reasoning
#   is kept because it is the whole lesson. It used one regex with re.S from BEGIN to END. In
#   ci_key.py the first BEGIN is a DELIMITER CONSTANT, so even the non-greedy match ran from
#   there to the END of a real key appended 25 KB later and returned ONE block of 25,228
#   characters - python source with a key buried in it. ssh-keygen refused that soup, the
#   assertion passed, and the guard reported health while the exact thing it exists to catch sat
#   in the file. A key is a BEGIN line, then base64, then an END line, so the body must be
#   base64-ish all the way through; a block that is not stops being a block instead of swallowing
#   the rest of the file.
_B64_LINE = re.compile(r'^[\s"\'(),]*[A-Za-z0-9+/=]*(\\n)?[\s"\'(),]*$')


def key_blocks(text):
    out, cur, label = [], None, ""
    for line in text.splitlines():
        # ONE-LINE FORM FIRST: a key copied out of JSON arrives as a single escaped string - the
        # armour, an escaped newline, the base64, the closing armour, all on one physical line.
        # That is how a Google service-account file stores one, and therefore the likeliest
        # accident of all; pairing a BEGIN line with a later END line never sees it.
        if (re.search(r"-----BEGIN[ A-Z]*PRIVATE KEY[A-Z ]*-----", line)
                and re.search(r"-----END[ A-Z]*PRIVATE KEY[A-Z ]*-----", line)):
            label = re.search(r"-----BEGIN ([A-Z ]*PRIVATE KEY)-----", line).group(1)
            inner = re.split(r"-----BEGIN[ A-Z]*PRIVATE KEY[A-Z ]*-----", line, 1)[1]
            inner = re.split(r"-----END[ A-Z]*PRIVATE KEY[A-Z ]*-----", inner, 1)[0]
            body = re.sub(r'[\s"\'(),]|\\n', "", inner)
            if body:
                out.append((label, body))
            continue
        if cur is None:
            m = re.search(r"-----BEGIN ([A-Z ]*PRIVATE KEY)-----", line)
            if m:
                cur, label = [], m.group(1)
            continue
        if re.search(r"-----END[ A-Z]*PRIVATE KEY[A-Z ]*-----", line):
            out.append((label, "".join(cur)))
            cur = None
            continue
        if not _B64_LINE.match(line):        # prose, code, anything: this was never a key block
            cur = None
            continue
        cur.append(re.sub(r'[\s"\'(),]|\\n', "", line))
    # KEEP THE ARMOUR THE KEY ARRIVED IN. Re-wrapping every body as OPENSSH looked tidy and was
    # wrong: an RSA PEM body inside OPENSSH armour is refused for the WRONG reason, so a real RSA
    # key pasted into an allowlisted file read as "safely unparseable".
    return ["-----BEGIN %s-----\n%s\n-----END %s-----\n"
            % (lab, "\n".join(body[i:i + 64] for i in range(0, len(body), 64)), lab)
            for lab, body in out if body]


def openssh_accepts(block):
    """True if OpenSSH reads this block as a usable private key. OpenSSH decides, not a regex."""
    d = tempfile.mkdtemp()
    try:
        f = os.path.join(d, "block")
        with open(f, "wb") as fh:            # BINARY: write_text translates newlines on Windows
            fh.write(block.encode("utf-8"))
        os.chmod(f, 0o600)
        r = subprocess.run(["ssh-keygen", "-y", "-f", f, "-P", ""], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=30,
                           encoding="utf-8", errors="replace")
        return r.returncode == 0
    finally:
        shutil.rmtree(d, ignore_errors=True)


if not shutil.which("ssh-keygen"):
    # A check that cannot run must SAY so rather than score a pass it did not measure.
    print("  skip  PEM blocks in allowlisted files - NOT MEASURED: ssh-keygen is not on PATH "
          "here. CI runs the real gitleaks regardless.")
else:
    parsing, blocks_seen = [], 0
    for pat in paths:
        rx = re.compile(pat)
        for rel in files:
            if not rx.search(rel) or not rel.endswith((".py", ".toml", ".example", ".md")):
                continue
            full = os.path.join(ROOT, rel)
            if not os.path.isfile(full):
                continue
            for blk in key_blocks(open(full, encoding="utf-8", errors="replace").read()):
                blocks_seen += 1
                if openssh_accepts(blk):
                    parsing.append(rel)
    check(not parsing,
          "no allowlisted file holds a PEM block OpenSSH accepts as a key (%d block(s) found in "
          "allowlisted files; ci_key.py's delimiters produce none, which is why it needs no "
          "pragma)" % blocks_seen, sorted(set(parsing)) or "none")


# ---- 4d. THE GUARD STAYS UNDER THE SCANNER -------------------------------------------------
# Also the sibling's, and the reason it exists is a mistake made in THIS repo today: my first
# version of the check above wrote a complete BEGIN/END armour pair into this file as a fixture.
# This file is NOT allowlisted, and gitleaks' private-key rule spans everything between the two,
# so the guard for the allowlist would itself have failed the gate. The tempting fix is to
# allowlist it; that is the wrong answer, because an allowlisted guard is a guard nobody checks.
# So: this file carries no credential-shaped literal, and these regexes - gitleaks' OWN, not a
# paraphrase - are what enforce it, locally, before CI has to.
_GITLEAKS_PRIVATE_KEY = re.compile(
    r"(?i)-----BEGIN[ A-Z0-9_-]{0,100}PRIVATE KEY( BLOCK)?-----[\s\S-]*?KEY( BLOCK)?-----")
_GITLEAKS_GITHUB_PAT = re.compile(r"gh[pousr]_[0-9a-zA-Z]{36}")
# THE THIRD RULE THAT FIRED (2026-12-17, gate.py:477): gitleaks' curl-auth-header - a curl line whose
# Authorization header carries a LITERAL value (8+ chars of [\w=~@.+/-]). A shell variable ($TOKEN)
# does not match, which is why the real token line passed and the literal wrong-token line did not.
_GITLEAKS_CURL_AUTH = re.compile(   # gitleaks v8 config/gitleaks.toml, verbatim except RE2's mid-pattern (?i) -> (?i:...)
    r"""\bcurl\b(?:.*?|.*?(?:[\r\n]{1,2}.*?){1,5})[ \t\n\r](?:-H|--header)(?:=|[ \t]{0,5})"""
    r"""(?:"(?i:(?:Authorization:[ \t]{0,5}(?:Basic[ \t]([a-z0-9+/]{8,}={0,3})|(?:Bearer|(?:Api-)?Token)[ \t]([\w=~@.+/-]{8,})|([\w=~@.+/-]{8,}))|(?:(?:X-(?:[a-z]+-)?)?(?:Api-?)?(?:Key|Token)):[ \t]{0,5}([\w=~@.+/-]{8,})))"|"""
    r"""'(?i:(?:Authorization:[ \t]{0,5}(?:Basic[ \t]([a-z0-9+/]{8,}={0,3})|(?:Bearer|(?:Api-)?Token)[ \t]([\w=~@.+/-]{8,})|([\w=~@.+/-]{8,}))|(?:(?:X-(?:[a-z]+-)?)?(?:Api-?)?(?:Key|Token)):[ \t]{0,5}([\w=~@.+/-]{8,})))')(?:\B|\s|\Z)""")

_self = os.path.relpath(os.path.abspath(__file__), ROOT).replace("\\", "/")
check(not any(re.compile(pat).search(_self) for pat in paths),
      "this guard is NOT itself allowlisted - exempting it means nothing checks it", _self)
_me = open(os.path.abspath(__file__), encoding="utf-8").read()
_hits = [n for n, rx in (("private-key", _GITLEAKS_PRIVATE_KEY),
                         ("github-pat", _GITLEAKS_GITHUB_PAT),
                         ("curl-auth-header", _GITLEAKS_CURL_AUTH)) if rx.search(_me)]
check(not _hits, "...and it would not trip gitleaks itself (describe a shape in prose, or build "
      "it at runtime, instead of writing the literal)", _hits or "none")

# ---- 4e. THE SWEEP: every tracked file, the two rules that have actually fired here -----------
# The sibling's run #8 lesson: a rule enforced on one file is not a rule, it is an exception.
# `ship.py --test` does not run gitleaks (the binary is a CI step), so without this the operator
# learns about a leak from a red pipeline - which is exactly what happened today. Deliberately
# NOT a replacement for gitleaks: it carries the two rules that have fired on these repos.
sweep = []
for rel in files:
    if any(re.compile(pat).search(rel) for pat in paths):
        continue
    full = os.path.join(ROOT, rel.replace("/", os.sep))
    try:
        blob = open(full, "rb").read(2000000)
    except OSError:
        continue                              # submodule, or deleted-but-staged: not a finding
    if b"\0" in blob[:8000]:
        continue                              # binary: images, fonts, decks
    txt = blob.decode("utf-8", "replace")
    for name, rx in (("private-key", _GITLEAKS_PRIVATE_KEY), ("github-pat", _GITLEAKS_GITHUB_PAT),
                     ("curl-auth-header", _GITLEAKS_CURL_AUTH)):
        m = rx.search(txt)
        if m is not None:
            sweep.append("%s:%d rule=%s" % (rel, txt[:m.start()].count("\n") + 1, name))
# the rule catches the line CI caught, and not the shape that replaced it (both built here, no literal)
_bad = "cur" + "l -s -X POST -H 'Author" + "ization: Bearer " + "gate-wrong-" + "token' http://x"
_okv = "cur" + "l -s -X POST -H 'Author" + "ization: Bearer " + "$PXW' http://x"
check(bool(_GITLEAKS_CURL_AUTH.search(_bad)) and not _GITLEAKS_CURL_AUTH.search(_okv),
      "the curl-auth-header copy flags a literal bearer value and passes a shell variable")
check(not sweep,
      "NO tracked file outside the allowlist would trip the three rules that have actually fired - "
      "this is the local early warning for `quality-and-secrets`", sweep or "none")

# ---- 4f. A COMPANY NAME NEAR A WORD OF THE RIGHT LENGTH (1 Jan 2027, release #37) ---------------
# A list called after LinkedIn stood before a field name of 14 letters: for gitleaks that is a LinkedIn client id. The local
# run was green, GitHub red. These rules all share one frame; the list beside this file is the vendor's own. Files that are
# not committed yet count too: the one that stopped the release was new, and `git ls-files` alone does not show it.
import math  # noqa: E402
_FRAME = (r"(?i)[\w.-]{0,50}?(?:%s)(?:[ \t\w.-]{0,20})[\s'\"]{0,3}(?:=|>|:{1,3}=|\|\||:|=>|\?=|,)[\x60'\"\s=]{0,5}(%s)"
          r"(?:[\x60'\"\s;]|\\[nr]|\Z)")
RULES = []
for _ln in open(os.path.join(ROOT, "tests", "gitleaks_vendor_rules.txt"), encoding="utf-8"):
    if _ln.strip() and not _ln.startswith("#"):
        _id, _name, _shape, _ent = _ln.rstrip("\r\n").split(" ~ ")
        RULES.append((_id, re.compile("(?i)" + _name), re.compile(_FRAME % (_name, _shape)), float(_ent)))
_SKIP = re.compile(r"(?i)\.(?:bmp|gif|jpe?g|png|svg|tiff?|eot|[ot]tf|woff2?|docx?|xlsx?|pdf|bin|zip)$|(?:^|/)package-lock\.json$")  # gitleaks' own


def entropy(s):
    return -sum(n / len(s) * math.log2(n / len(s)) for n in (s.count(c) for c in set(s)))


def vendor_hits(txt):
    out = set()
    for i, name, rx, e in RULES:
        for w in name.finditer(txt):                         # from the name on: the whole file through 69 frames takes minutes
            m = rx.match(txt, w.start())
            if m and entropy(m.group(1)) > e:
                n = txt[:m.start(1)].count("\n")
                if "gitleaks:allow" not in txt.split("\n")[n]:
                    out.add((n + 1, i))
    return sorted(out)


_li = "LINKED" + "IN"
check(len(RULES) > 60 and vendor_hits('\n{"jobs": %s, "%s": []}' % (_li, "problem" + "Sources")) == [(2, "linkedin-client-id")],
      "the line that stopped release #37 is found here, before the push", len(RULES))
check(not vendor_hits('{"jobs": POSTS, "problemSources": []}') and not vendor_hits("%s, '%s'" % (_li, "a" * 14)), "a harmless neighbour and a row of one letter are not")
_ver = re.search(r"VER=([\d.]+)", open(os.path.join(ROOT, ".github", "workflows", "ci.yml"), encoding="utf-8").read())
check(bool(_ver) and "gitleaks v%s " % _ver.group(1) in open(os.path.join(ROOT, "tests", "gitleaks_vendor_rules.txt"), encoding="utf-8").read(),
      "the list is of the gitleaks version GitHub runs", _ver and _ver.group(1))
_untracked = subprocess.run(["git", "ls-files", "-z", "-o", "--exclude-standard"], cwd=ROOT, capture_output=True).stdout.decode("utf-8", "replace").split("\0")
_found = []
for rel in sorted(set(files) | {f for f in _untracked if f}):
    if _SKIP.search(rel) or any(re.compile(pat).search(rel) for pat in paths):
        continue
    try:
        with open(os.path.join(ROOT, rel), "rb") as _fh:
            blob = _fh.read()
    except OSError:
        continue
    if b"\0" not in blob[:8000]:
        _found += ["%s:%d rule=%s" % (rel, n, i) for n, i in vendor_hits(blob.decode("utf-8", "replace"))]
check(not _found, "no file, committed or new, looks like a company's key to gitleaks (rename the neighbour word, never allowlist)", _found or "none")

# ---- 5. the real secrets are NOT tracked ------------------------------------------------------
NEVER = ("gmail_sa.json", ".env", "agent/.env", "userdata/atscreds.json")
# HIS REAL MAILBOX PASSWORD STOOD IN A SELFTEST OF A PUBLIC REPO FOR FOUR MONTHS (found 26 Dec 2026): no scanner knows what HIS secrets look like, his own .env does.
# Runs where the .env is, on his PC, before anything is pushed; new files count too. Only names are printed.
def env_secrets(text: str) -> dict:
    out = {}
    for ln in text.splitlines():
        k, _, v = ln.partition("=")
        k, v = k.strip(), v.strip().strip("\"'")
        if not k.startswith("#") and re.search(r"PASS|TOKEN|SECRET|KEY", k) and len(v) >= 8 and " " not in v:
            out[k] = v
    return out


def env_leaks(secrets: dict, paths: list, read) -> list:
    return sorted("%s in %s" % (k, f) for f in paths for body in [read(f)] for k, v in secrets.items() if v.encode() in body)


def _bytes(f: str) -> bytes:
    try:
        with open(os.path.join(ROOT, f), "rb") as fh:
            return fh.read()
    except OSError:
        return b""


_s = env_secrets("A_PASS='Not-real-77'\nX=1\n#B_TOKEN=commented1\nC_KEY=short")
check(_s == {"A_PASS": "Not-real-77"}, "the .env reader takes secrets only", str(sorted(_s)))
check(env_leaks(_s, ["a", "b"], lambda f: b"x Not-real-77 y" if f == "b" else b"") == ["A_PASS in b"], "and a leaked value is found, by name")
_mine = {}
for _f in (".env", os.path.join("agent", ".env")):
    _mine.update(env_secrets(_bytes(_f).decode("utf-8", "replace")))
if _mine:
    _new = subprocess.run(["git", "ls-files", "-z", "-o", "--exclude-standard"], cwd=ROOT, capture_output=True).stdout.decode("utf-8", "replace").split("\0")
    _hit = env_leaks(_mine, sorted(set(list(files) + [x for x in _new if x])), _bytes)
    check(not _hit, "no value of his own .env stands in a file that goes to GitHub (%d values)" % len(_mine), "; ".join(_hit))
else:
    print("  --   his own .env is not in this checkout: NOT MEASURED here, it is measured on his PC before the push")
leaked = [f for f in files if os.path.basename(f) in NEVER or f.endswith("/.env")]
check(not leaked, "no real credential file is tracked by git", leaked or "none")

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
