"""HIS LIST FOR THE AGENTUR FUER ARBEIT, and why some jobs had no or not all letters (31 Dec 2026). Real functions on a throwaway database, invented people, no network."""
import io
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP, ME = tempfile.mkdtemp(prefix="jhw_aa_"), "owner@example.org"
os.environ.update(DATA_DIR=TMP, JHW_OUT=TMP, JHW_TRACKER_DB=os.path.join(TMP, "t.sqlite"), JHW_LESSONS_DB=os.path.join(TMP, "l.sqlite"), AUTOPILOT_USERS=ME, AUTOPILOT_DB=os.path.join(TMP, "ap.sqlite"),
                  EVENTS_LOG=os.path.join(TMP, "e.jsonl"), GMAIL_SENDER=ME, GMAIL_SA_B64="x", JHW_EGRESS_LOOKUP="0", ALERT_DELIVERY="0", JHW_TEST="1")
sys.path[:0] = [os.path.join(ROOT, "agent", "flows"), os.path.join(ROOT, "backend"), ROOT]
from app import arbeitsamt as AA, autopilot as ap, doclang as DL, mailapply as MA, mailrun as MR, rebuild as RB, tracker as T, truth as TR  # noqa: E402
FAILS, D = [], 86400


def ck(c, m, d=""):
    print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:700]) if d != "" and not c else ""))
    if not c:
        FAILS.append(m)


NOW = 1798700000.0                                            # 31 Dec 2026
print("[1] which applications, which status")
card = lambda i, stage="applied", sent=0, co="Acme", title="PM", **k: dict({"job_id": i, "stage": stage, "sent_ts": sent, "created_ts": NOW - 9 * D, "employer": co, "title": title, "note": ""}, **k)  # noqa: E731
got = AA.rows([card("a", "applied", NOW - 5 * D, "\u00c4rzte GmbH", "Projektleiter (m/w/d) \u2013 IT"), card("b", "tailored", 0, "Beta"), card("c", "tailored", 0, "Gamma"), card("d", "rejected", 0, "Delta"),
               card("e", "rejected", NOW - 3 * D, "Epsilon"), card("f", "rejected", NOW - 3 * D, "Zeta", note="The employer rejected me"), card("g", "hr_screen", NOW - 8 * D, "Eta"),
               card("h", "applied", 0, "Theta"), card("i", "applied", 0, "Iota"), card("k", "applied", NOW - 2 * D, "Eta", "pm "), card("l", "rejected", NOW - 3 * D, "Lambda", note="Low pay: I rejected it"), card("m", "rejected", NOW - 3 * D, "My")],
              {"a": [NOW - 4 * D] * 5, "c": [NOW - D, NOW - 2 * D]}, {"m"}, {"h": NOW - 6 * D})
by = {x["company"]: x for x in got}
ck("Beta" not in by and "Delta" not in by, "a card with documents only, or dropped before anything was sent, is no application", list(by))
ck(by["\u00c4rzte GmbH"]["mails"] == 5 and by["\u00c4rzte GmbH"]["ts"] == NOW - 5 * D and by["\u00c4rzte GmbH"]["status"] == "Beworben", "the form's date, and the emails beside it", by["\u00c4rzte GmbH"])
ck(by["Gamma"]["status"] == "Beworben" and by["Gamma"]["ts"] == NOW - 2 * D and by["Gamma"]["mails"] == 2, "sent by email only is an application from the first email on", by["Gamma"])
ck([by[x]["status"] for x in ("Epsilon", "Zeta", "Lambda", "My")] == ["Nicht weiterverfolgt", "Absage", "Nicht weiterverfolgt", "Absage"], "'Absage' only when the employer said no", [by[x]["status"] for x in ("Epsilon", "Zeta", "Lambda", "My")])
ck(sum(x["company"] == "Eta" for x in got) == 1 and by["Eta"]["status"] == "Gespr\u00e4ch mit der Personalabteilung" and by["Eta"]["ts"] == NOW - 8 * D, "the same position twice is one application, with its furthest status", by["Eta"])
ck(not by["Theta"]["about"] and by["Theta"]["ts"] == NOW - 6 * D and by["Iota"]["about"], "marked by hand: the day of his click; no day known: 'ca.'", (by["Theta"], by["Iota"]))
ck(set(AA.STATUS) == set(T.STAGES), "every column of the board has a German word", set(T.STAGES) ^ set(AA.STATUS))
ck(AA.plain("\u041caternity \u0141\u00f3d\u017a \u201eM\u00fcller\u201c") == "Maternity \u00f3dz \u201eM\u00fcller\u201c", "letters the PDF font does not have never print as boxes", AA.plain("\u041caternity \u0141\u00f3d\u017a \u201eM\u00fcller\u201c"))

print("[2] the real records and the finished PDF")
with ap._lock, ap._con() as c:
    MA._table(c)
    c.execute("INSERT INTO campaigns(id, owner, state, params) VALUES ('c1', ?, 'active', '{}')", (ME,))


def job(i, state="hold", stage="tailored", owner=ME, company=None, title="Program Manager", loc="Berlin, Germany", why="stuck", score='{"rule": "quorum: 2 of 2", "votes": [{"model": "a", "score": 8}]}', mail=()):
    T.record_tailored({"job_id": "j-" + i, "email": owner, "jd": {"company": company or i.title(), "title": title, "url": "https://%s.test/1" % i, "location": loc}}, "posting", ["resume_x.pdf", "cover_letter_x.pdf"])
    with T._conn() as c:
        c.execute("UPDATE applications SET email=?, employer=?, title=?, stage=?, location=? WHERE job_id=?", (owner, company or i.title(), title, stage, loc, "j-" + i))
    with ap._lock, ap._con() as c:
        c.execute("INSERT INTO items(id, campaign, owner, url, title, company, location, state, stage, why, score, job_id, worker, handoff, updated, created, attempts) VALUES (?, 'c1', ?, ?, ?, ?, ?, ?, '', ?, ?, ?, '', 0, 1, 1, 1)",
                  (i, owner, "https://%s.test/1" % i, title, company or i.title(), loc, state, why, score, "j-" + i))
        for slot, rcpt, st, ts, w in mail:
            if slot == "G":
                c.execute("INSERT INTO mail_apply VALUES (?,?,?,?,1,'x',?)", (i, ts, rcpt, "x.test", st))
            else:
                c.execute("INSERT INTO mail_people VALUES (?,?,'Eva Example','Head of PMO','','[\"%s\"]',0,?,?,?,'',?,'{\"name\": \"Me Myself\"}')" % rcpt, (i, slot, rcpt, ts, st, w))


t0 = time.time()
job("one", mail=[("G", "jobs@one.test, info@one.test", "sent", t0 - 2 * D, ""), ("VP", "eva@one.test", "sent", t0 - 2 * D, ""), ("HR", "ina@one.test", "bounced", t0 - 2 * D, "")])
job("two")
job("foreign", owner="other@example.org", mail=[("G", "jobs@foreign.test", "sent", t0, "")])
with T._conn() as c:
    c.execute("UPDATE applications SET stage='applied', sent_ts=? WHERE job_id='j-foreign'", (int(t0),))
r = AA.collect(ME)
ck([(x["company"], x["mails"]) for x in r] == [("One", 3)], "his own applications only; an email that came back does not count", r)
AA.name_of = lambda o: "Eva M\u00fcller"
many = AA.rows([card("n%d" % n, ["applied", "tech", "offer"][n % 3], NOW - n * D, "Firma %d & S\u00f6hne <x>" % n, "Leiter f\u00fcr Gro\u00dfprojekte %d" % n) for n in range(90)], {"n1": [NOW]}, set(), {})
b = AA.pdf(many, "Eva M\u00fcller", NOW)
from pypdf import PdfReader  # noqa: E402
P = PdfReader(io.BytesIO(b))
txt = " ".join(" ".join((p.extract_text() or "").split()) for p in P.pages)
ck(b[:5] == b"%PDF-" and len(P.pages) >= 3 and all("Gesendet am" in (p.extract_text() or "") for p in P.pages[:-1]), "a PDF whose table head stands on every page", len(P.pages))
ck(all(w in txt for w in ("Nachweis der Bewerbungen", "Agentur f\u00fcr Arbeit", "Eva M\u00fcller", "90 bei 90 Firmen", "Firma 7 & S\u00f6hne <x>", "Fachgespr\u00e4ch", "Angebot erhalten", "Seite 1", "Unterschrift")), "German, with the numbers on top", txt[:900])
ck(not any(w in txt for w in ("Applied", "Status:", "sent", "Hiring", "Low pay", "None")), "no English and no inner words")
ck(b"keine Bewerbungen" not in AA.pdf([], "", NOW)[:5] and "gibt es keine Bewerbungen" in " ".join((PdfReader(io.BytesIO(AA.pdf([], "", NOW))).pages[0].extract_text() or "").split()), "an empty period is said, not a broken page")
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app.auth import require_user  # noqa: E402
app = FastAPI()
app.include_router(T.router)
who = [ME]
app.dependency_overrides[require_user] = lambda: who[0]
cl = TestClient(app)
a = cl.get("/api/applications/report/arbeitsagentur")
ck(a.status_code == 200 and a.headers["content-type"] == "application/pdf" and a.content[:5] == b"%PDF-" and cl.get("/api/applications").json()["report"] is True, "his button opens it", (a.status_code, a.headers))
who[0] = "other@example.org"
ck(cl.get("/api/applications/report/arbeitsagentur").status_code == 403 and cl.get("/api/applications").json()["report"] is False, "nobody else has the button or the report")
who[0] = ME
with T._conn() as c:
    for n in range(520):
        c.execute("INSERT INTO applications(job_id, email, employer, title, stage, created_ts) VALUES (?,?,?,?,?,?)", ("z%d" % n, ME, "Z", "t", "rejected" if n < 300 else "tailored", int(t0) - 100 - n))
L = cl.get("/api/applications").json()
ck(sum(x["stage"] == "tailored" for x in L["applications"]) == 222 and sum(x["stage"] == "rejected" for x in L["applications"]) == 250 and L["older_rejected"] == 50, "the board shows every open card, not the newest 500 of all", (len(L["applications"]), L["older_rejected"]))

print("[3] the second letter to the same person goes out when the week is over")
sent = []
MA.documents = lambda o, j: ([("resume_a.pdf", b"%PDF"), ("cover_letter_a.pdf", b"%PDF")], {"language": "en", "jd": {"company": "Acme"}})
mail = lambda raw: sent.append(raw) or "gm-%d" % len(sent)  # noqa: E731
RB.old_papers = lambda o, j: ["made before his baseline resume"] if j == "j-old" else []
late = "had a letter from you in the last 7 days"
job("free", mail=[("VP", "eva@free.test", "skipped", t0 - 8 * D, late)])
job("busy0", mail=[("VP", "eva@busy.test", "sent", t0 - 2 * D, "")])
job("busy", mail=[("VP", "eva@busy.test", "skipped", t0 - 2 * D, late)])
job("gone", state="rejected", mail=[("VP", "eva@gone.test", "skipped", t0 - 8 * D, late)])
job("moved", stage="hr_screen", mail=[("VP", "eva@moved.test", "skipped", t0 - 8 * D, late)])
job("old", mail=[("VP", "eva@old.test", "skipped", t0 - 8 * D, late)])
job("limit", mail=[("VP", "eva@limit.test", "skipped", t0 - 8 * D, "the limit of 5 mails a day is reached")])
job("twin1", mail=[("VP", "eva@twin.test", "skipped", t0 - 9 * D, late)])
job("twin2", mail=[("HR", "eva@twin.test", "skipped", t0 - 8 * D, late)])
job("third", mail=[("VP", "eva@third.test", "skipped", t0 - 8 * D, late)])
with ap._lock, ap._con() as c:
    for n in range(3):
        c.execute("INSERT INTO mail_letters(item, ts, label, rcpt) VALUES ('x', ?, 'l', 'eva@third.test')", (t0 - (9 + n) * D,))
ck(MA.late(t0, mail) == 2 and len(sent) == 2, "one to the person whose week is over, one of two jobs for the same person", len(sent))
with ap._con() as c:
    st = {r["item"]: r["state"] for r in c.execute("SELECT item, state FROM mail_people")}
ck(st["free"] == "sent" and st["twin1"] == "sent" and all(st[i] == "skipped" for i in ("busy", "gone", "moved", "old", "limit", "twin2", "third")), "not: week still running, rejected, already in talks, old CV, a fourth letter", st)
ck(MA.late(t0, mail) == 0, "and not twice")
with ap._con() as c:
    ck(abs(c.execute("SELECT ts FROM mail_people WHERE item='busy'").fetchone()[0] - (t0 - 2 * D)) < 1, "a letter that has to wait is not touched, so its 30 days do not start again")
src = open(os.path.join(ROOT, "backend", "app", "mailwatch.py"), encoding="utf-8").read().split("async def scheduler", 1)[1].split("\ndef ", 1)[0]
ck("_ma.late" in src and "run_once(most=" in src, "the mailbox pass calls it")

print("[4] 'on hold' without a letter says why")
job("nomail", why="stuck")
job("asia", title="Senior Solutions Engineer -APAC", loc="PH")
job("sing", title="Senior Solutions Engineer -APAC", loc="SG")
with ap._lock, ap._con() as c:
    MR._table(c)
    c.execute("INSERT INTO mail_run VALUES ('nomail', ?, 'all-1', 1, 'done', '', 0, 1, 'no address found, the web search did not find the original posting', ?)", (ME, t0))
s = {x["id"]: x for x in ap.status(ME, state="hold")["recent"]}
ck(s["nomail"].get("mail_no", "").startswith("no address found") and "Philippines" in s["asia"].get("mail_no", "") and s["sing"].get("mail_no") == "" and "mail_no" not in s["one"], "the reason stands beside the job", {k: v.get("mail_no") for k, v in s.items()})
ck("Philippines" in ap.may_mail(ap.item_owner("asia")) and ap.may_mail(ap.item_owner("sing")) == "", "no letter for a job in the Philippines; a senior job in Singapore gets its letters (his words, 31 Dec 2026)")
ck(all(MR.OUTAGE.search(x) for x in ("Submit was pressed on the form, so", "its documents are old and could not be redone (x)", "(ttm.com: 9 words in common with the posting)")) and not MR.OUTAGE.search("the web search did not find the original posting"), "what this release repairs may be tried again at once")

print("[5] the letters that could not be written")
ck(DL.salutation("Hallo Team Acme", "de") == "Sehr geehrte Damen und Herren," and DL.salutation("Sehr geehrte Frau Example", "de") == "Sehr geehrte Frau Example," and DL.salutation("Omkar") == "Dear Omkar,", "a German letter greets as his example does")
de = TR.own_german('## cover_letter\n- letter_reasons_de: "Eins. | Das ist der erste Grund. || Zwei. | Das ist der zweite Grund."\n')
ck([x["headline"] for x in de] == ["Eins.", "Zwei."], "his own reasons in German", de)
ix = TR.index("Ich leite Projekte.")
cov = {"opening": "Ich bewerbe mich.", "close": "Danke.", "reasons": [{"headline": "Fest.", "why": "Mein fester Satz steht hier immer genau so."}] + [{"headline": "Grund %d." % n, "why": "Ich leite Projekte mit Ruhe und klarer Planung im Team."} for n in range(3)] + [{"headline": "Ausfallfrei: 99,97 %.", "why": "99,97 % Verf\u00fcgbarkeit erreicht."}]}
import copy  # noqa: E402
bare = copy.deepcopy(cov)
TR.letter(bare, ix, TR.index("Projekt"), {"reasons": [{"headline": "English", "why": "x"}]}, "de")
TR.letter(cov, ix, TR.index("Projekt"), {"reasons": [{"headline": "English", "why": "x"}], "reasons_de": de}, "de")
ck(len(bare["reasons"]) == 4 or not all(r["headline"] for r in bare["reasons"]), "(the fault: an invented German reason left a hole)", bare["reasons"])
ck(len(cov["reasons"]) == 5 and cov["reasons"][4]["headline"] == "Eins.", "now one of his own takes its place, so there are five", cov["reasons"])
real = TR.own_german(open(os.path.join(ROOT, "agent", "userdata", "candidate.md"), encoding="utf-8").read())
ck(len(real) == 4 and all(len(r["why"].split()) >= 6 for r in real), "candidate.md carries four of them", real)

print("[6] the website of a company with another name")
import employer_mail as EM  # noqa: E402
ck(EM.words("Cyderes (cyderes.com)") == ["cyderes"] and EM.words("Acme (UK) Ltd") == ["acme", "uk"], "a web address in brackets is not part of the name", (EM.words("Cyderes (cyderes.com)"), EM.words("Acme (UK) Ltd")))
JD = " ".join("telling%s" % w for w in "alpha bravo charlie delta foxtrot golf hotel india juliet kilo lima mike november oscar papa quebec romeo sierra tango uniform victor whiskey xray yankee zulu".split())
JD = " ".join(w[7:] + "wordy" for w in JD.split()) + " manufacturing publishing workflow editorial royalties"


def door(second):
    def api(path, body):
        if path.endswith("people-search"):
            site = second if body.get("not_model") else "https://otherpress.test/"
            return {"ok": True, "model": "m", "data": {"website": site}, "seen": [{"url": "https://otherpress.test/", "title": "", "text": JD}]}
        return {}
    return api


MX = lambda u: '{"Answer":[{"type":15,"data":"10 mx.x.test."}]}' if "dns.google" in u else ""  # noqa: E731
ck(EM.by_search("Knarf Software", JD, door("https://otherpress.test/x"), MX)[0] == "otherpress.test", "30 words in common and two vendors name it", EM.by_search("Knarf Software", JD, door("https://otherpress.test/x"), MX))
ck(EM.by_search("Knarf Software", JD, door("https://else.test/"), MX)[0] == "", "one model alone is no proof")
ck(EM.by_search("Knarf Software", "short posting about publishing", door("https://otherpress.test/x"), MX)[0] == "", "and few words in common are none either")

px = open(os.path.join(ROOT, "frontend", "src", "pages", "Pipeline.jsx"), encoding="utf-8").read()
ck(">Print report to Arbeitsagentur</a>" in px and "{amt && (" in px and "setAmt(!!(r && r.report))" in px, "the button is on the Pipeline page, for his account")
print("test_arbeitsamt: " + ("ALL OK" if not FAILS else "%d FAILED: %s" % (len(FAILS), FAILS)))
sys.exit(1 if FAILS else 0)
