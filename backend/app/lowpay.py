"""HIS LOW-PAY AND HYBRID RULES (2026-12-20, his account only). Pure, stdlib only, never raises.

His words: "always reject positions that are consultant also in all Eastern European countries like poland,
latvia, hungary, bulgaria, ukraine, all of LATAM always reject all positions because they always have low pay
... check the position description text of each position and check if salary is mentioned there and if the
salary is less than 120k euro or 120k usd reject them as well as low pay ... and also if you clearly see Hybrid
as location type ... the reason should be either low pay, or Hybrid".

  reject(title, location, text) -> "" or the one-line reason, which always starts "Low pay:" or "Hybrid:".

PRECISION FIRST (a rejection here is silent and final):
  * a REGION is read from the job's LOCATION only - a posting that says "offices in Brazil" is not a Brazil job -
    and a location that ALSO names somewhere else ("Berlin, Germany; Warsaw, Poland") is kept;
  * a SALARY needs a currency (EUR or USD only - no invented exchange rate) and a pay word near it, and the
    TOP of the range is compared: "$90k-$130k" is not low pay. Bonus, equity, funding and revenue figures are
    never a salary. Hourly x 2080 and daily x 220, said in the reason;
  * HYBRID must be stated as the work arrangement (location field, title, "Workplace type: Hybrid", "hybrid
    role", "3 days in the office"), and a posting that ALSO offers remote is kept. "Hybrid cloud" is a skill.
"""
from __future__ import annotations

import re

FLOOR = 120000            # EUR or USD per year (his number)

EASTERN_EUROPE = ("poland", "polska", "latvia", "lithuania", "estonia", "hungary", "bulgaria", "ukraine", "romania",
                  "czech republic", "czechia", "slovakia", "serbia", "croatia", "slovenia", "bosnia", "herzegovina",
                  "north macedonia", "macedonia", "albania", "montenegro", "moldova", "belarus", "kosovo", "russia",
                  "armenia", "azerbaijan",
                  # cities a feed names without the country
                  "warsaw", "warszawa", "krakow", "kraków", "wroclaw", "wrocław", "gdansk", "gdańsk", "poznan", "poznań",
                  "lodz", "łódź", "katowice", "riga", "vilnius", "kaunas", "tallinn", "tartu", "budapest", "debrecen",
                  "sofia", "plovdiv", "varna", "kyiv", "kiev", "lviv", "kharkiv", "odesa", "odessa", "dnipro",
                  "bucharest", "bucurești", "cluj", "iasi", "iași", "timisoara", "timișoara", "brasov", "prague", "praha",
                  "brno", "ostrava", "bratislava", "kosice", "košice", "belgrade", "beograd", "novi sad", "zagreb",
                  "split, croatia", "ljubljana", "sarajevo", "skopje", "tirana", "podgorica", "chisinau", "chișinău",
                  "minsk", "pristina", "yerevan", "baku", "tbilisi")
LATAM = ("latam", "latin america", "south america", "central america", "mexico", "méxico", "brazil", "brasil",
         "argentina", "chile", "colombia", "peru", "perú", "uruguay", "paraguay", "bolivia", "ecuador", "venezuela",
         "costa rica", "panama", "panamá", "guatemala", "honduras", "el salvador", "nicaragua", "dominican republic",
         "cuba", "caribbean",
         "são paulo", "sao paulo", "rio de janeiro", "belo horizonte", "curitiba", "porto alegre", "recife",
         "florianópolis", "florianopolis", "campinas", "buenos aires", "córdoba, argentina", "rosario, argentina",
         "bogotá", "bogota", "medellín", "medellin", "cali, colombia", "montevideo", "mexico city", "ciudad de méxico",
         "cdmx", "monterrey", "guadalajara, mexico", "guadalajara, jalisco", "santiago, chile", "santiago de chile",
         "lima, peru", "quito", "caracas", "asunción", "asuncion", "la paz, bolivia", "san josé, costa rica",
         "panama city")
# HIS WORDS, 26 Dec 2026: "in the job name its clearly written INDIA!!! this is a super low paid job". Morocco he rejected himself; the others are the same pay level.
FAR_LOW = ("india", "bharat", "bangalore", "bengaluru", "hyderabad", "mumbai", "pune", "chennai", "noida", "gurgaon", "gurugram", "new delhi", "delhi", "kolkata", "ahmedabad", "pakistan", "karachi", "lahore", "islamabad",
           "bangladesh", "dhaka", "sri lanka", "colombo", "nepal", "malaysia", "kuala lumpur", "thailand", "bangkok", "philippines", "manila", "cebu", "vietnam", "hanoi", "ho chi minh", "indonesia", "jakarta", "morocco", "casablanca", "rabat", "algeria", "tunisia", "tunis",
           "egypt", "cairo", "nigeria", "kenya", "nairobi", "ghana", "accra", "ethiopia", "uganda", "tanzania", "senegal")
_FL = re.compile(r"\b(%s)\b" % "|".join(re.escape(x) for x in sorted(FAR_LOW, key=len, reverse=True)), re.I)
_EE = re.compile(r"\b(%s)\b" % "|".join(re.escape(x) for x in sorted(EASTERN_EUROPE, key=len, reverse=True)), re.I)
_LA = re.compile(r"\b(%s)\b" % "|".join(re.escape(x) for x in sorted(LATAM, key=len, reverse=True)), re.I)
# "New Mexico" is a US state, "Georgia" a US state: the country forms above never match them.
_NOT = re.compile(r"\bnew mexico\b", re.I)
LOW_RX = re.compile("|".join(x.pattern for x in (_EE, _LA, _FL)), re.I)
_ELSE = re.compile(r"\b(germany|deutschland|dach|europe|emea|uk|united kingdom|france|spain|italy|netherlands|belgium|austria|switzerland|ireland|sweden|denmark|norway|finland|portugal|israel|united states|usa|us|canada|worldwide|global)\b", re.I)

# WHAT HE WANTS NOW, HIS WORDS, 26 Dec 2026: "too many jobs are also super technical like Consultant, or SRE, or Architect with too many technical responsibilities, this is not what I want to do now. More Innovation,
# Project or Program Management, Presale Management, Sales Engineering."
WANTED = re.compile(r"\b(projects?|program(me)?s?|pmo|pre-?sales|sales engineer\w*|(solutions?|customer|field|partner) engineer\w*|bid manager|innovation|transformation|delivery (manager|lead|director|head|executive)|implementation (manager|lead|director)|"
                    r"head of|director|vp|vice president|chief|projektleit\w+|projektmanag\w+|programmleit\w+|vertriebsingenieur\w*)\b", re.I)
HANDS_ON = re.compile(r"\b(sre|site reliability|devops|devsecops|developer|programmer|sys ?admin|administrator|engineers?|entwickler(in)?|administrator(in)?|ingenieur(in)?)\b", re.I)
ARCHITECT = re.compile(r"\b(architects?|architekt(in)?)\b", re.I)
SELLING = re.compile(r"\bpre-?sales\b|\bsales engineer\w*|\baccount executives?\b|\bRF[PI]s?\b|\bproofs? of concept\b|\bPoCs?\b|\bproduct demo\w*|\bdemos?\b|\bsales (team|cycle|process)\w*|\bquota\b|\bpipeline (growth|generation)\b", re.I)


def too_technical(title: str, text: str = "") -> str:
    """'' or why this is a hands-on job. An architect is judged by the posting: presales work is what he wants. Unread = not judged."""
    t = str(title or "")
    if WANTED.search(t):
        return ""
    m = HANDS_ON.search(t)
    if m:
        return "Too technical: %s role" % m.group(0).lower()
    if ARCHITECT.search(t) and len(str(text or "")) >= 800 and len({x.group(0).lower() for x in SELLING.finditer(own_part(text))}) < 2:
        return "Too technical: architect role without presales work"
    return ""


# THE POSTING'S LANGUAGE (26 Dec 2026, "Project Manager - CDI Paris", all of it in French and "Squarely"). The worker's rule (agent/flows/standing.py) runs once, when a job is
# scored; a job scored before its text could be read was never looked at again. Here the same question is asked at every clean-up, for every language he does not speak.
SPEAKS = ("English", "German", "Russian", "Hebrew")           # candidate.md ## languages; a test keeps them equal
_SMALL = {
    "English": "the and of to for with you your our we is are will be this that as on have from or an",
    "German": "und der die das mit f\u00fcr wir du sie ist oder eine einen zu bei auf den dem des im deine unsere als auch",
    "French": "le la les des du et vous nous pour avec une dans est sur au aux votre notre qui que en \u00eatre sont chez tu ton tes ses nos un par plus",
    "Spanish": "el los las del y con para una por que en es su nuestro nuestra como m\u00e1s al un se tu experiencia de",
    "Italian": "il lo gli del della dei e con per una che di \u00e8 nel nella sono come pi\u00f9 al un si tuo nostro anche",
    "Portuguese": "o os as do da dos das e com para uma por que em \u00e9 seu nossa como mais ao um se voc\u00ea n\u00e3o",
    "Dutch": "de het een en van voor met je jij wij ons onze is zijn op aan dat die bij als ook naar",
    "Polish": "i w z na do oraz jest si\u0119 dla od przez jako twoje nasz naszym lub \u017ce praca mi\u0119dzy",
    "Swedish": "och att det som en f\u00f6r med \u00e4r av p\u00e5 du vi till din v\u00e5r inom eller har dig \u00e4ven",
    "Danish": "og at det som en for med er af p\u00e5 du vi til din vores inden eller har dig ogs\u00e5 blive",
    "Norwegian": "og at det som en for med er av p\u00e5 du vi til din v\u00e5r innen eller har deg ogs\u00e5 ikke",
    "Finnish": "ja on ett\u00e4 sek\u00e4 tai olet sinulla meill\u00e4 kanssa ovat my\u00f6s kuin ty\u00f6 osaat haemme",
    "Czech": "a v na se je pro s z do jako nebo na\u0161e v\u00e1s jsme tak\u00e9 kter\u00e9 pr\u00e1ce bude",
}
_SMALL = {k: set(v.split()) for k, v in _SMALL.items()}
# the French one is the worker's own list (standing.FR_TITLE)
TITLE_LANG = (("French", re.compile(r"(\b[hf]\s*/\s*[fh]\b|\bchef(\W{0,3}(fe|ffe))?(\s*/\s*chef(fe)?)? de (projets?|programmes?|produits?)\b|\bcharg(\u00e9|e)e? (de|d')|\bresponsable (de|d'|du|des)\b|\bing(\u00e9|e)nieur\b|\bdirect(eur|rice) de\b|\bgestionnaire de\b|"
                                 r"(?-i:\b(CDI|CDD)\b)(?!.*(?:java|clinical|documentation|developer|nurse|specialist))|\ben alternance\b|"
                                 # words no English or German title has ("CHEF.FE DE PROJET SYST\u00c8ME D'INFORMATION M\u00c9TIERS", 26 Dec 2026)
                                 r"\b(projets?|m\u00e9tiers?|d[\u2019']information|ing\u00e9nieure?|d\u00e9veloppeu(r|se)|r\u00e9seaux?|s\u00e9curit\u00e9|syst\u00e8mes?|charg\u00e9e?|int\u00e9gration|qualit\u00e9|donn\u00e9es)\b)", re.I)),
              ("Spanish", re.compile(r"\b(jef[ea] de proyectos?|gestor(a)? de proyectos?|director(a)? de proyectos?|responsable de proyectos?)\b", re.I)), ("Italian", re.compile(r"\b(capo ?progetto|responsabile (di|del|dei)|gestione progetti)\b", re.I)),
              ("Portuguese", re.compile(r"\b(gerente|gestor(a)?|coordenador(a)?) de projetos?\b", re.I)), ("Dutch", re.compile(r"\b(projectleider|projectmanager|programmamanager)\b", re.I)),
              ("Polish", re.compile(r"\bkierownik\w* projekt\w*", re.I)), ("Swedish", re.compile(r"\b(projektledare|programledare)\b", re.I)), ("Danish or Norwegian", re.compile(r"\b(projektleder|prosjektleder)\b", re.I)),
              ("Finnish", re.compile(r"projektip\u00e4\u00e4llikk\u00f6", re.I)), ("Czech", re.compile(r"\b(projektov\u00fd mana\u017eer|vedouc\u00ed projekt\w*)", re.I)))


def written_in(text: str) -> str:
    """The language a posting is WRITTEN in, by its small words, or ''. Short, mixed or bilingual texts give ''."""
    w = re.findall(r"[^\W\d_]+", own_part(text).lower())[:4000]
    if len(w) < 60:
        return ""
    n = sorted(((sum(1 for x in w if x in s), k) for k, s in _SMALL.items()), reverse=True)
    english = next(c for c, k in n if k == "English")
    return n[0][1] if n[0][0] >= 0.13 * len(w) and (n[0][1] == "English" or n[0][0] > 2.5 * english) else ""


def foreign(title: str, text: str = "") -> str:
    """'' or 'Posting in French': written in, or titled in, a language he does not speak."""
    lang = written_in(text)
    if lang and lang not in SPEAKS:
        return "Posting in %s" % lang
    if lang in SPEAKS and lang:                              # the text is one he reads: a "H/F" in the title does not matter
        return ""
    return next(("Posting in %s" % k for k, rx in TITLE_LANG if rx.search(str(title or ""))), "")


# A LANGUAGE HE DOES NOT SPEAK IS REQUIRED (29 Dec 2026, "I saw lots of french jobs again"). The worker asks this once, when a job is scored (agent/flows/standing.py); cards from before that
# rule, and roles that qualify by their title ("Pre-Sales Engineer - France"), were never asked. Names are matched with their capital letter: "polish the slides" is no language.
NAMES = {"French": r"French|Fran\u00e7ais\w*|Francais\w*|Franz\u00f6sisch\w*|Francophone", "Spanish": r"Spanish|Espa\u00f1ol|Spanisch\w*", "Italian": r"Italian|Italiano|Italienisch\w*", "Portuguese": r"Portuguese|Portugu\u00eas|Portugiesisch\w*",
         "Dutch": r"Dutch|Nederlands|Niederl\u00e4ndisch\w*|Flemish", "Polish": r"Polish(?! (?:the|your|our|up)\b)|Polnisch\w*", "Swedish": r"Swedish|Svenska|Schwedisch\w*", "Danish": r"Danish|Dansk|D\u00e4nisch\w*", "Norwegian": r"Norwegian|Norsk|Norwegisch\w*",
         "Finnish": r"Finnish|Finnisch\w*", "Czech": r"Czech|Tschechisch\w*", "Japanese": r"Japanese|Japanisch\w*", "Chinese": r"Chinese|Mandarin|Cantonese", "Korean": r"Korean", "Arabic": r"Arabic|Arabisch\w*", "Turkish": r"Turkish|T\u00fcrkisch\w*",
         "German": r"German|Deutsch\w*", "Russian": r"Russian|Russisch\w*", "Hebrew": r"Hebrew|Hebr\u00e4isch\w*", "English": r"English|Englisch\w*"}
_NEED = (r"(?i:fluent|fluency|native|mother tongue|proficien\w*|business[- ]level|required|mandatory|must|essential|speaking|speaker|bilingual|verhandlungssicher|flie(?:\u00df|ss)end|kenntnisse|erforderlich|"
         r"courant|requis|exig\u00e9e?|obligatoire|niveau [bc][12]|[bc][12]\b|language skills|language proficiency)")
_NEED_BEFORE = (r"(?i:fluent(?: in)?|native|excellent|very good|strong|good command of|working knowledge of|proficien\w+ in|fluency in|speaks?|speaking|business[- ]fluent|sehr gute|gute|flie(?:\u00df|ss)ende?s?|"
                r"verhandlungssichere?s?|bilingual(?: in)?|written and spoken|spoken and written)")
_NICE = re.compile(r"\b(plus|nice to have|nice-to-have|advantage\w*|bonus|von vorteil|w\u00fcnschenswert|un atout|preferred|desirable|optional|beneficial|an asset|ideally|idealerweise|not required|not necessary|not a must|no french)\b", re.I)
_OR = re.compile(r"\b(or|oder|ou|and/or|und/oder)\b|/", re.I)
_NOUN = r"(?!\s+(?:customers?|clients?|markets?|teams?|bank|company|companies|subsidiary|office|law|government|group|entity|entities|colleagues|start-?ups?|authorities|public|leader|based))"


def needs(title: str, text: str = "", speaks=SPEAKS) -> str:
    """'' or the language this job cannot be done without and he does not speak. "German or Spanish" is fine: one of the two is his."""
    mine = "|".join(NAMES[x] for x in speaks if x in NAMES) or r"(?!x)x"
    other = [k for k in NAMES if k not in speaks and k != "English"]
    t = str(title or "")
    for k in other:
        if re.search(r"\b(?:%s)\b" % NAMES[k], t) and not (_OR.search(t) and re.search(r"\b(?:%s)\b" % mine, t)):
            return k
    for s in re.split(r"(?<=[.;!?])\s+|\n|\u2022", own_part(text)[:20000]):
        if len(s) < 8 or _NICE.search(s) or (_OR.search(s) and re.search(r"\b(?:%s)\b" % mine, s)):
            continue
        for k in other:
            if re.search(r"\b(?:%s)\b%s[^.;\n]{0,40}?%s" % (NAMES[k], _NOUN, _NEED), s) or re.search(r"\b%s\s+(?:(?:in|of|the|both|English and|German and)\s+)*(?:%s)\b%s" % (_NEED_BEFORE, NAMES[k], _NOUN), s):
                return k
    return ""


def names_other(text: str, speaks=SPEAKS) -> str:
    """The first language he does not speak that the posting names at all, or ''. Then Jev is asked if the job needs it."""
    t = own_part(text)[:20000]
    hits = [(m.start(), k) for k in NAMES if k not in speaks and k != "English" for m in [re.search(r"\b(?:%s)\b" % NAMES[k], t)] if m]
    return min(hits)[1] if hits else ""


# A JOB IN FRANCE: never for him, also when the posting says that English is enough (HIS WORDS, 29 Dec 2026: "France have low salaries and french is always required"). Only when EVERY place it names
# is there. For a member who speaks no French a posting that says English is enough stays: the pay rule is his, not theirs.
_FR_CITY = (r"paris|lyon|marseille|toulouse|nantes|lille|bordeaux|rennes|strasbourg|grenoble|montpellier|sophia[- ]antipolis|courbevoie|la d\u00e9fense|puteaux|boulogne[- ]billancourt|levallois(?:-perret)?|issy[- ]les[- ]moulineaux|"
            r"villejuif|guyancourt|niort|brest|tours|rouen|nancy|metz|dijon|clermont-ferrand|aix-en-provence|\u00eele[- ]de[- ]france|ile[- ]de[- ]france")
_FRANCE = re.compile(r"\b(?:france|%s|nice|le mans|angers|reims|orl\u00e9ans)\b" % _FR_CITY, re.I)
_FR_TITLE = re.compile(r"\b(?:france|%s)\b" % _FR_CITY.replace("|brest|tours", "").replace("|nancy", ""), re.I)
_NOT_FR = re.compile(r"\b(germany|deutschland|dach|europe|emea|uk|united kingdom|spain|italy|netherlands|belgium|austria|switzerland|ireland|sweden|denmark|norway|finland|portugal|israel|united states|usa|us|canada|worldwide|global|anywhere|texas|tx|"
                     r"kentucky|ky|luxembourg|poland|benelux|london|berlin|munich|dublin|amsterdam|madrid|zurich|geneva)\b", re.I)
_EN_ONLY = re.compile(r"\bno french\b|\bfrench (?:is )?not (?:required|necessary|needed|mandatory)|\b(?:working|company|business|office|corporate) language is english\b|\bwork(?:ing)? (?:fully |entirely |only )?in english\b|\benglish[- ]speaking (?:team|environment|company)\b", re.I)


def in_france(title: str, location: str = "", text: str = "", url: str = "", never: bool = True) -> str:
    """'' or the French place of the job."""
    loc, t = str(location or ""), str(title or "")
    line = re.search(r"(?im)^\W*(?:job |work )?location\W{1,4}([^\n]{3,60})$", str(text or "")[:3000])
    slug = re.search(r"welcometothejungle\.com/.*?/jobs/[^/?#]*?_([a-z-]{3,40})(?:_[A-Za-z0-9]+)*(?:[/?#]|$)", str(url or ""))
    vague = not re.sub(r"(?i)\W|remote|hybrid|on-?site|office", "", loc)
    places = [loc] if not vague else [x for x in (line.group(1) if line else "", slug.group(1).replace("-", " ") if slug else "") if x]
    hit = next((m for m in [_FRANCE.search(p) for p in places] if m), None) if places else None
    hit = hit if hit and not any(_NOT_FR.search(p) for p in places) else None
    if not hit and (vague or not _NOT_FR.search(loc)):
        hit = _FR_TITLE.search(t) if not _NOT_FR.search(t) else None
    return hit.group(0).title() if hit and (never or not _EN_ONLY.search(str(text or ""))) else ""


def tongue(title: str, location: str = "", text: str = "", url: str = "", speaks=SPEAKS, never: bool = True) -> str:
    """The whole question in one answer: '' / 'Requires French' / 'Job in France: Paris'."""
    k = needs(title, text, speaks)
    if k:
        return "Requires %s" % k
    fr = in_france(title, location, text, url, never) if "French" not in speaks else ""
    return "Job in France: %s" % fr if fr else ""


# ASIA-PACIFIC, HIS WORDS, 31 Dec 2026: "Singapore has good salaries. Do not refuse jobs in good APAC countries such as: Singapore, Hong Kong, Japan, and even China, Australia, NZ and Pacific islands like Fiji, Vanuatu ... if the position is
# senior enough and good pay I'm willing to hear about it. Korea is also good". For one morning all of Asia-Pacific was refused. The poor-pay countries of FAR_LOW stay refused; a stated salary is compared with his floor as everywhere.
FAR_EAST = ("apac", "asia", "asia[- ]pacific", "anz", "oceania", "pacific islands?", "singapore", "hong kong", "macau", "japan", "tokyo", "osaka", "china", "shanghai", "beijing", "shenzhen", "guangzhou", "south korea", "korea", "seoul", "taiwan", "taipei",
            "australia", "sydney", "melbourne", "brisbane", "perth", "adelaide", "canberra", "new zealand", "auckland", "wellington", "christchurch", "fiji", "suva", "vanuatu", "port vila", "samoa", "tonga", "new caledonia", "noumea", "french polynesia", "tahiti", "cook islands", "palau", "guam")
_FE = re.compile(r"(?<![\w])(%s)(?![\w])" % "|".join(sorted(FAR_EAST, key=len, reverse=True)), re.I)
_CODE = {"SG": "Singapore", "HK": "Hong Kong", "JP": "Japan", "CN": "China", "KR": "Korea", "TW": "Taiwan", "AU": "Australia", "NZ": "New Zealand", "FJ": "Fiji", "VU": "Vanuatu"}
_CODE_LOW = {"PH": "Philippines", "VN": "Vietnam", "PK": "Pakistan", "BD": "Bangladesh", "LK": "Sri Lanka", "MY": "Malaysia", "TH": "Thailand"}
SENIOR = re.compile(r"\b(senior|sr|lead|principal|staff|head|director|vp|vice president|chief|c[teio]o|cfo|president|partner|country manager|general manager|regional|global|program(?:me)? (manager|director)|architect|field (engineer|cto))\b|^\W*manager\b|"
                    r"\b(engineering|sales|presales|pre-sales|delivery|portfolio|services) manager\b", re.I)


def far_east(title: str, location: str) -> str:
    """'' or the place in Asia-Pacific the job is in. Every place of the location has to be there; "Singapore or London" and "Melbourne, FL" are not."""
    if re.search(r"time ?zone", str(title or ""), re.I):       # "Infra - Pacific/NZ timezone" names working hours, not a place
        return ""
    segs = [s.strip() for s in _SEG.split(str(location or "")) if re.search(r"\w{2,}", s) and not re.fullmatch(r"\W*(remote|hybrid|on-?site|office|flexible)\W*", s, re.I)]
    hit = []
    for s in segs:
        code = re.search(r"(?:^|,\s*|-\s*)([A-Z]{2})$", s)
        m = _FE.search(s)
        if _ELSE.search(s) or (code and code.group(1) not in _CODE) or not (m or code):
            return ""
        hit.append(m.group(0).title() if m else _CODE[code.group(1)])
    if hit:
        return hit[0]
    m = _FE.search(str(title or ""))
    if not m or _ELSE.search(str(title)):
        return ""
    return m.group(0).upper() if len(m.group(0)) < 5 else m.group(0).title()


def in_title(title: str) -> str:
    """A low-pay country in the job's NAME: "Principal Security Engineer (India)". Not when the title names another place beside it."""
    t = _NOT.sub(" ", str(title or ""))
    m = LOW_RX.search(t)
    return m.group(0) if m and not _ELSE.search(t) else ""
_SEG = re.compile(r"\s*(?:;|\||/| or | and |\n|•)\s*", re.I)

# HIS WORDS, 28 Dec 2026: "all presale and sales engineering jobs need to pass". A "Presales Consultant" is presales, not a consultant
PRESALES = re.compile(r"\bpre-?\s?sales?\b|\bsales engineer\w*|\btechnical sales\b|\btechnical (pre-?sales|account solutions)\b|\bvertriebsingenieur\w*|\btechnische[rn]? vertrieb\w*|\bbid manager\b", re.I)
CONSULTANT = re.compile(r"\b(consultants?|berater(in)?)\b", re.I)


def _region(location: str) -> str:
    """'Eastern Europe' / 'LATAM' when EVERY place the location names is there, else ''."""
    loc = _NOT.sub(" ", str(location or ""))
    segs = [s for s in _SEG.split(loc) if s.strip() and s.strip().lower() not in ("remote", "hybrid", "on-site", "onsite")]
    if not segs:
        return ""
    found = []
    for s in segs:
        ee, la, fl = _EE.search(s), _LA.search(s), _FL.search(s)
        if not (ee or la or fl):
            # a segment that names nowhere (e.g. "Remote", a district) does not rescue a job; one that names a
            # real other place does
            if re.search(r"[A-Za-z]{3,}", s) and not re.fullmatch(r"\s*(remote|hybrid|on-?site|office|\(.*\))\s*", s, re.I):
                if re.search(r"\b(germany|deutschland|europe|emea|uk|united kingdom|france|spain|italy|netherlands|"
                             r"belgium|austria|switzerland|ireland|sweden|denmark|norway|finland|portugal|israel|"
                             r"united states|usa|canada|worldwide|anywhere|global|[A-Z][a-z]+, [A-Z]{2}\b)", s, re.I):
                    return ""
            continue
        found.append(((ee or la or fl).group(0), "Eastern Europe" if ee else "LATAM" if la else "low-pay country"))
    return "%s (%s)" % (found[0][1], found[0][0]) if found else ""


# pounds and francs too (28 Dec 2026): compared at a rate ABOVE every rate of the last years, so only a salary that is under 120k EUR for certain is refused
_CEIL = {"GBP": 1.30, "CHF": 1.15, "SGD": 0.80, "AUD": 0.80, "NZD": 0.75, "HKD": 0.13, "JPY": 0.010, "CNY": 0.16, "KRW": 0.00095}
_SIGN = {"s$": "SGD", "sg$": "SGD", "sgd": "SGD", "a$": "AUD", "au$": "AUD", "aud": "AUD", "nz$": "NZD", "nzd": "NZD", "hk$": "HKD", "hkd": "HKD", "\u00a5": "JPY", "jpy": "JPY", "yen": "JPY", "cny": "CNY", "rmb": "CNY", "\u20a9": "KRW", "krw": "KRW",
         "\u20ac": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR", "\u00a3": "GBP", "gbp": "GBP", "chf": "CHF"}
_CUR = r"(?P<cur>(?<![a-z])(?:s|sg|a|au|nz|hk)\$|\u00a5|\u20a9|sgd\b|aud\b|nzd\b|hkd\b|jpy\b|cny\b|rmb\b|krw\b|€|\$|£|eur\b|euro?s?\b|usd\b|us\$|gbp\b|chf\b)"
_BAD_CUR_PREFIX = re.compile(r"(c|ca|cad|a|au|aud|nz|hk|s|sg|r|mx)\$\s*$", re.I)
_NUM = r"(?P<{n}>\d{{1,3}}(?:[.,\s]\d{{3}})+|\d+(?:[.,]\d+)?)\s*(?P<{n}k>k\b|K\b|thousand)?"
_AMT_RX = re.compile(
    r"(?:" + _CUR + r"\s*" + _NUM.format(n="a") + r"(?:\s*(?:-|–|—|to|bis)\s*(?:(?:s|sg|a|au|nz|hk)\$|\u00a5|\u20a9|sgd|aud|nzd|hkd|jpy|cny|rmb|krw|€|\$|£|eur|usd|us\$|gbp|chf)?\s*" + _NUM.format(n="b") + r")?"
    r"|" + _NUM.format(n="c") + r"(?:\s*(?:-|–|—|to|bis)\s*" + _NUM.format(n="d") + r")?\s*(?P<cur2>€|£|eur\b|euros?\b|usd\b|gbp\b|chf\b|sgd\b|aud\b|nzd\b|hkd\b|jpy\b|cny\b|rmb\b|krw\b|yen\b)"
    r")", re.I)
_PAY_WORDS = re.compile(r"salary|compensation|pay\b|pay range|base\b|ote\b|on-target|range|per year|annual|annually|/\s*y(ea)?r|"
                        r"a year|per annum|p\.?\s?a\.?|brutto|gehalt|jahresgehalt|vergütung|verguetung|hourly|per hour|/\s*h(ou)?r|"
                        r"an hour|per month|monthly|/\s*mo(nth)?|per day|daily|day rate|/\s*day", re.I)
_NOT_PAY = re.compile(r"bonus|equity|stock|rsu|signing|sign-on|relocation|stipend|budget|funding|raised|revenue|arr\b|"
                      r"valuation|series [a-f]|million|billion|\bm\b|\bbn?\b|401\s*\(?k|learning|allowance|referral|"
                      r"customers|users|assets|portfolio|deal", re.I)


def _num(v, k):
    if v is None:
        return None
    s = str(v).strip()
    if re.fullmatch(r"\d{1,3}(?:[.,\s]\d{3})+", s):
        s = re.sub(r"[.,\s]", "", s)
    else:
        s = s.replace(",", ".")
    try:
        x = float(s)
    except ValueError:
        return None
    return x * 1000 if k else x


# A JOB BOARD PAGE LISTS OTHER JOBS' SALARIES BELOW THE POSTING (2026-12-20, his AmerisourceBergen job:
# "$76K - $119K per year" on top, then "Similar remote jobs ... $150K - $235K"). The highest salary on the
# PAGE was another job's, so a 119k posting passed a 120k floor. Everything after the first such heading
# belongs to somebody else.
_OTHER_JOBS = re.compile(r"(?im)^\W*(similar (remote )?jobs|browse similar jobs|other jobs|related jobs|more jobs (at|from|like)|"
                         r"jobs like this|you (may|might) also like|recommended jobs|\d+ (remote )?jobs at|"
                         r"remote companies like|people also viewed)\b")


def own_part(text: str) -> str:
    """The posting itself, without the board's 'similar jobs' listings that follow it."""
    t = str(text or "")
    m = _OTHER_JOBS.search(t, 200)        # never cut inside the first lines (a title can be 'Other jobs...')
    return t[:m.start()] if m else t


def salaries(text: str) -> list:
    """[(annual_top, 'USD', how)] for every salary the posting STATES in EUR or USD. PURE."""
    t = own_part(text)[:30000]
    out = []
    for m in _AMT_RX.finditer(t):
        cur = (m.group("cur") or m.group("cur2") or "").lower()
        if cur == "$" and _BAD_CUR_PREFIX.search(t[max(0, m.start() - 3):m.start()] + "$"):
            continue                # C$, CA$, A$, MX$ ... is not USD
        lo = _num(m.group("a") or m.group("c"), m.group("ak") or m.group("ck"))
        hi = _num(m.group("b") or m.group("d"), m.group("bk") or m.group("dk"))
        if lo is None:
            continue
        if hi is not None and not (m.group("bk") or m.group("dk")) and (m.group("ak") or m.group("ck")) and hi < 1000:
            hi *= 1000             # "$90k-110k" style written as "90-110k" is handled by the k on the top
        if (m.group("bk") or m.group("dk")) and lo < 1000:
            lo *= 1000             # "90-110k": the k on the top end applies to both
        top = max(lo, hi or lo)
        before, after = t[max(0, m.start() - 90):m.start()], t[m.end():m.end() + 40]
        if not _PAY_WORDS.search(before + " " + after):
            continue
        if _NOT_PAY.search(t[max(0, m.start() - 35):m.start()] + " " + after[:20]):
            continue
        unit = "year"
        if re.search(r"^\s*(per|an|a|/)\s*(hour|hr|h)\b|^\s*hourly", after, re.I) or re.search(r"hourly|per hour", before[-30:], re.I):
            unit = "hour"
        elif re.search(r"^\s*(per|a|/)\s*(day|tag)\b|^\s*daily", after, re.I) or re.search(r"day rate|daily rate|tagessatz", before[-30:], re.I):
            unit = "day"
        elif re.search(r"^\s*(per|a|/)\s*(month|mo|monat)\b|^\s*monthly|^\s*monatlich", after, re.I) or \
                re.search(r"monthly|per month|monatlich", before[-30:], re.I):
            unit = "month"
        annual = top * {"year": 1, "month": 12, "day": 220, "hour": 2080}[unit]
        c = _SIGN.get(cur, "USD")
        if not 15000 <= annual * _CEIL.get(c, 1) <= 2000000:
            continue
        how = "" if unit == "year" else " (%s %g/%s x %d)" % (c, top, unit, {"month": 12, "day": 220, "hour": 2080}[unit])
        out.append((annual, c, how))
    return out


_HYB_FIELD = re.compile(r"\b(workplace|work place|location|work|working|employment|job|office)\s*(type|model|arrangement|"
                        r"setup|set-up|mode|policy|style)\s*[:\-–]\s*hybrid\b", re.I)
_HYB_PHRASE = re.compile(r"\bhybrid\s+(role|position|job|working|work model|working model|work arrangement|schedule|setup|"
                         r"set-up|model|policy|office|workplace|environment\s+\(|basis)\b|\bthis (is a|role is|position is)\s+"
                         r"hybrid\b|\b(\d|two|three|four)\s*(\+\s*)?days?\s*(per|a|each)?\s*week\s*(in|at|from)\s*(the|our)\s*"
                         r"office\b|\b(\d|two|three|four)\s*days?\s*(in|at)\s*(the|our)\s*office\b|\bhybrides?\s+(arbeiten|"
                         r"arbeitsmodell|modell)\b|\bhybrid-(modell|arbeit)\b", re.I)
_REMOTE_OK = re.compile(r"\b(fully remote|100\s*% remote|remote[- ]first|remote or hybrid|hybrid or remote|remote/hybrid|"
                        r"hybrid/remote|remote\s*\(|remote possible|remote is possible|remote option|or remote|"
                        r"remote-friendly|work from anywhere)\b", re.I)


def hybrid(title: str, location: str, text: str) -> str:
    loc, ttl, t = str(location or ""), str(title or ""), str(text or "")[:30000]
    try:
        from . import usjob as _us                         # 1 Jan 2027: he opened 22 jobs in Israel by hand, hybrid ones too. There he can come to the office
    except ImportError:                                    # started as a single file
        import usjob as _us
    if _us.is_il(loc, t):
        return ""
    if re.search(r"\bhybrid\b", loc, re.I) and not re.search(r"\bremote\b", loc, re.I):
        return "location says Hybrid"
    if re.search(r"[(\-–|,]\s*hybrid\s*\)?\s*$|\(hybrid\)", ttl, re.I) and not re.search(r"\bremote\b", ttl, re.I):
        return "the title says Hybrid"
    if (_HYB_FIELD.search(t) or _HYB_PHRASE.search(t)) and not _REMOTE_OK.search(t) and not re.search(r"\bremote\b", loc, re.I):
        m = _HYB_FIELD.search(t) or _HYB_PHRASE.search(t)
        return "the posting says '%s'" % re.sub(r"\s+", " ", m.group(0)).strip()[:60]
    return ""


def reject(title: str = "", location: str = "", text: str = "", url: str = "") -> str:
    """'' or 'Low pay: ...' / 'Hybrid: ...'. Never raises."""
    try:
        fl = foreign(title, text) or tongue(title, location, text, url)
        if fl:
            return fl
        if CONSULTANT.search(str(title or "")) and not PRESALES.search(str(title or "")):
            return "Low pay: consultant role"
        rg = _region(location)
        if rg:
            return "Low pay: %s" % rg
        nm = in_title(title)
        if nm:
            return "Low pay: %s in the job title" % nm.title()
        lc = re.search(r"(?:^|,\s*|-\s*)([A-Z]{2})$", str(location or "").strip())      # "PH" alone: a country in two letters
        if lc and lc.group(1) in _CODE_LOW:
            return "Low pay: low-pay country (%s)" % _CODE_LOW[lc.group(1)]
        fe = far_east(title, location)
        if fe and not SENIOR.search(str(title or "")):
            return "Not senior enough for a job in %s" % fe
        ln = re.search(r"(?im)^\W*(?:job |work )?location\W{1,4}([^\n]{3,60})$", str(text or "")[:3000]) if not str(location or "").strip() or re.fullmatch(r"\W*remote\W*", str(location), re.I) else None
        ln = ln or re.search(r"(?m)^\W*([A-Z][A-Za-z ,&]{3,60}?) only\W*$", str(text or "")[:4000])      # a job board: "Mexico only"
        rg = _region(ln.group(1)) if ln else ""             # "Remote" on the board, "Location: Bangalore, India" in the posting
        if rg:
            return "Low pay: %s" % rg
        sal = salaries(text)
        if sal:
            best = max(sal, key=lambda x: x[0] * _CEIL.get(x[1], 1))
            if best[0] * _CEIL.get(best[1], 1) < FLOOR:
                return "Low pay: salary up to %s %s%s, below %dk" % (best[1], format(int(best[0]), ","), best[2], FLOOR // 1000)
        h = hybrid(title, location, text)
        if h:
            return "Hybrid: %s" % h
        return too_technical(title, text)
    except Exception as e:                     # a rule must never take the qualifier down
        print("[lowpay] %s: %s" % (type(e).__name__, str(e)[:120]), flush=True)
        return ""


def own(r: dict, title: str = "", location: str = "", text: str = "", url: str = "") -> str:
    """A MEMBER'S OWN RULES (28 Dec 2026, members.rules): their languages, places, lowest salary, hybrid. Nothing of the lists above. '' = nothing speaks against it. Never raises."""
    try:
        r = r or {}
        lang = written_in(text)
        if r.get("speaks"):
            if not lang:
                lang = next((k for k, rx in TITLE_LANG if rx.search(str(title or ""))), "")
            if lang and not any(x in lang.split() for x in r["speaks"]):
                return "Posting in %s" % lang
            fl = tongue(title, location, text, url, tuple(r["speaks"]), never=False)
            if fl:
                return fl
        if r.get("places"):
            rx = re.compile(r"(?<!\w)(%s)(?!\w)" % "|".join(re.escape(p) for p in r["places"]), re.I)
            segs = [s for s in _SEG.split(str(location or "")) if re.search(r"\w{2,}", s) and not re.fullmatch(r"\W*(remote|hybrid|on-?site|office)\W*", s, re.I)]
            if segs and all(rx.search(s) for s in segs):       # "Berlin; Warsaw" is kept when only Warsaw is refused
                return "Place: %s, you do not want jobs there" % rx.search(segs[0]).group(0)
        sal = [x for x in salaries(text) if x[1] == str(r.get("currency") or "").upper()] if r.get("floor") else []      # another currency is not compared: no invented rate
        if sal and max(sal)[0] < r["floor"]:
            return "Low pay: salary up to %s %s%s, below your %s" % (max(sal)[1], format(int(max(sal)[0]), ","), max(sal)[2], format(r["floor"], ","))
        h = hybrid(title, location, text) if r.get("hybrid") else ""
        return "Hybrid: %s" % h if h else ""
    except Exception as e:
        print("[lowpay] own: %s: %s" % (type(e).__name__, str(e)[:120]), flush=True)
        return ""


def _selftest() -> int:
    fails = []

    def ck(c, m, d=""):
        print(("  ok   " if c else "  FAIL ") + m + (" - %s" % d if d else ""))
        if not c:
            fails.append(m)

    page = ("# Engineering Project Manager\nCencora, formerly AmerisourceBergen, is a global pharmaceutical company.\n"
            "Employee count: 5000+\nSalary: $76K \u2013 $119K per year\nUnited States only\n\n## Job description\n"
            "Typical scope of management ranges from less than $1MM to greater than $20MM per project.\n"
            "### Salary Range*\n$76,200 - 119,460\n\n### Browse similar jobs\n## Similar remote jobs\n"
            "### BTO Communications Lead\nSalary: $119K \u2013 $187K per year\n### Senior Director\n"
            "Salary: $150K \u2013 $235K per year\n")
    ck(reject("Engineering Project Manager", "United States only", page).startswith("Low pay: salary up to USD 119"),
       "his AmerisourceBergen page: the OTHER jobs' $235K below it never lifts the posting's own $119K",
       reject("Engineering Project Manager", "United States only", page))
    ck(own_part("x" * 300 + "\nOther jobs at Acme\nSalary: $300K") == "x" * 300 + "\n",
       "everything after a 'similar / other jobs' heading is somebody else's")

    R = reject
    ck(R("Technical Project Manager", "Haifa, Haifa District, Israel", "Workplace type: Hybrid. We build ERP software.") == "" and R("Technical Project Manager", "Munich, Germany", "Workplace type: Hybrid. We build ERP software.").startswith("Hybrid"), "hybrid is fine in Israel (his Priority Software tab), not elsewhere")
    ck(R("Senior Solution Consultant").startswith("Low pay: consultant"), "a consultant title")
    ck(R("SAP Berater (m/w/d)").startswith("Low pay: consultant"), "a German Berater title")
    ck(R("PM", "London", "Salary: £70,000 per year").startswith("Low pay: salary up to GBP 70,000") and R("PM", "Zurich", "Salary: CHF 95,000 - 100,000 per year").startswith("Low pay") and R("PM", "Zurich", "Salary: CHF 130,000 per year") == "", "pounds and francs under his floor for certain", R("PM", "London", "Salary: £70,000 per year"))
    ck(R("Senior Presales Consultant") == "" and R("Presales Consultant", "Warsaw, Poland").startswith("Low pay: Eastern"), "a presales consultant is presales; in a low-pay country it stays a no")
    ck(R("Consulting Manager") == "" and R("Project Manager") == "", "'Consulting Manager' is not 'consultant'; a PM is fine")
    for loc in ("Warsaw, Poland", "Remote - Poland", "Riga, Latvia", "Budapest", "Sofia, Bulgaria", "Kyiv, Ukraine",
                "Bucharest, Romania", "Prague, Czech Republic"):
        ck(R("PM", loc).startswith("Low pay: Eastern Europe"), "Eastern Europe: %s" % loc, R("PM", loc))
    for loc in ("São Paulo, Brazil", "Remote - LATAM", "Mexico City, Mexico", "Buenos Aires", "Bogotá, Colombia",
                "Latin America", "Santiago, Chile"):
        ck(R("PM", loc).startswith("Low pay: LATAM"), "LATAM: %s" % loc, R("PM", loc))
    for loc in ("Berlin, Germany; Warsaw, Poland", "Albuquerque, New Mexico", "Atlanta, Georgia", "Remote - EMEA",
                "Santiago de Compostela, Spain", "Guadalajara, Spain", "Lima, OH", "Munich, Germany", ""):
        ck(R("PM", loc) == "", "NOT low pay by region: %r" % loc, R("PM", loc))
    ck(R("PM", "Remote", "Our offices in Brazil and Poland support customers.") == "", "the TEXT never decides the region")
    for t, loc in (("Senior Solutions Engineer -APAC", "SG"), ("Senior Solutions Engineer -APAC", ""), ("Sales Engineer Lead", "Singapore - Remote"), ("Senior Solutions Architect Presales (Japan)", "Remote"), ("Technical Program Manager", "Singapore, SG"), ("Director Delivery", "Sydney, Australia; Tokyo"),
                   ("Head of PMO", "Hong Kong"), ("Senior Project Manager", "Seoul, South Korea"), ("Senior Project Manager", "Suva, Fiji"), ("Programme Director", "Port Vila, Vanuatu"), ("Senior Project Manager", "Auckland, NZ"), ("Manager, Cyber Delivery", "Shanghai, China"),
                   ("PM", "Singapore or London, UK"), ("PM", "Melbourne, FL"), ("PM", "Sydney, NS"), ("PM EMEA & APAC", ""), ("PM", "Remote - EMEA / APAC"), ("PM", "Berlin, DE"), ("PM", "Frankfurt"), ("PM (Asia desk)", "Hamburg"), ("PM", "Perth, UK"), ("Infra - Pacific/NZ timezone", "Samoa")):
        ck(R(t, loc) == "", "a good place, senior enough, or not Asia-Pacific: %s / %s" % (t, loc), R(t, loc))
    for t, loc in (("Project Manager", "Singapore"), ("Project Coordinator", "Tokyo, JP"), ("Junior Project Manager", "Australia"), ("Project Manager (Japan)", "Remote")):
        ck(R(t, loc).startswith("Not senior enough for a job in"), "Asia-Pacific, but not senior: %s / %s" % (t, loc), R(t, loc))
    for loc in ("PH", "Manila, PH", "Manila, Philippines", "Ho Chi Minh City", "Bangalore, India", "Kuala Lumpur, Malaysia", "Bangkok"):
        ck(R("Senior Project Manager", loc).startswith("Low pay: low-pay country"), "a low-pay country stays refused, senior or not: %s" % loc, R("Senior Project Manager", loc))
    for t, low in (("Salary: S$250,000 per year", False), ("Salary: S$90,000 - S$110,000 per year", True), ("Salary: SGD 14,000 per month", False), ("Salary: SGD 140,000 per year", True), ("Salary: A$180,000 per annum", False), ("Salary: AUD 110,000 per annum", True), ("Salary: \u00a520,000,000 per year", False),
                   ("Salary: JPY 7,000,000 per year", True), ("Salary: HKD 1,200,000 per year", False), ("Salary: HK$45,000 per month", True), ("Salary: KRW 60,000,000 per year", True), ("C$90,000 salary per year", False)):
        ck(R("Senior Project Manager", "Singapore", t).startswith("Low pay: salary") == low, "%s -> %s" % (t, "below his floor" if low else "ok"), R("Senior Project Manager", "Singapore", t))
    # salaries
    for t, low in (("The salary range for this role is $90,000 - $110,000 per year.", True),
                   ("Base salary: $130,000 - $160,000.", False),
                   ("Compensation: $90k-$130k depending on experience.", False),
                   ("Salary: €70.000 – €85.000 brutto per year", True),
                   ("Jahresgehalt: 95.000 € bis 110.000 €", True),
                   ("Pay: USD 125,000 annually", False),
                   ("Hourly rate: $50/hr", True),
                   ("Hourly rate: $65 per hour", False),
                   ("Day rate €500 per day", True),
                   ("Salary: €8,000 per month", True),
                   ("Salary: €11,000 per month", False)):
        got = R("PM", "Remote", t)
        ck(got.startswith("Low pay: salary") == low, "salary %r -> %s" % (t[:40], "low" if low else "ok"), got)
    for t in ("We raised $50M in Series B funding.", "Sign-on bonus of $20,000.", "401(k) matching up to 4%.",
              "Manage a portfolio of $5M in annual revenue.", "Salary: £95,000 per year", "Salary: C$90,000 per year",
              "Learning budget of €2,000 per year.", "Competitive base salary plus a $25,000 sign-on bonus.",
              "Annual salary is competitive; we raised $40,000,000 in funding."):
        ck(R("PM", "Remote", t) == "", "never a salary: %r" % t[:40], R("PM", "Remote", t))
    # hybrid
    for loc, title, t, hy in (("Berlin, Germany (Hybrid)", "PM", "", True), ("Hybrid - Munich", "PM", "", True),
                              ("Remote or Hybrid", "PM", "", False), ("Munich", "PM (Hybrid)", "", True),
                              ("Munich", "PM", "Workplace type: Hybrid", True),
                              ("Munich", "PM", "This is a hybrid role with 3 days per week in the office.", True),
                              ("Munich", "PM", "Hybrides Arbeiten in Frankfurt.", True),
                              ("Munich", "PM", "Experience with hybrid cloud and hybrid IT environments.", False),
                              ("Munich", "PM", "Hybrid role, fully remote possible for the right person.", False),
                              ("Remote - Germany", "PM", "Our hybrid working model also allows remote.", False)):
        got = R(title, loc, t)
        ck(got.startswith("Hybrid:") == hy, "hybrid %r / %r / %r -> %s" % (loc, title, t[:30], hy), got)
    ck(R(None, None, None) == "", "None in, '' out")
    FR = ("Tes missions : Nous intervenons toujours en \u00e9quipe sur nos projets. En tant que Project Manager, tu auras un objectif : la satisfaction client. Pour y r\u00e9pondre au mieux, tu es responsable de trois volets. "
          "Aider le client \u00e0 comprendre ses enjeux, construire et piloter la roadmap du projet, coacher les \u00e9quipes sur la m\u00e9thode agile pour livrer \u00e0 temps et identifier les probl\u00e8mes rapidement avec le client. ") * 2
    EN = "You will lead projects for our clients and work with the teams in Paris. We are looking for a project manager with experience in cloud. You have a good command of English and your work is on time. " * 3
    ES = "Buscamos una persona para liderar los proyectos de la empresa con el equipo de Madrid. Se requiere experiencia en la gesti\u00f3n de proyectos y el trabajo con los clientes para que todo salga bien en el plazo. " * 3
    DE = "Du leitest Projekte f\u00fcr unsere Kunden und arbeitest mit dem Team in Berlin. Wir suchen eine Person mit Erfahrung in der Cloud und du hast Freude an der Arbeit mit den Kunden und im Team auf der Baustelle. " * 3
    NL = "Wij zoeken een projectmanager voor ons team in Utrecht. Je werkt met de klanten van het bedrijf en je bent verantwoordelijk voor het resultaat dat wij aan de klant leveren en ook voor de planning van het team. " * 3
    for t in ("CHEF.FE DE PROJET SYST\u00c8ME D'INFORMATION M\u00c9TIERS (BMS / DATA)", "Chef/fe de projet IT", "Cheffe/Chef de projets senior", "Chef\u00b7fe de projet", "Ing\u00e9nieure r\u00e9seau"):
        ck(foreign(t) == "Posting in French", "language: " + t, foreign(t))
    for t in ("Project Manager", "Chef de Cuisine", "Projektmanager Integration", "Security System Lead", "Program Manager, Information Security"):
        ck(foreign(t) == "", "not French: " + t, foreign(t))
    ck(reject("Product Lead", "Remote", "Applaudo\nMexico only\nWe build").startswith("Low pay: LATAM") and reject("Product Lead", "Remote", "Heard\nUnited States only\n") == "", "a board's 'Mexico only' is a place")
    for t, x, want in (("Project Manager - CDI Paris - Theodo Cloud", "", "Posting in French"), ("Project Manager - CDI Paris - Theodo Cloud", FR, "Posting in French"), ("Project Manager", FR, "Posting in French"),
                       ("Project Manager Paris", EN, ""), ("Project Manager H/F", EN, ""), ("Project Manager", ES, "Posting in Spanish"), ("Projektleiter", DE, ""), ("Project Manager", NL, "Posting in Dutch"),
                       ("Project Manager", EN + FR, ""), ("CDI Specialist, Clinical Documentation", "", ""), ("Jefe de Proyecto IT", "", "Posting in Spanish"), ("Projectleider ICT", "", "Posting in Dutch"), ("Projektledare IT", "", "Posting in Swedish"),
                       ("Project Manager", "short text", "")):
        got = foreign(t, x)
        ck(got == want, "language: %s + %s -> %s" % (t, (x[:18] or "no text"), want or "fine"), got)
    # 26 December 2026, the jobs on his screen
    LONG = "You own the reference architecture, write Terraform and Go, review code, run Kubernetes clusters and are on call. " * 9
    for t, l, x, want in (("Principal Security Engineer, Detection & Response (India)", "", "", "Low pay: India"), ("GSI Partner Sales Engineer - India", "Remote", "", "Low pay: India"), ("Project Manager - LATAM", "", "", "Low pay: Latam"),
                          ("Program Manager (Poland)", "Remote", "", "Low pay: Poland"), ("Program Manager", "Bengaluru", "", "Low pay: low-pay country"), ("Program Manager", "Remote", "Acme\nLocation: Pune, India\nWe build", "Low pay: low-pay country"),
                          ("Site Reliability Engineer (AWS & GCP)", "Remote", "", "Too technical"), ("Cloud Operational Engineer Level 3", "", "", "Too technical"), ("Principal Solutions Architect, API's", "Remote", LONG, "Too technical: architect"),
                          ("Principal Solutions Architect", "Remote", LONG + "You support the sales team with demos and RFPs.", ""), ("Principal Solutions Architect", "Remote", "", ""), ("Sales Engineer DACH", "Berlin, Germany", "", ""),
                          ("Senior Sales Engineer", "Remote - EMEA", LONG, ""), ("Technical Program Manager, SRE", "Remote", LONG, ""), ("Director, Site Reliability Engineering", "Remote", "", ""), ("Head of Innovation", "Remote", "", ""),
                          ("Presales Manager", "Munich", "", ""), ("Programme Director (6 month FTC)", "Remote", "", ""), ("Program Manager Germany and Poland", "Remote", "", ""), ("Project Manager, Indianapolis", "Indiana", "", ""),
                          ("Projektleiter Infrastruktur", "Berlin", "", "")):
        got = R(t, l, x)
        ck(got.startswith(want) if want else got == "", "%s / %s -> %s" % (t, l or "-", want or "stays"), got)
    print("lowpay selftest: %d failure(s)" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(_selftest())
