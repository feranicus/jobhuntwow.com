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
_EE = re.compile(r"\b(%s)\b" % "|".join(re.escape(x) for x in sorted(EASTERN_EUROPE, key=len, reverse=True)), re.I)
_LA = re.compile(r"\b(%s)\b" % "|".join(re.escape(x) for x in sorted(LATAM, key=len, reverse=True)), re.I)
# "New Mexico" is a US state, "Georgia" a US state: the country forms above never match them.
_NOT = re.compile(r"\bnew mexico\b", re.I)
_SEG = re.compile(r"\s*(?:;|\||/| or | and |\n|•)\s*", re.I)

CONSULTANT = re.compile(r"\b(consultants?|berater(in)?)\b", re.I)


def _region(location: str) -> str:
    """'Eastern Europe' / 'LATAM' when EVERY place the location names is there, else ''."""
    loc = _NOT.sub(" ", str(location or ""))
    segs = [s for s in _SEG.split(loc) if s.strip() and s.strip().lower() not in ("remote", "hybrid", "on-site", "onsite")]
    if not segs:
        return ""
    found = []
    for s in segs:
        ee, la = _EE.search(s), _LA.search(s)
        if not (ee or la):
            # a segment that names nowhere (e.g. "Remote", a district) does not rescue a job; one that names a
            # real other place does
            if re.search(r"[A-Za-z]{3,}", s) and not re.fullmatch(r"\s*(remote|hybrid|on-?site|office|\(.*\))\s*", s, re.I):
                if re.search(r"\b(germany|deutschland|europe|emea|uk|united kingdom|france|spain|italy|netherlands|"
                             r"belgium|austria|switzerland|ireland|sweden|denmark|norway|finland|portugal|israel|"
                             r"united states|usa|canada|worldwide|anywhere|global|[A-Z][a-z]+, [A-Z]{2}\b)", s, re.I):
                    return ""
            continue
        found.append((ee.group(0) if ee else la.group(0), "Eastern Europe" if ee else "LATAM"))
    return "%s (%s)" % (found[0][1], found[0][0]) if found else ""


_CUR = r"(?P<cur>€|\$|eur\b|euro?s?\b|usd\b|us\$)"
_BAD_CUR_PREFIX = re.compile(r"(c|ca|cad|a|au|aud|nz|hk|s|sg|r|mx)\$\s*$", re.I)
_NUM = r"(?P<{n}>\d{{1,3}}(?:[.,\s]\d{{3}})+|\d+(?:[.,]\d+)?)\s*(?P<{n}k>k\b|K\b|thousand)?"
_AMT_RX = re.compile(
    r"(?:" + _CUR + r"\s*" + _NUM.format(n="a") + r"(?:\s*(?:-|–|—|to|bis)\s*(?:€|\$|eur|usd|us\$)?\s*" + _NUM.format(n="b") + r")?"
    r"|" + _NUM.format(n="c") + r"(?:\s*(?:-|–|—|to|bis)\s*" + _NUM.format(n="d") + r")?\s*(?P<cur2>€|eur\b|euros?\b|usd\b)"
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
        if not 15000 <= annual <= 2000000:
            continue
        c = "EUR" if cur in ("€", "eur", "euro", "euros") else "USD"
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
    if re.search(r"\bhybrid\b", loc, re.I) and not re.search(r"\bremote\b", loc, re.I):
        return "location says Hybrid"
    if re.search(r"[(\-–|,]\s*hybrid\s*\)?\s*$|\(hybrid\)", ttl, re.I) and not re.search(r"\bremote\b", ttl, re.I):
        return "the title says Hybrid"
    if (_HYB_FIELD.search(t) or _HYB_PHRASE.search(t)) and not _REMOTE_OK.search(t) and not re.search(r"\bremote\b", loc, re.I):
        m = _HYB_FIELD.search(t) or _HYB_PHRASE.search(t)
        return "the posting says '%s'" % re.sub(r"\s+", " ", m.group(0)).strip()[:60]
    return ""


def reject(title: str = "", location: str = "", text: str = "") -> str:
    """'' or 'Low pay: ...' / 'Hybrid: ...'. Never raises."""
    try:
        if CONSULTANT.search(str(title or "")):
            return "Low pay: consultant role"
        rg = _region(location)
        if rg:
            return "Low pay: %s" % rg
        sal = salaries(text)
        if sal:
            best = max(sal, key=lambda x: x[0])
            if best[0] < FLOOR:
                return "Low pay: salary up to %s %s%s, below %dk" % (best[1], format(int(best[0]), ","), best[2], FLOOR // 1000)
        h = hybrid(title, location, text)
        if h:
            return "Hybrid: %s" % h
        return ""
    except Exception as e:                     # a rule must never take the qualifier down
        print("[lowpay] %s: %s" % (type(e).__name__, str(e)[:120]), flush=True)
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
    ck(R("Senior Solution Consultant").startswith("Low pay: consultant"), "a consultant title")
    ck(R("SAP Berater (m/w/d)").startswith("Low pay: consultant"), "a German Berater title")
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
              "Manage a portfolio of $5M in annual revenue.", "Salary: £70,000 per year", "Salary: C$90,000 per year",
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
    print("lowpay selftest: %d failure(s)" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(_selftest())
