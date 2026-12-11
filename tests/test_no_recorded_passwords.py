"""NO PASSWORD IN A TRACKED FILE - the recordings that leaked one (2026-12-11).

The repo is PUBLIC. Two raw Playwright recordings under playrecord/ were tracked, and codegen writes
every value typed - his password included - as `.fill("<value>")` right after a Password textbox.
The secret scanner never fired: its rules look for keys and tokens, not a human password in a
recording. This guard asserts the PROPERTY on every tracked file (git ls-files -z: tracked paths
here contain spaces), and has a negative control so it can fail."""
from __future__ import annotations

import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
# a Password / Passwort / Verify New Password box, then .fill("<literal>") on the same line
FILL_PW = re.compile(r"""(?i)(?:name|label|placeholder)\s*[:=]\s*["'][^"']*(?:pass(?:word|wort)|mot de passe|kennwort)[^"']*["'][^\n]*?\.fill\(\s*["'](?!\s*["'])[^"']{4,}["']""")
RAW_DIRS = ("playrecord/", "agent/recordings/")


def ck(c, name, d=""):
    print(("  ok    " if c else "  FAIL  ") + name + (("   %s" % (d,)) if d not in ("", None) else ""))
    if not c:
        FAILS.append(name)


def tracked() -> list:
    r = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True)
    return [p for p in r.stdout.decode("utf-8", "replace").split("\0") if p]


files = tracked()
ck(len(files) > 50, "git listed the tracked files", len(files))
ck(not [f for f in files if f.startswith(RAW_DIRS)], "no RAW recording is tracked (playrecord/, agent/recordings/)",
   [f for f in files if f.startswith(RAW_DIRS)][:5])
hits = []
for f in files:
    if not f.endswith((".py", ".ts", ".js", ".json", ".md", ".txt")) or f == "tests/test_no_recorded_passwords.py":
        continue
    try:
        with open(os.path.join(ROOT, f), encoding="utf-8", errors="replace") as fh:
            if FILL_PW.search(fh.read()):
                hits.append(f)
    except OSError:
        continue
ck(not hits, "no tracked file types a literal into a Password box (the codegen shape)", hits[:5])
ck(bool(FILL_PW.search('page.get_by_role("textbox", name="Verify New Password").fill("S3cret-x")')),
   "NEGATIVE: the codegen line that leaked IS caught")
ck(bool(FILL_PW.search("await page.getByRole('textbox', { name: 'Password' }).fill('S3cret-x');")),
   "NEGATIVE: the TypeScript codegen shape is caught too")
ck(not FILL_PW.search('page.get_by_role("textbox", name="Password").fill(pw)'),
   "...and code that fills a VARIABLE is not")
print("-" * 70)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
