"""A CHANGE OF THE ARCHITECTURE IS A CHANGE OF ITS DRAWING (2026-12-29, his order: "if we are doing major architecture change ... we must change the architecture docs including the svg file").
Nobody has to remember it: every list below is DERIVED from the code, and a part that the drawing or FACTS.md does not name stops the release. The repair is always the same:
name it in docs/build_architecture_svg.py and docs/onboarding/FACTS.md, then run docs/build_architecture_svg.py. No network."""
import glob
import html
import importlib.util
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:700]) if d and not c else ""))
    if not c:
        FAILS.append(m)


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as fh:
        return fh.read()


def label_words(svg):
    """The labels in reading order, without layout: a machine without the font wraps lines elsewhere, the words stay."""
    return re.sub(r"As built, \S+", "As built", " ".join(html.unescape(" ".join(re.findall(r"<text[^>]*>(.*?)</text>", svg, re.S))).split())).split()


def names(tree):
    return sorted(os.path.basename(f) for f in glob.glob(os.path.join(ROOT, *tree, "*.py")) if not re.match(r"test_|__init__", os.path.basename(f)))


SVG, FACTS = read("docs", "autopilot_architecture.svg"), read("docs", "onboarding", "FACTS.md")
DRAWN = " ".join(label_words(SVG))

print("[1] the drawing is the one its builder makes today")
spec = importlib.util.spec_from_file_location("arch", os.path.join(ROOT, "docs", "build_architecture_svg.py"))
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)
now, had = label_words(B.build()), label_words(SVG)
diff = next((i for i, (a, b) in enumerate(zip(now, had)) if a != b), None if len(now) == len(had) else min(len(now), len(had)))
ck(diff is None, "docs/autopilot_architecture.svg is up to date (run docs/build_architecture_svg.py)", diff is not None and "new: %s | old: %s" % (" ".join(now[diff:diff + 8]), " ".join(had[diff:diff + 8])))

print("[2] every part of the code has a name in the documents")
for tree in (("backend", "app"), ("agent", "flows"), ("agent",)):
    ns = names(tree)
    lost = [n for n in ns if not re.search(r"(?<![\w.])%s" % re.escape(n), FACTS + " " + DRAWN)]
    ck(len(ns) >= 5 and not lost, "%s: all %d modules are in FACTS.md or in the drawing" % ("/".join(tree), len(ns)), lost)
routes = sorted(set(re.findall(r'@app\.\w+\("/api/autopilot/worker/([\w-]+)', read("backend", "app", "main.py"))))
lost = [r for r in routes if r not in FACTS + DRAWN]
ck(len(routes) > 20 and not lost, "every door between the worker and the site", lost)
boxes = sorted(set(re.findall(r"container_name:\s*(jhw-ap-[a-z]+)\s*$", read("agent", "docker-compose.autopilot.yml"), re.M)))
ck(len(boxes) >= 5 and all(b in DRAWN for b in boxes), "every container of the twin is drawn", [b for b in boxes if b not in DRAWN])

print("[3] who uses AI, and where")
part = DRAWN[DRAWN.index("JEV - TypeSafe"):][:1500]
jev = set()
for f in glob.glob(os.path.join(ROOT, "backend", "app", "*.py")):
    with open(f, encoding="utf-8") as fh:
        if os.path.basename(f) not in ("jev.py", "proxy.py", "main.py") and re.search(r"\b_?jev\d?\.(yes|vote|system_one)\b", fh.read()):
            jev.add(os.path.basename(f))
ck({"qualify.py", "samejob.py"} <= jev and all(n in part for n in jev), "every use of Jev stands in Jev's box", sorted(n for n in jev if n not in part))
ck("Exa.ai" in DRAWN and "EXA.AI - WEB SEARCH" in DRAWN and all(n in DRAWN for n in ("employer_mail.py", "people_graph.py", "people_search.py")), "Exa.ai is drawn, with what it finds")
steps = [re.sub(r"^\d+ ", "", s[0]) for s in B.PROCESS]
ck(steps == ["FIND", "SORT OUT + SCORE", "TAILOR", "FIND THE COMPANY AND ITS PEOPLE", "EMAILS", "LINKEDIN", "FORMS", "PROOF", "LEARN"], "the business process has its nine steps, emails and LinkedIn before the forms", steps)
cited = set(re.findall(r"\b([a-z_]+\.py)\b", str(B.PROCESS)))
have = set(names(("backend", "app")) + names(("agent", "flows")))
ck(cited and cited <= have, "every file the process names exists", sorted(cited - have))

print("[4] the numbers of FACTS.md are the numbers of the code")
for var, src in (("JHW_DAILY_USD", "llm_meter.py"), ("JHW_AUTOPILOT_DAILY_USD", "llm_meter.py"), ("JHW_PEOPLE_DAILY_USD", "llm_meter.py"), ("JHW_ELECTRONIC_DAILY_USD", "llm_meter.py"), ("JHW_PEOPLE_DAILY_SEARCHES", "people_search.py"), ("AUTOPILOT_EMAIL_DAY_MAX", "mailapply.py")):
    m, f = re.search(r'"%s", "([\d.]+)"' % var, read("backend", "app", src)), re.search(r"`%s` ([\d.]+\d)" % var, FACTS)
    ck(m and f and float(m.group(1)) == float(f.group(1)), var, (m and m.group(1), f and f.group(1)))

print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
