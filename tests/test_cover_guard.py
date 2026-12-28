"""THE LETTER MUST NOT SPEAK AGAINST HIM (2026-12-26, the wlt letter): "I do not hold UK right to work, so I would want to confirm how the engagement would be
contracted and paid", "wlt" as the employer's name, and a reason that stopped at "four LLMs with". Read from the DELIVERED .docx. Offline, an invented person."""
import asyncio
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="jhw_cg_")
os.environ.update(DATA_DIR=TMP, JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), JHW_EGRESS_LOOKUP="0", EVENTS_LOG=os.path.join(TMP, "e.jsonl"))
sys.path[:0] = [os.path.join(ROOT, "backend"), ROOT]
from app import coverguard as CG, electronic as E, jd_ingest as J, rebuild as RB, resume_consensus as RC, usjob as US  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:500]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


NOTE = "I run my own companies and can start as a freelancer through my Estonian company, Roe Services OÜ, so no visa or sponsorship is needed on your side."
PROFILE = ("## identity\n- full_name: Jane Roe\n\n## contact\n- email: j@example.org\n- city: Friedberg\n- country: Germany\n\n## b2b_presence\n- b2b_cover_letter_note: \"%s\"\n\n"
           "## work_experience\n- work_1:\n    company: Acme Cloud\n" % NOTE) + "experience " * 30
CLOSE = ("I am available for a conversation at your convenience. I am based in Germany and work remotely from home; I do not hold UK right to work, so I would want to confirm with you "
         "how the engagement would be contracted and paid. I would welcome the chance to walk through how I would run your implementations.")
seen = []


async def fake(ptxt, jd, **kw):
    seen.append(RC.cover_user(ptxt, jd, "top5"))
    return {"resume": {"headline": "H", "summary": "s" * 400, "highlights": ["h"], "skills": ["a"], "experience": [{"title": "PM", "company": "Acme Cloud", "bullets": ["b" * 200]}], "earlier": [],
                       "all_employers": ["Acme Cloud"]},
            "cover": RC.normalise_cover({"salutation": "%s Hiring Team" % jd.get("company"), "opening": "I ran 400 migrations.", "closing": "Kind regards,", "close": CLOSE,
                                         "reasons": [{"headline": "Reason %d." % i, "why": "I built it and it runs in production. " * 14 + "It has four LLMs with one gate and " + "w " * 90} for i in range(1, 6)]}),
            "authors": {"resume": "m", "cover": "m"}, "attempts": [], "audit": {}, "audit_rounds": 0, "audit_refused": False, "quality": {}, "errors": {}, "elapsed_ms": 1}


E.RC.tailor = fake
real = J.employer_name


async def named(company, url, client=None):
    class R:
        status_code = 200

        def json(self):
            return {"hiringOrganization": {"name": "Acme Lea Limited"}}

    class C:
        async def get(self, u, headers=None):
            asked.append(u)
            return R()
    return await real(company, url, client=C())
asked = []
J.employer_name = named
TXT = "Acme Lea seeks an Implementation Manager. You lead delivery of client solutions across global accounts from pre-sales to go-live. " * 4


def letter(location, company="wlt", url="https://wlt.wd3.myworkdayjobs.com/c/job/UK/IM_R1", profile=PROFILE):
    from docx import Document
    m = asyncio.run(E.generate(E.GenerateReq(jd={"title": "Implementation Manager", "company": company, "url": url, "location": location, "text": TXT}, profile=profile), _user="cg@example.org"))
    f = next(x for x in m["files"] if x.startswith("cover_letter") and x.endswith(".docx"))
    return m, [p.text for p in Document(os.path.join(E.job_dir("cg@example.org", m["job_id"]), f)).paragraphs if p.text.strip()]


print("[1] a job in the UK")
m, p = letter("Remote Work From Home (GBR)")
t = "\n".join(p)
ck("right to work" not in t and "contracted and paid" not in t, "the sentence is not in the letter", t[-900:])
ck(NOTE in p, "his own company is, word for word")
ck(p.index(NOTE) == next(i for i, x in enumerate(p) if x.startswith("5.")) + 1, "after the five reasons, before the close")
ck("A FIXED PARAGRAPH" in seen[-1] and "NEVER volunteer" in seen[-1], "the writer is told")
ck("Acme Lea Hiring Team" in t and "wlt" not in t.lower() and any("acme-lea" in f for f in m["files"]) and asked[0].endswith("/wday/cxs/wlt/c/job/UK/IM_R1"), "the employer's real name in the greeting and in the file name", (p[:9], m["files"]))
rs = [x for x in p if re.match(r"^\d\.\s", x)]
ck(len(rs) == 5 and all(x.endswith("production.") for x in rs), "every reason ends with a sentence", [x[-40:] for x in rs])
from app import coverguard as _CG  # noqa: E402
ck(m["cover_shape"] == "ok" and m["b2b"] == "UK" and m["region"] == "" and m["cover_clean"] == _CG.CLEAN_V, "the layout of his example letters holds", m["cover_shape_problems"])
print("[2] other places")
m2, p2 = letter("Berlin, Germany", company="Acme", url="https://acme.test/1")
ck(NOTE not in p2 and "right to work" not in "\n".join(p2) and m2["cover_shape"] == "ok", "a job in Germany: no such paragraph, and nothing against him either")
m3, p3 = letter("London", company="Acme", url="https://acme.test/1", profile=PROFILE.replace("b2b_cover_letter_note", "other_note"))
ck(m3["cover_shape"] == "ok" and "right to work" not in "\n".join(p3), "a profile without the paragraph: the letter is still whole")
print("[3] the letters already on the cards")
base = dict(m2, language="en")
ck(any("own company" in x for x in RB.stale_reasons(dict(base, region_note_used=False), {"_b2b_note": NOTE, "location": "London"})), "an unsent UK letter without it is written again")
ck(not any("own company" in x for x in RB.stale_reasons(dict(base, region_note_used=False), {"location": "London"})), "not for a profile that has no such paragraph: that would never end")
ck(not any("own company" in x for x in RB.stale_reasons(m, {"_b2b_note": NOTE, "location": "Remote Work From Home (GBR)"})), "the new one is current", RB.stale_reasons(m, {"_b2b_note": NOTE, "location": "London"}))
d = E.job_dir("cg@example.org", m2["job_id"])
from docx import Document  # noqa: E402
f = next(x for x in m2["files"] if x.startswith("cover_letter") and x.endswith(".docx"))
doc = Document(os.path.join(d, f))
doc.add_paragraph("I do not hold UK right to work, so please confirm how I would be paid.")
doc.save(os.path.join(d, f))
old = {k: v for k, v in m2.items() if k != "cover_clean"}
ck(RB.letter_defects("cg@example.org", m2["job_id"], old, [NOTE]) == ["the letter volunteers what he does not have"], "an old letter is read from its own file")
ck(RB.letter_defects("cg@example.org", m2["job_id"], m2, [NOTE]) == [], "a checked one is not read again")
print("[4] his real file")
prof = open(os.path.join(ROOT, "agent", "userdata", "candidate.md"), encoding="utf-8").read()
n = US.presence(prof, "b2b_presence").get("b2b_cover_letter_note", "")
ck(all(x in n for x in ("Stars4Business", "Estonian", "Canonical", "Colt Technology Services", "freelancer")) and not CG.speaks_against(n), "his paragraph is there and speaks for him", n)
ck(asyncio.run(real("Acme Lea", "https://wlt.wd3.myworkdayjobs.com/c/job/UK/IM_R1")) == "Acme Lea" and J.legal_name({"hiringOrganization": {"name": "0042 Acme GmbH"}}) == "Acme" and J.legal_name({}) == "", "a real name is never asked for again")

print("\n%s" % ("ALL OK" if not FAILS else "FAILED: %d\n  - %s" % (len(FAILS), "\n  - ".join(FAILS))))
sys.exit(1 if FAILS else 0)
