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
NOT_US_RX = re.compile(r"\b(georgia,? (tbilisi|country)|tbilisi|new south wales|western australia|"
                       r"washington,? uk|birmingham,? uk)\b", re.I)


def is_us(location: str = "", text: str = "") -> bool:
    """The LOCATION decides; the posting text only when the location says nothing (remote, blank)."""
    loc = str(location or "")
    if NOT_US_RX.search(loc):
        return False
    if US_RX.search(loc) or US_CODE_RX.search(loc):
        return True
    if loc.strip() and not re.search(r"remote|anywhere|worldwide", loc, re.I):
        return False
    t = str(text or "")[:4000]
    return bool(re.search(r"\b(united states|u\.s\. based|us-based|within the us|in the us\b|usa\b|"
                          r"authori[sz]ed to work in the (us|united states))", t, re.I))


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


def region(location: str = "", text: str = "") -> str:
    """'US' / 'IL' / '' - which of his contact blocks a form gets. US is checked first (his rule since 2026-12-11)."""
    if is_us(location, text):
        return "US"
    return "IL" if is_il(location, text) else ""


# CANADA (his rule, 2026-12-19: "all US based jobs or canadian based"). NOT part of region(): region()
# picks a FORM's contact block (US / IL), and Canada has none of its own. north_america() is what the cover
# letter and the qualifier use.
CA_RX = re.compile(r"\b(canada|canadian|toronto|vancouver|montr[eé]al|ottawa|calgary|edmonton|winnipeg|quebec|qu[eé]bec|"
                   r"mississauga|waterloo|kitchener|halifax|victoria,? bc|ontario|british columbia|alberta|manitoba|"
                   r"saskatchewan|nova scotia|new brunswick|newfoundland)\b", re.I)
CA_CODE_RX = re.compile(r",\s*(ON|BC|QC|AB|MB|SK|NS|NB|NL|PE)\b")


def is_ca(location: str = "", text: str = "") -> bool:
    loc = str(location or "")
    if CA_RX.search(loc) or CA_CODE_RX.search(loc):
        return True
    if loc.strip() and not re.search(r"remote|anywhere|worldwide", loc, re.I):
        return False
    return bool(re.search(r"\b(based in canada|in canada\b|canada[- ]based|within canada|"
                          r"authori[sz]ed to work in canada)", str(text or "")[:4000], re.I))


def north_america(location: str = "", text: str = "") -> str:
    """'US' / 'CA' / '' - the jobs whose letter says how he works for a North American employer."""
    if is_ca(location, ""):
        return "CA"
    if is_us(location, text):
        return "US"
    return "CA" if is_ca(location, text) else ""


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
        mm = re.match(r"\s*-\s*([a-z_]+):\s*(.*)$", ln)
        if not mm:
            continue
        v = mm.group(2).strip()
        if v.startswith('"'):
            v = v[1:v.find('"', 1)] if v.find('"', 1) > 0 else v[1:]
        else:
            v = v.split("  #")[0].split(" #")[0].strip()
        out[mm.group(1)] = v.strip()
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
    here = os.path.dirname(os.path.abspath(__file__))
    cand = os.path.join(here, "..", "..", "agent", "userdata", "candidate.md")
    p = presence(open(cand, encoding="utf-8").read()) if os.path.exists(cand) else {}
    ck(p.get("us_company") == "CyberGod LLC" and p.get("us_postal_code") == "19958" and p.get("us_phone") == "+13025157794"
       and p.get("us_resides_in_us") == "No" and "B2B" in p.get("us_cover_letter_note", ""),
       "candidate.md us_presence is read with quotes and comments stripped", p)
    print("usjob selftest: %d check(s) failed" % len(fails))
    sys.exit(1 if fails else 0)
