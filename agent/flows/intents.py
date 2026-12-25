"""INTENTS: Jev routes a form question to ONE of HIS stored answers; code types the answer.
(2026-12-12, his design: "Jev answers yes [this is the salary question], then playwright immediately
sends 130000 ... and a learning mechanism that will learn based on each form and create new questions")

    form question  --Jev choice-->  intent KEY  --code-->  HIS value  --pick_option-->  the widget

* Jev NEVER sees or produces a value. It sees the question text and the NAMES of his answers
  (salary_expectation, notice_period, ...) and returns which one is asked, with a calibrated
  confidence. Below MIN_CONF (or "none") nothing is filled - the old ladder carries on.
* THE VALUES ARE HIS: candidate.md (workday_wd.candidate_answers, the one parser) and every answer
  he gave before (memory.sqlite `answers`). That is the LEARNING: a question he answered once on
  Telegram becomes an intent ("mem:N", described by its own wording), so the next form that asks
  it in other words is filled from his answer with no model writing anything.
* Self-declarations route only to self-declaration keys, at a higher bar, and only to what he
  WROTE (never a model's guess). A password is never an intent.
* ONE call per page (Jev answers every question in one parallel pass). `ask(state, questions) ->
  answers` is the seam: production posts to jobhw.org/v1/systemone (gated + metered there).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
import urllib.request

# THE 3-TIER CASCADE (his blueprint, 2026-12-12 - playwright_jev_self_learning_form_engine_blueprint.md):
#   TIER 1  signature cache: sha256(domain|type|label|options) -> intent key. 0 ms, $0, no network.
#   TIER 2  Jev `choice` over his intent bank, ONE call per page; >= PROMOTE_CONF writes the signature
#           to tier 1, so the next form on that ATS fills at DOM speed.
#   TIER 3  the existing ladder (recordings, essay model, HIM on Telegram); what he answers becomes a
#           new intent ("mem:<hash>", described by its own wording) - the bank grows by itself.
# A signature that the SITE refused is DEMOTED (forgotten), never trusted again blindly.
MIN_CONF = float(os.getenv("JHW_INTENT_MIN_CONF", "0.8"))
PROMOTE_CONF = float(os.getenv("JHW_INTENT_PROMOTE_CONF", "0.88"))
MAX_CHOICES = 254                     # Jev's choice limit is 255 incl. "none"
SELF_CONF = float(os.getenv("JHW_INTENT_SELF_CONF", "0.9"))
MAX_Q = 20

SELF_DECL = re.compile(r"gender|sex\b|pronoun|race|ethnic|hispanic|latin|veteran|disabilit|sexual|orientation|"
                       r"transgender|religio", re.I)
NEVER = re.compile(r"password|passwort|\bpin\b|ssn|social security|date of birth|birthday", re.I)

# Plain-English descriptions Jev matches against. Keys not listed get their name spelled out.
DESC = {
    "salary_expectation": "Expected / desired salary, compensation or pay expectation (amount)",
    "salary_currency": "Currency of the salary expectation",
    "notice_period": "Notice period, earliest start date, availability to start",
    "willing_to_relocate": "Willing to relocate (yes/no)",
    "remote_preference": "Preferred work arrangement: remote, hybrid or on-site",
    "willing_to_travel_pct": "Willingness to travel, percentage of time",
    "currently_employed": "Currently employed (yes/no)",
    "requires_visa_sponsorship": "Needs visa / work-permit sponsorship now or in future (yes/no)",
    "legally_authorized_to_work": "Legally authorized to work (yes/no), work authorization in general",
    "authorized_in_us": "Authorized to work in the United States (yes/no)",
    "authorized_in_uk": "Authorized to work in the United Kingdom (yes/no)",
    "authorized_in_germany_eu": "Authorized to work in Germany / the EU (yes/no)",
    "security_clearance": "Current security clearance level held",
    "how_did_you_hear": "How did you hear about this job / source / referral channel",
    "linkedin": "LinkedIn profile URL",
    "website": "Personal or company website URL",
    "portfolio": "Portfolio URL",
    "github": "GitHub URL",
    "full_name": "Full name",
    "first_name": "First / given name",
    "last_name": "Last / family name / surname",
    "email": "E-mail address",
    "phone": "Phone number",
    "city": "City of residence / current location city",
    "country": "Country of residence",
    "address_line": "Street address / mailing address",
    "postal_code": "Postal / ZIP code",
    "years_experience": "Total years of professional experience",
    "former_government_employee": "Former government employee (yes/no)",
    "non_competition_agreement": "Bound by a non-compete agreement (yes/no)",
    "gender": "Gender (voluntary self-identification)",
    "veteran_status": "Protected veteran status (voluntary self-identification)",
    "disability_status": "Disability status (voluntary self-identification)",
    "race_ethnicity": "Race / ethnicity (voluntary self-identification)",
    "hispanic_latino": "Hispanic or Latino (voluntary self-identification)",
    "pronoun": "Preferred pronouns",
}
SKIP_KEYS = re.compile(r"password|^path$|^note$|_note$|^resume|_html$|^city_query$|^consent|^us_|^il_|^eeo_note$")


def catalog(defaults: dict, learned: list | None = None) -> dict:
    """{intent_key: description}. His candidate.md keys + one intent per answer he gave before."""
    out = {}
    for k, v in (defaults or {}).items():
        if not str(v or "").strip() or SKIP_KEYS.search(k) or NEVER.search(k):
            continue
        out[k] = DESC.get(k) or k.replace("_", " ")
    for q, _a in learned or []:
        if q and not NEVER.search(q) and len(out) < MAX_CHOICES:
            out[mem_key(q)] = "The question: %s" % q[:160]
    out["none"] = "None of the above - a question his stored answers do not cover"
    return out


def mem_key(question: str) -> str:
    """A STABLE key for an answer he gave (tier-1 signatures point at it across runs)."""
    return "mem:" + hashlib.sha1(re.sub(r"\s+", " ", str(question).lower()).strip().encode()).hexdigest()[:10]


# ------------------------------------------------------------------------------- tier 1
def _db():
    path = os.getenv("JHW_INTENTS_DB", os.path.join(os.getenv("JHW_OUT", "/agent/out"), "intents.sqlite"))
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    c = sqlite3.connect(path, timeout=5)
    c.execute("CREATE TABLE IF NOT EXISTS sigs(sig TEXT PRIMARY KEY, domain TEXT, label TEXT, key TEXT, "
              "conf REAL, hits INTEGER DEFAULT 0, ts REAL)")
    return c


def signature(domain: str, f: dict) -> str:
    """PURE. The field's structural fingerprint: domain | type | normalized label | options."""
    lab = re.sub(r"[^a-z0-9]+", "", str(f.get("label") or "").lower())[:200]
    opts = "|".join(sorted(str(o).strip().lower() for o in (f.get("options") or [])))
    return hashlib.sha256(("%s::%s::%s::%s" % (str(domain or "").lower(), f.get("type") or "", lab, opts)).encode()).hexdigest()


def cached(domain: str, f: dict) -> str:
    try:
        c = _db()
        try:
            row = c.execute("SELECT key FROM sigs WHERE sig=?", (signature(domain, f),)).fetchone()
            if row:
                c.execute("UPDATE sigs SET hits=hits+1, ts=? WHERE sig=?", (time.time(), signature(domain, f)))
                c.commit()
            return row[0] if row else ""
        finally:
            c.close()
    except Exception:
        return ""


def promote(domain: str, f: dict, key: str, conf: float) -> None:
    try:
        c = _db()
        try:
            c.execute("INSERT OR REPLACE INTO sigs (sig, domain, label, key, conf, hits, ts) VALUES (?,?,?,?,?,0,?)",
                      (signature(domain, f), str(domain)[:120], str(f.get("label"))[:300], key, conf, time.time()))
            c.commit()
        finally:
            c.close()
    except Exception as e:
        print("[intents] could not promote (%s)" % type(e).__name__, flush=True)


def demote(domain: str, f: dict) -> None:
    """The SITE refused what tier 1 typed: forget the signature (it goes back to Jev / the ladder)."""
    try:
        c = _db()
        try:
            c.execute("DELETE FROM sigs WHERE sig=?", (signature(domain, f),))
            c.commit()
        finally:
            c.close()
    except Exception:
        pass


def md_learned(path: str = "") -> list:
    """candidate.md `## learned_answers` (- question :: answer) - his file, kept current by python ship.py."""
    path = path or os.getenv("JHW_PROFILE", "/agent/userdata/candidate.md")
    try:
        txt = open(path, encoding="utf-8").read()
    except OSError:
        return []
    m = re.search(r"^##\s*learned_answers\s*$(.*?)(?=^##\s|\Z)", txt, re.M | re.S)
    out = []
    for ln in (m.group(1).splitlines() if m else []):
        mm = re.match(r"\s*-\s*(.+?)\s*::\s*(.+?)\s*$", ln)
        if mm:
            out.append((mm.group(1), mm.group(2)))
    return out


def learned_answers(db: str | None = None, limit: int = 150) -> list:
    """[(question, answer)] he gave before (memory.sqlite, global scope). Never raises."""
    db = db or os.getenv("JHW_MEMORY", os.path.join(os.getenv("JHW_OUT", "/agent/out"), "memory.sqlite"))
    try:
        c = sqlite3.connect(db, timeout=5)
        try:
            # ANY scope: the engine stores his answer under the employer it was asked for. A question ABOUT
            # that employer ("why do you want to work here?") is NOT reusable and is left out.
            # 'server' = his OWN answer, learned on another channel and pulled from jobhw.org (learnsync.py)
            rows = c.execute("SELECT question, answer FROM answers WHERE (source IN ('human','server') OR confirmed=1) "
                             "ORDER BY last_ts DESC LIMIT ?", (limit * 2,)).fetchall()
        finally:
            c.close()
        try:
            import memory as _MEM
            about = _MEM._about_employer
        except Exception:
            about = lambda q: bool(re.search(r"\b(why|this (company|role|position)|our|us\b)", q, re.I))  # noqa: E731
        seen, out = set(), []
        for q, a in md_learned() + [(str(q), str(a)) for q, a in rows]:
            k = mem_key(q) if q else ""
            try:
                import learned as _LN
                junk = _LN.is_junk(str(q), str(a))
            except Exception:
                junk = ""
            if q and a and k not in seen and not about(str(q)) and not junk:
                seen.add(k)
                out.append((str(q), str(a)))
        return out[:limit]
    except Exception:
        return md_learned()[:limit]            # the store is unreadable: his candidate.md answers still count


def value_for(key: str, defaults: dict, learned: list, region: str = "") -> str:
    if key.startswith("mem:"):
        return next((a for q, a in (learned or []) if mem_key(q) == key), "")
    if key in ("available_start_date", "earliest_start_date"):
        # COMPUTED, never the date in the file: on 23 Dec 2026 three forms were given "2026-08-20", four
        # months in the past, because the router returned the stored line.
        try:
            import standing as ST
            return ST.start_date().isoformat()
        except Exception:
            return ""
    if region == "US":
        us = {"salary_expectation": "us_salary_expectation_usd", "salary_currency": None,
              "phone": "us_phone", "city": "us_city", "country": "us_country", "address_line": "us_address_line",
              "postal_code": "us_postal_code", "state_region": "us_state", "requires_visa_sponsorship": "us_requires_visa_sponsorship"}
        if key in us:
            if us[key] is None:
                return "USD"
            if defaults.get(us[key]):
                return str(defaults[us[key]])
    if region == "IL":
        il = {"salary_expectation": "il_salary_expectation", "phone": "il_phone", "city": "il_city",
              "country": "il_country", "address_line": "il_address_line", "postal_code": "il_postal_code"}
        if key in il and defaults.get(il[key]):
            return str(defaults[il[key]])
    return str(defaults.get(key) or "")


def build_questions(fields: list, cat: dict) -> dict:
    qs = {}
    for i, f in enumerate(fields[:MAX_Q]):
        opts = (" Its options are: %s." % "; ".join(f.get("options") or [])[:400]) if f.get("options") else ""
        qs["q%d" % i] = {"type": "choice",
                         "instructions": "Which of the candidate's stored answers does this job-application form "
                                         "question ask for? The question: \"%s\".%s" % (str(f["label"])[:300], opts),
                         "criteria": cat}
    return qs


def _accept(f: dict, key: str, conf: float, cat: dict, defaults: dict, learned: list, region: str, pick) -> str:
    """The value for (field, key) or '' - the SAME rules for a tier-1 hit and a Jev answer."""
    if not key or key == "none" or key not in cat:
        return ""
    self_q = bool(SELF_DECL.search(f["label"]))
    if self_q != bool(SELF_DECL.search(key + " " + cat[key])) or conf < (SELF_CONF if self_q else MIN_CONF):
        return ""                          # a self-declaration only ever routes to a self-declaration key
    v = value_for(key, defaults, learned, region)
    if v and f.get("options"):
        v = (pick or (lambda x, o: x if x in o else ""))(v, f["options"])
    return v


def route(fields: list, defaults: dict, ask, learned: list | None = None, region: str = "", pick=None, log=print,
          domain: str = "") -> dict:
    """{label: (value, via)} - tier 1 (signature cache) first, then ONE Jev call for the rest. Never raises."""
    fields = [f for f in fields if f.get("label") and not NEVER.search(str(f["label"])) and f.get("type") != "file"]
    if not fields:
        return {}
    learned = learned if learned is not None else learned_answers()
    cat = catalog(defaults, learned)
    out, rest = {}, []
    try:
        import known as KN                      # TIER 0: what he wrote, matched by code in any wording
    except Exception as e:
        KN = None
        print("[intents] known answers unavailable: %s" % type(e).__name__, flush=True)
    for f in fields:
        if KN is not None:
            v, why = KN.answer(f["label"], f.get("options") or [], facts=defaults, employers=KN.load()[1], region=region)
            if v:
                out[f["label"]] = (v, "known:%s" % why)
                log("[intents] %r -> %s   (TIER 0, his file, no model)" % (f["label"][:50], why))
                continue
        k = cached(domain, f) if domain else ""
        v = _accept(f, k, 1.0, cat, defaults, learned, region, pick) if k else ""
        if v:
            out[f["label"]] = (v, "tier1:%s" % k)
            log("[intents] %r -> %s   (TIER 1 signature, 0 ms, no model)" % (f["label"][:50], k))
        else:
            rest.append(f)
    fields = rest
    if not fields or ask is None:
        return out
    try:
        answers = ask({"form": "job application", "questions": [f["label"][:200] for f in fields[:MAX_Q]]},
                      build_questions(fields, cat)) or {}
    except Exception as e:
        log("[intents] jev unavailable: %s: %s - the ladder carries on" % (type(e).__name__, str(e)[:100]))
        return out
    for i, f in enumerate(fields[:MAX_Q]):
        a = answers.get("q%d" % i) or {}
        key, conf = str(a.get("choice") or ""), float(a.get("confidence") or 0)
        v = _accept(f, key, conf, cat, defaults, learned, region, pick)
        if v:
            out[f["label"]] = (v, "intent:%s p=%.2f" % (key, conf))
            if domain and conf >= PROMOTE_CONF:
                promote(domain, f, key, conf)          # next time: tier 1, 0 ms
            log("[intents] %r -> %s (p=%.2f) = %r   (Jev routed, HIS value, NO text model)%s" % (
                f["label"][:50], key, conf, "***" if SELF_DECL.search(f["label"]) else v[:40],
                " -> promoted to tier 1" if domain and conf >= PROMOTE_CONF else ""))
    return out


def proxy_ask(base: str, token: str, timeout: int = 20):
    """The production seam: jobhw.org/v1/systemone (gated + metered on the website)."""
    def _ask(state, questions):
        req = urllib.request.Request(base.rstrip("/") + "/systemone", method="POST",
                                     data=json.dumps({"state": state, "questions": questions}).encode(),
                                     headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace")).get("answers") or {}
    return _ask


def selftest() -> int:
    fails = []
    d = {"salary_expectation": "150000", "us_salary_expectation_usd": "130000", "notice_period": "1 month",
         "gender": "Male", "password_env": "X", "race_ethnicity": "White", "security_clearance": "None"}
    learned = [("To your knowledge, are you able to pass a security background check?", "Yes")]
    cat = catalog(d, learned)
    if "password_env" in cat or mem_key(learned[0][0]) not in cat or "none" not in cat:
        fails.append("catalog: his keys + learned questions + none; never a password")
    fields = [{"label": "Salary", "type": "text", "options": []},
              {"label": "Are you able to pass a background check?", "type": "text", "options": []},
              {"label": "Gender", "type": "select", "options": ["Male", "Female", "Decline"]},
              {"label": "Which race?", "type": "select", "options": ["White", "Asian"]},
              {"label": "Favourite colour", "type": "text", "options": []}]
    mk = mem_key(learned[0][0])
    # The checks below measure JEV's guards, so tier 0 (known.py) is off for them: it answers Gender and race from
    # his file first, and a guard behind another guard is not being tested (class 13).
    os.environ["JHW_KNOWN"] = "0"
    fake = {"q0": {"choice": "salary_expectation", "confidence": 0.97}, "q1": {"choice": mk, "confidence": 0.91},
            "q2": {"choice": "gender", "confidence": 0.95}, "q3": {"choice": "salary_expectation", "confidence": 0.99},
            "q4": {"choice": "none", "confidence": 0.99}}
    seen = []
    out = route(fields, d, lambda s, q: (seen.append(q), fake)[1], learned=learned, region="US", log=lambda *a: None)
    if out.get("Salary", ("",))[0] != "130000":
        fails.append("a US job's salary question is filled with HIS US salary")
    if out.get("Are you able to pass a background check?", ("",))[0] != "Yes":
        fails.append("a question he answered once (other wording) is filled from his answer - the LEARNING")
    if out.get("Gender", ("",))[0] != "Male":
        fails.append("a self-declaration routed to a self-declaration key takes HIS written value")
    if "Which race?" in out:
        fails.append("a self-declaration routed to a NON-self key is refused")
    if "Favourite colour" in out:
        fails.append("'none' fills nothing")
    if any("150000" in json.dumps(q) or "130000" in json.dumps(q) or "1 month" in json.dumps(q) for q in seen):
        fails.append("Jev never sees a value")
    low = route(fields[:1], d, lambda s, q: {"q0": {"choice": "salary_expectation", "confidence": 0.5}}, learned=[], log=lambda *a: None)
    if low:
        fails.append("below the confidence bar nothing is filled")
    if route(fields, d, lambda s, q: (_ for _ in ()).throw(OSError("down")), learned=[], log=lambda *a: None) != {}:
        fails.append("Jev down = {} (the ladder carries on), never an exception")
    os.environ.pop("JHW_KNOWN")
    t0 = route(fields[2:4], d, lambda s, q: (_ for _ in ()).throw(OSError("called")), learned=[], log=lambda *a: None)
    if {k: v[0] for k, v in t0.items()} != {"Gender": "Male", "Which race?": "White"}:
        fails.append("tier 0 answers from his written words with no Jev call: %r" % t0)
    # TIER 1: a confident Jev answer is promoted; the next form on that domain needs NO Jev call
    import tempfile
    os.environ["JHW_INTENTS_DB"] = os.path.join(tempfile.mkdtemp(), "intents.sqlite")
    calls = []
    def jev(s, q):
        calls.append(1)
        return {"q0": {"choice": "salary_expectation", "confidence": 0.95}}
    f1 = [{"label": "What is your target total cash comp?", "type": "text", "options": []}]
    a1 = route(f1, d, jev, learned=[], domain="jobs.lever.co", log=lambda *a: None)
    a2 = route(f1, d, lambda s, q: (_ for _ in ()).throw(AssertionError("Jev called on a tier-1 hit")),
               learned=[], domain="jobs.lever.co", log=lambda *a: None)
    if a1.get(f1[0]["label"], ("",))[0] != "150000" or a2.get(f1[0]["label"], ("", ""))[1] != "tier1:salary_expectation" or len(calls) != 1:
        fails.append("tier 1: promoted at >= %.2f, then filled with NO Jev call" % PROMOTE_CONF)
    demote("jobs.lever.co", f1[0])
    if cached("jobs.lever.co", f1[0]):
        fails.append("a signature the site refused is demoted")
    route([{"label": "Expected salary", "type": "text", "options": []}], d,
          lambda s, q: {"q0": {"choice": "salary_expectation", "confidence": 0.82}}, learned=[], domain="x.io", log=lambda *a: None)
    if cached("x.io", {"label": "Expected salary", "type": "text", "options": []}):
        fails.append("below PROMOTE_CONF it is filled but NOT promoted")
    if signature("a.io", {"label": "Salary *", "type": "text"}) != signature("a.io", {"label": "salary", "type": "text"}) \
            or signature("a.io", {"label": "Salary", "type": "text"}) == signature("b.io", {"label": "Salary", "type": "text"}):
        fails.append("signature: punctuation-insensitive, domain-scoped")
    # THE LEARNING SOURCE: his answers from ANY employer's run - except a question ABOUT that employer
    mdb = os.path.join(tempfile.mkdtemp(), "m.sqlite")
    mc = sqlite3.connect(mdb)
    mc.execute("CREATE TABLE answers(key, scope, question, answer, source, uses, confirmed, first_ts, last_ts)")
    mc.execute("INSERT INTO answers VALUES('a','planet','Are you able to pass a security background check?','Yes','human',1,0,1,1)")
    mc.execute("INSERT INTO answers VALUES('b','planet','Why do you want to work at Planet?','Because','human',1,0,1,2)")
    mc.commit()
    mc.close()
    la = learned_answers(mdb)
    if la != [("Are you able to pass a security background check?", "Yes")]:
        fails.append("his Telegram answer (any employer scope) is learned; a question about one employer is not")
    for f in fails:
        print("  FAIL  " + f)
    print("intents selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(selftest())
