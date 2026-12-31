"""coverguard.py - A LETTER SELLS HIM. CODE TAKES OUT WHAT SPEAKS AGAINST HIM (2026-12-26, his words: "you're sabotaging my options to get hired").

The wlt letter ended: "I do not hold UK right to work, so I would want to confirm with you how the engagement would be contracted and paid". Nobody had asked.
The prompt already forbade contract-type lines and wanted ONE closing sentence; the model wrote three, and nothing checked.
  * `clean`   a sentence that volunteers a missing permit, skill or paper is taken out, and a cut-off sentence is ended at the last whole one;
  * `b2b`     a job outside the EU gets HIS paragraph (candidate.md `b2b_cover_letter_note`), printed by code like the US one;
  * `defects` the same check on a letter that is already on a card, so an unsent one is written again.
A FORM that asks "do you have the right to work" still gets the true answer: this is about what a letter volunteers, not about hiding anything. PURE."""
from __future__ import annotations

import re

_HAVE_NOT = r"(?:do(?:es)?|did|am|is|have|has|can|could)\s*(?:not|n['\u2019]t)|(?:don|doesn|haven|hasn|isn|can)['\u2019]t|cannot|without|no longer|\black(?:s|ing)?\b|\bmissing\b|\bno\b|\bnor\b"
_PAPER = (r"right to work|work(?:ing)? (?:permit|authori[sz]ation|visa|rights?)|authori[sz](?:ed|ation) to work|(?:legally )?(?:entitled|eligible|permitted|allowed) to work|"
          r"\bvisas?\b|residence permit|citizenship|sponsorship|settled status")
_SKILL = r"experience|certificat\w*|certified|degree|qualification\w*|background|expertise|knowledge|fluen\w*|licen[cs]e\w*|clearance|PRINCE2|PMP"
NEG = re.compile(r"(?:%s)[^.;!?]{0,70}?(?:%s)" % (_HAVE_NOT, _PAPER)
                 + r"|\b(?:I|we)\b[^.;!?]{0,20}(?:%s)[^.;!?]{0,60}?(?:%s)" % (_HAVE_NOT, _SKILL)
                 + r"|\b(?:need|require|would need|would require)s?\b[^.;!?]{0,30}(?:sponsorship|visa|work permit)"
                 + r"|\bhow the engagement would be contracted\b|\bunfortunately\b|\balthough I (?:have|do|am) not?\b|\bwhile I (?:have|do|am) not?\b"
                 + r"|\b(?:keine?n?|nicht|ohne)\b[^.;!?]{0,50}(?:arbeitserlaubnis|arbeitsgenehmigung|aufenthaltstitel|visum|erfahrung|zertifi\w+)|\bleider\b", re.I)
# a "no" that is good news stays: "no visa is needed", "without needing sponsorship", "not only ... experience"
GOOD = re.compile(r"\bneed(?:s)? no (?:visa|sponsorship|work permit)|\bno (?:visa|sponsorship|work permit)[^.;!?]{0,30}(?:needed|required|necessary)|\b(?:not?|n['\u2019]t|without)\s+(?:need|require)\w*[^.;!?]{0,30}(?:visa|sponsorship|permit)|\bnot only\b|"
                  r"\bno (?:downtime|data loss|interruption)", re.I)
CLEAN_V = 2              # 28 Dec 2026: also "I" instead of "he", the right home, no passport line (firsthand.py)
END = {"en": "I would welcome a conversation about this role.", "de": "Ich freue mich auf ein Gespr\u00e4ch \u00fcber diese Position."}


def speaks_against(s: str) -> bool:
    return bool(NEG.search(str(s or ""))) and not GOOD.search(str(s or ""))


def positive(text: str) -> str:
    """The text without the sentences, or the halves of a sentence, that volunteer what he does not have."""
    out = []
    for s in re.split(r"(?<=[.!?])\s+", " ".join(str(text or "").split())):
        if speaks_against(s):
            keep = [p.strip() for p in s.split(";") if p.strip() and not speaks_against(p)]
            s = "; ".join(keep)
            if len(s.split()) < 4:
                continue
            s = s[:1].upper() + s[1:]
            s = s if re.search(r"[.!?]$", s) else s.rstrip(" ,") + "."
        out.append(s)
    return " ".join(out).strip()


def whole(text: str, cap: int = 0) -> str:
    """Ends at a sentence. A text cut at `cap` characters stopped at "four LLMs with" on a letter to an employer."""
    t = " ".join(str(text or "").split())
    cut = bool(cap) and len(t) > cap
    t = t[:cap] if cut else t
    if not t or (not cut and re.search(r"[.!?\u2026:)\"\u201d']$", t)):
        return t
    if not cut and len(t) < 200:
        return t + "."
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s|$)", t)]
    return t[:ends[-1]] if ends and ends[-1] > 40 else re.sub(r"[\s,;:]+\S*$", "", t) + "."


def clean(cover: dict, lang: str = "en", first_is_his: bool = True) -> tuple:
    """-> (cover, [what was taken out]). Reason 1 and the region paragraph are his own words and are not touched."""
    c, gone = dict(cover or {}), []

    def fix(v):
        new = whole(positive(v))
        if new != " ".join(str(v or "").split()):
            gone.append(" ".join(str(v).split())[:220])
        return new
    for k in ("opening", "close"):
        if c.get(k):
            c[k] = fix(c[k])
    if (cover or {}).get("close") and not c.get("close"):
        c["close"] = END.get(str(lang or "en")[:2], END["en"])
    rs = [dict(r) if isinstance(r, dict) else r for r in c.get("reasons") or []]
    for i, r in enumerate(rs):
        if isinstance(r, dict) and r.get("why") and not (i == 0 and first_is_his):
            r["why"] = fix(r["why"]) or whole(r["why"])          # a reason is never emptied
    if rs:
        c["reasons"] = rs
    if c.get("paragraphs"):
        c["paragraphs"] = [p for p in (fix(p) for p in c["paragraphs"]) if p]
    return c, gone


def defects(paragraphs: list, his: list = ()) -> list:
    """PURE. What is wrong with a letter that is already written. `his`: his own paragraphs, which are never judged."""
    own = [" ".join(str(h).split())[:40].lower() for h in his if str(h or "").strip()]
    out = []
    try:
        from . import firsthand as _fh
    except ImportError:                              # started as a single file
        import firsthand as _fh
    if any(_fh.third(p) for p in paragraphs or []):
        out.append("the letter speaks about him as he")
    for p in paragraphs or []:
        t = " ".join(str(p or "").split())
        body = re.sub(r"^\d\.\s*", "", t)
        if not t or any(body.lower().startswith(h) for h in own if h):
            continue
        if any(speaks_against(s) for s in re.split(r"(?<=[.!?])\s+", t)):
            out.append("the letter volunteers what he does not have")
        if re.match(r"^\d\.\s", t) and len(t) > 200 and not re.search(r"[.!?)\"\u201d']$", t):
            out.append("a reason stops in the middle of a sentence")
    return sorted(set(out))


UK_RX = re.compile(r"\b(united kingdom|great britain|england|scotland|northern ireland|london|manchester|birmingham|leeds|bristol|edinburgh|glasgow|cardiff|belfast|liverpool|sheffield|reading, berk\w*|cambridge, uk|oxford, uk)\b|"
                   r"(?-i:(?<![A-Za-z])(UK|U\.K\.|GBR|GB)(?![A-Za-z]))", re.I)
UK_TEXT_RX = re.compile(r"\b(?:remote|based|work(?:ing)?|located|live|reside)\b[^.\n]{0,25}\b(?:united kingdom|(?-i:UK))\b|(?-i:\bUK)[- ](?:based|remote|only|wide)\b|right to work in the (?:united kingdom|(?-i:UK))\b|\u00a3\s?\d{2}[\d,.]*k?\b", re.I)
FAR_RX = re.compile(r"\b(switzerland|schweiz|suisse|z(?:\u00fc|u|ue)rich|geneva|gen(?:\u00e8|e)ve|basel|bern|united arab emirates|dubai|abu dhabi|saudi arabia|riyadh|qatar|doha|kuwait|bahrain|singapore|india|bangalore|bengaluru|"
                    r"australia|sydney|melbourne|new zealand|japan|tokyo|hong kong|china|shanghai|beijing|korea|seoul|taiwan|fiji|vanuatu|south africa|johannesburg|cape town|turkey|t\u00fcrkiye|istanbul|serbia|belgrade)\b", re.I)


def b2b(location: str = "", text: str = "", title: str = "") -> str:
    """'UK' / 'non-EU' / '' - a job where he works through his own company. US, Canada and Israel have their own paragraphs or papers."""
    try:
        from . import usjob as _us
    except ImportError:                              # started as a single file
        import usjob as _us
    if _us.north_america(location, text, title) or _us.is_il(location, text):
        return ""
    loc = _us.with_title(location, title)
    if UK_RX.search(loc):
        return "UK"
    if FAR_RX.search(loc):
        return "non-EU"
    return "UK" if _us.place_unknown(location) and UK_TEXT_RX.search(str(text or "")[:6000]) and not _us.elsewhere(text, title) else ""


def _selftest() -> int:
    bad = []

    def ck(c, m, d=""):
        print(("  ok   " if c else "  FAIL ") + m + (("  - %s" % (d,)) if not c else ""))
        if not c:
            bad.append(m)
    WLT = ("I am available for a conversation at your convenience and can start as a permanent employee or on contract. I am based in the Frankfurt area in Germany and work remotely from home; "
           "I do not hold UK right to work, so I would want to confirm with you how the engagement would be contracted and paid, and I am happy to align my working hours. I would welcome the chance to talk.")
    c, gone = clean({"close": WLT, "opening": "I ran 400 migrations.", "reasons": [{"headline": "His", "why": "I do not have a certificate, I have a hammer."},
                                                                                  {"headline": "Built", "why": "x " * 280 + "in production. It has four LLMs with"}]})
    ck("right to work" not in c["close"] and "contracted" not in c["close"] and "remotely from home." in c["close"] and c["close"].endswith("the chance to talk."), "the sentence of the wlt letter is gone, the good halves stay", c["close"])
    ck(c["reasons"][0]["why"].startswith("I do not have") and c["reasons"][1]["why"].endswith("in production.") and len(gone) == 2, "his own reason 1 is his; a cut sentence ends at the last whole one", c["reasons"][1]["why"][-40:])
    for s in ("I don't have a UK work permit.", "I would need visa sponsorship.", "Although I have no PRINCE2, I learn fast.", "I lack experience in legal services.", "Ich habe keine Arbeitserlaubnis f\u00fcr die Schweiz.",
              "I am not authorised to work in the UK.", "Unfortunately I cannot relocate."):
        ck(speaks_against(s), "out: " + s)
    for s in ("No visa is needed on your side.", "I moved 400 applications without downtime.", "I have experience in Azure and AWS.", "I need no sponsorship to do so.", "I never leave my team behind.", "Not only a manager: I have a degree and still write code.",
              "I moved two data centres with no data loss.", "I hold an EU passport."):
        ck(not speaks_against(s), "stays: " + s)
    ck(clean({"close": "I do not hold a visa."})[0]["close"] == END["en"], "a letter never loses its closing sentence")
    ck(whole("Short proof") == "Short proof." and whole("A. " + "word " * 200, 300).endswith("."), "every text ends with a sentence")
    ck(defects(["1. Built. " + "x" * 220 + " with", "Dear Acme,"]) and defects([WLT]) and not defects(["I do not hold a US visa and more"], his=["I do not hold a US visa"]) and not defects(["Dear Acme,", "Kind regards,"]), "a written letter is judged the same way, his own paragraph never")
    for loc, txt, want in (("Remote Work From Home (GBR)", "", "UK"), ("London", "", "UK"), ("Remote", "Location: Remote from United Kingdom. Salary: \u00a355,000", "UK"), ("Z\u00fcrich", "", "non-EU"), ("Berlin, Germany", "our UK office", ""),
                           ("New York, NY", "", ""), ("Remote", "We are a team in Paris.", ""), ("London, Ontario, Canada", "", "")):
        ck(b2b(loc, txt) == want, "%s -> %s" % (loc, want or "no paragraph"), b2b(loc, txt))
    print("coverguard selftest: %d check(s) failed" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(_selftest())
