"""EVERY HOOK RUNS ON EVERY RENDER (2026-12-20). A `useState` placed below `if (!s || !s.allowed) return ...` in
Job Scout made the second render call one hook more than the first: React error #310, and production Job Scout
was a red error box. esbuild builds it, the symbol check passes it - only RUNNING it fails (PARSE is not RUN).
This reads every component in frontend/src and fails on a hook call that follows an early return in the SAME
function body. Offline, no node."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "frontend", "src")
FAILS = []
HOOK = re.compile(r"\buse[A-Z]\w*\s*\(")
FUNC = re.compile(r"^(export\s+default\s+)?function\s+([A-Z]\w*)\s*\(|^const\s+([A-Z]\w*)\s*=\s*\(")


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


def violations(text: str) -> list:
    """[(component, line_no, line)] - a hook called at a component's BODY level after an early return. The body
    level is read from the indentation this codebase uses (component at column 0, its statements at exactly two
    spaces): brace counting is fooled by multi-line template literals and JSX, indentation is not."""
    out, comp, returned = [], None, False
    for n, raw in enumerate(text.splitlines(), 1):
        m = FUNC.match(raw)
        if m:
            comp, returned = m.group(2) or m.group(3), False
            continue
        if comp and raw.startswith("}"):
            comp = None
            continue
        if not comp or not re.match(r"  \S", raw):
            continue                                   # not a statement of the component body itself
        code = re.sub(r"//.*$", "", raw)
        if re.match(r"\s*(if\s*\(.*\)\s*)?return\b", code) and not re.match(r"\s*return\s*\(\s*$", code):
            returned = True
        elif returned and HOOK.search(code):
            out.append((comp, n, raw.strip()[:100]))
    return out


files = []
for base, _, names in os.walk(SRC):
    files += [os.path.join(base, f) for f in names if f.endswith(".jsx")]
ck(len(files) >= 10, "the components were found (else this is vacuous)", len(files))
for f in sorted(files):
    v = violations(open(f, encoding="utf-8").read())
    ck(not v, "%s: no hook after an early return" % os.path.relpath(f, ROOT), v)
BAD = '''function Demo() {
  const [s, setS] = useState(null);
  if (!s) return <p>x</p>;
  const [open, setOpen] = useState(false);
  return (<div/>);
}
'''
ck(violations(BAD) == [("Demo", 4, "const [open, setOpen] = useState(false);")],
   "NEGATIVE: the exact shape that broke Job Scout IS caught", violations(BAD))
GOOD = '''function Demo() {
  const [s, setS] = useState(null);
  const [open, setOpen] = useState(false);
  const go = () => { if (!s) return; setOpen(true); };
  useEffect(() => { if (!s) return undefined; return () => {}; }, [s]);
  if (!s) return <p>x</p>;
  return (<div/>);
}
'''
ck(violations(GOOD) == [], "a return INSIDE a callback or effect is not an early return of the component")
print("-" * 70)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
