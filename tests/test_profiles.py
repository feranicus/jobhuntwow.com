"""EVERY ANSWER, PER USER, ON THE DROPLET - AND USED (2026-12-14, his order, said many times).

Proven by behaviour: onboarding answers -> profiles.sqlite -> a candidate.md the ENGINE'S OWN parsers read;
a Telegram answer on the twin -> memory.sqlite -> learnsync.push -> the owner's profile on jobhw.org -> a NEW
slot's kit -> the engine; the site-chat answer is learned; a new user cannot start before onboarding; the
model never sees salary/self-declarations (they come from the user's own stored answer, no model call)."""
import asyncio
import io
import json
import os
import sqlite3
import sys
import tempfile
import time
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.join(ROOT, "agent"))
sys.path.insert(0, os.path.join(ROOT, "agent", "flows"))
sys.path.insert(0, ROOT)
_TMP = tempfile.mkdtemp()
HIS = "owner@example.org"
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "autopilot.sqlite"),
                   "PROFILES_DB": os.path.join(_TMP, "profiles.sqlite"),
                   "JHW_TRACKER_DB": os.path.join(_TMP, "tracker.sqlite"), "ALERTS_ENABLED": "0",
                   "SESSION_SECRET": "test-secret-not-used-in-prod", "AUTOPILOT_TOKEN": "m" * 40,
                   "AGENT_PROXY_TOKEN": "p" * 40, "AUTOPILOT_USERS": HIS, "AUTOPILOT_POOL": "1",
                   "AUTOPILOT_SLOTS": "2", "JHW_INTENTS": "0", "JHW_JEVSTEP": "0", "JHW_EGRESS_LOOKUP": "0",
                   "JHW_OUT": os.path.join(_TMP, "out"), "JHW_MEMORY": os.path.join(_TMP, "out", "memory.sqlite"),
                   "JHW_RULES_FILE": os.path.join(_TMP, "out", "rules.json")})
os.makedirs(os.path.join(_TMP, "out"), exist_ok=True)
FAILS = []


def ck(cond, label, detail=""):
    print("  %s  %s%s" % ("ok  " if cond else "FAIL", label, ("   " + str(detail)[:220]) if detail != "" else ""), flush=True)
    if not cond:
        FAILS.append(label)


from app import autopilot as ap, pool, profiles as P, electronic_chat as EC  # noqa: E402
from app.main import app  # noqa: E402
from app import auth, users  # noqa: E402
import learned as LN  # noqa: E402
import memory as MEM  # noqa: E402
import learnsync  # noqa: E402
import intents  # noqa: E402
import standing  # noqa: E402
import workday_wd as WD  # noqa: E402
try:   # his PC has no Playwright; the driver imports it at the top, the functions tested here never use it
    import playwright.async_api  # noqa: F401,E402
except ImportError:
    import types as _ty
    _pwm = _ty.ModuleType("playwright"); _pwa = _ty.ModuleType("playwright.async_api")
    _pwa.async_playwright = None; _pwa.TimeoutError = TimeoutError; _pwm.async_api = _pwa
    sys.modules.setdefault("playwright", _pwm); sys.modules.setdefault("playwright.async_api", _pwa)
import llm_driver as LD  # noqa: E402
import formschema as FS  # noqa: E402


def call(method, path, body=None, cookie=None, token=None):
    hdrs = [(b"host", b"jobhw.org"), (b"content-type", b"application/json")]
    if cookie:
        hdrs.append((b"cookie", cookie.encode()))
    if token:
        hdrs.append((b"authorization", ("Bearer " + token).encode()))
    raw = json.dumps(body).encode() if body is not None else b""
    path, _, qs = path.partition("?")
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https",
             "path": path, "raw_path": path.encode(), "query_string": qs.encode(), "headers": hdrs,
             "client": ("203.0.113.9", 1), "server": ("jobhw.org", 443)}
    out = {"status": None, "body": b""}
    sent = [False]

    async def receive():
        if sent[0]:
            await asyncio.sleep(3600)
        sent[0] = True
        return {"type": "http.request", "body": raw, "more_body": False}

    async def send(m):
        if m["type"] == "http.response.start":
            out["status"] = m["status"]
        elif m["type"] == "http.response.body":
            out["body"] += m.get("body", b"")
    asyncio.new_event_loop().run_until_complete(app(scope, receive, send))
    return out


def J(r):
    try:
        return json.loads(r["body"] or b"{}")
    except ValueError:
        return {}


def session(email):
    try:
        users.create_user(email, "Correct-Horse-9!")
    except Exception:
        pass
    return "%s=%s" % (auth.SESSION_COOKIE, auth.make_session(email))


A, B = "alice@example.org", "bob@example.org"
M = "m" * 40
T1 = pool.slot_token("slot1")
CA, CB, CH = session(A), session(B), session(HIS)

print("\n[1] one definition of 'the same question' and of 'a secret' - server and twin agree")
samples = ["Are you legally authorised to work in Germany?", "Are you legally authorized to work in Germany?",
           "Verfügbar ab* (erforderlich)", "Workday (accenture.wd103.myworkdayjobs.com) asks: notice period?",
           "What is your expected yearly salary for the role?", "Sprechen Sie sehr gutes Deutsch?* (erforderlich)",
           "How did you hear about us?", "Email me at x@y.com", "Phone (mobile) 123", "Gender", "Race / ethnicity",
           "Do you require visa sponsorship?", "Berufserfahrung in Jahren* (erforderlich)", "LinkedIn https://x.io/a",
           "Wohnst du bereits in Deutschland oder Spanien?", "Veteran status", "Disability status", "Notice period?",
           "Willing to relocate to Spain?", "Years of PM experience (Agile/Scrum)"]
ck(all(P._norm(q) == LN._norm(q) for q in samples), "profiles._norm == the agent's learned._norm on 20 real questions",
   [q for q in samples if P._norm(q) != LN._norm(q)])
pairs = [("Your ATS password", "x"), ("Reply with the 6-digit code", "123456"), ("anything", "@Q4sD9igY!mzW5u1x"),
         ("How did you hear?", "LinkedIn"), ("Salary?", "130000")]
ck(all(P.is_secret(q, a) == LN.is_secret(q, a) for q, a in pairs), "profiles.is_secret == learned.is_secret")

print("\n[2] the store: one row per question, newest answer wins, secrets never kept")
ck(P.learn(A, "How did you hear about us?", "LinkedIn", source="web")[0], "an answer is stored")
P.learn(A, "How did you hear about us?", "LinkedIn", source="web")
P.learn(A, "How did you hear about us?", "Company website", source="telegram")
rows = [a for a in P.state(A)["answers"] if a["question"] == "How did you hear about us?"]
ck(len(rows) == 1 and rows[0]["answer"] == "Company website", "the same question twice is ONE row, the newer answer wins", rows)
refused = [(q, P.learn(A, q, a)) for q, a in (("Your Workday password", "hunter2-Strong!"), ("Passport no.", "X1234567"),
                                               ("IBAN for expenses", "DE89 3704 0044 0532 0130 00"),
                                               ("Payment", "4111 1111 1111 1111"))]
ck(all(not r[0] for _, r in refused), "a password, a passport number, an IBAN and a card number are NEVER stored",
   [(q, r[1]) for q, r in refused])
ck(not P.skip(A, "full_name") and P.skip(A, "website"), "only an optional question can be skipped")

print("\n[3] onboarding -> candidate.md -> the ENGINE'S OWN parsers read it")
bank = {"full_name": "Alice Example", "email": "alice.jobs@example.org", "phone_country_code": "49",
        "phone_national": "0151 234 5678", "country": "Germany", "city": "Berlin", "citizenship": "German",
        "authorized_countries": "EU", "requires_visa_sponsorship": "No", "willing_to_relocate": "No",
        "notice_period": "3 months", "salary_expectation": "7,500", "salary_currency": "EUR", "salary_period": "month",
        "languages_spoken": "English: Fluent, German: Native", "languages_not_spoken": "French",
        "years_experience": "12", "current_title": "Product Owner", "gender": "Female",
        "race_ethnicity": "Prefer not to say", "hispanic_latino": "No",
        "veteran_status": "I am not a protected veteran", "disability_status": "I do not wish to answer"}
for k, v in bank.items():
    ck(P.answer_bank(A, k, v)[0], "bank answer stored: %s" % k) if k in ("full_name", "gender") else P.answer_bank(A, k, v)
st = P.state(A)
ck(st["complete"] and st["answered"] >= len(bank) and st["total"] == len(P.bank(A)) and st["next"]
   and set(st["next"]) >= {"key", "question", "help", "type", "options", "required", "sensitive", "section"},
   "every required question answered -> complete; the next OPTIONAL one is offered in the contract's shape", st["next"])
md = P.render_candidate_md(A, A)
path = os.path.join(_TMP, "alice_candidate.md")
open(path, "w", encoding="utf-8").write(md)
facts = WD.candidate_answers(path)
ck(facts.get("full_name") == "Alice Example" and facts.get("phone_national") == "1512345678"
   and facts.get("phone") == "+491512345678" and facts.get("email") == "alice.jobs@example.org",
   "workday_wd.candidate_answers reads her contact facts", {k: facts.get(k) for k in ("full_name", "phone", "email")})
ck(WD.answer_for("What is your gender?", facts) == "Female" and WD.answer_for("Veteran status", facts) == "I am not a protected veteran"
   and WD.answer_for("Do you require visa sponsorship?", facts) == "No",
   "Workday's own question table answers HER self-declarations and sponsorship from the file")
ck(LD._salary_answer("What is your expected yearly salary?", facts) == "90000",
   "the engine's salary rung gives HER figure - per month x12 = 90000 a year (her own number, no model)",
   LD._salary_answer("What is your expected yearly salary?", facts))
ck(standing.languages(path).get("french") == "None" and standing.languages(path).get("german") == "Native",
   "standing.languages reads her languages, French = None (postings that need it are rejected)", standing.languages(path))
ck("french" in standing.not_spoken(standing.languages(path), {}), "...and the qualify veto sees French as not spoken")


async def _schema():
    used = []

    def det(label, f):
        v = LD._salary_answer(label, facts) or WD.answer_for(label, facts)
        return (v, "fact") if v else ("", "")

    async def llm(msgs):
        used.append(msgs)
        return "{}"
    fields = [FS.field("g", "What is your gender?", "select", True, ["Male", "Female", "Prefer not to say"]),
              FS.field("s", "What is your expected yearly salary for the role?", "text", True)]
    return await FS.answer_all(fields, det, llm=llm), used
got, used = asyncio.new_event_loop().run_until_complete(_schema())
ck(got.get(FS.norm("What is your gender?"), ("",))[0] == "Female"
   and got.get(FS.norm("What is your expected yearly salary for the role?"), ("",))[0] == "90000" and not used,
   "a schema form: her gender and her salary are filled from HER stored answers with NO model call", (got, len(used)))

import ast as _ast  # noqa: E402
# agent.py imports browser_use at the top, so RUN the shipping function itself, lifted out by AST
_agsrc = open(os.path.join(ROOT, "agent", "agent.py"), encoding="utf-8").read()
_fn = next(n for n in _ast.parse(_agsrc).body if isinstance(n, _ast.FunctionDef) and n.name == "_screening_block")
_aud = os.path.join(_TMP, "agent_ud")
os.makedirs(os.path.join(_aud, "userdata"), exist_ok=True)
open(os.path.join(_aud, "userdata", "candidate.md"), "w", encoding="utf-8").write(md)
_ns = {"os": os, "sys": sys, "__file__": os.path.join(_aud, "agent.py")}   # it reads <dir of agent.py>/userdata
exec(compile(_ast.Module(body=[_fn], type_ignores=[]), "agent.py", "exec"), _ns)
_sb = _ns["_screening_block"]()
ck("90000" in _sb and "150000" not in _sb and "3 months" in _sb,
   "the model's DECIDED-answers block carries HER salary and notice - never his 150000 / 1 month", _sb[-300:])

print("\n[4] the routes: hers only, nobody anonymous")
for m, pth, body in (("GET", "/api/profile", None), ("POST", "/api/profile/answer", {"key": "city", "answer": "x"}),
                     ("POST", "/api/profile/skip", {"key": "website"}), ("DELETE", "/api/profile/answer/city", None),
                     ("GET", "/api/profile/candidate.md", None), ("GET", "/api/autopilot/worker/learned", None),
                     ("POST", "/api/autopilot/worker/learned", {"answers": []})):
    ck(call(m, pth, body)["status"] == 401, "anonymous %s %s -> 401" % (m, pth))
sa = J(call("GET", "/api/profile", cookie=CA))
sb = J(call("GET", "/api/profile", cookie=CB))
ck(sa.get("complete") and not sb.get("complete") and not sb.get("answers") and "Alice" not in json.dumps(sb),
   "Bob sees an empty profile - nothing of Alice's", sb.get("answered"))
nb = sb.get("next") or {}
ck(nb.get("key") == "full_name" and nb.get("required") is True, "a new user's first question is the first bank item", nb)
r = call("POST", "/api/profile/answer", {"key": "full_name", "answer": "Bob Builder"}, cookie=CB)
ck(r["status"] == 200 and J(r).get("answered") == 1 and (J(r).get("next") or {}).get("key") == "email",
   "answering moves to the next question", J(r).get("next"))
r = call("POST", "/api/profile/answer", {"question": "Do you have a driving licence?", "answer": "Yes, class B"}, cookie=CB)
ck(r["status"] == 200 and any(a["question"] == "Do you have a driving licence?" for a in J(r).get("answers", [])),
   "a FREE question (not in the bank) is learned too")
ck(call("POST", "/api/profile/answer", {"question": "Your password?", "answer": "S3cret!pass"}, cookie=CB)["status"] == 400,
   "a password typed into the chat is refused, with the reason")
ck(call("POST", "/api/profile/skip", {"key": "full_name"}, cookie=CB)["status"] == 400, "a required question cannot be skipped")
call("DELETE", "/api/profile/answer/full_name", cookie=CB)
ck(not any(a["key"] == "full_name" for a in J(call("GET", "/api/profile", cookie=CB)).get("answers", [])),
   "DELETE forgets one answer")
dl = call("GET", "/api/profile/candidate.md", cookie=CA)
ck(dl["status"] == 200 and b"Alice Example" in dl["body"] and b"## screening_defaults" in dl["body"]
   and b"Bob" not in dl["body"], "she downloads HER candidate.md")

print("\n[5] the twin's worker routes: the TOKEN decides whose profile")
ck(call("GET", "/api/autopilot/worker/learned", token=T1)["status"] == 409, "a slot with no leaseholder gets nothing (409)")
ap.start(A, [{"url": "https://jobs.lever.co/alice/1", "role": "PO", "company": "Co"}])
ck(pool.acquire(A).get("slot") == "slot1", "Alice leases slot1")
r = call("POST", "/api/autopilot/worker/learned", {"answers": [
    {"question": "Do you hold a PMP?", "answer": "No", "scope": "global", "source": "learned"},
    {"question": "Your ATS password", "answer": "x"}], "rules": [{"kind": "reject_language:italian"}]}, token=T1)
ck(r["status"] == 200 and J(r).get("stored") == 1 and J(r).get("refused") == 1 and J(r).get("rules") == 1,
   "slot1's answers land in ALICE's profile (secret refused)", J(r))
ck(any(a["question"] == "Do you hold a PMP?" for a in P.state(A)["answers"])
   and not any(a["question"] == "Do you hold a PMP?" for a in P.state(HIS)["answers"]),
   "...and not in his")
r = call("POST", "/api/autopilot/worker/learned", {"answers": [{"question": "Can you pass a background check?",
                                                                "answer": "Yes", "source": "human"}]}, token=M)
ck(r["status"] == 200 and any(a["question"] == "Can you pass a background check?" for a in P.state(HIS)["answers"]),
   "his worker's answers land in HIS profile")
g = J(call("GET", "/api/autopilot/worker/learned", token=T1))
ck(g.get("owner") == A and "Alice Example" in g.get("candidate_md", "") and "Vainshtein" not in json.dumps(g)
   and any(r["kind"] == "reject_language:italian" for r in g.get("rules", [])),
   "GET gives the slot ALICE's answers, rules and rendered candidate.md - nothing of his")

print("\n[6] Telegram on the twin -> memory.sqlite -> jobhw.org -> a NEW slot -> the engine")
MEM._CONN[0] = None
LN.remember("Do you have experience with SAFe?", "Yes, SAFe 6 certified", source="human")   # the Telegram path
LN.remember("Why do you want to work at Acme?", "Because", employer="acme")                 # employer-scoped


def wcall_for(tok):
    def _c(path, body=None, **k):
        r = call("GET" if body is None else "POST", path, body, token=tok)
        if r["status"] >= 400:
            raise RuntimeError("HTTP %s" % r["status"])
        return J(r)
    return _c
n = learnsync.push(wcall_for(T1), log=lambda *a: None)
ck(n >= 1 and any(a["question"] == "Do you have experience with SAFe?" for a in P.state(A)["answers"]),
   "learnsync.push carries the Telegram answer to her profile on jobhw.org", n)
ck(learnsync.push(wcall_for(T1), log=lambda *a: None) == 0, "a second push sends nothing new (watermark)")
kit = J(call("GET", "/api/autopilot/worker/kit", token=T1))
ck("Do you have experience with SAFe? :: Yes, SAFe 6 certified" in kit.get("candidate_md", "")
   and "Why do you want to work at Acme" not in kit.get("candidate_md", ""),
   "a NEW slot's kit carries it in candidate.md (an employer-scoped answer is not generalised)")
import autopilot_worker as w  # noqa: E402
ud, tp, od = (os.path.join(_TMP, x) for x in ("ud", "tpl", "kout"))
os.makedirs(od, exist_ok=True)
ck(w.write_kit(kit, out=od, userdata=ud, templates=tp) == "written", "the slot writes the kit")
cpath = os.path.join(ud, "candidate.md")
ck(("Do you have experience with SAFe?", "Yes, SAFe 6 certified") in intents.md_learned(cpath)
   and WD.answer_for("What is your gender?", WD.candidate_answers(cpath)) == "Female",
   "the engine reads the learned answer AND her self-declaration from the slot's candidate.md")
P.answer_bank(A, "city", "Potsdam")
kit2 = J(call("GET", "/api/autopilot/worker/kit", token=T1))
ck(w.write_kit(kit2, out=od, userdata=ud, templates=tp) == "updated" and "Potsdam" in open(cpath).read(),
   "an answer she gives LATER reaches the running slot (same owner -> refreshed, not 'same')")
# a fresh twin memory (wiped slot / rebuilt box) learns it back from the server
os.environ["JHW_MEMORY"] = os.path.join(_TMP, "fresh.sqlite")
MEM.DB, MEM._CONN[0] = os.environ["JHW_MEMORY"], None
learnsync.pull(wcall_for(T1), log=lambda *a: None)
ck(("Do you have experience with SAFe?", "Yes, SAFe 6 certified") in intents.learned_answers(db=MEM.DB),
   "a FRESH memory.sqlite pulls it back from jobhw.org and the engine's answer reader uses it")
ck("italian" in json.load(open(os.environ["JHW_RULES_FILE"]))["avoid_languages"], "...and her standing rule lands in rules.json")
MEM.remember("Do you have experience with SAFe?", "No longer", source="human")
learnsync.seed({"answers": [{"question": "Do you have experience with SAFe?", "answer": "Yes, SAFe 6 certified",
                             "scope": "global", "ts": time.time() - 3600}]})
ck(MEM.recall("Do you have experience with SAFe?") == "No longer", "a NEWER local answer is never overwritten by an older server copy")

print("\n[7] the site chat: an answer to a form question is LEARNED, not only relayed")
iid = ap.start(A, [{"url": "https://jobs.lever.co/alice/2", "role": "PO2", "company": "Co2"}]) and \
    sqlite3.connect(os.environ["AUTOPILOT_DB"]).execute("SELECT id FROM items WHERE owner=? ORDER BY rowid DESC", (A,)).fetchone()[0]
q = EC.post_question(A, iid, "k1", "Do you have a valid driving licence?", job="PO2 at Co2")
r = call("POST", "/api/electronic-chat/questions/%s/answer" % q["id"], {"answer": "Yes"}, cookie=CA)
ck(r["status"] == 200 and J(r).get("learned") is True
   and any(a["question"] == "Do you have a valid driving licence?" and a["source"] == "web" for a in P.state(A)["answers"]),
   "her chat answer is in her profile (source web)", J(r))

print("\n[8] a new user cannot start before onboarding; he is exempt")
r = call("POST", "/api/autopilot/start", {"run_id": "nope"}, cookie=CB)
ck(r["status"] == 409 and J(r).get("detail") == "profile_incomplete" and J(r).get("missing", 0) > 0 and "Electronic" in J(r).get("message", ""),
   "Bob (profile incomplete) -> 409 profile_incomplete, with how many are missing", J(r))
r = call("POST", "/api/autopilot/start", {"run_id": "nope"}, cookie=CH)
ck(r["status"] == 409 and J(r).get("detail") != "profile_incomplete", "his account is never gated on onboarding", J(r))
r = call("POST", "/api/autopilot/start", {"run_id": "nope"}, cookie=CA)
ck(J(r).get("detail") != "profile_incomplete", "Alice (complete) passes the gate", J(r))

print("\n[9] python ship.py writes his candidate.md from the DATABASE")
import learned_sync as LSY  # noqa: E402
seen = []


class _R(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def op_db(req, timeout=0):
    seen.append(req.full_url)
    return _R(json.dumps({"answers": [{"question": "Q1?", "answer": "A1", "scope": "global"},
                                      {"question": "Why Acme?", "answer": "x", "scope": "acme"}],
                          "rules": [{"kind": "reject_language:french"}]}).encode())


ans, rl = LSY.fetch(base="https://x", token="t", opener=op_db)
ck(seen == ["https://x/api/autopilot/worker/learned"] and [a["question"] for a in ans] == ["Q1?"] and rl,
   "learned_sync reads /worker/learned (the DB); only GLOBAL answers go into his file", seen)
seen.clear()


def op_old(req, timeout=0):
    seen.append(req.full_url)
    if req.full_url.endswith("/learned"):
        raise urllib.error.HTTPError(req.full_url, 404, "nf", {}, None)
    return _R(json.dumps({"answers": [{"question": "Q2?", "answer": "A2"}]}).encode())


ans, rl = LSY.fetch(base="https://x", token="t", opener=op_old)
ck(seen[-1].endswith("/worker/answers") and ans[0]["question"] == "Q2?", "an older server (404) falls back to the blob")

print("\n[10] WIRED: the worker loop syncs before it claims, in a slot too")


class _Stop(BaseException):
    pass


_paths = []


def _c10(path, body=None, **k):
    _paths.append(path)
    if path.endswith("/worker/learned"):
        return {"ok": True, "answers": [], "rules": []}
    raise _Stop()


_saved = {k: getattr(w, k) for k in ("call", "report_home", "process_followups", "live_confirm", "postmortem",
                                      "apply_chrome_route", "PROFILE", "TOKEN", "log", "_uploader", "_loop_watchdog",
                                      "scrub_logs", "SLOT", "sync_kit", "preflight")}
learnsync._LAST["t"] = 0
try:
    w.call, w.report_home, w.process_followups = _c10, (lambda: None), (lambda: 0)
    w.live_confirm, w.postmortem, w.apply_chrome_route = (lambda: 0), (lambda: 0), (lambda: "unchanged")
    w.PROFILE, w.TOKEN, w.log = path, "t" * 40, (lambda *a: None)
    w._uploader, w._loop_watchdog, w.scrub_logs = (lambda: None), (lambda *a, **k: None), (lambda: 0)
    w.preflight = lambda *a, **k: ""              # its own suite: tests/test_plan_b.py
    w.SLOT, w.sync_kit = "slot1", (lambda *a, **k: "same")
    try:
        w.loop()
    except _Stop:
        pass
finally:
    for k, v in _saved.items():
        setattr(w, k, v)
ck(_paths and _paths[0] == "/api/autopilot/worker/learned" and any(p.endswith("/claim") for p in _paths),
   "the first thing a pass does is sync her answers with jobhw.org, then it claims", _paths[:4])

# A MODEL'S VALUE IS NEVER SYNCED AS HIS ANSWER (2026-12-14)
import tempfile as _tf9, importlib as _il9  # noqa: E401,E402
_d9 = _tf9.mkdtemp(); os.environ["JHW_MEMORY"] = os.path.join(_d9, "m.sqlite")
sys.path.insert(0, os.path.join(ROOT, "agent", "flows"))
import memory as _M9  # noqa: E402
_M9 = _il9.reload(_M9); _M9.DB = os.environ["JHW_MEMORY"]
import learned as _L9  # noqa: E402
_L9.remember("Which CRM tools have you used?", "Salesforce", source="model:panel")
_L9.remember("Do you hold a driving licence?", "Yes", source="human")
import learnsync as _S9  # noqa: E402
_S9 = _il9.reload(_S9)
_sent9 = []
def _call9(path, body=None):
    if body is not None:
        _sent9.extend(body.get("answers", []))
    return {"stored": len((body or {}).get("answers", []))}
try:
    _S9.push(_call9, force=True) if "force" in _S9.push.__code__.co_varnames else _S9.push(_call9)
except TypeError:
    _S9.push(_call9)
_q9 = [a.get("question", "") for a in _sent9]
ck("Do you hold a driving licence?" in _q9 and "Which CRM tools have you used?" not in _q9,
   "his answer is synced to jobhw.org; a MODEL's unconfirmed form value is not", _q9)
_P9 = P
_P9.learn("sec9@example.org", _P9.BANK[0]["question"], "Sec Nine", source="onboarding")
_P9.learn("sec9@example.org", "Do you hold a driving licence?", "Yes", source="web")
_st9 = _P9.state("sec9@example.org")
_secs9 = {a.get("question"): a.get("section") for a in _st9["answers"]}
ck(_secs9 and all(_secs9.values()) and _secs9.get("Do you hold a driving licence?") == "Learned from your answers",
   "every answer carries the section the chat's review list groups it under (bank group, else 'Learned from your answers')", _secs9)
_drv9 = open(os.path.join(ROOT, "agent", "flows", "llm_driver.py"), encoding="utf-8").read()
ck('source=("human" if via == "human" else "model:" + via)' in _drv9,
   "the form driver stores a panel/documents/fact value under the model's source, never as 'human'")

print("-" * 78)
print("%d check(s) failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
