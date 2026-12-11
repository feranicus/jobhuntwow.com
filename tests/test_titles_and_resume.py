"""(1) A known role is searched in every language titles.py lists, and the log says so.
(2) A search survives leaving the page: the server hands a user back HIS latest run, nobody else's."""
import os
import re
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
os.environ["JHW_STAPPLY_DB"] = os.path.join(_TMP, "stapply_index.sqlite")

from app import ats_feed, ever_jobs, scout_run, titles  # noqa: E402
from app import boards_sweep as bs  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


# --- the dictionary -----------------------------------------------------------------------------
e = titles.expand("Senior Project Manager")
ck(e["role"] == "project manager" and e["extra"] == ["senior"], "role found, other typed words stay REQUIRED", (e["role"], e["extra"]))
langs = {"проджект менеджер": "ru", "менеджер проектов": "ru", "projektleiter": "de", "chef de projet": "fr", "projectleider": "nl", "jefe de proyecto": "es",
         "responsabile di progetto": "it", "kierownik projektu": "pl", "מנהל פרויקט": "he", "projektledare": "sv",
         "prosjektleder": "no", "projektleder": "da", "projektipäällikkö": "fi", "project lead": "en"}
forms = {" ".join(a) for a in e["alternatives"]}
ck(set(langs) <= forms, "German, French, Dutch, Spanish, Italian, Polish, Hebrew, Nordic and English variants", sorted(set(langs) - forms))
ck(titles.matches(e, "Senior Projektleiter (m/w/d)") == "projektleiter", "Senior Projektleiter matches, via 'projektleiter'")
ck(titles.matches(e, "Projektleiter (m/w/d)") == "", "...but not without the 'senior' he typed")
ck(titles.matches(e, "Senior Product Manager") == "", "Product is still not Project")
ck(titles.expand("project manager", translate=False)["alternatives"] == [["project", "manager"]], "the checkbox off = the old English-only rule")
ck(titles.expand("cloud")["role"] is None, "an unknown query is unchanged (every word required)")
ck(titles.expand("Менеджер проектов")["role"] == "project manager" and titles.expand("Projektleiter Senior")["extra"] == ["senior"],
   "a query typed IN another language finds its role (and keeps the other words)", titles.expand("Менеджер проектов")["role"])
ck(all(len(w) >= 4 for ws in titles.ROLES.values() for v in ws for w in [v.replace(" ", "")]),
   "no variant shorter than 4 letters (a 3-letter LIKE matches half the dictionary)")
ck(ever_jobs.title_matches("project manager", "Chef de projet IT") and not ever_jobs.title_matches("project manager", "Product Owner"),
   "the live filter uses the same dictionary")

# --- through the real search -------------------------------------------------------------------
con = bs._con()
today = time.strftime("%Y-%m-%d")
for i, (t, loc) in enumerate([("Менеджер проектов", "Москва"), ("Проджект Менеджер (IT)", "Тель-Авив"),
                              ("Projektleiter Bau (m/w/d)", "München"), ("Chef de projet IT", "Paris"),
                              ("Senior Project Manager", "London"), ("Product Manager", "Berlin"),
                              ("Kierownik projektu", "Warszawa")]):
    bs._write(con, "personio", "co%d" % i, "Co %d" % i, "live", [(t, loc, "https://x.example/%d" % i, today, False)], today)
con.commit()
con.close()
r = ats_feed.search("project manager", limit=50)
got = sorted(j["role"] for j in r["jobs"])
ck(got == ["Chef de projet IT", "Kierownik projektu", "Projektleiter Bau (m/w/d)", "Senior Project Manager",
           "Менеджер проектов", "Проджект Менеджер (IT)"],
   "one English query finds the German, French, Polish, Russian and English titles - and not Product Manager", got)
ru = sorted(j["role"] for j in ats_feed.search("менеджер проектов", limit=50)["jobs"])
ck(ru == got, "...and the Russian query finds exactly the same jobs - CAPITALISED Cyrillic included (SQLite LIKE folds ASCII only)", ru)
tv = r["title_variants"]
ck(tv and "projektleiter" in tv["searched"] and dict(tv["matched"]).get("chef de projet") == 1,
   "the note lists every form searched and what each matched", tv["matched"] if tv else None)
r2 = ats_feed.search("project manager", limit=50, translate=False)
ck([j["role"] for j in r2["jobs"]] == ["Senior Project Manager"] and r2["title_variants"] is None, "translate off = English only", [j["role"] for j in r2["jobs"]])

# --- the run log says it --------------------------------------------------------------------------
from app import runlog  # noqa: E402
rid = scout_run.start("alice@example.com", {"query": "project manager", "live": False}, wait=True)
lines, _, _ = runlog.read(rid, 0, owner="alice@example.com")
ck(any(l.startswith("[title] title searched as 'project manager'") for l in lines) and
   any("matched by:" in l for l in lines), "the search log prints the forms and the matches", [l for l in lines if l.startswith("[title]")][:1])

# --- coming back to the page ------------------------------------------------------------------
time.sleep(0.01)
rid2 = scout_run.start("alice@example.com", {"query": "cloud", "location": "Berlin", "live": False}, wait=True)
scout_run.start("bob@example.com", {"query": "secret search", "live": False}, wait=True)
la = scout_run.latest("alice@example.com")
ck(la["known"] and la["run_id"] == rid2 and la["params"]["location"] == "Berlin", "latest = HER most recent run, with its form", la.get("run_id"))
ck(scout_run.latest("carol@example.com") == {"known": False}, "a user with no runs gets nothing")
ck(scout_run.latest("alice@example.com")["params"]["query"] != "secret search", "never another user's run")

main = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
i_latest, i_id = main.find('@app.get("/api/scout/run/latest")'), main.find('@app.get("/api/scout/run/{run_id}")')
ck(0 < i_latest < i_id, "the /latest route is declared BEFORE /{run_id} (or 'latest' is read as a run id)")
ck(re.search(r'def scout_run_latest\(user: str = Depends\(require_user\)\)', main), "and it needs a signed-in user")
jsx = open(os.path.join(ROOT, "frontend", "src", "pages", "Scout.jsx"), encoding="utf-8").read()
ck("const KEEP = {" in jsx and 'getJSON("/api/scout/run/latest")' in jsx, "the page keeps its state across navigation and re-attaches after a reload")
ck(re.search(r"const poll = \(rid, keepPage = false\) => \{\s*stopPolling\(\);\s*setLines\(\[\]\);", jsx),
   "the log is replayed from scratch on re-attach (it used to print twice after Continue)")
print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
