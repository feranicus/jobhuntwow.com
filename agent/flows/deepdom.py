"""ONE home for reading a page that is built from web components (2026-12-23). Imported by every reader."""
from __future__ import annotations

# WEB COMPONENTS (2026-12-23). `document.querySelectorAll` stops at a shadow root, and SmartRecruiters draws its whole
# application form inside them. MEASURED on a live AbbVie page: 1 control for the plain DOM ("Apply With Indeed"), 20 for
# a person. That one button was clicked, refused and asked about 95 times (Nagarro, Bosch, Miratech, Sigma, Nielsen...)
# while First name, Last name and Email sat on the screen. Every reader and every setter below goes through these two:
#   $$(css) = querySelectorAll across every OPEN shadow root, in reading order;   $1(css) = the first hit of it.
# Playwright's own locators already cross open shadow roots, so the executor needed no change.
DEEP_JS = r"""
  const $$ = (css) => { const out = []; const walk = (root) => { for (const e of root.querySelectorAll('*')) {
      if (e.matches(css)) out.push(e); if (e.shadowRoot) walk(e.shadowRoot); } };
    if (![...document.querySelectorAll('*')].some(e => e.shadowRoot)) return [...document.querySelectorAll(css)];
    walk(document); return out; };
  const $1 = (css) => { if (!css) return null; const e = document.querySelector(css); if (e && !e.shadowRoot) return e; return $$(css)[0] || e; };
  const hostOf = (e) => { const r = e.getRootNode(); return r && r.host ? r.host : null; };
  const upOf = (e) => e.parentElement || hostOf(e);
  const within = (box, e) => { for (let u = e; u; u = upOf(u)) if (u === box) return true; return false; };
"""


def deep(js: str) -> str:
    """The script with DEEP_JS inside its arrow function, and its document-wide lookups made shadow-aware. PURE."""
    head, body = js.split("=> {", 1)
    body = body.replace("[...document.querySelectorAll(", "[...$$(").replace("document.querySelectorAll(", "$$(")
    return head + "=> {" + DEEP_JS + body.replace("document.querySelector(", "$1(")


def selftest() -> int:
    fails = []
    out = deep("(a) => { [...document.querySelectorAll('x')]; document.querySelectorAll('y').forEach(e => e); return document.querySelector(a); }")
    if out.count("$$('x')") != 1 or "$$('y').forEach" not in out or "return $1(a)" not in out or out.count("const $$ =") != 1:
        fails.append("every document-wide lookup goes through $$ / $1")
    if "document.querySelectorAll(css)" not in out:
        fails.append("a page without components keeps the browser's own fast path")
    for f in fails:
        print("  FAIL  " + f)
    print("deepdom selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(selftest())
