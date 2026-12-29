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


# the names a board writes where the employer belongs; agent/flows/employer_mail.py::BOARD_NAME is the same list (tests/test_employer_site.py compares them)
BOARD_NAME = re.compile(r"\s*(jobicy|jobgether|himalayas(\.app)?|remote ?ok|we ?work ?remotely|working ?nomads|jobs ?by ?level|jooble|adzuna|remotive|built ?in)(\.(com|io|co))?\s*", re.I)


def true_employer(title: str, company: str) -> tuple:
    """PURE. (title, employer). "Director of Research at Deepgram - Jobicy", company "Jobicy" -> "Director of Research", "Deepgram" (29 Dec 2026: Jobicy got the letters for Deepgram and Prime Intellect). Everything else stays as it is."""
    t, c = " ".join(str(title or "").split()), str(company or "").strip()
    if not BOARD_NAME.fullmatch(c):
        return title, company
    m = re.fullmatch(r"(.{3,}?)\s*(?:[-|\u2013\u2014]\s*)?(?:%s)?" % BOARD_NAME.pattern.replace(r"\s*", ""), t, re.I)
    m = re.fullmatch(r"(.{3,})\s+(?:at|@|bei)\s+([A-Z0-9][^|]{1,60})", m.group(1) if m else t)
    return (m.group(1).strip(" -|"), m.group(2).strip(" -|")) if m and not BOARD_NAME.fullmatch(m.group(2)) else (title, company)


def norm_title(t: str) -> str:
    t = _NOISE.sub(" ", str(t or "").lower())
    return " ".join(re.findall(r"[a-z0-9À-ɏЀ-ӿ]+", t))


def norm_company(c: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", _LEGAL.sub(" ", str(c or "").lower())))


def slugs(company: str) -> list:
    """PURE. The names a company's own ATS page may have: "Apex IT" -> apexit, apex-it. The WHOLE name only: "pulse" for "Pulse Labs AI" is another firm."""
    w = norm_company(company).split()
    out = []
    for s in ("".join(w), "-".join(w), "".join(re.findall(r"[a-z0-9]+", str(company or "").lower()))):
        if len(s) >= 3 and s not in out:
            out.append(s)
    return out


def _land(loc: str) -> set:
    """PURE. What a location says, coarse: {'us'}, {'colombia'}, {'germany', 'berlin'}; empty = nothing."""
    from . import usjob as _us
    t = str(loc or "")
    if _us.is_us(re.sub(r"(?i)\bonly\b", "", t)):
        return {"us"}
    return {w for w in re.findall(r"[a-z\u00c0-\u024f]{3,}", t.lower())} - {"remote", "hybrid", "only", "full", "time", "anywhere", "worldwide", "and", "the"}


READ_S = 12
LIVE_ATS = ("greenhouse", "lever", "ashby", "workable", "smartrecruiters", "recruitee", "personio", "teamtailor", "breezy", "pinpoint", "rippling", "bamboohr")


def live(title: str, company: str, location: str = "", opener=None, readers=None) -> dict:
    """THE EMPLOYER'S OWN JOB PAGE, ASKED NOW (26 Dec, Apex IT: Himalayas hides the employer behind a sign-up, our index did not know the company, and its
    Greenhouse page carries the job). The public job lists of twelve ATS are asked for a board with exactly this company's name; the title must match word for
    word. MEASURED on 35 of his Himalayas jobs: 8 found. Never raises."""
    import concurrent.futures as cf
    import urllib.request
    from . import boards_sweep as _bs
    want, op = norm_title(title), opener or urllib.request.urlopen
    if not want or not slugs(company):
        return {"url": "", "why": "no title or no company to look for"}
    rd = readers or {k: _bs.READERS[k] for k in LIVE_ATS}

    def ask(a, s):
        rows = []
        try:
            for n, (t, loc, u, *_x) in enumerate(rd[a](s, lambda req, timeout=0: op(req, timeout=READ_S))):
                rows.append((t, loc, u))
                if n > 1500:
                    break
        except Exception:
            pass                                      # no such board, or no answer: both mean "not here"
        return a, s, rows
    seen, hits, ex = [], {}, cf.ThreadPoolExecutor(max_workers=12)
    jobs = [ex.submit(ask, a, s) for s in slugs(company) for a in rd]
    try:
        for f in cf.as_completed(jobs, timeout=35):
            a, s, rows = f.result()
            if rows:
                seen.append("%s/%s (%d jobs)" % (a, s, len(rows)))
            for t, loc, u in rows:
                if norm_title(t) == want and str(u or "").startswith("http"):
                    hits[u] = str(loc or "")
    except cf.TimeoutError:
        pass
    ex.shutdown(wait=False, cancel_futures=True)
    if len(hits) > 1:                                 # the same title in two countries: the one the board names, else no guess
        w = _land(location)
        same = {u: x for u, x in hits.items() if w and w & _land(x)}
        if not same and not w:                        # the board says no country: a place he rejects as low pay is not the one he means
            from . import lowpay as _lp
            fair = {u: x for u, x in hits.items() if not _lp._region(x)}
            same = fair if fair and len({frozenset(_land(x)) for x in fair.values()}) == 1 else {}
        hits = same or ({} if len({frozenset(_land(x)) for x in hits.values()}) > 1 else hits)
        if not hits:
            return {"url": "", "why": "its own page has this title in several countries and the board does not say which"}
    if hits:
        return {"url": sorted(hits)[0], "why": "the employer's own job page, asked just now"}
    return {"url": "", "why": "the employer's own page was found (%s), but not this job - probably closed" % ", ".join(sorted(seen)[:2]) if seen else "not in our ATS index and no job page under the company's name"}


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


def employer_posting(title: str, company: str, search=None, location: str = "", ask=None) -> dict:
    """Our index first, then the employer's own page, live. Never raises."""
    import os
    got = _indexed(title, company, search)
    if got["url"] or (ask is None and (search is not None or os.environ.get("JHW_EGRESS_LOOKUP") == "0")):
        return got
    try:
        return (ask or live)(title, company, location)
    except Exception as e:
        return {"url": "", "why": got["why"] + "; the employer's page could not be asked (%s)" % type(e).__name__}


def _indexed(title: str, company: str, search=None) -> dict:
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
