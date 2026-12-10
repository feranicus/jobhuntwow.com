"""A company's own careers page -> jobs, via schema.org JobPosting only (jsonld.py + the `careers`
reader + startup_db's fallback when no ATS board is linked). No network."""
import json
import os
import sys
import tempfile
import time
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_TMP = tempfile.mkdtemp()
os.environ["DATA_DIR"] = _TMP
os.environ["JHW_ATS_DB"] = os.path.join(_TMP, "ats_index.sqlite")
os.environ["JHW_BOARDS_DB"] = os.path.join(_TMP, "boards_index.sqlite")
os.environ["JHW_STARTUPDB_DIR"] = os.path.join(_TMP, "startupdb")
os.environ["JHW_BOARDS_PACE_S"] = "0"

from app import boards_sweep as bs  # noqa: E402
from app import jsonld  # noqa: E402
from app import startup_db as sdb  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


today = time.strftime("%Y-%m-%d")
ONE = {"@context": "https://schema.org/", "@type": "JobPosting", "title": "Senior Backend Engineer",
       "datePosted": today, "url": "/careers/senior-backend-engineer",
       "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": "Tel Aviv",
                                                      "addressCountry": "IL"}}}
REMOTE = {"@type": ["JobPosting"], "name": "Data Analyst &amp; BI", "datePosted": today, "jobLocationType": "TELECOMMUTE"}
LIST = {"@context": "https://schema.org", "@type": "ItemList", "itemListElement": [
    {"@type": "ListItem", "position": 1, "item": ONE}, {"@type": "ListItem", "position": 2, "item": REMOTE}]}
GRAPH = {"@context": "https://schema.org", "@graph": [{"@type": "Organization", "name": "Acme"}, ONE]}


def page(*docs, extra=""):
    return "<html><head>" + "".join('<script type="application/ld+json">%s</script>' % json.dumps(d) for d in docs) + \
        "</head><body>" + extra + "</body></html>"


# --- the extractor ---------------------------------------------------------------------------
j = jsonld.extract_jobs(page(ONE), "https://acme.example/careers")
ck(j == [("Senior Backend Engineer", "Tel Aviv, IL", "https://acme.example/careers/senior-backend-engineer", today, False)],
   "a JobPosting: title, place, absolute url, date", j)
j = jsonld.extract_jobs(page(LIST), "https://acme.example/careers")
ck([x[0] for x in j] == ["Senior Backend Engineer", "Data Analyst & BI"] and j[1][4] is True and j[1][2] == "https://acme.example/careers",
   "ItemList of postings; TELECOMMUTE = remote; no url -> the page", j)
ck(len(jsonld.extract_jobs(page(GRAPH), "https://acme.example/x")) == 1, "@graph is searched; an Organization is not a job")
ck(jsonld.extract_jobs('<script type="application/ld+json">{not json</script><h1>Senior Engineer</h1>', "https://a.example") == [],
   "broken JSON-LD and a bare <h1> yield NOTHING - no guessed jobs")
links = jsonld.job_links('<a href="/jobs/123-engineer">a</a><a href="https://other.example/jobs/9">b</a>'
                         '<a href="/about">c</a><a href="/careers/?gh_jid=77">d</a><a href="/jobs/123-engineer#apply">e</a>',
                         "https://acme.example/careers")
ck(links == ["https://acme.example/jobs/123-engineer", "https://acme.example/careers/?gh_jid=77"],
   "job links: same site only, de-duplicated, fragments dropped", links)


# --- the reader + startup_db fallback, faked network ------------------------------------------
class R:
    def __init__(self, body, url):
        self.body, self.url, self.headers = body.encode(), url, {}

    def read(self, n=-1):
        return self.body if n is None or n < 0 else self.body[:n]

    def geturl(self):
        return self.url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


PAGES = {
    "https://jsonld.example": '<a href="/careers">Careers</a>',
    "https://jsonld.example/careers": '<ul><li><a href="/careers/senior-backend-engineer/">Senior Backend Engineer</a></li></ul>',
    "https://jsonld.example/careers/senior-backend-engineer/": page(ONE),
    "https://jsfront.example": '<a href="/jobs">Jobs</a>',
    "https://jsfront.example/jobs": '<div id="root"></div><script src="/app.js"></script>',
}


def opener(req, timeout=None):
    url = getattr(req, "full_url", req)
    if url in PAGES:
        return R(PAGES[url], url)
    raise urllib.error.URLError("unreachable in test: " + url)


jobs = list(bs.READERS["careers"](__import__("urllib.parse").parse.quote("https://jsonld.example/careers", safe=""), opener))
ck(len(jobs) == 1 and jobs[0][0] == "Senior Backend Engineer", "the careers reader follows the list to the job page", jobs)

r = sdb.check_company({"id": "a", "name": "JSONLD Co", "website": "https://jsonld.example"}, opener)
ck(r["boards"] and r["boards"][0]["ats"] == "careers" and r["boards"][0]["slug"] == "https://jsonld.example/careers",
   "no ATS link -> the company's own careers page becomes its board", r["boards"])
r2 = sdb.check_company({"id": "b", "name": "JS Front", "website": "https://jsfront.example"}, opener)
ck(r2["boards"] == [] and r2["other"] == ["js_careers_page"], "a careers page with no readable data is COUNTED, not guessed", (r2["boards"], r2["other"]))

# the daily sweep re-reads it like any board
per = bs.sweep(boards=[{"ats": "careers", "slug": "https://jsonld.example/careers", "company_name": "JSONLD Co"}], opener=opener)
ck(per["careers"]["live"] == 1 and per["careers"]["jobs"] == 1, "the nightly sweep re-reads a careers board", per)
print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
