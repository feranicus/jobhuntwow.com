"""IS THIS A US JOB, AND WHAT DOES HE SAY TO A US EMPLOYER? (2026-12-11)

His rule: for every US job, use his US company's address (CyberGod LLC, Delaware) and US phone, and
say in the cover letter that he works remotely from Europe across US hours, needs no visa, and can
contract B2B through the LLC. The FACTS live in candidate.md `## us_presence` (one home, his words);
this module only decides WHETHER a job is in the US, and reads that section. PURE, never raises."""
from __future__ import annotations

import re

_STATES = ("alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|"
           "idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|"
           "minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|"
           "new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|"
           "south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|"
           "wisconsin|wyoming|district of columbia")
_CODES = ("AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|"
          "NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC")
US_RX = re.compile(r"\b(united states|u\.s\.a?\.?|usa|us-remote|remote[ ,(-]+us\b|americas)\b|\b(%s)\b" % _STATES, re.I)
# "Austin, TX" - case-SENSITIVE on purpose. DE, IL, IN and CA are left OUT: in job feeds they are
# just as often Germany, Israel, India and Canada ("Munich, DE"), and a European job wrongly read as
# American would get his Delaware address. Those four states count when written in full.
US_CODE_RX = re.compile(r",\s*(%s)\b" % "|".join(c for c in _CODES.split("|") if c not in ("DE", "IL", "IN", "CA")))
# HIS MASABI JOB (2026-12-20): Ashby wrote the location as "US - East Coast" and nothing above read it as the
# US, so the letter lost his US paragraph and the header kept his German address. A capital "US" standing alone
# in a LOCATION is the country (case-sensitive: "us" in text is a pronoun); so are the US coasts, US time zones
# and "North America" (no Canadian city in it - is_ca() is asked first).
US_WORD_RX = re.compile(r"(?<![A-Za-z])(US|U\.S\.|USA)(?![A-Za-z])")
US_AREA_RX = re.compile(r"\b(east coast|west coast|midwest|north america|eastern time|pacific time|central time|"
                        r"mountain time)\b", re.I)
US_ZONE_RX = re.compile(r"(?<![A-Za-z])(EST|EDT|PST|PDT|CST|CDT|MST|MDT|ET|PT)(?![A-Za-z])")
# the posting's OWN words when the board gave no location: "Location: US - East Coast", "US - West Coast",
# "East Coast hours", "work EST hours" - each anchored, never a bare "us"
US_TEXT_RX = re.compile(r"\blocation\s*[:\-\u2013\n]\s*(us|usa|u\.s\.a?\.?|united states|north america)\b|"
                        r"\b(us|u\.s\.)\s*[-\u2013]\s*(east|west) coast\b|\b(east|west) coast\b[^.\n]{0,25}\b(hours|time ?zone|"
                        r"based|time)\b|\b(est|pst|et|pt|eastern|pacific)\b[^.\n]{0,15}\b(hours|time ?zone|working hours)\b",
                        re.I)
NOT_US_RX = re.compile(r"\b(excl\.?|excluding|except|outside( of)?|not in|non-?)\s*(the\s*)?(us|u\.s\.a?\.?|usa|united states)\b|"
                       r"\b(georgia,? (tbilisi|country)|tbilisi|new south wales|western australia|"
                       r"washington,? uk|birmingham,? uk)\b", re.I)


# WHAT ONLY A US EMPLOYER WRITES (2026-12-25, Planet Depos: "Remote", dollars and a 401(k) - and he got German documents). A posting that is
# also open to Europe or the world keeps his German ones.
# a US posting without the word: two of these signs together (US salary range, US benefits, US law), 26 Dec 2026
US_HINTS = tuple(re.compile(x, re.I) for x in (r"\$\s?\d{2,3}(,\d{3}|k)\b[^\n]{0,40}(-|\u2013|\u2014|to)\s*\$?\s?\d{2,3}(,\d{3}|k)\b", r"\b(medical|health),? (dental|vision)\b|\bdental,? (and |& )?vision\b", r"\bpaid time off\b|\bPTO\b", r"\be-?verify\b",
                                                r"\bprotected veteran|\bveteran status\b", r"\bamericans with disabilities\b|\bADA\b", r"\bfair chance\b|\bpay transparency\b", r"\b(FSA|HSA|FMLA)\b", r"\bat-?will\b", r"\bsocial security number\b|\bbackground check\b"))
US_SIGN_RX = re.compile(r"\b401\s?\(?k\)?|\bw-?2 (employee|position|only)\b|\bEOE\b|\bequal employment opportunity commission\b|\bFLSA\b|\bunited states only\b|\bus only\b", re.I)
WIDER_RX = re.compile(r"\b(worldwide|anywhere in the world|work from anywhere|emea|europe(an)?|europa|germany|deutschland|united kingdom|international applicants)\b|(?-i:\bEU\b)", re.I)
# A POSTING FROM SOMEWHERE ELSE THAT MENTIONS THE US (26 Dec, envelio in Cologne: "three months a year from anywhere in the EU or the USA" in the
# benefits, and his German form got the US phone number and dollars). German text, a gender tag or euros end the question.
GENDER_TAG_RX = re.compile(r"\((?:[mwfdxi]\s*[/|]\s*){1,3}[mwfdxi]\)|\ball genders\b|\bgn\)", re.I)
GERMAN_RX = re.compile(r"\b(und|der|die|das|mit|f\u00fcr|wir|du|sie|ihre?|deine?|unsere?|ist|oder|eine?|zu|bei|auf)\b", re.I)
EURO_RX = re.compile(r"\u20ac\s?\d|\d\s?(\u20ac|EUR\b|euro\b)", re.I)
# words of a location that name no place
_NO_PLACE = re.compile(r"\b(remote|anywhere|worldwide|hybrid|on-?site|flexible|fully|full|part|time|first|friendly|work|working|home|office|from|in|or|and|only|possible|100|nationwide|position|job|role|location|multiple|locations|various|ok|optional)\b|[^\w]|\d", re.I)


def elsewhere(text: str = "", title: str = "") -> bool:
    """The posting is written for another country, whatever it mentions."""
    t = str(text or "")[:20000]
    n = len(re.findall(r"\w+", t))
    return bool(GENDER_TAG_RX.search(str(title or "") + " " + t[:3000]) or EURO_RX.search(t) or (n >= 12 and len(GERMAN_RX.findall(t)) / n > 0.12))
# payroll systems that only US employers use for their job pages
US_HOST_RX = re.compile(r"(^|\.)(paylocity\.com|paycomonline\.net|paycor\.com|isolvedhire\.com|applicantpro\.com|governmentjobs\.com|usajobs\.gov)$", re.I)


def us_host(url: str = "") -> bool:
    from urllib.parse import urlparse
    try:
        return bool(US_HOST_RX.search(urlparse(str(url or "")).hostname or ""))
    except ValueError:
        return False


def place_unknown(location: str = "") -> bool:
    """True when a location names no place at all: blank, 'Remote', 'Anywhere', '(Hybrid)'..."""
    return bool(re.fullmatch(r"(?i)[\s(\[]*(remote|anywhere|worldwide|hybrid|on-?site|flexible)?[\s)\]]*",
                             str(location or "")))


def with_title(location: str = "", title: str = "") -> str:
    """HIS QUANTEXA CARD (2026-12-20): "Technical Project Manager - New York" with NO location from the board.
    When the location is blank or only says remote/anywhere, the TITLE's place words are read as the location."""
    loc = str(location or "").strip()
    if title and (not loc or re.fullmatch(r"(?i)[\s(\[]*(remote|anywhere|worldwide|hybrid|on-?site)?[\s)\]]*", loc)):
        return (loc + " " + str(title)).strip()
    return loc


def is_us(location: str = "", text: str = "", title: str = "") -> bool:
    """The LOCATION decides (with the title when it is blank); the posting text only when neither says."""
    loc = with_title(location, title)
    if NOT_US_RX.search(loc):
        return False
    if US_RX.search(loc) or US_CODE_RX.search(loc) or US_WORD_RX.search(loc) or US_AREA_RX.search(loc) \
            or US_ZONE_RX.search(loc):
        return True
    # ", CA" and ", IL" (his Mudflap job, 2026-12-20: "Palo Alto, CA" was read as NOT the US): California and
    # Illinois, UNLESS the place is a Canadian / Israeli one ("Toronto, CA", "Tel Aviv, IL"). DE and IN stay
    # out: "Munich, DE" and "Pune, IN" are far more common in these feeds than Delaware and Indiana.
    if re.search(r",\s*CA\b", loc) and not (CA_RX.search(loc) or CA_CODE_RX.search(loc)):
        return True
    if re.search(r",\s*IL\b", loc) and not IL_RX.search(loc):
        return True
    # ONLY A PLACE ENDS THE QUESTION. The title was joined to a blank location, so "Senior PM" counted as a place and the posting was never read
    if str(location or "").strip() and not re.search(r"remote|anywhere|worldwide", str(location), re.I):
        return False
    # "Cologne / Remote from Germany" IS A PLACE: whatever is left beside the word "remote" names one, and it is not in the US (asked above)
    if len(_NO_PLACE.sub("", str(location or ""))) >= 3 or elsewhere(text, title):
        return False
    whole = str(text or "")[:20000]
    if (US_SIGN_RX.search(whole) or sum(bool(x.search(whole)) for x in US_HINTS) >= 2) and not WIDER_RX.search(whole) and not CA_RX.search(whole) and not IL_RX.search(whole):
        return True
    t = str(text or "")[:4000]
    if re.search(r"\b(u\.s\. based|us-based|based in the (us|united states|usa)|within the (us|united states)|authori[sz]ed to work in the (us|united states))\b", t, re.I) or US_TEXT_RX.search(t):
        return True
    return bool(re.search(r"\b(united states|in the us|usa)\b", t, re.I)) and not WIDER_RX.search(t)     # a mention beside Europe says nothing


# AN ISRAEL JOB (his rule, 2026-12-12): his Israeli address and phone (candidate.md `## il_presence`).
IL_RX = re.compile(r"\b(israel|tel[ -]?aviv|jerusalem|haifa|herzliya|herzliyya|ra'?anana|petah[ -]?tikva|ashdod|"
                   r"be'?er[ -]?sheva|beersheba|rehovot|netanya|ramat[ -]?gan|hod[ -]?hasharon|yokneam|caesarea|"
                   r"kfar[ -]?saba|modi'?in|rishon[ -]?le[ -]?zion|bnei[ -]?brak|holon|givatayim|airport city)\b", re.I)


def is_il(location: str = "", text: str = "") -> bool:
    """The LOCATION decides; the posting text only when the location says nothing (remote, blank)."""
    loc = str(location or "")
    if IL_RX.search(loc):
        return True
    if loc.strip() and not re.search(r"remote|anywhere|worldwide", loc, re.I):
        return False
    return bool(re.search(r"\b(based in israel|in israel\b|israel[- ]based|tel aviv office)", str(text or "")[:4000], re.I))


def region(location: str = "", text: str = "", title: str = "") -> str:
    """'US' / 'IL' / '' - which of his contact blocks a form gets. US is checked first (his rule since 2026-12-11)."""
    if is_us(location, text, title):
        return "US"
    location = with_title(location, title)
    return "IL" if is_il(location, text) else ""


# CANADA (his rule, 2026-12-19: "all US based jobs or canadian based"). NOT part of region(): region()
# picks a FORM's contact block (US / IL), and Canada has none of its own. north_america() is what the cover
# letter and the qualifier use.
CA_RX = re.compile(r"\b(canada|canadian|toronto|vancouver|montr[eé]al|ottawa|calgary|edmonton|winnipeg|quebec|qu[eé]bec|"
                   r"mississauga|waterloo|kitchener|halifax|victoria,? bc|ontario|british columbia|alberta|manitoba|"
                   r"saskatchewan|nova scotia|new brunswick|newfoundland)\b", re.I)
CA_CODE_RX = re.compile(r",\s*(ON|BC|QC|AB|MB|SK|NS|NB|NL|PE)\b")


def is_ca(location: str = "", text: str = "", title: str = "") -> bool:
    loc = with_title(location, title)
    if CA_RX.search(loc) or CA_CODE_RX.search(loc):
        return True
    if loc.strip() and not re.search(r"remote|anywhere|worldwide", loc, re.I):
        return False
    return bool(re.search(r"\b(based in canada|in canada\b|canada[- ]based|within canada|"
                          r"authori[sz]ed to work in canada)", str(text or "")[:4000], re.I))


def north_america(location: str = "", text: str = "", title: str = "") -> str:
    """'US' / 'CA' / '' - the jobs whose letter says how he works for a North American employer."""
    if is_ca(location, "", title):
        return "CA"
    if is_us(location, text, title):
        return "US"
    return "CA" if is_ca(location, text, title) else ""


def country(location: str = "", text: str = "", title: str = "") -> str:
    """'US' / 'CA' / 'IL' / '' - whose papers a job gets: his US ones, his Israeli ones, or the German ones that serve Germany, the EU and the rest."""
    return north_america(location, text, title) or ("IL" if region(location, text, title) == "IL" else "")


def il_contact(pres: dict) -> dict:
    """His Israeli contact block for the documents, as on his Israeli CV: city and phone, no street."""
    p = pres or {}
    if not p.get("il_city"):
        return {}
    out = {"location": "%s, %s" % (p["il_city"], p.get("il_country") or "Israel")}
    ph = re.fullmatch(r"\+972(\d\d)(\d{3})(\d{4})", str(p.get("il_phone") or ""))
    if p.get("il_phone"):
        out["phone"] = "+972 %s %s %s" % ph.groups() if ph else p["il_phone"]
    return out


# WHAT A NORTH AMERICAN POSTING CAN ASK THAT HE CANNOT GIVE (2026-12-19). He is in Germany, works as a
# freelancer on a B2B contract through CyberGod LLC, covers US/Canadian hours and needs no visa - so the
# blockers are presence, citizenship, a clearance, and "employees only". Decided by CODE, before any model.
_EXCLUDE = (
    (re.compile(r"\b(must|need to|needs to|required to|have to)\s+(be\s+)?(currently\s+)?(reside|live|be located|"
                r"located|be based|based|be physically (located|present))\b[^.]{0,40}?\b(u\.?s\.?a?|united states|canada|"
                r"the us|the state of|commuting distance)\b", re.I), "Must live in the US/Canada"),
    (re.compile(r"\b(u\.?s\.?|united states|american|canadian)\s+citizen(s|ship)?\s+(only|is required|required)\b|"
                r"\bmust be an? (u\.?s\.?|united states|american|canadian) citizen\b", re.I), "Citizens only"),
    (re.compile(r"\b(active|current|secret|top secret|ts/sci|public trust)\s+(security\s+)?clearance\b|"
                r"\bclearance (is )?required\b", re.I), "Security clearance required"),
    (re.compile(r"\bw-?2 only\b|\bno (c2c|corp[- ]to[- ]corp|1099|third[- ]part(y|ies))\b", re.I),
     "Employees only (W2 / no C2C)"),
)
_PRESENCE = re.compile(r"\b(on-?site|in-office|in office|hybrid)\b", re.I)


def excludes(text: str) -> str:
    """'' or the reason a North American posting excludes a remote B2B freelancer from Germany."""
    t = str(text or "")[:20000]
    for rx, why in _EXCLUDE:
        if rx.search(t):
            return why
    if _PRESENCE.search(t) and not re.search(r"\bremote\b", t, re.I):
        return "On-site in North America"
    return ""


def presence(profile_text: str, section: str = "us_presence") -> dict:
    """candidate.md `## us_presence` -> {key: value}, inline # comments and quotes stripped (class 36)."""
    m = re.search(r"^##\s*%s\s*$(.*?)(?=^##\s|\Z)" % re.escape(section), str(profile_text or ""), re.M | re.S)
    out = {}
    for ln in (m.group(1).splitlines() if m else []):
        mm = re.match(r"\s*-\s*([a-z0-9_]+):\s*(.*)$", ln)
        if not mm:
            continue
        v = mm.group(2).strip()
        if v.startswith('"'):
            v = v[1:v.find('"', 1)] if v.find('"', 1) > 0 else v[1:]
        else:
            v = v.split("  #")[0].split(" #")[0].strip()
        out[mm.group(1)] = v.strip()
    return out


def us_contact(pres: dict) -> dict:
    """His US contact block for a North American job's DOCUMENTS (2026-12-20: "the address in resume and in
    cover letter is wrong, it suppose to be in USA"): CyberGod LLC's address and his US phone, from
    `## us_presence`. {} when the section has no address - never a half-invented one."""
    p = pres or {}
    street, city = p.get("us_address_line", ""), p.get("us_city", "")
    if not (street and city):
        return {}
    tail = " ".join(x for x in (p.get("us_state_code") or p.get("us_state", ""), p.get("us_postal_code", "")) if x)
    loc = ", ".join(x for x in (p.get("us_company", ""), street, city, tail, "USA") if x)
    out = {"location": loc}
    if p.get("us_phone"):
        out["phone"] = p["us_phone"]
    return out


if __name__ == "__main__":
    import os
    import sys
    fails = []

    def ck(c, n, d=""):
        print(("  ok   " if c else "  FAIL ") + n + (("  - %s" % (d,)) if d else ""))
        if not c:
            fails.append(n)
    ck(is_us("Austin, TX") and is_us("Remote - United States") and is_us("New York, NY") and is_us("Remote (US)"),
       "a US location is a US job")
    ck(not is_us("Berlin, Germany") and not is_us("Tbilisi, Georgia") and not is_us("Paris, FR")
       and not is_us("Lisbon, Portugal"), "a European location is not - Georgia the country included")
    ck(not is_us("Munich, DE") and not is_us("Tel Aviv, IL") and not is_us("Bangalore, IN") and is_us("Wilmington, Delaware"),
       "DE / IL / IN are Germany, Israel, India unless the state is written in full")
    ck(is_us("Remote", "Must be authorized to work in the United States") and not is_us("Remote", "Remote in the EU"),
       "a remote job is decided by its own text")
    ck(not is_us("Kraków, PL") and not is_us("Toronto, ON"), "a two-letter code that is not a state is not the US")
    ck(north_america("Toronto, ON") == "CA" and north_america("Austin, TX") == "US" and north_america("Berlin, Germany") == ""
       and north_america("Remote", "You must be authorized to work in Canada") == "CA"
       and north_america("Remote - United States") == "US", "North America: US and Canada, by location then text")
    ck(region("Toronto, ON") == "", "Canada never changes a FORM's contact block (region stays US/IL only)")
    ck(excludes("Candidates must reside in the United States.") == "Must live in the US/Canada"
       and excludes("Must be a US citizen.") == "Citizens only"
       and excludes("An active Secret clearance is required.") == "Security clearance required"
       and excludes("W2 only, no C2C.") == "Employees only (W2 / no C2C)"
       and excludes("This role is on-site in our Austin office five days a week.") == "On-site in North America",
       "what a North American posting can ask that a remote B2B freelancer cannot give")
    ck(excludes("Fully remote. Work from anywhere. Contractors welcome.") == ""
       and excludes("Hybrid or remote - your choice.") == ""
       and excludes("We value security and compliance; you will manage vendor contracts.") == "",
       "remote and contractor-friendly postings are NOT excluded (precision)")
    ck(region("Palo Alto, CA", "") == "US" and region("Chicago, IL", "") == "US" and north_america("Toronto, CA", "") == "CA"
       and region("Tel Aviv, IL", "") == "IL" and region("Munich, DE", "") == "", "', CA' is California and ', IL' Illinois - unless the city is Canadian / Israeli")
    ck(north_america("", "", "Technical Project Manager - New York") == "US"
       and north_america("Remote", "", "Senior PM - Toronto") == "CA"
       and north_america("Berlin, Germany", "", "PM - New York team") == "" and north_america("", "", "Cloud PM") == "",
       "his Quantexa card: a blank location reads the TITLE's place ('- New York'); a real location still wins")
    # his Masabi job (2026-12-20): Ashby's "US - East Coast" was read as NOT the US
    ck(all(north_america(l, "") == "US" for l in ("US - East Coast", "US - West Coast", "US Remote", "North America",
                                                 "Remote (EST)")),
       "a capital US, a US coast, a US time zone and North America in the LOCATION are the US")
    ck(all(north_america(l, "") == "" for l in ("Remote - Europe (excl. US)", "Worldwide except USA", "Munich, DE",
                                                "Remote - EMEA", "Paris, France")),
       "...and 'excl. US', Germany's DE and Europe are NOT")
    ck(is_us("", "About us. Location: US - East Coast.") and not is_us("", "Join us and help us grow our team"),
       "the posting's own 'Location: US' counts when the board gave none; the pronoun 'us' never does")
    ck(us_contact({"us_company": "CyberGod LLC", "us_address_line": "16192 Coastal Highway", "us_city": "Lewes",
                   "us_state_code": "DE", "us_postal_code": "19958", "us_phone": "+13025157794"})
       == {"location": "CyberGod LLC, 16192 Coastal Highway, Lewes, DE 19958, USA", "phone": "+13025157794"}
       and us_contact({"us_city": "Lewes"}) == {}, "his US contact block, and nothing half-invented without a street")
    here = os.path.dirname(os.path.abspath(__file__))
    cand = os.path.join(here, "..", "..", "agent", "userdata", "candidate.md")
    p = presence(open(cand, encoding="utf-8").read()) if os.path.exists(cand) else {}
    ck(p.get("us_company") == "CyberGod LLC" and p.get("us_postal_code") == "19958" and p.get("us_phone") == "+13025157794"
       and p.get("us_resides_in_us") == "No" and "B2B" in p.get("us_cover_letter_note", ""),
       "candidate.md us_presence is read with quotes and comments stripped", p)
    print("usjob selftest: %d check(s) failed" % len(fails))
    sys.exit(1 if fails else 0)
