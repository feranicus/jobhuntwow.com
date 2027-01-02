"""PROFILES - every answer a user ever gives, kept on the DO droplet, per user, and USED (2026-12-14).

His words, said many times: "every answer of mine needs to go eventually to candidate.md and our databases
to be used in the future, otherwise I will be asked and all our users will be asked the same questions over
and over again". Until today his answers lived in the twin's memory.sqlite (a LOG BLOB was uploaded, merged
into candidate.md only at ship time), standing rules never left the twin, and a standby-pool user lost
everything when the slot was wiped. This module is the ONE home on jobhw.org:

  answers(owner, key, scope)  key = the agent's OWN normaliser (learned._norm, copied below and asserted
                              identical by tests/test_profiles.py) so "the same question" means the same
                              thing on the server and on the twin.
  rules(owner, kind)          standing rules: 'reject_language:french', 'avoid:<text>'.

Every channel writes here: onboarding (the Electronic chat on the site), the in-site chat's answers to form
questions, and the twin worker (Telegram answers + site-confirmed answers, pushed by agent/flows/learnsync.py).
Every channel reads from here: the worker pulls it into memory.sqlite, a NEW standby slot gets it in its kit
as a rendered candidate.md, and `python ship.py` writes HIS candidate.md from it (learned_sync.py).

THE MODEL RULE (unchanged, stated here because this file holds salary and self-declarations): a model never
INVENTS a salary, a self-declaration or a password. What is stored here is the USER'S OWN answer, typed by
the user, and the engine uses it verbatim. Passwords, ID/passport numbers and card/bank numbers are never
stored at all (is_secret below - the agent's rule, copied, asserted identical).
"""
from __future__ import annotations

import os
import re
import sqlite3
import threading
import time

try:
    from .settings import DATA_DIR
except Exception:                                    # pragma: no cover - imported outside the package
    DATA_DIR = os.getenv("DATA_DIR", "/data")

_lock = threading.Lock()


def _path() -> str:
    return os.getenv("PROFILES_DB", "") or os.path.join(str(DATA_DIR), "profiles.sqlite")


def _con():
    p = _path()
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    c = sqlite3.connect(p, timeout=10)
    c.row_factory = sqlite3.Row
    c.executescript("""
CREATE TABLE IF NOT EXISTS answers(owner TEXT, key TEXT, scope TEXT, question TEXT, answer TEXT, source TEXT,
  confirmed INTEGER DEFAULT 0, uses INTEGER DEFAULT 1, ts REAL, PRIMARY KEY(owner, key, scope));
CREATE TABLE IF NOT EXISTS rules(owner TEXT, kind TEXT, text TEXT, ts REAL, PRIMARY KEY(owner, kind));
CREATE TABLE IF NOT EXISTS skipped(owner TEXT, key TEXT, ts REAL, PRIMARY KEY(owner, key));""")
    return c


# ----------------------------------------------------------- the agent's rules, copied (asserted equal)
# SOURCE: agent/flows/learned.py `_norm`, `is_secret`, `is_junk` (ID_DOC_RX). The web image ships
# backend/app only, so it cannot import the agent; tests/test_profiles.py runs BOTH on the same samples.
def _norm(q: str) -> str:
    s = (q or "").lower()
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"https?://\S+", " ", s)
    s = re.sub(r"\b[\w-]+\.(com|net|org|io|de|co\.uk|ai)\b\S*", " ", s)
    s = re.sub(r"\b[\w.-]+@[\w.-]+\b", " ", s)
    s = re.sub(r"\d+", " ", s)
    s = re.sub(r"[^a-z ]+", " ", s)
    s = re.sub(r"(is|iz)(e|ed|es|ing|ation)\b", r"z\2", s)
    s = re.sub(r"\bwd\b", " ", s)
    return " ".join(s.split())[:160]


_SECRET_Q = re.compile(r"\bpassword\b|\bpasswort\b|\bsecret\b|\bapi[_ -]?key\b|\btoken\b|"
                       r"\bcredential|\bpin\b|\botp\b|\b2fa\b|\bmfa\b|"
                       r"(?:verification|confirmation|security|access|one[\s-]?time|"
                       r"\d[\s-]?digit)[\s-]*code", re.I)
_SECRET_STRONG = re.compile(r"[(){}~!#$%^&*]")
_SECRET_V = re.compile(r"^(?=.*[A-Za-z])(?=.*\d)\S{8,64}$")
ID_DOC_RX = re.compile(r"passport|reisepass|personalausweis|\bid\s*(no|number|nr|card)\b|identity (card|number)|"
                       r"national (id|insurance)|social security|\bssn\b|steuer-?id|tax (id|number)", re.I)
# beyond the agent's rule: a card / bank account number is never kept, by its SHAPE, whatever the label says
_CARD_RX = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_IBAN_RX = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,8}\b")
_BANK_Q = re.compile(r"\b(iban|bic|swift|credit card|card number|kartennummer|bank account|kontonummer|cvv|cvc)\b", re.I)


def is_secret(question: str, answer: str = "") -> bool:
    a = (answer or "").strip()
    return bool(_SECRET_Q.search(question or "")) or bool(_SECRET_V.match(a) and _SECRET_STRONG.search(a))


def refuse_reason(question: str, answer: str) -> str:
    """'' when the pair may be stored, else WHY it may not."""
    q, a = str(question or "").strip(), str(answer or "").strip()
    if not q or not a:
        return "nothing to store"
    if is_secret(q, a):
        return "a password or code is never stored here"
    if ID_DOC_RX.search(q):
        return "an identity-document number is never stored"
    if _BANK_Q.search(q) or _CARD_RX.search(a) or _IBAN_RX.search(a.upper()):
        return "a card or bank account number is never stored"
    if len(_norm(q)) < 3:
        return "the label is not a question"
    return ""


# ------------------------------------------------------------------------------ the question bank
# DERIVED, 2026-12-14, not invented. Ranked from what the engine actually had to ask him on the twin
# ("/Electronic Logs" engine+answers logs: start date x20 (computed, never asked), German level x6,
# residence/relocation x6, PM-method years x6, years of experience x2, date of birth x2, salary x? via
# the Telegram export), the fields the form SCHEMAS publish (agent/flows/fixtures/formschema: name,
# email, phone, resume, LinkedIn/Github, visa support per country, expected yearly salary, EEO block
# with 'Prefer not to say'), and the keys HIS candidate.md had to grow to stop the questions
# (identity, contact, work_authorization, logistics, eeo_voluntary, languages, screening_defaults).
# `writes` = the candidate.md keys the engine's OWN parsers read (workday_wd.candidate_answers - flat
# '- key: value', answer_ladder ## screening_defaults, standing.languages ## languages, WD_Q keys).
PNTS = "Prefer not to say"
YN = ["Yes", "No"]
CONTRACT_OPEN = ["Yes - contract and permanent", "Only contract / freelance", "No - permanent only"]
CONTRACT_ENTITY = ["Own company (B2B / Ltd / GmbH)", "Freelancer / sole trader", "Umbrella company",
                   "Payroll via an agency (ANUE / temp)", "Not set up yet"]
BANK = [
    # ---- contact
    # FULL MEMBERS ONLY (28 Dec 2026, members.py): what their own search, their letters and their mailbox need
    {"key": "mail_consent", "section": "mail", "member": True, "question": "May Electronic send your applications from {me}, and read the answers that come back to it?",
     "help": "Every letter leaves from your own address, with your resume and cover letter. \"Read the answers\" means: it looks in this mailbox for replies of the companies you applied to and shows them on the job's card. You can change the answer at any time.",
     "type": "choice", "options": ["Yes, send and read the answers", "Yes, send only", "No"], "required": True, "group": "Your mailbox"},
    {"key": "jobs_wanted", "section": "job_focus", "member": True, "question": "Which jobs do you want? Name the titles, separated by commas.",
     "help": "Every found job is scored against this. Example: Project Manager, Programme Manager, Head of Delivery", "type": "text", "required": True, "group": "Your search"},
    {"key": "jobs_not_wanted", "section": "job_focus", "member": True, "question": "Which jobs do you NOT want, also when the title sounds right?",
     "type": "text", "required": False, "group": "Your search"},
    {"key": "min_salary", "section": "job_focus", "member": True, "question": "The lowest yearly gross salary you accept, digits only?",
     "help": "A job that states less, in your currency, is rejected. A job that states nothing is kept.", "type": "number", "required": False, "sensitive": True, "group": "Your search"},
    {"key": "reject_places", "section": "job_focus", "member": True, "question": "Countries or cities where you do not want a job, separated by commas?",
     "type": "text", "required": False, "group": "Your search"},
    {"key": "reject_hybrid", "section": "job_focus", "member": True, "question": "Reject jobs that are clearly hybrid?", "type": "choice", "options": YN, "required": False, "group": "Your search"},
    {"key": "full_name", "section": "identity", "question": "What is your full name, exactly as on your CV?",
     "type": "text", "required": True, "group": "Contact"},
    {"key": "email", "section": "contact", "question": "Which email address should employers and ATS accounts use?",
     "help": "Confirmations and verification codes arrive here.", "type": "text", "required": True, "group": "Contact"},
    {"key": "phone_country_code", "section": "contact", "question": "Your phone's country code (e.g. +49)?",
     "type": "text", "required": True, "group": "Contact"},
    {"key": "phone_national", "section": "contact", "question": "Your phone number WITHOUT the country code, digits only?",
     "help": "Forms put the country code in a separate selector and reject it twice.", "type": "text",
     "required": True, "group": "Contact"},
    {"key": "country", "section": "contact", "question": "Which country do you live in?", "type": "text",
     "required": True, "group": "Contact"},
    {"key": "city", "section": "contact", "question": "Which city do you live in?", "type": "text", "required": True,
     "group": "Contact"},
    {"key": "postal_code", "section": "contact", "question": "Your postal code?", "type": "text", "required": False,
     "group": "Contact"},
    {"key": "address_line", "section": "contact", "question": "Your street address (some forms require it)?",
     "type": "text", "required": False, "group": "Contact"},
    {"key": "linkedin", "section": "identity", "question": "Your LinkedIn profile URL?", "type": "text",
     "required": False, "group": "Contact"},
    {"key": "website", "section": "links", "question": "A website / GitHub / portfolio URL forms may ask for?",
     "type": "text", "required": False, "group": "Contact"},
    {"key": "whatsapp", "section": "letter_header", "member": True, "question": "Your WhatsApp number with country code, to print on every resume and letter?",
     "type": "text", "required": False, "group": "Contact"},
    {"key": "reference_links", "section": "letter_header", "member": True, "question": "Links to your reference letters (https://..., separated by spaces)?", "type": "text", "required": False, "group": "Contact"},
    {"key": "certificate_links", "section": "letter_header", "member": True, "question": "Links to your certificates or diploma (https://..., separated by spaces)?", "type": "text", "required": False, "group": "Contact"},
    # ---- work authorization & relocation
    {"key": "citizenship", "section": "work_authorization", "question": "Your citizenship(s)?", "type": "text",
     "required": True, "group": "Work authorization"},
    {"key": "authorized_countries", "section": "work_authorization",
     "question": "In which countries / regions may you work WITHOUT a visa or work permit?",
     "help": "e.g. EU, Switzerland, Israel", "type": "text", "required": True, "group": "Work authorization"},
    {"key": "requires_visa_sponsorship", "section": "work_authorization",
     "question": "For the jobs you want, do you need visa sponsorship?", "type": "choice", "options": YN,
     "required": True, "group": "Work authorization"},
    {"key": "willing_to_relocate", "section": "logistics", "question": "Are you willing to relocate?",
     "type": "choice", "options": ["Yes", "No", "Within my country only"], "required": True,
     "group": "Work authorization"},
    {"key": "remote_preference", "section": "logistics", "question": "Remote, hybrid or on-site?",
     "type": "choice", "options": ["Remote", "Hybrid", "On-site", "Any"], "required": False,
     "group": "Work authorization"},
    {"key": "willing_to_travel_pct", "section": "logistics", "question": "How much travel can you accept, in percent?",
     "type": "number", "required": False, "group": "Work authorization"},
    # ---- availability (the start DATE is computed: today + 30 days, never asked)
    {"key": "notice_period", "section": "logistics", "question": "What is your notice period?",
     "help": "Your start date is computed from it on every form - you will never be asked for a date.",
     "type": "text", "required": True, "group": "Availability"},
    {"key": "currently_employed", "section": "logistics", "question": "Are you currently employed?",
     "type": "choice", "options": YN, "required": False, "group": "Availability"},
    # ---- compensation (YOUR figure; a model never invents one)
    {"key": "salary_expectation", "section": "logistics",
     "question": "Your salary expectation - the gross figure, digits only?", "type": "number",
     "required": True, "sensitive": True, "group": "Compensation",
     "help": "Used verbatim when a form asks. No model ever makes this number up."},
    {"key": "salary_currency", "section": "logistics", "question": "In which currency?", "type": "choice",
     "options": ["EUR", "USD", "GBP", "CHF", "ILS", "PLN", "SEK", "NOK", "DKK"], "required": True,
     "sensitive": True, "group": "Compensation"},
    {"key": "salary_period", "section": "logistics", "question": "Is that figure per year or per month?",
     "type": "choice", "options": ["year", "month"], "required": True, "sensitive": True, "group": "Compensation"},
    {"key": "us_salary_expectation_usd", "section": "us_presence",
     "question": "If a US employer asks, your yearly salary in USD (leave empty if not relevant)?",
     "type": "number", "required": False, "sensitive": True, "group": "Compensation"},
    # ---- languages
    {"key": "languages_spoken", "section": "languages",
     "question": "Which languages do you speak, and how well? (e.g. English: Fluent, German: Basic)",
     "type": "text", "required": True, "group": "Languages"},
    {"key": "languages_not_spoken", "section": "languages",
     "question": "Any language you do NOT speak, so we never apply to jobs that require it? (e.g. French)",
     "type": "text", "required": False, "group": "Languages"},
    # ---- experience
    {"key": "years_experience", "section": "screening_defaults", "question": "Years of professional experience in total?",
     "type": "number", "required": True, "group": "Experience"},
    {"key": "current_title", "section": "screening_defaults", "question": "Your current (or last) job title?",
     "type": "text", "required": True, "group": "Experience"},
    # ---- the cover letter (2026-12-19): every letter is the TOP 5 reasons; #1 is THEIR statement, word for
    # word, and 2-5 come from their PAST PROJECTS where a project matches the posting.
    {"key": "project_portfolio", "section": "cover_letter", "type": "portfolio", "required": False,
     "group": "Your cover letter",
     "question": "Upload your project portfolio (PDF or Word) - or paste your projects here, one per paragraph.",
     "help": "Every cover letter is the top 5 reasons you are the best person for the job. Where one of your "
             "past projects matches the posting (a database migration for a role that runs migrations), that "
             "project becomes one of the five."},
    {"key": "signature_reason", "section": "cover_letter", "type": "text", "required": False,
     "group": "Your cover letter",
     "question": "In two or three sentences: what sets you apart from every other applicant?",
     "help": "It opens the top 5 of EVERY cover letter, word for word. Example: 'What sets me apart from every "
             "other applicant. I am a Getting Things Done bulldozer ...'. Start with one short sentence - it is "
             "printed in bold."},
    {"key": "highest_education", "section": "screening_defaults", "question": "Your highest completed education?",
     "type": "choice", "options": ["High school", "Vocational / Diploma", "Bachelor", "Master", "PhD"],
     "required": False, "group": "Experience"},
    {"key": "certifications", "section": "screening_defaults",
     "question": "Professional certifications forms may ask about (e.g. PMP, PRINCE2, AWS)?",
     "type": "text", "required": False, "group": "Experience"},
    {"key": "how_did_you_hear", "section": "screening_defaults", "question": "'How did you hear about us' - what should we answer?",
     "type": "choice", "options": ["LinkedIn", "Company website", "Job board", "Referral"], "required": False,
     "group": "Experience"},
    # ---- self-declaration (asked because forms ask; YOUR answer, used verbatim, never a model's)
    {"key": "gender", "section": "eeo_voluntary", "question": "Gender, for the voluntary self-identification forms?",
     "type": "choice", "options": ["Male", "Female", "Non-binary", PNTS], "required": True, "sensitive": True,
     "group": "Self-declaration"},
    {"key": "pronouns", "section": "screening_defaults", "question": "Your pronouns, if a form asks?",
     "type": "choice", "options": ["He/Him", "She/Her", "They/Them", PNTS], "required": False, "sensitive": True,
     "group": "Self-declaration"},
    {"key": "race_ethnicity", "section": "eeo_voluntary", "question": "Race / ethnicity, for US-style self-identification?",
     "type": "choice", "options": ["White", "Black or African American", "Asian", "Hispanic or Latino",
                                   "Native American or Alaska Native", "Native Hawaiian or Pacific Islander",
                                   "Two or more races", PNTS], "required": True, "sensitive": True,
     "group": "Self-declaration"},
    {"key": "hispanic_latino", "section": "eeo_voluntary", "question": "Are you Hispanic or Latino?", "type": "choice",
     "options": ["Yes", "No", PNTS], "required": True, "sensitive": True, "group": "Self-declaration"},
    {"key": "veteran_status", "section": "eeo_voluntary", "question": "Veteran status?", "type": "choice",
     "options": ["I am not a protected veteran", "I identify as one or more of the classifications of protected veteran",
                 "I do not wish to answer"], "required": True, "sensitive": True, "group": "Self-declaration"},
    {"key": "disability_status", "section": "eeo_voluntary", "question": "Disability status?", "type": "choice",
     "options": ["No, I do not have a disability", "Yes, I have a disability (or previously had one)",
                 "I do not wish to answer"], "required": True, "sensitive": True, "group": "Self-declaration"},
    # ---- standing preferences
    {"key": "never_apply", "section": "standing_rules",
     "question": "Any kind of job we should NEVER apply to? (e.g. 'jobs that require French', 'sales roles')",
     "type": "text", "required": False, "group": "Preferences"},
    {"key": "relatives_working_at_employer", "section": "screening_defaults",
     "question": "Do you have relatives working at companies you apply to (default answer)?", "type": "choice",
     "options": YN, "required": False, "group": "Preferences"},
    {"key": "non_compete_restrictions", "section": "screening_defaults",
     "question": "Are you bound by a non-compete or similar restriction?", "type": "choice", "options": YN,
     "required": False, "group": "Preferences"},
    # ---- contract & freelance (2026-12-18). YOUR terms; code compares them with what a posting SAYS
    # (engagement.contract_fit) - a model never invents or negotiates a rate. All optional.
    {"key": "open_to_contract", "section": "contract_preferences",
     "question": "Are you open to contract / freelance / interim work?", "type": "choice",
     "options": CONTRACT_OPEN, "required": False, "group": "Contract & freelance"},
    {"key": "min_day_rate", "section": "contract_preferences",
     "question": "Your minimum DAY rate for contract work - digits only?", "type": "number", "required": False,
     "sensitive": True, "group": "Contract & freelance",
     "help": "A contract whose stated rate is below this is skipped. Hourly rates are compared at 8 hours a day."},
    {"key": "day_rate_currency", "section": "contract_preferences", "question": "In which currency is that day rate?",
     "type": "choice", "options": ["EUR", "USD", "GBP", "CHF", "ILS", "PLN", "SEK", "NOK", "DKK"], "required": False,
     "sensitive": True, "group": "Contract & freelance"},
    {"key": "min_contract_months", "section": "contract_preferences",
     "question": "The shortest contract you would take, in months?", "type": "number", "required": False,
     "group": "Contract & freelance"},
    {"key": "contract_entity", "section": "contract_preferences",
     "question": "How do you invoice a contract?", "type": "choice", "options": CONTRACT_ENTITY, "required": False,
     "group": "Contract & freelance"},
    {"key": "contract_remote", "section": "contract_preferences",
     "question": "For contracts: remote, hybrid or on-site?", "type": "choice",
     "options": ["Remote only", "Hybrid", "On-site is fine", "Any"], "required": False,
     "group": "Contract & freelance"},
]
CONTRACT_KEYS = ("open_to_contract", "min_day_rate", "day_rate_currency", "min_contract_months", "contract_entity",
                 "contract_remote")
BANK_BY_KEY = {b["key"]: b for b in BANK}
# the bank items are stored under a reserved key so a free question can never collide with one
_BK = "bank:"
PHONE = re.compile(r"\+\d(?:[ ()/-]*\d){7,14}")            # international: + and at most 15 digits

LANG_WORDS = ["english", "german", "french", "spanish", "italian", "portuguese", "dutch", "polish", "russian",
              "hebrew", "arabic", "turkish", "swedish", "norwegian", "danish", "finnish", "czech", "hungarian",
              "romanian", "greek", "ukrainian", "chinese", "mandarin", "japanese", "korean", "hindi"]


def _o(owner) -> str:
    return str(owner or "").strip().lower()


def bank(owner: str) -> list:
    """The questions of this account: a full member has more of them."""
    from . import members
    return BANK if members.member(owner) else [b for b in BANK if not b.get("member")]


def _item(b: dict, owner: str = "") -> dict:
    return {"key": b["key"], "question": b["question"].replace("{me}", _o(owner) or "your address"), "help": b.get("help", ""), "type": b.get("type", "text"),
            "options": list(b.get("options") or []), "required": bool(b.get("required")),
            "sensitive": bool(b.get("sensitive")), "section": b["section"], "group": b.get("group", "")}


# ------------------------------------------------------------------------------------- writing
def learn(owner: str, question: str, answer: str, source: str = "learned", scope: str = "global",
          confirmed: bool = False, key: str = "") -> tuple:
    """Store ONE answer. Idempotent: the same answer again only bumps `uses`. -> (stored: bool, why: str).
    A newer answer REPLACES an older one for the same question (he corrected it)."""
    owner, q, a = _o(owner), str(question or "").strip()[:400], str(answer or "").strip()[:4000]
    why = "" if key == _BK + "whatsapp" and PHONE.fullmatch(a) else refuse_reason(q, a)      # a German mobile number has 13 digits, as a card may have
    if not owner:
        why = "no owner"
    if why:
        return False, why
    k = key or _norm(q)
    scope = str(scope or "global")[:120]
    with _lock, _con() as c:
        r = c.execute("SELECT answer FROM answers WHERE owner=? AND key=? AND scope=?", (owner, k, scope)).fetchone()
        if r and r["answer"] == a:
            c.execute("UPDATE answers SET uses=uses+1, confirmed=MAX(confirmed,?) WHERE owner=? AND key=? AND scope=?",
                      (int(confirmed), owner, k, scope))
        else:
            c.execute("INSERT OR REPLACE INTO answers VALUES (?,?,?,?,?,?,?,?,?)",
                      (owner, k, scope, q, a, str(source)[:20], int(confirmed), 1 if not r else 2, time.time()))
        c.execute("DELETE FROM skipped WHERE owner=? AND key=?", (owner, k))
    if source in ("web", "telegram", "onboarding", "form", "learned"):
        for lang in _never_langs(q, a):
            add_rule(owner, "reject_language:" + lang, "%s: %s" % (q[:120], a[:200]))
    return True, ""


def _never_langs(question: str, answer: str) -> list:
    """'Never apply to jobs that need French' / 'I don't speak French' -> ['french']. Deterministic."""
    t = "%s %s" % (question or "", answer or "")
    if not re.search(r"(?i)\b(don'?t|do not|never|avoid|not speak|no)\b", t):
        return []
    out = []
    for w in LANG_WORDS:
        if w != "english" and re.search(r"(?i)\b%s\b" % w, t) and re.search(
                r"(?i)(apply|job|position|role|posting|speak|require)", t):
            out.append(w)
    return out


def add_rule(owner: str, kind: str, text: str = "") -> bool:
    owner, kind = _o(owner), str(kind or "").strip().lower()[:160]
    if not owner or not kind:
        return False
    with _lock, _con() as c:
        c.execute("INSERT OR REPLACE INTO rules VALUES (?,?,?,?)", (owner, kind, str(text or "")[:300], time.time()))
    return True


def answer_bank(owner: str, key: str, answer: str, source: str = "onboarding") -> tuple:
    b = BANK_BY_KEY.get(key)
    if not b:
        return False, "unknown question"
    a = str(answer or "").strip()
    if b.get("member") and b.get("options") and a not in b["options"]:
        return False, "please choose one of: " + " / ".join(b["options"])       # a consent is one of the offered words, never a guess
    if key == "whatsapp" and not PHONE.fullmatch(a):
        return False, "please write it with the country code, for example +49 151 2345678"
    if b.get("type") == "number":
        a = re.sub(r"[^\d.]", "", a) or a
    ok, why = learn(owner, b["question"], a, source=source, key=_BK + key)
    if ok and key == "languages_not_spoken":
        for lang in LANG_WORDS:
            if lang != "english" and re.search(r"(?i)\b%s\b" % lang, a):
                add_rule(owner, "reject_language:" + lang, "onboarding: " + a[:200])
    if ok and key == "never_apply":
        add_rule(owner, "avoid:" + _norm(a)[:120], a)
        for lang in LANG_WORDS:
            if lang != "english" and re.search(r"(?i)\b%s\b" % lang, a):
                add_rule(owner, "reject_language:" + lang, "onboarding: " + a[:200])
    return ok, why


def skip(owner: str, key: str) -> bool:
    b = BANK_BY_KEY.get(key)
    if not b or b.get("required"):
        return False
    with _lock, _con() as c:
        c.execute("INSERT OR REPLACE INTO skipped VALUES (?,?,?)", (_o(owner), key, time.time()))
    return True


def forget(owner: str, key: str) -> bool:
    k = _BK + key if key in BANK_BY_KEY else key
    with _lock, _con() as c:
        n = c.execute("DELETE FROM answers WHERE owner=? AND key=?", (_o(owner), k)).rowcount
        c.execute("DELETE FROM skipped WHERE owner=? AND key=?", (_o(owner), key))
    return n > 0


# ------------------------------------------------------------------------------------- reading
def _rows(owner: str) -> list:
    with _lock, _con() as c:
        return [dict(r) for r in c.execute("SELECT * FROM answers WHERE owner=? ORDER BY ts", (_o(owner),))]


def bank_answers(owner: str) -> dict:
    return {r["key"][len(_BK):]: r["answer"] for r in _rows(owner) if r["key"].startswith(_BK)}


def rules(owner: str) -> list:
    with _lock, _con() as c:
        return [{"kind": r["kind"], "text": r["text"], "ts": r["ts"]}
                for r in c.execute("SELECT * FROM rules WHERE owner=? ORDER BY ts", (_o(owner),))]


def _skipped(owner: str) -> set:
    with _lock, _con() as c:
        return {r["key"] for r in c.execute("SELECT key FROM skipped WHERE owner=?", (_o(owner),))}


def state(owner: str) -> dict:
    """The contract the Electronic chat renders (onboarding + 'what do you know about me')."""
    ba, sk = bank_answers(owner), _skipped(owner)
    mine = bank(owner)
    missing_req = [b for b in mine if b.get("required") and not ba.get(b["key"])]
    nxt = next((b for b in mine if not ba.get(b["key"]) and b["key"] not in sk), None)
    answers = []
    for r in _rows(owner):
        bk = r["key"][len(_BK):] if r["key"].startswith(_BK) else ""
        _grp = next((b.get("group", "") for b in BANK if b["key"] == bk), "") if bk else ""
        answers.append({"key": bk or r["key"], "question": r["question"].replace("{me}", _o(owner)), "answer": r["answer"],
                        "source": r["source"], "scope": r["scope"], "ts": r["ts"],
                        # the chat's review list groups by this: the bank's group, else what was LEARNED
                        "section": _grp or "Learned from your answers"})
    return {"complete": not missing_req, "answered": sum(1 for b in mine if ba.get(b["key"])),
            "total": len(mine), "missing_required": len(missing_req),
            "next": _item(nxt, owner) if nxt else None, "answers": answers, "rules": rules(owner)}


def complete(owner: str) -> bool:
    ba = bank_answers(owner)
    return all(ba.get(b["key"]) for b in bank(owner) if b.get("required"))


def learned_for_worker(owner: str) -> dict:
    """What the twin worker seeds into memory.sqlite + rules.json: every FREE answer (bank items go via
    the rendered candidate.md, which the engine's parsers read)."""
    ans = [{"question": r["question"], "answer": r["answer"], "scope": r["scope"], "source": r["source"],
            "confirmed": int(r["confirmed"] or 0), "ts": r["ts"]} for r in _rows(owner) if not r["key"].startswith(_BK)]
    return {"answers": ans, "rules": rules(owner)}


# ------------------------------------------------------------------------------------ candidate.md
def _q(v: str) -> str:
    v = str(v).replace("\n", " ").replace("#", "")
    return '"%s"' % v.replace('"', "'") if re.match(r"^[\d+]", v) or ":" in v else v


def _named(text: str, word: str) -> str:
    """'https://a.b/x https://a.b/y' -> 'Reference 1=https://a.b/x | Reference 2=https://a.b/y' (what truth._links reads). word '' = the address itself is the name."""
    us = re.findall(r"https://[^\s,;|\"<>#]+", str(text or ""))[:6]
    return " | ".join("%s=%s" % ("%s %d" % (word, i + 1) if word and len(us) > 1 else word or re.sub(r"^https://(www\.)?|/$", "", u), u) for i, u in enumerate(us))


def _lang_lines(spoken: str, not_spoken: str, rule_langs: list) -> list:
    out, seen = [], set()
    for part in re.split(r"[,;\n]+", spoken or ""):
        m = re.match(r"\s*([A-Za-z][A-Za-z ]{1,30}?)\s*[:\-(]\s*([A-Za-z0-9 +]{1,30})\)?\s*$", part)
        if m:
            name, lvl = m.group(1).strip().title(), m.group(2).strip()
        elif part.strip():
            name, lvl = part.strip().title()[:30], "Fluent"
        else:
            continue
        if name.lower() not in seen:
            seen.add(name.lower())
            out.append("- %s: %s" % (name, lvl))
    for lang in [w for w in LANG_WORDS if re.search(r"(?i)\b%s\b" % w, not_spoken or "")] + list(rule_langs):
        if lang not in seen and lang != "english":
            seen.add(lang)
            out.append("- %s: None" % lang.title())
    return out


def render_candidate_md(owner: str, email: str = "") -> str:
    """The user's candidate.md in the EXACT format the engine's parsers read (tests feed it through them)."""
    ba, owner = bank_answers(owner), _o(owner)
    g = lambda k: str(ba.get(k) or "").strip()                     # noqa: E731
    name = g("full_name")
    first, _, last = name.partition(" ")
    # national digits WITHOUT the trunk 0: forms put the country code in its own selector and reject "+49 0151"
    cc, nat = g("phone_country_code"), re.sub(r"\D", "", g("phone_national")).lstrip("0")
    if cc and not cc.startswith("+"):
        cc = "+" + re.sub(r"\D", "", cc)
    phone = (cc + nat) if nat else ""
    sal, cur, per = g("salary_expectation"), g("salary_currency"), g("salary_period") or "year"
    monthly = ""
    if per == "month" and re.sub(r"\D", "", sal):
        # the engine's salary rung (llm_driver._salary_answer) answers a YEARLY figure; keep THEIR month too
        monthly, sal, per = re.sub(r"\D", "", sal), str(int(re.sub(r"\D", "", sal)) * 12), "year"
    yes_auth = "No" if g("requires_visa_sponsorship") == "Yes" else ("Yes" if g("requires_visa_sponsorship") else "")
    sect = {
        "identity": [("full_name", name), ("first_name", first), ("last_name", last.strip()), ("gender", g("gender")),
                     ("linkedin", g("linkedin"))],
        "contact": [("email", g("email") or email or owner), ("phone", phone), ("phone_national", nat),
                    ("phone_country_code", cc), ("country", g("country")), ("phone_country", g("country")),
                    ("city", g("city")), ("city_query", g("city")), ("postal_code", g("postal_code")),
                    ("address_line", g("address_line"))],
        "work_authorization": [("citizenship", g("citizenship")), ("authorized_countries", g("authorized_countries")),
                               ("requires_visa_sponsorship", g("requires_visa_sponsorship")),
                               ("authorized_in_germany_eu", yes_auth), ("legally_authorized_to_work", yes_auth)],
        "us_presence": [("us_salary_expectation_usd", g("us_salary_expectation_usd"))],
        "logistics": [("salary_expectation", sal), ("salary_currency", cur), ("salary_period", per if sal else ""),
                      ("salary_monthly", monthly),
                      ("notice_period", g("notice_period")), ("willing_to_relocate", g("willing_to_relocate")),
                      ("remote_preference", g("remote_preference")), ("willing_to_travel_pct", g("willing_to_travel_pct")),
                      ("currently_employed", g("currently_employed"))],
        "eeo_voluntary": [("gender", g("gender")), ("race_ethnicity", g("race_ethnicity")),
                          ("hispanic_latino", g("hispanic_latino")), ("veteran_status", g("veteran_status")),
                          ("disability_status", g("disability_status"))],
        "links": [("linkedin", g("linkedin")), ("website", g("website"))],
        "contract_preferences": [(k, g(k)) for k in CONTRACT_KEYS],
        # what the scoring asks first (main._focus) and what truth.reach prints on the papers
        "job_focus": [("wants", g("jobs_wanted")), ("does_not_want", g("jobs_not_wanted"))],
        "letter_header": [("whatsapp_eu", g("whatsapp")), ("plain", "Yes" if g("whatsapp") else ""), ("portfolio", _named(g("website"), "")),
                          ("references", _named(g("reference_links"), "Reference")), ("certificates", _named(g("certificate_links"), "Certificate"))] if any(
                              g(k) for k in ("whatsapp", "reference_links", "certificate_links")) else [],
        # reason #1 of every top-5 cover letter (doclang.signature reads it); the portfolio itself lives in
        # the portfolio store, this only records that it was given
        "cover_letter": [("signature_reason", g("signature_reason"))],
        # LAST, so workday_wd.candidate_answers() (later sections win) and answer_ladder read these
        "screening_defaults": [
            ("gender", g("gender")), ("legal gender", g("gender")), ("pronoun", g("pronouns")), ("pronouns", g("pronouns")),
            ("race", g("race_ethnicity")), ("ethnicity", g("race_ethnicity")), ("race_ethnicity", g("race_ethnicity")),
            ("hispanic or latino", g("hispanic_latino")), ("hispanic_latino", g("hispanic_latino")),
            ("veteran status", g("veteran_status")), ("veteran_status", g("veteran_status")),
            ("protected veteran", g("veteran_status")),
            ("disability", g("disability_status")), ("disability_status", g("disability_status")),
            ("require sponsorship", g("requires_visa_sponsorship")), ("visa sponsorship", g("requires_visa_sponsorship")),
            ("requires_visa_sponsorship", g("requires_visa_sponsorship")),
            ("legally authorised to work", yes_auth), ("work authorisation", yes_auth),
            ("notice_period", g("notice_period")), ("willing_to_relocate", g("willing_to_relocate")),
            ("salary_expectation", sal), ("salary_currency", cur),
            ("salary_expectation_%s" % cur.lower(), sal if cur else ""),
            ("years_experience", g("years_experience")), ("current_title", g("current_title")),
            ("highest_education", g("highest_education")), ("certifications", g("certifications")),
            ("how_did_you_hear", g("how_did_you_hear")), ("how did you hear about us", g("how_did_you_hear")),
            ("relatives_working_at_employer", g("relatives_working_at_employer")),
            ("non_compete_restrictions", g("non_compete_restrictions")),
            # a form's "day rate" question is answered with HIS figure, never a model's
            ("day_rate", g("min_day_rate")), ("daily rate", g("min_day_rate")),
            ("day_rate_currency", g("day_rate_currency") if g("min_day_rate") else ""),
        ],
    }
    rl = rules(owner)
    rule_langs = [r["kind"].split(":", 1)[1] for r in rl if r["kind"].startswith("reject_language:")]
    out = ["# Candidate profile - %s" % (name or owner),
           "# WRITTEN BY jobhw.org FROM YOUR OWN ANSWERS (profiles.py). Every answer you give Electronic - in the",
           "# site chat, on Telegram, or on a form - is stored on the server and lands here. Edit it in the",
           "# Electronic chat; a model never invents a salary, a self-declaration or a password.", ""]
    for s in ("identity", "contact", "work_authorization", "us_presence", "logistics", "eeo_voluntary", "links",
              "contract_preferences", "job_focus", "letter_header", "cover_letter"):
        lines = ["- %s: %s" % (k, _q(v)) for k, v in sect[s] if str(v or "").strip()]
        if lines:
            out += ["## " + s] + lines + [""]
    out += ["## languages"] + _lang_lines(g("languages_spoken"), g("languages_not_spoken"), rule_langs) + [""]
    sr = [r for r in rl if r["kind"].startswith("avoid:") or r["kind"].startswith("reject_language:")]
    if sr:
        out += ["## standing_rules"] + ["- %s: %s" % (r["kind"].split(":", 1)[0], _q(r["kind"].split(":", 1)[1]))
                                         for r in sr] + [""]
    lines = ["- %s: %s" % (k, _q(v)) for k, v in sect["screening_defaults"] if str(v or "").strip()]
    out += ["## screening_defaults"] + lines + [""]
    learned = [r for r in _rows(owner) if not r["key"].startswith(_BK) and r["scope"] == "global"]
    out += ["## learned_answers",
            "# every answer given on Telegram, in the site chat or confirmed by a site. Format: - question :: answer"]
    out += ["- %s :: %s" % (r["question"].replace("\n", " ")[:200], r["answer"].replace("\n", " ")[:600]) for r in learned]
    return "\n".join(out) + "\n"


def contract_section(owner: str) -> str:
    """`## contract_preferences` from the bank alone ('' when nothing was answered). The qualifier appends it
    to a profile that has none (his own candidate.md is hand-written), so the bank is the one home."""
    ba = bank_answers(owner)
    lines = ["- %s: %s" % (k, _q(ba.get(k))) for k in CONTRACT_KEYS if str(ba.get(k) or "").strip()]
    return ("\n## contract_preferences\n" + "\n".join(lines) + "\n") if lines else ""


def reset(owner: str) -> dict:
    """START OVER (2026-12-15, his order for his test account: "reset the electronic candidate md ... so I can start
    it again from the moment where I see the electronic requesting the candidate md answers"). Every onboarding
    answer, learned answer, standing rule and skipped question of THIS owner is deleted; candidate.md is rendered
    from this store, so it is empty again and the onboarding asks from question 1. -> {answers, rules, skipped}."""
    o = _o(owner)
    if not o:
        return {"answers": 0, "rules": 0, "skipped": 0}
    with _lock, _con() as c:
        n = {t: c.execute("DELETE FROM %s WHERE owner=?" % t, (o,)).rowcount for t in ("answers", "rules", "skipped")}
    return n
