"""STARS AND INVENTED NUMBERS ON HIS RESUME, AND THE LINES OF HIS v5 THAT WERE MISSING (28 Dec 2026). The real generate with a stub model; invented people."""
import asyncio
import os
import re
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP, ME = tempfile.mkdtemp(prefix="jhw_papers_"), "owner@example.org"
os.environ.update(DATA_DIR=TMP, JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), AUTOPILOT_DB=os.path.join(TMP, "ap.sqlite"), JHW_LESSONS_DB=os.path.join(TMP, "l.sqlite"), EVENTS_LOG=os.path.join(TMP, "e.jsonl"), AUTOPILOT_USERS=ME, JHW_AUTOPILOT="1",
                  SESSION_SECRET="t" * 40, ALERTS_ENABLED="0", ALERT_DELIVERY="0", JHW_EGRESS_LOOKUP="0", JHW_JEVSTEP="0")
sys.path[:0] = [os.path.join(ROOT, "backend"), ROOT]
from app import baseline as B, electronic as E, mailapply as MA, resume_consensus as RC, truth as X  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (str(d)[:700],)) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


print("[1] clean text")
for t, w in (("Led **post-M&A IT** for *Bluebird*", "Led post-M&A IT for Bluebird"), ("Built `K3s` \u2014 and __Go__", "Built K3s, and Go"), ("## Skills", "Skills"), ("2021 \u2014 2024", "2021 \u2013 2024"), ("5 * 3 and C++ and snake_case_name", "5 * 3 and C++ and snake_case_name"), ("[site](https://x.test/a)", "site"), ("Led ** a team", "Led a team")):
    ck(" ".join(X.plain(t).split()) == w, w, X.plain(t))
ck(X.marks("a **b**") and X.marks("`x`") and not X.marks("C++ and 5 * 3, a_b"), "a finished file is asked for stars")

print("[2] what his facts do not say")
FACTS = "EUR 200M+ programme: 400 plus applications moved from three data centres to AWS, one dependency map. 26 programmes at 135% of target. Over 10,000 sites in 140 countries. Three merged businesses. 25 years. ISO 27001. A team of 40 people. Tel +49 157 98 48."
ix, jd = X.index(FACTS), X.index("Microsoft 365 is used here. Answer within 48 hours.")
for t, w in (("Moved 400+ applications from three data centers, escalating issues to leadership within 48 hours.", "Moved 400+ applications from three data centers, escalating issues to leadership."), ("Ran the platform in 140 countries, ensuring 99.9% uptime during rollout.", "Ran the platform in 140 countries."),
             ("Led three merged businesses to one platform, delivered on-time with zero critical-path delays despite offshore teams.", "Led three merged businesses to one platform."), ("Reached 98% on-time delivery of milestones.", ""), ("At Bluebird, I escalated 135% portfolio risks across 26 programmes.", ""),
             ("Ran 26 programmes at 135% of target.",) * 2, ("Moved 400 applications in a EUR 200M+ programme with 40 people, 10,000+ sites, ISO 27001 and Microsoft 365 in 25 years.",) * 2, ("Cut costs by 30% for the client. Moved 400 applications.", "Moved 400 applications."),
             ("Managed 26 people in the delivery team every day.", ""), ("Managed seven teams across the whole region and reported.", ""), ("Tracked all open commitments, managing dependencies, and delivering on-time integrations with clear accountability.", "Tracked all open commitments, managing dependencies.")):
    ck(X.honest(t, ix, jd) == w, "%s -> %s" % (t[:70], w[:60] or "(his own sentence instead)"), X.honest(t, ix, jd))
ck(X.honest("Migrated with zero downtime for 400 applications.", X.index(FACTS + " zero downtime"), jd) != "", "what his facts do say stays")

c_ = {"opening": "Moving 48 plants to one platform is the kind of work I have led.", "reasons": [], "close": "x"}
X.letter(c_, ix, X.index("You move 48 plants."), {}, first_is_his=False)
ck(c_["opening"].startswith("Moving 48 plants"), "a number of THEIR task may stand in the opening", c_["opening"])
ck([X.honest(t, ix, jd) != "" for t in ("I led phase 2 of the programme for them.", "I worked as Level 3 support in the team.", "I reached 88 customers in the region alone.")] == [True, True, False], "Phase 2 and Level 3 are names, 88 customers is a claim")

print("[3] the employer's name")
P = "DMD Systems Recovery, LLC is hiring."
ck([X.employer(a, b) for a, b in (("dmd-systems-recovery-llc", P), ("dmd-systems-recovery-llc", ""), ("lilt-production", "Lilt is great"), ("Acme GmbH", ""), ("sumsub", ""))] == ["DMD Systems Recovery, LLC", "DMD Systems Recovery LLC", "Lilt Production", "Acme GmbH", "sumsub"], "a job board's address is no company name", [X.employer("dmd-systems-recovery-llc", P), X.employer("lilt-production", "Lilt is great")])

print("[4] the delivered papers")
CV = ("Eva Example\nFrankfurt\n\nDear Hiring Manager,\nI have delivered programmes since 2001 for large companies in Germany.\nTop five reasons I am the best candidate for this role:\n1.\nWhat sets me apart. Always the same.\n2.\nFour leaders from the inside. I was an employee of all four of them and know their platforms.\n"
      "3.\nA rare scale. I moved 400 applications to one platform with my team.\n4.\nProducts of my own. I built two products and run them in production today.\n5.\nHands on. I still write code in Python and review the work of the team.\nRoles I fit: many.\nKind regards,\nEva Example\n"
      "EXECUTIVE SUMMARY\n" + "Eva leads programmes from the first line to the go-live and stays until it runs. " * 4 + "\nCORE COMPETENCIES\nCloud\nWORK EXPERIENCE\nProgramme Manager \u00b7 Bluebird GmbH \u00b7 2020 \u2013 Present\n\u2022 Moved 400 applications from three data centres to one cloud platform.\n\u2022 Ran one dependency map and one risk register for the whole programme.\n\u2022 Built the cloud centre and handed it over to the client.\n")
HEAD = ('## letter_header\n- whatsapp_eu: "+49 150 0000000"\n- whatsapp_us: "+1 302 555 0100"\n- whatsapp_il: "+972 52 000 0000"\n- portfolio: "eva.example.org=https://eva.example.org/"\n- references: "Bluebird=https://eva.example.org/a%20b.pdf | Bad=javascript:alert(1)"\n- certificates: "B.Sc. diploma=https://eva.example.org/c.jpg"\n'
        '- min_salary_eu_en: "Minimum salary: EUR 100,000."\n- min_salary_eu_de: "Mindestgehalt: 100.000 EUR."\n- min_salary_us_en: "Minimum salary: USD 110,000."\n\n')
PROFILE = "## identity\n- full_name: Eva Example\n\n## contact\n- email: eva@example.org\n- phone: \"+49150000000\"\n- city: Friedberg\n- country: Germany\n\n## us_presence\n- us_company: Example LLC\n- us_address_line: 1 Example Road\n- us_city: Lewes\n- us_state_code: DE\n- us_postal_code: \"19958\"\n- us_phone: \"+13025550100\"\n- us_cover_letter_note: \"I work through Example LLC on a B2B basis.\"\n\n" + HEAD + "experience " * 60
B.save(ME, "b.pdf", CV)


async def fake(ptxt, jd_, **kw):
    return {"resume": {"headline": "**Programme** Manager", "summary": "Reached 99% satisfaction.", "highlights": ["Moved **400 applications** \u2014 delivered **on-time** with zero critical-path delays.", "Reached 98% on-time delivery."], "skills": ["**Cloud**"], "experience": [{"title": "Programme Manager", "company": "Bluebird GmbH", "bullets": ["Cut incidents by 73%."]}], "earlier": [], "all_employers": ["Bluebird GmbH"]},
            "cover": RC.normalise_cover({"salutation": "Hiring Team", "opening": "I cut costs by 45%.", "reasons": [{"headline": "What sets me apart.", "why": "Always the same."}, {"headline": "**Scale**.", "why": "I moved 400 applications with one risk register for the programme."}, {"headline": "Speed.", "why": "I closed 97% of the tickets within 2 hours."}, {"headline": "Teams.", "why": "I ran one dependency map and built the cloud centre for the client."},
                                                                                                                  {"headline": "Code.", "why": "I still write code in Python and review the work."}], "close": "I would welcome a talk. Reach me on WhatsApp, my phone is roaming.", "closing": "Kind regards,"}),
            "authors": {"resume": "m", "cover": "m"}, "attempts": [], "audit": {}, "audit_rounds": 0, "audit_refused": False, "quality": {}, "errors": {}, "elapsed_ms": 1}


E.RC.tailor = fake


def write(loc, text="We are hiring a programme manager to own the delivery of our cloud platform and lead the team. " * 5):
    m = asyncio.run(E.generate(E.GenerateReq(jd={"title": "Programme Manager", "company": "acme-works", "location": loc, "text": text}, profile=PROFILE), _user=ME))
    d, out = E.job_dir(ME, m["job_id"]), {}
    for f in m["files"]:
        k = "cover" if f.startswith("cover") else "resume"
        if f.endswith(".docx"):
            with zipfile.ZipFile(os.path.join(d, f)) as z:
                out[k + "_xml"], out[k + "_rel"] = z.read("word/document.xml").decode(), z.read("word/_rels/document.xml.rels").decode()
            out[k] = " ".join(E._docx_text(os.path.join(d, f)).split())
        if f.endswith(".pdf"):
            from pypdf import PdfReader
            r = PdfReader(os.path.join(d, f))
            out[k + "_pdf"] = " ".join(" ".join(p.extract_text() for p in r.pages).split())
            out[k + "_uri"] = [a.get_object()["/A"]["/URI"] for p in r.pages for a in p.get("/Annots") or [] if "/A" in a.get_object()]
    return m, out


m, d = write("Berlin, Germany")
every = " ".join(d[k] for k in ("resume", "cover", "resume_pdf", "cover_pdf"))
ck("*" not in every and "\u2014" not in every and m["cover_shape"] == "ok", "no star, no long dash, in Word and PDF", (m["cover_shape_problems"], every[:300]))
ck(not re.search(r"\b(98|99|73|45|97)\s?%|critical-path|2 hours|on-time", every), "no invented number is left", re.findall(r".{30}\d\d%.{10}", every))
ck("Moved 400 applications" in d["resume"] and "Built the cloud centre and handed it over" in d["resume"] and "Eva leads programmes" in d["resume"], "his own bullets and summary stand where the invented ones were")
ck("Four leaders from the inside." in d["cover"] and "I have delivered programmes since 2001" in d["cover"] and len(re.findall(r"(?<!\d)[1-5]\. ", d["cover"])) >= 5, "his own reason and opening stand where the invented ones were", d["cover"][-900:])
WA = "Best way to reach me: WhatsApp +49 150 0000000, as I travel constantly and my phone is often roaming."
ck(all(WA in d[k] for k in ("resume", "cover", "resume_pdf", "cover_pdf")) and d["cover"].count("WhatsApp") == 1, "the WhatsApp line on both papers, once")
ck('w:highlight w:val="yellow"' in d["cover_xml"] and "w:hyperlink" in d["cover_xml"] and "https://eva.example.org/a%20b.pdf" in d["cover_rel"], "yellow in Word, real links")
ck({"https://eva.example.org/", "https://eva.example.org/a%20b.pdf", "https://eva.example.org/c.jpg"} <= set(d["cover_uri"]) and "https://eva.example.org/" in d["resume_uri"] and "javascript" not in d["cover_rel"] + str(d["cover_uri"]), "real links in the PDF; only https", d["cover_uri"])
ck("Reference letters: Bluebird" in d["cover"] and "Certificates: B.Sc. diploma" in d["cover"] and "Minimum salary: EUR 100,000. Kind regards," in d["cover"] and "Minimum salary" not in d["resume"], "references, certificates, and the minimum salary before the greeting of the letter")
ck("at Acme Works" in d["cover"] and m["whatsapp"] == "+49 150 0000000" and MA._tel(m, "x") == "WhatsApp +49 150 0000000", "the company by its name; the mail carries the same number")
m, d = write("Austin, TX")
ck("WhatsApp +1 302 555 0100" in d["cover"] and "+49 150" not in d["cover"] and "Minimum salary: USD 110,000." in d["cover"], "US: his US number and dollars", d["cover"][:300])
m, d = write("Austin, TX", "This is a contract for 6 months. Contract role, freelance, contractor. We are hiring a programme manager to own the delivery of our platform. " * 4)
ck("Minimum salary: USD 110,000, or the equivalent contract rate." in d["cover"], "a contract says so")
DE = "Wir suchen eine Person, die unsere Projekte leitet und mit dem Team in Berlin arbeitet. Du hast Erfahrung mit der Cloud und Freude an der Arbeit mit den Kunden. " * 5
m, d = write("Berlin, Germany", DE)
ck("Am besten erreichen Sie mich per WhatsApp: +49 150 0000000." in d["cover"] and "Referenzschreiben: Bluebird" in d["cover"] and "Mindestgehalt: 100.000 EUR." in d["cover"], "German papers in German", d["cover"][:400])
ck(X.missing("nothing", X.reach({"whatsapp_eu": "1", "portfolio": "a=https://a.test/"}, "", "en")) == ["his WhatsApp line", "the links 'Full project portfolio'"] and X.reach({}, "") == {}, "a paper without them is stopped; somebody without the section is not touched")
keep = X.missing
X.missing = lambda *a_, **k_: ["his WhatsApp line"]
m, d = write("Berlin, Germany")
X.missing = keep
ck(m["cover_shape"] == "FAILED" and "his WhatsApp line" in m["cover_shape_problems"], "WIRED: a paper without one of them is not sent", m["cover_shape"])
real = open(os.path.join(ROOT, "agent", "userdata", "candidate.md"), encoding="utf-8").read()
from app import usjob  # noqa: E402
r = X.reach(usjob.presence(real, "letter_header"), "US", "en")
ck(r["whatsapp"] == "+1 302 515 7794" and [len(x[1]) for x in r["links"]] == [1, 4, 2] and "130,000" in r["salary"], "his own file: number, portfolio, four references, two certificates, salary", r)
print("test_papers: " + ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
