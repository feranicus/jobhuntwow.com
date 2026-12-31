"""HIS FINISHED PAPERS ARE THE CACHE (31 Dec 2026). The real generate with a counted writer and prepared answers; invented person and companies, no network."""
import asyncio
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP, ME = tempfile.mkdtemp(prefix="jhw_reuse_"), "owner@example.org"
os.environ.update(DATA_DIR=TMP, JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), AUTOPILOT_DB=os.path.join(TMP, "ap.sqlite"), JHW_LESSONS_DB=os.path.join(TMP, "l.sqlite"), EVENTS_LOG=os.path.join(TMP, "e.jsonl"), AUTOPILOT_USERS=ME, JHW_AUTOPILOT="1",
                  SESSION_SECRET="t" * 40, ALERTS_ENABLED="0", ALERT_DELIVERY="0", JHW_EGRESS_LOOKUP="0", JHW_JEVSTEP="0", JHW_TEST="1", JHW_APPROACH_MODEL="0")
os.environ.pop("JHW_REUSE", None)
sys.path[:0] = [os.path.join(ROOT, "backend"), ROOT]
from app import baseline as B, electronic as E, rebuild as RB, resume_consensus as RC, reuse as RU, tracker as T  # noqa: E402
FAILS = []


def ck(c, m, d=""):
    print(("  ok    " if c else "  FAIL  ") + m + (("   %s" % (str(d)[:900],)) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


CASES = [("Oracle exit for a carrier.", "I moved 480 databases from Oracle to PostgreSQL for a telecom carrier with two integrators, one dependency map and one risk register."),
         ("Edge rollout in many countries.", "I ran the rollout of 9500 edge locations with Kubernetes and firewalls, site by site, with one lifecycle and one monitoring for all of them."),
         ("Three companies on one ERP.", "I merged 37 factories of three companies onto Dynamics, with one finance process, one warehouse process and a cutover without a second attempt."),
         ("Security audits passed.", "I prepared 21 audits for ISO and SOC, wrote the controls with the engineers and closed the findings of the auditors before the deadline."),
         ("Presales for large deals.", "I led 64 proofs of concept with sales engineers, from the first discovery call to the signed contract, and wrote the answers to the tenders."),
         ("Cloud landing zone.", "I built 16 landing zones on Azure with pipelines, budgets and identity, and handed them over to the teams that run them today.")]
CV = ("Eva Example\nFrankfurt\n\nEXECUTIVE SUMMARY\n" + "Eva leads programmes from the first line to the go-live and stays until it runs. " * 3 + "\nCORE COMPETENCIES\nCloud\nWORK EXPERIENCE\nProgramme Manager \u00b7 Bluebird GmbH \u00b7 2020 \u2013 Present\n"
      + "".join("\u2022 %s\n" % w for _h, w in CASES) + "Consultant \u00b7 Redfox AG \u00b7 2015 \u2013 2020\n\u2022 Planned the work of 42 engineers in four countries and reported to the board every month.\n\u2022 Bought 88 systems and brought them into service with the suppliers.\n")
PROFILE = "## identity\n- full_name: Eva Example\n\n## contact\n- email: eva@example.org\n- phone: \"+49150000000\"\n- city: Friedberg\n- country: Germany\n\n## cover_letter\n- signature_reason: \"What sets me apart. I finish what I start and I take my team with me.\"\n\n" + " ".join(w for _h, w in CASES) + " project manager delivery programme budget risk stakeholders suppliers"
B.save(ME, "b.pdf", CV)
ASKS = ["You move our databases from Oracle to PostgreSQL and keep the dependency map and the integrators together.", "You own the edge rollout with Kubernetes, firewalls, monitoring and the lifecycle of every location.", "You merge factories onto Dynamics with finance, warehouse and the cutover.",
        "You prepare the audits for ISO and SOC, write controls and close the findings of the auditors.", "You lead proofs of concept, discovery calls and tenders with the sales engineers.", "You build landing zones on Azure with pipelines, budgets and identity."]
WRITER, FRAMES = [], []
ODD = ("falconry", "gardening", "beekeeping", "zeppelin", "origami", "pottery")          # every posting has one word nobody else has


def posting(i, extra=""):
    return ("About us: company number words %s. %s %s We expect experience with budget, risk, stakeholders and suppliers. You report to the board and plan the work of engineers in several countries. Everybody here works remotely, speaks openly, writes short documents, shares knowledge weekly, celebrates results, respects holidays, supports parents, offers training and answers questions quickly. %s" % (
        " ".join("filler%s" % chr(97 + (i * 7 + k) % 26) * 2 for k in range(12)), ASKS[i % 6], ASKS[(i + 1) % 6], extra)) + " Love for %s in our QX%d club is welcome." % (ODD[i % 6], i % 6)


async def writer(ptxt, jd_, **kw):
    """What the models do: true facts, and sentences that speak to this one employer."""
    WRITER.append(jd_["company"])
    i = int(jd_["company"].split()[-1])
    cs = [CASES[(i + k) % 6] for k in range(4)]
    rs = [{"headline": "What sets me apart.", "why": "I finish what I start and I take my team with me."}] + [{"headline": h, "why": w + (" That maps to your need for %s." % ODD[i % 6] if k == 0 else " I know the QX%d rules well." % (i % 6) if k == 1 else " My %s work helped." % ODD[i % 6] if k == 2 else "")} for k, (h, w) in enumerate(cs)]
    return {"resume": {"headline": "Programme Manager | Cloud and Databases", "summary": "Programme manager for cloud and database work. Leads teams and suppliers to the go-live. Ready for %s work." % ODD[i % 6], "highlights": [w for _h, w in cs[:4]], "skills": ["Risk", "Budget", "Kubernetes", "PostgreSQL", "Azure", ODD[i % 6].title(), "Suppliers"],
                       "experience": [{"title": "Programme Manager", "company": "Bluebird GmbH", "dates": "2020 \u2013 Present", "bullets": [w for _h, w in cs]}, {"title": "Consultant", "company": "Redfox AG", "dates": "2015 \u2013 2020", "bullets": ["Planned the work of 42 engineers in four countries and reported to the board every month."]}],
                       "earlier": [], "all_employers": ["Bluebird GmbH", "Redfox AG"]},
            "cover": RC.normalise_cover({"salutation": "Hiring Team", "opening": "Moving databases is work I have led.", "reasons": rs, "close": "I would welcome a talk about the first months.", "closing": "Kind regards,"}),
            "authors": {"resume": "m", "cover": "m"}, "attempts": [], "audit": {}, "audit_rounds": 0, "audit_refused": False, "quality": {}, "errors": {}, "elapsed_ms": 1}


E.RC.tailor = writer
from app import llm  # noqa: E402


async def small(role, m, **k):
    FRAMES.append(m)
    return json.dumps({"opening": "Moving your databases without a second attempt is the kind of work I have led before.", "close": "I would welcome a conversation about the cutover plan."})


llm.complete = small
WHY, _take = [], RU.take


async def noted(*a, **k):
    r = await _take(*a, **k)
    WHY.append(r[1])
    return r


RU.take = noted


def make(i, title="Senior Project Manager", loc="Berlin, Germany", company=None, text=None, **k):
    m = asyncio.run(E.generate(E.GenerateReq(jd={"title": title, "company": company or "Company %d" % i, "location": loc, "text": text or posting(i)}, profile=PROFILE, **k), _user=ME))
    with open(os.path.join(E.job_dir(ME, m["job_id"]), "tailored.json"), encoding="utf-8") as fh:
        return m, json.load(fh)


print("[1] a small bank writes new, a full bank reuses")
for n in range(24):
    m, t = make(n, title=["Senior Project Manager", "IT Project Manager", "Programme Manager"][n % 3], fresh=n >= 19)
ck(len(WRITER) == 24 and not m.get("reused"), "the first papers are written by the models, and so is everything he asks to be new", (len(WRITER), m.get("reused")))
bank = RU.load(E.user_dir(ME), RU._texts(ME))
ck(len(bank) == 24 and all(e["jw"] for e in bank), "every finished pair is in the bank, with its posting", len(bank))
n0 = len(WRITER)
m, t = make(101, title="Senior Project Manager", text=posting(0) + " Please stay calm.")
ck(len(WRITER) == n0 and m["reused"] and len(m["reused"]["reasons_from"]) == 4, "a similar job: no writer is called", (len(WRITER) - n0, m.get("reused"), WHY[-1]))
ck(len(FRAMES) == 1, "one small call writes the two sentences for this employer", len(FRAMES))
sent = json.dumps([t["resume"], t["cover"]], ensure_ascii=False)
ck(m["cover_shape"] == "ok" and [f for f in m["files"] if f.endswith(".pdf")] and len(t["cover"]["reasons"]) == 5 and t["cover"]["reasons"][0]["headline"] == "What sets me apart.", "finished papers in his layout, his fixed statement first", (m["cover_shape_problems"], t["cover"]["reasons"]))
bad = [w for w in ODD[1:] + ("your need", "QX1", "QX2", "QX3", "QX4", "QX5") if w in sent.lower() or w in sent]
ck(not bad, "nothing that was written for another employer, not even a short name in capitals", bad)
hs = [r["headline"] for r in t["cover"]["reasons"][1:]]
ck(len(set(hs)) == 4 and "Oracle exit for a carrier." in hs[:2], "four different cases, the one the posting asks for in front", hs)
ck("Moving your databases" in t["cover"]["opening"] and "Company 101" in json.dumps(t["cover"]["application"]), "opening and header are for this employer", t["cover"]["opening"])
ck([x["company"] for x in t["resume"]["experience"]] == ["Bluebird GmbH", "Redfox AG"] and all(len(x["bullets"]) >= 1 for x in t["resume"]["experience"]) and m["baseline_roles"] == 2, "his roles, by the same code as always")

print("[2] when it does not fit, a writer writes")
for name, kw in (("another field", dict(title="Head of Marketing", text="We sell perfume and handbags. " + "Fashion campaigns with influencers, runway shows, boutiques, fragrance launches, magazines, celebrities, stylists, photographers, luxury retail windows, seasonal collections and glossy catalogues worldwide. " * 3)),
                 ("papers for the USA", dict(loc="Austin, TX")), ("German", dict(text="Wir suchen eine Person, die unsere Projekte leitet und mit dem Team in Berlin arbeitet. Du hast Erfahrung mit der Cloud und Freude an der Arbeit mit den Kunden. " * 5)),
                 ("he pressed Write new ones", dict(fresh=True)), ("he added facts for this job", dict(answers={"Which ERP?": "Dynamics"}))):
    n0 = len(WRITER)
    m2, _t = make(6, **kw)
    ck(len(WRITER) == n0 + 1 and not m2["reused"], name, m2.get("reused"))
os.environ["JHW_REUSE"] = "0"
n0 = len(WRITER)
make(6)
os.environ.pop("JHW_REUSE")
ck(len(WRITER) == n0 + 1, "the switch")

print("[3] the same job again, because only the layout changed: no model at all")
old = m
n0, f0 = len(WRITER), len(FRAMES)
m3, t3 = make(101, text=posting(0) + " Please stay calm.", job_id=old["job_id"])
ck((len(WRITER), len(FRAMES)) == (n0, f0) and m3["reused"]["same"] and t3["cover"]["reasons"] == t["cover"]["reasons"] and t3["cover"]["opening"] == t["cover"]["opening"], "word for word, for nothing", (len(WRITER) - n0, len(FRAMES) - f0, m3.get("reused")))
m4, _t = make(101, company="Company 77", text=posting(0) + " Please stay calm.", job_id=old["job_id"])
ck(not (m4["reused"] or {}).get("same"), "another employer behind the same card is not the same job", m4.get("reused"))
ck(not any(e["id"] == old["job_id"] for e in RU.load(E.user_dir(ME), RU._texts(ME)) if not e["copy"]), "a copy is no source for the next one")

firsts = sum(1 for e in RU.load(E.user_dir(ME), RU._texts(ME)) if not e["copy"] and len(e["jw"]) >= 40 and e["lang"] == "en" and e["country"] == "")
m5, _t = make(102, text=posting(0) + " Please stay calm.")
ck(m5["reused"]["bank"] == firsts, "only papers written by a model count", (m5["reused"]["bank"], firsts))
ck(m5["reused"] and old["job_id"] not in [m5["reused"]["resume_from"]] + m5["reused"]["reasons_from"], "...also when the copy is the closest of all", m5["reused"])
one = lambda i, why, w: {"id": "e%d" % i, "company": "", "jw": w, "rw": w, "cover": {"reasons": [{}, {"headline": "Case %s." % chr(65 + i), "why": why}]}}  # noqa: E731
FILL = " with the team and the board from the first plan to the last day of work"
pool = [one(0, "I moved 480 databases from Oracle" + FILL, {"oracle"}), one(1, "I brought 480 systems over to Postgres quickly, using scripts, rehearsals, nightly copies, checklists, weekend shifts and patience", {"postgr"}), one(2, "I built landing zones for identity, budgets, pipelines, networks, backups, secrets, logging, tagging, quotas and alerts", {"landin"}),
        one(3, "I prepared auditors, wrote controls, trained engineers, closed findings, renewed certificates, updated policies and answered regulators", {"audito"}), one(4, "I negotiated licences, chose suppliers, compared tenders, signed contracts, planned payments, tracked deliveries and settled disputes", {"suppli"})]
s5 = RU.Scale(pool)
allw = set().union(*(RU.words(e["cover"]["reasons"][1]["why"]) for e in pool))
got = RU.pick_reasons(pool, allw, s5, allw, allw, set())
ck(len(got) == 4 and sum("480" in r["num"] for r in got) == 1, "two reasons about the same 480 databases are one case", [r["headline"] for r in got])
ck(RU.pick_reasons(pool[:4], allw, s5, allw, allw, set()) == [], "...so three cases told in four ways are not enough")
for t_, w_ in (("negotiated licences suppliers tenders contracts", "Case E."), ("landing identity budgets pipelines networks", "Case C.")):
    ck(RU.pick_reasons(pool, allw, s5, allw, allw, RU.words(t_))[0]["headline"] == w_, "the first reason answers the main task: %s" % t_, RU.pick_reasons(pool, allw, s5, allw, allw, RU.words(t_))[0]["headline"])

print("[4] the two sentences")
rs = [{"headline": "Oracle exit."}]


def say(x):
    async def a(_m):
        if isinstance(x, Exception):
            raise x
        return x
    return a


for name, x in (("the model is down", RuntimeError("no")), ("no JSON", "sorry"), ("an invented number", json.dumps({"opening": "I have moved 700 databases for companies like yours before.", "close": "I would welcome a talk with you soon."})), ("a link", json.dumps({"opening": "Moving databases is work I did, see https://x.test now.", "close": "I would welcome a talk with you soon."}))):
    o, c, by = asyncio.run(RU.frame({"title": "PM", "company": "Acme", "text": "Move databases."}, "en", "Move the databases", rs, say(x)))
    ck(by == "code" and "Move the databases" in o and c.endswith("."), "%s: a plain sentence by code" % name, (o, c, by))
ck("In Ihrer Anzeige" in asyncio.run(RU.frame({"title": "PM", "company": "Acme"}, "de", "Leitung der Projekte", rs, say("")))[0], "German in German")
sc = RU.Scale([{"jw": {"zeppel", "budget"}, "rw": {"budget"}}] * 10 + [{"jw": {"budget"}, "rw": {"budget"}}] * 90)
ck(RU.own("I ran the budget. I ran the zeppelin.", {"zeppel", "budget"}, {"budget"}, sc) == "I ran the budget." and RU.own("I ran the zeppelin.", {"zeppel"}, {"budget"}, sc, {"zeppel"}) != "", "a word of the other posting leaves, unless this posting uses it too")

print("[5] his button and the cost report")
seen = {}


async def gen(g, _user=""):
    seen["fresh"] = g.fresh
    raise RuntimeError("enough")
T.record_tailored({"job_id": "20260101-000000-x-aaaaaa", "email": ME, "jd": {"company": "Acme", "title": "PM", "url": ""}}, posting(1) * 3, [])
asyncio.run(RB._rebuild_one(ME, {"job_id": "20260101-000000-x-aaaaaa", "fresh": True}, PROFILE, generate=gen))
a = seen.get("fresh")
asyncio.run(RB._rebuild_one(ME, {"job_id": "20260101-000000-x-aaaaaa"}, PROFILE, generate=gen))
ck(a is True and seen.get("fresh") is False, "'Write new ones' asks for new words, the half-hourly rebuild does not", (a, seen))
src = open(os.path.join(ROOT, "backend", "app", "rebuild.py"), encoding="utf-8").read().split("def redo(", 1)[1].split("\ndef ", 1)[0]
ck('"fresh": True' in src, "...and the button is wired to it")
from app import autopilot as ap  # noqa: E402
g = "2026-12-31 10:00:00  letters       ENTER  it-1  PM - Acme\n2026-12-31 10:02:00  letters       LEFT   it-1  emailed\n"
ck([x[2] for x in ap.graph_intervals(g)] == ["letters"], "the letters have a line of their own in the cost report", ap.graph_intervals(g))
wk = open(os.path.join(ROOT, "agent", "autopilot_worker.py"), encoding="utf-8").read()
ck('"letters", w, item.get("id", "?")' in wk and "_letters(item, post)" in wk, "...and the worker writes it")
print("test_reuse: " + ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
