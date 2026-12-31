"""NEVER ASK HIM WHAT HE ALREADY WROTE, AND LOOK AT THE PAGE ONCE (2026-12-23).

23 Dec, his phone: "how did you find out about this job", "Have you worked at SailPoint before?". Both answers were
in candidate.md. Asserted here is the BEHAVIOUR at every door (class 9), with his real asks as fixtures:
  1  the router, the option ladder, the Workday ladder and the after-run follow-up answer them with no model;
  2  ask.ask_human - the one door to his phone - answers instead of ringing; a stuck run still reaches him, and so
     does a question whose answer the page keeps refusing;
  3  the start date is computed, never the stale line in the file ("2026-08-20" was typed on 23 Dec);
  4  the vision reader never pays twice for the same picture;
  5  the driver calls the radio reader before the ladder and the form agent before Jev and the text model;
  6  the model roles name only models a serverless key can call.
Offline: no browser, no model, no network. The pure contracts live in known.py and formagent.py themselves.
"""
import ast
import asyncio
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_known_")
os.environ.update(JHW_ASK_CHANNEL="bridge", JHW_ASK_DIR=os.path.join(TMP, "asks"), JHW_OUT=TMP, JHW_OUT_DIR=TMP,
                  JHW_MEMORY=os.path.join(TMP, "memory.sqlite"), JHW_INTENTS_DB=os.path.join(TMP, "i.sqlite"),
                  JHW_LEARNED=os.path.join(TMP, "none.json"), JHW_PROFILE=os.path.join(TMP, "candidate.md"), JHW_ASK_BEAT="0")
for k in ("JHW_JOB_REGION", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "JHW_KNOWN"):
    os.environ.pop(k, None)
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "agent"), os.path.join(ROOT, "backend")]
MD = """## contact
- phone: "+49000"
- city: Friedberg
## work_experience
- work_1:
    title: "Manager"
    company: Amazon Web Services (AWS)
## logistics
- notice_period: "1 month"
## screening_defaults
- how_did_you_hear: "LinkedIn"   # always
- worked_for_company_before: "No"
- requires_visa_sponsorship: "No"
- available_start_date: "2026-08-20"
- citizenship: Latvian (EU) and Israeli
"""
with open(os.environ["JHW_PROFILE"], "w", encoding="utf-8", newline="\n") as fh:
    fh.write(MD)

import known as K  # noqa: E402
import workday_wd as WD  # noqa: E402
K._md_path = lambda: os.environ["JHW_PROFILE"]
import ask  # noqa: E402
import choose as CH  # noqa: E402
import intents as INT  # noqa: E402
import snapshot as SN  # noqa: E402
import answer_ladder as AL  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:200]) if d != "" else ""))
    if not c:
        FAILS.append(m)


D = WD.candidate_answers(os.environ["JHW_PROFILE"])
SAIL = {"label": "Have you worked at SailPoint before?", "type": "radio", "options": ["Yes", "No"]}
HOW = {"label": "How did you find out about this job? *", "type": "select", "options": ["Select One", "Job Board", "LinkedIn"]}
quiet = lambda *a, **k: None  # noqa: E731

print("[1] every ladder answers his two questions with no model and no message")
jev = []
got = INT.route([SAIL, HOW, {"label": "Earliest available start date", "type": "text", "options": []}], D,
                lambda s, q: jev.append(q) or {}, learned=[], log=quiet, domain="x.example")
ck(got.get(SAIL["label"], ("",))[0] == "No" and got.get(HOW["label"], ("",))[0] == "LinkedIn" and not jev,
   "the router: tier 0, Jev is not even called", got)
import standing as ST  # noqa: E402
ck(got.get("Earliest available start date", ("",))[0] == ST.start_date().isoformat(), "the start date is computed")
ck(INT.value_for("available_start_date", D, []) == ST.start_date().isoformat() != D["available_start_date"],
   "...also when Jev routes to the stored key: the stale 2026-08-20 is never typed", INT.value_for("available_start_date", D, []))


async def never(*a, **k):
    raise AssertionError("he was asked")
r = asyncio.run(CH.decide(SAIL["label"], SAIL["options"], defaults=D, asker=never, log=quiet))
ck(r["value"] == "No" and not r["asked"], "choose.decide (generic, Greenhouse)", r)
r = asyncio.run(AL.resolve(HOW["label"], HOW["options"], ask_human=never, log=quiet))
ck(r["answer"] == "LinkedIn", "answer_ladder.resolve (Workday)", r)
ck(WD.answer_for("Have you ever worked at SailPoint?", D) == "No" and WD.cascade_for("How did you find out about us?"), "Workday's own table and its picker")
p = SN.plan({"missing": [SAIL, HOW, {"label": "Describe your biggest failure", "type": "text"}]},
            lambda f: INT.route(f, D, lambda s, q: {}, learned=[], log=quiet))
ck(p["ask"] == ["Describe your biggest failure"], "the follow-up after a run asks only what is unknown", p)

print("[2] the one door to his phone")


def rings(q, **k):
    """-> (reply, did a question reach the bot's folder)"""
    d = os.environ["JHW_ASK_DIR"]
    before = set(os.listdir(d)) if os.path.isdir(d) else set()
    v = asyncio.run(ask.ask_human(q, timeout=1, **k))
    return v, bool(os.path.isdir(d) and set(os.listdir(d)) - before)


ck(rings("Have you worked at SailPoint before?") == ("No", False), "the model's own ask: answered, no message")
ck(rings("I need one answer to finish this application. (none of my own sources covers it)\n\nQ: How did you find out about this job?"
         "\n\n1. Referral\n2. LinkedIn\nReply with the number, or type the answer.") == ("LinkedIn", False), "the option ladder's message")
ck(rings("Application question needs your answer:\nHave you ever worked at Amazon?\nOptions: ['Yes', 'No']") == ("Yes", False),
   "an employer that IS in his work history is Yes")
ck(rings("I'm stuck on the x form.\nAction 'fill' on 'Phone' has been refused 5 times.\nWhat should I do?")[1], "a stuck run still reaches him")
ck(rings("Workday (x) emailed a verification code to me. What is the code?")[1], "a verification code still reaches him")
rings("Have you worked at SailPoint before?")
ck(rings("Have you worked at SailPoint before?")[1], "an answer the page keeps refusing reaches him on the third time")

print("[3] the same picture is never paid for twice")
import vision as V  # noqa: E402
calls = []


async def model(png, log, system=None):
    calls.append(png)
    return {"controls": [{"text": "Apply With Indeed"}]}
V._ask_model = model
V._SEEN.clear()
for _ in range(28):
    asyncio.run(V._ask(b"same", quiet))
asyncio.run(V._ask(b"other", quiet))
ck(len(calls) == 2, "28 looks at one unchanged page = 1 call", len(calls))

print("[4] the driver uses them, in this order")
src = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
run = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.AsyncFunctionDef) and n.name == "run")
line = {}
for n in ast.walk(run):
    if isinstance(n, ast.Call):
        name = ast.unparse(n.func)
        line.setdefault(name, []).append(n.lineno)
for k in line:
    line[k].sort()
ck(line.get("KN.fill_radios") and line["KN.fill_radios"][0] < line["_ladder_fill"][0], "radio groups before the ladder")
ck(line.get("FA.next_action") and line["FA.next_action"][0] < line["FA.plan"][0] < line["_jev_next"][0] < line["_llm"][0],
   "a queued plan, then a new plan, then Jev, then the text model")
ck(len(line["FA.plan"]) == 2 and line["FA.plan"][1] < max(line["ask.ask_human"]), "a stuck form is looked at once more before he is asked")

print("[5] roles name only models a serverless key can call")
from app import llm as L  # noqa: E402
ck(L.DEFAULT_MODELS["form"] == L.DEFAULT_MODELS["vision"] == "nemotron-3.5-super-vl", "form and vision = Nemotron 3.5 Super VL")
used = set(L.DEFAULT_MODELS.values()) | {m for v in L.FALLBACK_LADDER.values() for m in v}
# DigitalOcean's model page, read 22 Dec 2026: dedicated inference only, or not listed at all
ck(not used & {"nemotron-nano-12b-v2-vl", "nemotron-3-nano-omni", "nemotron-3-nano-30b", "nemotron-3-ultra-550b", "qwen3-vl-30b"},
   "no dedicated-only or unlisted model in a role or a ladder", sorted(used))
ck(set(L.FALLBACK_LADDER["vision"]) <= set(L.DEFAULT_MODELS.values()), "a vision fallback the proxy lets through")
import formagent as FA  # noqa: E402
ck(FA.MODEL == "jhw-form", "the agent asks for the ROLE, never a model id")

# THE DIAGRAM MAY NOT DRIFT (it showed deepseek 1017 and a nemotron nano model weeks after the code had left them)
svg = open(os.path.join(ROOT, "docs", "autopilot_architecture.svg"), encoding="utf-8").read()
ck(all(m in svg for m in set(L.DEFAULT_MODELS.values())) and "flash-1017" not in svg and "nemotron-nano" not in svg,
   "docs/autopilot_architecture.svg names the models llm.py uses (else: python docs/build_architecture_svg.py)")

print("[5b] UNATTENDED: page trouble never reaches his phone, a question is answered from his documents (23 Dec, 526 messages)")
import answerbook as AB  # noqa: E402
import deepdom  # noqa: E402
os.environ["JHW_AUTOPILOT"] = "1"
real_sleep, asyncio.sleep = asyncio.sleep, (lambda s, _r=asyncio.sleep: _r(min(s, 1)))
ck(rings("I'm stuck on the application form.\nAction 'click' on 'Apply With Indeed' has been refused 5 times.\nWhat should I do?") == ("", False)
   and ask.waited()["door"] == "nav", "'Apply With Indeed' (95 messages): not sent")
ck(rings("A modal dialog is blocking the page. Could you please close it manually?")[1] is False, "a pop-up: not sent")
ck(rings("cannot get past the kainos.wd3.myworkdayjobs.com Workday sign-in gate by myself")[1] is False, "a sign-in gate: not sent")
v, rang = rings("The Submit button is blocked by an hCaptcha widget. Please complete it.")
ck(not rang and "human check" in v, "a captcha: held and re-read, the worker's one TICK NEEDED line is the message")
book = []


async def writer(q, o=None, **k):
    book.append(q)
    return "" if "nickname" in q else "Yes, at Enecuum."
real_write, AB.write = AB.write, writer
ck(rings("Do you have blockchain/Web3 experience?") == ("Yes, at Enecuum.", False), "an open question: his documents answer")
ck(rings("One answer is needed (none of my own sources covers it).\n\nQ: Please provide your Telegram nickname\n\nReply")[1] and book[-1] == "Please provide your Telegram nickname",
   "only a fact nobody has written down rings, and the writer saw the bare question")
ck(rings("Workday (x) emailed a verification code to me. What is the code?")[1], "a code rings")
AB.write, asyncio.sleep = real_write, real_sleep
os.environ.pop("JHW_AUTOPILOT")
wsrc = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
ck("_book)(facts.get(\"missing\")" in wsrc and "got = _book([" in wsrc and "JHW_JOB_LOCATION=" in wsrc, "the after-run questions go through the answer book, and the engine knows the job's place")

print("[5c] web components: every reader looks inside (measured on a live SmartRecruiters form: 1 control before, 18 after)")
import formagent as _F  # noqa: E402
for name, js in (("known radio groups", K.RADIO_JS), ("the form agent's boxes", _F.BOX_JS), ("the saved form", SN.MISSING_JS)):
    ck("const $$ =" in js and "document.querySelectorAll(" not in js.replace(deepdom.DEEP_JS, ""), name)

print("[6] the driver's own loop, RUN on a small form (the page is simulated, every call is counted)")
import types  # noqa: E402
if "playwright" not in sys.modules:
    try:
        import playwright.async_api  # noqa: F401
    except ImportError:
        _pw, _pwa = types.ModuleType("playwright"), types.ModuleType("playwright.async_api")
        _pwa.async_playwright = None
        for _n in ("TimeoutError", "Error"):
            setattr(_pwa, _n, type(_n, (Exception,), {}))
        _pw.async_api = _pwa
        sys.modules["playwright"], sys.modules["playwright.async_api"] = _pw, _pwa
import llm_driver as LD  # noqa: E402
for name in ("ENUM_JS", "SUBMIT_JS", "AFTER_SUBMIT_JS", "CHECK_JS", "FILL_JS", "SELECT_JS", "PICK_JS", "PRESENT_CAPTCHA_JS"):
    ck("document.querySelectorAll(" not in getattr(LD, name).replace(deepdom.DEEP_JS, "") and "const $$ =" in getattr(LD, name), "llm_driver." + name + " sees inside web components")
LD._DEF_CACHE.clear()
LD._DEF_CACHE.update({"state_region": "Hessen", "country": "Germany"})
ck(LD._place_words() == ["hesse", "hessen", "germany"], "Friedberg, Hesse - not Bavaria, not Styria", LD._place_words())
LD._DEF_CACHE.clear()


class Page:
    """Two radio groups and two open fields; `state` is what the form holds."""
    url = "https://careers.example.com/apply"

    def __init__(self):
        self.radios = [{"q": SAIL["label"], "o": ["Yes", "No"], "v": ""},
                       {"q": "How did you find out about this job?", "o": ["Referral", "LinkedIn"], "v": ""}]
        self.why, self.team = "", ""

    def els(self):
        return [{"i": 0, "tag": "input", "type": "text", "role": "", "label": "Which project are you proud of?", "text": "", "val": self.why,
                 "placeholder": "", "css": "#why"},
                {"i": 1, "tag": "select", "type": "", "role": "", "label": "Largest team led", "text": "", "val": self.team, "placeholder": "",
                 "css": "#team", "opts": ["1-5", "6-20", "More than 20"]}] + [
               {"i": n, "tag": "button", "type": "button", "role": "", "label": "", "text": "Info %d" % n, "val": "", "placeholder": "", "css": ""}
               for n in range(2, 9)]

    async def evaluate(self, js, arg=None):
        if js == LD.ENUM_JS:
            miss = [{"i": e["i"], "label": e["label"], "type": e["type"] or "SELECT"} for e in self.els()[:2] if not e["val"]]
            miss += [{"i": None, "label": g["q"], "type": "radio"} for g in self.radios if not g["v"]]
            return {"url": self.url, "title": "Apply", "els": self.els(), "missing": miss, "errors": [], "review": False}
        if js == K.RADIO_JS:
            return [{"g": n, "question": g["q"], "options": g["o"]} for n, g in enumerate(self.radios) if not g["v"]]
        if js == K.RADIO_SET_JS:
            g, i = (int(x) for x in arg.split(":"))
            self.radios[g]["v"] = self.radios[g]["o"][i]
            return True
        if js == FA.BOX_JS:
            return {"vw": 800, "vh": 600, "boxes": [{"i": i, "q": "", "x": 5, "y": 40 * i, "w": 90, "h": 20} for i in (0, 1)]}
        if js == LD.SELECT_JS:
            self.team = arg["want"]
            return {"ok": True, "verified": True, "picked": arg["want"], "options": []}
        return None

    async def fill(self, sel, v, **k):
        self.why = v

    async def screenshot(self, **k):
        return b"png"

    async def wait_for_timeout(self, ms):
        return None

    async def bring_to_front(self):
        return None

    async def goto(self, *a, **k):
        return None

    def set_default_timeout(self, ms):
        return None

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

    async def close(self):
        return None


pg, count = Page(), {"form": 0, "jev": 0, "text": 0, "phone": 0}


async def form_model(png, text):
    count["form"] += 1
    return '{"a":[[1,"f","The move of 400 applications to AWS."],[2,"s","More than 20"]]}'


async def text_model(messages):
    count["text"] += 1
    return '{"action":"done","why":"all filled"}'


async def phone(q, *a, **k):
    count["phone"] += 1
    return ""


async def connect(pw):
    return pw, None, pg


async def submit(page, r):
    r["submitted"] = True
    return True


async def no_jev(*a, **k):
    count["jev"] += 1


async def zero(*a, **k):
    return 0


async def nothing(*a, **k):
    return None
import som  # noqa: E402
som.draw = lambda shot, boxes, w, h: (shot, [])
LD.async_playwright, LD._connect, LD._llm, LD._submit, LD._jev_next = PW, connect, text_model, submit, no_jev
LD._intent_prefill = LD._playjev_fill = zero
LD._schema_prefill = nothing
LD._defaults = lambda: D
ask.ask_human = phone             # the driver's default asker: every ring is counted, none may happen
LD.ES = None                     # the essay writer would answer the open question over the network
FA._call = form_model
real_decide = CH.decide


async def decide_no_net(q, o, **k):
    k.update(asker=None)
    CH.PANEL = []
    return await real_decide(q, o, **k)
CH.decide = decide_no_net
res = asyncio.run(LD.run("FACTS: moved 400 applications to AWS; led teams of 40", url=pg.url, asker=None, max_steps=12, data={}))
ck([g["v"] for g in pg.radios] == ["No", "LinkedIn"], "both radio groups answered from his file", pg.radios)
ck(pg.why.startswith("The move of 400") and pg.team == "More than 20", "the form agent's plan was executed by the driver", (pg.why, pg.team))
ck(count["phone"] == 0, "his phone did not ring", count)
ck(LD._phone_may_ring({}, "Salary expectation") and not LD._phone_may_ring({}, "Which project?") and
   LD._phone_may_ring({"_passes": {"Which project?": 3}}, "Which project?"),
   "a salary rings at once; an ordinary question only after three model passes")
ck(count["form"] == 1 and count["jev"] <= 1 and count["text"] == 1 and res["ok"], "ONE picture for the page, one text call to finish", (count, res["note"]))

print("\n[the picture gets an answer] 31 Dec 2026: 171 pictures came back as None, the model had used its room up with thinking")
import httpx  # noqa: E402
import importlib  # noqa: E402
for m_ in ("vision", "formagent"):                          # the tests above put stubs into them: the real ones again
    sys.modules.pop(m_, None)
VIS, FAG = importlib.import_module("vision"), importlib.import_module("formagent")
GOOD_, real_client = '{"controls":[{"text":"Apply","kind":"button"}],"dialog":""}', httpx.AsyncClient


def server(*answers):
    seen, left = [], list(answers)

    def h(req):
        import json as J
        seen.append(J.loads(req.content))
        a = left.pop(0)
        return httpx.Response(a, text="reasoning_effort is not supported") if isinstance(a, int) else httpx.Response(200, json={"choices": [{"message": {"content": a}}]})
    httpx.AsyncClient = lambda **k: real_client(transport=httpx.MockTransport(h))
    return seen


try:
    for name, answers, n in (("a normal answer", (GOOD_,), 1), ("an empty answer", (None, GOOD_), 2), ("a server that does not know the setting", (400, GOOD_), 2)):
        s_ = server(*answers)
        VIS._SEEN.clear()
        got_ = asyncio.run(VIS._ask_model(b"png", lambda *a: None))
        ck(got_["controls"][0]["text"] == "Apply" and len(s_) == n and s_[0].get("reasoning_effort") == "none" and (n == 1 or ("reasoning_effort" not in s_[1] and s_[1]["max_tokens"] >= 3000)), "%s: %d call(s), first without thinking" % (name, n), s_)
    s_ = server(None, None)
    try:
        asyncio.run(VIS._ask_model(b"png", lambda *a: None))
        ck(False, "empty twice is a reason, not a loop")
    except ValueError as e:
        ck(len(s_) == 2 and "no JSON" in str(e), "empty twice: said, and no third call", len(s_))
    s_ = server(None, '{"a":[]}')
    ck(asyncio.run(FAG._call(b"png", "x")) == '{"a":[]}' and len(s_) == 2 and s_[0].get("reasoning_effort") == "none", "the form agent uses the same door", s_)
finally:
    httpx.AsyncClient = real_client

print("\n%s" % ("FAILED: %s" % FAILS if FAILS else "ALL OK"))
sys.exit(1 if FAILS else 0)
