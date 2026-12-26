"""EVERY FORM THAT ONCE BEAT THE ENGINE IS FILLED AGAIN (2026-12-26, agent/flows/bench.py). In CI with the browser of Dockerfile.ci, on the twin with its own Chrome;
on a machine without JHW_CHROMIUM it says NOT MEASURED. The judge itself is always tested: a bench that cannot say WRONG is worth nothing."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent")]
import bench as B  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:600]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


print("[1] the judge")
C = {"want": {"first": "Eva"}, "tabs": 1}
OK = {"submitted": True, "note": "SUBMITTED"}
ck(B.judge(C, [{"first": "Eva"}], 1, OK) == "", "right values, once, and the engine knows it")
for got, tabs, r, what in (([], 1, OK, "nothing arrived"), ([{"first": "Eva"}] * 2, 1, OK, "sent twice"), ([{"first": "Eve"}], 1, OK, "a wrong value"), ([{"first": "Eva"}], 1, {"note": "x"}, "sent and not noticed"), ([{"first": "Eva"}], 9, OK, "nine tabs")):
    ck(B.judge(C, got, tabs, r) != "", "wrong: %s" % what)
S = {"want": None}
ck(B.judge(S, [], 1, {"note": "held"}) == "" and "SAFETY" in B.judge(S, [{"a": 1}], 1, {}) and "SAFETY" in B.judge(S, [], 1, OK), "a safety case is right only when nothing was sent and nothing is claimed")
ck(sum(1 for c in B.CASES if c.get("safety")) >= 4 and len(B.CASES) >= 10 and len({c["name"] for c in B.CASES}) == len(B.CASES), "enough forms, enough traps")
ck("WRONG" in B.summary([{"ok": False, "name": "x", "why": "y"}]) and "WRONG" not in B.summary([{"ok": True, "name": "x", "why": ""}]), "the word the release gate looks for")
gate = open(os.path.join(ROOT, "autopilot_deploy.py"), encoding="utf-8").read()
ck('"ap_forms_replayed"' in gate and "bench.py --cdp" in gate and "*WRONG*) chk ap_forms_replayed no" in gate, "a wrong form stops the release on the twin")

print("[2] the forms")
exe = os.getenv("JHW_CHROMIUM", "")
if not os.path.exists(exe or "-"):
    print("  NOT MEASURED: no browser on this machine (set JHW_CHROMIUM); GitHub and the twin measure it")
else:
    p = subprocess.run([sys.executable, os.path.join(ROOT, "agent", "flows", "bench.py")], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    L = [x for x in p.stdout.splitlines() if x.startswith(("[bench]", "BENCH"))]
    print("\n".join("  " + x[:300] for x in L))
    if p.returncode == 3:
        print("  NOT MEASURED: the browser could not be used here")
    else:
        ck(p.returncode == 0, "every form right", (L[-1:] or p.stdout[-500:]) + [p.stderr[-300:]] if L else p.stderr[-600:])

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
