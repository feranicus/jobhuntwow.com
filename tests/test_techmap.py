"""mluggy/techmap's daily jobs/*.csv -> the boards store. No network: the listing and the files
are faked with rows copied from the real jobs/frontend.csv (BOM and all)."""
import io
import json
import os
import sqlite3
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_TMP = tempfile.mkdtemp()
os.environ["DATA_DIR"] = _TMP
os.environ["JHW_ATS_DB"] = os.path.join(_TMP, "ats_index.sqlite")
os.environ["JHW_BOARDS_DB"] = os.path.join(_TMP, "boards_index.sqlite")
os.environ["JHW_TECHMAP_DIR"] = os.path.join(_TMP, "techmap")

from app import ats_feed  # noqa: E402
from app import boards_sweep as bs  # noqa: E402
from app import datastatus as ds  # noqa: E402
from app import techmap as tm  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


today = time.strftime("%Y-%m-%d")
HDR = '﻿"company","category","size","title","level","city","url","updated"\n'
FRONT = HDR + (
    '"VAST Data","Cloud Computing","l","Frontend Developer","Engineer","תל אביב-יפו","https://www.comeet.com/jobs/vastdata/43.001/frontend-developer/89.D04?utm_source=techmap&utm_medium=csv&utm_campaign=github&utm_term=apply","%s"\n'
    '"Wiz","Cybersecurity","l","Expert Frontend Engineer","Engineer","תל אביב-יפו","https://il.linkedin.com/jobs/view/expert-frontend-engineer-at-wiz-a-google-company-4406752504?utm_source=techmap","%s"\n'
    '"Old Co","x","s","Ancient Role","Engineer","חיפה","https://www.comeet.com/jobs/old/1/x/2","2020-01-01"\n'
    '"Bad","x","s","","Engineer","x","https://x.example/1","%s"\n'
    '"Bad2","x","s","No date","Engineer","x","https://x.example/2","yesterday"\n') % (today, today, today)
DEVOPS = HDR + ('"VAST Data","Cloud Computing","l","Frontend Developer","Engineer","תל אביב-יפו","https://www.comeet.com/jobs/vastdata/43.001/frontend-developer/89.D04?utm_source=techmap&utm_medium=csv&utm_campaign=github&utm_term=apply","%s"\n' % today)
FILES = {"frontend.csv": ("s1", FRONT), "devops.csv": ("s2", DEVOPS)}
calls = []


class R(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fetch(req):
    url = req.full_url
    calls.append(url)
    if url == tm.LIST_URL:
        return R(json.dumps([{"name": n, "sha": s, "download_url": "https://raw.githubusercontent.com/mluggy/techmap/main/jobs/" + n}
                             for n, (s, _) in FILES.items()] + [{"name": "README.md", "sha": "z", "download_url": "x"}]).encode())
    for n, (_, body) in FILES.items():
        if url.endswith("/" + n):
            return R(body.encode("utf-8"))
    raise OSError("unexpected " + url)


rows = tm.parse_csv(FRONT)
ck(len(rows) == 3 and rows[0][0] == "VAST Data" and rows[0][2] == "תל אביב-יפו",
   "CSV with BOM read; rows with no title or a non-date 'updated' dropped", len(rows))
ck(tm.ats_of(rows[0][3]) == "comeet" and tm.ats_of(rows[1][3]) == "linkedin", "the ATS is read off the job URL")

r = tm.refresh(fetch=fetch)
ck(r.get("result") == "refreshed" and r.get("rows") == 3, "one pass: the same job in two field files counts once", r)
con = sqlite3.connect(bs.db_path())
got = sorted(con.execute("SELECT ats, slug, company, title, location FROM jobs"))
con.close()
ck(got == [("comeet", "techmap:VAST Data", "VAST Data", "Frontend Developer", "תל אביב-יפו, Israel"),
           ("linkedin", "techmap:Wiz", "Wiz", "Expert Frontend Engineer", "תל אביב-יפו, Israel")],
   "stored under techmap:<company>; the 2020 row is outside the 30-day window", got)

calls.clear()
r2 = tm.refresh(fetch=fetch)
ck(r2.get("result") == "current" and calls == [tm.LIST_URL], "nothing changed -> one listing call, no download", (r2, calls))

s = ats_feed.search(query="frontend", location="", limit=50)
ck(any(j.get("company") == "VAST Data" for j in s["jobs"]), "Job Scout's search finds them", [j.get("company") for j in s["jobs"]])

row = {x["key"]: x for x in ds.snapshot(health=lambda: True)["sources"]}
ck(row["techmap"]["state"] == "ready" and row["techmap"]["jobs"] == 2, "status row: ready, 2 jobs", (row["techmap"]["state"], row["techmap"]["jobs"]))
pf = {r["file"]: r for r in row["techmap"]["per_file"]}
ck(set(pf) == {"frontend.csv", "devops.csv"} and pf["frontend.csv"]["rows"] == 3 and pf["frontend.csv"]["newest"] == today
   and pf["devops.csv"]["fetched"], "per-file status: rows, newest job, when downloaded", pf)
ck(tm.EVERY_S == 2 * 24 * 3600, "checked every 2 days by default", tm.EVERY_S)
ck(row["boards"]["jobs"] == 0, "the boards-directory row does NOT count techmap's rows", row["boards"]["jobs"])

FILES["frontend.csv"] = ("s3", HDR)                   # the author removed every frontend job
r3 = tm.refresh(fetch=fetch)
con = sqlite3.connect(bs.db_path())
left = sorted(t for (t,) in con.execute("SELECT title FROM jobs"))
con.close()
ck(left == ["Frontend Developer"], "a job gone from the files is gone from the store (still in devops.csv)", left)


def fetch_dead(req):
    raise OSError("github down")


r4 = tm.refresh(fetch=fetch_dead)
con = sqlite3.connect(bs.db_path())
n = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
con.close()
ck(r4.get("result") == "error" and n == 1, "GitHub down -> an error, and the stored jobs stay", (r4, n))

main = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
ck("_techmap.start_background()" in main, "started at app startup")
jsx = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck("s.techmap &&" in jsx, "the Sources panel credits it")
print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
