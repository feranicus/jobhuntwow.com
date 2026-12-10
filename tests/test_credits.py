"""Every third-party source we fetch from is credited, with a real licence, on a PUBLIC page."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
from app import credits  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


pub = credits.public()
ids = {c["id"] for c in pub["sources"]}
ck(len(ids) == len(pub["sources"]), "credit ids are unique")
for c in pub["sources"]:
    ck(c["licence"] in credits.LICENCES and c["licence_url"].startswith("https://"), "%s: a known licence with a link" % c["id"])
    ck(c["repo"].startswith("https://github.com/") and c["holder"] and c["notice"], "%s: repo, holder and notice" % c["id"])
    ck(os.path.isfile(os.path.join(ROOT, "backend", "app", c["module"])), "%s: names a module that exists" % c["id"], c["module"])

# EVERY MODULE THAT FETCHES A THIRD-PARTY GITHUB SOURCE IS CREDITED (derived, not listed by hand).
app_dir = os.path.join(ROOT, "backend", "app")
repos = {c["repo"].split("github.com/")[1].lower() for c in pub["sources"]}
uncredited = []
for fn in sorted(os.listdir(app_dir)):
    if not fn.endswith(".py") or fn == "credits.py":
        continue
    src = open(os.path.join(app_dir, fn), encoding="utf-8").read()
    for owner_repo in set(re.findall(r"(?:github\.com|githubusercontent\.com|api\.github\.com/repos)/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", src)):
        o = owner_repo.lower().rstrip(".")
        o = re.sub(r"/(main|contents|commits)$", "", o)
        if o.split("/")[0] in ("jobhw", "feranicus"):
            continue
        if not any(o == r or o.startswith(r.split("/")[0] + "/") for r in repos):
            uncredited.append((fn, o))
ck(not uncredited, "every GitHub source a module fetches is credited", uncredited)

# PUBLIC, and reachable by a person who is not signed in
main = open(os.path.join(app_dir, "main.py"), encoding="utf-8").read()
m = re.search(r'@app\.get\("/api/credits"\)\ndef public_credits\(\):', main)
ck(m is not None, "GET /api/credits has no session dependency (public by design)")
audit = open(os.path.join(ROOT, "authz_audit.py"), encoding="utf-8").read()
ck('("GET", "/api/credits")' in audit, "and it is NAMED in authz_audit.PUBLIC_OK")
app_jsx = open(os.path.join(ROOT, "frontend", "src", "App.jsx"), encoding="utf-8").read()
ck(app_jsx.count('<Route path="/credits" element={<Credits />} />') == 2, "the /credits page is in BOTH route trees (signed out and in)")
landing = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
ck('href="/credits"' in landing, "the public landing page links to it")
print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
