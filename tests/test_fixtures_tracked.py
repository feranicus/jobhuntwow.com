"""Every fixture a gate-run file opens must be TRACKED by git.

2026-12-12: agent/.gitignore `*.json` hid agent/flows/fixtures/formschema/*.json.
Green on the laptop (the files exist on disk), red in CI (the checkout has none).
This guard reads the fixture paths each test names and asks git, not the disk.
"""
import os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILED = 0


def ck(ok, name, detail=""):
    global FAILED
    print(f"  {'ok  ' if ok else 'FAIL'}  {name}   {detail}")
    if not ok:
        FAILED += 1


def tracked():
    r = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True)
    if r.returncode != 0:
        return None
    return set(r.stdout.decode("utf-8", "replace").split("\0")) - {""}


FIX_RX = re.compile(r'"fixtures",\s*"([\w-]+)",\s*"([\w.-]+\.json)"')


def referenced():
    out = set()
    for rel in ("tests/test_autopilot.py", "agent/flows/formschema.py"):
        src = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        for sub, name in FIX_RX.findall(src):
            out.add(f"agent/flows/fixtures/{sub}/{name}")
    # formschema's selftest joins (fx, "<file>.json") with fx = fixtures/formschema
    src = open(os.path.join(ROOT, "agent/flows/formschema.py"), encoding="utf-8").read()
    for name in re.findall(r'os\.path\.join\(fx,\s*"([\w.-]+\.json)"\)', src):
        out.add(f"agent/flows/fixtures/formschema/{name}")
    return out


def main():
    print("[fixtures] every fixture a gate reads is in git, not only on this disk")
    refs = referenced()
    ck(len(refs) >= 2, "the fixture references were found (else this is vacuous)", sorted(refs))
    t = tracked()
    if t is None:
        print("  skip  NOT MEASURED - git ls-files failed (not a checkout)")
        return 0
    missing = sorted(r for r in refs if r not in t)
    ck(not missing, "every referenced fixture is TRACKED", missing or "none")
    ign = subprocess.run(["git", "check-ignore", "--no-index", "agent/flows/fixtures/formschema/x.json"],
                         cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    ck(ign.returncode == 1, "a NEW fixture json would not be ignored either", ign.stdout.strip() or "not ignored")
    print(f"fixtures: {FAILED} check(s) failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
