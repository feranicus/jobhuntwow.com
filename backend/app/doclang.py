"""THE DOCUMENT'S LANGUAGE AND ITS FIXED WORDING (2026-12-19). Pure, stdlib only.

His order: "if the position ... is published in German completely the resume and cover letter of course
need to be tailored also in German", every document says "Application for <position> at <company>",
and every cover letter is the TOP 5 with HIS OWN reason #1, word for word.

  detect(text)          -> "de" | "en". Deterministic: counts German vs English FUNCTION words. A posting
                           is German only when German clearly dominates ("published in German completely");
                           an English posting from a German company stays English.
  LABELS[lang]          -> every fixed string the renderer prints (headings, the application line, the
                           top-5 intro, salutation, closing, the date). One home - documents.py reads it.
  signature(text, lang) -> the candidate's own "what sets me apart" reason from `## cover_letter`
                           (`signature_reason`, `signature_reason_de`), comments and quotes stripped.
  split_reason(text)    -> (headline, rest): the first sentence is the bold lead, as in his letters.
"""
from __future__ import annotations

import datetime as _dt
import re

_DE = ("und", "der", "die", "das", "mit", "für", "wir", "sie", "ist", "eine", "einen", "bei", "ihre", "ihr",
       "auf", "zu", "von", "den", "dem", "des", "im", "sowie", "oder", "unser", "unsere", "unseren", "werden",
       "kenntnisse", "erfahrung", "aufgaben", "dich", "du", "deine", "bewerbung", "wünschenswert", "nicht", "auch")
_EN = ("the", "and", "with", "for", "we", "you", "our", "is", "are", "a", "an", "to", "of", "in", "on", "your",
       "will", "be", "as", "this", "that", "experience", "skills", "role", "team", "or", "about", "us")
_WORD = re.compile(r"[a-zäöüß]+", re.I)


def detect(text: str) -> str:
    """'de' when the posting is written in German, else 'en'. Never raises."""
    words = _WORD.findall(str(text or "").lower()[:20000])
    de = sum(1 for w in words if w in _DE)
    en = sum(1 for w in words if w in _EN)
    return "de" if de >= 12 and de >= 1.5 * en else "en"


_MONTHS_DE = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
              "November", "Dezember")

LABELS = {
    "en": {"summary": "PROFESSIONAL SUMMARY", "achievements": "KEY ACHIEVEMENTS", "skills": "CORE SKILLS",
           "experience": "PROFESSIONAL EXPERIENCE", "earlier": "EARLIER EXPERIENCE", "projects": "SELECTED PROJECTS",
           "education": "EDUCATION", "certifications": "CERTIFICATIONS", "languages": "LANGUAGES",
           "application": "Application for {role} at {company}", "application_role": "Application for {role}",
           "top5_intro": "Top five reasons I am the best candidate for this role:",
           "dear": "Dear", "salutation": "Dear Hiring Team", "closing": "Kind regards,",
           "language_name": "English"},
    "de": {"summary": "BERUFLICHES PROFIL", "achievements": "WICHTIGSTE ERFOLGE", "skills": "KERNKOMPETENZEN",
           "experience": "BERUFSERFAHRUNG", "earlier": "FRÜHERE STATIONEN", "projects": "AUSGEWÄHLTE PROJEKTE",
           "education": "AUSBILDUNG", "certifications": "ZERTIFIZIERUNGEN", "languages": "SPRACHEN",
           "application": "Bewerbung als {role} bei {company}", "application_role": "Bewerbung als {role}",
           "top5_intro": "Fünf Gründe, warum ich die beste Wahl für diese Position bin:",
           "dear": "Sehr geehrte", "salutation": "Sehr geehrte Damen und Herren", "closing": "Mit freundlichen Grüßen",
           "language_name": "German"},
}


def labels(lang: str) -> dict:
    return LABELS.get(lang if lang in LABELS else "en")


def application_line(role: str, company: str, lang: str = "en") -> str:
    """'Application for Director of Engineering at Mudflap' - or '' when the role is not known."""
    role, company = str(role or "").strip(), str(company or "").strip()
    if not role:
        return ""
    lb = labels(lang)
    return (lb["application"] if company else lb["application_role"]).format(role=role, company=company)


def date_line(lang: str = "en", today=None) -> str:
    d = today or _dt.date.today()
    if lang == "de":
        return "%d. %s %d" % (d.day, _MONTHS_DE[d.month - 1], d.year)
    return d.strftime("%d %B %Y").lstrip("0")


def salutation(raw: str, lang: str = "en") -> str:
    """The model's salutation, or the language's own generic one. 'Hiring Team' is generic."""
    lb, s = labels(lang), str(raw or "").strip().rstrip(",").strip()
    generic = (not s) or s.lower() in ("hiring team", "dear hiring team", "hiring manager", "dear hiring manager",
                                       "sehr geehrte damen und herren", "damen und herren")
    if generic:
        return lb["salutation"] + ","
    if lang == "de" and not s.lower().startswith("sehr geehrte"):      # "Hallo Team Acme" (31 Dec 2026): not his form, and the check then refused the whole letter
        return lb["salutation"] + ","
    if lang == "en" and not s.lower().startswith("dear"):
        s = "Dear " + s
    return s + ","


def _clean(v: str) -> str:
    v = re.sub(r"\s+#.*$", "", str(v or "")).strip()
    return v.strip().strip('"').strip("'").strip()


def section_values(text: str, section: str) -> dict:
    """Top-level `- key: value` lines of one `## section` of candidate.md."""
    out, inside = {}, False
    for raw in str(text or "").splitlines():
        if raw.startswith("## "):
            inside = raw[3:].strip().lower() == section
            continue
        if inside:
            m = re.match(r"^-\s*([a-z_]+)\s*:\s*(.+?)\s*$", raw, re.I)
            if m and _clean(m.group(2)):
                out.setdefault(m.group(1).lower(), _clean(m.group(2)))
    return out


def signature(text: str, lang: str = "en") -> str:
    """His own reason #1 in the document's language ('' = none in that language)."""
    cl = section_values(text, "cover_letter")
    if lang != "en" and cl.get("signature_reason_" + lang):
        return cl["signature_reason_" + lang]
    return cl.get("signature_reason", "") if lang == "en" else ""


def signature_any(text: str) -> str:
    return section_values(text, "cover_letter").get("signature_reason", "")


def split_reason(text: str) -> tuple:
    """('What sets me apart from every other applicant.', 'I am a Getting Things Done bulldozer. ...')"""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    m = re.match(r"^(.{8,160}?[.!?:])\s+(.+)$", t)
    return (m.group(1), m.group(2)) if m else (t, "")


def _selftest() -> int:
    fails = []

    def ck(c, m, d=""):
        print(("  ok   " if c else "  FAIL ") + m + (" - %s" % d if d else ""))
        if not c:
            fails.append(m)

    de = ("Für unser Team in Frankfurt suchen wir einen Technischen Projektleiter (m/w/d). Deine Aufgaben: Du "
          "verantwortest die Migration unserer Datenbanken und bist Ansprechpartner für die Fachbereiche. Wir bieten "
          "dir ein spannendes Umfeld mit flachen Hierarchien und einen unbefristeten Vertrag. Kenntnisse in "
          "PostgreSQL und Oracle sind wünschenswert, sowie Erfahrung mit der Steuerung von Dienstleistern.")
    en = ("We are looking for a Director of Engineering to lead our platform team. You will own the SDLC and "
          "work with the product team. Experience with AWS and Kubernetes is a plus. Our office is in Frankfurt "
          "and we offer a competitive package for this role.")
    mixed = en + " Standort: Frankfurt am Main. Wir freuen uns auf Ihre Bewerbung."
    ck(detect(de) == "de", "a German posting is German")
    ck(detect(en) == "en", "an English posting is English")
    ck(detect(mixed) == "en", "an English posting with one German line stays English")
    ck(detect("") == "en" and detect(None) == "en", "nothing -> English, never raises")
    ck(application_line("Director of Engineering", "Mudflap") == "Application for Director of Engineering at Mudflap",
       "application line (en)")
    ck(application_line("Projektleiter", "Siemens", "de") == "Bewerbung als Projektleiter bei Siemens", "application line (de)")
    ck(application_line("PM", "") == "Application for PM" and application_line("", "X") == "", "no company / no role")
    ck(date_line("de", _dt.date(2026, 12, 19)) == "19. Dezember 2026", "German date")
    ck(date_line("en", _dt.date(2026, 12, 9)) == "9 December 2026", "English date")
    ck(salutation("Hiring Team", "de") == "Sehr geehrte Damen und Herren,", "generic salutation in German")
    ck(salutation("Omkar") == "Dear Omkar,", "named salutation")
    md = ("## identity\n- full_name: X\n\n## cover_letter\n- signature_reason: \"What sets me apart. I build.\"  # his words\n"
          "- signature_reason_de: Was mich auszeichnet. Ich baue.\n")
    ck(signature(md) == "What sets me apart. I build.", "signature: comment and quotes stripped")
    ck(signature(md, "de") == "Was mich auszeichnet. Ich baue.", "the German signature")
    ck(signature("## cover_letter\n- signature_reason: A. B.\n", "de") == "", "no German version -> '' (translated later)")
    h, w = split_reason("What sets me apart from every other applicant. I am a Getting Things Done bulldozer. I love it.")
    ck(h == "What sets me apart from every other applicant." and w.startswith("I am a Getting"), "split: bold lead + rest")
    print("doclang selftest: %d failure(s)" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(_selftest())
