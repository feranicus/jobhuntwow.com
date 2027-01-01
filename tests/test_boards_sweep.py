"""The ATS boards directory: 12 readers, the daily sweep, the merged search - no network (fake opener)."""
import email.utils
import io
import json
import os
import re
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
os.environ["JHW_BOARDS_PACE_S"] = "0"

from app import boards_sweep as bs, ats_feed  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


today = time.strftime("%Y-%m-%d")
old = "2020-01-01"
J = lambda o: json.dumps(o).encode()  # noqa: E731
RESP = {
    "boards-api.greenhouse.io": J({"jobs": [
        {"title": "Cloud Engineer", "location": {"name": "Remote - EU"}, "absolute_url": "https://boards.greenhouse.io/acme/jobs/1", "first_published": today},
        {"title": "Old Role", "location": {"name": "Berlin"}, "absolute_url": "https://boards.greenhouse.io/acme/jobs/2", "first_published": old}]}),
    "api.lever.co": J([{"text": "Senior Cloud Architect", "categories": {"location": "Munich"}, "hostedUrl": "https://jobs.lever.co/acme/1", "createdAt": int(time.time() * 1000), "workplaceType": "remote"}]),
    "api.ashbyhq.com": J({"jobs": [{"title": "Cloud PM", "location": "Berlin", "jobUrl": "https://jobs.ashbyhq.com/acme/1", "publishedAt": today, "isRemote": False}]}),
    "apply.workable.com": J({"jobs": [{"title": "Cloud Ops", "city": "Paris", "country": "France", "url": "https://apply.workable.com/acme/j/1", "published_on": today, "telecommuting": True}]}),
    "api.smartrecruiters.com": J({"content": [{"name": "Cloud SRE", "id": "x1", "location": {"city": "Madrid", "country": "es", "remote": False}, "releasedDate": today}], "totalFound": 1}),
    "acme.recruitee.com": J({"offers": [{"title": "Cloud Dev", "location": "Amsterdam", "careers_url": "https://acme.recruitee.com/o/1", "published_at": today}]}),
    "acme.jobs.personio.de": b"<workzag-jobs><position><id>7</id><name>Cloud Consultant</name><office>Hamburg</office><createdAt>" + today.encode() + b"</createdAt></position></workzag-jobs>",
    "acme.teamtailor.com": b'<rss xmlns:tt="https://teamtailor.com/locations"><channel><item><title>Cloud Lead</title><link>https://acme.teamtailor.com/jobs/1</link><pubDate>' + email.utils.formatdate(time.time() - 9 * 86400).encode() + b'</pubDate></item></channel></rss>',
    "acme.bamboohr.com": J({"result": [{"jobOpeningName": "Cloud Support", "id": 5, "location": {"city": "Austin", "state": "TX"}}]}),
    "acme.breezy.hr": J([{"name": "Cloud QA", "url": "https://acme.breezy.hr/p/1", "location": {"name": "Remote"}, "published_date": today}]),
    "acme.pinpointhq.com": J({"data": [{"title": "Cloud Analyst", "url": "https://acme.pinpointhq.com/p/1", "location": {"name": "London"}}]}),
    "api.rippling.com": J([{"name": "Cloud Intern", "url": "https://ats.rippling.com/acme/jobs/1", "workLocation": {"label": "NYC"}}]),
}
calls = []


class R(io.BytesIO):
    headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def opener(req, timeout=None):
    url = req.full_url
    calls.append(url)
    if "throttled" in url:
        raise urllib.error.HTTPError(url, 429, "slow down", {}, None)
    for host, body in RESP.items():
        if host in url:
            return R(body)
    raise urllib.error.HTTPError(url, 404, "nope", {}, None)


ATS12 = [a for a in bs.READERS if a != "careers"]   # `careers` reads a company URL (test_careers_pages.py)
boards = [{"ats": a, "slug": "acme", "company_name": "Acme " + a} for a in ATS12]
per = bs.sweep(boards=boards, opener=opener)
ck(set(per) == set(ATS12) and all(v["done"] == 1 for v in per.values()),
   "all 12 ATS readers ran once", {a: v["done"] for a, v in per.items()})
ck(all(v["live"] == 1 for v in per.values()), "every fake board reads as live", {a: v["live"] for a, v in per.items() if not v["live"]})
st = bs.status()
ck(st["jobs"] == 12 and st["boards"] == 12, "12 jobs stored - the 2020 posting is dropped (older than the window)", (st["jobs"], st["boards"]))

r = ats_feed.search("cloud", limit=100)
ck(re.search(r"match\(es\) among ALL \d+ jobs from \d+ company boards", r["note"]) is not None,
   "the search says it read the WHOLE directory, not only how many matched", r["note"])
ck(len(r["jobs"]) == 12 and "boards directory" in r["note"],
   "Job Scout's search reads the boards directory even with the daily feed not built", (len(r["jobs"]), r["note"]))
by = {j["ats"]: j for j in r["jobs"]}
ck(by["bamboohr"]["dated"] is False and by["greenhouse"]["dated"] is True,
   "undated ATS are marked 'seen since', dated ones keep the ATS date")
ck(ats_feed.search("cloud", remote_only=True)["total"] == 4,
   "remote is kept from the ATS's own flag or 'remote' in the location (greenhouse, lever, workable, breezy)",
   [j["ats"] for j in ats_feed.search("cloud", remote_only=True)["jobs"]])
ck(by["lever"]["level"] == "senior" and by["rippling"]["level"] == "intern", "experience level is classified from the title")

# A second sweep keeps the FIRST-SEEN date - an undated job does not look new every day
import sqlite3  # noqa: E402
# TEN DAYS AGO, never a fixed date: '2026-12-01' left the 30-day window on 1 January 2027 and turned this red
AGO = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 10 * 86400))
c = sqlite3.connect(os.environ["JHW_BOARDS_DB"])
c.execute("UPDATE jobs SET first_seen=?, posted=? WHERE ats='bamboohr'", (AGO, AGO))
c.commit()
c.close()
bs.sweep(boards=[b for b in boards if b["ats"] == "bamboohr"], opener=opener)
ck(ats_feed.search("cloud support")["jobs"][0]["posted"] == AGO,
   "a re-swept undated job keeps the day it was first seen")

# 429: that ATS backs off and, after 5 in a row, is skipped for tonight - others are untouched
bs.time.sleep = lambda s: None
thr = [{"ats": "workable", "slug": "throttled%d" % i, "company_name": "T"} for i in range(8)]
p2 = bs.sweep(boards=thr + [{"ats": "lever", "slug": "acme", "company_name": "L"}], opener=opener)
ck(p2["workable"]["skipped"] == 4 and p2["workable"]["done"] == 4 and p2["lever"]["live"] == 1,
   "five 429s in a row skip the rest of THAT ATS; the others carry on", p2["workable"])

# THE DIRECTORY DOWNLOAD: kept on disk, so a failed refresh still sweeps from the last copy
csv_body = b"ats,slug,company_name,open_jobs,board_url,api_url\ngreenhouse,acme,Acme,5,x,y\nunknownats,zz,Z,1,x,y\n"


def fetch_ok(req, timeout=None):
    return R(csv_body)


rows = bs.load_boards(fetch=fetch_ok)
ck(len(rows) == 1 and rows[0]["slug"] == "acme", "boards.csv is read; an ATS we have no reader for is skipped", rows)


def fetch_down(req, timeout=None):
    raise OSError("github down")


ck(len(bs.load_boards(fetch=fetch_down)) == 1, "a failed download sweeps from the copy on disk")

src = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
ck("_boards_sweep.start_background()" in src, "the sweep is started at app startup")
gate = open(os.path.join(ROOT, "deploy", "stagegate", "gate.py"), encoding="utf-8").read()
ck("JHW_BOARDS_SWEEP=0" in gate, "the staging twin does not run the 2-hour sweep")
print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
