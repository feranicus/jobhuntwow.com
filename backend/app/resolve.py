"""WHERE DOES HE REALLY APPLY? - the employer's own posting for a job a BOARD listed (2026-12-11).

Jobicy listed Canonical's "Public Cloud Project Manager" and hid the employer link behind a sign-up
wall with a human check. The engine then spent 17 minutes on Jobicy. His rule: never apply on such a
portal - go to the employer's own posting. This module answers from OUR OWN job index (the ATS
boards directory + the daily feed: tens of thousands of postings read straight from Greenhouse,
Lever, Ashby, Workday ...). The worker adds a web X-ray search when this finds nothing.

ARITHMETIC, NOT A MODEL: the company must match and the title must match word for word (case,
punctuation, gender tags like (m/w/d) and H/F ignored). Two different postings that match equally
well = no answer - never a guess."""
from __future__ import annotations

import re

_NOISE = re.compile(r"\((?:m/w/d|w/m/d|f/h|h/f|h/f/x|m/f/d|all genders)\)|\b(?:m/w/d|f/h|h/f)\b", re.I)
_LEGAL = re.compile(r"\b(inc|ltd|llc|gmbh|ag|sa|sas|plc|bv|co|corp|corporation|limited|group)\b\.?", re.I)
BOARD_HOSTS = ("jobicy.com", "himalayas.app", "jooble.", "adzuna.", "talent.com", "welcometothejungle.com",
               "remoteok.com", "weworkremotely.com", "remotive.com", "jobgether.com", "builtin.com",
               "wellfound.com", "workingnomads.com", "indeed.", "glassdoor.", "stepstone.", "xing.com", "linkedin.com",
               "jobsbylevel.com", "arbeitsagentur.de")


def norm_title(t: str) -> str:
    t = _NOISE.sub(" ", str(t or "").lower())
    return " ".join(re.findall(r"[a-z0-9À-ɏЀ-ӿ]+", t))


def norm_company(c: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", _LEGAL.sub(" ", str(c or "").lower())))


def pick(title: str, company: str, jobs: list) -> dict:
    """PURE. jobs: [{company, role, url}] -> {url, why} or {url: '', why}."""
    want_t, want_c = norm_title(title), norm_company(company)
    if not want_t or not want_c:
        return {"url": "", "why": "no title or no company to match on"}
    hits = []
    for j in jobs or []:
        u = str(j.get("url") or "")
        if not u.startswith("http") or any(b in u.lower() for b in BOARD_HOSTS):
            continue
        if norm_company(j.get("company")) != want_c:
            continue
        if norm_title(j.get("role") or j.get("title")) != want_t:
            continue
        hits.append(u)
    hits = sorted(set(hits))
    if len(hits) == 1:
        return {"url": hits[0], "why": "the same title at the same company in our ATS index"}
    if len(hits) > 1:
        return {"url": "", "why": "%d postings match equally well - not guessing" % len(hits)}
    return {"url": "", "why": "not in our ATS index"}


def employer_posting(title: str, company: str, search=None) -> dict:
    """Never raises."""
    try:
        if search is None:
            from . import ats_feed
            search = ats_feed.search
        r = search(query=title, company=company, translate=False, limit=50)
        return pick(title, company, (r or {}).get("jobs") or [])
    except Exception as e:
        return {"url": "", "why": "index lookup failed: %s" % type(e).__name__}


if __name__ == "__main__":
    import sys
    fails = []

    def ck(c, name, d=""):
        print(("  ok   " if c else "  FAIL ") + name + (("  - %s" % (d,)) if d else ""))
        if not c:
            fails.append(name)
    J = [{"company": "Canonical Ltd", "role": "Public Cloud Project Manager", "url": "https://job-boards.greenhouse.io/canonical/jobs/7"},
         {"company": "Canonical", "role": "Public Cloud Project Manager - EMEA", "url": "https://job-boards.greenhouse.io/canonical/jobs/8"},
         {"company": "Canonical", "role": "Public Cloud Project Manager", "url": "https://jobicy.com/jobs/1"},
         {"company": "Other", "role": "Public Cloud Project Manager", "url": "https://boards.greenhouse.io/other/jobs/9"}]
    r = pick("Public Cloud Project Manager", "Canonical", J)
    ck(r["url"].endswith("/canonical/jobs/7"), "his Canonical example resolves to Canonical's own Greenhouse posting", r)
    ck(pick("Projektleiter (m/w/d)", "Acme GmbH", [{"company": "ACME", "role": "Projektleiter", "url": "https://x.personio.de/job/1"}])["url"],
       "gender tags and legal suffixes do not stop a match")
    ck(not pick("Public Cloud Project Manager", "Canonical", J[2:3])["url"], "a board URL is never an answer")
    ck(not pick("Project Manager", "Canonical", J)["url"], "a different title is not a match (no fuzzy guess)")
    two = J + [{"company": "Canonical", "role": "Public Cloud Project Manager", "url": "https://job-boards.greenhouse.io/canonical/jobs/99"}]
    ck(not pick("Public Cloud Project Manager", "Canonical", two)["url"], "two equal matches = no answer", pick("Public Cloud Project Manager", "Canonical", two)["why"])
    ck(employer_posting("x", "y", search=lambda **k: (_ for _ in ()).throw(OSError("down")))["url"] == "",
       "a broken index is no answer, never an exception")
    print("resolve selftest: %d check(s) failed" % len(fails))
    sys.exit(1 if fails else 0)
