"""Job Scout's always-visible data status: per source and per ATS, last updated / updating / % / ETA.
No network: the stores are temp files, the live health probe is injected."""
import os
import re
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_TMP = tempfile.mkdtemp()
os.environ["DATA_DIR"] = _TMP
os.environ["JHW_ATS_DB"] = os.path.join(_TMP, "ats_index.sqlite")
os.environ["JHW_BOARDS_DB"] = os.path.join(_TMP, "boards_index.sqlite")
os.environ.pop("EVER_JOBS_API_KEY", None)

from app import datastatus as ds, boards_sweep as bs, ats_feed  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


# --- the arithmetic ---------------------------------------------------------------------------
ck(ds.eta_s(25, 100, 60) == 180, "ETA: a quarter done in 60 s leaves 180 s", ds.eta_s(25, 100, 60))
ck(ds.eta_s(0, 100, 60) is None, "ETA: no rate yet is UNKNOWN, never 0")
ck(ds.eta_s(100, 100, 60) == 0, "ETA: finished is 0")
ck(ds.eta_s(5, 0, 60) is None and ds.eta_s("x", 1, 1) is None, "ETA: no total / junk is unknown")
ck(ds.pct(1, 4) == 25.0 and ds.pct(5, 4) == 100.0 and ds.pct(1, 0) is None, "pct clamps, no total -> None")

# --- nothing on disk yet: says so, never zero ---------------------------------------------------
snap = ds.snapshot(health=lambda: True)
by = {s["key"]: s for s in snap["sources"]}
ck(set(by) == {"index", "boards", "startups", "techmap", "stapply", "live"}, "six sources reported", sorted(by))
ck(by["stapply"]["state"] == "waiting" and by["stapply"]["jobs"] is None, "Stapply not built yet: WAITING, jobs unknown (not 0)", by["stapply"]["state"])
ck(by["startups"]["state"] == "waiting", "Israeli startups not checked yet reads WAITING", by["startups"].get("state"))
ck(by["index"]["jobs"] is None and by["index"]["why"], "no index on disk: jobs None with a reason", by["index"])
ck(by["boards"]["jobs"] is None, "no directory store: jobs None, not 0")
ck(by["live"]["state"] == "off", "live without a key reads OFF", by["live"]["state"])

# --- a sweep in progress: % and ETA per ATS and overall -----------------------------------------
con = bs._con()
bs._write(con, "greenhouse", "acme", "Acme", "live",
          [("Cloud Engineer", "Berlin", "https://boards.greenhouse.io/acme/jobs/1", time.strftime("%Y-%m-%d"), False)],
          time.strftime("%Y-%m-%d"))
con.commit()
con.close()
bs._state.update(running=True, started=time.time() - 100, per_ats={
    "greenhouse": {"boards": 10, "done": 5, "live": 1, "jobs": 1, "errors": 1, "skipped": 0},
    "lever": {"boards": 10, "done": 0, "live": 0, "jobs": 0, "errors": 0, "skipped": 0}})
b = {s["key"]: s for s in ds.snapshot(health=lambda: True)["sources"]}["boards"]
ck(b["state"] == "updating" and snap is not None, "a running sweep reads UPDATING", b["state"])
ck(b["pct"] == 25.0 and b["done"] == 5 and b["total"] == 20, "overall % from done/total", (b["pct"], b.get("done"), b.get("total")))
ck(b["eta_s"] == 300, "overall ETA from the measured rate", b["eta_s"])
rows = {r["ats"]: r for r in b["per_ats"]}
ck(rows["greenhouse"]["pct"] == 50.0 and rows["greenhouse"]["eta_s"] == 100, "per-ATS % and ETA", rows["greenhouse"])
ck(rows["greenhouse"]["jobs"] == 1 and rows["greenhouse"]["last_checked"], "per-ATS jobs + last checked from the store")
ck(rows["lever"]["eta_s"] is None, "an ATS with no rate yet shows UNKNOWN time left")
ck(b["jobs"] == 1 and b["boards"] == 1 and b["live"] == 1, "directory totals measured from the store")
bs._state.update(running=False, finished=time.time())
b = {s["key"]: s for s in ds.snapshot(health=lambda: True)["sources"]}["boards"]
ck(b["state"] == "ready" and b["pct"] is None and b["updated_at"], "finished: ready, no bar, last updated set")
ck("every search reads all 1 stored jobs" in b.get("why", ""), "READY says every search reads the whole store", b.get("why"))

# --- the index being rebuilt ---------------------------------------------------------------
ats_feed._state.update(building=True, checked_at=time.time() - 40, done=2, total=10, progress="3/10 chunks")
ix = {s["key"]: s for s in ds.snapshot(health=lambda: True)["sources"]}["index"]
ck(ix["state"] == "updating" and ix["pct"] == 20.0 and ix["eta_s"] == 160, "index rebuild: % and ETA", (ix["state"], ix["pct"], ix["eta_s"]))
ats_feed._state.update(building=False, done=0, total=0, progress="")

# --- live with a key: health decides, cached --------------------------------------------------
os.environ["EVER_JOBS_API_KEY"] = "test-placeholder-not-a-key"
ds._HEALTH.update(at=0.0, ok=None)
lv = {s["key"]: s for s in ds.snapshot(health=lambda: False)["sources"]}["live"]
ck(lv["state"] == "down", "live sidecar not answering reads DOWN", lv["state"])
os.environ.pop("EVER_JOBS_API_KEY", None)

# --- one source that cannot report costs its row, not the card ----------------------------------
orig = ds._index
ds._index = lambda now: 1 / 0
s = ds.snapshot(health=lambda: True)
ds._index = orig
ck(len(s["sources"]) == 6 and s["sources"][0]["state"] == "error", "a broken source renders as an error row")

# --- wiring: the route exists and the card renders without a click -----------------------------
main = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
ck(re.search(r'@app\.get\("/api/scout/status"\)\s*\ndef scout_status\(user: str = Depends\(require_user\)\)', main),
   "GET /api/scout/status exists and requires a signed-in user")
jsx = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
body = jsx.split("export default function Scout()", 1)[1]
ck(re.search(r"\n\s*<DataStatus />\n", body) and "showSrc && <DataStatus" not in body,
   "the status card is rendered unconditionally on Job Scout")
ck('getJSON("/api/scout/status")' in jsx, "the card polls the status route")
ck("const DS_KEEP = { shown: false };" in jsx and ">Show data status</button>" in jsx,
   "the card is COLLAPSED by default behind 'Show data status' (too much for a job seeker)")
panel = jsx.split("function DataStatusPanel", 1)[1].split("\nfunction ", 1)[0] if "function DataStatusPanel" in jsx else ""
gate = jsx.split("function DataStatus()", 1)[1].split("function DataStatusPanel", 1)[0] if "function DataStatusPanel" in jsx else ""
ck('getJSON("/api/scout/status")' in panel and "getJSON" not in gate,
   "it polls ONLY while open: the collapsed button fetches nothing")
print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
