"""A FAIR NO (1 Jan 2027). His words about Buildots, rejected as "construction site PM": "really?". It sells AI software, the job is the rollout at customers.
The 46 scores of that hour, read one by one, showed three faults of ours: pages of Comeet were never read, the place Israel counted against a job, and one wish of his was read as the only one."""
import asyncio
import io
import json
import os
import sys
import tempfile
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP, ME = tempfile.mkdtemp(), "owner@example.org"
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, EVENTS_LOG=os.path.join(TMP, "e.jsonl"), JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), AUTOPILOT_DB=os.path.join(TMP, "a.sqlite"), AUTOPILOT_USERS=ME, JHW_TEST="1", JHW_GONE_LOOK="0")
sys.path[:0] = [os.path.join(ROOT, "backend"), os.path.join(ROOT, "agent")]
try:
    import playwright.async_api  # noqa: F401
except ImportError:
    a_, b_ = types.ModuleType("playwright"), types.ModuleType("playwright.async_api")
    b_.async_playwright, b_.TimeoutError = None, TimeoutError
    sys.modules.update({"playwright": a_, "playwright.async_api": b_})
import autopilot_worker as wk  # noqa: E402
from app import autopilot as ap, engagement as EN, qualify as Q  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:700]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


print("[1] the page is read")
BODY = "<p>Lead complex Digital and CRM projects end-to-end for customers.</p>" * 12
DATA = {"name": "Senior Project Manager", "company_name": "Acme IT", "location": {"city": "Haifa", "country": "IL"}, "employment_type": "Full-time", "custom_fields": {"details": [{"name": "Requirements", "order": 2, "value": "<li>5 years</li>"}, {"name": "Description", "order": 1, "value": BODY}]}}
SHELL = "<html><body><div>All Jobs</div><p>No open positions at this time</p><script>var POSITION_DATA ;\n POSITION_DATA = %s;\n var X = {};</script></body></html>"
page = SHELL % json.dumps(DATA).replace("<", "\\u003C")
t = wk.own_data(page)
ck(t.startswith("Senior Project Manager . Acme IT . Haifa, IL . Full-time . Description: Lead complex Digital and CRM") and t.index("Description") < t.index("Requirements") and "<" not in t, "Comeet's own data becomes the text of the job", t[:200])
ck(wk.own_data("<p>x</p>") == "" and wk.own_data("POSITION_DATA = {broken") == "", "another page, or broken data: nothing invented")


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


opener = lambda html_: (lambda req, timeout=0: Resp(html_.encode()))  # noqa: E731
looked = []
wk.render_posting = lambda u: looked.append(u) or (FULL, "<p>x</p>")
FULL = "the full text our own browser read " * 60
home = types.SimpleNamespace(open=None)
wk.route_home, wk.home_state, wk._opener = (lambda blocked: True), (lambda: {"state": "on"}), (lambda p: home)
home.open = opener(page)
got = wk.fetch_jd("https://www.comeet.com/jobs/acme/1.1/pm/2.2", opener(page))
ck("Lead complex Digital" in got and looked == [], "a Comeet job has its text at once, without a browser", (got[:80], looked))
home.open = opener("<div id=root></div><p>menu only</p>")
got = wk.fetch_jd("https://jobs.example.org/spa", opener("<div id=root></div>"))
ck(got.startswith("the full text our own browser read") and looked, "the reader through his PC does not put an empty shell over the full text", got[:80])
home.open = opener("<p>" + "the real posting " * 20 + "</p>")
wk.render_posting = lambda u: ("Attention Required! | Cloudflare " * 30, "Attention Required! | Cloudflare")
if wk.BLOCK_RX.search("Attention Required! | Cloudflare"):
    got = wk.fetch_jd("https://jobs.example.org/waf", opener("<p>short</p>"))
    ck(got.startswith("the real posting"), "but a page that refused us is replaced, also by a shorter one", got[:80])

print("[2] what is no reason")


def run(answers, **k):
    seen, a = [], iter(answers)

    async def ask(role, msgs):
        seen.append(msgs)
        s, w = next(a)
        return json.dumps({"score": s, "why": w})
    r = asyncio.run(Q.qualify("Senior Project Manager", "Acme", "We deliver software projects for customers. " * 50, "## job_focus", ask=ask, location="Haifa, Israel", **dict(dict(owner_rules=True), **k)))
    return r, seen


r, seen = run([(0, "No job description provided"), (7, "IT delivery PM - his field"), (0, "No open positions at this time"), (7, "IT PM")])
ck(r["verdict"] == "qualified", "a model that had no text has no voice", r)
r, _ = run([(0, "No job description provided")] * 4)
ck(r["verdict"] == "hold" and r["why"] == Q.UNREAD and not any(r["why"].startswith(w) for w in Q.RETRY_ITSELF), "nobody had a text: it is said, not rejected, and not asked again each hour", r)
r, _ = run([(3, "Technical PM, but Israel"), (7, "IT PM"), (7, "IT PM")])
ck(r["verdict"] == "qualified", "Israel is no minus", r)
r, _ = run([(3, "Israel-only, low pay")] * 4)
ck(r["verdict"] == "rejected", "when all say so and nothing else is known, their word counts", r)
r, _ = run([(1, "Construction site PM, not tech"), (2, "Construction PM")])
ck(r["verdict"] == "rejected", "a real building site stays a no", r)
ck(seen[0][0]["content"].endswith(Q.FAIR) and "Judge the WORK, not who buys it" in Q.FAIR, "the rule stands last, after his wishes and lessons")
_, seen = run([(7, "x"), (7, "y")], owner_rules=False, own={"wants": ["nurse"]})
ck(Q.FAIR not in seen[0][0]["content"], "a member is judged by his own words, not by these")

print("[3] full-time is not a contract")
ck(EN.classify("Project Manager", "Solutions By role General contractors Owners. Operations Full-time. Work with contractors and subcontractors.").get("group") != "contract", "a customer called contractor makes no contract job")
ck(EN.classify("Project Manager", "We are looking for a contractor for 6 months.").get("group") == "contract", "a contractor who is looked for does")

print("[4] the jobs of before are read again, once")
ap._log = lambda **k: None
now = int(time.time())
V = lambda *v: json.dumps({"qv": Q.QUALIFIER_V, "votes": [{"model": "m", "score": s, "why": w} for s, w in v]})  # noqa: E731
ROWS = [("comeet", "https://www.comeet.com/jobs/a/1/pm/2", "x", V((0, "HR ops, not tech")), now), ("place", "https://a.test/1", "x", V((3, "IT PM, but Israel")), now), ("blind", "https://a.test/2", "x", V((0, "No job description provided")), now),
        ("site", "https://a.test/3", "Construction", V((1, "Construction site PM")), now), ("his", "https://www.comeet.com/jobs/a/1/pm/3", "Skipped by you", V((0, "x")), now), ("rule", "https://www.comeet.com/jobs/a/1/pm/4", "Hybrid", V(), now), ("old", "https://www.comeet.com/jobs/a/1/pm/5", "x", V((0, "x")), now - 60 * 86400)]
with ap._lock, ap._con() as c:
    c.execute("INSERT INTO campaigns VALUES ('c1', ?, ?, 'q', '{}', 'active')", (ME, now))
    c.execute("INSERT INTO campaigns VALUES ('c0', ?, ?, 'q', '{}', 'stopped')", (ME, now - 9))
    for i, u, w, s, at in ROWS:
        c.execute("INSERT INTO items(id, campaign, owner, url, url_key, title, company, location, state, stage, why, score, created, updated) VALUES (?, 'c0', ?, ?, ?, 'PM', ?, 'Haifa', 'rejected', '', ?, ?, ?, ?)", (i, ME, u, i, i, w, s, at, at))
    n = ap.requalify_unfair(c, None, now)
    st = {r["id"]: (r["state"], r["campaign"]) for r in c.execute("SELECT id, state, campaign FROM items")}
    ck(n == 3 and {k for k, v in st.items() if v == ("queued", "c1")} == {"comeet", "place", "blind"}, "ours come back into the running search; his own no, a rule, a building site and old ones stay", st)
    ck(ap.requalify_unfair(c, None, now) == 0, "once")
ck("requalify_unfair(c, owners, now)" in open(os.path.join(ROOT, "backend", "app", "autopilot.py"), encoding="utf-8").read().split("def claim", 1)[1], "and the agent does it by itself")

print("test_fair: %s" % ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
