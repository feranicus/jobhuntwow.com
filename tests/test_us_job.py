"""A US JOB IS SEEN AS ONE, AND ITS FORM KEEPS ITS COUNTRY (2026-12-25, Planet Depos). The card said "Remote"; the posting paid dollars and a
401(k); the documents carried the German address; the site read the CV and set "Germany"; the engine could not set it back. No network."""
import asyncio
import os
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_us_")
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, EVENTS_LOG=os.path.join(TMP, "e.jsonl"), JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"))
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"), ROOT]
try:
    import playwright.async_api  # noqa: F401
except Exception:
    a_, b_ = types.ModuleType("playwright"), types.ModuleType("playwright.async_api")
    b_.async_playwright, b_.TimeoutError, a_.async_api = None, TimeoutError, b_
    sys.modules.update({"playwright": a_, "playwright.async_api": b_})
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:300]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


print("[1] what only a US employer writes")
from app import usjob as U, jd_ingest as J  # noqa: E402
ck(U.is_us("Remote", "x " * 3000 + "Benefits: Medical, Dental, 401(k), PTO. EOE M/F/D/V"), "a 401(k) at the very end of a long posting")
ck(U.is_us("Remote", "United States only"), "'United States only'")
ck(not U.is_us("Remote", "401(k) for US staff. Work from anywhere, we hire in Europe."), "open to Europe or the world: not only US")
ck(not U.is_us("Berlin, Germany", "401(k)"), "a real place decides before any sign")
ck(U.us_host("https://recruiting.paylocity.com/x") and not U.us_host("https://jobs.lever.co/x") and not U.us_host("https://paylocity.com.evil.example/x"), "a US payroll system's job page is a US job")


def loc(old, url, read=None, find=None, text=""):
    async def none(u):
        return ""

    async def page(u):
        return (read or {}).get(u) or {}
    return asyncio.run(J.posting_location(old, url, lookup=none, title="PM", company="Acme", text=text, read=page, find=find or (lambda t, c: {"url": ""})))


B = "https://board.example/jobs/1"
ck(loc("Remote", B, find=lambda t, c: {"url": "https://recruiting.paylocity.com/recruiting/Jobs/Details/1"}) == "United States", "the board says 'Remote', the employer's own page is Paylocity: US")
ck(loc("Remote", B, read={B: {"text": "Remote role. 401(k)."}}) == "United States", "the board's own page is read")
ck(loc("Remote", B, read={B: {"text": "Remote in Europe"}}) == "Remote", "nothing says US: nothing is invented")
ck(loc("Munich", B, find=lambda t, c: 1 / 0) == "Munich", "a card with a place is not asked about")


def boom(t, c):
    raise OSError("index")


ck(loc("Remote", B, find=boom) == "Remote", "a broken lookup never stops a document")

print("[2] the card before it is sent")
from app import rebuild as RB, tracker as TR, baseline as BL  # noqa: E402
CARD = {"job_id": "j", "location": "Remote", "jd_url": B, "jd_text": "PM. 401(k).", "title": "PM", "employer": "Acme", "stage": "tailored"}
TR.get = lambda jid: dict(CARD)
TR.set_location = lambda jid, l_: CARD.update(location=l_) or True
BL.info = lambda o, country="": {}
RB.profile_for = lambda o: "- full_name: Eva Example\n"
RB.wrong_heading = lambda *a, **k: ""
RB._manifest = lambda o, j: {"header": {"name": "Eva Example"}, "cover_format": "top5", "cover_layout": __import__("app.electronic", fromlist=["x"]).COVER_LAYOUT, "cover_shape": "ok", **({"region_check": "ok"} if redone else {})}
redone = []


async def one(owner, job, profile, generate=None):
    redone.append(CARD["location"])
    return True, "ok"


RB.rebuild_one = one


async def nothing(u):
    return ""


RB._LOCATE = nothing
r = asyncio.run(RB.fresh("owner@example.org", {"id": "i", "job_id": "j", "title": "PM", "company": "Acme", "url": B}))
ck(r["ok"] and r["region"] == "US" and redone == ["United States"] and "US job" in r["why"], "'Remote' turns out to be the US: German documents are redone as US ones before anything is sent", r)

print("[3] the form")
import known as K  # noqa: E402
import intents as I  # noqa: E402
F = dict(K.FACTS, us_state="Delaware", us_county="Sussex", state_region="Hessen", us_country="United States")


def a(q, region="US", o=None):
    return K.answer(q, o, facts=F, employers=[], region=region)[0]


ck(a("State") == "Delaware" and a("County") == "Sussex" and a("Administrative Area", "") == "Hessen" and a("County", "") == "", "the state and county of the same address")
ck(I.value_for("state_region", F, [], "US") == "Delaware", "...also when the router finds the question (it gave 'Hessen' beside a Delaware address)")
ck(a("Do you give us permission to text you?", o=["--", "Yes", "No"]) == "No" and a("Have you applied for a job with us before?", o=["Yes", "No"]) == "No", "text messages: no; applied before: his file")
import llm_driver as LD  # noqa: E402
LD._defaults = lambda *x: {"city": "Friedberg"}


class Page:
    def __init__(self, div=False, over=False):
        self.div, self.over, self.val, self.log = div, over, "", []
        self.keyboard = self

    async def evaluate(self, js, arg=None):
        if js == LD.READ_JS:
            return self.val
        if js == LD.PICK_JS:
            self.log.append(("pick", arg["want"]))
            return {"picked": arg["want"], "count": 1, "options": [arg["want"]]}
        return self.div if "tagName" in js else False

    async def click(self, css, timeout=0, force=False):
        self.log.append(("click", force))
        if self.over and not force:
            raise RuntimeError("intercepts pointer events")

    async def fill(self, css, v, timeout=0):
        if self.div:
            raise RuntimeError("not an input")
        self.val = v

    async def type(self, css, v, delay=0):
        self.val = v

    async def press(self, k):
        pass

    async def wait_for_timeout(self, ms):
        pass


p = Page()
r = asyncio.run(LD._typeahead(p, "#a", "16192 Coastal Highway", "Address Line 1"))
ck(p.val == "16192 Coastal Highway" and r["picked"], "a street is typed as it is, not replaced by the town", p.val)
p = Page(div=True)
ck(asyncio.run(LD._typeahead(p, "#a", "No", "Applied before?"))["picked"] == "No" and ("pick", "No") in p.log, "a list without an input is opened and chosen")
p = Page(over=True)
ck(asyncio.run(LD._typeahead(p, "#a", "United States", "Country"))["picked"] == "United States" and ("click", True) in p.log, "the shown value lying over the input does not stop it")
src = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
ck("aria-owns" in LD.PICK_JS and LD.PICK_JS.index("'mousedown'") < LD.PICK_JS.index("hit.el.click()"), "the list the field names is used wherever it opens, and it is pressed like a mouse does")
ck("&&!shownOf(el)" in LD.ENUM_JS and "shown:shownOf(el)" in LD.ENUM_JS, "a field that shows a value is not empty")
ck('"_country_fixed"' in src and src.index('"_country_fixed"') < src.index('r["_missing"] = [m.get("label")'), "a country that contradicts the job is changed before anything else")

print("\n[7] JetBrains: dead site, phone country, tick boxes")
import greenhouse as GH  # noqa: E402
import known as K7  # noqa: E402
import recordings as RE7  # noqa: E402
P7 = {"portfolio": "https://owner.example.org/work", "website": "https://example.org", "github": "https://github.com/example", "us_phone": "+13025550100", "phone": "+49 151 0000000"}
_old7, K7.load = K7.load, (lambda *a, **k: (P7, []))
_oldk, RE7._known_value = RE7._known_value, (lambda ats, label: "itzen.ai")
ck(RE7.known_value("greenhouse", "Website/Portfolio/Github Link") == P7["portfolio"], "a link comes from his file, not from an old recording")
ck(RE7.known_value("greenhouse", "Website") == P7["website"] and RE7.known_value("greenhouse", "Anything") != "itzen.ai", "the dead site is never typed again")
PL = ["Berlin, Germany", "Munich, Germany", "Remote, Germany", "Prague, Czech Republic"]
ck(K7.answer("Which is your preferred location for this role? *", PL)[0] == "Remote, Germany", "preferred location: remote where he lives")
ck(K7.answer("Which is your preferred location for this role? *", ["Paris", "Prague"])[0] == "", "...and nothing is made up when it is not offered")
os.environ.pop("JHW_JOB_REGION", None)
ck(GH.phone_contact("+49 151 0000000") == ("1510000000", "Germany"), "the number and its country are one decision")
os.environ["JHW_JOB_REGION"] = "US"
ck(GH.phone_contact("+49 151 0000000") == ("3025550100", "United States"), "...on a US job both are American")
os.environ.pop("JHW_JOB_REGION", None)
ck(GH.phone_country_open({"label": "Country", "value": "", "required": False}, ["phone"]) and not GH.phone_country_open({"label": "Country", "value": "Germany +49"}, ["phone"])
   and not GH.phone_country_open({"label": "Country", "value": ""}, []), "the list beside a filled number may not stay empty")


class Ticks:
    def __init__(self, keeps=True):
        self.keeps, self.set = keeps, []

    async def evaluate(self, js, arg=None):
        if js == K7.CHECKS_JS:
            return [{"g": 0, "question": "Which is your preferred location for this role?*", "options": PL}]
        self.set.append(arg)
        return self.keeps


t7 = Ticks()
ck(asyncio.run(K7.fill_checkgroups(t7, log=lambda *_: None)) == [] and t7.set == ["0:2"], "one box is ticked and read back")
ck(len(asyncio.run(K7.fill_checkgroups(Ticks(False), log=lambda *_: None))) == 1, "a box that did not stay ticked is still open: no Submit")
K7.load, RE7._known_value = _old7, _oldk

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
