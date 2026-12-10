"""Stapply (CC0) -> EU + Israel + CH/NO/IS/LI/GB only. No network: the 'remote' Parquet is a local
file written here with DuckDB in the dataset's own column names (from Stapply's manifest)."""
import datetime as dt
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_TMP = tempfile.mkdtemp()
os.environ["DATA_DIR"] = _TMP
os.environ["JHW_ATS_DB"] = os.path.join(_TMP, "ats_index.sqlite")
os.environ["JHW_BOARDS_DB"] = os.path.join(_TMP, "boards_index.sqlite")
os.environ["JHW_STAPPLY_DB"] = os.path.join(_TMP, "stapply_index.sqlite")

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


try:
    import duckdb
except ImportError:                     # a declared dependency (backend/requirements.txt); say so, do not pass
    print("  FAIL  duckdb is not installed - pip install -r backend/requirements.txt")
    sys.exit(1)

from app import ats_feed  # noqa: E402
from app import datastatus as ds  # noqa: E402
from app import stapply as sp  # noqa: E402

today = dt.date.today()
d = lambda n: (today - dt.timedelta(days=n)).isoformat()  # noqa: E731
PQ = os.path.join(_TMP, "all.parquet")
con = duckdb.connect()
con.execute("""CREATE TABLE t(url VARCHAR, title VARCHAR, company VARCHAR, ats_type VARCHAR, location VARCHAR,
               country_iso VARCHAR, is_remote BOOLEAN, posted_at TIMESTAMP, fetched_at TIMESTAMP, is_stale BOOLEAN,
               description VARCHAR)""")
rows = [
    ("https://x.example/de1", "Cloud Architect", "Siemens", "workday", "Berlin", "DE", False, d(2), d(1), False, "long text"),
    ("https://x.example/ch1", "Senior Data Engineer", "UBS", "phenom", "Zürich", "CH", False, None, d(3), False, ""),
    ("https://x.example/il1", "Backend Engineer", "Wix", "greenhouse", "Tel Aviv", "ISR", True, d(5), d(1), False, ""),
    ("https://x.example/us1", "Cloud Architect", "Acme US", "workday", "Austin, TX", "US", False, d(1), d(1), False, ""),
    ("https://x.example/fr1", "Cloud Engineer", "Stale SA", "eures", "Paris", "FR", False, d(1), d(1), True, ""),
    ("https://x.example/de2", "Old Role", "Old GmbH", "bundesagentur", "München", "DE", False, d(90), d(1), False, ""),
    ("https://x.example/no1", "Platform Engineer", "Equinor", "successfactors", "Oslo, Norway", "no", False, d(4), d(1), False, ""),
    ("ftp://bad", "Bad", "Bad", "x", "Rome", "IT", False, d(1), d(1), False, ""),
]
con.executemany("INSERT INTO t VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
con.execute("COPY t TO '%s' (FORMAT PARQUET)" % PQ.replace("'", ""))

ck(set(sp.COUNTRIES) >= {"DE", "FR", "IL", "CH", "NO", "GB"} and "US" not in sp.COUNTRIES, "the countries are EU + IL + CH/NO/IS/LI/GB, not the US")
ck({"ISR", "CHE", "DEU", "EL", "UK"} <= set(sp.codes()), "ISO-3 and EL/UK spellings are matched too")
try:
    sp.build_sql(["title", "url"], "x", "2026-01-01")
    ck(False, "a file without country_iso is refused")
except ValueError as e:
    ck("country_iso" in str(e), "a file without country_iso is REFUSED, not read as 'no jobs'", str(e)[:60])

r = sp.refresh(source=PQ, duck=duckdb.connect())
ck(r.get("result") == "rebuilt" and r.get("rows") == 4, "kept: DE, CH (undated), IL (ISO-3), NO (lowercase) - not US, stale, old or ftp", r)
st = sp.status()
ck(st["per_country"] == {"DE": 1, "CH": 1, "IL": 1, "NO": 1}, "per-country counts", st["per_country"])
ck(st["per_source"].get("phenom") == 1 and st["per_source"].get("workday") == 1, "per-source counts (Phenom/Workday rows arrive)", st["per_source"])

res = ats_feed.search(query="cloud", location="Germany", limit=50)
ck([j["company"] for j in res["jobs"]] == ["Siemens"], "location 'Germany' finds the Berlin job (country name appended)", [j["company"] for j in res["jobs"]])
ck("Stapply dataset (CC0)" in res["note"], "the search note names the source", res["note"][-140:])
ch = ats_feed.search(query="data engineer", limit=50)["jobs"]
ck(ch and ch[0]["company"] == "UBS" and ch[0]["dated"] is False, "an undated job is 'seen since', never a made-up posting date", ch[:1])
il = ats_feed.search(query="backend", remote_only=True, limit=50)["jobs"]
ck([j["company"] for j in il] == ["Wix"], "remote flag carried", [j["company"] for j in il])

r2 = sp.refresh(source=PQ, duck=duckdb.connect())
ck(r2.get("result") == "current", "an unchanged file is not re-read", r2)


class Boom:
    def execute(self, *a, **k):
        raise RuntimeError("HTTP 503 from storage")


r3 = sp.refresh(source=PQ, duck=Boom(), force=True)
ck(r3.get("result") == "error" and sp.status()["jobs"] == 4, "a failed run leaves the previous index searchable", (r3, sp.status()["jobs"]))

old_cap = sp.MAX_ROWS
sp.MAX_ROWS = 2
r4 = sp.refresh(source=PQ, duck=duckdb.connect(), force=True)
sp.MAX_ROWS = old_cap
ck(r4.get("capped") is True and r4.get("rows") == 2 and sp.status()["capped"], "the row cap is HIT LOUDLY, not silently", r4)
ck(sum(sp.status()["per_country"].values()) == 2, "per-country counts describe what was STORED under the cap", sp.status()["per_country"])

row = {x["key"]: x for x in ds.snapshot(health=lambda: True)["sources"]}["stapply"]
ck(row["state"] == "ready" and "ROW CAP HIT" in row["detail"] and row["per_country"], "status row: state, cap warning, per-country table", row["detail"][:80])

main = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
ck("_stapply.start_background()" in main, "started at app startup")
req = open(os.path.join(ROOT, "backend", "requirements.txt"), encoding="utf-8").read()
dock = open(os.path.join(ROOT, "Dockerfile.web"), encoding="utf-8").read()
ck("duckdb==" in req and "INSTALL httpfs" in dock, "duckdb declared, httpfs preinstalled at image build")
print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
