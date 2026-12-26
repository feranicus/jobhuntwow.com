"""lessons.py - Electronic LEARNS from every job he rejects, with his reason.

2026-12-20, his words: "jobhw.org needs to learn based on rejection reasons and not to classify those kind
of jobs next time as suitable. For example I do not know SAP and it's a consultant again (low pay)".

Every rejection he gives a reason for (Pipeline -> Rejected, 'I rejected it myself', the chat, Telegram) is
stored here, per account, ONE home. The qualifier then uses it twice:

  1. CODE (deterministic, before any model): a skill he says he does NOT have ("I do not know SAP",
     "no Salesforce experience") becomes an AVOID TERM - but only when that word was really in the job he
     rejected (title or posting), so a stray word in a sentence never becomes a rule. A new job whose
     TITLE carries an avoid term is rejected with his own words: "Like a job you rejected: ...".
     Title only: "integrates with SAP" in a cloud PM posting must not kill it.
  2. THE MODELS: his last rejections, with his reasons, are put in front of every scoring model as
     "his own rejections OVERRIDE the calibration" - the jobs that RESEMBLE them score low. Models advise;
     decide() still needs two of them to agree (CLAUDE.md: the LLM assists, code decides).

What is NOT a lesson: the EMPLOYER's no ("they rejected me", "no answer for a month") - that says nothing
about whether the job fits him - and a rejection with no reason. He can see and forget every lesson.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time

_lock = threading.Lock()
PROMPT_MAX = int(os.environ.get("JHW_LESSONS_IN_PROMPT", "25"))

# the employer's answer, not his judgement of fit
EMPLOYER_OUTCOME = re.compile(
    r"(?i)\b(employer|recruiter|they|company|hr)\b.{0,30}\b(reject|declin|turn(ed)? me down|said no|ghost)|"
    r"\brejected me\b|\bno (answer|reply|response|feedback)\b|\bghost(ed|ing)?\b|\b(position|role|job) "
    r"(was |is |got )?(filled|closed|cancel+ed|withdrawn|on hold)\b|\bnot selected\b|\bdid not get\b")
# the same words as whyno.GONE (a test keeps them equal); written here so that this file runs alone
_GONE = (r"(?i)^\W*no (such )?(job|position|posting|vacancy)\W*(any ?(more|longer).*|there.*|found.*)?$|\bno\s?(longer|logner|more)\b[^.]{0,20}\b(exist\w*|present|available|open|there|online|active|valid)|"
         r"\b(does|do|did)\s?(not|n'?t) exist|\bexpired\b|\b404\b|\b(dead|broken) link\b|\b(job|position|posting|vacancy|link)\b[^.]{0,15}\b(closed|removed|gone|taken down|deleted|offline)\b")
# "I do not know SAP", "don't know SAP", "no SAP experience", "never worked with Salesforce", "can't do Java"
_NEG = re.compile(
    r"(?i)\b(?:do\s*n[o']?t|don'?t|dont|never|cannot|can'?t|no|without)\s+(?:really\s+|even\s+)?"
    r"(?:know|knowing|use|used|using|speak|work(?:ed)?\s+with|worked\s+in|have(?:\s+any)?(?:\s+experience\s+(?:with|in))?|"
    r"do|touch(?:ed)?)?\s*(?:any\s+)?([A-Za-z][\w/+.#-]{1,24})")
_ACRONYM = re.compile(r"\b([A-Z][A-Z0-9/+.#-]{1,9})\b")
STOP = set("""reason reasons idea experience interest interested time field way longer more the a an it its
this that these those i me my we you they he she one job jobs role roles position positions work thing things
fit match sense chance clue thanks please way never really even any some all such kind sort type level
skills skill background knowledge""".split())
GENERIC_CAPS = {"IT", "PM", "HR", "OK", "US", "EU", "UK", "IS", "NO", "AI", "I", "A", "TO", "OR", "AND", "THE",
                "MY", "ME", "WE", "DE", "BE", "SO", "IN", "AT", "ON", "IF", "AS", "BY", "MFD", "M", "F", "D",
                "W", "GMBH", "AG", "LLC", "LTD", "INC", "CTO", "CIO", "VP", "TPM", "PMO", "B2B"}
LANGS = {"french", "german", "spanish", "italian", "dutch", "polish", "hebrew", "russian", "english",
         "portuguese", "swedish", "danish", "norwegian", "finnish", "czech", "japanese", "chinese"}


def db_path() -> str:
    p = os.getenv("JHW_LESSONS_DB", "")
    if p:
        return p
    from . import autopilot as _ap
    return os.path.join(os.path.dirname(_ap.db_path()) or ".", "lessons.sqlite")


_SEEN: list = []     # the last connections handed out - the selftest proves each one is really CLOSED


class _con:
    """A connection that is COMMITTED AND CLOSED on exit. `with sqlite3.connect(...)` only commits: the file stays
    open, and on Windows an open SQLite file cannot be deleted - his ship failed exactly there (2026-12-20,
    TemporaryDirectory cleanup -> PermissionError -> the selftest exited non-zero on his PC, green on Linux)."""

    def __enter__(self):
        os.makedirs(os.path.dirname(db_path()) or ".", exist_ok=True)
        self.c = sqlite3.connect(db_path(), timeout=30)
        _SEEN[:] = (_SEEN + [self.c])[-20:]
        self.c.row_factory = sqlite3.Row
        self.c.execute("CREATE TABLE IF NOT EXISTS lessons(owner TEXT, key TEXT, title TEXT, company TEXT, "
                       "reason TEXT, terms TEXT, via TEXT, ts REAL, PRIMARY KEY(owner, key))")
        return self.c

    def __exit__(self, et, ev, tb):
        try:
            if et is None:
                self.c.commit()
        finally:
            self.c.close()
        return False


def _norm(s) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(s or "").lower()))


def _has_word(term: str, text: str) -> bool:
    return bool(re.search(r"(?<![\w])%s(?![\w])" % re.escape(term.lower()), str(text or "").lower()))


def is_fit_reason(reason: str) -> bool:
    """A reason about the JOB (teachable), not the employer's answer and not empty."""
    r = str(reason or "").strip()
    from_gone = __import__("re").search(_GONE, r)       # "No Job" = the posting was offline: it taught the models that good project jobs do not fit him
    return len(r) >= 3 and not from_gone and not EMPLOYER_OUTCOME.search(r)


def avoid_terms(reason: str, title: str, jd: str = "") -> list:
    """The skills his reason says he does NOT have, kept only when the rejected job really named them."""
    seen, out = set(), []
    cands = [m.group(1) for m in _NEG.finditer(str(reason or ""))]
    cands += [m.group(1) for m in _ACRONYM.finditer(str(reason or ""))]          # 'SAP - not my thing'
    for t in cands:
        t = t.strip(".,;:!?/-")
        k = t.lower()
        if len(k) < 2 or k in STOP or k in LANGS or t.upper() in GENERIC_CAPS or k in seen:
            continue
        if not (_has_word(k, title) or _has_word(k, jd)):
            continue                                       # a word that was not in the job is no lesson
        seen.add(k)
        out.append(k)
    return out[:4]


def record(owner: str, title: str, company: str, reason: str, jd: str = "", via: str = "") -> dict:
    """-> {stored, terms, why}. Never raises."""
    owner = str(owner or "").strip().lower()
    reason = re.sub(r"\s+", " ", str(reason or "")).strip()[:200]
    if not owner or not str(title or "").strip():
        return {"stored": False, "terms": [], "why": "no account or no job title"}
    if not is_fit_reason(reason):
        return {"stored": False, "terms": [], "why": "no reason, or the reason is the employer's answer - nothing to learn"}
    terms = avoid_terms(reason, title, jd)
    key = "%s|%s" % (_norm(title), _norm(company))
    try:
        with _lock, _con() as c:
            c.execute("INSERT OR REPLACE INTO lessons VALUES (?,?,?,?,?,?,?,?)",
                      (owner, key, str(title)[:200], str(company or "")[:120], reason, json.dumps(terms), via, time.time()))
    except Exception as e:
        print(json.dumps({"evt": "lesson_unwritable", "err": "%s: %s" % (type(e).__name__, str(e)[:120])}), flush=True)
        return {"stored": False, "terms": terms, "why": "the lesson store could not be written"}
    print(json.dumps({"evt": "lesson_learned", "owner": owner, "terms": terms, "via": via, "ts": time.time(),
                      "service": "jhw-web"}), flush=True)
    return {"stored": True, "terms": terms, "why": ""}


def list_for(owner: str, limit: int = 500) -> list:
    try:
        with _lock, _con() as c:
            rows = c.execute("SELECT * FROM lessons WHERE owner=? ORDER BY ts DESC LIMIT ?",
                             (str(owner or "").lower(), int(limit))).fetchall()
    except Exception:
        return []
    return [dict(key=r["key"], title=r["title"], company=r["company"], reason=r["reason"],
                 terms=json.loads(r["terms"] or "[]"), via=r["via"], ts=r["ts"]) for r in rows]


def forget(owner: str, key: str) -> bool:
    with _lock, _con() as c:
        return c.execute("DELETE FROM lessons WHERE owner=? AND key=?", (str(owner or "").lower(), str(key))).rowcount > 0


def for_owner(owner: str) -> dict:
    """What the qualifier needs: {'avoid': [(term, reason, title)], 'block': prompt text}. Never raises."""
    rows = [r for r in list_for(owner) if is_fit_reason(r["reason"])]        # also the ones stored before 26 Dec
    rules, seen = [], {}
    try:
        from . import whyno as _w
        rules, seen = _w.rules_for(owner), _w.evidence_for(owner)
    except ImportError:
        pass                                                   # run alone
    for r in rows:
        r["evidence"] = seen.get(str(r["title"]).lower(), "")
    avoid = [(t, r["reason"], r["title"]) for r in rows for t in r["terms"]]
    return {"avoid": avoid, "block": prompt_block(rows[:PROMPT_MAX]), **({"rules": rules} if rules else {})}


def prompt_block(rows: list) -> str:
    if not rows:
        return ""
    lines = ["- %s%s: \"%s\"%s" % (r["title"], (" at " + r["company"]) if r.get("company") else "", r["reason"],
                                     (" - the posting said: \"%s\"" % r["evidence"]) if r.get("evidence") else "") for r in rows]
    return ("\n\nHIS OWN REJECTIONS - he turned these jobs down himself, in his words. They OVERRIDE the "
            "calibration above: a posting that resembles one of them FOR THE SAME REASON (the same skill he "
            "lacks, the same kind of role, the same problem) scores 3 or lower, and `why` says which. A "
            "posting that only shares an industry or a word with them is judged on its own.\n" + "\n".join(lines))


def title_reason(lessons: dict | None, title: str, location: str = "") -> str:
    """The deterministic half: his avoid term in the new job's TITLE, or a rule of the daily study (whyno.py) -> his own words, else ''."""
    if (lessons or {}).get("rules"):
        from . import whyno as _w
        why = _w.rule_reason(lessons["rules"], title, location)
        if why:
            return why
    for term, reason, was in (lessons or {}).get("avoid") or []:
        if _has_word(term, title):
            return ("Like a job you rejected (%s): %s" % (term.upper() if len(term) <= 5 else term, reason))[:160]
    return ""


def selftest() -> int:
    import tempfile
    fails = []

    def ck(c, m, d=""):
        print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:150]) if d != "" else ""))
        if not c:
            fails.append(m)

    T = "Managing Consultant SAP S/4HANA Utilities (IS-U) (m/f/d)"
    ck(avoid_terms("Too Technical position and I do not know SAP", T) == ["sap"],
       "his Nagarro reason -> SAP, and NOT 'technical' or 'position'", avoid_terms("Too Technical position and I do not know SAP", T))
    ck(avoid_terms("no Salesforce experience", "Salesforce Delivery Lead") == ["salesforce"], "'no X experience'")
    ck(avoid_terms("never worked with Kubernetes", "Platform PM", "you run Kubernetes clusters") == ["kubernetes"],
       "a term found in the POSTING counts too")
    ck(avoid_terms("I do not know SAP", "Cloud Programme Manager", "") == [], "a word the rejected job never named is no lesson")
    ck(avoid_terms("Not my field", T) == [] and avoid_terms("too junior", "Junior PM") == [], "a reason with no skill named teaches only the models")
    ck(avoid_terms("not an IT role, I am not a PM for HR", "IT PM HR") == [], "generic capitals (IT, PM, HR) never become rules")
    ck(avoid_terms("I don't speak French", "Chef de projet French") == [], "languages are the standing rules' job, not this")
    ck(not is_fit_reason("The employer rejected me") and not is_fit_reason("no answer for a month")
       and not is_fit_reason("position filled") and not is_fit_reason(""), "the employer's no is not a lesson")
    ck(is_fit_reason("Too Technical position and I do not know SAP") and is_fit_reason("consultant again, low pay"),
       "his reasons ARE lessons")
    with tempfile.TemporaryDirectory() as d:
        os.environ["JHW_LESSONS_DB"] = os.path.join(d, "l.sqlite")
        r = record("Me@x.org", T, "Nagarro", "Too Technical position and I do not know SAP", via="Pipeline")
        ck(r["stored"] and r["terms"] == ["sap"], "the rejection is stored with its avoid term", r)
        ck(not record("me@x.org", "PM", "Acme", "The employer rejected me")["stored"], "...and an employer's no is not")
        L = for_owner("me@x.org")
        ck(title_reason(L, "SAP S/4HANA Programme Lead").startswith("Like a job you rejected (SAP)"),
           "a new SAP title is rejected in his words", title_reason(L, "SAP S/4HANA Programme Lead"))
        ck(title_reason(L, "Cloud Migration PM") == "" and title_reason(L, "Sapient Delivery PM") == "",
           "a title without the WORD sap is not touched (Sapient is not SAP)")
        ck("I do not know SAP" in L["block"] and "OVERRIDE" in L["block"], "the models are shown his words")
        ck(for_owner("other@x.org") == {"avoid": [], "block": ""}, "another account learns nothing from his")
        record("me@x.org", T, "Nagarro", "Too technical, I do not know SAP and it is consultant again")
        ck(len(list_for("me@x.org")) == 1, "the same job rejected twice is ONE lesson, the newer reason")
        ck(forget("me@x.org", list_for("me@x.org")[0]["key"]) and for_owner("me@x.org")["avoid"] == [], "he can forget a lesson")
        def _closed(c):
            try:
                c.execute("SELECT 1")
                return False
            except sqlite3.ProgrammingError:
                return True
        ck(_SEEN and all(_closed(c) for c in _SEEN), "every connection is CLOSED (Windows cannot delete an open SQLite file)")
        os.remove(os.environ["JHW_LESSONS_DB"])            # what TemporaryDirectory does on his PC
        os.environ.pop("JHW_LESSONS_DB", None)
    print("lessons selftest: %d failure(s)" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    import sys
    sys.exit(selftest())
