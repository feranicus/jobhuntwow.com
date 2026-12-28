"""firsthand.py - A LETTER SPEAKS AS "I", FROM THE RIGHT HOME (28 Dec 2026). Pure, stdlib only.

Two letters that really went out that morning: Ping Identity read "Evgeny Vainshtein has handled this kind of work ... he moved 400 plus applications ... He would welcome talking"; Omilia, a job with US papers, got his Israeli WhatsApp number.
  * `i_say`   English text about him in the third person becomes the first person;
  * `at_home` a job outside Israel never shows Ashdod, his Israeli phone or "I returned to Israel"; no letter shows a passport line;
  * `wrong_home` the same question asked to a finished file: what it finds stops the papers."""
from __future__ import annotations

import re

_KEEP = {"was", "this", "his", "is", "us", "always", "perhaps", "thus", "as"}
_IRR = {"has": "have", "is": "am", "does": "do", "hasn't": "haven't", "doesn't": "don't", "isn't": "am not", "goes": "go", "was": "was", "wasn't": "wasn't"}
_ADV = r"(?:also|still|now|currently|personally|then|first|always|never|later|\w+ly)"


def _verb(w: str) -> str:
    k = w.lower().replace("\u2019", "'")
    if k in _IRR:
        return _IRR[k]
    if k in _KEEP or len(k) < 4 or not k.endswith("s") or k.endswith("ss"):
        return w
    if k.endswith("ies"):
        return w[:-3] + "y"
    if re.search(r"(ss|sh|ch|x|zz)es$", k):
        return w[:-2]
    return w[:-1]


def i_say(text: str, name: str = "") -> str:
    """"He leads" -> "I lead", "Eva Example has" -> "I have", "his" -> "my". Text without a third person is returned untouched."""
    t = str(text or "")
    full = " ".join(str(name or "").split())
    who = [re.escape(full)] if len(full.split()) > 1 else []
    subj = r"(?:%s)" % "|".join(who + [r"[Tt]he candidate", r"[Hh]e"])
    if not re.search(r"\b%s\b" % subj, t):
        return t
    if who:
        t = re.sub(r"\b%s['\u2019]s?(?=\s)" % who[0], "my", t)
    t = re.sub(r"\b%s\b((?:\s+%s)?)\s+([A-Za-z]+(?:n['\u2019]t)?)" % (subj, _ADV), lambda m: "I%s %s" % (m.group(1), _verb(m.group(2))), t)
    t = re.sub(r"\b%s\b" % subj, "I", t)
    for a, b in ((r"himself", "myself"), (r"him", "me"), (r"his", "my")):
        t = re.sub(r"\b%s\b" % a, b, t)
        t = re.sub(r"\b%s\b" % a.capitalize(), b.capitalize(), t)
    return re.sub(r"(^|[.!?]\s+)my\b", lambda m: m.group(1) + "My", t)


_PASS = re.compile(r",?\s*(?:\band\s+)?(?:\bI\s+)?(?:\balso\s+)?\b(?:hold|holds|have|has|carry|holding|with)\s+(?:an?\s+|my\s+|both\s+)?[^,.;]{0,45}?\bpassports?\b(?:\s*\([^)]*\))?", re.I)
TOWN = r"(?<!ORT )\b(?:Ashdod|Kiryat Ono|Kiriat Ono|Qiryat Ono)\b(?! Technological)"
IL_PHONE = r"(?:\+|00)972[\s\d()-]{7,16}\d"
_BACK = re.compile(r"\b(?:return(?:ed|ing)?|moved|relocated|zur\u00fcckgekehrt)\b[^.;]{0,40}\bIsrael\b|\b(?:based|live|living|located|reside|wohne|lebe)\b[^.;,]{0,25}\bIsrael\b", re.I)
WRONG = re.compile(r"%s|%s" % (TOWN, IL_PHONE))


def _sentences(t: str) -> list:
    return re.split(r"(?<=[.!?])\s+(?=[A-Z\u00c4\u00d6\u00dc])", t)


def _tidy(s: str) -> str:
    s = re.sub(r"\s+([,.;])", r"\1", re.sub(r"\s{2,}", " ", s)).strip(" ,;")
    s = re.sub(r"^(?:and|but|und)\s+", "", s, flags=re.I)
    if s and re.match(r"(?:work|am|can|have|live|speak|travel|align|bring|lead)\b", s):
        s = "I " + s
    return s[:1].upper() + s[1:]


def at_home(text: str, country: str, place: str = "", phone: str = "") -> str:
    """The text with the right home for a job in `country` ('IL' = Israel). `place` and `phone` are the ones of these papers."""
    t = str(text or "")
    if not re.search(r"passport|972|Israel|Ashdod|(?:K|Q)ir[iy]at Ono", t, re.I):
        return t
    out = []
    for s in _sentences(t):
        if re.search(r"passport", s, re.I):
            s = _tidy(_PASS.sub("", s))
            if re.search(r"passport", s, re.I) or len(s.split()) < 4:
                continue
        if country != "IL":
            s = re.sub(IL_PHONE, phone, s) if phone else s
            s = re.sub(TOWN + r"(?:,?\s+Israel)?", place, s) if place else s
            if WRONG.search(s) or _BACK.search(s):
                continue
        s = s.strip()
        out.append(s if not s or re.search(r"[.!?:]$", s) or not re.search(r"[.!?:]\s*$", t) else s + ".")
    return " ".join(x for x in out if x)


def everywhere(x, fn):
    """`fn` over every text inside lists and dicts; file names, links and keys are left alone."""
    if isinstance(x, str):
        return fn(x)
    if isinstance(x, dict):
        return {k: v if k in ("company", "dates", "url", "links", "email", "linkedin", "website", "education", "certifications", "languages") else everywhere(v, fn) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return type(x)(everywhere(v, fn) for v in x)
    return x


def wrong_home(text: str, country: str) -> str:
    """'' or the Israeli line that stands in papers for another country."""
    if country == "IL":
        return ""
    t = str(text or "")
    m = re.search(IL_PHONE, t) or re.search(TOWN, re.split(r"(?im)^\s*(?:education|ausbildung|bildung|certifications?|zertifi\w+)\b[^\n]{0,40}$", t)[0])      # the town of his school is no address
    return m.group(0) if m else ""


def third(text: str, name: str = "") -> bool:
    """Does an English letter talk about him as "he"?"""
    n = " ".join(str(name or "").split())
    return bool(re.search(r"\b[Hh]e (?:has|is|was|would|will|can|led|leads|built|builds|ran|runs|moved|wrote|delivered|also)\b" + (r"|\b%s (?:has|is|was|would|brings|led|built)\b" % re.escape(n) if len(n.split()) > 1 else ""), str(text or "")))
