"""HIS BASELINE RESUME FOR EVERY JOB (2026-12-20). His words: "THIS ALWAYS ALWAYS SHOULD BE MY BASELINE RESUME FOR ALL
JOBS ... in your resume my last job is Principal Technical Architect for a position of SAP (Senior) Project Manager -
REALLY?!" The baseline leads every tailor, CODE puts his roles back after the model, a new baseline makes every
unsent card old, and `python ship.py` pushes agent/userdata/baseline_resume.* (gitignored). Temp stores, stub models."""
import asyncio
import json
import os
import re
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, ROOT)
_TMP = tempfile.mkdtemp()
HIM = "owner@example.org"
os.environ.update({"DATA_DIR": _TMP, "AUTOPILOT_DB": os.path.join(_TMP, "autopilot.sqlite"), "JHW_BASELINE_DIR":
                   os.path.join(_TMP, "baseline"), "JHW_TRACKER_DB": os.path.join(_TMP, "tracker.sqlite"),
                   "ALERTS_ENABLED": "0", "SESSION_SECRET": "t" * 40, "AUTOPILOT_USERS": HIM, "JHW_EGRESS_LOOKUP": "0",
                   "JHW_JEVSTEP": "0"})
from app import baseline as B, electronic as E, resume_consensus as RC, rebuild as RB, tracker  # noqa: E402

FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (d,)) if d != "" else ""))
    if not c:
        FAILS.append(m)


r = __import__("subprocess").run([sys.executable, "-m", "app.baseline"], cwd=os.path.join(ROOT, "backend"),
                                 capture_output=True, encoding="utf-8", errors="replace", timeout=60)
ck(r.returncode == 0 and "0 failure(s)" in r.stdout, "baseline.py selftest (roles, order, bullets, storage)",
   ("\n".join(l for l in r.stdout.splitlines() if "FAIL" in l) + (r.stderr or "")[-400:])[:900])

CV = ("Evgeny Vainshtein\nSenior Project and Programme Manager | Cloud, SDLC & AI\nEXECUTIVE SUMMARY\n"
      "Senior Project and Programme Manager with 25 years leading technology programmes end to end.\n"
      "WORK EXPERIENCE\nFounder and Senior Programme Manager, Cloud and AI · S4Biz Group OÜ · 2024 – Present\n\x7f\n"
      "Post-M&A transition for a plastics manufacturer: 200 applications migrated to Microsoft Azure.\n\x7f\n"
      "Volkswagen D3 edge programme: over 10,000 edge points of presence across 140 countries.\n"
      "Senior Customer Solutions Manager, Telecom · Amazon Web Services (AWS) ·\n2021 – 2024\n\x7f\n"
      "Telefónica Germany, EUR 200M+: 400 plus applications moved from three data centres to AWS.\n"
      "Principal NFV Telecom Manager · Red Hat · 2019 – 2020\n\x7f\nDeutsche Telekom and Orange: 26 programmes.\n"
      "Earlier career (2001 – 2014): Evolving Systems, programme manager for MTS Russia · Cogent Communications, presales\n"
      "TECHNICAL ENVIRONMENT\nAgile, Jira, Azure DevOps\n" + "Context line about delivery. " * 40)
saved = B.save(HIM, "Evgeny Vainshtein - Letter and CV v4.pdf", CV)
ck(saved["roles"] == 3, "his baseline is stored with its 3 roles read", saved)

PROFILE = ("## identity\n- full_name: Evgeny Vainshtein\n\n## contact\n- email: e@x.org\n- city: Friedberg\n- country: Germany\n"
           "\n## work_experience\n- work_1:\n    company: Stars4Business OÜ\n    title: Principal Technical Architect\n"
           + "experience " * 40)
seen = []


async def fake(ptxt, jd, **kw):
    seen.append(ptxt)
    return {"resume": {"headline": "SAP Programme Manager", "summary": "s" * 400, "highlights": ["h"], "skills": ["SAP"],
                       "experience": [{"title": "Principal Technical Architect - Cyber, Cloud (Presales Director)",
                                       "company": "Stars4Business OÜ", "dates": "01/2016 - Present",
                                       "bullets": ["Invented SAP transformation."]},
                                      {"title": "Cloud Lead", "company": "Amazon Web Services",
                                       "bullets": ["Led the SAP-relevant AWS migration of 400 applications for Telefonica."]}],
                       "earlier": [], "all_employers": ["Stars4Business OÜ"]},
            "cover": RC.normalise_cover({"salutation": "Hiring Team", "opening": "o",
                                         "reasons": [{"headline": "Reason %d." % i, "why": "w" * 80} for i in range(1, 6)],
                                         "close": "c", "closing": "Kind regards,"}),
            "authors": {"resume": "m", "cover": "m"}, "attempts": [], "audit": {}, "audit_rounds": 0,
            "audit_refused": False, "quality": {}, "errors": {}, "elapsed_ms": 1}

E.RC.tailor = fake
m = asyncio.run(E.generate(E.GenerateReq(jd={"title": "SAP (Senior) Project Manager (all genders)", "company":
                                             "CNT Management Consulting", "location": "Mainz, Germany",
                                             "text": "We implement SAP S/4HANA for clients. " * 20},
                                         profile=PROFILE), _user=HIM))
ck(seen and seen[-1].startswith("BASELINE RESUME") and "Founder and Senior Programme Manager" in seen[-1]
   and "Friedberg" in seen[-1], "the baseline LEADS what the writer reads; his facts (candidate.md) follow")
d = E.job_dir(HIM, m["job_id"])
f = [x for x in m["files"] if x.startswith("resume_") and x.endswith(".docx")][0]
with zipfile.ZipFile(os.path.join(d, f)) as z:
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", z.read("word/document.xml").decode("utf-8")))
ck("Founder and Senior Programme Manager, Cloud and AI" in t and "S4Biz Group" in t
   and "Principal Technical Architect" not in t and "Stars4Business" not in t,
   "HIS CNT/SAP CASE: the DOCX shows the baseline's latest role, never the invented 'Principal Technical Architect'")
ck(t.index("S4Biz Group") < t.index("Amazon Web Services (AWS)") < t.index("Red Hat"),
   "the roles stand in the baseline's order with its employer names")
ck("Led the SAP-relevant AWS migration" in t, "the model's TAILORED bullet for a matched role is kept")
ck("Evolving Systems" in t, "the baseline's earlier career is the EARLIER section")
ck(m.get("baseline_sha") == saved["sha"] and m.get("baseline_roles") == 3, "the manifest records which baseline was used")

# --- a NEW baseline makes every unsent card old; then the rebuild clears it ---------------------------------------
tracker.record_tailored({"job_id": m["job_id"], "email": HIM, "jd": {"url": "https://x.org/cnt", "title": "SAP PM",
                         "company": "CNT", "text": "We implement SAP S/4HANA for clients. " * 20}, "files": m["files"]},
                        jd_text="We implement SAP S/4HANA for clients. " * 20)
ck(RB.plan(HIM) == [], "with the same baseline the card is current")
B.save(HIM, "v5.pdf", CV + " New line in v5.")
p = RB.plan(HIM)
ck(p and any("baseline resume" in w for w in p[0]["why"]), "a CHANGED baseline makes the card old - 'make again full resumes'", p and p[0]["why"])

# --- ship.py pushes his file (gitignored) after the verified deploy ------------------------------------------------
import learned_sync as LS  # noqa: E402
tmpd = tempfile.mkdtemp()
LS.BASELINE_GLOB = os.path.join(tmpd, "baseline_resume.*")
LS.HERE = tmpd
open(os.path.join(tmpd, "baseline_resume.pdf"), "wb").write(b"%PDF-1.4 fake")
sent = []


class _R:
    def __init__(self, b):
        self.b = b

    def read(self):
        return self.b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def poster(req, timeout=0):
    sent.append((req.full_url, json.loads(req.data)))
    return _R(json.dumps({HIM: {"roles": 6, "country": json.loads(req.data).get("country", "")}}).encode())

lines = []
ck(LS.push_baseline(say=lines.append, poster=poster, base="https://jobhw.example", token="t") == "sent"
   and sent[0][0].endswith("/api/autopilot/worker/account-baseline") and sent[0][1]["name"] == "baseline_resume.pdf",
   "ship.py sends his baseline file to jobhw.org", sent and sent[0][0])
ck(LS.push_baseline(say=lines.append, poster=poster, base="https://jobhw.example", token="t") == "unchanged" and len(sent) == 1,
   "...only when it CHANGED")
open(os.path.join(tmpd, "baseline_resume_IL.pdf"), "wb").write(b"%PDF-1.4 other")
ck(LS.push_baseline(say=lines.append, poster=poster, base="https://jobhw.example", token="t") == "sent" and len(sent) == 2 and sent[1][1]["country"] == "IL" and sent[0][1]["country"] == ""
   and sent[1][1]["name"] == "baseline_resume_IL.pdf", "28 Dec 2026: the Israeli resume is pushed on its own, for Israel only", [x[1].get("country") for x in sent])
ck(LS.push_baseline(say=lines.append, poster=poster, base="https://jobhw.example", token="t") == "unchanged" and len(sent) == 2, "...and only when it changed")
src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
rest = src.split("def _ship_rest")[1]
ck(rest.index("push_baseline") > rest.index("do_verify()") and rest.index("push_baseline") < rest.index("tag_known_good()"),
   "WIRED: pushed AFTER the verified deploy (the route ships in the same release), before the safe point")
ms = src.split("def main()")[1]
ck("sync_candidate_from_baseline" in ms and ms.index("sync_candidate_from_baseline") < ms.index("_ship_rest(a)"),
   "WIRED: candidate.md is synced ONE TO ONE with the baseline BEFORE the commit (git and the twin carry the same history)")
import glob as _gl  # noqa: E402
real = [f for f in _gl.glob(os.path.join(ROOT, "agent", "userdata", "baseline_resume.*"))
        if os.path.splitext(f)[1].lower() in (".pdf", ".docx", ".txt", ".md")]
cand_md = os.path.join(ROOT, "agent", "userdata", "candidate.md")
if real and os.path.exists(cand_md):
    try:
        # as learned_sync writes it: his CV file still names a site that is gone, candidate.md never does (25 Dec 2026)
        from app import names as _names
        _txt = _names.current(LS.baseline_text(real[0]))
        _md = open(cand_md, encoding="utf-8").read()
        ck(B.sync_candidate(_md, _txt) == (_md, []), "HIS candidate.md IS one to one with his baseline resume right now",
           B.sync_candidate(_md, _txt)[1])
    except ImportError as e:
        print("  SKIP the one-to-one check of his real files (%s not installed here)" % e.name)
else:
    print("  SKIP the one-to-one check of his real files (the baseline is gitignored - not in this checkout)")
gi = open(os.path.join(ROOT, ".gitignore"), encoding="utf-8").read()
ck("agent/userdata/baseline_resume*" in gi, "his baseline file is never committed (the repo is public)")
main = open(os.path.join(ROOT, "backend", "app", "main.py"), encoding="utf-8").read()
ck("def autopilot_account_baseline(req: AccountBaselineReq, _w: str = Depends(require_worker))" in main
   and "_main_worker_only(_w)" in main.split("def autopilot_account_baseline")[1][:1200],
   "the push route takes his MAIN worker token only")
print("test_baseline: %d failure(s)" % len(FAILS))
sys.exit(1 if FAILS else 0)
