"""WHAT KIND OF ENGAGEMENT IS THIS JOB? - permanent, or contract / freelance / interim (2026-12-18).

His words: "search specifically for contract or freelancer work ... the AI classification and scoring
engine need to score and find those jobs separately ... a beginning towards candidates finding
companies for long term freelancer contract assignments and vice versa".

PURE and deterministic: no network, no model. The kind is decided by CODE from the words the market
actually uses, so a model never "decides" a posting is a contract (CLAUDE.md rule 4).

THE VOCABULARY is the one the contract desks of the big staffing houses advertise with: Hays splits
its boards into Contract/Temp vs Permanent and uses day rate, IR35, initial term and extension;
Robert Walters and Michael Page use Contract / Interim / Permanent and fixed-term; German desks (Hays
DE, GULP, freelancermap, SOLCOM) use freiberuflich, Projektlaufzeit, Auslastung, Stunden-/Tagessatz,
Arbeitnehmerueberlassung (ANUE); French portals use TJM, mission, portage salarial; Dutch use ZZP,
inhuur, opdracht; Polish B2B contracts say "umowa B2B". Every pattern below is one of those phrases.

PRECISION FIRST (zero false positives, the estate's doctrine): the bare word "contract" is NOT a
signal - "Contract Manager", "negotiate vendor contracts" and "employment contract" are permanent
jobs. Only engagement PHRASES count ("contract role", "6-month contract", "(Contract)" in a title).
An unknown is reported as UNKNOWN, never guessed into a kind.

Groups (the staffing houses' own split): contract = every non-permanent engagement (contract,
freelance, interim, fixed-term, contract-to-hire); permanent; unknown."""
from __future__ import annotations

import re

ENGAGEMENT_V = 1

KINDS = ("contract_to_hire", "interim", "freelance", "fixed_term", "contract", "permanent", "unknown")
CONTRACT_KINDS = ("contract_to_hire", "interim", "freelance", "fixed_term", "contract")
LABEL = {"contract_to_hire": "Contract-to-hire", "interim": "Interim", "freelance": "Freelance",
         "fixed_term": "Fixed-term", "contract": "Contract", "permanent": "Permanent", "unknown": "Not stated"}

# THE SEARCH OPTIONS (Job Scout's "Engagement" selector). Value -> (label, kinds it keeps).
MODES = {
    "any": ("Any engagement", None),
    "contract": ("All contract & temporary (contract, freelance, interim, fixed-term, contract-to-hire)",
                 set(CONTRACT_KINDS)),
    "freelance": ("Freelance / contractor (B2B, day rate, IR35)", {"freelance", "contract", "interim"}),
    "interim": ("Interim management", {"interim"}),
    "contract_to_hire": ("Contract-to-hire / temp-to-perm", {"contract_to_hire"}),
    "fixed_term": ("Fixed-term / temporary employment", {"fixed_term"}),
    "permanent": ("Permanent only", {"permanent"}),
}
CONTRACT_MODES = ("contract", "freelance", "interim", "contract_to_hire", "fixed_term")

_ROLE_AFTER_CONTRACT = (r"(?:manag\w*|administrat\w*|specialist|analyst|negotiat\w*|lawyer|attorney|counsel|officer|"
                        r"lead|coordinator|owner|engineer(?:ing)?\s+manager|compliance|law|drafting|review\w*|"
                        r"lifecycle|clm|accountant)")

# (kind, weight, regex). Title hits weigh x2 (see classify). Case-insensitive, unicode word edges.
_P = [
    # ---- contract-to-hire (most specific first)
    ("contract_to_hire", 4, r"contract[\s-]*(?:to|2)[\s-]*(?:hire|perm(?:anent)?)|temp[\s-]*to[\s-]*perm(?:anent)?|"
                            r"right[\s-]*to[\s-]*hire|\bc2h\b|option\s+to\s+(?:convert|go\s+permanent|be\s+made\s+permanent)|"
                            r"with\s+(?:a\s+)?view\s+to\s+(?:a\s+)?perm(?:anent)?|übernahmeoption|uebernahmeoption|"
                            r"mit\s+übernahme"),
    # ---- interim
    ("interim", 4, r"\binterim(?:s)?[\s-]*(?:manager|management|cio|cto|ciso|cfo|coo|director|head|lead|leader|"
                   r"programme|program|project|pmo|role|position|mission|assignment|basis)\b|"
                   r"\binterims?manage\w*|\bmanagement\s+de\s+transition\b|\bmanager\s+de\s+transition\b|"
                   r"\(interim\)|\binterim\s*\)"),
    # ---- freelance / self-employed
    ("freelance", 4, r"\bfreelanc\w*|\bfreiberuf\w*|\bselbst(?:st)?ändig\w*|\bself[\s-]employed\b|"
                     r"\bind[ée]pendant(?:e)?s?\b.{0,30}\bmission\b|\bmission\s+freelance\b|\bportage\s+salarial\b|"
                     r"\baut[oó]nomo\b|\bzzp(?:'?er)?\b|\bpartita\s+iva\b|\b1099\b|"
                     r"\bb2b[\s-]*(?:contract|vertrag|basis|agreement|cooperation|engagement)\b|"
                     r"\bumow\w*\s+b2b\b|\bon\s+a\s+b2b\s+basis\b|\bvia\s+(?:your|own)\s+(?:company|ltd|gmbh)\b|"
                     r"\b(?:your|own)\s+limited\s+company\b|\bltd\s+company\s+contractor\b"),
    # ---- fixed-term / temporary employment
    ("fixed_term", 3, r"\bfixed[\s-]*term\b|\bftc\b|\bbefristet\w*|\bzeitlich\s+befristet\b|\bcdd\b|"
                      r"\bmaternity\s+(?:cover|leave\s+cover)\b|\bparental\s+leave\s+cover\b|\belternzeitvertretung\b|"
                      r"\bcontrato\s+temporal\b|\btijdelijk\w*\s+(?:contract|dienstverband)\b|\btemporary\s+(?:role|position|"
                      r"contract|assignment|employment|job)\b|\b(?:temp|temporary)\s*/\s*contract\b|\btemp\s+(?:role|job|"
                      r"position|assignment)\b|\(temp\)|\barbeitnehmerüberlassung\b|\barbeitnehmerueberlassung\b|\banü\b"),
    # ---- contract (engagement phrases only - never the bare word)
    ("contract", 4, r"\bcontract(?:or)?\s+(?:role|position|job|assignment|opportunity|engagement|basis|length|duration|"
                    r"term|rate|extension|vacancy|requirement|project|programme|program)\b|"
                    r"\bon\s+a\s+contract(?:ing|ual)?\s+basis\b|\bcontract\s+(?:of|for)\s+\d+\s*(?:months?|weeks?)\b|"
                    r"\b\d+\s*(?:-|to|–)?\s*\d*\s*(?:months?|mo|weeks?)\s+(?:initial\s+)?contract\b|\binitial\s+contract\b|"
                    r"\binitial\s+(?:term|period|duration)?\s*(?:of\s+)?\d+\s*(?:months?|weeks?)\b|"
                    r"(?<!general )(?<!sub)(?<!sub-)(?<!trade )(?<!our )(?<!with )(?<!manage )(?<!managing )(?<!and )(?<!coordinate )(?<!for )\bcontractors?\b(?!\s+(?:management|manager|safety|compliance|onboarding|and\b))|"
                    r"\bday\s*rate\b|\bdaily\s+rate\b|\bper\s+(?:day|diem)\b(?!\s+allowance)|\bp/d\b|\bpd\s+rate\b|"
                    r"\btagessatz\w*|\bstundensatz\w*|\btjm\b|\btaux\s+journalier\b|\btarif\s+journalier\b|"
                    r"\b(?:inside|outside)\s+(?:of\s+)?ir35\b|\bir35\b|\bumbrella\s+(?:company|rate|compan\w+)\b|"
                    r"\bstatement\s+of\s+work\b|\bsow\b|\bprojektvertrag\b|\bwerkvertrag\b|\bdienstvertrag\b|"
                    r"\bprojektlaufzeit\b|\blaufzeit\s*:|\bauslastung\s*:|\bprojektstart\s*:|\bprojekteinsatz\b|"
                    r"\binhuur\b|\bopdracht\b|\brolling\s+(?:contract|extension)\b|\bextension\s+(?:likely|possible|"
                    r"expected|option)\b|\bpossibility\s+(?:of|for)\s+extension\b|\bverlängerungsoption\b|"
                    r"\boption\s+auf\s+verlängerung\b|\bcontract\s*\)|\(\s*contract|"
                    r"\b(?:job|employment|engagement|position|contract)\s+type\s*:\s*(?:contract|contractor|freelance)\b"),
    # ---- permanent
    ("permanent", 4, r"\bpermanent\s+(?:role|position|job|contract|employment|opportunity|basis|vacancy|hire|"
                     r"full[\s-]*time)\b|\bperm\s+(?:role|position|job)\b|\(perm(?:anent)?\)|"
                     r"\b(?:job|employment)\s+type\s*:\s*permanent\b|\bfestanstellung\w*|\bfest\s+angestellt\b|\bfestangestellt\w*|\bunbefristet\w*|"
                     r"\bcdi\b|\bcontrato\s+indefinido\b|\bvaste\s+(?:baan|aanstelling|dienst)\b|\bvast\s+contract\b|"
                     r"\bumow\w*\s+o\s+prac\w*\b|\bindefinite\s+contract\b|\bopen[\s-]ended\s+contract\b"),
    ("permanent", 1, r"\bannual\s+(?:salary|bonus)\b|\bbase\s+salary\b|\bsalary\s+range\b|\bpension\s+(?:scheme|plan|"
                     r"contribution)\b|\b401\s*\(?k\)?\b|\bstock\s+options?\b|\bequity\s+(?:package|grant|options?)\b|"
                     r"\bpaid\s+time\s+off\b|\bpto\b|\b\d{2}\s+(?:days\s+(?:of\s+)?(?:annual\s+)?leave|urlaubstage|"
                     r"tage\s+urlaub)\b|\bjahresgehalt\b|\bbetriebliche\s+altersvorsorge\b|\bparental\s+leave\b(?!\s+cover)"),
]
_RX = [(k, w, re.compile(p, re.I | re.M)) for k, w, p in _P]
# TITLE-ONLY anchors: "Contract Project Manager", "Project Manager - Contract", "Interim CIO". In a
# description these would fire on any sentence that starts "Contract negotiations ..." - so they never see one.
_TITLE_ONLY = [(k, w, re.compile(p, re.I)) for k, w, p in [
    ("contract", 4, r"^\s*contract\s+(?!" + _ROLE_AFTER_CONTRACT + r")\w|[-–|,]\s*contract\s*$"),
    ("interim", 4, r"^\s*interim\b|[-–|,]\s*interim\s*$"),
    ("permanent", 4, r"^\s*permanent\b|[-–|,]\s*perm(?:anent)?\s*$"),
    ("freelance", 4, r"[-–|,]\s*freelance\s*$"),
]]

_JOBTYPE = {"contract": ("contract", 3), "contractor": ("contract", 3), "freelance": ("freelance", 3),
            "freelancer": ("freelance", 3), "temporary": ("fixed_term", 3), "temp": ("fixed_term", 3),
            "fixed_term": ("fixed_term", 3), "fixedterm": ("fixed_term", 3), "fixed term": ("fixed_term", 3),
            "interim": ("interim", 3), "permanent": ("permanent", 3), "fulltime": ("permanent", 1),
            "full_time": ("permanent", 1), "full-time": ("permanent", 1), "full time": ("permanent", 1)}
# Platforms whose every listing is a freelance engagement (Ever Jobs `site`).
FREELANCE_SITES = {"upwork", "freelancercom", "freelancer", "malt", "freelancermap", "gulp", "contra", "toptal"}

_CUR = {"€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR", "£": "GBP", "gbp": "GBP", "$": "USD", "usd": "USD",
        "chf": "CHF", "pln": "PLN", "zł": "PLN", "zl": "PLN", "sek": "SEK", "nok": "NOK", "dkk": "DKK", "ils": "ILS",
        "₪": "ILS", "cad": "CAD", "aud": "AUD"}
_CUR_RX = r"(€|£|\$|₪|eur(?:os?)?\b|gbp\b|usd\b|chf\b|pln\b|zł|sek\b|nok\b|dkk\b|ils\b|cad\b|aud\b)"
_NUM = r"(\d{1,3}(?:[.,\s]\d{3})*(?:[.,]\d+)?|\d+(?:[.,]\d+)?)\s*(k)?"
_DAY = r"(?:per\s+day|/\s*day|a\s+day|p\.?\s*/?\s*d\.?|pd\b|daily|day\s*rate|/\s*tag|pro\s+tag|am\s+tag|tagessatz|" \
       r"/\s*jour|par\s+jour|tjm|/\s*dag|per\s+dag|/\s*d\b|dziennie)"
_HOUR = r"(?:per\s+hour|/\s*h(?:ou)?r\b|/\s*h\b|an\s+hour|hourly|ph\b|p\.?\s*/?\s*h\.?|/\s*std\.?|pro\s+stunde|" \
        r"stundensatz|/\s*heure|par\s+heure|/\s*uur|per\s+uur|za\s+godzin\w*)"
_RATE_RX = [
    # €650 per day / 650 EUR/Tag / £500-550 p/d
    re.compile(_CUR_RX + r"\s*" + _NUM + r"(?:\s*(?:-|–|to|bis)\s*" + _CUR_RX + r"?\s*" + _NUM + r")?\s*" +
               r"(?:" + _DAY + r"|(" + _HOUR + r"))", re.I),
    re.compile(_NUM + r"(?:\s*(?:-|–|to|bis)\s*" + _NUM + r")?\s*" + _CUR_RX + r"\s*" +
               r"(?:" + _DAY + r"|(" + _HOUR + r"))", re.I),
    # Tagessatz: 800 EUR / TJM 600€ / day rate up to £600
    re.compile(r"(tagessatz|tjm|day\s*rate|daily\s+rate|stundensatz|hourly\s+rate)\D{0,25}?" + _CUR_RX + r"?\s*" + _NUM +
               r"(?:\s*(?:-|–|to|bis)\s*" + _NUM + r")?\s*" + _CUR_RX + r"?", re.I),
]
_DUR_RX = re.compile(r"(\d{1,2})\s*(?:\+|(?:-|–|to|bis)\s*(\d{1,2}))?\s*(months?|mos?\b|monate?n?|mois|meses|maanden|mesi|"
                     r"miesi\w*|weeks?|wochen)\b", re.I)
_DUR_CTX = re.compile(r"contract|duration|laufzeit|term|initial|assignment|mission|engagement|project|projekt|"
                      r"einsatz|opdracht|durée|duración|durata|extension|freelance|interim|ftc|fixed|befristet|rolling|"
                      r"inhuur|cover", re.I)


def _num(s, k=None):
    s = str(s or "").strip()
    if not s:
        return None
    s = re.sub(r"\s", "", s)
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", s):
        s = re.sub(r"[.,]", "", s)
    else:
        s = s.replace(",", ".")
    try:
        v = float(s)
    except ValueError:
        return None
    return v * 1000 if k else v


def _rate(text: str, compensation=None) -> dict | None:
    """The stated rate: {min, max, currency, unit: day|hour, source}. Only what the posting SAYS."""
    c = compensation if isinstance(compensation, dict) else {}
    iv = str(c.get("interval") or "").lower()
    if iv in ("daily", "hourly") and (c.get("minAmount") or c.get("maxAmount")):
        try:
            lo = float(c.get("minAmount") or c.get("maxAmount"))
            hi = float(c.get("maxAmount") or c.get("minAmount"))
            return {"min": lo, "max": hi, "currency": str(c.get("currency") or "").upper()[:3],
                    "unit": "day" if iv == "daily" else "hour", "source": "listing"}
        except (TypeError, ValueError):
            pass
    t = str(text or "")
    for i, rx in enumerate(_RATE_RX):
        for m in rx.finditer(t):
            g = m.groups()
            if i == 0:
                cur, a, ak, cur2, b, bk, hour = g[0], g[1], g[2], g[3], g[4], g[5], g[6]
            elif i == 1:
                a, ak, b, bk, cur, hour = g[0], g[1], g[2], g[3], g[4], g[5]
            else:
                word, cur, a, ak, b, bk, cur3 = g
                cur = cur or cur3
                hour = word if re.match(r"stunden|hourly", word, re.I) else None
            if not cur:
                continue
            lo, hi = _num(a, ak), _num(b, bk)
            if lo is None:
                continue
            hi = hi if hi is not None and hi >= lo else lo
            unit = "hour" if hour else "day"
            # a day rate of 5 or of 50,000 is a parse of something else (a salary, a year)
            if unit == "day" and not 50 <= lo <= 5000 or unit == "hour" and not 5 <= lo <= 1000:
                continue
            return {"min": lo, "max": hi, "currency": _CUR.get(cur.lower(), cur.upper())[:3], "unit": unit,
                    "source": "text"}
    return None


def _duration(text: str):
    """Months of the engagement, the SHORTER bound of a range ("6-12 months" -> 6). Only near a
    contract word, so "5 years of experience" or "3 months probation" is never a duration."""
    best = None
    for m in _DUR_RX.finditer(str(text or "")):
        ctx = str(text)[max(0, m.start() - 60):m.end() + 40]
        if not _DUR_CTX.search(ctx) or re.search(r"probation|probezeit|notice|kündigungsfrist|experience|erfahrung",
                                                  ctx, re.I):
            continue
        n = int(m.group(1))
        unit = m.group(3).lower()
        months = round(n / 4.33, 1) if unit.startswith(("week", "woch")) else float(n)
        if 0.25 <= months <= 60:
            best = months if best is None else min(best, months)
    return best


def _ir35(text: str) -> str:
    t = str(text or "").lower()
    if re.search(r"outside\s+(?:of\s+)?ir35", t):
        return "outside"
    if re.search(r"inside\s+(?:of\s+)?ir35", t):
        return "inside"
    return ""


def classify(title: str, description: str = "", job_type=None, employment_type: str = "", compensation=None,
             site: str = "") -> dict:
    """-> {kind, group, label, signals[], confidence, duration_months, rate, ir35, v}. PURE, never raises.
    `job_type` is Ever Jobs' jobType[] (or a string); `employment_type` the ATS field; `site` the source."""
    try:
        return _classify(title, description, job_type, employment_type, compensation, site)
    except Exception as e:                    # a classifier must never take a search down
        return {"kind": "unknown", "group": "unknown", "label": LABEL["unknown"], "signals": [],
                "confidence": "none", "duration_months": None, "rate": None, "ir35": "", "v": ENGAGEMENT_V,
                "error": "%s: %s" % (type(e).__name__, str(e)[:80])}


def _classify(title, description, job_type, employment_type, compensation, site):
    score = {k: 0 for k in KINDS}
    sig = []

    def hit(kind, w, why):
        score[kind] += w
        if len(sig) < 8 and why not in sig:
            sig.append(why)

    ttl, desc = str(title or ""), str(description or "")[:20000]
    for kind, w, rx in _RX:
        m = rx.search(ttl)
        if m:
            hit(kind, w * 2, "title: %s" % m.group(0).strip()[:40])
        m = rx.search(desc)
        if m:
            hit(kind, w, "posting: %s" % m.group(0).strip()[:40])
    for kind, w, rx in _TITLE_ONLY:
        m = rx.search(ttl)
        if m:
            hit(kind, w * 2, "title: %s" % m.group(0).strip()[:40])
    jts = job_type if isinstance(job_type, (list, tuple)) else ([job_type] if job_type else [])
    for jt in list(jts) + ([employment_type] if employment_type else []):
        key = re.sub(r"[^a-z_ -]", "", str(jt or "").lower()).strip()
        if key in _JOBTYPE:
            k, w = _JOBTYPE[key]
            hit(k, w, "listed as: %s" % key)
    if str(site or "").lower() in FREELANCE_SITES:
        hit("freelance", 4, "freelance platform: %s" % site)
    rate = _rate(ttl + "\n" + desc, compensation)
    if rate:
        hit("contract", 3 if rate["unit"] == "day" else 1, "rate: %s%g/%s" % (rate["currency"] + " " if rate["currency"] else "",
                                                                             rate["min"], rate["unit"]))
    iv = str((compensation or {}).get("interval") or "").lower() if isinstance(compensation, dict) else ""
    if iv == "yearly":
        hit("permanent", 1, "listed with a yearly salary")
    con = sum(score[k] for k in CONTRACT_KINDS)
    perm = score["permanent"]
    # contract-to-hire mentions "permanent" by definition: its own signal outranks the permanent one
    if score["contract_to_hire"] >= 4:
        perm = 0
    if con >= 3 and con > perm:
        # the most SPECIFIC contract kind that has evidence wins; plain "contract" only when nothing finer
        kind = next(k for k in ("contract_to_hire", "interim", "freelance", "fixed_term", "contract") if score[k] > 0)
        group = "contract"
        margin = con - perm
    elif perm >= 3 and perm > con:
        kind, group, margin = "permanent", "permanent", perm - con
    else:
        kind, group, margin = "unknown", "unknown", 0
    conf = "none" if kind == "unknown" else ("high" if margin >= 6 and min(con, perm) == 0 else
                                            "medium" if margin >= 3 else "low")
    return {"kind": kind, "group": group, "label": LABEL[kind], "signals": sig, "confidence": conf,
            "duration_months": _duration(desc) if group != "permanent" else None,
            "rate": rate if group != "permanent" else None, "ir35": _ir35(desc), "v": ENGAGEMENT_V}


def small(eng: dict) -> dict:
    """What a Scout row / a score carries: the decision and its evidence, nothing bulky."""
    e = eng if isinstance(eng, dict) else {}
    return {k: e.get(k) for k in ("kind", "group", "label", "confidence", "duration_months", "rate", "ir35")
            if e.get(k) not in (None, "", [])} | {"signals": list(e.get("signals") or [])[:4]}


def summary(eng: dict) -> str:
    """'Freelance · 6 mo · EUR 700/day · outside IR35' - one line a person reads in a second."""
    e = eng if isinstance(eng, dict) else {}
    if not e.get("kind") or e.get("kind") == "unknown":
        return ""
    parts = [LABEL.get(e["kind"], e["kind"])]
    if e.get("duration_months"):
        parts.append("%g mo" % e["duration_months"])
    r = e.get("rate") or {}
    if r.get("min"):
        amt = ("%g" % r["min"]) + (("-%g" % r["max"]) if r.get("max") and r["max"] != r["min"] else "")
        parts.append("%s%s/%s" % ((r.get("currency") + " ") if r.get("currency") else "", amt, r.get("unit", "day")))
    if e.get("ir35"):
        parts.append("%s IR35" % e["ir35"])
    return " · ".join(parts)


def mode(value) -> str:
    v = str(value or "any").strip().lower()
    return v if v in MODES else "any"


def matches(eng: dict, mode_value, keep_unknown: bool = False):
    """-> '' to keep, or the reason it does not fit the selected engagement. A job that does not say is
    PERMANENT by the market's own convention (Hays, Robert Walters: a contract is always labelled), so
    'Permanent only' keeps it; the contract modes keep it only when he ticked 'keep jobs that don't say'
    - the full posting is classified again before anything is applied."""
    md = mode(mode_value)
    if md == "any":
        return ""
    kind = str((eng or {}).get("kind") or "unknown")
    if kind == "unknown":
        return "" if (md == "permanent" or keep_unknown) else "engagement"
    return "" if kind in MODES[md][1] else "engagement"


# ------------------------------------------------------------- HIS SIDE: contract preferences
PREF_KEYS = ("open_to_contract", "min_day_rate", "day_rate_currency", "min_contract_months", "contract_entity",
             "contract_remote")


def _strip(v: str) -> str:
    """candidate.md is written for a human (class 36): drop an inline '# comment' and the quotes."""
    v = re.sub(r"\s+#.*$", "", str(v or "")).strip()
    return v.strip("\"'").strip()


def prefs_from_text(profile: str) -> dict:
    """The `## contract_preferences` section of candidate.md -> {key: value}. Absent = {} (never assumed)."""
    out, inside = {}, False
    for ln in str(profile or "").splitlines():
        s = ln.strip()
        if s.startswith("## "):
            inside = s[3:].strip().lower() == "contract_preferences"
            continue
        if inside and s.startswith("- ") and ":" in s:
            k, _, v = s[2:].partition(":")
            k = k.strip().lower()
            if k in PREF_KEYS and _strip(v):
                out[k] = _strip(v)
    return out


def openness(prefs: dict) -> str:
    """'only' | 'both' | 'no' | '' (not said)."""
    v = str((prefs or {}).get("open_to_contract") or "").strip().lower()
    if not v:
        return ""
    if v.startswith("no") or "permanent only" in v:
        return "no"
    if "only" in v:
        return "only"
    if v.startswith("yes") or "both" in v:
        return "both"
    return ""


HOURS_PER_DAY = 8          # the contract market's own conversion (an 8-hour day); every use says so


def contract_fit(eng: dict, prefs: dict, mode_value="any") -> str:
    """-> '' or the REASON this job cannot be his, decided by CODE from what HE wrote and what the
    posting SAYS. Never from a guess: an unstated rate, duration or kind passes."""
    e, p = eng if isinstance(eng, dict) else {}, prefs if isinstance(prefs, dict) else {}
    group, kind = e.get("group"), e.get("kind")
    md, op = mode(mode_value), openness(p)
    if md in CONTRACT_MODES and kind == "permanent":
        return "Permanent role - this search is for contract work"
    if md == "permanent" and group == "contract":
        return "%s role - this search is for permanent jobs" % LABEL.get(kind, "Contract")
    if group == "contract" and op == "no":
        return "%s role - you want permanent jobs only" % LABEL.get(kind, "Contract")
    if kind == "permanent" and op == "only":
        return "Permanent role - you want contract work only"
    if group != "contract":
        return ""
    r = e.get("rate") or {}
    try:
        floor = float(re.sub(r"[^\d.]", "", str(p.get("min_day_rate") or "")) or 0)
    except ValueError:
        floor = 0
    cur = str(p.get("day_rate_currency") or "").upper()[:3]
    if floor and r.get("max") and cur and r.get("currency") == cur:
        top = float(r["max"]) * (HOURS_PER_DAY if r.get("unit") == "hour" else 1)
        if top < floor:
            how = " (%g/hour x %d h)" % (r["max"], HOURS_PER_DAY) if r.get("unit") == "hour" else ""
            return "Rate %s %g/day%s below your %s %g" % (cur, top, how, cur, floor)
    try:
        mn = float(re.sub(r"[^\d.]", "", str(p.get("min_contract_months") or "")) or 0)
    except ValueError:
        mn = 0
    if mn and e.get("duration_months") and float(e["duration_months"]) < mn:
        return "%g-month engagement - you want at least %g" % (e["duration_months"], mn)
    return ""


def contractor_card(prefs: dict, profile_bank: dict | None = None) -> dict:
    """THE OTHER DIRECTION, its first brick: what a COMPANY looking for a contractor would need to know,
    built only from what he answered. Not published anywhere yet - the owner sees it on his profile."""
    p, b = prefs or {}, profile_bank or {}
    op = openness(p)
    return {"available_for_contract": op in ("only", "both"), "openness": op or "not stated",
            "headline": str(b.get("current_title") or "")[:120],
            "years_experience": str(b.get("years_experience") or "")[:10],
            "min_day_rate": str(p.get("min_day_rate") or ""), "currency": str(p.get("day_rate_currency") or ""),
            "min_contract_months": str(p.get("min_contract_months") or ""),
            "entity": str(p.get("contract_entity") or ""), "remote": str(p.get("contract_remote") or ""),
            "complete": bool(op and p.get("min_day_rate") and p.get("day_rate_currency"))}


# ----------------------------------------------------------------------------------- self-test
def _selftest() -> int:
    fails = []

    def ck(c, m, d=""):
        print(("  ok   " if c else "  FAIL ") + m + (" - %s" % d if d else ""))
        if not c:
            fails.append(m)

    K = lambda *a, **k: classify(*a, **k)["kind"]                                 # noqa: E731
    # titles the contract desks actually post
    for t, want in [("Freelance Project Manager (m/w/d)", "freelance"), ("Interim IT Programme Manager", "interim"),
                    ("Project Manager - Contract", "contract"), ("Contract Project Manager", "contract"),
                    ("IT Project Manager (Contract)", "contract"), ("Projektleiter IT (freiberuflich)", "freelance"),
                    ("Infrastructure PM - 6 month contract", "contract"), ("PMO Lead - Contract to Hire", "contract_to_hire"),
                    ("Project Manager, Fixed-Term (12 months)", "fixed_term"), ("Chef de projet - mission freelance", "freelance"),
                    ("Senior Project Manager - Permanent", "permanent"), ("Projektmanager (Festanstellung)", "permanent"),
                    ("Interim CIO", "interim"), ("Project Manager - Maternity Cover", "fixed_term")]:
        got = K(t)
        ck(got == want, "title %r -> %s" % (t, want), got)
    # THE BARE WORD IS NOT A SIGNAL (precision): role names and permanent prose
    for t, d in [("Contract Manager", ""), ("Contracts Manager - Construction", ""), ("Senior Project Manager", ""),
                 ("IT Project Manager", "You will negotiate vendor contracts and manage the contract lifecycle. "
                                        "Your employment contract includes 30 days of leave."),
                 ("Contract Management Specialist", "")]:
        got = K(t, d)
        ck(got in ("unknown", "permanent"), "no false contract: %r" % t, got)
    # postings: rate, duration, IR35, German desk vocabulary
    e = classify("Cloud Migration Project Manager", "Initial 6 month contract, likely extension. Outside IR35. "
                 "Rate: £550-650 per day. Hybrid, London.")
    ck(e["kind"] == "contract" and e["duration_months"] == 6, "UK contract posting -> contract, 6 months", str(e))
    ck(e["rate"] and e["rate"]["min"] == 550 and e["rate"]["max"] == 650 and e["rate"]["currency"] == "GBP"
       and e["rate"]["unit"] == "day", "rate GBP 550-650/day", str(e["rate"]))
    ck(e["ir35"] == "outside", "IR35 outside")
    e = classify("Projektleiter Netzwerk", "Projektstart: ASAP\nLaufzeit: 6-12 Monate\nAuslastung: 100%\n"
                 "Tagessatz: 850 EUR, Remote-Anteil 80%")
    ck(e["kind"] == "contract" and e["duration_months"] == 6 and e["rate"]["min"] == 850 and e["rate"]["currency"] == "EUR",
       "German project desk -> contract, 6 mo, EUR 850", str(e))
    e = classify("Chef de projet infrastructure", "Mission de 9 mois, TJM 650€, démarrage ASAP")
    ck(e["kind"] == "contract" and e["rate"] and e["rate"]["min"] == 650, "French TJM -> contract, 650", str(e))
    e = classify("DevOps Engineer", "Hourly rate: $85/hr, 3 month contract, W2 or 1099")
    ck(e["group"] == "contract" and e["rate"]["unit"] == "hour" and e["rate"]["min"] == 85, "US hourly -> contract, 85/h", str(e))
    ck(K("Project Manager", "Permanent position, base salary + bonus, pension scheme, 30 days annual leave") == "permanent",
       "permanent prose -> permanent")
    ck(K("Project Manager", "", job_type=["contract"]) == "contract", "board jobType contract -> contract")
    ck(K("Project Manager", "", job_type=["fulltime"]) == "unknown", "fulltime alone is too weak to call permanent")
    ck(K("Project Manager", "", employment_type="Temporary") == "fixed_term", "ATS employmentType Temporary -> fixed-term")
    ck(K("Website build", "", site="upwork") == "freelance", "upwork listing -> freelance")
    ck(K("Project Manager", "", compensation={"interval": "daily", "minAmount": 600, "maxAmount": 700,
                                              "currency": "EUR"}) == "contract", "daily compensation -> contract")
    ck(classify("PM", "Experience: 5 years of experience required. 3 months probation.")["duration_months"] is None,
       "experience/probation is never a duration")
    ck(classify("PM", "Salary 65,000 EUR per year")["rate"] is None, "a yearly salary is not a day rate")
    ck(K("Project Manager", "contract-to-hire, with a view to permanent after 6 months") == "contract_to_hire",
       "contract-to-hire outranks 'permanent'")
    ck(K("Project Manager", "Contract to hire. Converts to a permanent position after 6 months.") == "contract_to_hire",
       "contract-to-hire wins even when the posting also says 'permanent position'")
    for d in ["Contract negotiations with suppliers are part of the job.", "Interim reporting to the board.",
              "Permanent improvement of our processes.", "Responsibilities:\nContract review and vendor management."]:
        ck(K("Project Manager", d) == "unknown", "a sentence that STARTS with the word is not an engagement: %r" % d[:30],
           K("Project Manager", d))
    ck(K("Project Manager", "Job type: Contract\nLocation: Berlin") == "contract", "'Job type: Contract' -> contract")
    ck(K("Project Manager", "B2B SaaS company selling to enterprises") == "unknown", "'B2B SaaS' is not a B2B contract")
    ck(K("Project Manager", "Cooperation on a B2B basis (umowa B2B), 120-140 PLN/h") == "freelance", "Polish B2B -> freelance")
    ck(classify(None, None)["kind"] == "unknown", "None in, unknown out (never raises)")
    # modes
    fr = classify("Freelance PM")
    pm = classify("PM", "Permanent position")
    un = classify("PM")
    ck(matches(fr, "contract") == "" and matches(fr, "freelance") == "" and matches(fr, "permanent") == "engagement",
       "freelance kept by contract/freelance, dropped by permanent")
    ck(matches(pm, "contract") == "engagement" and matches(pm, "permanent") == "", "permanent kept only by permanent")
    ck(matches(un, "permanent") == "" and matches(un, "contract") == "engagement" and matches(un, "contract", True) == "",
       "unstated: kept by permanent, by contract only when keep_unknown")
    ck(matches(fr, "nonsense") == "" and mode("nonsense") == "any", "an unknown mode is 'any', never a filter")
    # his preferences
    prof = ("## logistics\n- salary_expectation: 1\n\n## contract_preferences\n- open_to_contract: Yes - contract and permanent\n"
            "- min_day_rate: 700  # my floor\n- day_rate_currency: \"EUR\"\n- min_contract_months: 6\n\n## languages\n- x: y\n")
    p = prefs_from_text(prof)
    ck(p == {"open_to_contract": "Yes - contract and permanent", "min_day_rate": "700", "day_rate_currency": "EUR",
             "min_contract_months": "6"}, "prefs parsed, comment and quotes stripped", str(p))
    ck(prefs_from_text("## logistics\n- min_day_rate: 1\n") == {}, "a key outside the section is not a preference")
    low = classify("PM", "6 month contract, 500 EUR per day")
    ck("below your EUR 700" in contract_fit(low, p), "rate below his floor -> refused", contract_fit(low, p))
    hr = classify("PM", "6 month contract, 80 EUR/h")
    ck("80/hour x 8 h" in contract_fit(hr, p), "hourly converted at 8 h and SAID so", contract_fit(hr, p))
    gbp = classify("PM", "6 month contract, £400 per day")
    ck(contract_fit(gbp, p) == "", "another currency is never compared (no invented FX)")
    short = classify("PM", "3 month contract, 900 EUR per day")
    ck("3-month" in contract_fit(short, p), "too short -> refused", contract_fit(short, p))
    ok = classify("PM", "12 month contract, 750-850 EUR per day")
    ck(contract_fit(ok, p) == "", "a fitting contract passes")
    ck(contract_fit(classify("PM", "6 month contract"), p) == "", "unstated rate passes (never guessed)")
    ck(contract_fit(fr, {"open_to_contract": "No - permanent only"}).endswith("permanent jobs only"), "not open -> refused")
    ck(contract_fit(pm, {"open_to_contract": "Only contract / freelance"}) == "Permanent role - you want contract work only",
       "contract-only refuses permanent")
    ck(contract_fit(pm, {}, "freelance").startswith("Permanent role - this search"), "search mode refuses a stated permanent")
    ck(contract_fit(un, {}, "freelance") == "", "an unstated kind is never refused by the mode")
    ck(summary(ok).startswith("Contract · 12 mo · EUR 750-850/day"), "summary line", summary(ok))
    ck(contractor_card(p, {"current_title": "IT PM"})["complete"] is True, "contractor card complete")
    print("engagement selftest: %d failure(s)" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(_selftest())
