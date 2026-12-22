"""HIS EXAMPLE LETTERS ARE THE LAYOUT, AND ONLY THEY ARE (2026-12-20).

His words: "The cover letter and the picture needs to follow this and only this example and for us we need to add
this section". The examples are his CNT SAP letter (Germany) and his Quantexa letter (US): the picture, his name,
headline, contact, the Application line, the date, the salutation, ONE opening, "Top five reasons ...", five
numbered reasons, his US paragraph for a US/Canadian job, ONE close, "Kind regards," and his name.

Asserted on the RENDERED .docx (read the delivered artifact), plus:
  - the writers see the selected PROJECT PORTFOLIO first (it sat after the prompt cut, so the letter lost the
    projects his example is built from) and never the form-filling sections;
  - his baseline's own letter page (Roles I fit, passport line) never reaches the writers;
  - a card made before this rule, or whose letter differs, is rebuilt.
Offline, no network, no model.
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="jhw_layout_"))

from app import baseline as B, documents, electronic as E, rebuild as RB, resume_consensus as RC  # noqa: E402

FAILS = []


def ck(cond, msg, detail=""):
    print("  %s   %s%s" % ("ok" if cond else "FAIL", msg, ("   " + str(detail)[:300]) if detail != "" else ""))
    if not cond:
        FAILS.append(msg)


NAME = "Evgeny Vainshtein"
US = ("I have a US-based company, CyberGod LLC, registered in Delaware (16192 Coastal Highway, Lewes, DE 19958), "
      "and I have worked for many US companies before.")


def letter(**over):
    d = {"basics": {"name": NAME, "email": "e@example.org", "phone": "+10000000000", "location": "Friedberg, Germany"},
         "headline": "SAP Programme Director", "banner": E.DEFAULT_BANNER, "lang": "en",
         "application": "Application for SAP (Senior) Project Manager at CNT Management Consulting AG",
         "salutation": "Carsten Mengel, Recruiting Team Lead Human Resources",
         "opening": "I have delivered multi-million transition and transformation programmes across DACH.",
         "reasons": [{"headline": "Reason %d" % i, "why": "Proof %d." % i} for i in range(1, 6)],
         "close": "I would welcome discussing how my experience can support CNT's SAP S/4HANA projects."}
    d.update(over)
    return d


def shape(d, note=""):
    p = os.path.join(tempfile.mkdtemp(prefix="jhw_cv_"), "cover_letter_x.docx")
    documents.cover_docx(d, p)
    return E.cover_shape(p, NAME, d.get("lang", "en"), note)


print("[1] his CNT example (Germany) and his Quantexa example (US) pass, as rendered")
ck(shape(letter()) == [], "the CNT layout matches", shape(letter()))
ck(shape(letter(region_note=US), US) == [], "the US layout: his paragraph after the five reasons", shape(letter(region_note=US), US))

print("[2] every way a letter can leave his example is named")
ck(any("picture" in x for x in shape(letter(banner=""))), "no picture")
ck(any("numbered" in x for x in shape(letter(reasons=letter()["reasons"][:4]))), "four reasons")
ck(any("US/Canada" in x for x in shape(letter(), US)), "a US job without his paragraph")
ck(any("Roles I fit" in x for x in shape(letter(close="Roles I fit: technical programme manager."))),
   "a line from his baseline letter ('Roles I fit')")
ck(any("passport" in x for x in shape(letter(close="Latvian (EU) passport. Permanent or contract."))), "the passport line")
ck(any("ONE close" in x for x in shape(letter(reasons=[], paragraphs=["a", "b", "c", "d"]))) or
   any("Top five" in x for x in shape(letter(reasons=[], paragraphs=["a", "b", "c", "d"]))), "a prose letter")
ck(any("ONE opening" in x for x in shape(letter(opening="")) ), "no opening")
de = letter(lang="de", salutation="", application="Bewerbung als SAP Projektleiter bei CNT")
ck(shape(de) == [], "a German letter in the same layout passes in German", shape(de))
ck(E.cover_shape("/nonexistent.docx", NAME) != [], "an unreadable letter is a finding, never a pass")

print("[3] what the writers see: the portfolio first, no form-filling sections, no baseline letter")
prof = ("BASELINE RESUME ...\n" + "x" * 20000 + "\n## learned_answers\n- gender: secret\n## eeo_voluntary\n- veteran: no\n"
        "## skills\n- Python\n\n\nPROJECT PORTFOLIO - WRITTEN BY THE CANDIDATE, TRUE, AND SELECTED\n- Telefonica Germany: 400+ apps to AWS\n")
v = RC.fit_profile(prof, 14000)
ck(v.startswith("PROJECT PORTFOLIO") and "Telefonica" in v, "the selected projects survive the cut", v[:80])
ck("gender" not in v and "veteran" not in v, "learned answers and EEO never reach a writer")
for fn in ("resume_user", "cover_user", "revise_user"):
    import inspect
    src = inspect.getsource(getattr(RC, fn))
    ck("fit_profile(" in src and 'str(profile_txt or "")[' not in src, "%s builds its prompt from fit_profile" % fn)
ck("fit_profile(" in inspect.getsource(RC.audit_once), "the auditor sees the same view (or it flags the projects)")
ck("THE LAYOUT IS FIXED" in RC.COVER_TOP5_RULES, "the writers are told the layout is fixed")
v4 = ("Evgeny Vainshtein\nSenior Project and Programme Manager\nFrankfurt\nTitle line\nDear Sir or Madam,\nI have delivered.\n"
      "Top five reasons I am the best candidate for this role:\n1.\nFour leaders.\nRoles I fit: TPM.\n"
      "Latvian (EU) passport. Permanent or contract.\nKind regards,\nEvgeny Vainshtein\n\nEvgeny Vainshtein\n"
      "Senior Project and Programme Manager\nEXECUTIVE SUMMARY\nTwenty-five years.\nWORK EXPERIENCE\nRole · Co · 2024 – Present\n")
cv = B.cv_text(v4)
ck("Roles I fit" not in cv and "Dear Sir" not in cv and "EXECUTIVE SUMMARY" in cv and "WORK EXPERIENCE" in cv,
   "his baseline's letter page is cut, the CV kept", cv[:120])
ck(B.cv_text("EXECUTIVE SUMMARY\nx\nWORK EXPERIENCE\n") == "EXECUTIVE SUMMARY\nx\nWORK EXPERIENCE\n", "a CV-only baseline is untouched")
ck(B.cv_text("Dear X,\nbody\nKind regards,\nEvgeny\n") == "Dear X,\nbody\nKind regards,\nEvgeny\n",
   "a letter with no CV after it is kept whole")

print("[4] the rebuild redoes every letter made before this rule, or that differs from it")
GOOD = {"header": {"name": NAME, "application": "Application for X at Y"}, "cover_format": "top5", "region_check": "n/a",
        "cover_layout": E.COVER_LAYOUT, "cover_shape": "ok"}
ck(RB.stale_reasons(GOOD, {}) == [], "a current letter is left alone", RB.stale_reasons(GOOD, {}))
old = dict(GOOD); old.pop("cover_layout")
ck(any("his example" in x for x in RB.stale_reasons(old, {})), "a letter from before the rule is old")
bad = dict(GOOD, cover_shape="FAILED", cover_shape_problems=["four reasons"])
ck(any("four reasons" in x for x in RB.stale_reasons(bad, {})), "a letter that differs is old, and says how")
src = open(os.path.join(ROOT, "backend", "app", "electronic.py"), encoding="utf-8").read()
ck('"cover_layout": COVER_LAYOUT' in src and "cover_shape(_cv," in src, "generate() records the layout and checks the delivered .docx")

print()
print("FAILED: %s" % FAILS if FAILS else "ALL OK")
sys.exit(1 if FAILS else 0)
