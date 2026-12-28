"""WHAT HE HAS ALREADY TOLD US, ANSWERED BY CODE (2026-12-23). One home, every ATS, no model, no network, < 1 ms.

MEASURED on 23 Dec (Telegram + worker log): one afternoon asked him how he found the job, whether he ever worked
at SailPoint and at GuidePoint, for his phone, name, e-mail, nationality, travel and a US visa. Every answer was
in candidate.md. The storage was never the problem (reading it is a cached file read); two other things were:
  1. THE WORDING. Six files each had their own patterns and all of them said "how did you HEAR" and "worked FOR".
     SailPoint asked "how did you FIND OUT" and "worked AT". One wording outside the list = one Telegram message.
  2. THE DOORS. Seven places can message him and most never looked first (the model's own `ask` action, the
     Ashby/Workday/iCIMS asks, the follow-up after a run). So the lookup also sits INSIDE ask.ask_human, the one
     door every question passes, whatever code path wrote it.

THE VALUES ARE HIS, never written here: candidate.md (workday_wd.candidate_answers, its one parser). A key he did
not write gives '' and the old ladder carries on. "Have you worked at X" is derived from his own work history:
an employer that IS in it is answered Yes (Amazon, Red Hat, NetApp ...), because a false No is a misstatement.
A self-declaration is returned only from his written word and only as ONE of the options on the page.
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from deepdom import deep  # noqa: E402

_CACHE = {"key": None, "facts": {}, "employers": []}
_SERVED = {}                      # question -> how often the ask door answered it (a refused answer must reach him)
MAX_SERVED = 2


def _md_path() -> str:
    try:
        import workday_wd as WD
        return WD.CAND_MD
    except Exception:
        return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "userdata", "candidate.md")


def employers_from(text: str) -> list:
    """PURE. The companies of `## work_experience`."""
    m = re.search(r"(?ms)^##\s*work_experience\s*$(.*?)(?=^##\s|\Z)", str(text or ""))
    return [c.strip().strip("\"'") for c in re.findall(r"(?m)^\s*-?\s*company:\s*(.+?)\s*$", m.group(1) if m else "")]


def load(path: str = "") -> tuple:
    """(facts, employers), re-read only when the file changed."""
    p = path or _md_path()
    try:
        key = (p, os.path.getmtime(p), os.path.getsize(p))
    except OSError:
        return {}, []
    if _CACHE["key"] != key:
        try:
            import workday_wd as WD
            facts = WD.candidate_answers(p) or {}
            pv = os.path.join(os.path.dirname(p), "candidate_private.md")      # never in git; absent in a standby slot
            if os.path.isfile(pv):
                facts = dict(WD.candidate_answers(pv) or {}, **facts)
        except Exception as e:
            print("[known] candidate.md could not be parsed (%s)" % type(e).__name__, flush=True)
            facts = {}
        with open(p, encoding="utf-8") as fh:
            _CACHE.update(key=key, facts=facts, employers=employers_from(fh.read()))
    return _CACHE["facts"], _CACHE["employers"]


# A SITE THAT IS GONE IS NEVER TYPED (2026-12-25). Same table as backend/app/names.py; tests/test_planet_form.py compares them.
RETIRED_SITES = {"cybergod.ai": "herkos.net", "itzen.ai": "herkos.net"}      # both dead, his words of 25 Dec 2026
_FORMER = re.compile(r"(?i)\s*\((formerly|früher|ehemals|previously)\s+(www\.)?(%s)\)" % "|".join(re.escape(k) for k in RETIRED_SITES))      # "herkos.net (formerly cybergod.ai)", his CV of 28 Dec: the bracket goes, or it reads "formerly herkos.net"
_RETIRED = re.compile(r"(?i)\b(www\.)?(%s)\b" % "|".join(re.escape(k) for k in RETIRED_SITES))


def fresh(s):
    """PURE. The answer with every retired web address replaced (old answers, recordings and essays still name it)."""
    return _RETIRED.sub(lambda m: RETIRED_SITES[m.group(2).lower()], _FORMER.sub("", s)) if isinstance(s, str) else s


_FORM_US = re.compile(r"(authori[sz]ed|eligible|legally able|permitted) to work in (the )?(u\.?\s?s\.?(a\.?)?|united states)(?![a-z])"
                      r"|(reside|live|located) in (the )?(u\.?\s?s\.?(a\.?)?|united states)(?![a-z])", re.I)


def form_region(questions) -> str:
    """PURE. 'US' when the form itself asks about working or living in the US. The board had said only "Remote", so Planet's form
    got his German number and his euro figure."""
    return "US" if any(_FORM_US.search(str(q or "")) for q in questions or []) else ""


def note_region(questions) -> str:
    """Sets the region for the rest of this run when nobody knew it. -> the region in force."""
    if not os.getenv("JHW_JOB_REGION", "").strip():
        got = form_region(questions)
        if got:
            os.environ["JHW_JOB_REGION"] = got
            print("[known] this form asks about working in the US: his US phone, address and figure are used", flush=True)
    return os.getenv("JHW_JOB_REGION", "")


async def note_region_of(page) -> str:
    """The same for a form nobody published a schema of (Breezy, Teamtailor ...): the questions are read off the page."""
    try:
        got = await page.evaluate("() => [...document.querySelectorAll('h1,h2,h3,h4,h5,label,legend')].map(e => (e.innerText || '').slice(0, 300))") or []
    except Exception:
        return os.getenv("JHW_JOB_REGION", "")
    return note_region(got)


def norm(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", str(s or "")).lower().replace("’", "'")
    s = re.sub(r"[*✱:]+|\((required|erforderlich|optional)\)|\bthis field is required\b", " ", s)
    return re.sub(r"\s+", " ", s).strip(" .?!-\"'")


# ------------------------------------------------------------------------------------------------ the questions
# First match wins. `key` names the fact(s) in candidate.md, first one written is used.
_LEAD = r"^(what('s| is| are)( your)?|please (provide|enter|confirm|state|give)( us)?( your)?|enter( your)?|your|wie lautet( ihre?| deine?)?|ihre?|deine?)\s+"
HEARD = re.compile(r"how (did|have) you (first )?(hear|heard|find|found|learn|learned|discover|come across|get to know|become aware)\b"
                   r"|(how|where) you (first )?(heard|found|learned|saw|came across)\b|heard about (us|this (job|role|position|opportunity))\b"
                   r"|where did you (hear|find|see|learn)|how were you (referred|made aware)|(referral|application|job|candidate) source"
                   r"|^source$|source of (this )?(application|referral|hire)|wie (haben sie|hast du|sind sie|bist du) .{0,60}(erfahren|aufmerksam|gefunden|gestoßen)"
                   r"|woher (kennen|kennst|haben) .{0,40}|wodurch .{0,40}aufmerksam")
_BY = r"(at|for|with|by|in|bei|für)"
WORKED = re.compile(r"\b(have|had|did) you (ever |previously |already |formerly |currently |either )*(been |be )?(work|worked|employed|an employee|a contractor|contracted)\b.{0,140}"
                    r"|\b(previously|formerly|ever) (worked|employed|been employed)\b|\bprevious(ly)? (worker|employee|employment (at|with))"
                    r"|\bformer (employee|worker|contractor|intern)|\b(have|were) you ever,? .{0,30}(employee|worker|contractor)|\b(are|were) you (currently |now |or were |or have |ever |, )*(a |an )?(current|former|existing|past)\b.{0,40}(employee|worker|staff|contractor)"
                    r"|(haben sie|hast du|waren sie|warst du) .{0,60}(gearbeitet|beschäftigt|angestellt|tätig)")
# "worked in an environment / with SAP / remotely / directly in banking" is about EXPERIENCE, not about an employer
NOT_EMPLOYER = re.compile(r"work(ed)? (in|with|on|across|within|directly in|remotely|under|as)\b(?! (the |our )?(company|this company))|years of|experience (in|with)|environment|clients?\b|projects?\b|how (long|many)")
CURRENT = re.compile(r"\b(are|do) you (currently )?(work(ing)? (for|at)|(an? )?(current )?employee (of|at)|(currently )?employed (by|at|with))|current employee of|currently employed by")
APPLIED = re.compile(r"(previously|ever|already|before).{0,30}\bappl(y|ied)\b|\bappl(y|ied)\b.{0,60}(before|previously|in the past)|been considered for a (role|position)|bereits .{0,40}beworben")
RELATIVE = re.compile(r"(relative|family member|spouse|related to|friends? or family|verwandt|familienangeh).{0,80}(work|employ|compan|arbeit|beschäftigt|official|government)|(related|relationship) (by|to|with) .{0,60}employee")
NONCOMP = re.compile(r"non-?\s?compet|restrictive covenant|non-?solicit|wettbewerbsverbot|restraint of trade")
GOV = re.compile(r"(former|current|previous)?.{0,20}(government|public) (employee|official|servant)|politically exposed")
US = r"(\bu\.?\s?s\.?(a\.?)?\b|united states|america)"
UK = r"(\bu\.?k\.?\b|united kingdom|great britain)"
VISA = re.compile(r"sponsor|\bh-?1b\b|\bl-1\b|work visa|visa (status|to work)|require.{0,40}(visa|work permit|immigration)|need.{0,40}(visa|work permit)|visum")
AUTH = re.compile(r"(legally )?(authori[sz]ed|eligible|entitled|permitted|allowed|right) to work|work (authori[sz]ation|permit)|arbeitserlaubnis|arbeitsberechtig")
EU = re.compile(r"\b(eu|european union|germany|deutschland|spain|portugal|netherlands|belgium|austria|ireland|poland|latvia|estonia|lithuania|france|italy|sweden|denmark|finland|czech\w*|romania|bulgaria|hungary|greece|luxembourg|switzerland|schweiz|schengen)\b")
# "authorised to work in Germany WITHOUT sponsorship?" asks for the authorisation. Read as a sponsorship question it was
# answered "No" - which tells a German employer that a Latvian citizen may not work there (BLP, live form, 24 Dec 2026).
WITHOUT = re.compile(r"(authori[sz]ed|eligible|entitled|permitted|allowed|right|able|legally) (to )?work\b.{0,90}\bwithout\b.{0,50}(sponsor|visa|permit)")
ARRANGE = re.compile(r"(work(ing|place)?|job) (arrangement|model|setup|mode|style|location)( type)?( preference)?|preferred work (arrangement|model|setup|mode)|remote,? (or |/ ?)?hybrid|arbeitsmodell")
TRAVEL = re.compile(r"(willing|able|open|ready|comfortable|flexib\w+).{0,40}travel|travel.{0,30}(willing|flexib|percent|%|requirement|expectation)|how (much|often).{0,30}travel|reisebereit")
RELOC = re.compile(r"relocat|umzug|umziehen")
NATION = re.compile(r"^(nationality|citizenship|nationalit(y|ies)|staatsangeh\w+|staatsbürger\w+|nationalität)( ies|\(s\)|s)?$|(which|what).{0,30}(nationalit|citizenship)|country of citizenship|citizen of which")

# plain contact fields: the WHOLE label must be the field, never a sentence that merely contains the word
_EXACT = [
    (r"(.{0,20})?telegram( ?(nickname|username|handle|name|account|id))?( for .{0,40})?", ("telegram_nickname",)),
    (r"(current|present|most recent|aktueller) (employer|company|arbeitgeber)( name)?|company you (currently )?work (for|at)", ("current_employer",)),
    (r"(title|salutation|anrede|prefix|title / salutation)", ("title_salutation",)),
    (r"preferred (first )?name|(preferred |nick)?name you go by|rufname", ("preferred_first_name",)),
    (r"preferred (last|family) ?name", ("preferred_last_name",)),
    (r"(confirm|re-?enter|re-?type|repeat|verify)( your)? e-?mail( address)?|e-?mail( address)? (confirmation|again)|e-?mail( ?-?adresse)? (bestätigen|wiederholen|erneut eingeben)", ("email",)),
    (r"(date of birth|birth ?date|geburtsdatum|dob)( \(.*\))?", ("date_of_birth",)),
    (r"((highest|latest) )?(level of )?(degree|education)( level| obtained| completed| type)?|(highest|höchster) .{0,30}(education|degree|abschluss)", ("highest_degree",)),
    (r"(school|university|college|institution)( ?(/|or) ?(school|university|college|institution))*( name)?|name of (school|university|institution)|hochschule|universität", ("school",)),
    (r"(field of study|major|discipline|study program|studienfach|fachrichtung)( .{0,20})?", ("field_of_study",)),
    (r"(year of graduation|graduation( year| date)?|end (date )?year|abschlussjahr)", ("graduation_year",)),
    (r"(education )?start (date )?year", ("education_start_year",)),
    (r"(github|git hub)( ?(profile|url|link|username))*|(the )?link to your github( profile)?", ("github",)),
    (r"(online |your |link to (your )?)?portfolio( ?(url|link|website|site))*", ("portfolio", "website")),
    # one box for several ("Website/Portfolio/Github Link"): the portfolio page leads to all of them
    (r"(?=.*portfolio)((personal|online|your|web ?site|portfolio|git ?hub|blog|link|url|profile|or|and)s?[ /,&|-]*)+", ("portfolio", "website")),
    (r"(personal |other )?(website|web ?site|homepage)( ?(url|link))?", ("website",)),
    (r"(id|identity|passport|national id)( ?(no|number|card|nr))*( ?/ ?(id|passport)( ?(no|number|nr))*)?\.?|id no\. ?/ ?passport no", ("id_number_policy",)),
    (r"(referred by|referrer|referral name|name of (the )?(referrer|employee who referred you)|who referred you( .{0,30})?)", ("referred_by_answer",)),
    (r"(core |main |primary )?(tech(nology)? )?stack( .{0,40})?", ("core_stack",)),
    (r"(legal )?(first|given|fore) ?names?( ?\(s\))?|vorname", ("first_name",)),
    (r"(legal )?(last|family|sur) ?names?|surname|nachname|familienname", ("last_name",)),
    (r"(full|legal|complete|your|candidate)( legal)? name|name|vor- und nachname|vollständiger name", ("full_name",)),
    (r"(primary |personal |contact |work )?e-?mail( ?address| ?adresse)?", ("email",)),
    (r"(primary |personal |contact |mobile |cell ?|tele)?(phone|mobile|cell|contact|telefon|handy|rufnummer|telefonnummer|mobilnummer)( ?(number|no|nr|nummer))?", ("phone",)),
    (r"linked ?in( ?(profile|url|link|profil))*( ?\(?url\)?)?", ("linkedin",)),
    (r"(city|town|current city|city of residence|wohnort|stadt|ort)", ("city",)),
    (r"county", ("county",)),
    (r"(state|province|state ?/ ?province|state or province|region|bundesland|administrative area)", ("state_region",)),
    (r"(country|country of residence|land|land/region|land / region|current country|country/region|which country do you (live|reside) in)", ("country",)),
    (r"(zip|postal)( ?/? ?(code|zip|postal))*|plz|postleitzahl", ("postal_code",)),
    (r"(street )?address( line)?( 1)?|street( and (house )?number)?|straße( und hausnummer)?|anschrift", ("address_line",)),
    (r"(location|current location|location \(city\)|where are you (currently )?(located|based))", ("city",)),
    (r"(current )?notice period|kündigungsfrist|what is your (current )?notice period", ("notice_period",)),
]
_US_KEYS = {"phone": "us_phone", "city": "us_city", "country": "us_country", "address_line": "us_address_line",
            "postal_code": "us_postal_code", "requires_visa_sponsorship": "us_requires_visa_sponsorship", "county": "us_county", "state_region": "us_state"}
_IL_KEYS = {"phone": "il_phone", "city": "il_city", "country": "il_country", "address_line": "il_address_line",
            "postal_code": "il_postal_code"}

# questions this module must never touch: credentials, codes, captchas, a stuck run, money, free essays
NEVER = re.compile(r"passwor|passwort|verification code|security code|2-step|captcha|robot|\bpin\b|sign[- ]?in|log ?in|"
                   r"i'?m stuck|what should i do|cover letter|attach|upload|extension|social security|\bssn\b")
# HIS SALARY is a written figure (candidate.md), so it is code's to type - a model's never. What he earns NOW is not
# written anywhere: that stays his.
MONEY = re.compile(r"salary|compensation|gehalt|\bpay\b|\bwage|\bctc\b|remuneration|vergütung")
MONEY_NOW = re.compile(r"\b(current|present|aktuell\w*|derzeitig\w*|jetzig\w*)\b")
MONEY_NOT = re.compile(r"previous|last|hour|\bday\b|daily|stund|tages|\brate\b|comfortable|range|okay with|agree")
CODE = re.compile(r"(country|dial(l?ing)?|phone|area|territory)[ /]*(phone )?(code|prefix)|ländervorwahl|vorwahl")
LIVES = re.compile(r"\b(based|located|living|resident|residing|reside|live|wohnen|wohnst|wohnhaft|lebst|leben)\b")
CONSENT = re.compile(r"(privacy|datenschutz|data (protection|processing)|terms (and|&) conditions|candidate privacy).{0,60}(notice|policy|accept|agree|read|consent|erklärung|hinweis|zustimm)|(accept|agree|acknowledge|consent).{0,80}(privacy|terms|data (protection|processing))|einverstanden.{0,80}datenschutz")


# ------------------------------------------------------------------------------------------------ the options
def pick(value: str, options: list) -> str:
    """PURE. The ONE option that means `value`, or ''. Never a guess between two."""
    opts = [str(o) for o in (options or []) if str(o).strip()]
    v = norm(value)
    if not v or not opts:
        return ""
    for o in opts:
        if norm(o) == v:
            return o
    if v in ("yes", "no", "ja", "nein"):
        rx = r"^(yes|ja|y)\b" if v in ("yes", "ja") else r"^(no|nein|n|none|never)\b"
        hits = [o for o in opts if re.search(rx, norm(o))]
        return hits[0] if len(hits) == 1 else ""
    hits = [o for o in opts if re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(v), norm(o))]
    if not hits and "bachelor" in v:            # Bachelor's Degree = Bachelor of Science = BSc = B.S.
        hits = [o for o in opts if re.fullmatch(r"b\.? ?sc?\.?|bsc.*|bachelor.*", norm(o))][:1]
    if len(hits) > 1:
        starts = [o for o in hits if norm(o).startswith(v)]
        hits = starts if len(starts) == 1 else hits
    return hits[0] if len(hits) == 1 else ""


def _heard(want: str, options: list) -> str:
    if not options:
        return want
    # his rule (candidate.md): LinkedIn; if it is not offered, the closest, then the first real one
    for rx in (r"linked ?in", r"job ?(board|site|portal|search)|jobbörse|stellenportal|online job", r"social (media|network)|soziale",
               r"internet|online|web ?search|google", r"^other|sonstige|andere"):
        for o in options:
            if re.search(rx if want.lower() == "linkedin" else re.escape(want.lower()), norm(o)):
                return str(o)
    real = [o for o in options if not re.match(r"\s*(select|choose|please|bitte|--)", str(o), re.I) and str(o).strip()]
    return str(real[0]) if real else ""


def _travel(facts: dict, options: list) -> str:
    pct = re.search(r"\d+", str(facts.get("willing_to_travel_pct") or ""))
    yes = str(facts.get("willing_to_accept_travel_assignment") or ("Yes" if pct else ""))
    if not options:
        return (pct.group(0) + "%") if pct else yes
    if pct:
        n, best = int(pct.group(0)), None
        for o in options:
            nums = [int(x) for x in re.findall(r"\d+", str(o)) if int(x) <= 100]
            if not nums or re.search(r"more than|over|\+|>|above|mehr als", str(o), re.I):
                continue
            lo, hi = (nums[0], nums[-1]) if len(nums) > 1 else (0, nums[0])
            if lo <= n <= hi and (best is None or hi < best[0]):
                best = (hi, str(o))
        if best:
            return best[1]
    return pick(yes, options)


def _salary(q: str, facts: dict, options: list, region: str) -> str:
    if MONEY_NOW.search(q):                     # what he earns now: only the line he wrote for exactly that
        now = facts.get("current_salary_usd" if region == "US" else "current_salary_eur")
        facts = dict(facts, salary_expectation=now or "", us_salary_expectation_usd=now or "", salary_expectation_eur="", il_salary_expectation="")
    key = {"US": "us_salary_expectation_usd", "IL": "il_salary_expectation"}.get(region)
    n = re.sub(r"\D", "", str((facts.get(key) if key else "") or ("" if key else facts.get("salary_expectation") or facts.get("salary_expectation_eur") or "")))
    if not n:
        return ""
    v = int(n)
    if re.search(r"month|monat|/ ?mo\b", q) and region != "IL":
        v = int(round(v / 12.0))
    if not options:
        cur = {"US": "USD", "IL": "ILS"}.get(region, "EUR")
        return "%d %s" % (v, cur) if "currency" in q or "währung" in q else str(v)
    best = None
    for o in options:                           # a band: the one that holds his figure
        nums = [int(float(a.replace(",", "").replace(".", "")) * (1000 if k else 1)) for a, k in
                re.findall(r"(\d[\d.,]*)\s*(k\b)?", norm(o)) if a.strip(".,")]
        nums = [x for x in nums if x >= 500]
        if len(nums) == 1 and re.search(r"\+|over|more|above|ab |über|>", norm(o)):
            nums.append(10 ** 9)
        if len(nums) == 1 and re.search(r"under|less|up to|below|bis|<", norm(o)):
            nums.insert(0, 0)
        if len(nums) >= 2 and nums[0] <= v <= nums[1]:
            best = str(o)
    return best or ""


def _lives(q: str, options: list, region: str) -> str:
    """'Are you based in X / do you live near X': Yes for Germany, Hesse, Frankfurt, the EU; No for any other place."""
    m = re.search(r"\b(?:in|near|within|to|bei|nahe)\s+(.{2,120})$", q)
    where = m.group(1) if m else ""
    if not where or re.search(r"commut|relocat|willing|umzieh|which|what|where|this (role|position)|country of", q):
        return ""
    home = re.search(r"german|deutschland|hess|frankfurt|friedberg|rhein|rhine|\beu\b|europe|\bdach\b|cet\b", where)
    if options:
        if home:
            return next((o for o in options if re.search(r"already|bereits", norm(o))), "") or pick("Yes", options)
        return pick("No", options)
    return "Yes" if home else "No"


def _where(options: list, region: str) -> str:
    """Which of the offered places: remote in his country, plain remote, Frankfurt. Anything else is not decided here."""
    land = "united states|\\bus\\b" if region == "US" else "israel" if region == "IL" else "germany|deutschland"
    n = [(o, norm(o)) for o in options]
    for ok in (lambda t: "remote" in t and re.search(land, t), lambda t: re.fullmatch(r"(fully |100% )?remote( work)?", t),
               lambda t: "remote" in t and re.search(r"europe|emea|\\beu\\b|worldwide|anywhere", t), lambda t: "frankfurt" in t and region == ""):
        hit = [o for o, t in n if ok(t)]
        if hit:
            return hit[0]
    return ""


def _his_employer(q: str, employer: str, employers: list) -> bool:
    hay = " %s " % norm(q + " " + (employer or "")).replace(",", " ")
    for e in employers or []:
        names = [e] + re.findall(r"\(([^)]+)\)", e)
        for nm in names:
            nm = re.sub(r"(?i)\b(group|technology services|technologies|communications|international|oü|ltd|ag)\b", " ", nm)
            w = re.sub(r"\([^)]*\)", " ", norm(nm)).split()
            if not w:
                continue
            tok = w[0] if len(w[0]) >= 5 or len(w) == 1 else " ".join(w[:2])
            if len(tok) >= 3 and re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(tok), hay):
                return True
    return False


_DECL = [(r"pronoun", ("pronouns", "pronoun")), (r"\bgender\b|\bsex\b|geschlecht", ("gender",)),
         (r"hispanic|latin[oax]", ("hispanic_latino",)), (r"\brace\b|ethnic", ("race_ethnicity",)),
         (r"veteran", ("veteran_status",)), (r"disabilit|behinder", ("disability_status",))]


def _declared(q: str, facts: dict, options: list) -> str:
    """HIS written self-declaration as one of the page's options, or ''. Never free text, never a model."""
    if re.search(r"sexual|orientation|transgender", q):
        return ""
    if not options:                             # the one declaration that is plain text on many forms, in his words
        return str(facts.get("pronouns") or facts.get("pronoun") or "") if re.search(r"pronoun|pronomen", q) and "gender" not in q else ""
    for rx, keys in _DECL:
        if re.search(rx, q):
            v = next((str(facts[k]) for k in keys if facts.get(k)), "")
            if not v:
                return ""
            got = pick(v, options)
            if got:
                return got
            lead = norm(v).split(",")[0].split()[0]
            if lead in ("no", "yes"):
                return pick(lead, options)
            if "not a protected veteran" in norm(v):
                hits = [o for o in options if re.search(r"\bnot a (protected )?veteran", norm(o))]
                return hits[0] if len(hits) == 1 else ""
            return pick(norm(v).split("/")[0].strip(), options)
    return ""


# ------------------------------------------------------------------------------------------------ THE ANSWER
def answer(question: str, options: list | None = None, employer: str = "", facts: dict | None = None,
           employers: list | None = None, region: str | None = None) -> tuple:
    """(value, why) from what he wrote, or ('', ''). With options the value is always ONE of them."""
    q = norm(question)
    if not q or len(q) > 700 or NEVER.search(q) or os.getenv("JHW_KNOWN", "1") != "1":
        return "", ""
    if facts is None:
        facts, emp = load()
        employers = emp if employers is None else employers
    employers = list(employers or []) + [x.strip() for x in str(facts.get("past_employers") or "").split(",") if x.strip()]
    options = [str(o) for o in (options or []) if str(o).strip()]
    region = (os.getenv("JHW_JOB_REGION", "") if region is None else region).upper()

    def fact(*keys):
        for k in keys:
            alt = (_US_KEYS if region == "US" else _IL_KEYS if region == "IL" else {}).get(k)
            v = (facts.get(alt) if alt else "") or facts.get(k)
            if v:
                return str(v)
        return ""

    def out(v, why):
        if not v:
            return "", ""
        got = pick(v, options) if options else v
        return (got, why) if got else ("", "")

    bare = re.sub(_LEAD, "", re.sub(r" should i (enter|use|put|type|write).*$", "", re.sub(r"^what (?=[a-z ]{3,40} should i )", "", q))).strip()
    if CODE.search(q):
        want = (r"\+1(?!\d)|united states|\busa?\b" if region == "US" else r"\+972|israel" if region == "IL" else r"\+49|german|deutsch")
        hit = [o for o in options if re.search(want, norm(o))]
        return (hit[0], "phone country") if hit and fact("phone") else ("", "")
    if MONEY.search(q):
        v = "" if MONEY_NOT.search(q) else _salary(q, facts, options, region)
        return (v, "his salary expectation") if v else ("", "")
    if HEARD.search(q):
        w = fact("how_did_you_hear", "how_heard", "source")
        v = _heard(w, options) if w else ""
        return (v, "how he heard") if v else ("", "")
    d = _declared(q, facts, options)
    if d:
        return d, "his declaration"
    if options and re.search(r"(preferred|desired|which|choose).{0,40}(location|office|city)|where would you (like|prefer) to (work|be based)", q) and not VISA.search(q):
        v = _where(options, region)
        if v:
            return v, "remote from where he lives"
    if RELATIVE.search(q):
        return out(fact("relatives_working_at_employer"), "relatives")
    if NONCOMP.search(q):
        return out(fact("non_compete_restrictions", "bound_by_noncompete_or_confidentiality"), "non-compete")
    if (WORKED.search(q) or CURRENT.search(q)) and not NOT_EMPLOYER.search(q):
        if _his_employer(q, employer, employers or []):
            return out("No" if CURRENT.search(q) and not WORKED.search(q) else "Yes", "his work history")
        return out(fact("worked_for_company_before", "former_employee_of_company"), "not in his work history")
    if re.search(r"\b(sms|text messages?|text you)\b", q) and options and re.search(r"permission|consent|agree|opt|receive|may we", q):
        return out("No", "no text messages")          # refusing is always allowed; nobody gets his number for that unasked
    if options and re.search(r"profile visible|visibility of (my|your) profile|who (can|may) (see|view|find) (my|your) profile", q):
        only = [o for o in options if re.search(r"\bonly\b.{0,60}appl(y|ied)", norm(o))]
        return (only[0], "his profile: the jobs he applies to") if len(only) == 1 else ("", "")
    if re.search(r"country.{0,25}\b(residence|reside|you live)", q) and facts.get("country"):
        return out(str(facts["country"]), "the country he lives in")      # also on a US form: a country is not his company's state
    if APPLIED.search(q):
        return out(fact("previously_applied"), "applied before")
    if GOV.search(q):
        return out(fact("former_government_employee"), "government")
    without = bool(WITHOUT.search(q))
    if VISA.search(q) and not without:
        v = fact("requires_visa_sponsorship")
        got = out(v, "sponsorship")
        if not got[0] and options and norm(v).startswith(("no", "nein")):
            # "I do not require now nor will I require in the future / I require now / I will require in the future"
            no = [o for o in options if re.search(r"\b(do(es)? not|don'?t|will not|won'?t|no|not|never|without)\b", norm(o))]
            got = (no[0], "sponsorship") if len(no) == 1 else got
        return got
    if ARRANGE.search(q) and (options or "prefer" in q):
        return out(fact("work_arrangement"), "remote")
    if AUTH.search(q) or without:
        if re.search(US, q):
            return out(fact("authorized_in_us"), "US authorisation")
        if re.search(UK, q):
            return out(fact("authorized_in_uk"), "UK authorisation")
        if EU.search(q):
            return out(fact("authorized_in_germany_eu"), "EU authorisation")
        # which country is not said: the job's own place decides (worker env), else his written EU answer
        where = os.getenv("JHW_JOB_LOCATION", "").lower() if region == "" else ""
        if region in ("US", "CA") or re.search(US, where):
            return out(fact("authorized_in_us"), "US authorisation")
        if re.search(UK, where):
            return out(fact("authorized_in_uk"), "UK authorisation")
        return out(fact("authorized_in_germany_eu"), "EU authorisation")
    if TRAVEL.search(q):
        v = _travel(facts, options)
        return (v, "travel") if v else ("", "")
    if RELOC.search(q):
        if LIVES.search(q):
            v = _lives(q, options, region)      # "do you live in Germany already, or would you move": he lives there
            if v and v != "No":
                return v, "where he lives"
        return out(fact("willing_to_relocate"), "relocation")
    if re.search(r"reason (for|of) leaving|why (are|do) you (leaving|want to leave)( your (current|present) .{0,20})?$|grund .{0,20}(wechsel|austritt)", q):
        return out(fact("reason_for_leaving"), "he has not left")
    if re.search(r"(currently|presently) (employed|working)\b(?! (at|for|by|with))|current employment status|derzeit (beschäftigt|angestellt)", q):
        return out(fact("currently_employed"), "employment status")
    if re.search(r"\b(mailing|postal|home|street|full) address\b|postanschrift", q) and not re.search(r"e-?mail", q) and not options:
        # "Please share your mailing address for future REFERENCE" was answered "References are available upon request"
        town = " ".join(x for x in (fact("postal_code"), fact("city")) if x)
        parts = [fact("address_line"), town, fact("country")]
        if region == "US" and facts.get("us_company"):
            parts = [facts["us_company"], fact("address_line"), "%s, %s %s" % (fact("city"), facts.get("us_state_code", ""), fact("postal_code")), "USA"]
        return (", ".join(x for x in parts if x), "his address") if parts[0] else ("", "")
    if re.search(r"\b(references?|referees?|referenzen)\b", q) and not re.search(r"letter|zeugnis|upload|attach|number|code|job ref|(future|for your|for) reference\b", q):
        n = "2" if re.search(r"\b(2|second|two)\b.{0,12}(name|company|title|position|link|contact)|reference (#|no\.? ?)?2", q) and not re.search(r"at least two|two (professional )?ref", q) else "1"
        part = "link" if re.search(r"linkedin|link|url", q) else "company" if re.search(r"company|employer|organi", q) else "title" if re.search(r"title|position|role", q) else "name" if re.search(r"\bname\b", q) else ""
        if part and not re.search(r"names? (and|of|&)|contact details|details of", q):
            return out(fact("reference_%s_%s" % (n, part)), "his references")
        if options:
            return out("Yes", "references")
        need = re.search(r"contact|name|detail|at least|two|provide|list", q)
        return out(fact("references_full", "references_answer") if need else fact("references_answer"), "his references")
    if CONSENT.search(q):
        return out("Yes" if re.match(r"(?i)yes", str(fact("agree_to_terms"))) else "", "privacy notice / terms")
    if LIVES.search(q) and re.match(r"(are|do|is|sind|bist|wohn|leb|have) ?", q):
        v = _lives(q, options, region) if fact("lives_in", "country") == "Germany" else ""
        if v:
            return v, "where he lives"
    if re.search(r"pm[- ]?method|projektmanagement-?method|project management method", q):
        return out(fact("pm_methodology"), "PM methods")
    if re.search(r"certif|zertifi", q) and re.search(r"project management|agile|scrum|pmp|prince", q) and not options:
        return out(fact("pm_certification"), "PM certification")
    if re.search(r"how many .{0,40}projects .{0,60}led", q):
        return out(fact("customer_projects_led"), "projects led")
    if NATION.search(bare) or NATION.search(q):
        c = [x.strip() for x in re.split(r"\band\b|,|&", re.sub(r"\([^)]*\)", "", fact("citizenship"))) if x.strip()]
        for x in c:
            v = (pick(x, options) or next((o for o in options if norm(o)[:5] == norm(x)[:5]), "")) if options else x
            if v:
                return v, "citizenship"
        return "", ""
    try:
        import standing as ST
        # a date box with no other words on it (Ashby's "Pick date...") is the start date: nothing else is ever left
        if (ST.is_start_date(q) or re.fullmatch(r"(pick |select |choose )?(a )?(date|datum)|start( date)?|when can you (start|begin).*", q)
                or re.search(r"(earliest|possible|desired|available|availability).{0,30}(start|date|begin)|when .{0,20}(can|could) you .{0,20}(start|begin|join)|availability to start", q)) and not options:
            return ST.start_date().isoformat(), "start date (today + his notice)"
        mine = ST.languages(_md_path())
        lv = ST.language_answer(question, mine)
        if not lv and str(facts.get("other_languages") or "").lower() == "none" and re.search(r"(?i)speak|fluent|language|kenntnis|level|proficien", q):
            his = {k.lower() for k in mine}
            other = [l for l in ST.LANGS if l not in his and re.search(r"(?i)\b(%s)\b" % ST._rx(l), q)]
            lv = "No" if len(other) == 1 and his else ""
        if lv:
            v = ST.pick_option(lv, options) if options else lv
            return (v, "languages") if v else ("", "")
    except Exception as e:
        print("[known] standing answers unavailable (%s)" % type(e).__name__, flush=True)
    for rx, keys in _EXACT:
        if re.fullmatch(rx, bare):
            v = fact(*keys)
            if options:
                return out(v, keys[0])
            return (v, keys[0]) if v else ("", "")
    return "", ""


# ------------------------------------------------------------------------------------------------ the ask door
def parse_ask(text: str) -> tuple:
    """PURE. (question, options) out of any message this engine composes for Telegram, or ('', [])."""
    t = str(text or "").strip()
    if not t or re.search(r"(?i)i'?m stuck on|what should i do|still waiting: what exactly|rejects this value", t):
        return "", []
    opts = [m.group(1).strip() for m in re.finditer(r"(?m)^\s*\d{1,2}[.)]\s+(.+?)\s*$", t)]
    m = re.search(r"(?mi)^\s*options?:\s*(.+)$", t)
    if m and not opts:
        raw = m.group(1).strip()
        opts = [x.strip().strip("'\"") for x in (raw[1:-1].split("', '") if raw.startswith("[") else raw.split("|"))]
        opts = [x for x in opts if x]
    body = t[:m.start()] if m else t
    mq = re.search(r"(?m)^\s*Q:\s*(.+?)\s*$", body)
    if mq:
        return mq.group(1), opts
    mq = re.match(r"(?s)Application question needs your answer:\s*(.+)$", body.strip())
    if mq:
        return re.sub(r"\s+", " ", mq.group(1)).strip(), opts
    mq = re.match(r"(?i)(?:final\s*[—-]\s*)?ashby (?:form needs|required|still required|still requires):\s*(.+?)(?:\s*\((?:yes/no|short)[^)]*\))?$", body.strip())
    if mq:
        return mq.group(1), opts
    body = re.sub(r"(?m)^\s*\d{1,2}[.)]\s+.*$|^\s*\(reply within.*$", "", body)
    body = re.sub(r"\s+", " ", body).strip()
    return (body, opts) if len(body) <= 320 and body.count("?") <= 1 else ("", [])


def for_ask(text: str) -> str:
    """The answer to a question about to be sent to his phone, or '' = really ask him. The same answer is served
    at most MAX_SERVED times per process: if the page keeps refusing it, he has to hear about it."""
    q, opts = parse_ask(text)
    if not q:
        return ""
    if opts and all(re.search(r"\(\+\d+\)\s*$|\+\d+\b", o) for o in opts):
        q = "phone country code"               # Workday's page header was sent as the question, 9 times, with one option
    v, why = answer(q, opts)
    if not v and opts:
        v, why = answer(q, [])                 # options read off a page can be cut short; the plain fact still helps
    if not v:
        return ""
    k = norm(q)
    _SERVED[k] = _SERVED.get(k, 0) + 1
    if _SERVED[k] > MAX_SERVED:
        return ""
    print("[known] NOT asking him: %r -> %r (%s, candidate.md)" % (q[:80], v[:40], why), flush=True)
    return v


# ------------------------------------------------------------------------------------------------ radio groups
# The ladder never touched a radio (it could not know the QUESTION), so every "Have you worked here? Yes / No"
# went to the model and from there to his phone. Here the group is read WITH its question and its options, only a
# group nobody has answered is touched, a click is never repeated, and the state is read back.
RADIO_JS = r"""
() => {
  const txt = e => (e && (e.innerText || e.textContent) || '').replace(/\s+/g, ' ').trim();
  const box = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const lab = e => { let t = '';
    if (e.id) t = txt(document.querySelector('label[for="' + CSS.escape(e.id) + '"]'));
    if (!t) t = txt(e.closest('label'));
    if (!t) t = e.getAttribute('aria-label') || '';
    if (!t && e.getAttribute('role') === 'radio') t = txt(e);
    if (!t && e.nextElementSibling) t = txt(e.nextElementSibling);
    if (!t && hostOf(e)) t = hostOf(e).getAttribute('label') || txt(hostOf(e));
    return t || e.value || ''; };
  const seen = e => box(e) || (e.id && document.querySelector('label[for="' + CSS.escape(e.id) + '"]') &&
    box(document.querySelector('label[for="' + CSS.escape(e.id) + '"]'))) || (e.closest('label') && box(e.closest('label')));
  document.querySelectorAll('[data-jhw-rad]').forEach(e => e.removeAttribute('data-jhw-rad'));
  const groups = new Map();
  for (const e of document.querySelectorAll('input[type=radio], [role=radio]')) {
    if (e.disabled || !seen(e)) continue;
    const root = e.closest('[role=radiogroup], fieldset') || (hostOf(e) && hostOf(e).closest('[role=radiogroup], fieldset'));
    const key = e.name ? 'n:' + e.name : root;
    if (!key) continue;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(e);
  }
  const out = []; let n = 0;
  for (const [, els] of groups) {
    if (els.length < 2 || els.length > 40) continue;
    const on = e => e.checked === true || e.getAttribute('aria-checked') === 'true';
    if (els.some(on)) continue;
    const options = els.map(lab);
    let q = '';
    const root = els[0].closest('[role=radiogroup], fieldset');
    if (root) {
      const by = root.getAttribute('aria-labelledby');
      q = by ? by.split(/\s+/).map(i => txt(document.getElementById(i))).join(' ').trim() : '';
      if (!q) q = txt(root.querySelector('legend')) || root.getAttribute('aria-label') || '';
    }
    let u = els[0];
    for (let k = 0; k < 8 && !q && u; k++) {          // the nearest ancestor that holds ALL options and says more
      u = upOf(u); if (!u || u.tagName === 'FORM' || u.tagName === 'BODY') break;
      if (!els.every(e => within(u, e))) continue;
      let t = txt(u); for (const o of options) t = t.replace(o, ' ');
      t = t.replace(/\s+/g, ' ').trim();
      if (t.length > 3 && t.length < 400) q = t;
    }
    els.forEach((e, i) => e.setAttribute('data-jhw-rad', n + ':' + i));
    out.push({g: n, question: q.slice(0, 400), options});
    n++;
  }
  return out;
}
"""
RADIO_SET_JS = r"""
(id) => { const e = document.querySelector('[data-jhw-rad="' + id + '"]');
  if (!e) return false;
  const on = () => e.checked === true || e.getAttribute('aria-checked') === 'true';
  if (!on()) e.click();
  if (!on() && e.id) { const l = document.querySelector('label[for="' + CSS.escape(e.id) + '"]'); if (l) l.click(); }
  return on(); }
"""

RADIO_JS, RADIO_SET_JS = deep(RADIO_JS), deep(RADIO_SET_JS)


SELECTS_JS = r"""
() => { const T = e => ((e && (e.innerText || e.textContent)) || '').replace(/\s+/g, ' ').trim(); const out = [];
  [...document.querySelectorAll('select')].forEach((e, i) => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    if (e.disabled || e.multiple || r.width < 2 || r.height < 2 || s.visibility === 'hidden') return;
    const now = e.options[e.selectedIndex]; if (now && now.value && !/^\s*(select|choose|please|--)/i.test(now.text)) return;
    let q = T(e.labels && e.labels[0]) || e.getAttribute('aria-label') || ''; const own = T(e); let u = e;
    for (let k = 0; k < 6 && !q && u.parentElement; k++) { u = u.parentElement; if (u.tagName === 'FORM' || u.querySelectorAll('select').length > 1) break;
      const t = T(u).replace(own, ' ').trim(); if (t.length > 2 && t.length < 300) q = t; }
    if (q.includes(own)) q = q.replace(own, ' ').trim();
    if (q) out.push({i, question: q.slice(0, 300), options: [...e.options].filter(o => o.value && !/^\s*(select|choose|please|--)/i.test(o.text)).map(o => T(o))}); });
  return out; }"""
SELECT_PUT_JS = r"""
(a) => { const e = document.querySelectorAll('select')[a.i]; const T = t => (t || '').replace(/\s+/g, ' ').trim();
  const o = e && [...e.options].find(o => T(o.text) === T(a.text)); if (!o) return '';
  Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(e, o.value);
  for (const t of ['input', 'change']) e.dispatchEvent(new Event(t, {bubbles: true}));
  return T((e.options[e.selectedIndex] || {}).text); }"""


NOTE_JS = r"""
(note) => { const T = e => ((e && (e.innerText || e.textContent)) || '').replace(/\s+/g, ' ').trim();
  const want = /cover ?letter|additional (information|info|comments|details)|anything else|comments|message to|note to/i;
  for (const e of document.querySelectorAll('textarea')) { const r = e.getBoundingClientRect();
    if (r.width < 2 || r.height < 2 || e.disabled || e.readOnly || (e.value || '').trim()) continue;
    let q = T(e.labels && e.labels[0]) || e.getAttribute('aria-label') || '', u = e;
    for (let k = 0; k < 6 && !q && u; k++) { let p = u.previousElementSibling; while (p && !T(p)) p = p.previousElementSibling; q = T(p); u = u.parentElement; if (!u || u.tagName === 'FORM') break; }
    if (!want.test(q) || q.length > 200 || (e.maxLength > 0 && e.maxLength < note.length)) continue;
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(e, note);
    for (const t of ['input', 'change', 'blur']) e.dispatchEvent(new Event(t, {bubbles: true}));
    return e.value === note ? q.slice(0, 60) : ''; }
  return ''; }"""


async def fill_us_note(page, log=print) -> str:
    """"NO" TO THE US WORK PERMIT IS HALF OF THE TRUTH (2026-12-25, Rootstock). The other half - his US company, B2B from Germany, no visa needed - goes in
    his own words into the first open cover-letter or comments box of a US form. -> the box it went into, or ''."""
    if os.getenv("JHW_JOB_REGION", "").upper() != "US":
        return ""
    note = str(load()[0].get("us_cover_letter_note") or "").strip()
    if not note:
        return ""
    try:
        box = str(await page.evaluate(NOTE_JS, note) or "")
    except Exception as e:
        log("[known] his US paragraph was not written: %s" % " ".join(str(e).split())[:160])
        return ""
    if box:
        log("[known] his US paragraph (own US company, B2B, no visa needed) is in the box %r" % box)
    return box


CHECKS_JS = r"""
() => { const T = e => ((e && e.innerText) || '').replace(/\s+/g, ' ').trim(); const out = []; let n = 0;
  for (const f of document.querySelectorAll('fieldset,[role=group]')) { const c = [...f.querySelectorAll('input[type=checkbox]')]; if (c.length < 2 || c.some(x => x.checked)) continue;
    const h = f.querySelector('legend,label:not([for])') || document.getElementById(f.getAttribute('aria-labelledby') || '-'); const q = T(h) || f.getAttribute('aria-label') || '';
    const b = f.getBoundingClientRect(); if (!q || b.width < 2 || b.height < 2) continue;
    if (!(f.getAttribute('aria-required') === 'true' || c.some(x => x.required) || /[*\u2731]|\brequired\b/i.test(q))) continue;
    c.forEach((x, i) => x.setAttribute('data-jhw-chk', n + ':' + i));
    out.push({g: n, question: q.slice(0, 300), options: c.map(x => T((x.labels && x.labels[0]) || x.closest('label')) || x.value)}); n++; }
  return out; }"""
CHECK_SET_JS = r"""(id) => { const e = document.querySelector('[data-jhw-chk="' + id + '"]'); if (!e) return false;
  if (!e.checked) e.click(); if (!e.checked && e.labels && e.labels[0]) e.labels[0].click(); return !!e.checked; }"""


async def fill_checkgroups(page, employer: str = "", log=print, decide=None) -> list:
    """A REQUIRED QUESTION WITH TICK BOXES (2026-12-25, JetBrains "Which is your preferred location?"): one box from his file, else from `decide`.
    -> the questions still open. Their empty state was invisible: a tick box has a value even when it is not ticked."""
    try:
        groups = await page.evaluate(CHECKS_JS) or []
    except Exception as e:
        log("[known] tick boxes could not be read: %s" % " ".join(str(e).split())[:160])
        return []
    left = []
    for g in groups[:15]:
        v, why = answer(g["question"], g["options"], employer=employer)
        if not v and decide is not None:
            try:
                v, why = str(await decide(g["question"], g["options"]) or ""), "decided"
            except Exception as e:
                log("[known] %r: %s" % (g["question"][:50], type(e).__name__))
        ok = False
        if v and g["options"].count(v) == 1:
            try:
                ok = bool(await page.evaluate(CHECK_SET_JS, "%d:%d" % (g["g"], g["options"].index(v))))
            except Exception as e:
                log("[known] tick failed: %s" % " ".join(str(e).split())[:160])
            log("[known] %r -> %s   (%s)%s" % (g["question"][:60], v[:40], why, "" if ok else "  [DID NOT STICK]"))
        if not ok:
            left.append(g["question"][:70])
    return left


async def fill_selects(page, employer: str = "", log=print) -> int:
    """HIS WRITTEN ANSWERS IN EVERY LIST THAT IS STILL OPEN, optional ones too (2026-12-25: gender, race, veteran and disability were left on
    "Select ..." twice). Runs right before Submit. Each one is read back; a list his file does not answer is left alone."""
    try:
        rows = await page.evaluate(SELECTS_JS) or []
    except Exception as e:
        log("[known] lists could not be read: %s" % " ".join(str(e).split())[:160])
        return 0
    n = 0
    for g in rows[:40]:
        v, why = answer(g["question"], g["options"], employer=employer)
        if not v or g["options"].count(v) != 1:
            continue
        said, err = "", ""
        try:
            said = await page.evaluate(SELECT_PUT_JS, {"i": g["i"], "text": v}) or ""
        except Exception as e:
            err = " ".join(str(e).split())[:160]
        if said != v:
            try:                                   # the way a person does it without a mouse
                await page.locator("select").nth(g["i"]).focus()
                await page.keyboard.type(v[:30], delay=20)
                await page.keyboard.press("Tab")
                left = {x["i"] for x in await page.evaluate(SELECTS_JS) or []}
                said = v if g["i"] not in left else ""
            except Exception as e:
                err += " | keyboard: " + " ".join(str(e).split())[:160]
        ok = said == v
        log("[known] list %r -> %s   (%s, no model)%s" % (g["question"][:50], "***" if why == "his declaration" else v[:30], why,
                                                         "" if ok else "  [NOT SET: %s]" % (err or "it did not keep the choice")))
        n += 1 if ok else 0
    return n


def asked_by_options(options: list) -> str:
    """PURE. The question of a group WITHOUT a title, from its own answers (2026-12-25, Breezy: 4,000 characters of law above "I am not a protected
    veteran", so no question was found and his answer was left out). Only the four voluntary declarations; anything else is ''."""
    t = " | ".join(norm(o) for o in options)
    if "protected veteran" in t:
        return "Veteran status"
    if re.search(r"\b(have|had) (a )?disabilit|not have a disability", t):
        return "Disability status"
    if "hispanic or latino" in t and re.search(r"\bwhite\b", t) and "asian" in t:
        return "Race"
    if {"male", "female"} <= {norm(o) for o in options}:
        return "Gender"
    return ""


async def fill_radios(page, employer: str = "", log=print) -> int:
    """Every unanswered radio group his file answers. -> groups that HOLD the answer (read back)."""
    try:
        groups = await page.evaluate(RADIO_JS) or []
    except Exception as e:
        log("[known] radio groups could not be read (%s)" % type(e).__name__)
        return 0
    n = 0
    for g in groups[:25]:
        opts = [str(o) for o in g.get("options") or []]
        g["question"] = g.get("question") or asked_by_options(opts)
        if not g["question"]:
            continue
        v, why = answer(g["question"], opts, employer=employer)
        if not v or opts.count(v) != 1:
            continue
        try:
            ok = await page.evaluate(RADIO_SET_JS, "%s:%d" % (g["g"], opts.index(v)))
        except Exception as e:
            ok = False
            log("[known] radio click failed (%s)" % type(e).__name__)
        log("[known] %r -> %s   (%s, no model)%s" % (str(g.get("question"))[:60], "***" if why == "his declaration" else v[:30],
                                                   why, "" if ok else "  [DID NOT STICK]"))
        n += 1 if ok else 0
    return n


# ------------------------------------------------------------------------------------------------ selftest
FACTS = {"how_did_you_hear": "LinkedIn", "worked_for_company_before": "No", "previously_applied": "No",
         "relatives_working_at_employer": "No", "non_compete_restrictions": "No", "former_government_employee": "No",
         "requires_visa_sponsorship": "No", "us_requires_visa_sponsorship": "No", "authorized_in_us": "No",
         "authorized_in_uk": "No", "authorized_in_germany_eu": "Yes", "willing_to_travel_pct": "20",
         "willing_to_accept_travel_assignment": "Yes", "willing_to_relocate": "No", "citizenship": "Latvian (EU) and Israeli",
         "first_name": "Eva", "last_name": "Example", "full_name": "Eva Example", "email": "eva@example.org",
         "phone": "+49000", "us_phone": "+1000", "city": "Friedberg", "us_city": "Lewes", "country": "Germany",
         "gender": "Male", "veteran_status": "I am not a protected veteran", "disability_status": "No, I do not have a disability",
         "race_ethnicity": "White", "hispanic_latino": "No", "notice_period": "1 month"}
JOBS = ["S4Biz Group OÜ", "Amazon Web Services (AWS)", "NetApp", "Red Hat", "Canonical Ltd", "Huawei Technologies"]


def selftest() -> int:
    fails = []

    def a(q, o=None, **k):
        k.setdefault("region", "")
        return answer(q, o, facts=k.pop("facts", FACTS), employers=JOBS, **k)[0]

    def ck(got, want, what):
        if got != want:
            fails.append("%s: got %r, want %r" % (what, got, want))
    YN = ["Yes", "No"]
    # the real questions of 23 Dec
    for q in ("How did you find out about this job?", "How did you hear about us?*", "How did you learn about this opportunity?",
              "Where did you hear about this position", "Wie sind Sie auf uns aufmerksam geworden?", "Source"):
        ck(a(q, ["Indeed", "LinkedIn", "Referral"]), "LinkedIn", q)
    ck(a("How did you hear about us?", ["Select...", "Career fair", "Job Board (e.g. Indeed)"]), "Job Board (e.g. Indeed)", "LinkedIn not offered")
    ck(a("How did you hear about us?", ["Select one", "Radio", "Friend"]), "Radio", "his rule: else the first real option")
    for q in ("Have you worked at SailPoint before?", "Have you ever worked for SailPoint?", "Have you previously been employed by SailPoint?",
              "Are you a current or former employee of GuidePoint Security?", "Are you currently, or were you ever, an employee at GuidePoint Security?",
              "Have you previously worked for this organization?", "Haben Sie bereits bei uns gearbeitet?"):
        ck(a(q, YN), "No", q)
    ck(a("Have you ever worked for Amazon or its subsidiaries?", YN), "Yes", "AWS is in his work history")
    ck(a("Have you worked at Red Hat before?", YN), "Yes", "Red Hat is in his work history")
    ck(a("Have you worked for this company before?", YN, employer="netapp"), "Yes", "the employer comes from the page")
    ck(a("Are you currently employed by NetApp?", YN), "No", "current is not former")
    for q in ("Have you worked in an environment where clients were paying?", "Have you worked with Kubernetes?",
              "Have you worked on SAP projects?", "How many years have you worked as a project manager?"):
        ck(a(q, YN), "", "experience, not an employer: " + q)
    ck(a("Do you currently hold or plan to need a US work visa (like H-1B, L-1)?", YN), "No", "US visa")
    ck(a("Are you legally authorized to work in the U.S.?", YN), "No", "US authorisation as he wrote it")
    ck(a("Do you have the right to work in the UK?", YN), "No", "UK authorisation as he wrote it")
    ck(a("Are you authorized to work in Germany?", YN), "Yes", "EU")
    ck(a("Are you legally authorized to work in the country of this job?", YN), "Yes", "no country named, place unknown: his written EU answer")
    os.environ["JHW_JOB_LOCATION"] = "Remote, United Kingdom"
    ck(a("Are you legally authorized to work in the country of this job?", YN), "No", "...but a UK job is answered for the UK")
    os.environ.pop("JHW_JOB_LOCATION")
    ck(a("How much travel are you willing to do?", ["No travel", "Up to 25% travel", "25-50%", "More than 50%"]), "Up to 25% travel", "travel band")
    ck(a("Nationality", ["Kenya", "Latvia", "Lebanon"]), "Latvia", "nationality as a country list")
    ck(a("Nationality", ["Kenyan", "Israeli"]), "Israeli", "second citizenship when the first is not listed")
    ck(a("Contact Number"), "+49000", "phone")
    ck(a("Contact Number", region="US"), "+1000", "phone on a US job")
    ck(a("Phone country code", ["Albania +355", "Germany +49"]), "Germany +49", "the country selector takes the country, never the number")
    ck(a("Phone country code"), "", "...and nothing when no option is shown")
    # replayed from his Telegram export, 23 Dec 2026: 253 form questions since August
    X = dict(FACTS, salary_expectation="120000", us_salary_expectation_usd="130000", other_languages="None", lives_in="Germany", highest_degree="Bachelor's Degree",
             past_employers="Colt Technology Services, D-Link", preferred_first_name="Eva", title_salutation="Mr", agree_to_terms="Yes, I agree.",
             date_of_birth="1980-01-02", github="https://github.com/x", id_number_policy="Will be provided at offer stage", pronoun="He/Him/His", school="Champlain College", reason_for_leaving="I have not left.", telegram_nickname="nick", currently_employed="Yes",
             current_employer="S4Biz Group", references_answer="On request.", references_full="A B, X; C D, Y", reference_1_name="A B", reference_2_name="C D")
    ck(a("What is your current salary?", facts=dict(X, current_salary_eur="120000")), "120000", "his current salary, only from its own line")
    ck(a("Current CTC per month", facts=dict(X, current_salary_eur="120000")), "10000", "...per month")
    for q, o, want in (("Do you now or will you in the future require visa sponsorship to work in this role's location?", None, "No"),
                       ("Are you or have you ever been a GPS employee?", YN, "No"), ("Have you ever worked at Colt?", YN, "Yes"),
                       ("Please specify how you heard about us if you selected Other", None, "LinkedIn"),
                       ("What is your expected monthly gross wage in euros?", None, "10000"), ("Expected CTC (with currency)", None, "120000 EUR"),
                       ("Current CTC", None, ""), ("Reason for leaving", None, "I have not left."), ("Please provide your Telegram nickname for quick communication", None, "nick"),
                       ("Please indicate contact details of at least two valid references", None, "A B, X; C D, Y"), ("References", None, "On request."),
                       ("Reference 2 name", None, "C D"), ("Are you currently employed?", YN, "Yes"), ("Current employer", None, "S4Biz Group"), ("Salary expectations", ["80k-100k", "100k-130k", "130k+"], "100k-130k"),
                       ("Previous salary", None, ""), ("Hourly rate", None, ""),
                       ("Degree", ["Associate's Degree", "Bachelor's Degree", "BSc"], "Bachelor's Degree"), ("Degree", ["MSc", "BSc"], "BSc"),
                       ("School", ["Aalto University", "Champlain College"], "Champlain College"), ("Title *", ["Mr", "Ms", "Dr"], "Mr"),
                       ("ID no. / Passport no.", None, "Will be provided at offer stage"), ("Are you currently based in the Philippines?", YN, "No"),
                       ("Do you live near Paris, Munich/Frankfurt, or Amsterdam?", YN, "Yes"),
                       ("Lebst du bereits in Deutschland oder Spanien oder bist umzugsbereit?", ["Ja, ich lebe bereits in Deutschland", "Ja, ich würde umziehen", "Nein"], "Ja, ich lebe bereits in Deutschland"),
                       ("I accept the Candidate Privacy Notice", YN, "Yes"), ("Preferred pronouns", None, "He/Him/His"),
                       ("What preferred name should I enter in the required Preferred name field?", None, "Eva"), ("What contact number should I enter for you?", None, "+49000"),
                       ("What is the link to your Github profile?", None, "https://github.com/x"), ("Date of birth", None, "1980-01-02"),
                       ("Social security number", None, ""), ("Why did you leave AWS?", None, "")):
        ck(a(q, o, facts=X), want, q)
    ck(a("Salary expectation", facts=X, region="US"), "130000", "a US job: his US figure")
    if not a("Pick date...", facts=X) or a("Pick date...", facts=X) < "2026-12-24":
        fails.append("Ashby's bare date box is the start date, never the past")
    ck(a("What is your email address?"), "eva@example.org", "email")
    ck(a("First Name"), "Eva", "first name")
    ck(a("Name of your last manager"), "", "a sentence that contains 'name' is not his name")
    ck(a("Do you have relatives who work at Acme?", YN), "No", "relatives")
    ck(a("Gender", ["Female", "Male", "Decline"]), "Male", "his written declaration, exact option")
    ck(a("Veteran status", ["I identify as a protected veteran", "I am not a veteran", "Decline"]), "I am not a veteran", "veteran")
    ck(a("Gender", ["Female", "Male"], facts={}), "", "nothing written = nothing declared")
    ck(a("Gender"), "", "a declaration is never typed as free text")
    ck(a("How did you hear about us?", facts={}), "", "no fact on file = no answer (another user's profile)")
    for q in ("Password", "Enter the verification code", "Why do you want to work here?"):
        ck(a(q), "", "never touched: " + q)
    # the door
    for t, q, o in (("I need one answer to finish this application. (x)\n\nQ: Have you worked at SailPoint before?\n\n1. Yes\n2. No\nReply with the number, or type the answer.",
                     "Have you worked at SailPoint before?", ["Yes", "No"]),
                    ("Application question needs your answer:\nHave you worked here?\nOptions: ['Yes', 'No']", "Have you worked here?", ["Yes", "No"]),
                    ("Nationality\nOptions: Latvia | Kenya\n(reply within 3 min, or I answer from your resume)", "Nationality", ["Latvia", "Kenya"]),
                    ("Ashby required: Phone (Yes/No or short answer)", "Phone", []),
                    ("How did you find out about this job?", "How did you find out about this job?", [])):
        if parse_ask(t) != (q, o):
            fails.append("parse_ask %r -> %r" % (t[:40], parse_ask(t)))
    if parse_ask("I'm stuck on the x form.\nAction 'fill' on 'Phone' has been refused 5 times.\nWhat should I do?") != ("", []):
        fails.append("a stuck run must reach him")
    # every value comes from the FACTS, so a page option list can never be widened
    if any(v not in ("", "Yes", "No") for v in (a("Have you worked at X before?", YN), a("Travel?", YN))):
        fails.append("an answer outside the options")
    for f in fails:
        print("  FAIL  " + f)
    print("known selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(selftest())
