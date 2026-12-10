"""Israeli startups (tensorspace-ai/startup-db) -> their own job boards. No network: the repo
tarball is built here from profiles in the repo's real shape, and every website / ATS endpoint is a
fake opener. What is proven: the profile reader, the detector (and what it must NOT match), the
endpoint-is-the-evidence rule, the store, the nightly-sweep merge and the status row."""
import io
import json
import os
import sys
import tarfile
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
os.environ["JHW_BOARDS_CSV"] = "https://example.invalid/boards.csv"

from app import boards_sweep as bs  # noqa: E402
from app import datastatus as ds  # noqa: E402
from app import startup_db as sdb  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


# --- profiles in the repo's own shape (first lines of the real quantum-machines.toml) ----------
QM = '''name = "Quantum Machines"
description = "Quantum Machines develops quantum-control hardware."
detailed_description = """
Prose that happens to contain a line shaped like a key:
website = "https://decoy.example"
"""
logo = "https://www.quantum-machines.co/logo.svg"
website = "https://www.quantum-machines.co"
sector = "Quantum Computing Infrastructure"
headquarters = "Tel Aviv-Yafo, Israel"
entity_type = "startup"
key_technologies = ["a", "b"]

[intelligence]
schema_version = 2
website = "https://not-top-level.example"
'''
AIM = '''name = "Aim Security"
website = "https://www.catonetworks.com/"
headquarters = "Tel Aviv, Israel"
entity_type = "acquired_asset"
'''


def tarball(profiles):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, text in profiles.items():
            data = text.encode("utf-8")
            ti = tarfile.TarInfo("startup-db-abc/data/startups/%s.toml" % name)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


PROFILES = {"quantum-machines": QM, "aim-security": AIM,
            "acme-ai": 'name = "Acme AI"\nwebsite = "https://acme.example"\nentity_type = "startup"\n',
            "badlink": 'name = "Bad Link"\nwebsite = "https://badlink.example"\nentity_type = "startup"\n',
            "nosite": 'name = "No Site"\nentity_type = "startup"\n'}
for i in range(55):
    PROFILES["filler-%02d" % i] = 'name = "Filler %d"\nwebsite = "https://filler%d.example"\nentity_type = "startup"\n' % (i, i)
SHA = "a" * 40
TAR = tarball(PROFILES)

# --- the reader ------------------------------------------------------------------------------
d = sdb.top_level(QM)
ck(d.get("website") == "https://www.quantum-machines.co", "top-level website read, not the decoy in prose", d.get("website"))
ck(d.get("entity_type") == "startup" and "schema_version" not in d, "stops at the first [table]")
comps = sdb.parse_tarball(TAR)
ck(len(comps) == 60, "every profile with a name is read", len(comps))
by = {c["id"]: c for c in comps}
ck(not sdb.eligible(by["aim-security"]), "an ACQUIRED company is skipped (its website is the buyer's)")
ck(not sdb.eligible(by["nosite"]) and sdb.eligible(by["quantum-machines"]), "no website -> skipped; a startup with one -> checked")

# --- the detector ----------------------------------------------------------------------------
f, o = sdb.detect('<script src="https://boards.greenhouse.io/embed/job_board/js?for=quantummachines"></script>')
ck(f == {("greenhouse", "quantummachines")}, "greenhouse embed -> its slug, never 'embed'", f)
f, o = sdb.detect('<a href="https://jobs.eu.lever.co/foo">x</a> <a href="https://www.comeet.com/jobs/qm/A1.B2">y</a>')
ck(f == set() and o == {"lever_eu", "comeet"}, "EU Lever and Comeet are SEEN, not read", (f, o))
f, o = sdb.detect('https://jobs.ashbyhq.com/acme https://apply.workable.com/acme-ltd/ https://acme.recruitee.com/ https://ats.rippling.com/acme-co/jobs https://jobs.lever.co/careers')
ck(f == {("ashby", "acme"), ("workable", "acme-ltd"), ("recruitee", "acme"), ("rippling", "acme-co")},
   "ashby / workable / recruitee / rippling slugs; a STOP word is not a slug", f)
links = sdb.career_links('<a href="/about">a</a><a href="/careers">c</a><a href="mailto:jobs@x.com">m</a>', "https://x.com/")
ck(links == ["https://x.com/careers"], "career links: resolved, mailto ignored", links)


# --- the network, faked -----------------------------------------------------------------------
class R:
    def __init__(self, body, url):
        self.body, self.url, self.headers = body if isinstance(body, bytes) else body.encode(), url, {}

    def read(self, n=-1):
        return self.body if n is None or n < 0 else self.body[:n]

    def geturl(self):
        return self.url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


today = time.strftime("%Y-%m-%d")
PAGES = {
    "https://www.quantum-machines.co": '<a href="/careers">Careers</a>',
    "https://www.quantum-machines.co/careers": '<script src="https://boards.greenhouse.io/embed/job_board/js?for=quantummachines"></script>'
                                               '<a href="https://www.comeet.com/jobs/qm/A1.B2">old board</a>',
    "https://boards-api.greenhouse.io/v1/boards/quantummachines/jobs": json.dumps({"jobs": [
        {"title": "FPGA Engineer", "location": {"name": "Tel Aviv"}, "absolute_url": "https://boards.greenhouse.io/quantummachines/jobs/1",
         "first_published": today}]}),
    "https://acme.example": '<a href="https://jobs.ashbyhq.com/acme">We are hiring</a>',
    "https://api.ashbyhq.com/posting-api/job-board/acme": json.dumps({"jobs": [
        {"title": "Backend Engineer", "location": "Remote", "jobUrl": "https://jobs.ashbyhq.com/acme/1", "publishedAt": today, "isRemote": True}]}),
    "https://badlink.example": '<a href="https://jobs.lever.co/gone-company">Jobs</a>',
}
calls = []


def opener(req, timeout=None):
    url = getattr(req, "full_url", req)
    calls.append(url)
    if url == sdb.SHA_URL:
        return R(SHA, url)
    if url == sdb.TAR_URL % SHA:
        return R(TAR, url)
    if url in PAGES:
        return R(PAGES[url], url)
    if "lever.co" in url:
        raise urllib.error.HTTPError(url, 404, "nf", {}, None)
    raise urllib.error.URLError("unreachable in test: " + url)


fetch = lambda req: opener(req)  # noqa: E731
r = sdb.run(fetch=fetch, opener=opener)
ck(r.get("result") == "done" and r.get("boards") == 2, "one pass: two verified boards", r)
found = json.load(open(sdb.found_path(), encoding="utf-8"))
ck(found["quantum-machines"]["boards"] == [{"ats": "greenhouse", "slug": "quantummachines", "jobs": 1}],
   "Quantum Machines -> greenhouse/quantummachines with its job", found["quantum-machines"]["boards"])
ck(found["quantum-machines"]["other"] == ["comeet"], "and its Comeet link is counted, not read")
ck(found["badlink"]["boards"] == [] and "refused" in found["badlink"]["why"], "a LINK whose endpoint refuses is not a board", found["badlink"]["why"])
ck("unreachable" in found["filler-00"]["why"], "an unreachable website says so", found["filler-00"]["why"])
ck("aim-security" not in found and "nosite" not in found, "skipped companies are never fetched")
ck(not any("catonetworks" in c for c in calls), "the acquired company's (buyer's) website was never requested")
rows = sdb.discovered_rows()
ck(sorted((x["ats"], x["slug"], x["company_name"]) for x in rows) ==
   [("ashby", "acme", "Acme AI"), ("greenhouse", "quantummachines", "Quantum Machines")], "rows for the nightly sweep", rows)

import sqlite3  # noqa: E402
con = sqlite3.connect(bs.db_path())
titles = sorted(t for (t,) in con.execute("SELECT title FROM jobs"))
con.close()
ck(titles == ["Backend Engineer", "FPGA Engineer"], "their jobs are stored at once, searchable today", titles)

# --- unchanged repo: one small request, no tarball ---------------------------------------------
calls.clear()
sdb.load_companies(fetch)
ck(calls == [sdb.SHA_URL], "repo unchanged -> only the commit check, no download", calls)
# a broken download never empties the list
SHA2 = "b" * 40


def fetch_small(req):
    url = req.full_url
    if url == sdb.SHA_URL:
        return R(SHA2, url)
    return R(tarball({"x": 'name = "X"\nwebsite = "https://x.example"\n'}), url)


rep = sdb.load_companies(fetch_small)
ck(len(rep["companies"]) == 60 and rep["sha"] == SHA, "a tarball with too few profiles keeps the previous list", (len(rep["companies"]), rep["sha"][:4]))

# --- recheck window: nothing to do on a second pass -----------------------------------------
r2 = sdb.run(fetch=fetch, opener=opener)
ck(r2.get("checked") == 0, "a second pass inside the recheck window checks nothing", r2)

# --- the nightly sweep merges them ------------------------------------------------------------
per = bs.sweep(opener=opener, fetch=lambda req, timeout=None: (_ for _ in ()).throw(OSError("csv down")))
ck(per.get("greenhouse", {}).get("boards") == 1 and per.get("ashby", {}).get("boards") == 1,
   "the daily sweep includes the startups' boards", per)

# --- the status row --------------------------------------------------------------------------
row = {s["key"]: s for s in ds.snapshot(health=lambda: True)["sources"]}["startups"]
ck(row["state"] == "ready" and row["jobs"] == 2, "status row: ready, jobs counted from their boards", (row["state"], row["jobs"]))
ck("58 companies, 58 checked, 2 with a job board we read (2 boards)" in row["detail"] and "comeet 1" in row["detail"],
   "status detail names what was checked and what is seen-not-read", row["detail"])

# --- wiring ----------------------------------------------------------------------------------
main = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
ck("_startup_db.start_background()" in main, "started at app startup")
sw = open(os.path.join(ROOT, "backend", "app", "boards_sweep.py"), encoding="utf-8").read()
ck("startup_db.discovered_rows()" in sw, "the sweep reads the discovered rows")
jsx = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck("s.startups &&" in jsx, "the Sources panel has the Israeli startups section")
print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
