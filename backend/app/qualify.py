"""IS THIS JOB FOR HIM? - the autopilot's qualifier (2026-12-11).

Models ADVISE, deterministic code DECIDES (CLAUDE.md rule 4 / class 30). Three steps, cheapest first:

  1. TITLE VETO (no model, no money): a title that is plainly outside his field - creative, social
     media, admissions, nursing, oncology, sales-only, ... - is rejected on the spot. His example:
     "Project Manager (Creative & Social)" at Maker Lab is not for him.
  2. DOMAIN GATE (no model): the posting text must mention his field at least twice - cloud,
     security, network, infrastructure, IT, software, data, SaaS, telecom, ... A PM job with no
     technology in it is rejected without asking anyone.
  3. MODEL VOTE: up to three DIFFERENT vendors score 0-10 against his profile. One clear "no"
     (< SKIP_BELOW) ends it with one call; otherwise a second model; a third only when the two
     disagree. QUALIFIED = at least 2 models scored >= MIN_SCORE. Fewer than 2 answers (budget,
     outage) = HOLD - never applied on one model's word, never rejected on none.

Every verdict carries `why` (which rule, which scores), so the autopilot log can say why it skipped
a job, and his CRM never contains an application nobody can explain."""
from __future__ import annotations

import json
import os
import re

# THE VERDICT IS VERSIONED (2026-12-11): v1 rejected "Bank IT project manager, not cyber/cloud" for a
# man who ran a bank's OpenStack IaaS platform, a private bank's digital-asset platform and Cargill's
# payment integration. v2 judges against HIS PROJECT LIST; a model rejection made by an older version
# is re-judged on the next Start (autopilot.retryable).
QUALIFIER_V = 2
MIN_SCORE = int(os.getenv("AUTOPILOT_MIN_SCORE", "6"))
SKIP_BELOW = int(os.getenv("AUTOPILOT_SKIP_BELOW", "4"))
# the three answer roles in llm.py: three DIFFERENT vendors. CHEAPEST FIRST (the architecture
# doc's routing, adopted 2026-12-11): mistral-3-14B screens - most postings end after its single
# call - then deepseek, then kimi only on a split.
ROLES = ("answer2", "answer", "answer3")

# Titles that are not his field however the rest reads. Lowercase substrings; extend in one place.
TITLE_VETO = [
    "creative", "social media", "admissions", "nurse", "nursing", "oncology", "clinical",
    "pharma", "construction site", "civil engineer", "architecture firm", "interior", "fashion",
    "retail store", "restaurant", "hospitality", "teacher", "tutor", "driver", "warehouse",
    "copywriter", "graphic design", "event manager", "wedding", "real estate agent",
    "insurance agent", "accountant", "bookkeeper", "payroll", "recruiter", "talent acquisition",
    "legal counsel", "paralegal", "medical", "dental", "veterinary", "laboratory",
]
# His field. A posting must mention at least DOMAIN_MIN of these (whole-word-ish, lowercase).
DOMAIN = [
    "cloud", "aws", "azure", "gcp", "security", "cyber", "network", "sd-wan", "sase", "firewall",
    "infrastructure", "it ", " it", "information technology", "software", "saas", "data center",
    "datacenter", "telecom", "devops", "platform", "kubernetes", "migration", "erp", "crm",
    "digital transformation", "technology", "technical", "systems", "api", "integration",
    "cisco", "microsoft", "salesforce", "sap", "agile", "scrum", "infra",
    # from HIS PROJECT LIST (2026-12-11): a bank's IaaS, payment/treasury integration, digital assets
    "banking", "payments", "fintech", "core banking", "blockchain", "database", "oracle", "openstack",
]
DOMAIN_MIN = int(os.getenv("AUTOPILOT_DOMAIN_MIN", "1"))
# THE GATE ONLY JUDGES A POSTING IT COULD READ (2026-12-11). "mentions his field 1 time(s) (< 2)"
# rejected dozens of jobs whose scraped text was a few hundred characters of page chrome - absence
# of evidence is never a finding. Below this many characters the gate abstains and the models judge
# the title, the employer and whatever text there is.
DOMAIN_READ_MIN = int(os.getenv("AUTOPILOT_DOMAIN_READ_MIN", "1500"))


def title_veto(title: str) -> str:
    t = " %s " % str(title or "").lower()
    for w in TITLE_VETO:
        if w in t:
            return w
    return ""


def domain_hits(text: str) -> list:
    t = " %s " % re.sub(r"\s+", " ", str(text or "").lower())
    return sorted({w.strip() for w in DOMAIN if w in t})


def _vote_prompt(title: str, company: str, jd: str, profile: str) -> list:
    return [
        {"role": "system", "content":
         "You screen job postings for ONE candidate. Score how well the job fits what he has REALLY "
         "delivered - judge against his PROJECT LIST and CV below, not against a narrow keyword list. "
         "His field is technical/IT project and programme management in ANY industry: cloud, data centre, "
         "networks/SD-WAN, security, telecom, banking/payments IT, ERP, databases, migrations, edge/"
         "Kubernetes, digital transformation. If the role's work resembles a project he delivered, score "
         "6 or more even when the industry differs. "
         "Reply with ONLY a JSON object: {\"score\": <0-10 integer>, \"why\": \"<at most 8 words>\"}. "
         "`why` names what the role REALLY is, in plain words a busy person reads in one second, e.g. "
         "\"Construction site PM, not tech\", \"Clinical trials PM, not tech\", \"Marketing campaign PM, "
         "not tech\", \"Cloud migration PM - his field\". No scores, no hedging. "
         "10 = squarely his field and level; 0 = unrelated field. A technical, IT, digital, cloud, "
         "security, network, telecom, data or software project/programme role is HIS field in ANY "
         "industry (bank, energy, retail, public sector) and scores 6+. A project manager job whose "
         "work is marketing, events, clinical trials, construction sites or creative production is "
         "a 1-3. If the description is short or missing, judge the title and employer."},
        {"role": "user", "content":
         "CANDIDATE PROFILE AND PROJECT LIST:\n%s\n\nJOB: %s at %s\n\nJOB DESCRIPTION:\n%s"
         % (str(profile or "")[:14000], title, company, str(jd or "")[:9000])},
    ]


def parse_vote(text: str):
    """-> (score:int|None, why:str). Tolerates prose around the JSON; never invents a score."""
    m = re.search(r"\{.*\}", str(text or ""), re.S)
    if not m:
        return None, "no JSON in the answer"
    try:
        d = json.loads(m.group(0))
        s = int(round(float(d.get("score"))))
        if not 0 <= s <= 10:
            return None, "score out of range"
        return s, str(d.get("why") or "")[:240]
    except (ValueError, TypeError):
        return None, "unparseable score"


def decide(votes: list) -> dict:
    """votes: [(model, score|None, why)] -> the DETERMINISTIC verdict. PURE."""
    answered = [(m, s, w) for m, s, w in votes if s is not None]
    yes = [v for v in answered if v[1] >= MIN_SCORE]
    if len(yes) >= 2:
        return {"verdict": "qualified", "rule": "quorum: %d of %d models scored >= %d" % (len(yes), len(answered), MIN_SCORE)}
    if answered and answered[0][1] < SKIP_BELOW and len(answered) == 1:
        return {"verdict": "rejected", "rule": "first model scored %d (< %d) - one clear no ends it" % (answered[0][1], SKIP_BELOW)}
    no = [v for v in answered if v[1] < MIN_SCORE]
    if len(no) >= 2:
        return {"verdict": "rejected", "rule": "%d of %d models scored below %d" % (len(no), len(answered), MIN_SCORE)}
    if len(answered) < 2:
        return {"verdict": "hold", "rule": "only %d model(s) answered - not applied on one model's word" % len(answered)}
    return {"verdict": "hold", "rule": "no quorum"}


# THE "WHY" HE READS (2026-12-11, his words: "the why parameter is super bad - I need a small KISS
# explanation, e.g. 'This is a role of Construction Project Manager and not Tech'"). `why` is that one
# short line; the RULE that decided it (scores, thresholds) moves to `rule`, for the log.
def short_why(verdict: str, rule: str, votes: list, veto: str = "", no_tech: bool = False) -> str:
    """PURE. One plain sentence per verdict - the model's own <= 8 words when it gave them."""
    def clean(w):
        w = re.sub(r"\s+", " ", str(w or "")).strip().strip(".")
        return w[:80] if w and len(w.split()) <= 14 and not w.lower().startswith(("http", "unparse", "no json", "score out")) else ""
    if veto:
        return "%s role, not tech" % veto.capitalize()
    if no_tech:
        return "No tech in the posting - not his field"
    answered = [(m, s, w) for m, s, w in votes if s is not None]
    if verdict == "rejected":
        lows = sorted([v for v in answered if v[1] < MIN_SCORE], key=lambda v: v[1])
        w = next((clean(v[2]) for v in lows if clean(v[2])), "")
        return w or "Not his field (scored %s/10)" % "/".join(str(v[1]) for v in lows[:2])
    if verdict == "qualified":
        highs = sorted([v for v in answered if v[1] >= MIN_SCORE], key=lambda v: -v[1])
        w = next((clean(v[2]) for v in highs if clean(v[2])), "")
        return "Fits: " + (w or "his field (scored %s/10)" % "/".join(str(v[1]) for v in highs[:2]))
    if len(answered) < 2:
        return "Models unavailable - will retry"
    return "Models disagree - kept on hold"


async def qualify(title: str, company: str, jd: str, profile: str, ask=None) -> dict:
    """-> {verdict: qualified|rejected|hold, why, votes:[...], domain:[...]}. Never raises.
    `ask(role, messages) -> text` is the model seam (tests inject it; default = llm.complete)."""
    v = title_veto(title)
    if v:
        return {"verdict": "rejected", "why": short_why("rejected", "", [], veto=v),
                "rule": "title is outside his field ('%s')" % v, "votes": [], "domain": []}
    hits = domain_hits(" ".join([title or "", jd or ""]))
    if len(str(jd or "")) >= DOMAIN_READ_MIN and len(hits) < DOMAIN_MIN:
        return {"verdict": "rejected", "why": short_why("rejected", "", [], no_tech=True),
                "rule": "the posting mentions his field %d time(s) (< %d): %s"
                % (len(hits), DOMAIN_MIN, ", ".join(hits) or "none"), "votes": [], "domain": hits}
    if ask is None:
        from . import llm

        async def ask(role, messages):
            # kimi refuses any temperature but its own (the gateway names 0.6) - asking anyway is a 400
            t = 0.6 if role == "answer3" else 0.1
            return await llm.complete(role, messages, temperature=t, max_tokens=300)
    msgs = _vote_prompt(title, company, jd, profile)
    votes = []
    for role in ROLES:
        try:
            s, why = parse_vote(await ask(role, msgs))
        except Exception as e:
            s, why = None, "%s: %s" % (type(e).__name__, str(e)[:120])
        votes.append((role, s, why))
        if decide(votes)["verdict"] in ("qualified", "rejected"):
            break                                  # the cheapest decisive answer wins
    d = decide(votes)
    return {"verdict": d["verdict"], "why": short_why(d["verdict"], d["rule"], votes), "rule": d["rule"], "domain": hits, "qv": QUALIFIER_V,
            "votes": [{"model": m, "score": s, "why": w} for m, s, w in votes]}
