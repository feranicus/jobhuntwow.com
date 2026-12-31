"""truth.py - WHAT THE PAPERS CLAIM STANDS IN HIS OWN FACTS, AND THEY ARE CLEAN TEXT (28 Dec 2026). Pure, stdlib only.

His DMD resume that day: "Led **post-M&A IT transformation**", stars everywhere, and next to them claims he never made: "99.9% uptime", "98% on-time delivery", "within 48 hours", "zero critical-path delays". The prompt had forbidden both. A prompt asks; this file decides.
  * `plain`     markdown out, the long dash becomes a comma;
  * `invented`  the measures of a text that his facts do not contain: numbers with their unit, percentages with what they are a percentage of, counted things ("three bottlenecks"), and absolutes ("zero delays", "on time");
  * `honest`    the text without the clauses that carry one. '' when nothing true is left: the caller puts his own sentence there."""
from __future__ import annotations

import re

_MD = ((re.compile(r"\*\*(.+?)\*\*", re.S), r"\1"), (re.compile(r"__(.+?)__", re.S), r"\1"), (re.compile(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])"), r"\1"), (re.compile(r"`+([^`\n]*)`+"), r"\1"),
       (re.compile(r"(?m)^\s{0,3}#{1,6}\s+"), ""), (re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)"), r"\1"), (re.compile(r"\*\*+|__+(?=\w)|(?<=\w)__+"), ""))


def plain(text: str) -> str:
    t = str(text or "")
    for rx, to in _MD:
        t = rx.sub(to, t)
    return re.sub(r"\s*\u2014\s*", ", ", re.sub(r"(?<=\d)\s*\u2014\s*", " \u2013 ", t))


def marks(text: str) -> str:
    """'' or the markdown that still stands in a finished document."""
    m = re.search(r"\*\*|__\w|`|(?m:^\s*#{1,6}\s)|\]\(https?:", str(text or ""))
    return m.group(0).strip() if m else ""


_WORDNUM = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "zwei": 2, "drei": 3, "vier": 4, "f\u00fcnf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "zw\u00f6lf": 12}
_NUM = re.compile(r"(?<![\w/.,-])(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)(?P<suf>\s?(?:%|percent\b|prozent\b)|[kKmM](?![A-Za-z])\+?|\+)?(?![\w/]|[.,]\d)")
_WORD = re.compile(r"[A-Za-z\u00c0-\u024f][A-Za-z\u00c0-\u024f&'-]*")
# results nobody counted: they need the same words in his facts
ABSOLUTE = re.compile(r"\b(?:(?:with|achieving|ensuring|at)\s+)?(?:zero|no)\s+(?:(?:critical|major|unplanned|critical-path|production|data)[\s-]+){0,2}(?:delays?|downtime|outages?|incidents?|data loss|defects?|disruptions?|escalations?|overruns?)\b|\bon[- ]time(?:\s+and\s+(?:on|within|under)[- ]budget)?\b|\bahead of schedule\b|\bunder budget\b|\bon budget\b|"
                      r"\bwithout (?:any )?(?:delays?|downtime|outages?|disruptions?)\b|\bzero[- ]downtime\b|\b(?:ohne|keine) (?:Verz\u00f6gerung\w*|Ausf\u00e4lle?|Ausfallzeit\w*)\b|\btermingerecht\b|\bfristgerecht\b|\bim Budget\b|\bimmer p\u00fcnktlich\b", re.I)


def _val(s: str) -> str:
    s = s.strip()
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", s):
        s = re.sub(r"[.,]", "", s)
    s = s.replace(",", ".")
    return s.rstrip("0").rstrip(".") if "." in s else s


def _stem(w: str) -> str:
    w = w.lower().replace("centre", "center").replace("programme", "program")
    return re.sub(r"(ies|es|s|en|n)$", "", w)[:7] if len(w) > 3 else w


def _claims(text: str) -> list:
    """[(value, kind, following stems, word before, start, end)] of every number in a text."""
    t, out = str(text or ""), []
    for m in _NUM.finditer(t):
        suf = (m.group("suf") or "").strip().lower()
        kind = "%" if suf in ("%", "percent", "prozent") else "k" if suf[:1] == "k" else "m" if suf[:1] == "m" else ""
        after = [_stem(w) for w in _WORD.findall(t[m.end():m.end() + 70])][:4]
        before = _WORD.findall(t[max(0, m.start() - 25):m.start()])
        out.append((_val(m.group(1)), kind, after, before[-1] if before and re.search(r"[A-Za-z]\s$", t[max(0, m.start() - 2):m.start()]) else "", m.start(), m.end()))
    for m in re.finditer(r"\b(%s)\b" % "|".join(_WORDNUM), t, re.I):
        after = [_stem(w) for w in _WORD.findall(t[m.end():m.end() + 60])][:4]
        out.append((str(_WORDNUM[m.group(1).lower()]), "w", after, "", m.start(), m.end()))
    return out


def index(facts: str) -> dict:
    """His facts, prepared once: value -> the claims that carry it."""
    f = {}
    for v, k, after, before, _s, _e in _claims(plain(facts)):
        f.setdefault(v, []).append((k, set(after), after[:2], before.lower()))
    return {"n": f, "text": " ".join(plain(facts).lower().split())}


_LABEL = set("number no nr nummer reason phase level tier stage version part step top layer generation wave sprint category grade class stufe welle teil".split())


def _known(c, ix: dict, posting: dict) -> bool:
    v, k, after, before, _s, _e = c
    have = ix["n"].get(v, [])
    if k == "" and v.isdigit() and int(v) < 100 and before and (not after or before.lower() in _LABEL):
        return True                                        # "Phase 2", "Tier 1", "Level 3": a name, not a measure
    if k == "w" and int(v) <= 3:
        return True                                        # "two defence accounts": he names both, nobody wrote the word two
    if k == "%":
        for hk, _all, first, _b in have:
            if hk == "%" and (not first or not after or first[0] != "of" or after[:2] == first[:2]):
                return True
        return False
    if before[:1].isupper() and any(b == before.lower() for _k, _a, _f, b in have + posting["n"].get(v, [])):
        return True                                        # "ISO 27001", "Microsoft 365": a name, in his facts or in the posting
    if k == "w" or (v.isdigit() and int(v) < 100 and k == ""):
        return any(set(after) & a for _k, a, _f, _b in have)            # a small number needs its thing beside it: "26 programmes"
    return bool(have)


def invented(text: str, ix: dict, posting: dict | None = None) -> list:
    """[(start, end, words)] of what his facts do not say."""
    t, posting = str(text or ""), posting or {"n": {}, "text": ""}
    out = [(c[4], c[5], t[c[4]:c[5] + 25].strip()) for c in _claims(t) if not _known(c, ix, posting)]
    for m in ABSOLUTE.finditer(t):
        core = re.sub(r"^(?:with|achieving|ensuring|at)\s+", "", m.group(0).lower())
        if core not in ix["text"]:
            out.append((m.start(), m.end(), m.group(0)))
    return sorted(out)


# where a sentence can lose a piece and stay a sentence
_CUT = re.compile(r"\s*[;:]\s+|\s+[\u2013]\s+|,\s+|\s+(?=(?:while|ensuring|achieving|delivering|resulting|reducing|improving|enabling|identifying|escalating|despite|within|with|by|wobei|indem|trotz|innerhalb|mit)\b)", re.I)
_HANGS = re.compile(r"^(?:and\s+)?(?:with\b|by\b|despite|enabling|resulting|thereby|which|so that|trotz|wodurch|early\b)", re.I)


def _sentence(s: str, ix: dict, posting: dict) -> str:
    bad = invented(s, ix, posting)
    if not bad:
        return s
    parts, a = [], 0
    for m in _CUT.finditer(s):
        parts.append((a, m.start(), s[a:m.start()], s[m.start():m.end()]))
        a = m.end()
    parts.append((a, len(s), s[a:], ""))
    keep, dropped = [], False
    for i, (x, y, piece, sep) in enumerate(parts):
        hit = any(b[0] < y and b[1] > x for b in bad)
        if hit and (i == 0 or (i == 1 and re.match(r"(?:at|for|as|after|in|during|on|with|bei|f\u00fcr|als|nach|im)\b", parts[0][2].strip(), re.I))):
            return ""                                      # the main clause itself is the invention
        if hit or re.fullmatch(r"(?:and|und)?", piece.strip(), re.I) and i + 1 < len(parts) and any(b[0] < parts[i + 1][1] and b[1] > parts[i + 1][0] for b in bad) or (dropped and _HANGS.search(piece.strip())):
            dropped = True
            continue
        dropped = False
        keep.append((piece, sep))
    out = ""
    for i, (piece, sep) in enumerate(keep):
        out += piece + (sep if i < len(keep) - 1 else "")
    out = re.sub(r"\s+", " ", out).strip(" ,;:\u2013")
    out = re.sub(r"\s+(?:and|with|by|while|und|mit)$", "", out)
    out = re.sub(r",\s+(?:completed|delivered|finished|achieved|done)$", "", out)
    if len(out.split()) < 5 or invented(out, ix, posting):
        return ""
    return out if re.search(r"[.!?]$", out) or not re.search(r"[.!?]\s*$", s) else out + "."


def honest(text: str, ix: dict, posting: dict | None = None) -> str:
    """The text without what his facts do not say. '' when no true sentence is left."""
    t = " ".join(plain(text).split())
    posting = posting or {"n": {}, "text": ""}
    if not invented(t, ix, posting):
        return t
    return " ".join(x for x in (_sentence(s, ix, posting) for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\u00c4\u00d6\u00dc])", t)) if x).strip()


# ------------------------------------------------------------------------------------------ his own sentences, for a place where nothing true was left
def own_letter(baseline: str) -> dict:
    """PURE. The letter his baseline file opens with: {opening, reasons: [{headline, why}]}. Reason 1, his fixed statement, is not among them."""
    t = str(baseline or "")
    m = re.search(r"(?ms)^Dear [^\n]*\n(?P<open>.*?)^Top five reasons[^\n]*\n(?P<rs>.*?)^(?:Roles I fit|Kind regards|Best regards)", t)
    if not m:
        return {"opening": "", "reasons": []}
    out = []
    for x in re.split(r"(?m)^\s*[1-9]\.\s*", m.group("rs"))[1:]:
        h = re.match(r"(.+?[.!?])\s+(.+)", " ".join(x.split()))
        if h:
            out.append({"headline": h.group(1), "why": h.group(2)})
    return {"opening": " ".join(m.group("open").split()), "reasons": out[1:]}


def own_german(profile: str) -> list:
    """PURE. His own reasons in German (candidate.md `letter_reasons_de`). Without them a German letter that lost an invented reason had four, and was never sent (Gus, valantic, 30 Dec 2026)."""
    from .doclang import section_values
    v = section_values(profile, "cover_letter").get("letter_reasons_de") or ""
    return [{"headline": h.strip(), "why": w.strip()} for h, s, w in (x.partition(" | ") for x in v.split(" || ")) if h.strip() and w.strip()]


def own_summary(baseline: str) -> str:
    m = re.search(r"(?ms)^\s*(?:EXECUTIVE SUMMARY|PROFESSIONAL SUMMARY)\s*\n(.+?)^\s*(?:CORE COMPETENCIES|WORK EXPERIENCE|KEY ACHIEVEMENTS|CORE SKILLS)\s*$", str(baseline or ""))
    s = " ".join(m.group(1).split()) if m else ""
    return " ".join(x for x in re.split(r"(?<=[.!?])\s+", s) if not re.search(r"passport", x, re.I))


def resume(st: dict, ix: dict, posting: dict, roles: list, summary: str = "", lang: str = "en") -> list:
    """The resume struct put right in place. -> what was taken out, for the run log. An emptied bullet is replaced by his own."""
    gone = []

    def fix(x):
        h = honest(x, ix, posting)
        if h != " ".join(plain(x).split()):
            gone.append("; ".join(w for _a, _b, w in invented(plain(x), ix, posting))[:160])
        return h
    en = lang.startswith("en")
    own = {str(r.get("company")): list(r.get("bullets") or []) for r in roles or []}
    st["headline"], st["skills"] = plain(st.get("headline")), [plain(x) for x in st.get("skills") or []]
    s = fix(st.get("summary") or "")
    st["summary"] = s if len(s) >= 200 or not (en and summary) else summary
    for e in st.get("experience") or []:
        if isinstance(e, dict):
            b = [x for x in (fix(x) for x in e.get("bullets") or []) if x]
            e["bullets"] = b or own.get(str(e.get("company")), [])
    hi = [x for x in (fix(x) for x in st.get("highlights") or []) if x]
    for x in [b for r in roles or [] for b in r.get("bullets") or []] if en else []:
        if len(hi) >= 3 or not st.get("highlights"):
            break
        if not any(len(set(x.lower().split()) & set(h.lower().split())) > 0.5 * len(set(x.lower().split())) for h in hi):
            hi.append(x)
    st["highlights"] = hi
    return [x for x in gone if x]


def letter(cover: dict, ix: dict, posting: dict, own: dict, lang: str = "en", first_is_his: bool = True, role: str = "", company: str = "") -> list:
    """The letter put right in place. A reason without a true sentence is replaced by one of his own letter."""
    gone, en = [], lang.startswith("en")

    both = {"n": {v: ix["n"].get(v, []) + posting["n"].get(v, []) for v in set(ix["n"]) | set(posting["n"])}, "text": ix["text"]}

    def fix(x, ix=ix):
        h = honest(x, ix, posting)
        if h != " ".join(plain(x).split()):
            gone.append("; ".join(w for _a, _b, w in invented(plain(x), ix, posting))[:160])
        return " ".join(s for s in re.split(r"(?<=[.!?])\s+", h) if not re.search(r"\bwhats ?app\b|\broaming\b", s, re.I))      # that line stands under his name now
    o = fix(cover.get("opening") or "", both)              # it speaks about THEIR task: "Moving 40 plants" stands in the posting
    cover["opening"] = o or (own.get("opening") if en and own.get("opening") else ("I am applying for the position of %s at %s." if en else "ich bewerbe mich als %s bei %s.") % (role or "the role", company or "your company"))
    rs, spare = [], list(own.get("reasons" if en else "reasons_de") or [])
    for i, r in enumerate(cover.get("reasons") or []):
        if not isinstance(r, dict):
            continue
        if i == 0 and first_is_his:
            rs.append(r)
            continue
        h, w = fix(r.get("headline") or ""), fix(r.get("why") or "")
        if h and len(w.split()) >= 6:
            rs.append(dict(r, headline=h, why=w))
        elif spare:
            rs.append(spare.pop(0))
        elif w or h:
            rs.append(dict(r, headline=h, why=w))
    if rs:
        cover["reasons"] = rs
    if cover.get("paragraphs"):
        cover["paragraphs"] = [x for x in (fix(x) for x in cover["paragraphs"]) if x]
    cover["close"] = fix(cover.get("close") or "")
    return [x for x in gone if x]


# ------------------------------------------------------------------------------------------ how to reach him, on both papers
_T = {"en": {"wa": "Best way to reach me: WhatsApp %s, as I travel constantly and my phone is often roaming.", "portfolio": "Full project portfolio", "references": "Reference letters", "certificates": "Certificates", "contract": ", or the equivalent contract rate."},
      "de": {"wa": "Am besten erreichen Sie mich per WhatsApp: %s. Ich bin st\u00e4ndig unterwegs und mein Telefon ist oft im Roaming.", "portfolio": "Alle Projekte", "references": "Referenzschreiben", "certificates": "Zertifikate", "contract": " oder der entsprechende Vertragssatz."}}


def _links(v: str) -> list:
    out = []
    for x in str(v or "").split(" | "):
        name, _, url = x.partition("=")
        if name.strip() and re.match(r"https://[^\s\"<>]+$", url.strip()):
            out.append((name.strip(), url.strip()))
    return out


def reach(pres: dict, country: str, lang: str = "en", contract: bool = False) -> dict:
    """PURE. candidate.md `## letter_header` -> {whatsapp, line, links: [(label, [(text, url)])], salary}. {} for somebody who has no such section."""
    p, t = pres or {}, _T["de" if lang.startswith("de") else "en"]
    if not p:
        return {}
    k = {"US": "us", "CA": "us", "IL": "il"}.get(country, "eu")
    wa = p.get("whatsapp_" + k) or p.get("whatsapp_eu") or ""
    sal = p.get("min_salary_%s_%s" % (k, "de" if lang.startswith("de") else "en")) or p.get("min_salary_%s_en" % k) or ""
    if sal and contract:
        sal = sal.rstrip(". ") + t["contract"]
    line = "WhatsApp: %s" if p.get("plain") else t["wa"]                              # "I travel constantly" is true for him, not for a member
    return {"whatsapp": wa, "line": line % wa if wa else "", "salary": sal, "links": [(t[x], _links(p.get(x))) for x in ("portfolio", "references", "certificates") if _links(p.get(x))]}


def missing(text: str, r: dict, letter: bool = True) -> list:
    """What a finished paper has to carry and does not."""
    if not r:
        return []
    t = " ".join(str(text or "").split())
    out = ["his WhatsApp line"] if r.get("line") and r["line"] not in t else []
    if letter:
        out += ["the links '%s'" % lb for lb, xs in r.get("links") or [] if not all(n in t for n, _u in xs)]
        out += ["his minimum salary"] if r.get("salary") and r["salary"] not in t else []
    return out


def employer(name: str, text: str) -> str:
    """'dmd-systems-recovery-llc' from a job board's address -> 'DMD Systems Recovery, LLC' as the posting writes it."""
    n = str(name or "").strip()
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)+", n):
        return n
    w = n.split("-")
    for k in range(len(w), 0, -1):
        if k == 1 and len(w[0]) < 5:
            break
        m = next((m for m in re.finditer(r"(?<!\w)" + r"[\s,.&-]{1,3}".join(re.escape(x) for x in w[:k]) + r"(?!\w)", str(text or ""), re.I) if re.search(r"[A-Z]", m.group(0)) and "-".join(re.split(r"[\s,.&-]+", m.group(0))) != n), None)
        if m and (k == len(w) or k >= 2):
            return " ".join(m.group(0).split())
    return " ".join(x.upper() if x in ("llc", "ag", "se", "kg", "ltd", "inc", "bv", "sa") and x not in ("ltd", "inc") or len(x) <= 3 and x not in ("ltd", "inc", "the", "and", "für", "of") else {"gmbh": "GmbH"}.get(x, x.capitalize()) for x in w)
