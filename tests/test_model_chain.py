"""test_model_chain.py - no SHIPPING code may name a model DigitalOcean has retired.

THE DEFECT THIS EXISTS FOR, measured 8 Dec 2026. DigitalOcean retired `deepseek-3.2` on 23 Nov.
It was still the head of `resume_consensus.CHAIN`, the main model for FIVE roles in `llm.py`
(answer, driver, extract, content, chat), the last rung of two fallback ladders, and the panel's
short-quorum fallback in `quorum.py`. None of that failed loudly: `verified_model_for()` catches a
dead id at RUN time and walks the ladder, so the only symptom was every one of those paths paying
a 404 before it answered, on every call, for a fortnight.

Fixing the constants is one instance. The CLASS is that a model id is an EXTERNAL FACT which
changes without telling us, and it had NINE homes in this repo. So this check DERIVES the set from
the tree: give it the retirement dates (which arrive by email, as data, in `RETIRED_MODELS`) and
it names every straggler. The next deprecation is one red check with a list, not a grep somebody
has to remember to run.

WHAT IS AND IS NOT A HOME. Prose may discuss a retired model - the comments explaining WHY it was
replaced are the most valuable lines in those files and deleting them loses the reasoning. What
may not survive is an ASSIGNMENT: a value a running process would send to the API. So comments,
docstrings and markdown are stripped first, and the fixtures that deliberately exercise a dead id
declare themselves. (Strip before grepping: a check in this estate has matched its own
explanatory comment five separate times.)
"""
from __future__ import annotations

import ast
import io
import os
import re
import sys
import tokenize

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "backend", "app"))

FAILS = []


def check(ok, msg, extra=""):
    print(("  ok    " if ok else "  FAIL  ") + msg + (("   " + str(extra)[:140]) if extra else ""))
    if not ok:
        FAILS.append(msg)


# --------------------------------------------------------------------------- the retired set
def retired() -> dict:
    """ONE HOME: resume_consensus.RETIRED_MODELS, read as source so this needs no dependencies."""
    src = open(os.path.join(ROOT, "backend", "app", "resume_consensus.py"), encoding="utf-8").read()
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "RETIRED_MODELS":
            return dict(ast.literal_eval(node.value))
    return {}


def chain() -> list:
    src = open(os.path.join(ROOT, "backend", "app", "resume_consensus.py"), encoding="utf-8").read()
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "CHAIN":
            return list(ast.literal_eval(node.value))
    return []


# --------------------------------------------------------------------------- the shipping tree
# What actually runs in the container that serves jobhw.org, plus the gate that decides whether it
# ships. The apply sandbox under agent/ is a SEPARATE product that runs on the operator's PC with
# its own catalog check; it is listed so the report can say so rather than stay silent (class 37).
SHIPS = ("backend/app", "deploy/stagegate")
OTHER = ("agent", "model-selection-toolkit")
SKIP_DIRS = {"__pycache__", "node_modules", ".git", "dist", "tests"}

# A SELFTEST FIXTURE MAY NAME A DEAD MODEL ON PURPOSE - that is what a fixture is for, and the
# `_selftest()` body is by construction not what the container calls. So the exemption is DERIVED
# from the code's own structure (an AST line range), not from a magic comment anybody can sprinkle
# on the line they want to silence. The one thing a marker buys - "I meant this" - the function
# name already says.
# ONLY the selftest entry points. `main` was in this tuple for about a minute and it is exactly
# the kind of exemption that blinds a guard: main() is a real entry point, not a fixture, and
# including it silently dropped a live assignment in agent/flows/presubmit.py from the report.
TEST_FUNCS = ("_selftest", "selftest")


def strip_comments(src: str) -> str:
    """Comments and docstrings out. Everything left is something a process would execute."""
    out = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.COMMENT:
                continue
            if tok.type == tokenize.STRING and len(tok.string) > 200:
                continue                      # a long literal is prose, not a model id
            out.append(tok)
        return tokenize.untokenize(out)
    except Exception:
        return re.sub(r"^\s*#.*$", "", src, flags=re.M)


def selftest_spans(src: str) -> list:
    """[(first, last)] line ranges of the file's own test functions, by AST - never by name match
    on a line, which would also catch a call to one."""
    try:
        tree = ast.parse(src)
    except Exception:
        return []
    out = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in TEST_FUNCS:
            out.append((node.lineno, getattr(node, "end_lineno", node.lineno)))
    return out


def homes(roots, ids) -> list:
    """[(path, lineno, model, line)] - every ASSIGNMENT of a retired id that SHIPS.

    Line numbers come from the RAW file (so they match what an editor shows), while the match is
    made on the comment-stripped text, so neither an explanation nor a docstring can trip it."""
    pat = re.compile(r"""(=|:|,|\[|\()\s*["'](%s)["']"""
                     % "|".join(re.escape(i) for i in sorted(ids)))
    found = []
    for rel in roots:
        base = os.path.join(ROOT, rel)
        for dirpath, dirnames, files in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for f in sorted(files):
                if not f.endswith(".py"):
                    continue
                p = os.path.join(dirpath, f)
                raw = open(p, encoding="utf-8", errors="replace").read()
                spans = selftest_spans(raw)
                stripped = strip_comments(raw).splitlines()
                rawlines = raw.splitlines()
                for i, line in enumerate(stripped, 1):
                    m = pat.search(line)
                    if not m:
                        continue
                    # Locate the real line: untokenize can shift, so anchor on the id itself.
                    lineno = i
                    if i - 1 >= len(rawlines) or m.group(2) not in rawlines[i - 1]:
                        cand = [k + 1 for k, rl in enumerate(rawlines) if m.group(2) in rl]
                        if cand:
                            lineno = min(cand, key=lambda c: abs(c - i))
                    if any(a <= lineno <= b for a, b in spans):
                        continue                 # a fixture inside the file's own selftest
                    found.append((os.path.relpath(p, ROOT).replace("\\", "/"),
                                  lineno, m.group(2), rawlines[lineno - 1].strip()[:90]))
    return found


print("=" * 78)
print("model chain: nothing that ships may call a model that no longer exists")
print("=" * 78)

RET = retired()
CHAIN = chain()
check(bool(RET), "the retired set is declared as DATA (resume_consensus.RETIRED_MODELS)",
      ", ".join("%s %s" % (k, v) for k, v in sorted(RET.items())))
check(bool(CHAIN), "the tailor chain is readable", CHAIN)

# ---- 1. the chain itself -----------------------------------------------------------------
check(all(m not in RET for m in CHAIN),
      "no model in the tailor CHAIN is retired",
      [m for m in CHAIN if m in RET] or "clean")
check(CHAIN and CHAIN[0] not in RET,
      "the HEAD is live - a retired head means every tailor pays a 404 before it answers",
      CHAIN[0] if CHAIN else "?")

# ---- 2. four vendors, because a 429 is provider-wide --------------------------------------
VENDOR = (("deepseek", "deepseek"), ("mistral", "mistral"), ("kimi", "moonshot"),
          ("moonshot", "moonshot"), ("gpt-oss", "openai"), ("openai", "openai"),
          ("llama", "meta"), ("gemma", "google"), ("nemotron", "nvidia"), ("glm", "zhipu"),
          ("qwen", "alibaba"))


def vendor_of(mid: str) -> str:
    low = (mid or "").lower()
    for frag, v in VENDOR:
        if frag in low:
            return v
    return "?"


vendors = {vendor_of(m) for m in CHAIN}
check(len(vendors) == len(CHAIN) and "?" not in vendors,
      "every model in the chain is a DIFFERENT vendor - no shared failure domain",
      sorted(vendors))

# ---- 3. every home in the shipping tree ----------------------------------------------------
ship_homes = homes(SHIPS, RET)
check(not ship_homes,
      "NO shipping file assigns a retired model id (%s)" % ", ".join(SHIPS),
      ship_homes or "clean")
for path, line, mid, text in ship_homes:
    print("          %s:%d  %s  ->  %s" % (path, line, mid, text))

# ---- 4. the rest of the tree is REPORTED, never silently ignored ---------------------------
other_homes = homes(OTHER, RET)
print("  note  %d assignment(s) of a retired id outside the shipping tree (%s) - these run on "
      "the operator's PC, not in the container that serves the site:"
      % (len(other_homes), ", ".join(OTHER)))
for path, line, mid, _ in other_homes[:12]:
    print("          %s:%d  %s" % (path, line, mid))
# `check(True, ...)` was here, which is a line that cannot fail - decoration, not a check. The
# REPORTABLE property is that the listing is complete: every file the walk found is named, so a
# truncated report cannot read as a short one.
check(all(isinstance(h, tuple) and len(h) == 4 for h in other_homes)
      and len(other_homes) <= 12,
      "every assignment outside the shipping tree is NAMED, not just counted "
      "(%d found, all printed)" % len(other_homes),
      "truncated at 12" if len(other_homes) > 12 else "complete")

# ---- 5. the panel reads the chain, it does not retype it -----------------------------------
qsrc = strip_comments(open(os.path.join(ROOT, "deploy", "stagegate", "quorum.py"),
                           encoding="utf-8").read())
check("_chain_head()" in qsrc,
      "the gate panel's short-quorum fallback READS the chain head rather than naming a model")

# ---- 6. the suffix is part of the id --------------------------------------------------------
# `deepseek-v4.1-flash` and `deepseek-v4.1-flash-1017` are DIFFERENT models. A head that lost its
# suffix would pass every check above and 404 on every call.
head = CHAIN[0] if CHAIN else ""
llm_src = open(os.path.join(ROOT, "backend", "app", "llm.py"), encoding="utf-8").read()
check(head and head in llm_src,
      "llm.py's roles use the chain head VERBATIM, suffix included", head)

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
