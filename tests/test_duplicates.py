"""ONE POSTING, ONE ROW (2026-12-17, his words: "one job is added like gazilion times we need to put inside our
classification and scoring process also the aspects of classifying duplicates and rejecting them automatically").
Measured on azolotarev108's run: Bjak posted 'Product Owner, Technical - AI Neobank' once per country under
'bjakcareer' and 'Bjak' - ~40 rows, each screened, tailored and applied to (4 min of engine each)."""
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_TMP = tempfile.mkdtemp()
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "ap.sqlite"), "JHW_TRACKER_DB": os.path.join(_TMP, "t.sqlite"),
                   "AUTOPILOT_USERS": "feranicus@gmail.com", "AUTOPILOT_POOL": "1", "ALERTS_ENABLED": "0"})
FAILS = []


def ck(cond, label, detail=""):
    print("  %s  %s%s" % ("ok  " if cond else "FAIL", label, ("   " + str(detail)[:200]) if detail != "" else ""), flush=True)
    if not cond:
        FAILS.append(label)


from app import autopilot as ap  # noqa: E402

print("\n[1] the key: same role at the same employer, whatever the board calls them")
same = [(("Product Owner, Technical - AI Neobank", "bjakcareer"), ("Product Owner, Technical - AI Neobank", "Bjak")),
        (("Projektmanager (m/w/d) in Vollzeit", "Immo-Marketer"), ("Projektmanager (w/m/d)", "Immo-Marketer GmbH")),
        (("Senior PM (all genders)", "Acme Careers"), ("Senior PM - Remote", "ACME")),
        (("IT-Projektleiter (m/w/d)", "BWI GmbH"), ("IT Projektleiter", "BWI"))]
for a, b in same:
    ck(ap.job_key(*a) == ap.job_key(*b) != "", "same posting: %s / %s" % (a[1], b[1]), (ap.job_key(*a), ap.job_key(*b)))
differ = [(("Product Owner, Technical - AI Neobank", "Bjak"), ("Product Owner, Technical - AI Finance", "Bjak")),
          (("Product Owner", "Netguru"), ("Product Owner", "Bjak")),
          (("Senior Project Manager", "Acme"), ("Project Manager", "Acme"))]
for a, b in differ:
    ck(ap.job_key(*a) != ap.job_key(*b), "different jobs stay apart: %s / %s" % (a[0][-12:], b[0][-12:]))
ck(ap.job_key("", "Acme") == "" and ap.job_key("PM", "") == "", "no title or no employer = no key (never merged on a blank)")

print("\n[2] HIS RUN: 40 Bjak rows across countries and both company spellings -> one per role")
U = "azolotarev108@gmail.com"
jobs = []
for i, country in enumerate(["Tokyo", "Bangkok", "Lisbon", "Vienna", "Seoul", "London", "Beijing", "Dubai", "Paris", "Rome"]):
    for role in ("AI Neobank", "AI Finance", "AI Stockbroking", "AI Investing"):
        jobs.append({"url": "https://jobs.ashbyhq.com/bjakcareer/%s-%d" % (role.replace(" ", "").lower(), i),
                     "role": "Product Owner, Technical - %s" % role, "company": "bjakcareer" if i % 2 else "Bjak",
                     "location": country})
jobs.append({"url": "https://netguru.example/po", "role": "Product Owner - Freelance", "company": "Netguru"})
r = ap.start(U, jobs, query="product owner")
with ap._lock, ap._con() as c:
    live = [dict(x) for x in c.execute("SELECT title, company, state FROM items WHERE owner=? AND state!='rejected'", (U,))]
    dup = c.execute("SELECT COUNT(*) FROM items WHERE owner=? AND why LIKE 'Duplicate of%'", (U,)).fetchone()[0]
ck(len(live) == 5 and dup == 36 and r["duplicates_rejected"] == 36 and r["queued"] == 5,
   "41 rows -> 5 jobs to screen (4 Bjak roles + Netguru); 36 duplicates rejected and COUNTED", (len(live), dup, r))
ev = ap.status(U, events=5)["events"]
ck(any("36 duplicate posting(s) rejected" in e["line"] for e in ev), "the live window says how many duplicates were rejected")

print("\n[3] never undo work: the copy that got furthest survives; applied / working are never touched")
V = "v@example.org"
ap.start(V, [{"url": "https://a.example/1", "role": "Product Manager", "company": "Zeta"}])
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='applied' WHERE owner=?", (V,))
ap.start(V, [{"url": "https://a.example/2", "role": "Product Manager (m/w/d)", "company": "Zeta GmbH"},
             {"url": "https://a.example/3", "role": "Product Manager", "company": "ZETA careers"}])
with ap._lock, ap._con() as c:
    st = sorted((x["url"][-1], x["state"], (x["why"] or "")[:12]) for x in c.execute("SELECT url, state, why FROM items WHERE owner=?", (V,)))
ck(st == [("1", "applied", ""), ("2", "rejected", "Duplicate of"), ("3", "rejected", "Duplicate of")],
   "an APPLIED posting is kept; its later copies are rejected - it is never sent twice", st)
V2 = "v2@example.org"                    # the past: the SAME posting already applied twice (before this dedupe)
ap.start(V2, [{"url": "https://d.example/1", "role": "Product Manager", "company": "Eta"},
              {"url": "https://d.example/2", "role": "Product Manager", "company": "Eta Careers"}])
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='applied', why='the site confirmed the submission' WHERE owner=?", (V2,))
    ap.dedupe(c, [V2])
    st2 = [x["state"] for x in c.execute("SELECT state FROM items WHERE owner=?", (V2,))]
ck(st2 == ["applied", "applied"], "two APPLIED copies both stay applied - history is never rewritten", st2)
W = "w@example.org"
ap.start(W, [{"url": "https://b.example/1", "role": "Delivery Lead", "company": "Kappa"}])
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='working', worker='slot1:twin', lease_until=? WHERE owner=?", (int(time.time()) + 600, W))
    c.execute("INSERT INTO items (id, campaign, owner, url, url_key, title, company, location, ats, state, stage, created, updated) "
              "SELECT 'it-older-copy', campaign, owner, 'https://b.example/0', 'k0', title, company, '', '', 'queued', '', created-100, created "
              "FROM items WHERE owner=?", (W,))
ap.claim("slot1:twin", owners=[W])
with ap._lock, ap._con() as c:
    st = {x["id"]: x["state"] for x in c.execute("SELECT id, state FROM items WHERE owner=?", (W,))}
ck(st["it-older-copy"] == "rejected" and list(st.values()).count("working") == 1,
   "a WORKING copy beats an older queued one (work in flight is never cancelled by the dedupe)", st)

print("\n[4] rows already in the store are cleaned at the next claim, and a duplicate never comes back")
X = "x@example.org"
ap.start(X, [{"url": "https://c.example/1", "role": "Scrum Master", "company": "Omega"}])
with ap._lock, ap._con() as c:
    c.execute("UPDATE items SET state='qualified' WHERE owner=?", (X,))     # his screenshot: every copy 'qualified'
    c.execute("INSERT INTO items (id, campaign, owner, url, url_key, title, company, location, ats, state, stage, created, updated) "
              "SELECT 'it-legacy', campaign, owner, 'https://c.example/2', 'k2', 'Scrum Master (all genders)', 'Omega Jobs', '', '', 'qualified', '', created+5, created "
              "FROM items WHERE owner=?", (X,))
ap.claim("w", owners=[X])
with ap._lock, ap._con() as c:
    lg = dict(c.execute("SELECT state, why, score FROM items WHERE id='it-legacy'").fetchone())
ck(lg["state"] == "rejected" and lg["why"].startswith(ap.DUPLICATE_OF), "a legacy QUALIFIED copy (his screenshot) is rejected at the next claim", lg)
ck(not ap.retryable("rejected", lg["why"], lg["score"]), "Re-score and a new Start never resurrect a duplicate")
ap.rescore(X)
with ap._lock, ap._con() as c:
    ck(c.execute("SELECT state FROM items WHERE id='it-legacy'").fetchone()[0] == "rejected", "...measured: rescore left it rejected")
lab = ap.with_labels(dict(lg, state="rejected", title="Scrum Master", company="Omega", id="it-legacy", stage="", job_id=""))
ck(lab["fit"]["short"] == "Duplicate" and "#it-" in lab["fit"]["why"], "Job Scout's Fit reads 'Duplicate', the reason names the job kept", lab["fit"])

print("\n[5] WIRED: start() and claim() both call the ONE dedupe")
src = open(os.path.join(ROOT, "backend", "app", "autopilot.py"), encoding="utf-8").read()
st_src = src.split("\ndef start(", 1)[1].split("\ndef ", 1)[0]
cl_src = src.split("\ndef claim(", 1)[1].split("\ndef ", 1)[0]
ck("dedupe(c, [owner])" in st_src and "dedupe(c, owners)" in cl_src and src.count("def job_key(") == 1, "one key, one dedupe, two doors")

print("\n[6] the two apply blockers in the same run")
ag = open(os.path.join(ROOT, "agent", "agent.py"), encoding="utf-8").read()
i_slot = ag.find('os.getenv("JHW_SLOT", "").strip() and (_is_gh or "ashbyhq.com" in ats)')
ck(0 < i_slot < ag.find("Greenhouse — recorded adapter (incl.") and i_slot < ag.find("Ashby — recorded adapter (upload")
   and "llm_driver.run(block, resume_path" in ag[i_slot:i_slot + 900],
   "a STANDBY SLOT goes schema-first on Greenhouse/Ashby, BEFORE his recorded adapters (they asked her for a phone "
   "they could not read and waited 4 min, 44 times)")
ld = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
sub = ld.split("async def _submit(", 1)[1].split("\nasync def ", 1)[0]
ck(sub.index("_silent_bot_check(page)") < sub.index('st["captcha"] = True') < sub.index("elif not ok and st.get(\"captcha\")"),
   "a submit with no confirmation on a page running a bot check becomes the HUMAN-CHECK hold (40 of 40 Ashby submits)")
sys.path.insert(0, os.path.join(ROOT, "agent", "flows"))
import asyncio  # noqa: E402
import importlib  # noqa: E402
import types as _ty  # noqa: E402
try:                                  # his ship Python has no playwright: the driver's module import must not need it
    import playwright.async_api  # noqa: F401,E402
except Exception:
    _pwm = _ty.ModuleType("playwright"); _pwa = _ty.ModuleType("playwright.async_api")
    _pwa.async_playwright = None; _pwa.TimeoutError = TimeoutError; _pwm.async_api = _pwa
    sys.modules.setdefault("playwright", _pwm); sys.modules.setdefault("playwright.async_api", _pwa)
LD = importlib.import_module("llm_driver")


class _P:
    def __init__(self, r):
        self.r = r

    async def evaluate(self, js, *a):
        if isinstance(self.r, Exception):
            raise self.r
        return self.r
ck(asyncio.new_event_loop().run_until_complete(LD._silent_bot_check(_P({"why": "a recaptcha check is loaded", "said": ""})))["why"],
   "the helper passes the page's verdict through")
ck(asyncio.new_event_loop().run_until_complete(LD._silent_bot_check(_P(RuntimeError("closed"))))["why"] == "",
   "a page that cannot be read is NOT called a bot check (no hold on a guess)")
ck(all(w in LD.SILENT_BOT_JS for w in ("recaptcha", "hcaptcha", "turnstile", "flagged as (possible )?spam", "[role=alert]")),
   "the check covers invisible reCAPTCHA/hCaptcha/Turnstile, the site's spam wording, and reads its alert text")

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
