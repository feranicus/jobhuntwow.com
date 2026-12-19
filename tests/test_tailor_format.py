"""EVERY TAILORED RESUME AND COVER LETTER, FOR EVERY USER (2026-12-19).

His mudflap documents were titled "AWS Certified Cloud Practitioner", carried no name, a phone number with
its inline comment and a location taken from a school. His order: the documents say "Application for
<position> at <company>", the cover letter is ALWAYS the top 5 reasons, reason #1 is his own statement word
for word, reasons 2-5 come from past projects, his "the one" banner heads every letter, and a German posting
gets German documents. This suite drives generate() end to end (models stubbed) and READS THE FILES."""
import asyncio
import json
import os
import re
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_TMP = tempfile.mkdtemp()
os.environ.update({"DATA_DIR": _TMP, "SESSION_SECRET": "t" * 40, "ALERTS_ENABLED": "0", "JHW_EGRESS_LOOKUP": "0",
                   "JHW_TRACKER_DB": os.path.join(_TMP, "tracker.sqlite")})
os.environ.pop("JHW_COVER_FORMAT", None)
os.environ.pop("JHW_COVER_BANNER", None)

from app import electronic as E, resume_consensus as RC, doclang, documents as DOC, profiles as P  # noqa: E402
from app import portfolio as PF  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


# A candidate.md SHAPED LIKE HIS (the real one is gitignored): the traps are the certification `name:`, the
# education `location:`, the phone's inline comment, a portfolio heading before everything else, and a
# top-level `- location:` / `- title:` in a NON-header section (logistics) before the identity.
SIG = ("What sets me apart from every other applicant. I am a Getting Things Done bulldozer. I love the technology, "
       "so my hands stay dirty, and I never leave my team behind.")
PROFILE = ("# Project portfolio\n\n    Jane Roe - Project Portfolio\nOracle exit at a telco\nMoved 40 databases to PostgreSQL.\n\n"
           "# Candidate Profile - Jane Roe\n\n## logistics\n- location: \"Remote or hybrid\"\n- title: Open to offers\n\n## identity\n- full_name: Jane Roe\n- linkedin: https://www.linkedin.com/in/janeroe/\n\n"
           "## contact\n- email: jane@example.org\n- phone: \"+4915700000000\"          # HER number. CVs get this.\n"
           "- country: Germany\n- city: Friedberg\n\n"
           "## education\n- edu_1:\n    school: Champlain College\n    degree: \"Bachelor of Science (B.S.)\"\n"
           "    field_of_study: Computer Science\n    from_year: 2000\n    to_year: 2003\n    location: Burlington, VT, USA\n"
           "- cert_1:\n    name: AWS Certified Cloud Practitioner\n    issuer: Amazon Web Services\n\n"
           "## work_experience\n- work_1:\n    title: \"Principal Technical Architect\"\n    company: Colt\n\n"
           "## languages\n- English: Fluent\n- German: Fluent\n- French: None   # does not speak it\n\n"
           "## cover_letter\n- signature_reason: \"%s\"  # her words\n" % SIG)

# --- 1. the header -------------------------------------------------------------------------------
b = E._basics(PROFILE)
ck(b.get("name") == "Jane Roe", "the NAME is the full_name - never a certification's `name:`", b.get("name"))
ck(b.get("phone") == "+4915700000000", "the phone carries no inline comment and no quote", b.get("phone"))
ck(b.get("location") == "Friedberg, Germany", "the location is city + country - never a school's", b.get("location"))
ck("headline" not in b, "no headline is invented from a stray line (the model writes one for the role)", b.get("headline"))
ck(E._basics("# Jane Gate\nPresales Solutions Architect, Frankfurt.\n\n## Experience\n")["name"] == "Jane Gate",
   "a real resume with no labels still yields its name from the text")
pl = E._profile_lists(PROFILE)
ck(pl["education"] and pl["education"][0]["school"] == "Champlain College", "education read from candidate.md", pl["education"])
ck(pl["certifications"] == ["AWS Certified Cloud Practitioner - Amazon Web Services"], "certifications read", pl["certifications"])
ck(pl["languages"] == ["English (Fluent)", "German (Fluent)"], "languages read, a 'None' language never printed", pl["languages"])

# --- 2. generate(), end to end, models stubbed ----------------------------------------------------
seen = []


def reasons(first=("A model's paraphrase.", "Not her words at all, which code must replace.")):
    return [{"headline": first[0], "why": first[1]}] + [
        {"headline": "Oracle exit at a telco.", "why": "Moved 40 databases from Oracle to PostgreSQL for a telco, on plan."},
        {"headline": "Cloud migration.", "why": "Ran the migration of 400 applications to AWS with two integrators."},
        {"headline": "Post-merger consolidation.", "why": "Three companies' ERP and databases consolidated onto Azure."},
        {"headline": "Edge rollout.", "why": "10,000 edge sites on K3s with central lifecycle management."}]


async def fake_tailor(ptxt, jd, **kw):
    seen.append({"jd": jd, "fmt": kw.get("cover_format"), "ptxt": ptxt,
                 "prompt": RC.cover_user(ptxt, jd, kw.get("cover_format")), "rprompt": RC.resume_user(ptxt, jd)})
    tr = jd.get("_signature_translate")
    first = ("Was mich auszeichnet.", "Uebersetzt vom Modell.") if tr else ("A model's paraphrase.", "Not her words.")
    return {"resume": {"headline": "Technical Project Manager | Database Migration", "summary": "s" * 400,
                       "highlights": ["Moved 40 databases to PostgreSQL."], "skills": ["PostgreSQL"],
                       "experience": [{"title": "Principal Technical Architect", "company": "Colt", "bullets": ["b" * 200]}],
                       "earlier": [], "all_employers": ["Colt"]},
            "cover": RC.normalise_cover({"salutation": "Hiring Team", "opening": "Databases moved and secured.",
                                         "reasons": reasons(first), "close": "Happy to talk.", "closing": "Sincerely,"}),
            "authors": {"resume": "m1", "cover": "m1"}, "attempts": [], "audit": {"auditor": "m2", "auditor_vendor": "v"},
            "audit_rounds": 1, "audit_refused": False, "quality": {}, "errors": {}, "elapsed_ms": 1}


E.RC.tailor = fake_tailor
EN = {"title": "Director of Engineering", "company": "Mudflap", "url": "https://jobs.ashbyhq.com/mudflap/x",
      "text": "We are looking for a Director of Engineering to lead our platform team. You will own the SDLC and work "
              "with the product team. Experience with AWS and Kubernetes is required for this role. " * 3}
DE = {"title": "Technischer Projektleiter (m/w/d)", "company": "Silverlink GmbH", "url": "https://example.org/de",
      "text": ("Für unser Team in Frankfurt suchen wir einen Technischen Projektleiter (m/w/d). Deine Aufgaben: Du "
               "verantwortest die Migration unserer Datenbanken und bist Ansprechpartner für die Fachbereiche. Wir "
               "bieten dir ein spannendes Umfeld. Kenntnisse in PostgreSQL und Oracle sind wünschenswert, sowie "
               "Erfahrung mit der Steuerung von Dienstleistern. ") * 2}
ME = "jane@example.org"


def gen(jd, profile=PROFILE, fmt="letter"):
    m = asyncio.run(E.generate(E.GenerateReq(jd=jd, profile=profile, cover_format=fmt), _user=ME))
    d = E.job_dir(ME, m["job_id"])
    return m, d


def docx_text(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
        media = [n for n in z.namelist() if n.startswith("word/media/")]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", xml)), media


def files(m, d, kind, ext):
    return [os.path.join(d, f) for f in m["files"] if f.startswith(kind) and f.endswith(ext)]


m, d = gen(EN, fmt="letter")
ck(seen[-1]["fmt"] == "top5" and m["cover_format"] == "top5", "a request for 'letter' still gets the TOP 5 (every letter)")
ck(m["language"] == "en" and m["signature"] == "verbatim", "English posting, her statement used verbatim", (m["language"], m["signature"]))
rtxt, rmedia = docx_text(files(m, d, "resume_", ".docx")[0])
ctxt, cmedia = docx_text(files(m, d, "cover_letter_", ".docx")[0])
for name, t in (("resume", rtxt), ("cover letter", ctxt)):
    ck("Jane Roe" in t and "AWS Certified Cloud Practitioner Jane" not in t and "Burlington, VT, USA |" not in t,
       "the %s is headed by HER NAME" % name)
    ck("Application for Director of Engineering at Mudflap" in t, "the %s says 'Application for <role> at <company>'" % name)
    ck("# HER number" not in t and "+4915700000000" in t, "the %s's phone has no comment in it" % name)
    ck("Technical Project Manager | Database Migration" in t, "the %s carries the role-tailored headline" % name)
ck(SIG.split(". ")[0] in ctxt and "I am a Getting Things Done bulldozer" in ctxt and "paraphrase" not in ctxt,
   "reason #1 in the FILE is her statement word for word - the model's paraphrase is gone")
ck("Top five reasons I am the best candidate for this role:" in ctxt, "the top-5 intro line is printed")
ck(re.search(r"1\.\s+What sets me apart", ctxt) and re.search(r"5\.\s+Edge rollout", ctxt), "five NUMBERED reasons")
ck("Kind regards," in ctxt and "Sincerely" not in ctxt, "one closing per language ('Kind regards,')")
ck(len(cmedia) == 1 and not rmedia, "the banner heads the cover letter, and the ATS resume carries no image",
   (cmedia, rmedia))
ck("EDUCATION" in rtxt and "Champlain College" in rtxt and "CERTIFICATIONS" in rtxt and "LANGUAGES" in rtxt
   and "French" not in rtxt, "education, certifications and languages from candidate.md reach the resume")
pr = seen[-1]["prompt"]
ck("REASON #1 IS FIXED" in pr and SIG in pr, "the prompt tells the writer reason #1 is hers, verbatim")
ck("PAST PROJECTS FIRST" in pr, "and that reasons 2-5 come from matching past projects")
ck(m["header"]["name"] == "Jane Roe" and m["banner_used"], "the manifest records the header and the banner")
pdf = files(m, d, "cover_letter_", ".pdf")[0]
ck(os.path.getsize(pdf) > 20000, "the cover PDF embeds the banner (size)", os.path.getsize(pdf))

# --- 3. a German posting --------------------------------------------------------------------------
m, d = gen(DE)
ck(m["language"] == "de" and seen[-1]["jd"]["_lang"] == "de", "a German posting is detected by code")
ck("posting is written in GERMAN" in seen[-1]["prompt"] and "posting is written in GERMAN" in seen[-1]["rprompt"],
   "BOTH prompts tell the writer to write German")
rtxt, _ = docx_text(files(m, d, "resume_", ".docx")[0])
ctxt, _ = docx_text(files(m, d, "cover_letter_", ".docx")[0])
ck("Bewerbung als Technischer Projektleiter (m/w/d) bei Silverlink GmbH" in rtxt and "Bewerbung als" in ctxt,
   "the application line is German on both")
ck("BERUFSERFAHRUNG" in rtxt and "AUSBILDUNG" in rtxt and "PROFESSIONAL EXPERIENCE" not in rtxt, "German resume headings")
ck("Fünf Gründe" in ctxt and "Sehr geehrte Damen und Herren," in ctxt and "Mit freundlichen Grüßen" in ctxt,
   "German letter: intro, salutation, closing")
ck(m["signature"] == "translated" and seen[-1]["jd"]["_signature_translate"] is True and "FAITHFUL translation" in seen[-1]["prompt"],
   "no German statement on file -> the model TRANSLATES hers, and the manifest says so")
ck("Was mich auszeichnet." in ctxt, "the translated reason #1 is kept (code does not paste English into German)")
m, d = gen(DE, profile=PROFILE + "- signature_reason_de: \"Was mich unterscheidet. Ich liefere.\"\n")
ctxt, _ = docx_text(files(m, d, "cover_letter_", ".docx")[0])
ck(m["signature"] == "verbatim" and "Was mich unterscheidet." in ctxt and "Ich liefere." in ctxt,
   "her own German statement wins over any translation")

# --- 4. a user whose statement lives in the profile BANK -------------------------------------------
BANKER = "bank@example.org"
ok, why = P.answer_bank(BANKER, "signature_reason", "I ship. Every time, on time, with the team.")
ck(ok, "the bank takes a signature_reason", why)
md = P.render_candidate_md(BANKER, BANKER)
ck(doclang.signature(md) == "I ship. Every time, on time, with the team.", "candidate.md carries it under ## cover_letter")
ck(E.signature_for(BANKER, "## identity\n- full_name: B\n", "en") == ("I ship. Every time, on time, with the team.", False),
   "a profile without the section falls back to the bank")
ck(E.signature_for("nobody@example.org", "", "en") == ("", False), "no statement anywhere -> the models write all five")

# --- 5. onboarding asks for the portfolio and the statement -----------------------------------------
keys = [b["key"] for b in P.BANK]
ck("project_portfolio" in keys and "signature_reason" in keys and keys.index("project_portfolio") < keys.index("gender"),
   "onboarding asks for the project portfolio and the statement, early, before the self-declarations")
ck(all(not P.BANK_BY_KEY[k].get("required") for k in ("project_portfolio", "signature_reason")),
   "both are optional - an existing user is never locked out")
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app import auth as _auth  # noqa: E402
c = TestClient(app)
cookie = {_auth.SESSION_COOKIE: _auth.make_session("paste@example.org")}
try:
    from app import users as _users
    _users.create_user("paste@example.org", "a-long-test-password-1")
    _users.mark_verified("paste@example.org")
except Exception:
    pass
if cookie:
    c.cookies.update(cookie)
    txt = ("Oracle exit at a telco\nMoved 40 databases from Oracle to PostgreSQL for a telco operator, with the "
           "migration factory, cutover rehearsals and a zero-downtime switch on the agreed date.\n\n"
           "SD-WAN rollout for a retailer\nRolled out SD-WAN to 300 stores across DACH with Fortinet, central "
           "policy management and a store-by-store cutover plan run with two integrators.\n")
    r = c.post("/api/profile/answer", json={"key": "project_portfolio", "answer": txt})
    ck(r.status_code == 200 and len(PF.load("paste@example.org")) >= 2,
       "PASTED projects are split and SAVED to the portfolio", (r.status_code, r.text[:160]))
    ans = {a["key"]: a["answer"] for a in (r.json().get("answers") or [])} if r.status_code == 200 else {}
    ck("project(s) in your portfolio" in str(ans.get("project_portfolio")), "and the answer records how many",
       ans.get("project_portfolio"))
    r = c.post("/api/profile/answer", json={"key": "project_portfolio", "answer": "x" * 90})
    ck(r.status_code == 400, "text with no project in it is refused with a reason", r.status_code)
else:
    ck(False, "could not mint a session for the route test")
chat = open(os.path.join(ROOT, "frontend", "src", "components", "ElectronicChat.jsx"), encoding="utf-8").read()
ck('txt(nx.type) === "portfolio"' in chat and "/api/electronic/portfolio/upload" in chat and 'method: "PUT"' in chat,
   "the chat renders an upload for the portfolio question, and saves only on his press")
tailor = open(os.path.join(ROOT, "frontend", "src", "pages", "Tailor.jsx"), encoding="utf-8").read()
ck('name="coverfmt"' not in tailor and 'const coverFormat = "top5"' in tailor, "the Tailor page no longer offers a prose letter")

# --- 6. the operator's way back is the operator's ---------------------------------------------------
E.COVER_FORMAT = "letter"
seen.clear()
try:
    asyncio.run(E.generate(E.GenerateReq(jd=EN, profile=PROFILE, cover_format="letter"), _user=ME))
except Exception:
    pass
ck(seen and seen[-1]["fmt"] == "letter", "JHW_COVER_FORMAT=letter (operator) restores prose - a request alone cannot")
E.COVER_FORMAT = "top5"

print("test_tailor_format: %d failure(s)" % len(FAILS))
sys.exit(1 if FAILS else 0)
