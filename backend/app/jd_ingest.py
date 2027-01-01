"""jd_ingest.py — turn ANY job input into clean JD text + metadata.

Contract (every function returns the SAME dict shape):

    {"status": "ok" | "needs_paste" | "needs_local_fetch" | "error",
     "source": "text" | "greenhouse" | "lever" | "smartrecruiters" | "ashby" |
               "workday" | "html" | "blocked" | "error",
     "url": "<input url or ''>",
     "title": str, "company": str, "location": str,
     "text": str,          # clean JD body ('' unless status == ok)
     "note": str}          # human-readable explanation (why we could not fetch, etc.)

HONESTY RULE (project standing rule): we NEVER fabricate JD content. If a host blocks
datacenter IPs (LinkedIn / Indeed / Glassdoor) we say so and ask for a paste — we do not
guess, and we do not return a half-scraped consent page as if it were the job description.

Tiers, in descending reliability:
  1. text        — the user pasted it. Always works. This is the PRIMARY path.
  2. public JSON — Greenhouse / Lever / SmartRecruiters / Ashby / Workday CXS. Structured,
                   unauthenticated, stable. Real title/company/location.
  3. generic HTML— any company career page. schema.org JSON-LD first, then tag-strip.
  4. blocked     — LinkedIn / Indeed / Glassdoor / StepStone / Xing: return needs_paste.
"""
from __future__ import annotations

import html as _html
import json
import re
from typing import Any
from urllib.parse import urlparse, urlsplit

import httpx

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
TIMEOUT = httpx.Timeout(20.0, connect=10.0)
MAX_BYTES = 3000000            # don't swallow a 50 MB page
MAX_TEXT = 40000               # JD text we keep (plenty; prompts cap lower)

# Hosts that actively block datacenter IPs / require a logged-in session.
# Scraping these from a server returns a login wall or a 999 - never a JD.
BLOCKED = (
    "linkedin.com", "indeed.com", "indeed.co.uk", "indeed.de", "glassdoor.com",
    "glassdoor.de", "glassdoor.co.uk", "ziprecruiter.com", "monster.com",
    "monster.de", "stepstone.de", "xing.com", "dice.com",
)


# --------------------------------------------------------------------------- helpers
def _blank(status: str = "error", source: str = "error", url: str = "", note: str = "") -> dict:
    return {"status": status, "source": source, "url": url,
            "title": "", "company": "", "location": "", "text": "", "note": note}


def _clean(s: Any) -> str:
    """Collapse whitespace, unescape entities, coerce anything to str."""
    if s is None:
        return ""
    if not isinstance(s, str):
        s = str(s)
    s = _html.unescape(s)
    s = s.replace(" ", " ").replace("​", "")
    s = re.sub(r"[ \t\f\v]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


_BLOCK_TAGS = ("p", "div", "li", "br", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
               "section", "article", "ul", "ol", "table")


def html_to_text(raw: str) -> str:
    """Strip HTML to readable text. No bs4/lxml dependency - deterministic regex pass.

    Drops script/style/noscript/svg/nav/header/footer/form, turns block tags into
    newlines and list items into '- ' bullets, then unescapes entities.
    """
    if not raw:
        return ""
    s = raw
    # Some ATS APIs return HTML-ESCAPED markup: Greenhouse's `content` is "&lt;p&gt;..." not
    # "<p>...". Verified against boards-api.greenhouse.io/v1/boards/stripe/jobs/7954688 (2026-07).
    # Strip-then-unescape would leak literal "<p>" INTO the JD text, so unescape first when the
    # payload has no real tags. Bounded loop: never more than two passes.
    for _ in range(2):
        if "<" not in s and "&lt;" in s:
            s = _html.unescape(s)
        else:
            break
    for tag in ("script", "style", "noscript", "svg", "iframe", "template",
                "nav", "header", "footer", "form", "select"):
        s = re.sub(r"<" + tag + r"\b[^>]*>.*?</" + tag + r"\s*>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<!--.*?-->", " ", s, flags=re.S)
    s = re.sub(r"<li\b[^>]*>", "\n- ", s, flags=re.I)
    s = re.sub(r"</?(" + "|".join(_BLOCK_TAGS) + r")\b[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = _html.unescape(s)
    s = s.replace(" ", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n[ \t]+", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    lines = [ln.strip() for ln in s.split("\n")]
    return "\n".join(ln for ln in lines if ln).strip()


def _meta(raw: str, *names: str) -> str:
    """Pull a <meta property/name=...> content value."""
    for n in names:
        m = re.search(r"<meta[^>]+(?:property|name)\s*=\s*[\"']" + re.escape(n) + r"[\"'][^>]*>",
                      raw, re.I)
        if m:
            c = re.search(r"content\s*=\s*[\"'](.*?)[\"']", m.group(0), re.S | re.I)
            if c and c.group(1).strip():
                return _clean(c.group(1))
    return ""


def _jsonld_jobposting(raw: str) -> dict:
    """schema.org JobPosting in a <script type=application/ld+json> block.

    Most decent career pages emit this (Google for Jobs requires it), so it is by far
    the best generic signal - real title/company/location/description, no guessing.
    """
    pat = r"<script[^>]+type\s*=\s*[\"']application/ld\+json[\"'][^>]*>(.*?)</script>"
    for m in re.finditer(pat, raw, re.S | re.I):
        blob = m.group(1).strip()
        try:
            data = json.loads(blob)
        except Exception:
            continue
        stack = [data]
        while stack:
            cur = stack.pop()
            if isinstance(cur, list):
                stack.extend(cur)
            elif isinstance(cur, dict):
                t = cur.get("@type")
                types = t if isinstance(t, list) else [t]
                if any(str(x).lower() == "jobposting" for x in types if x):
                    return cur
                if "@graph" in cur:
                    stack.append(cur["@graph"])
    return {}


def _addr(node: Any) -> str:
    """Best-effort location string out of a schema.org jobLocation node."""
    if isinstance(node, list):
        node = node[0] if node else None
    if not isinstance(node, dict):
        return _clean(node) if node else ""
    a = node.get("address") or node
    if isinstance(a, list):
        a = a[0] if a else {}
    if isinstance(a, str):
        return _clean(a)
    if not isinstance(a, dict):
        return ""
    flat = []
    for p in (a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry")):
        if isinstance(p, dict):
            p = p.get("name") or p.get("addressCountry")
        if p:
            flat.append(_clean(p))
    return ", ".join(flat)


def _named(node: Any) -> Any:
    """applicantLocationRequirements: [{"name": "United States"}] as a place _addr can read. Several countries = no single place."""
    n = node if isinstance(node, list) else [node] if node else []
    names = [str(x.get("name") or "") for x in n if isinstance(x, dict) and x.get("name")]
    return names[0] if len(names) == 1 else ""


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except Exception:
        return ""


def _looks_like_jd(text: str) -> bool:
    """Cheap sanity gate so we don't hand a cookie banner to the LLM as a JD."""
    if len(text) < 400:
        return False
    low = text.lower()
    hits = sum(1 for k in ("responsibilit", "qualificat", "experience", "you will",
                           "requirements", "about the role", "skills", "we offer",
                           "aufgaben", "profil", "wir bieten", "erfahrung")
               if k in low)
    return hits >= 2


# --------------------------------------------------------------------------- primary path
# A PASTED JD IS MOSTLY SECTION HEADERS. The old sniff took the FIRST line as the title, so a
# LinkedIn paste produced title="About the job" and company="" — which is exactly what his Pipeline
# card showed, next to `(employer not recorded)`. These are headers, never a job title and never an
# employer.
_SECTION = re.compile(
    r"^(about (the )?(job|role|us|company|team|position)|job description|description|overview|"
    r"summary|responsibilities|key responsibilities|requirements|qualifications|what you.?ll do|"
    r"what we.?re looking for|who (we are|you are)|the role|the opportunity|benefits|perks|"
    r"why join|how to apply|apply now|equal opportunit|compensation|salary|location|employment type|"
    r"seniority level|job function|industries|posted|apply)\b", re.I)
# Words that make a fragment a SENTENCE about a company rather than the company's NAME.
_NOT_A_NAME = re.compile(r"\b(we|our|you|your|they|their|the team|this role|candidate|position)\b", re.I)
# A single generic noun is not an employer, however it was captured.
_GENERIC = {"team", "company", "employer", "client", "us", "role", "job", "position", "group",
            "organisation", "organization", "department", "office", "business"}


def _looks_like_name(v: str) -> str:
    """Clean a candidate employer name, or return '' — a bad guess is worse than none.

    A company NAME is short, has letters, is not a sentence and is not a section header. Everything
    that fails those is dropped rather than typed onto a card and into a filename."""
    orig = _clean(str(v or ""))
    v = orig.strip(" \t-–—:·|,.")
    # CHECK THE ORIGINAL TOO. "the team" strips to "team", which then slipped past the
    # sentence filter that was written to catch exactly that phrase.
    if _NOT_A_NAME.search(orig):
        return ""
    v = re.sub(r"^(?:the|at|join|about)\s+", "", v, flags=re.I).strip()
    if v.lower() in _GENERIC:
        return ""
    v = re.sub(r"[.,;:!]+$", "", v).strip()
    if not (2 <= len(v) <= 60):
        return ""
    if not re.search(r"[A-Za-z\u0590-\u05FF\u0400-\u04FF]", v):      # letters, incl. Hebrew/Cyrillic
        return ""
    if _SECTION.match(v) or _NOT_A_NAME.search(v):
        return ""
    if len(v.split()) > 6:
        return ""
    return v


def looks_like_company(v: str) -> str:
    """Public name for the cleaner — `electronic.py` needs it for the model's answer."""
    return _looks_like_name(v)


def company_in_text(candidate: str, body: str) -> str:
    """A MODEL MAY ONLY NAME SOMETHING THE JOB DESCRIPTION ACTUALLY SAYS.

    Same property as the closed option list and the Set-of-Mark index: the answer is checked against
    the source, so a hallucinated employer is structurally impossible rather than merely unlikely.
    Returns the cleaned name when it appears VERBATIM in the text (case-insensitively), else ''."""
    cand = _looks_like_name(candidate)
    if not cand:
        return ""
    hay = " ".join(str(body or "").split()).lower()
    return cand if cand.lower() in hay else ""


# WHAT A PASTED PAGE PUTS ABOVE THE TITLE. A LinkedIn paste begins with the image alt text of the
# employer's avatar -- "Company logo for Anaconda" -- and the first-plausible-line rule took it as
# the role. He got `cover_letter_anaconda_company-logo-for-anaconda.pdf` and a letter addressed to
# "Anaconda - Company logo for, Anaconda. Senior Technical Customer Success Manager - DACH".
# These are the lines a job board renders around a posting, never a job title.
_NOT_A_TITLE = re.compile(
    r"(?i)^\s*(?:"
    r"(?:company\s+)?logo(?:\s+(?:for|of))?\b"          # "Company logo for X", "logo"
    r"|image\s+(?:for|of)\b|photo\s+of\b|avatar\b|banner\b|cover\s+image\b"
    r"|\d+\s*(?:-|to)?\s*\d*\s*(?:followers?|employees?|applicants?)\b"
    r"|(?:apply|save|share|report|easy\s+apply|show\s+more|see\s+more|sign\s+in)\b\s*$"
    r"|posted\s+\d|\d+\s+(?:days?|hours?|minutes?|weeks?|months?)\s+ago\b"
    r"|(?:full|part)-time\b\s*$|remote\b\s*$|on-?site\b\s*$|hybrid\b\s*$"
    r"|matches?\s+your\b|your\s+profile\b|skills?\s*:\s*$"
    r")")


def looks_like_title(line: str) -> bool:
    """Could this line be the ROLE? A refusal, not a guess: anything that reads as page furniture
    is rejected so the NEXT line -- which is usually the actual title -- gets its turn."""
    v = _clean(line or "")
    if not v or len(v) > 110 or len(v) < 2:
        return False
    return not _NOT_A_TITLE.search(v)


def _is_employer_line(line: str, head: list) -> bool:
    """Is this standalone line the EMPLOYER rather than the role?

    A job board prints the employer on its own line above the title AND again in the byline under
    it: `Anaconda` ... `Anaconda · Germany (Remote)`. So a short line that reappears at the start of
    a byline (`X ·`, `X |`, `X -`) is the company, and taking it as the title is how a run produced
    title="Anaconda", company="Anaconda" and a file called `resume_anaconda_anaconda.pdf`.
    """
    v = _clean(line or "")
    if not v or len(v) > 60 or len(v.split()) > 5:
        return False
    rx = re.compile(r"^" + re.escape(v) + r"\s*(?:[·|]|\s[-–—]\s)", re.I)
    for other in head:
        o = _clean(other)
        if o != v and rx.match(o):
            return True
    return False


def sniff_title_company(body: str) -> tuple:
    """(title, company) from a PASTED job description. Deterministic, conservative, and tested.

    HIS WORDS (2026-09-18): *"why Employer not recorded? in every job description there is a name of
    the company so this suppose to be there"*. He is right — the name is nearly always in the text;
    the old sniff only understood a literal `Company:` label, which almost no posting uses.

    The ladder, most explicit first. Every candidate goes through `_looks_like_name()`, so a section
    header or half a sentence can never become the employer."""
    raw = [ln.rstrip() for ln in str(body or "").split("\n")]
    bullet = re.compile(r"^\s*[-*•·▪]\s+")
    lines, listish = [], []
    for ln in raw:
        st = ln.strip(" #*-–—\t")
        if st:
            lines.append(st)
            listish.append(bool(bullet.match(ln)))
    head = lines[:25]
    title = company = ""

    for ln in head:
        if len(ln) > 160:
            continue
        m = re.match(r"^(?:job\s*)?(?:title|position|role)\s*[:\-]\s*(.+)$", ln, re.I)
        if m and not title and looks_like_title(m.group(1)):
            title = _clean(m.group(1))
        m = re.match(r"^(?:company|employer|organisation|organization|client)\s*[:\-]\s*(.+)$",
                     ln, re.I)
        if m and not company:
            company = _looks_like_name(m.group(1))

    # The title line itself very often carries the employer: "Product Manager at Acme".
    if not title:
        for i, ln in enumerate(head):
            # "SRE" and "CTO" are real titles; a 6-character floor dropped them.
            if (2 <= len(ln) <= 110 and not _SECTION.match(ln)
                    and not ln.endswith((".", ":")) and not listish[i]
                    and looks_like_title(ln)
                    and not _is_employer_line(ln, head)):
                title = _clean(ln)
                break
    if title and not company:
        m = re.search(r"\s+(?:at|@|·|\|)\s+([^|·]+)$", title)
        if m:
            cand = _looks_like_name(m.group(1))
            if cand:
                company = cand
                title = _clean(title[:m.start()])

    text = "\n".join(lines[:80])
    # THE BYLINE NAMES THE EMPLOYER, and we already identified it while refusing it as a title:
    # `Anaconda` on its own line and `Anaconda · Germany (Remote)` two lines down. Using it here
    # means a LinkedIn paste answers "who is this job with?" from the posting's own words instead
    # of falling through to the model rung or the URL.
    if not company:
        for ln in head:
            if _is_employer_line(ln, head):
                cand = _looks_like_name(ln)
                if cand:
                    company = cand
                    break
    if not company:
        for rx in (
            # "About Acme" — but `_SECTION` rejects About the job / About us / About the role.
            r"^[Aa]bout\s+([A-Z][^\n:]{1,58})$",
            # "Acme is hiring a …" / "Acme is looking for …" / "Acme is seeking …"
            r"^([^\n]{2,58}?)\s+is\s+(?:hiring|looking for|seeking|searching for|recruiting)\b",
            # "Join Acme" / "Join us at Acme" / "here at Acme" / "work at Acme"
            # CAPITALISED WORDS ONLY, or the sentence rides along: "Join us at Canonical and ship
            # Ubuntu" captured the whole clause as the employer. A name is Capitalised; `and ship`
            # is not, so the capture simply stops there.
            r"\b(?:[Jj]oin|[Hh]ere at|[Ww]ork(?:ing)? at|[Cc]areer at|[Tt]eam at)\s+(?:us\s+at\s+)?"
            r"([A-Z][A-Za-z0-9&.\-]*(?:\s+(?:&|[A-Z][A-Za-z0-9&.\-]*)){0,3})\b",
            # "At Acme, we …" — the comma is what makes this safe to cut on.
            r"^[Aa]t\s+([A-Z][A-Za-z0-9&.\- ]{1,40}),",
            # "… at Acme." near the top of the body
            r"\b[Aa]t\s+([A-Z][A-Za-z0-9&.\-]{2,30}(?:\s+[A-Z][A-Za-z0-9&.\-]{1,20}){0,2})\b",
        ):
            for m in re.finditer(rx, text, re.M):
                cand = _looks_like_name(m.group(1))
                if cand:
                    company = cand
                    break
            if company:
                break
    return title, company


# Kept as the old name so every existing caller keeps working (one home, two spellings).
def _guess_title_company(body: str) -> tuple:
    return sniff_title_company(body)


def from_text(text: str, title: str = "", company: str = "", location: str = "",
              url: str = "") -> dict:
    """Pasted JD. ALWAYS works - this is the path we tell users to prefer."""
    body = _clean(text)
    if len(body) < 40:
        return _blank("error", "text", url,
                      "The pasted job description is too short to tailor against "
                      "(need at least ~40 characters of real JD text).")
    if len(body) > MAX_TEXT:
        body = body[:MAX_TEXT]
    guess_t, guess_c = _guess_title_company(body)
    return {"status": "ok", "source": "text", "url": url,
            "title": _clean(title) or guess_t,
            "company": _clean(company) or guess_c,
            "location": _clean(location),
            "text": body,
            "note": "Parsed from pasted text."}


# --------------------------------------------------------------------------- ATS parsers
_RE_GREENHOUSE = re.compile(
    r"(?:boards|job-boards)\.greenhouse\.io/(?:embed/job_app\?for=)?(?P<board>[A-Za-z0-9_.-]+)"
    r"(?:/jobs/(?P<jid>\d+))?", re.I)
_RE_GH_QS = re.compile(r"[?&](?:gh_jid|for)=(?P<v>[A-Za-z0-9_.-]+)", re.I)
_RE_LEVER = re.compile(r"jobs\.(?:eu\.)?lever\.co/(?P<co>[A-Za-z0-9_.-]+)/(?P<jid>[A-Za-z0-9-]+)", re.I)
_RE_SR = re.compile(r"(?:jobs|careers)\.smartrecruiters\.com/(?:[^/]*/)?(?P<co>[A-Za-z0-9_.-]+)/(?P<jid>\d+)", re.I)
_RE_ASHBY = re.compile(r"jobs\.ashbyhq\.com/(?P<org>[A-Za-z0-9_.-]+)/(?P<jid>[A-Za-z0-9-]+)", re.I)
_RE_WD = re.compile(
    r"(?P<host>[a-z0-9-]+\.(?:wd\d+\.)?myworkdayjobs\.com)/(?:[a-z]{2}-[A-Z]{2}/)?"
    r"(?P<site>[A-Za-z0-9_-]+)/(?:job/)?(?P<path>.+)$", re.I)


def _selftest() -> int:
    """`python backend/app/jd_ingest.py --logic` — the pasted-JD sniff, which is what he pastes.

    MEASURED (2026-09-18): his Pipeline card read `(employer not recorded)` with the title
    "About the job", because the old sniff understood only a literal `Company:` label and took the
    first line — a LinkedIn section header — as the title. His note: *"in every job description
    there is a name of the company so this suppose to be there"*."""
    fails = []

    def ck(c, m):
        print(("  OK   " if c else "  FAIL ") + m)
        if not c:
            fails.append(m)

    print("[jd_ingest] what a PASTED job description says about itself")
    CASES = [
        ("About the job\nFireblocks is looking for a Senior Product Manager to join our team.",
         "", "Fireblocks", "'<Company> is looking for' — the LinkedIn paste that started this"),
        ("Senior Project Manager at Cisco Systems\nAbout the job\nyou will lead...",
         "Senior Project Manager", "Cisco Systems", "'<Title> at <Company>' splits into both"),
        ("Product Manager\nAbout Acme Robotics\nWe build robots.",
         "Product Manager", "Acme Robotics", "'About <Company>' is a name; 'About the job' is not"),
        ("Job Title: Data Engineer\nCompany: Zalando SE\nLocation: Berlin",
         "Data Engineer", "Zalando SE", "explicit labels still win"),
        ("Backend Engineer\nAt Monzo, we are building a bank.",
         "Backend Engineer", "Monzo", "'At <Company>, we …'"),
        ("Cloud Architect\nJoin us at Canonical and ship Ubuntu.",
         "Cloud Architect", "Canonical", "the capture stops at the first lowercase word"),
        ("SRE\nWorking at Booking.com means scale.", "SRE", "Booking.com", "a 3-letter title is a title"),
    ]
    for body, wt, wc, why in CASES:
        t, c = sniff_title_company(body)
        ck(c == wc and (not wt or t == wt), "%s  ->  %r / %r" % (why, t, c))

    # A BAD GUESS IS WORSE THAN NONE: these must produce NOTHING rather than prose on a card.
    for body, why in (
        ("About the job\nWe are looking for someone who can lead.", "no name present -> no employer"),
        ("About the job\nAbout us\nWe are a great team.", "'About us' is never an employer"),
        ("About the job\nResponsibilities\n- do things", "a bullet is never the job title"),
        ("Overview\nRequirements\nQualifications", "section headers only -> nothing claimed"),
    ):
        t, c = sniff_title_company(body)
        ck(c == "", "%s (got %r)" % (why, c))
    ck(sniff_title_company("About the job\nResponsibilities\n- do things")[0] == "",
       "...and no title either")

    # THE MODEL RUNG'S SAFETY PROPERTY: it may only name what the posting says.
    jd_body = "About the job\nWe are Fireblocks, and we build custody software."
    ck(company_in_text("Fireblocks", jd_body) == "Fireblocks", "a name that IS in the JD is accepted")
    ck(company_in_text("Coinbase", jd_body) == "", "a name the JD never mentions is REFUSED")
    ck(company_in_text("fireblocks", jd_body) == "fireblocks", "matching ignores case")
    ck(company_in_text("We are", jd_body) == "", "...and the cleaner still applies")
    ck(company_in_text("", jd_body) == "" and company_in_text("Acme", "") == "",
       "nothing in, nothing claimed")

    for junk in ("we are hiring", "the team", "your next role", "a"):
        ck(_looks_like_name(junk) == "", "refuses %r as an employer name" % junk)
    ck(_looks_like_name("  Acme Robotics, ") == "Acme Robotics", "trims punctuation and spacing")
    ck(_looks_like_name("The Boston Consulting Group") == "Boston Consulting Group",
       "a leading article is not part of the name")

    # from_text() is the caller the Tailor page actually uses.
    d = from_text("About the job\nFireblocks is looking for a Senior Product Manager." + "x" * 60)
    ck(d["status"] == "ok" and d["company"] == "Fireblocks",
       "from_text() carries the employer out to the manifest, the card and the filename")
    d2 = from_text("About the job\n" + "y" * 80, company="Given Ltd")
    ck(d2["company"] == "Given Ltd", "an employer the caller supplies always wins over the sniff")

    # ---------------------------------------------------------------- a LinkedIn paste
    # HIS PASTE, 2026-09-22. The first line is the employer's avatar alt text, the second is the
    # employer on its own line, the third is the real role, and the fourth is the byline. The old
    # "first plausible line wins" rule took line 1, so he got a file called
    # `cover_letter_anaconda_company-logo-for-anaconda.pdf` and a letter addressed to
    # "Anaconda - Company logo for, Anaconda. Senior Technical Customer Success Manager - DACH".
    li = ("Company logo for Anaconda\n"
          "Anaconda\n"
          "Senior Technical Customer Success Manager - DACH\n"
          "Anaconda · Germany (Remote)\n"
          "2 weeks ago · 34 applicants\n"
          "About the job\n"
          "We are looking for a Technical CSM to own the DACH region.\n")
    t, c = sniff_title_company(li)
    ck(t == "Senior Technical Customer Success Manager - DACH",
       "a LinkedIn paste yields the ROLE, not the logo alt text  ->  %r" % t)
    ck(c == "Anaconda", "...and the byline answers who the job is with  ->  %r" % c)
    for noise in ("Company logo for Anaconda", "logo", "Image for Acme", "34 applicants",
                  "2 weeks ago", "Easy Apply", "Remote", "Full-time", "Save", "Show more"):
        ck(not looks_like_title(noise), "page furniture is never a title: %r" % noise)
    for real in ("Senior Technical Customer Success Manager - DACH", "SRE", "CTO",
                 "Project Manager", "Head of Platform Engineering"):
        ck(looks_like_title(real), "a real title is still a title: %r" % real)
    ck(_is_employer_line("Anaconda", ["Anaconda", "Anaconda · Germany (Remote)"]),
       "a name repeated as a byline prefix is the EMPLOYER line")
    ck(not _is_employer_line("Senior Technical Customer Success Manager - DACH",
                             ["Anaconda", "Anaconda · Germany"]),
       "...and a role that appears once is not")
    ck(sniff_title_company("Senior Project Manager at Cisco Systems\nAbout the job\nWe need...")
       == ("Senior Project Manager", "Cisco Systems"),
       "the ordinary paste is unchanged by any of this")

    print("=" * 50)
    if fails:
        print("[X] %d failed" % len(fails))
        return 1
    print("ALL JD-INGEST CONTRACTS HOLD")
    return 0


async def _get(client, url: str):
    return await client.get(url, headers={"User-Agent": UA,
                                          "Accept": "application/json, text/html;q=0.9"})


async def _greenhouse(client, url: str):
    m = _RE_GREENHOUSE.search(url)
    board = m.group("board") if m else ""
    jid = (m.group("jid") if m else "") or ""
    if not jid:
        q = _RE_GH_QS.search(url)
        if q and q.group("v").isdigit():
            jid = q.group("v")
    if not board or not jid:
        return None
    api = "https://boards-api.greenhouse.io/v1/boards/%s/jobs/%s?questions=false" % (board, jid)
    r = await _get(client, api)
    if r.status_code != 200:
        return _blank("error", "greenhouse", url,
                      "Greenhouse public API returned HTTP %s for board '%s' job %s. "
                      "Paste the JD text instead." % (r.status_code, board, jid))
    d = r.json()
    txt = html_to_text(d.get("content") or "")
    loc = ""
    if isinstance(d.get("location"), dict):
        loc = d["location"].get("name", "")
    return {"status": "ok" if txt else "needs_paste", "source": "greenhouse", "url": url,
            "title": _clean(d.get("title")), "company": _clean(board.replace("-", " ").title()),
            "location": _clean(loc), "text": txt[:MAX_TEXT],
            "note": "Greenhouse public board API (unauthenticated)."}


async def _lever(client, url: str):
    m = _RE_LEVER.search(url)
    if not m:
        return None
    co, jid = m.group("co"), m.group("jid")
    api = "https://api.lever.co/v0/postings/%s/%s?mode=json" % (co, jid)
    r = await _get(client, api)
    if r.status_code != 200:
        return _blank("error", "lever", url,
                      "Lever public API returned HTTP %s for %s/%s. Paste the JD text instead."
                      % (r.status_code, co, jid))
    d = r.json()
    body = d.get("descriptionPlain") or html_to_text(d.get("description") or "")
    for lst in d.get("lists") or []:
        body += "\n\n" + _clean(lst.get("text")) + "\n" + html_to_text(lst.get("content") or "")
    body += "\n\n" + (d.get("additionalPlain") or html_to_text(d.get("additional") or ""))
    cats = d.get("categories") or {}
    return {"status": "ok", "source": "lever", "url": url,
            "title": _clean(d.get("text")), "company": _clean(co.replace("-", " ").title()),
            "location": _clean(cats.get("location")), "text": _clean(body)[:MAX_TEXT],
            "note": "Lever public postings API (unauthenticated)."}


async def _smartrecruiters(client, url: str):
    m = _RE_SR.search(url)
    if not m:
        return None
    co, jid = m.group("co"), m.group("jid")
    api = "https://api.smartrecruiters.com/v1/companies/%s/postings/%s" % (co, jid)
    r = await _get(client, api)
    if r.status_code != 200:
        return _blank("error", "smartrecruiters", url,
                      "SmartRecruiters public API returned HTTP %s. Paste the JD text instead."
                      % r.status_code)
    d = r.json()
    sec = (d.get("jobAd") or {}).get("sections") or {}
    parts = []
    for key in ("companyDescription", "jobDescription", "qualifications", "additionalInformation"):
        node = sec.get(key) or {}
        htitle = _clean(node.get("title"))
        txt = html_to_text(node.get("text") or "")
        if txt:
            parts.append((htitle + "\n" if htitle else "") + txt)
    loc = d.get("location") or {}
    locs = ", ".join(_clean(loc.get(k)) for k in ("city", "region", "country") if loc.get(k))
    return {"status": "ok", "source": "smartrecruiters", "url": url,
            "title": _clean(d.get("name")),
            "company": _clean((d.get("company") or {}).get("name") or co),
            "location": locs, "text": _clean("\n\n".join(parts))[:MAX_TEXT],
            "note": "SmartRecruiters public postings API (unauthenticated)."}


async def _ashby(client, url: str):
    m = _RE_ASHBY.search(url)
    if not m:
        return None
    org, jid = m.group("org"), m.group("jid")
    api = "https://api.ashbyhq.com/posting-api/job-board/%s?includeCompensation=true" % org
    r = await _get(client, api)
    if r.status_code != 200:
        return _blank("error", "ashby", url,
                      "Ashby public job-board API returned HTTP %s for '%s'. "
                      "Paste the JD text instead." % (r.status_code, org))
    d = r.json()
    jobs = d.get("jobs") or []
    hit = next((j for j in jobs if str(j.get("id")) == jid), None)
    if hit is None:
        hit = next((j for j in jobs if jid in str(j.get("jobUrl", ""))), None)
    if hit is None:
        return _blank("needs_paste", "ashby", url,
                      "Ashby board '%s' is public but posting '%s' was not in the feed "
                      "(%d open roles listed) - it may be closed or internal. Paste the JD text."
                      % (org, jid, len(jobs)))
    body = hit.get("descriptionPlain") or html_to_text(hit.get("descriptionHtml") or "")
    return {"status": "ok", "source": "ashby", "url": url,
            "title": _clean(hit.get("title")),
            "company": _clean(d.get("name") or org),
            "location": _clean(hit.get("location")),
            "text": _clean(body)[:MAX_TEXT],
            "note": "Ashby public job-board API (unauthenticated)."}


_RE_WORKABLE = re.compile(r"apply\.workable\.com/(?:api/v1/accounts/)?(?P<acc>[A-Za-z0-9_.-]+)/(?:j|jobs)/(?P<sc>[A-Za-z0-9]+)", re.I)


def workable_location(d: dict) -> str:
    """'New York, New York, United States' from Workable's job JSON (city, region, country). PURE."""
    loc = d.get("location") if isinstance(d.get("location"), dict) else {}
    parts = [str(loc.get(k) or "").strip() for k in ("city", "region", "country")]
    out = ", ".join(p for p in parts if p)
    if d.get("remote") or str(d.get("workplace") or "").lower() == "remote":
        out = ("Remote - " + out) if out else "Remote"
    return out


async def _workable(client, url: str):
    """HIS BASK HEALTH CARD (2026-12-20): the page shows "Remote / New York, New York, United States" in its HEADER,
    which no description carries - so the job was never seen as a US job. Workable's public job JSON has the
    location (city, region, country), the workplace and the salary."""
    m = _RE_WORKABLE.search(url)
    if not m and re.search(r"apply\.workable\.com/j/[A-Za-z0-9]+", url):
        # THE SHORT LINK NAMES NO ACCOUNT, so the record that says "United States" was never read (Omilia, 26 Dec 2026). It answers with the long one.
        r = await _get(client, url)
        m = _RE_WORKABLE.search(str(r.headers.get("location") or "")) or _RE_WORKABLE.search(str(getattr(r, "text", "") or "")[:200000])
    if not m:
        return None
    api = "https://apply.workable.com/api/v1/accounts/%s/jobs/%s" % (m.group("acc"), m.group("sc"))
    r = await _get(client, api)
    if r.status_code != 200:
        return _blank("error", "workable", url,
                      "Workable's public job API returned HTTP %s. Paste the JD text instead." % r.status_code)
    d = r.json()
    loc = workable_location(d)
    body = "\n\n".join(x for x in (html_to_text(d.get("description") or ""),
                                     html_to_text(d.get("requirements") or ""),
                                     html_to_text(d.get("benefits") or "")) if x)
    head = ["Location: %s" % loc] if loc else []
    if d.get("salary_from") or d.get("salary_to"):
        head.append("Salary: %s %s - %s per %s" % (d.get("salary_currency_iso_code") or "", d.get("salary_from") or "",
                                                    d.get("salary_to") or "", d.get("salary_frequency") or "year"))
    return {"status": "ok" if body else "needs_paste", "source": "workable", "url": url,
            "title": _clean(d.get("title")), "company": _clean(m.group("acc").rsplit("-", 1)[0].replace("-", " ").title()),
            "location": _clean(loc), "text": _clean("\n".join(head) + "\n\n" + body)[:MAX_TEXT],
            "note": "Workable public job API (unauthenticated)."}


_RE_BREEZY = re.compile(r"(?P<co>[A-Za-z0-9-]+)\.breezy\.hr/p/(?P<pid>[A-Za-z0-9]+)", re.I)


def breezy_location(job: dict) -> str:
    """'Remote - Dallas, TX, United States' from one entry of Breezy's public /json feed. PURE."""
    loc = job.get("location") if isinstance(job.get("location"), dict) else {}
    country = loc.get("country") if isinstance(loc.get("country"), dict) else {}
    name = str(loc.get("name") or "").replace(", undefined", "").strip()
    cname = str(country.get("name") or loc.get("countryLabel") or "").strip()
    parts = [name] if name else []
    if cname and cname not in name:
        parts.append(cname)
    out = ", ".join(parts)
    if loc.get("is_remote"):
        out = ("Remote - " + out) if out else "Remote"
    return out


async def _breezy(client, url: str):
    """HIS URRLY CARD (2026-12-20): Breezy shows "Dallas, TX" in the page header only. Its public /json feed lists
    every open position with city, state, country, remote and salary - the location comes from there, the
    description from the page itself."""
    m = _RE_BREEZY.search(url)
    if not m:
        return None
    co, pid = m.group("co"), m.group("pid")
    r = await _get(client, "https://%s.breezy.hr/json" % co)
    if r.status_code != 200:
        return _blank("error", "breezy", url, "Breezy's public feed returned HTTP %s. Paste the JD text." % r.status_code)
    hit = next((j for j in (r.json() or []) if str(j.get("id")) == pid or str(j.get("friendly_id", "")).startswith(pid)), None)
    if hit is None:
        return _blank("needs_paste", "breezy", url, "Breezy board '%s' does not list position '%s' (closed?)." % (co, pid))
    loc = breezy_location(hit)
    page = await _generic_html(client, url)
    body = str(page.get("text") or "") if page.get("status") == "ok" else ""
    head = ["Location: %s" % loc] if loc else []
    if hit.get("salary"):
        head.append("Salary: %s" % hit["salary"])
    return {"status": "ok" if body else "needs_paste", "source": "breezy", "url": url,
            "title": _clean(hit.get("name")), "company": _clean((hit.get("company") or {}).get("name") or co),
            "location": _clean(loc), "text": _clean("\n".join(head) + "\n\n" + body)[:MAX_TEXT],
            "note": "Breezy public feed (location, salary) + the posting page (description)."}


async def location_of(url: str, timeout: float = 20.0) -> str:
    """The posting's OWN location, read from its ATS (Greenhouse, Lever, Ashby, SmartRecruiters, Workday, Workable).
    '' when it cannot be read. Never raises - an optional lookup never costs a tailored document."""
    import asyncio as _aio
    try:
        out = await _aio.wait_for(from_url(url), timeout=timeout)
        return str((out or {}).get("location") or "") if (out or {}).get("status") in ("ok", "needs_paste") else ""
    except Exception:
        return ""


async def _us_evidence(url: str, title: str, company: str, text: str, read=None, find=None) -> bool:
    """The posting names no place: is it a US job all the same? Its text, its page, then the employer's OWN posting (its address
    alone can say it: Paylocity is a US payroll system). Never raises."""
    import asyncio as _aio
    from . import usjob as _us
    if _us.us_host(url) or (text and _us.is_us("", text, title)):
        return True
    try:
        if find is None:
            from . import resolve as _rs
            find = _rs.employer_posting
        own = str((await _aio.to_thread(find, title, company) or {}).get("url") or "") if title and company else ""
    except Exception:
        own = ""
    if _us.us_host(own):
        return True
    for u in [x for x in (url, own) if x]:
        try:
            got = await _aio.wait_for((read or from_url)(u), timeout=20) or {}
        except Exception:
            continue
        if _us.is_us(str(got.get("location") or ""), str(got.get("text") or ""), title):
            return True
    return False


async def posting_location(location: str, url: str, lookup=None, title: str = "", company: str = "", text: str = "",
                           read=None, find=None) -> str:
    """The card's location, or - when it names NO place ('Remote', blank) - the posting's own, read from its ATS.
    Off with JHW_POSTING_LOOKUP=0 (and under the test suites' JHW_EGRESS_LOOKUP=0: tests never reach the net)."""
    import os as _os
    from . import usjob as _us
    loc = str(location or "").strip()
    if not url or not _us.place_unknown(loc):
        return loc
    if _os.environ.get("JHW_POSTING_LOOKUP") == "0" or _os.environ.get("JHW_EGRESS_LOOKUP") == "0":
        if lookup is None:
            return loc
    got = await (lookup or location_of)(url)
    if got and not _us.place_unknown(got):
        return got
    if (title or company or text) and await _us_evidence(url, title, company, text, read, find):
        return "United States"
    return loc


def legal_name(answer: dict) -> str:
    """PURE. Workday's hiringOrganization ("Williams Lea Limited", "0042 Acme GmbH") as one writes it in a letter, or ''."""
    org = (answer or {}).get("hiringOrganization") or {}
    n = _clean(org.get("name") if isinstance(org, dict) else org)
    n = re.sub(r"^[A-Z]{0,3}\d+[\s_-]+", "", n)
    n = re.sub(r"[\s,]+(limited|ltd|llc|inc|incorporated|plc|gmbh|ag|s\.?a\.?|b\.?v\.?|corp(oration)?|co)\.?$", "", n, flags=re.I).strip(" ,.-")
    return n if re.search(r"[A-Za-z]{3}", n) and len(n) <= 60 else ""


async def employer_name(company: str, url: str, client=None) -> str:
    """A WORKDAY LINK NAMES A TENANT, NOT AN EMPLOYER (26 Dec 2026): "Dear WLT Hiring Team" went into a letter to Williams Lea. Only when the
    company we hold is that tenant word, the posting's own record is asked. Never raises; no answer = what we had."""
    m = _RE_WD.search(str(url or ""))
    slug = lambda s: re.sub(r"[^a-z0-9]", "", str(s or "").lower())  # noqa: E731
    if not m or slug(company) not in ("", slug(m.group("host").split(".")[0])):
        return company
    import os as _os
    if client is None and _os.environ.get("JHW_EGRESS_LOOKUP") == "0":          # the test suites never reach the net
        return company
    api = "https://%s/wday/cxs/%s/%s/job/%s" % (m.group("host"), m.group("host").split(".")[0], m.group("site"), m.group("path").split("?")[0].strip("/"))
    try:
        if client is not None:
            r = await client.get(api, headers={"User-Agent": UA, "Accept": "application/json"})
        else:
            async with httpx.AsyncClient(timeout=12) as c:
                r = await c.get(api, headers={"User-Agent": UA, "Accept": "application/json"})
        return (legal_name(r.json()) if r.status_code == 200 else "") or company
    except Exception as e:
        print("[jd] employer name not read: %s" % type(e).__name__, flush=True)
        return company


async def _workday(client, url: str):
    """Workday CXS JSON. Public for most tenants, but a tenant can disable it - so a
    failure here is reported honestly, never patched over with a guess."""
    m = _RE_WD.search(url)
    if not m:
        return None
    host, site, path = m.group("host"), m.group("site"), m.group("path")
    tenant = host.split(".")[0]
    path = path.split("?")[0].strip("/")
    api = "https://%s/wday/cxs/%s/%s/job/%s" % (host, tenant, site, path)
    try:
        r = await client.get(api, headers={"User-Agent": UA, "Accept": "application/json"})
    except Exception as e:
        return _blank("needs_paste", "workday", url,
                      "Workday CXS request failed (%s). Paste the JD text." % type(e).__name__)
    if r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
        return _blank("needs_paste", "workday", url,
                      "Workday CXS endpoint returned HTTP %s for tenant '%s' - this tenant does "
                      "not expose the public JSON. Paste the JD text." % (r.status_code, tenant))
    try:
        whole_answer = r.json() or {}
        d = whole_answer.get("jobPostingInfo") or {}
    except Exception:
        whole_answer, d = {}, {}
    body = html_to_text(d.get("jobDescription") or "")
    return {"status": "ok" if body else "needs_paste", "source": "workday", "url": url,
            "title": _clean(d.get("title")), "company": legal_name(whole_answer) or _clean(tenant.replace("-", " ").title()),
            "location": _clean(d.get("location")), "text": body[:MAX_TEXT],
            "note": "Workday CXS public JSON."}


async def _generic_html(client, url: str) -> dict:
    """Any career page. JSON-LD JobPosting first (reliable), then tag-stripped body."""
    try:
        r = await _get(client, url)
    except Exception as e:
        return _blank("error", "html", url,
                      "Could not fetch the page (%s: %s). Paste the job description text instead."
                      % (type(e).__name__, e))
    if r.status_code in (301, 302, 303, 307, 308):
        loc = r.headers.get("location", "")
        same = _host(loc) == _host(url) if loc.startswith("http") else True
        return _blank("needs_paste", "html", url,
                      "The page redirected (HTTP %s -> %s). We do not follow redirects off-host; "
                      "paste the JD text instead." % (r.status_code, loc[:120])) if not same and "missing-job" not in loc else \
            _blank("needs_local_fetch", "html", url,
                   "The page redirected on-host (HTTP %s%s). Open it in your browser and paste the "
                   "final job description text." % (r.status_code, ", the job no longer exists" if "missing-job" in loc else ""))
    if r.status_code >= 400:
        return _blank("needs_paste", "html", url,
                      "The page returned HTTP %s. Many career sites block server-side fetches - "
                      "paste the job description text instead." % r.status_code)
    raw = r.text[:MAX_BYTES]

    ld = _jsonld_jobposting(raw)
    if ld:
        body = html_to_text(str(ld.get("description") or ""))
        org = ld.get("hiringOrganization") or {}
        company = _clean(org.get("name") if isinstance(org, dict) else org)
        if body and len(body) > 200:
            return {"status": "ok", "source": "html", "url": url,
                    "title": _clean(ld.get("title")), "company": company,
                    "location": _addr(ld.get("jobLocation")) or _addr(_named(ld.get("applicantLocationRequirements"))),
                    "text": body[:MAX_TEXT],
                    "note": "schema.org JobPosting (JSON-LD) found on the page."}

    body = html_to_text(raw)
    title = _meta(raw, "og:title", "twitter:title")
    if not title:
        t = re.search(r"<title[^>]*>(.*?)</title>", raw, re.S | re.I)
        title = _clean(t.group(1)) if t else ""
    company = _meta(raw, "og:site_name") or _host(url).replace("www.", "").split(".")[0].title()
    if not _looks_like_jd(body):
        return _blank("needs_paste", "html", url,
                      "Fetched the page but could not find a job description in it (likely "
                      "JavaScript-rendered or behind a consent wall). Paste the JD text - "
                      "that path always works.")
    return {"status": "ok", "source": "html", "url": url,
            "title": title, "company": company, "location": "",
            "text": body[:MAX_TEXT],
            "note": "Extracted from page HTML (best-effort). Verify the title/company fields."}


# --------------------------------------------------------------------------- entry point
async def from_url(url: str) -> dict:
    """Fetch + extract a JD from a URL. Never raises; always returns the contract dict."""
    url = (url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        return _blank("error", "error", url, "URL must start with http:// or https://")
    try:
        p = urlparse(url)
    except Exception:
        return _blank("error", "error", url, "Malformed URL.")
    host = (p.hostname or "").lower()
    if not host:
        return _blank("error", "error", url, "Malformed URL (no host).")

    if any(host == b or host.endswith("." + b) for b in BLOCKED):
        return _blank(
            "needs_paste", "blocked", url,
            "%s blocks server-side fetches (datacenter IPs get a login wall or HTTP 999). "
            "We will not guess at a job description. Open the posting in your browser, copy the "
            "job description text and paste it - that path always works." % host)

    try:
        # follow_redirects=False: a redirect to a login/consent domain is not our JD.
        from . import netguard              # the address comes from a stranger: public pages only
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False, transport=netguard.transport()) as client:
            for parser in (_greenhouse, _lever, _smartrecruiters, _ashby, _workday, _workable, _breezy):
                name = parser.__name__.strip("_")
                try:
                    out = await parser(client, url)
                except Exception as e:
                    out = _blank("needs_paste", name, url,
                                 "%s parse failed (%s: %s). Paste the JD text."
                                 % (name, type(e).__name__, e))
                if out is not None:
                    return out
            return await _generic_html(client, url)
    except Exception as e:
        return _blank("error", "error", url,
                      "Fetch failed (%s: %s). Paste the JD text instead." % (type(e).__name__, e))


async def ingest(text: str = "", url: str = "") -> dict:
    """One door: prefer pasted text (always reliable), else fetch the URL."""
    if text and len(text.strip()) >= 40:
        return from_text(text, url=url)
    if url:
        return await from_url(url)
    return _blank("error", "error", "", "Provide either `text` (pasted JD) or `url`.")


if __name__ == "__main__":
    import sys as _sys
    raise SystemExit(_selftest() if "--logic" in _sys.argv else _selftest())
