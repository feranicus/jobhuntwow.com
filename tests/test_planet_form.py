"""ONE US FORM, SIX WRONG ANSWERS (2026-12-25, Planet and Wrangu): voluntary lists left empty, a portfolio link to a site that is gone,
a mailing address answered with "references", the German phone and figure on a US job, a model's "Yes" over his own "No", a consent box
nobody ticked. RUN here with fakes and invented people: no browser, no network."""
import asyncio
import json
import os
import re
import sys
import tempfile
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_planet_")
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, EVENTS_LOG=os.path.join(TMP, "e.jsonl"), JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), JHW_MEMORY=os.path.join(TMP, "m.sqlite"))
os.environ.pop("JHW_JOB_REGION", None)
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


def rd(*p):
    return open(os.path.join(ROOT, *p), encoding="utf-8").read()


print("[1] a site that is gone")
import known as K  # noqa: E402
from app import names as N  # noqa: E402
GONE, NOW = next(iter(N.RETIRED_SITES.items()))
ck(K.RETIRED_SITES == N.RETIRED_SITES, "the agent and the website replace the same addresses")
ck(N.current("%s (formerly %s), a SaaS" % (NOW, GONE)) == K.fresh("%s (formerly %s), a SaaS" % (NOW, GONE)) == NOW + ", a SaaS", "his new CV says \"formerly\": the bracket goes, it never reads \"formerly\" the new name")
ck(N.current({"a": ["https://%s/x" % GONE, "www.%s" % GONE.upper()], "b": 3}) == {"a": ["https://%s/x" % NOW, NOW], "b": 3}, "inside lists and records too")
ck(N.current("CyberGod LLC, not%s" % GONE) == "CyberGod LLC, not%s" % GONE, "the company's name is not an address")
cand = rd("agent", "userdata", "candidate.md")
ck(not N.stale(cand) and "- website: https://%s" % NOW in cand and re.search(r"(?m)^- portfolio: https://\S+github\.io/", cand), "candidate.md: today's site, and his portfolio page on its own line")
for f in (("agent", "templates", "cover_letter.html"), ("agent", "templates", "resume.html"), ("agent", "flows", "knowledge", "pinpoint.json")):
    if not os.path.exists(os.path.join(ROOT, *f)):
        print("  --   %s: NOT MEASURED, not in this checkout (gitignored)" % f[-1])
        continue
    ck(not N.stale(rd(*f)), "not in %s" % f[-1])
F = dict(K.FACTS, website="https://new.example", portfolio="https://pages.example/me/", address_line="Teststr. 1", postal_code="12345", us_company="Example LLC", us_address_line="1 Main St",
         us_state_code="DE", us_postal_code="19901", references_answer="On request.", references_full="A B, X")


def a(q, o=None, region=""):
    return K.answer(q, o, facts=F, employers=[], region=region)[0]


ck(a("Portfolio URL") == F["portfolio"] and a("Link to your portfolio") == F["portfolio"], "a portfolio question gets the portfolio page")
ck(a("Other website") == F["website"] and a("Personal website") == F["website"], "a website question gets the website")
import memory as MEM  # noqa: E402
MEM.remember("What did you build?", "I built %s alone, end to end." % GONE, source="human")
ck(NOW in MEM.recall("What did you build?") and GONE not in MEM.recall("What did you build?"), "an old answer is given with today's address", MEM.recall("What did you build?"))

print("[2] the address, and which country's facts")
MAILQ = "Please share your mailing address for future reference."
ck(a(MAILQ) == "Teststr. 1, 12345 Friedberg, Germany", "a mailing address is an address, not 'references on request'", a(MAILQ))
ck(a(MAILQ, region="US") == "Example LLC, 1 Main St, Lewes, DE 19901, USA", "on a US job: his US company's", a(MAILQ, region="US"))
ck(a("References") == "On request.", "a question for references still gets them")
ck(K.form_region(["Are you legally authorized to work in the US for any employer without sponsorship?"]) == "US" and K.form_region(["Do you live in the U.S.?"]) == "US", "a form that asks about working in the US is a US form")
ck(K.form_region(["Are you authorized to work in Germany?", "Will you join us in the used car team?", "Eligible to work in the UK?"]) == "", "others are not")
ck(K.note_region(["Are you authorized to work in the United States?"]) == "US" and os.environ["JHW_JOB_REGION"] == "US", "...and the rest of the run knows it")
os.environ["JHW_JOB_REGION"] = "IL"
ck(K.note_region(["Are you authorized to work in the United States?"]) == "IL", "what the job card says is not overwritten")
os.environ.pop("JHW_JOB_REGION")

print("[3] gender, race, veteran, disability")
import formschema as FS  # noqa: E402
OPT = {"Gender": ["Male", "Female", "Decline to self-identify"], "Race": ["Hispanic or Latino", "White (Not Hispanic or Latino)", "Decline to self-identify"],
       "Veteran status": ["I identify as one or more of the classifications of protected veteran listed above", "I am not a protected veteran", "I decline to self-identify"],
       "Disability status": ["Yes, I have a disability, or have had one in the past", "No, I do not have a disability and have not had one in the past", "I do not want to answer"]}
HIS = {"Gender": "Male", "Race": "White", "Veteran status": "I am not a protected veteran", "Disability status": "No, I do not have a disability"}


class P:
    def __init__(self, broken):
        self.broken, self.got = broken, {}

    async def select_option(self, sel, label="", timeout=0):
        if self.broken:
            raise RuntimeError("did not work\nCall log")
        self.got[sel] = label

    async def evaluate(self, js, arg):
        if js == FS.SELECTED_JS:
            return self.got.get(arg, "")
        self.got[arg["sel"]] = arg["text"]
        return arg["text"]


for broken in (False, True):
    p, log = P(broken), []
    fields = [FS.field("eeo[%s]" % k, k, "select", False, v, "x", selector="#" + k[:4]) for k, v in OPT.items()]
    n = asyncio.run(FS.fill_direct(p, fields, {FS.norm(k): (v, "candidate.md") for k, v in HIS.items()}, log=log.append))
    ck(n == 4 and p.got["#Race"].startswith("White") and p.got["#Disa"].startswith("No,"), "all four are set from his own words%s" % (", also when the first way fails" if broken else ""), (n, p.got))
    ck(not any("White" in x or "= 'Male'" in x for x in log), "his declarations are not in the log")
ck(any("did not work" in x for x in log), "the reason of a failure is written down, not only 'Error'", log)

print("[4] a question that is answered stays answered")
ld = rd("agent", "flows", "llm_driver.py")
run = ld[ld.index('elif a == "click":'):]
ck(run.index('get("chosen")') < run.index("page.evaluate(CHECK_JS"), "a model cannot tick another option of an answered question")
ck("g.some(x=>x.checked)" in ld and "chosen:el.type==='radio'" in ld, "a group of options is one field, not one per option")
import llm_driver as LD  # noqa: E402
sub = ld[ld.index("async def _submit(page, r: dict)"):]
ck(sub.index("await tick_consents(page)") < sub.index("SUBMIT_JS"), "the consent box is ticked before Submit")


class C:
    n = 0

    async def evaluate(self, js):
        C.n += 1
        return ["Privacy Policy"]


real = K.load
K.load = lambda *a_: ({"agree_to_terms": "Yes, I agree."}, [])
ck(asyncio.run(LD.tick_consents(C())) == 1, "his file agrees: the required box is ticked")
K.load = lambda *a_: ({}, [])
ck(asyncio.run(LD.tick_consents(C())) == 0 and C.n == 1, "nothing written = nothing agreed")
K.load = real
typed = []


class T:
    async def click(self, *a_, **k):
        pass

    async def fill(self, *a_, **k):
        pass

    async def type(self, css, text, delay=0):
        typed.append(text)

    async def wait_for_timeout(self, ms):
        pass

    async def evaluate(self, js, arg=None):
        return {"picked": None, "options": []}


LD._defaults = lambda *a_: {"city": "Friedberg", "country": "Germany"}
asyncio.run(LD._typeahead(T(), "#a", "Teststrasse 16, 12345 Friedberg", "Address"))
ck(typed[0] == "Friedberg", "a list of towns is searched by the town, not by the first letters of the street", typed)

print("[5] the finished, unsent documents")
from app import rebuild as RB, tracker as TR, electronic as EL, documents as DO  # noqa: E402
ME = "owner@example.org"
seen = []


def fake_write(resume, cover, outdir, photo="", company="", title="", seq=1):
    files = {}
    for k in ("resume", "cover_letter"):
        for e in (".docx", ".pdf"):
            files[k + e] = os.path.join(outdir, k + e)
            open(files[k + e], "w", encoding="utf-8").write(json.dumps(resume if k == "resume" else cover))
    seen.append(outdir)
    return {"files": files, "errors": {}}


for jid, sent in (("j-open", 0), ("j-sent", int(time.time()))):
    d = EL.job_dir(ME, jid)
    os.makedirs(d, exist_ok=True)
    json.dump({"resume": {"site": GONE}, "cover": {"x": "see " + GONE}}, open(os.path.join(d, "tailored.json"), "w"))
    json.dump({"files": ["resume_acme_pm.docx", "resume_acme_pm.pdf", "cover_letter_acme_pm.docx", "cover_letter_acme_pm.pdf"]}, open(os.path.join(d, "job.json"), "w"))
    open(os.path.join(d, "resume_acme_pm.pdf"), "w").write(GONE)
TR.rows = lambda **k: [{"job_id": "j-open", "sent_ts": 0, "stage": "tailored"}, {"job_id": "j-sent", "sent_ts": 5, "stage": "tailored"}]
real_write, DO.write_all = DO.write_all, fake_write
ck(RB.refresh_names(ME) == 1 and NOW in open(os.path.join(EL.job_dir(ME, "j-open"), "resume_acme_pm.pdf")).read(), "an unsent card is printed again under the same file name")
ck(open(os.path.join(EL.job_dir(ME, "j-sent"), "resume_acme_pm.pdf")).read() == GONE, "what was sent stays as it was sent")
ck(RB.refresh_names(ME) == 0 and len(seen) == 1, "once, not every half hour")
DO.write_all = real_write
src = rd("backend", "app", "documents.py")
w = src[src.index("def write_all"):]
ck(w.index("names.current(resume)") < w.index("jobs = ["), "every new document passes the same check")

print("[6] from the job to its card")
ck('"/pipeline?job="' in rd("frontend", "src", "pages", "Scout.jsx") and '.get("job")' in rd("frontend", "src", "pages", "Pipeline.jsx"), "the button names the card and the board opens it")

print("[6b] a US form gets the other half of the truth")


class Notes:
    def __init__(self, heads=(), box="Cover Letter"):
        self.heads, self.box, self.wrote = list(heads), box, ""

    async def evaluate(self, js, a=None):
        if js == K.NOTE_JS:
            self.wrote = a if self.box else ""
            return self.box
        return self.heads


real, NOTE = K.load, "I own a US company and work B2B from Germany."
K.load = lambda *a_: ({"us_cover_letter_note": NOTE}, [])
os.environ.pop("JHW_JOB_REGION", None)
p = Notes(["Are you authorized to work in Germany?"])
asyncio.run(K.note_region_of(p))
ck(asyncio.run(K.fill_us_note(p)) == "" and p.wrote == "", "not on a European form")
p = Notes(["Full Name", "Are you legally authorized to work in the United States?*"])
asyncio.run(K.note_region_of(p))
ck(os.environ.get("JHW_JOB_REGION") == "US" and asyncio.run(K.fill_us_note(p)) == "Cover Letter" and p.wrote == NOTE, "his own paragraph goes into the open box of a US form")
ck(K.answer("Are you legally authorized to work in the United States?", ["Yes", "No"], facts=dict(K.FACTS), employers=[], region="US")[0] == "No", "the permit question itself is answered as his file says")
os.environ.pop("JHW_JOB_REGION", None)
K.load = real

print("[6c] a question without a title")
VET = ["I IDENTIFY AS ONE OR MORE OF THE CLASSIFICATIONS OF PROTECTED VETERAN LISTED ABOVE", "I AM NOT A PROTECTED VETERAN", "I CHOOSE NOT TO SELF-IDENTIFY MY PROTECTED VETERAN STATUS"]
ck(K.asked_by_options(VET) == "Veteran status" and K.asked_by_options(["Male", "Female", "I don't wish to answer"]) == "Gender" and K.asked_by_options(["Yes", "No"]) == "", "its own answers say what is asked; Yes / No says nothing")


class Radios:
    def __init__(self):
        self.set = []

    async def evaluate(self, js, a=None):
        if js == K.RADIO_JS:
            return [{"g": 0, "question": "", "options": VET}, {"g": 1, "question": "", "options": ["Yes", "No"]}]
        self.set.append(a)
        return True


K.load = lambda *a_: (K.FACTS, [])
p = Radios()
ck(asyncio.run(K.fill_radios(p, log=lambda t: None)) == 1 and p.set == ["0:1"], "'I am not a protected veteran' is chosen, the unknown group is left alone", p.set)
K.load = real
sub = ld[ld.index("async def _submit(page, r: dict)"):]
ck(sub.index("KN.fill_radios(") < sub.index("if not AUTOSUBMIT"), "optional ones too: once more right before Submit")

print("[7] letter and CV as one file")
import io  # noqa: E402
from pypdf import PdfReader, PdfWriter  # noqa: E402
import onefile as ONE  # noqa: E402


def pdf(width, pages=1):
    w_, b = PdfWriter(), io.BytesIO()
    for _ in range(pages):
        w_.add_blank_page(width=width, height=300)
    w_.write(b)
    return b.getvalue()


d = EL.job_dir(ME, "j-one")
os.makedirs(d, exist_ok=True)
open(os.path.join(d, "resume_acme_pm.pdf"), "wb").write(pdf(200, 2))
try:
    EL.one_file(ME, "j-one")
    ck(False, "a missing letter is said")
except ValueError as e:
    ck("cover_letter" in str(e), "a missing letter is said")
open(os.path.join(d, "cover_letter_acme_pm.pdf"), "wb").write(pdf(100))
ck([int(p.mediabox.width) for p in PdfReader(io.BytesIO(EL.one_file(ME, "j-one"))).pages] == [100, 200, 200], "the letter first, then the whole CV")
from app import main as MA  # noqa: E402
MA._ap_scoped = lambda who, item: {"job_id": "j-one", "owner": ME}
got = MA.autopilot_artifact("i", "application.pdf", _w="main")
ck(got.media_type == "application/pdf" and got.body[:5] == b"%PDF-", "the worker's own route delivers it")
import autopilot_worker as w  # noqa: E402
w.OUT = os.path.join(TMP, "out")
answers = {"resume_a.pdf": b"%PDF-r", "cover_a.pdf": b"%PDF-c", "application.pdf": b"%PDF-both"}


def call(path, body=None, raw=False, opener=None, timeout=0):
    got = answers[path.rsplit("/", 1)[1]]
    if got is None:
        raise OSError("404")
    return got


w.call = call
IT = {"id": "i", "url": "https://jobs.example.org/1"}
R_, C_ = os.path.join(w.OUT, "resume.pdf"), os.path.join(w.OUT, "cover_letter.pdf")
ck(w.place_documents(IT, ["resume_a.pdf", "cover_a.pdf"]) and ONE.joined(R_, C_).endswith("application.pdf"), "the worker stores it beside the two files")


class Boxes:
    def __init__(self, letter):
        self.letter = letter

    async def evaluate(self, js):
        if self.letter is None:
            raise RuntimeError("gone")
        return self.letter


ck(asyncio.run(ONE.choose(Boxes(False), R_, C_))[0].endswith("application.pdf"), "one box: the joined file")
ck(asyncio.run(ONE.choose(Boxes(True), R_, C_)) == (R_, C_) and asyncio.run(ONE.choose(Boxes(None), R_, C_)) == (R_, C_), "a letter box, or a page that cannot be read: two files as before")
open(R_, "wb").write(b"%PDF-another job")
ck(asyncio.run(ONE.choose(Boxes(False), R_, C_)) == (R_, C_), "a joined file of another job is never sent")
answers["application.pdf"] = None
ck(w.place_documents(IT, ["resume_a.pdf", "cover_a.pdf"]) and not os.path.exists(os.path.join(w.OUT, "application.pdf")), "no joined file: the CV goes in alone and nothing old is left")
for f in ("ashby.py", "greenhouse.py", "llm_driver.py"):
    ck("ONE.choose(page" in rd("agent", "flows", f), "%s asks before it uploads" % f)

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
