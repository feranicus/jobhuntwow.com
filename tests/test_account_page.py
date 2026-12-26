"""SIGN-UP AND SIGN-IN PAGES (2026-12-25, SuccessFactors: 19 of 47 stopped applications). A password rule beside the box was read as an error, our
password was longer than the site takes, and "Sign In" was banned on the sign-in page. The driver's own loop runs here; [6] runs in a real browser when
JHW_CHROMIUM is set, else NOT MEASURED. No internet, an invented person, no model."""
import asyncio
import json
import os
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_acc_")
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, JHW_ATS_ACCOUNTS=os.path.join(TMP, "acc.json"), EVENTS_LOG=os.path.join(TMP, "e.jsonl"),
                  JHW_ASK_DIR=os.path.join(TMP, "asks"), JHW_PROFILE=os.path.join(TMP, "none.md"), JHW_AUTOPILOT="1", JHW_VAULT_REMOTE="0")
for k in ("JHW_ATS_PASSWORD", "JHW_RESUME_TAB", "JHW_JOB_REGION", "JHW_JOB_TITLE", "JHW_FILL_PLAN", "JHW_BROWSER_PROXY", "JHW_SLOT"):
    os.environ.pop(k, None)
CHROME = os.getenv("JHW_CHROMIUM", "") if os.path.exists(os.getenv("JHW_CHROMIUM", "") or "-") else ""      # a setting is not a browser (the ship of 11:39)
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend"), ROOT]
try:
    import playwright.async_api  # noqa: F401
except Exception:
    CHROME = ""
    a_, b_ = types.ModuleType("playwright"), types.ModuleType("playwright.async_api")
    b_.async_playwright, b_.TimeoutError, a_.async_api = None, TimeoutError, b_
    sys.modules.update({"playwright": a_, "playwright.async_api": b_})
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:500]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


import atscreds as AC  # noqa: E402
import known as K  # noqa: E402
import llm_driver as LD  # noqa: E402
import snapshot as SN  # noqa: E402
REAL = (LD.async_playwright, LD._connect, LD._llm)

SF = "https://career5.successfactors.eu/career?company=acme"
RULE = "Password must be at least 8 characters long."


class Page:
    """A sign-up or a sign-in page: a password box, the site's rule under it, one button."""

    def __init__(self, button):
        self.url, self.button, self.pw, self.sent, self.n = SF, button, "", "", 0
        self.frames, self.keyboard = [], types.SimpleNamespace(press=self.nothing)

    async def nothing(self, *a, **k):
        return None
    goto = wait_for_timeout = wait_for_load_state = bring_to_front = nothing

    def set_default_timeout(self, ms):
        return None

    async def content(self):
        return ""

    async def evaluate(self, js, arg=None):
        if js == LD.ENUM_JS:
            if self.sent:
                return {"url": SF + "#profile", "els": [{"i": i, "tag": "button", "type": "", "role": "", "label": "", "text": "Info %d" % i, "val": "", "css": ""} for i in range(9)],
                        "missing": [], "errors": [], "review": False}
            els = [{"i": i, "tag": "button", "type": "", "role": "", "label": "", "text": "Info %d" % i, "val": "", "css": ""} for i in range(8)]
            els += [{"i": 8, "tag": "input", "type": "password", "role": "", "label": "Choose Password:", "text": "", "val": self.pw, "css": "#pw"},
                    {"i": 9, "tag": "button", "type": "submit", "role": "", "label": "", "text": self.button, "val": "", "css": ""}]
            return {"url": SF, "els": els, "missing": [] if self.pw else [{"i": 8, "label": "Choose Password:", "type": "password"}], "review": False,
                    "errors": [{"msg": RULE, "i": 8, "label": "Choose Password:", "css": "#pw", "tag": "input", "arr": False, "val": self.pw, "summary": False}]}
        if js == LD.READ_JS:
            return self.pw
        if js == getattr(LD, "ACCOUNT_JS", None):
            return [RULE, "We already have an account for someone@acme.test"]
        return None

    async def fill(self, sel, value, **k):
        self.pw, self.n = value, self.n + 1

    async def click(self, sel, **k):
        if sel == "[data-jhw-idx='9']":
            self.sent = self.pw

    def locator(self, sel):
        class L:
            first = property(lambda s: s)

            async def count(self):
                return 1 if "data-jhw-idx" in sel else 0

            async def is_visible(self):
                return False
        return L()


class PW:
    async def start(self):
        return self

    async def stop(self):
        return None
    close = stop


def drive(pg, stubborn=False):
    said = []

    async def conn(pw):
        return pw, None, pg

    async def model(msgs):
        head = msgs[-1]["content"].split("ELEMENTS:")[0]
        if stubborn or RULE in head:                    # what a model does with "fix these FIRST"
            return '{"action":"fill","i":8,"value":"x"}'
        return '{"action":"done"}' if pg.sent else '{"action":"click","i":9}'

    async def none(*a, **k):
        return None
    LD.async_playwright, LD._connect, LD._llm, LD._jev_next, LD._schema_prefill = PW, conn, model, none, none
    LD.FA = LD.SNAP = None
    LD.print = lambda *a, **k: said.append(" ".join(str(x) for x in a))
    try:
        r = asyncio.run(LD.run("FACTS", url=pg.url, max_steps=12, data={}))
    finally:
        del LD.print
    return r, "\n".join(said)


print("[1] the sign-up page")
pg = Page("Create Account")
r, log = drive(pg)
ck(bool(pg.sent) and pg.n == 1, "the box is filled ONCE and 'Create Account' is pressed", (pg.n, bool(pg.sent), r["note"]))
ck(8 <= len(pg.pw) <= 18, "with a password SuccessFactors takes (8 to 18 characters)", len(pg.pw))

print("[2] the sign-in page")
pg = Page("Sign In")
r, log = drive(pg)
ck(bool(pg.sent), "'Sign In' is pressed on the sign-in page", (r["note"], log[-300:]))
els = [{"i": 0, "type": "", "text": "Sign In"}, {"i": 1, "type": "text", "label": "First name"}]
ck(not LD.sign_in_form(els), "without a password box 'Sign In' stays a step-bar button")

print("[3] a page that really refuses")
pg = Page("Create Account")
r, log = drive(pg, stubborn=True)
ck("GAVE UP" in log and "the sign-in page says: " + RULE in log, "the log shows what the page says", log[-400:])
ck("someone@acme.test" not in log, "without e-mail addresses")
ck(pg.pw and pg.pw not in log, "and never the password")

print("[4] rules and passwords")
good, long_ = "Aa1" + "x" * 9, "Aa1" + "x" * 17
for rule, pw, want in ((RULE, good, False), (RULE, "Aa1", True), ("Password must not be longer than 18 characters.", long_, True),
                       ("8-18 characters long and cannot contain any space or Unicode characters.", good, False), ("Das Kennwort darf nicht länger als 18 Zeichen sein.", long_, True),
                       ("Password must contain at least one upper case and one lower case letter.", good.lower(), True), ("Password must contain at least one number or punctuation character.", "Aax!", False),
                       ("Invalid password.", good, None), ("The password must be the same in both boxes.", good, None)):
    ck(AC.rule_broken(rule, pw) is want, "%s -> %s" % (rule, want), AC.rule_broken(rule, pw))
ck(LD.real_errors([{"msg": "Invalid password."}, {"msg": "Email is required"}], lambda: good) == [{"msg": "Invalid password."}, {"msg": "Email is required"}], "a real complaint stays")
ck(LD.real_errors([{"msg": RULE}], lambda: "") == [{"msg": RULE}], "no password known: nothing is hidden")
AC.save({"_vendor_passwords": {"successfactors": long_, "workday": long_}})
new = AC.password_for("successfactors")
ck(len(new) <= 18 and AC.password_for("successfactors") == new and AC.load()["_vendor_passwords"]["successfactors_old"] == long_, "the old 20-character one is replaced once and kept aside")
ck(AC.password_for("workday") == long_, "other systems keep theirs")
AC.set_default_password(good)
ck(AC.password_for("successfactors") == good, "his own password is used where it fits")
AC.set_default_password(long_)
ck(AC.password_for("successfactors") == new and AC.password_for("workday") == long_, "where it does not fit the site gets its own; everywhere else his")

print("[5] what he is asked")
p = SN.plan({"missing": [{"label": "Kennwort erneut eingeben: *", "type": "password"}, {"label": "Retype Password", "type": "text"}, {"label": "Favourite colour", "type": "text"}]})
ck(p["ask"] == ["Favourite colour"], "a password is never a question for him", p)
ck(K.answer("Land/Region", [], facts={"country": "Germany"}, employers=[])[0] == "Germany", "'Land/Region' is his country")
for lab in ("Retype Email Address:", "E-Mail-Adresse erneut eingeben:", "Re-enter email"):
    ck((K.answer(lab, [], facts={"email": "eva@example.org"}, employers=[]) or [""])[0] == "eva@example.org", "%r is his address again" % lab)

print("[6] the sign-up page in a real browser, under its real host name")
SIGNUP = """<!doctype html><meta charset=utf-8><title>Career Opportunities: Create an Account</title><h1>Create an Account</h1><form id=F onsubmit="return false">
<div><label for=em>Email Address:*</label><input id=em type=text></div><div><label for=em2>Retype Email Address:*</label><input id=em2 type=text></div>
<div><label for=pw>Choose Password:*</label><input id=pw type=password aria-describedby=rule><div id=rule class=error role=alert>Password must be at least 8 characters long.</div></div>
<div><label for=pw2>Retype Password:*</label><input id=pw2 type=password></div>
<div><label for=fn>First Name:*</label><input id=fn type=text></div><div><label for=ln>Last Name:*</label><input id=ln type=text></div>
<div><label for=co>Country/Region:*</label><select id=co><option value="">No Selection</option><option>France</option><option>Germany</option></select></div>
<p id=bad role=alert></p><button type=button id=go>Create Account</button></form><script>
const v=i=>document.getElementById(i).value,p=[];document.getElementById('pw').addEventListener('change',()=>p.push(1));
document.getElementById('go').onclick=()=>{const w=v('pw'),bad=w.length<8||w.length>18?'Password must be 8-18 characters long.':w!==v('pw2')?'The passwords are not the same.':v('em')!==v('em2')?'The addresses are not the same.':'';
fetch('/sent',{method:'POST',body:JSON.stringify({ok:!bad,bad,len:w.length,typed:p.length,first:v('fn'),last:v('ln'),country:v('co'),email:v('em')})}).then(()=>{if(bad)document.getElementById('bad').textContent=bad;else document.body.innerHTML='<h1>My Candidate Profile</h1>'+'<button>Section</button>'.repeat(9)})};</script>"""


async def real_browser():
    import workday_wd as WD
    WD.CAND_MD = os.environ["JHW_PROFILE"] = os.path.join(TMP, "candidate.md")
    with open(WD.CAND_MD, "w", encoding="utf-8") as fh:
        fh.write("## identity\n- full_name: Eva Example\n- first_name: Eva\n- last_name: Example\n## contact\n- email: eva@example.org\n- city: Berlin\n- country: Germany\n")
    LD._DEF_CACHE.clear()
    sent = []

    async def serve(route):
        if route.request.method == "POST":
            sent.append(json.loads(route.request.post_data))
            return await route.fulfill(status=200, body="ok")
        return await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=SIGNUP) if route.request.is_navigation_request() else await route.abort()

    async def connect(pw):
        b = await pw.chromium.launch(headless=True, executable_path=CHROME, args=["--headless=shell", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"])
        ctx = await b.new_context()
        await ctx.route("**/*", serve)
        return b, ctx, await ctx.new_page()

    async def model(msgs):                                                      # a plain helper: repairs what is called wrong, else presses the button
        els = await box["page"].evaluate("() => [...document.querySelectorAll('[data-jhw-idx]')].map(e => [e.getAttribute('data-jhw-idx'), e.id])")
        at = {i: int(n) for n, i in els}
        if "go" not in at:
            return '{"action":"done"}'
        return json.dumps({"action": "fill", "i": at["pw"], "value": "x"} if RULE in msgs[-1]["content"].split("ELEMENTS:")[0] else {"action": "click", "i": at["go"]})
    box = {}

    async def conn(pw):
        b, ctx, box["page"] = await connect(pw)
        return b, ctx, box["page"]
    LD.async_playwright, LD._connect, LD._llm = REAL[0], conn, model
    r = await LD.run("FACTS", url="https://career55.sapsf.eu/careers?company=acme", max_steps=14, data={})
    return r, sent


if not CHROME:
    print("  NOT MEASURED: no browser on this machine (set JHW_CHROMIUM)")
else:
    AC.save({})
    r, sent = asyncio.run(real_browser())
    ck(len(sent) == 1 and sent[0]["ok"], "'Create Account' is pressed once and the site takes the account", (sent, r["note"]))
    got = sent[0] if sent else {}
    ck({k: got.get(k) for k in ("first", "last", "country", "email")} == {"first": "Eva", "last": "Example", "country": "Germany", "email": "eva@example.org"}, "with his own data", got)

print("test_account_page: %d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
