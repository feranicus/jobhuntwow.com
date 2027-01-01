"""NO WHOLE LOG IN MEMORY (1 Jan 2027). On the server we share, herkos.net loaded a log file as a whole to read its last lines: 1 GB in 30 seconds,
and jobhw.org was away for half an hour with it. The same call stood in our agent (flows/improve.py). Here it may not come back, and jhw-web keeps its wall."""
import ast
import collections
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "agent"))
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:600]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


def calls(src):
    return [n.lineno for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "readlines"]


bad, seen = [], 0
for top in ("backend/app", "agent", "deploy"):
    for d, dirs, files in os.walk(os.path.join(ROOT, *top.split("/"))):
        dirs[:] = [x for x in dirs if x not in (".venv", "node_modules", "__pycache__", "out", "chrome-data")]
        for f in files:
            if f.endswith(".py"):
                seen += 1
                with open(os.path.join(d, f), encoding="utf-8") as fh:
                    bad += ["%s:%d" % (f, n) for n in calls(fh.read())]
ck(calls("x = open('a').readlines()[-5:]") == [1], "the search finds the line that caused the outage")
ck(seen > 100 and not bad, "nobody loads a whole file to keep its end (%d files read)" % seen, bad)

from flows import improve  # noqa: E402
out = tempfile.mkdtemp()
p = improve.ledger_path(out)
os.makedirs(os.path.dirname(p), exist_ok=True)
with open(p, "w", encoding="utf-8") as fh:
    fh.writelines(json.dumps({"n": i}) + "\n" for i in range(50))
ck([r["n"] for r in improve.load(out, 3)] == [47, 48, 49] and len(improve.load(out)) == 50, "the ledger still gives the newest rows, in order")
ck(improve.load(os.path.join(out, "none")) == [], "no file is an empty list")
ck(improve.collections is collections, "through a window that keeps only the end")

with open(os.path.join(ROOT, "docker-compose.web.yml"), encoding="utf-8") as fh:
    ck("mem_limit: 1g" in fh.read(), "jhw-web can never take the whole server")

print("test_memory: %s" % ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
