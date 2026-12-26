"""What he has said ONCE and must never be asked again (2026-12-14). ONE home for:

  * his LANGUAGES  - read from candidate.md `## languages` (the one home for the facts). A language whose
    level is None / No / - is one he does NOT speak. "Do you speak French?" -> "No", "Deutschkenntnisse"
    -> his written level. Never a model, never him again.
  * the LANGUAGE VETO - a posting that REQUIRES a language he does not speak (or is written in it) is
    rejected at qualify, before anything is tailored or applied. Deterministic, logged with its reason.
  * STANDING RULES - a free-text instruction on Telegram ("Don't ever apply for jobs that require French")
    is PARSED here into a stored rule (out/rules.json), not passed to the form agent as a one-off.
    MEASURED 2026-12-13/14: he wrote that four times; the bot replied "noted for future runs" (a chat
    model's promise, nothing stored) and the form agent then CLICKED 'APPLY FOR THIS JOB' on the same
    French posting, which came back with TICK NEEDED seven more times.
  * the START DATE - "Verfügbar ab" / "availability to start" was asked ~11 times in 3 days because the
    deterministic rung only knew English words; it is computed (today + 30 days) and written in the
    FORMAT the field parses (Personio: dd.mm.yyyy - '11-01-2027' left the box empty).

PURE except rules.json I/O. No model, no network. Selftest: python3 standing.py
"""
from __future__ import annotations
import json
import os
import re
from datetime import date, timedelta

OUT = os.getenv("JHW_OUT", os.getenv("JHW_OUT_DIR", "/agent/out"))
RULES_FILE = os.getenv("JHW_RULES_FILE", "") or os.path.join(OUT, "rules.json")
START_DAYS = int(os.getenv("JHW_START_DAYS", "30"))

# every spelling a posting or a form uses for a language: EN, DE, FR, the language's own name
LANGS = {
    "french": r"french|fran[cç]ais|franz(ö|o|oe)sisch|francophone|fran[cç]aise",
    "spanish": r"spanish|espa(ñ|n)ol|spanisch|castellano",
    "italian": r"italian|italiano|italienisch",
    "dutch": r"dutch|nederlands|niederl(ä|a|ae)ndisch|flemish",
    "portuguese": r"portuguese|portugu(ê|e)s|portugiesisch",
    "polish": r"polish|polski|polnisch",
    "swedish": r"swedish|svenska|schwedisch",
    "danish": r"danish|dansk|d(ä|a|ae)nisch",
    "norwegian": r"norwegian|norsk|norwegisch",
    "finnish": r"finnish|suomi|finnisch",
    "czech": r"czech|(č|c)e(š|s)tina|tschechisch",
    "japanese": r"japanese|japanisch",
    "chinese": r"chinese|mandarin|chinesisch",
    "arabic": r"arabic|arabisch",
    "turkish": r"turkish|t(ü|u)rk(ç|c)e|t(ü|u)rkisch",
    "german": r"german|deutsch|allemand",
    "english": r"english|englisch|anglais",
    "russian": r"russian|russisch|русск",
    "hebrew": r"hebrew|hebr(ä|a|ae)isch|עברית",
}
NONE_LEVEL = re.compile(r"^\s*(none|no|nein|non|-|—|0|not spoken|keine?)\s*$", re.I)


def _rx(lang: str) -> str:
    return LANGS.get(lang, re.escape(lang))


# ─────────────────────────────────────────────────────────────── his languages (candidate.md)
def languages(path: str = "") -> dict:
    """{'english': 'Fluent', ..., 'french': 'None'} from candidate.md `## languages`. {} if unreadable."""
    path = path or os.getenv("JHW_PROFILE", "/agent/userdata/candidate.md")
    out, on = {}, False
    try:
        for line in open(path, encoding="utf-8"):
            s = line.strip()
            if s.startswith("## "):
                on = s[3:].strip().lower() == "languages"
                continue
            if on and s.startswith("- ") and ":" in s:
                k, v = s[2:].split(":", 1)
                v = re.sub(r"\s+#.*$", "", v).strip().strip('"').strip("'")   # candidate.md is for a human
                out[k.strip().lower()] = v
    except OSError:
        return {}
    return out


def not_spoken(langs: dict | None = None, rules: dict | None = None) -> list:
    """Languages he does NOT speak: candidate.md levels None/No + every stored avoid_language rule."""
    langs = languages() if langs is None else langs
    rules = load_rules() if rules is None else rules
    s = {k for k, v in (langs or {}).items() if NONE_LEVEL.match(v or "")}
    s |= {str(x).lower() for x in (rules or {}).get("avoid_languages", [])}
    return sorted(s)


# ─────────────────────────────────────────────────────────────── the language veto (qualify)
_REQ = (r"(fluent|fluency|native|mother tongue|proficien\w*|business[- ]level|required|mandatory|must|essential|"
        r"speaking|speaker|bilingual|verhandlungssicher|flie(ß|ss)end|kenntnisse|courant|ma(î|i)trise|requis|"
        r"exig(é|e)|obligatoire|indispensable|niveau [bc][12]|[bc][12])")
# BEFORE the name only when adjacent ("excellent French", "fluent German") - "a French bank with strong
# growth" must not read as a language requirement
_REQ_BEFORE = (r"(fluent|native|excellent|very good|good command of|working knowledge of|proficient in|"
               r"business[- ]fluent|sehr gute|gute|flie(ß|ss)ende|verhandlungssichere|bilingual)")
FR_WORDS = {"le", "la", "les", "des", "du", "et", "vous", "nous", "pour", "avec", "une", "dans", "est", "sur",
            "au", "aux", "votre", "notre", "qui", "que", "en", "être", "sont", "chez", "poste", "équipe"}


def written_in(text: str, lang: str = "french") -> bool:
    """A posting WRITTEN in French (not merely naming the language). Only French is measured."""
    if lang != "french":
        return False
    w = re.findall(r"[a-zàâçéèêëîïôûùüÿœ]+", str(text or "").lower())
    if len(w) < 120:
        return False
    return sum(1 for x in w if x in FR_WORDS) / len(w) >= 0.12


# A FRENCH JOB TITLE (2026-12-14, measured on the twin): "Consultant Confirmé - Chef de projet Numérique F/H"
# (Tomco, welcometothejungle) - its page answered a 662-char WAF stub, so the posting could not be read and
# the title never NAMED the language. French postings carry the gender marker H/F or F/H and French role words.
FR_TITLE = re.compile(r"(?i)(\(?\b[hf]\s*/\s*[fh](\s*/\s*x)?\b\)?|\bchef(fe)? de (projet|programme|produit)\b|"
                      r"\bcharg(é|e)e? (de|d')|\bconfirm(é|e)e?\b|\bresponsable (de|d'|du|des)\b|\bing(é|e)nieur\b|"
                      r"\bdirect(eur|rice) de\b|\bgestionnaire de\b|\bstage\b.*\bh/f\b|"
                      # "Project Manager - CDI Paris" (26 Dec 2026): CDI / CDD are the French contract kinds; CDI is also a Java and a hospital word
                      r"(?-i:\b(CDI|CDD)\b)(?!.*(?:java|clinical|documentation|developer|nurse|specialist))|\ben alternance\b)")


def title_in_french(title: str) -> bool:
    return bool(FR_TITLE.search(str(title or "")))


def language_veto(title: str, jd: str = "", avoid: list | None = None) -> str:
    """'' or the short WHY ('Requires French'). PURE given `avoid`."""
    avoid = not_spoken() if avoid is None else avoid
    t, j = str(title or ""), re.sub(r"\s+", " ", str(jd or ""))
    for lang in avoid:
        if re.search(r"(?i)\b(%s)\b" % _rx(lang), t):
            return "Requires %s" % lang.capitalize()
    if "french" in avoid and title_in_french(t):
        return "Posting in French"
    for lang in avoid:
        name = _rx(lang)
        if re.search(r"(?i)\b(%s)\b" % name, t):
            return "Requires %s" % lang.capitalize()
        # German glues the noun on ("Französischkenntnisse"): the name needs only a LEADING boundary
        if re.search(r"(?i)\b(%s)[^.;\n]{0,40}%s\b" % (name, _REQ), j) or \
           re.search(r"(?i)\b%s\s+((in|of|the|in the)\s+)?(%s)" % (_REQ_BEFORE, name), j):
            # "French is a plus / nice to have" is not a requirement
            m = re.search(r"(?i)[^.;\n]{0,60}\b(%s)[^.;\n]{0,60}" % name, j)
            if m and re.search(r"(?i)\b(plus|nice to have|advantage|bonus|von vorteil|w(ü|u)nschenswert|un atout)\b", m.group(0)):
                continue
            return "Requires %s" % lang.capitalize()
        if written_in(j, lang):
            return "Posting in %s" % lang.capitalize()
    return ""


# ─────────────────────────────────────────────────────────────── form questions about a language
_LEVEL_Q = re.compile(r"(?i)(\bspeak|\bspoken|\blevel|kenntnis|sprechen|\bproficien|\bfluent|\bniveau|\bknowledge|\bskills?\b)")


def language_answer(label: str, langs: dict | None = None, rules: dict | None = None) -> str:
    """'Do you speak French?' -> 'No'; 'French level' -> 'None'; 'Deutschkenntnisse*' -> his German level.
    '' when the label is not a question about ONE language he wrote down."""
    lab = str(label or "")
    langs = languages() if langs is None else langs
    avoid = not_spoken(langs, rules)
    hit = [l for l in set(list(langs) + avoid) if re.search(r"(?i)(%s)" % _rx(l), lab)]
    if len(hit) != 1 or not _LEVEL_Q.search(lab):
        return ""
    lang = hit[0]
    yesno = re.search(r"(?i)^\s*(do|can|are|sprechen|spricht|sprichst|haben|parlez)\b", lab)
    if lang in avoid:
        return "No" if yesno else "None"
    lvl = (langs.get(lang) or "").strip()
    if not lvl:
        return ""
    if yesno:
        return "Ja" if re.search(r"(?i)sprechen|sprichst|haben", lab) else "Yes"
    return lvl


_OPT_ORDER = {
    "yes": [r"^(yes|ja|oui|si)\b"],
    "no": [r"^(no|nein|non)\b"],
    # FLUENT IS NOT NATIVE - his written level is never inflated into "Muttersprache"
    "native": [r"native|mutter|bilingual"],
    "fluent": [r"c2|verhandlungssicher|flie(ß|ss)end|fluent|business|sehr gut|proficient|c1",
               r"\bgut\b|good|b2"],
    "none": [r"^(none|keine?|no|nein|not at all|0)\b|no knowledge|keine kenntnisse", r"a1|basic|grundkenntnis|beginner"],
}


def pick_option(answer: str, options: list) -> str:
    """His language level -> ONE of the options the widget shows, or ''. PURE. Never a model, never a
    first-row fallback (the 'Middle Eastern' lesson): no match = ''."""
    a = str(answer or "").strip().lower()
    key = ("yes" if a in ("yes", "ja") else "no" if a == "no" else "none" if NONE_LEVEL.match(a)
           else "native" if re.search(r"native|mutter", a) else "fluent")
    opts = [str(o) for o in (options or []) if str(o).strip()]
    m = re.search(r"\b([abc][12])\b", a)
    if m:                                       # a CEFR level is exact: B2 is never offered as C1 or "fluent"
        words = {"c2": r"fluent|verhandlungssicher|flie(ß|ss)end", "c1": r"advanced|fortgeschritten|proficient|sehr gut", "b2": r"upper[- ]intermediate|good|\bgut\b|professional working|business",
                 "b1": r"\bintermediate|mittel", "a2": r"basic|grund", "a1": r"beginner|anfänger|grund"}[m.group(1)]
        for rx in (r"\b%s\b" % m.group(1), words):
            hit = [o for o in opts if re.search(r"(?i)" + rx, o)]
            if hit:
                return hit[0]
        return ""
    for rx in _OPT_ORDER[key]:
        for o in opts:
            if re.search(r"(?i)" + rx, o.strip()):
                return o
    return ""


# ─────────────────────────────────────────────────────────────── standing rules (Telegram -> stored)
_NEVER = r"(don'?t|do not|never|avoid|stop|no more|skip|kein\w*|nie(mals)?|nicht)"
_APPLY = r"(apply|applying|send|sending|bewerb\w*|go for|touch|jobs?|positions?|roles?|postings?|project managers?)"


def parse_instruction(text: str) -> dict:
    """{'avoid_language': 'french'} for 'Don't ever apply for jobs that require French' & co, else {}."""
    t = str(text or "")
    if not re.search(r"(?i)\b%s\b" % _NEVER, t):
        return {}
    for lang in LANGS:
        if lang in ("english",):
            continue
        if re.search(r"(?i)\b(%s)\b" % _rx(lang), t) and (
                re.search(r"(?i)\b%s\b" % _APPLY, t) or re.search(r"(?i)(do not|don'?t|never) speak", t)):
            return {"avoid_language": lang}
    return {}


def load_rules(path: str = "") -> dict:
    try:
        d = json.load(open(path or RULES_FILE, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def mentioned_languages(text: str) -> list:
    """Every language the message names (never English) - 'this job is in French' -> ['french']."""
    t = str(text or "")
    return [l for l in LANGS if l != "english" and re.search(r"(?i)\b(%s)" % _rx(l), t)]


def remember_language(lang: str, text: str = "", path: str = "") -> dict:
    """STORE 'never apply to <lang> jobs' directly (his complaint names the language but not the word 'never')."""
    return remember_instruction(text, path, rule={"avoid_language": str(lang).lower()})


def remember_instruction(text: str, path: str = "", rule: dict | None = None) -> dict:
    """Parse + STORE. Returns the rule stored ({} if the text is not a standing rule). Atomic write."""
    r = rule or parse_instruction(text)
    if not r:
        return {}
    path = path or RULES_FILE
    d = load_rules(path)
    lst = d.setdefault("avoid_languages", [])
    if r["avoid_language"] not in lst:
        lst.append(r["avoid_language"])
    d.setdefault("said", []).append({"text": str(text)[:200], "rule": r})
    d["said"] = d["said"][-20:]
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except OSError as e:
        print("[standing] could not store the rule: %s" % type(e).__name__, flush=True)
        return {}
    return r


# ─────────────────────────────────────────────────────────────── the start date
START_RX = re.compile(r"(?i)verf(ü|u|ue)gbar ab|verf(ü|u|ue)gbarkeit|eintritt(sdatum|stermin)?|starttermin|"
                      r"fr(ü|u|ue)hest\w* (eintritt|start|beginn)|arbeitsbeginn|"
                      r"available (from|to start|start)|availability( date| to start)?|start(ing)? date|"
                      r"earliest start|when (can|could|would) you (start|begin|join)|date de disponibilit|"
                      r"disponible (à|a) partir|date de d(é|e)but|start of employment")


def is_start_date(label: str) -> bool:
    return bool(START_RX.search(str(label or "")))


def notice_days(notice: str | None) -> int | None:
    """'2 weeks' -> 14, '1 month' -> 30, '3 months' -> 90, 'immediately' -> 7 (a form wants a FUTURE date).
    None when it cannot be read - the caller falls back to START_DAYS, never to a guess."""
    t = str(notice or "").strip().lower()
    if not t:
        return None
    if re.search(r"immediat|sofort|right away|asap|none|^0\b|keine|no notice", t):
        return 7
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(day|tag|week|woche|month|monat)", t)
    if not m:
        w = {"one": 1, "two": 2, "three": 3, "four": 4, "six": 6, "ein": 1, "zwei": 2, "drei": 3}
        m2 = re.search(r"\b(%s)\s*(day|week|month|tag|woche|monat)" % "|".join(w), t)
        if not m2:
            return None
        n, unit = float(w[m2.group(1)]), m2.group(2)
    else:
        n, unit = float(m.group(1).replace(",", ".")), m.group(2)
    per = 1 if unit in ("day", "tag") else 7 if unit in ("week", "woche") else 30
    return max(1, int(round(n * per)))


def profile_notice(path: str = "") -> str:
    """The user's notice_period from candidate.md (comments and quotes stripped). '' if absent."""
    p = path or os.getenv("JHW_PROFILE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                      "userdata", "candidate.md"))
    try:
        for ln in open(p, encoding="utf-8"):
            m = re.match(r"\s*-\s*notice_period\s*:\s*(.+)$", ln)
            if m:
                v = m.group(1).split("#", 1)[0].strip().strip('"').strip("'")
                if v:
                    return v
    except OSError:
        pass
    return ""


def start_date(today: date | None = None, notice: str | None = None) -> date:
    """THE ONE HOME for the start date (2026-12-14, his order: other users have 2 weeks, 1 month, 3 months).
    today + the user's NOTICE PERIOD from candidate.md; START_DAYS (30) when none is written."""
    days = notice_days(notice if notice is not None else profile_notice())
    return (today or date.today()) + timedelta(days=days if days is not None else START_DAYS)


def format_date(iso: str, label: str = "", placeholder: str = "") -> str:
    """ISO 'YYYY-MM-DD' -> the format THIS field parses. Non-ISO input is returned unchanged."""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", str(iso or "").strip())
    if not m:
        return str(iso or "")
    y, mo, d = m.groups()
    ph = str(placeholder or "").lower()
    if re.search(r"tt\.mm|dd\.mm|jjjj", ph):
        return "%s.%s.%s" % (d, mo, y)
    if re.search(r"mm/dd", ph):
        return "%s/%s/%s" % (mo, d, y)
    if re.search(r"dd/mm", ph):
        return "%s/%s/%s" % (d, mo, y)
    if re.search(r"dd-mm", ph):
        return "%s-%s-%s" % (d, mo, y)
    if re.search(r"yyyy-mm|jjjj-mm", ph):
        return iso
    if re.search(r"(?i)verf(ü|u|ue)gbar|eintritt|starttermin|beginn|erforderlich|ab\b|disponib|d(é|e)but", str(label or "")):
        return "%s.%s.%s" % (d, mo, y)              # German / French form: dd.mm.yyyy (Personio parses only this)
    return iso


def _selftest() -> int:
    import tempfile
    fails = []

    def ck(c, m):
        print(("  ok   " if c else "  FAIL ") + m)
        if not c:
            fails.append(m)
    tmp = tempfile.mkdtemp()
    cand = os.path.join(tmp, "c.md")
    open(cand, "w", encoding="utf-8").write("## languages\n- English: Fluent\n- German: Fluent  # C1\n"
                                             "- French: None   # he does not speak it\n## links\n- x: y\n")
    L = languages(cand)
    ck(L == {"english": "Fluent", "german": "Fluent", "french": "None"}, "candidate.md languages read, comments stripped")
    ck(not_spoken(L, {}) == ["french"], "None = not spoken")
    for t in ["Project Manager (French language required)", "Technical CRM Project Manager (French Speaking)",
              "Chef de projet IT - Français"]:
        ck(language_veto(t, "", ["french"]) == "Requires French", "title veto: %r" % t)
    ck(language_veto("IT Project Manager", "You are fluent in French and English.", ["french"]) == "Requires French",
       "JD 'fluent in French' is a requirement")
    ck(language_veto("IT PM", "Französischkenntnisse sind erforderlich.", ["french"]) == "Requires French",
       "German JD 'Französischkenntnisse erforderlich'")
    ck(language_veto("IT PM", "French is a plus. You work with our Paris team.", ["french"]) == "",
       "'French is a plus' is NOT a requirement")
    ck(language_veto("IT PM", "A French bank with strong growth needs a cloud PM. English required.", ["french"]) == "",
       "'a French bank with strong growth' is not a requirement")
    ck(language_veto("IT PM", "You have excellent French and English.", ["french"]) == "Requires French",
       "'excellent French' is a requirement")
    ck(language_veto("IT Project Manager", "Our French customers love us. English is required.", ["french"]) == "",
       "naming French customers is not a requirement")
    fr = ("Nous recherchons un chef de projet pour notre équipe. Vous serez responsable de la gestion des projets "
          "et de la coordination avec les équipes techniques. ") * 8
    ck(language_veto("Project Manager", fr, ["french"]) == "Posting in French", "a posting written in French")
    ck(language_veto("Project Manager", "We need a PM for cloud migrations. " * 30, []) == "", "nothing to avoid -> no veto")
    ck(language_answer("Do you speak French?", L, {}) == "No", "'Do you speak French?' -> No")
    ck(language_answer("French language level*", L, {}) == "None", "'French language level' -> None")
    ck(language_answer("Deutschkenntnisse* (erforderlich)", L, {}) == "Fluent", "'Deutschkenntnisse' -> his level")
    ck(language_answer("Sprechen Sie sehr gutes Deutsch?* (erforderlich)", L, {}) == "Ja", "German yes/no in German -> Ja")
    ck(language_answer("Why do you want this job?", L, {}) == "", "not a language question")
    for s in ["Don't ever apply for jobs that require French. I do not speak French",
              "Please avoid jobs where they need French  I do not speak French",
              "Never apply for a French project managers"]:
        ck(parse_instruction(s) == {"avoid_language": "french"}, "his words become a rule: %r" % s[:40])
    ck(parse_instruction("I speak French fluently") == {}, "a statement is not an avoid-rule")
    ck(parse_instruction("Earliest start date is always one month notice") == {}, "unrelated text is no rule")
    rp = os.path.join(tmp, "rules.json")
    remember_instruction("Never apply for jobs requiring Spanish", rp)
    remember_instruction("Never apply for jobs requiring Spanish", rp)
    ck(load_rules(rp).get("avoid_languages") == ["spanish"], "a stored rule is kept once")
    ck("spanish" in not_spoken({}, load_rules(rp)), "a stored rule joins the veto")
    for q in ["Verfügbar ab* (erforderlich)", "What is your availability to start a new position?",
              "Earliest start date", "Eintrittstermin", "When can you start?"]:
        ck(is_start_date(q), "start-date question recognised: %r" % q)
    ck(not is_start_date("Salary expectations"), "salary is not a start date")
    ck(format_date("2027-01-13", "Verfügbar ab* (erforderlich)") == "13.01.2027", "German label -> dd.mm.yyyy")
    ck(format_date("2027-01-13", "Start date", "MM/DD/YYYY") == "01/13/2027", "placeholder MM/DD/YYYY")
    ck(format_date("2027-01-13", "Start date") == "2027-01-13", "English, no placeholder -> ISO")
    ck(language_veto("Consultant Confirmé - Chef de projet Numérique F/H", "x" * 662, ["french"]) == "Posting in French",
       "his Tomco job (2026-12-14, page unreadable): a French TITLE is a French posting")
    ck(language_veto("Chef de projet Salesforce H/F", "", ["french"]) and language_veto("Stage Project manager Flexibilité - Data & Analytics H/F", "", ["french"]),
       "H/F and 'Chef de projet' titles are French postings")
    ck(language_veto("Project Manager - CDI Paris - Theodo Cloud", "", ["french"]) == "Posting in French" and language_veto("CDI Specialist, Clinical Documentation", "", ["french"]) == "",
       "CDI is a French contract, not a hospital")
    ck(language_veto("Technical Project Manager", "", ["french"]) == "" and language_veto("Chef de projet IT", "", []) == "",
       "an English title passes; with French not avoided a French title passes too")
    ck(mentioned_languages("this job should be rejected its in French") == ["french"], "his complaint names French")
    ck(start_date(date(2026, 12, 14), notice="") == date(2027, 1, 13), "no notice written -> today + 30 days")
    ck(start_date(date(2026, 12, 14), notice="2 weeks") == date(2026, 12, 28), "2 weeks notice -> today + 14")
    ck(start_date(date(2026, 12, 14), notice="3 months") == date(2027, 3, 14), "3 months notice -> today + 90")
    ck(start_date(date(2026, 12, 14), notice="1 month") == date(2027, 1, 13), "1 month (his) -> today + 30")
    ck(start_date(date(2026, 12, 14), notice="Immediately") == date(2026, 12, 21), "immediately -> a week out, never today")
    ck(notice_days("garbage") is None, "an unreadable notice is None (the caller falls back), never a guess")
    ck(pick_option("Fluent", ["Bitte wählen", "Grundkenntnisse", "Gut", "Fließend", "Muttersprache"]) == "Fließend",
       "German level 'Fluent' picks Fließend, not the first row")
    ck(pick_option("None", ["Native / Bilingual", "Professional", "Basic", "None"]) == "None", "'None' picks None")
    ck(pick_option("No", ["YES", "NO"]) == "NO", "yes/no list")
    ck(pick_option("Fluent", ["Red", "Blue"]) == "", "no match = '' (never a first row)")
    print("standing selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    import sys
    sys.exit(_selftest())
