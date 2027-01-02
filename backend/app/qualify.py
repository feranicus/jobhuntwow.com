"""IS THIS JOB FOR HIM? - the autopilot's qualifier (2026-12-11).

Models ADVISE, deterministic code DECIDES (CLAUDE.md rule 4 / class 30). Three steps, cheapest first:

  1. TITLE VETO (no model, no money): a title that is plainly outside his field - creative, social
     media, admissions, nursing, oncology, sales-only, ... - is rejected on the spot. His example:
     "Project Manager (Creative & Social)" at Maker Lab is not for him.
  2. DOMAIN GATE (no model): the posting text must mention his field at least twice - cloud,
     security, network, infrastructure, IT, software, data, SaaS, telecom, ... A PM job with no
     technology in it is rejected without asking anyone.
  3. MODEL VOTE: up to three DIFFERENT vendors score 0-10 against his profile AND HIS PROJECT
     LIST, strongest first (deepseek, then mistral, kimi only on a split). NO MODEL REJECTS ALONE
     (v3): rejected = 2 models below the bar; QUALIFIED = 2 models at or above it. The bar is
     MIN_SCORE, or TECH_MIN_SCORE when the title names technology. Fewer than 2 answers (budget,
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
QUALIFIER_V = 4          # 28 Dec 2026: the roles he named (wanted.py) and telecom count as his field
# v3 (2026-12-12, the night run: 137 jobs, 116 rejected, 0 applied). 13 of the rejections were ONE
# mistral-3-14B call deciding alone ("one clear no ends it"), and that model called "Software dev PM",
# "Generic IT project manager", "Finance/SAP procurement PM" and "French government IT project"
# NOT TECH. A 14B model is a pre-filter, never a judge: v3 asks deepseek FIRST, a rejection needs TWO
# models, and a title that names technology lowers the bar instead of meeting the same wall.
MIN_SCORE = int(os.getenv("AUTOPILOT_MIN_SCORE", "6"))
SKIP_BELOW = int(os.getenv("AUTOPILOT_SKIP_BELOW", "4"))
# the three answer roles in llm.py: three DIFFERENT vendors. CHEAPEST FIRST (the architecture
# doc's routing, adopted 2026-12-11): mistral-3-14B screens - most postings end after its single
# call - then deepseek, then kimi only on a split.
# DOCTRINE REWRITTEN 2026-12-12 (class 15). It was ("answer2", "answer", "answer3"): CHEAPEST FIRST,
# so mistral-3-14B screened every posting and its single low score ended the job. Measured that night:
# every one-call rejection took ~1 s, i.e. mistral alone, and several were plainly his field.
# Now the strongest instruct model judges first; mistral is the second opinion; kimi breaks a tie.
# THE DEAREST ONE LAST (28 Dec 2026, "how to minimize the cost?"): Jev, deepseek and mistral settle most jobs; on a split nemotron is asked, then kimi,
# whose vote costs about three times as much ($0.95 / $4.00 per million against $0.30 / $0.65).
ROLES = ("answer", "answer2", "fast2", "answer3")
QUIET = ("answer", "answer3", "fast2")                     # these think first; mistral-3-14B does not

# Titles that are not his field however the rest reads. Lowercase substrings; extend in one place.
TITLE_VETO = [
    "creative", "social media", "admissions", "nurse", "nursing", "oncology", "clinical",
    "pharma", "construction site", "civil engineer", "architecture firm", "interior", "fashion",
    "retail store", "restaurant", "hospitality", "teacher", "tutor", "driver", "warehouse",
    "copywriter", "graphic design", "event manager", "wedding", "real estate agent",
    "insurance agent", "accountant", "bookkeeper", "payroll", "recruiter", "talent acquisition",
    "legal counsel", "paralegal", "medical", "dental", "veterinary", "laboratory",
]
# MEASURED 2026-12-12: every one of these titles was rejected by the models anyway - a title veto says
# so in 0 ms and costs nothing. SOFT: a title that ALSO names technology ("Data Center Construction
# PM", "Marketing Technology Platform PM") is not vetoed - it goes to the models.
SOFT_VETO = [
    "marketing", "construction", "electrical", "switchgear", "wind farm", "solar farm", "campaign",
    "brand manager", "chef de cuisine", "cooking", "culinary", "facility", "facilities", "employer branding",
    "instructional design", "distribution manager",
]
# A TITLE THAT NAMES TECHNOLOGY. For these the models' bar is TECH_MIN_SCORE, not MIN_SCORE: a
# "Chef de projet Infra" or an "IT Project Manager" is his field before anyone reads the posting.
TECH_TITLE = re.compile(
    r"\b(it|ict|tech|technical|technology|software|cloud|infra|infrastructure|network|security|cyber|"
    r"data|digital|platform|systems?|sap|erp|crm|devops|telecom|saas|migration|integration|"
    r"ftth|fttx|glasfaser|fib(er|re)|telekommunikation|innovation|informatique|si|dsi|edv|informatik|digitali[sz]ation|transformation num[eé]rique)\b", re.I)
TECH_MIN_SCORE = int(os.getenv("AUTOPILOT_TECH_MIN_SCORE", "5"))
# A CONTRACT IS SCORED ON ITS OWN TRACK (2026-12-18). An agency places a contractor for a SPECIFIC
# delivery from day one, so the bar does not drop for a technical title: it is the contract bar.
CONTRACT_MIN_SCORE = int(os.getenv("AUTOPILOT_CONTRACT_MIN_SCORE", "6"))
NA_RUBRIC = (
    " THIS IS A %s JOB. He lives in Germany and works as a freelancer on a B2B contract through his Delaware "
    "company CyberGod LLC (since 2019), covers US/Canadian working hours and needs no visa. He has worked for AWS, "
    "Red Hat and NetApp. Score whether THIS role can be done that way: remote or contractor-friendly work scores "
    "on its fit as usual; a role that needs physical presence, US/Canadian residence or employment status, or a "
    "clearance scores 0-2.")
# How a contract desk (Hays, Robert Walters, Michael Page, GULP) screens a contractor - the rubric the
# models get INSTEAD of a permanent hire's, so the two tracks are judged by different questions.
CONTRACT_RUBRIC = (
    " THIS IS A CONTRACT / FREELANCE ENGAGEMENT, not a permanent hire: score it the way a contract desk "
    "(Hays, Robert Walters, Michael Page) screens a contractor. What counts: (1) a HANDS-ON match between the "
    "deliverable and the stack/tools/methods named and projects he has actually delivered; (2) recency - "
    "comparable work in his last few projects; (3) he can deliver from DAY ONE without ramp-up; (4) seniority "
    "fits the scope (a programme lead is not a coordinator). What does NOT count: career growth, culture, "
    "benefits, 'potential'. A contract that needs a specific skill he has delivered scores 7+; one that needs "
    "a core skill he has never used scores 3 or less, however good the title sounds. Never comment on the rate.")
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


# HIS LEVEL (2026-12-13: "I'm not Junior I'm Senior and even principal, always skip junior jobs for me").
LEVEL_VETO = re.compile(r"\b(junior|jr\.?|intern|internship|werkstudent(in)?|working student|trainee|praktikum|"
                        r"praktikant(in)?|apprentice(ship)?|graduate program|entry[- ]level|stagiaire|alternance|"
                        r"berufseinsteiger)\b", re.I)


def title_veto(title: str) -> str:
    if LEVEL_VETO.search(str(title or "")):
        return "level:" + LEVEL_VETO.search(str(title or "")).group(1).lower()
    t = " %s " % str(title or "").lower()
    for w in TITLE_VETO:
        if w in t:
            return w
    if not TECH_TITLE.search(str(title or "")):
        for w in SOFT_VETO:
            if w in t:
                return w
    return ""


# ANOTHER PROFESSION, SAID BY THE TITLE (28 Dec 2026, his page: "Family Services Representative", "Benefits Intake Specialist", "FP&A ... Partner" waited for paid models). His account only.
# A title that also names technology or a role he wants (project, programme, director, presales ...) is never judged here: the models read it.
OTHER_JOB = re.compile(
    r"\b(customer (service|care|support)( (executive|representative|rep|agent|associate|specialist|advisor))?|family services|benefits? (intake|specialist|advisor)|intake specialist|client onboarding|call cent(er|re)|"
    r"kundenservice|kundenberater(in)?|kundenbetreuer(in)?|sachbearbeiter(in)?|b\u00fcrokauf\w+|"
    r"(content|communications?|community|brand|editorial|pr) (manager|specialist|lead|coordinator|director|writer|editor|creator|strategist)|video editor|copy ?writer|translator|\u00fcbersetzer(in)?|"
    r"fp&a|financial analyst|accounts? (payable|receivable)|tax (manager|specialist|advisor)|auditor|controller|buchhalter(in)?|steuerfach\w+|underwriter|claims (adjuster|examiner|specialist)|"
    r"radiologist|physician|pharmacist|therapist|psychologist|dietitian|caregiver|pflege(fach)?\w*|account manager special care|clinical research|"
    r"virtual assistant|executive assistant|administrative assistant|receptionist|data entry|cashier|store manager|barista|cook|cleaner|janitor|truck|forklift|welder|plumber|carpenter|hvac|"
    r"attorney|lawyer|rechtsanwalt|rechtsanw\u00e4ltin|insurance (agent|sales)|life insurance|loan officer|mortgage)\b", re.I)


def other_job(title: str) -> str:
    from . import lowpay as _lp
    m = OTHER_JOB.search(str(title or ""))
    return m.group(0).lower() if m and not TECH_TITLE.search(str(title or "")) and not _lp.WANTED.search(str(title or "")) else ""


def domain_hits(text: str) -> list:
    t = " %s " % re.sub(r"\s+", " ", str(text or "").lower())
    return sorted({w.strip() for w in DOMAIN if w in t})


LANGUAGE_SURE = 0.75
OWN_FIELD = (
    "You screen job postings for ONE candidate. Judge against the CV, the projects and the words about the jobs they want below, nothing else. "
    "Reply with ONLY a JSON object: {\"score\": <0-10 integer>, \"why\": \"<at most 8 words>\"}. `why` says in plain words what the role REALLY is and whether it fits. No scores, no hedging. "
    "10 = exactly the kind of job they want and have done, at their level; 6 = they can do it and it is close to what they want; 3 or lower = another field, another level, or a job they do not want. "
    "If the description is short or missing, judge the title and employer. THE JOBS THEY WANT: %s.")


def _about(msgs: list, text: str) -> None:
    """What is true for THIS job only stands behind the candidate's profile. The beginning of the prompt is then the same for every job, and DigitalOcean
    charges a repeated beginning 2 to 20 % of the price (docs, "Structure Prompts for Cache Hits", read 28 Dec 2026)."""
    c = msgs[1]["content"]
    m = re.search(r"\n\nJOB: [^\n]* at [^\n]*\n\nJOB DESCRIPTION:\n", c)
    k = m.start() if m else len(c)
    msgs[1]["content"] = c[:k] + "\n\n" + text.strip() + c[k:]


def _vote_prompt(title: str, company: str, jd: str, profile: str, eng: dict | None = None, own: dict | None = None) -> list:
    contract = (eng or {}).get("group") == "contract"
    m = _vote_prompt_base(title, company, jd, profile)
    if own:                                   # somebody else's field and history are never told about a member
        m[0]["content"] = OWN_FIELD % (", ".join(own.get("wants") or []) or "see the profile")
    if contract:
        from . import engagement as _e
        _about(m, "%s\nENGAGEMENT (read by code from the posting): %s" % (CONTRACT_RUBRIC.strip(), _e.summary(eng) or "contract"))
    return m


def _vote_prompt_base(title: str, company: str, jd: str, profile: str) -> list:
    return [
        {"role": "system", "content":
         "You screen job postings for ONE candidate. Score how well the job fits what he has REALLY "
         "delivered - judge against his PROJECT LIST and CV below, not against a narrow keyword list. "
         "His field is technical/IT project and programme management in ANY industry: cloud, data centre, "
         "networks/SD-WAN, security, telecom (fibre and FTTH rollout, DWDM, ISP and carrier networks: he worked for four carriers and vendors), banking/payments IT, ERP, databases, migrations, edge/"
         "Kubernetes, digital transformation. If the role's work resembles a project he delivered, score "
         "6 or more even when the industry differs. "
         "Reply with ONLY a JSON object: {\"score\": <0-10 integer>, \"why\": \"<at most 8 words>\"}. "
         "`why` names what the role REALLY is, in plain words a busy person reads in one second, e.g. "
         "\"Construction site PM, not tech\", \"Clinical trials PM, not tech\", \"Marketing campaign PM, "
         "not tech\", \"Cloud migration PM - his field\". No scores, no hedging. "
         "10 = squarely his field and level; 0 = unrelated field. A technical, IT, digital, cloud, "
         "security, network, telecom, data or software project/programme role is HIS field in ANY "
         "industry (bank, energy, retail, public sector) and scores 6+. He is NOT limited to "
         "infrastructure or cyber: calibrate with these - IT project manager 8; IT infrastructure PM 9; "
         "software development / delivery PM 7; SAP / ERP / CRM rollout PM 7; banking or payments IT "
         "PM 8; data / AI / automation PM 6; public-sector IT PM 7; digital transformation PM 6. "
         "A project manager job whose work is marketing, events, clinical trials, construction sites, "
         "electrical/power hardware or creative production is a 1-3; building a TELECOM network is his field, not construction. If the description is short or "
         "missing, judge the title and employer."},
        {"role": "user", "content":
         "CANDIDATE PROFILE AND PROJECT LIST:\n%s\n\nJOB: %s at %s\n\nJOB DESCRIPTION:\n%s"
         % (str(profile or "")[:14000], title, company, str(jd or "")[:9000])},
    ]


# WHAT IS NO REASON (1 Jan 2027). He asked why Buildots was a "construction site PM": it sells AI software and the job is its rollout. All 46 scores of that hour read one by
# one: "but Israel" (he lives and searches there), "not telecom/AI" for an IT job (his wishes are a list, one is enough), 0 points for a page without text, the customer's trade taken for the job.
FAIR = ("\n\nLAST, AND ABOVE EVERYTHING: (1) Judge the WORK, not who buys it. A company that sells software, AI, SaaS or IT to builders, banks, hospitals or factories is a tech company, and its project, "
        "delivery, implementation or onboarding manager is an IT project manager: 7. Only a manager who builds the building or the machine is 'construction' or 'hardware'. (2) The jobs he wants are a LIST, ONE is enough: "
        "never lower a software, ERP, CRM, SaaS, data or IT project, programme, PMO or delivery role because it is not telecom, cloud or AI. (3) Israel is his home market and he speaks Hebrew: the place, Hebrew, work "
        "at the office in Israel, or a guess about pay there is never a minus. (4) No text, or only a menu: score the title and the employer, never 0.")
FAIR_ANY = ("\n\nLAST, AND ABOVE EVERYTHING: (1) Judge the WORK, not the trade of the company's customers. (2) The jobs they want are a LIST, ONE is enough: never lower a job because it is not one of the others. "
            "(3) The place of a job is no minus here; places they refuse are handled elsewhere. (4) No text, or only a menu: score the title and the employer, never 0.")
NO_TEXT = re.compile(r"no (?:job )?(?:description|open position|detail)|description (?:is )?missing|(?:job|posting|position) (?:is )?(?:unavailable|not available|missing)", re.I)
NO_REASON = re.compile(r"\bbut israel\b|\bisrael[- ](?:only|based)\b|not his location|\bhebrew (?:role|required|needed)\b", re.I)
UNREAD = "The page of the job could not be read - not judged"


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


def settle(votes: list, tech_title: bool = False, bar: int | None = None) -> dict:
    """PURE. Every model was asked and it is still one against one: the average decides, never "on hold" (28 Dec 2026, his words: "those shouldn't happen at all"). {} when fewer than two answered: then nobody decided anything."""
    if bar is None:
        bar = TECH_MIN_SCORE if tech_title else MIN_SCORE
    s = [x for _, x, _ in votes if x is not None]
    if len(s) < 2:
        return {}
    avg = sum(s) / len(s)
    return {"verdict": "qualified" if avg >= bar else "rejected", "rule": "a tie: the average of %d models is %.1f, the bar is %d" % (len(s), avg, bar)}


def decide(votes: list, tech_title: bool = False, bar: int | None = None) -> dict:
    """votes: [(model, score|None, why)] -> the DETERMINISTIC verdict. PURE.
    NO MODEL REJECTS ALONE (v3): a rejection needs two models below the bar. A title that names
    technology uses TECH_MIN_SCORE as the bar."""
    if bar is None:
        bar = TECH_MIN_SCORE if tech_title else MIN_SCORE
    answered = [(m, s, w) for m, s, w in votes if s is not None]
    yes = [v for v in answered if v[1] >= bar]
    if len(yes) >= 2:
        return {"verdict": "qualified", "rule": "quorum: %d of %d models scored >= %d%s" % (
            len(yes), len(answered), bar, " (technical title)" if tech_title else "")}
    no = [v for v in answered if v[1] < bar]
    if len(no) >= 2:
        return {"verdict": "rejected", "rule": "%d of %d models scored below %d%s" % (
            len(no), len(answered), bar, " (technical title)" if tech_title else "")}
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
    if veto and veto.startswith("level:"):
        return "%s role - he is senior/principal" % veto[6:].capitalize()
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


ALLOWANCE_HOLD = "AI allowance reached - continues by itself"
# holds that are about OUR capacity, not the job: re-queued by themselves (autopilot.claim)
RETRY_ITSELF = ("Models unavailable", "Models disagree", ALLOWANCE_HOLD)      # "disagree" is not a verdict any more: the old ones are scored again


def engagement_of(title: str, jd: str) -> dict:
    """The posting's engagement, read by CODE (engagement.py) from the full text the worker fetched."""
    from . import engagement as _e
    return _e.classify(title, jd)


def _track(eng: dict) -> str:
    g = (eng or {}).get("group")
    return "contract" if g == "contract" else "permanent" if g == "permanent" else "unstated"


async def qualify(title: str, company: str, jd: str, profile: str, ask=None, jev_vote=None,
                  engagement_mode: str = "any", location: str = "", owner_rules: bool = False,
                  lessons: dict | None = None, own: dict | None = None, url: str = "", jev_yes=None) -> dict:
    """-> {verdict: qualified|rejected|hold, why, votes:[...], domain:[...], engagement, track}. Never raises.
    `ask(role, messages) -> text` is the model seam (tests inject it; default = llm.complete).
    TWO TRACKS (2026-12-18): a contract is gated by HIS contract preferences (rate floor, minimum
    duration, open to contract at all) in code, then scored with the contract desk's rubric and bar."""
    from . import engagement as _e
    eng = engagement_of(title, jd)
    from . import usjob as _us
    na = _us.north_america(location, jd, title)
    tag = {"engagement": _e.small(eng), "track": _track(eng), "ev": _e.ENGAGEMENT_V, "region": na}
    from . import wanted as _wa
    want = _wa.kind(title, jd) if owner_rules else ""
    v = title_veto(title) or (other_job(title) if owner_rules else "")
    named = False
    if own:                                   # a member's own words decide what their field is, not the main account's lists
        from . import members as _mb
        named = _mb.wanted(own, title)
    if v and (v.startswith("level:") or not (want or named)):
        return dict(tag, verdict="rejected", why=short_why("rejected", "", [], veto=v),
                    rule="title is outside his field ('%s')" % v, votes=[], domain=[], qv=QUALIFIER_V)
    # WHAT HE TAUGHT IT BY REJECTING (2026-12-20, lessons.py, every account its own): a skill he said he
    # lacks ("I do not know SAP") in the new TITLE -> rejected in his words, by code, before any model.
    from . import lessons as _les
    lr = _les.title_reason(lessons, title, location)
    if lr:
        return dict(tag, verdict="rejected", why=lr, rule="his lesson: " + lr, votes=[], domain=[], qv=QUALIFIER_V)
    # HIS STANDING RULES (2026-12-20, his account only): consultant roles, Eastern Europe and LATAM, a stated
    # salary under 120k EUR/USD -> "Low pay"; a clearly hybrid job -> "Hybrid". Code, before any model.
    if owner_rules:
        from . import lowpay as _lp
        lp = _lp.reject(title, location, jd, url)
        if lp:
            return dict(tag, verdict="rejected", why=lp, rule="his rule: " + lp, votes=[], domain=[], qv=QUALIFIER_V)
    elif own:
        from . import lowpay as _lp
        lp = _lp.own(own, title, location, jd, url)
        if lp:
            return dict(tag, verdict="rejected", why=lp, rule="your rule: " + lp, votes=[], domain=[], qv=QUALIFIER_V)
    # THE POSTING NAMES A LANGUAGE HE DOES NOT SPEAK, and the words do not say if it is needed: one yes/no question to Jev (29 Dec 2026, his idea). No answer = the job goes on.
    if owner_rules or own:
        from . import jev as _jev2, lowpay as _lp2
        speaks = tuple((own or {}).get("speaks") or ()) or _lp2.SPEAKS
        lang = _lp2.names_other("%s\n%s" % (title, jd), speaks)
        if lang and (jev_yes or (ask is None and _jev2.enabled())):
            import asyncio
            p = (await asyncio.to_thread(jev_yes or _jev2.yes, {"job_title": str(title)[:200], "location": str(location)[:120], "job_description": _lp2.own_part(jd)[:7000]},
                                         {"need": "This job cannot be done without speaking %s: the posting requires it, or the daily work with customers and colleagues is in %s" % (lang, lang)}, "qualify.language")).get("need")
            if p is not None and p >= LANGUAGE_SURE:
                return dict(tag, verdict="rejected", why="Requires %s" % lang, rule="Jev: %s is needed (%.2f)" % (lang, p), votes=[], domain=[], qv=QUALIFIER_V)
    # HIS CONTRACT RULES, IN CODE (never a model): what he wrote in `## contract_preferences` against what
    # the posting SAYS. An unstated rate, duration or kind is never refused.
    cf = _e.contract_fit(eng, _e.prefs_from_text(profile if isinstance(profile, str) else ""), engagement_mode)
    # A US / CANADIAN JOB (his rule, 2026-12-19): he works from Germany as a B2B freelancer through CyberGod
    # LLC, covers US/Canadian hours, needs no visa. What a posting can demand that he cannot give - living
    # there, citizenship, a clearance, employees only, on-site - is refused by CODE, before any model.
    if not cf and na and not own:             # his way of working for America (B2B from Germany); a member has other papers
        _x = _us.excludes(jd)
        if _x:
            cf = "%s - you work remotely from Germany, B2B" % _x
    if cf:
        return dict(tag, verdict="rejected", why=cf, rule="engagement: " + cf, votes=[], domain=[], qv=QUALIFIER_V)
    hits = domain_hits(" ".join([title or "", jd or ""]))
    # THE ROLES HE NAMED (28 Dec 2026): every rule of his that says no has been asked above. No model is asked: they had called presales "not tech delivery"
    if want:
        return dict(tag, verdict="qualified", why="Fits: " + _wa.LABEL[want], rule="his word: %s roles are good to go" % want, votes=[{"model": "your rule", "score": 9, "why": _wa.LABEL[want]}], domain=hits, qv=QUALIFIER_V, wanted=want)
    if not named and len(str(jd or "")) >= DOMAIN_READ_MIN and len(hits) < DOMAIN_MIN:
        return dict(tag, verdict="rejected", why=short_why("rejected", "", [], no_tech=True),
                    rule="the posting mentions his field %d time(s) (< %d): %s"
                    % (len(hits), DOMAIN_MIN, ", ".join(hits) or "none"), votes=[], domain=hits, qv=QUALIFIER_V)
    ask_is_default = ask is None
    if ask is None:
        from . import llm

        async def ask(role, messages):
            # kimi refuses any temperature but its own (the gateway names 0.6) - asking anyway is a 400
            t = 0.6 if role == "answer3" else 0.1
            return await llm.complete(role, messages, temperature=t, max_tokens=700, quiet=role in QUIET)
    msgs = _vote_prompt(title, company, jd, profile, eng, own)
    if (lessons or {}).get("block"):
        msgs[0]["content"] += lessons["block"]     # the models see his own rejections, in his words
    if na and not own:
        _about(msgs, NA_RUBRIC % {"US": "US", "CA": "Canadian"}[na])
    if owner_rules and not own:
        msgs[0]["content"] += FAIR
    elif own:
        msgs[0]["content"] += FAIR_ANY
    tech = bool(TECH_TITLE.search(str(title or "")))
    bar = CONTRACT_MIN_SCORE if tag["track"] == "contract" else None
    votes, unread, place = [], 0, []
    # JEV FIRST, when configured (2026-12-12): a calibrated scorer in ~0.1-0.5 s for a fraction of a cent.
    # It is ONE vote - an unsure Jev abstains, and it can never reject alone (decide() needs two).
    if jev_vote is None and ask_is_default and not own:      # Jev's question describes the main account's field
        from . import jev as _jev
        jev_vote = _jev.vote if _jev.enabled() else None
    if jev_vote is not None:
        try:
            js, jw = await jev_vote(title, company, jd, profile)
        except Exception as e:
            js, jw = None, "jev failed: %s" % type(e).__name__
        votes.append(("jev", js, jw))
    for role in ROLES:
        try:
            s, why = parse_vote(await ask(role, msgs))
        except Exception as e:
            s, why = None, "%s: %s" % (type(e).__name__, str(e)[:120])
        if s is None:                                          # which model gave no score, and why: "Models down" alone could not be repaired
            print(json.dumps({"service": "jhw-web", "evt": "vote_empty", "role": role, "why": str(why)[:140]}), flush=True)
        low = s is not None and s < (bar or (TECH_MIN_SCORE if tech else MIN_SCORE))
        if low and NO_TEXT.search(str(why)):                   # a page we could not read says nothing about the job
            unread, s = unread + 1, None
        elif low and owner_rules and not own and NO_REASON.search(str(why)):
            place.append((role, s, why))
            s = None
        votes.append((role, s, why))
        if decide(votes, tech, bar)["verdict"] in ("qualified", "rejected"):
            break                                  # two agreeing models end it
    d = decide(votes, tech, bar)
    if d["verdict"] == "hold" and len([1 for v in votes if v[1] is not None]) < 2 and place:
        votes = [next((p for p in place if p[0] == v[0]), v) for v in votes]      # nobody else answered: then their word counts after all
        d = decide(votes, tech, bar)
    if d["verdict"] == "hold":
        d = settle(votes, tech, bar) or d
    why = short_why(d["verdict"], d["rule"], votes)
    if d["verdict"] == "hold" and unread:
        why = UNREAD
    # SAY WHICH WALL (2026-12-15): a call the budget gate refused never reached a model, so 'Models
    # unavailable' was a lie that sent the operator to the wrong place. It is the allowance, and it says so.
    if d["verdict"] == "hold" and any(str(w).startswith("BudgetExceeded") for _, _, w in votes):
        why = ALLOWANCE_HOLD
    if tag["track"] == "contract" and d["verdict"] in ("qualified", "rejected"):
        d["rule"] += " (contract track)"
    return dict(tag, verdict=d["verdict"], why=why, rule=d["rule"], domain=hits, qv=QUALIFIER_V,
                votes=[{"model": m, "score": s, "why": w} for m, s, w in votes])
