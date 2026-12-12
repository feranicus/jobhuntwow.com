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
    here = os.path.dirname(os.path.abspath(__file__))
    cand = os.path.join(here, "..", "..", "agent", "userdata", "candidate.md")
    p = presence(open(cand, encoding="utf-8").read()) if os.path.exists(cand) else {}
    ck(p.get("us_company") == "CyberGod LLC" and p.get("us_postal_code") == "19958" and p.get("us_phone") == "+13025157794"
       and p.get("us_resides_in_us") == "No" and "B2B" in p.get("us_cover_letter_note", ""),
       "candidate.md us_presence is read with quotes and comments stripped", p)
    print("usjob selftest: %d check(s) failed" % len(fails))
    sys.exit(1 if fails else 0)
