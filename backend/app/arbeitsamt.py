"""arbeitsamt.py - HIS LIST FOR THE AGENTUR FUER ARBEIT (31 Dec 2026, his order: "a good pdf report ... only position name and company and when it was sent and in which status ... all this report must be in German").

One PDF in German, his account only. It is a statement to an authority, so it says only what the records show:
  * a job stands in it when its form was sent, when he marked it as applied, or when at least one email left; a card that only has documents does not;
  * emails that came back are not counted; the same position at the same company stands once;
  * "Absage" only when the employer said no (a mail, or his own note); a job he or a rule dropped after sending is "Nicht weiterverfolgt";
  * the title of a position stays as in the posting, or nobody could find it again."""
from __future__ import annotations

import io
import re
import time
import unicodedata
from xml.sax.saxutils import escape

STATUS = {"tailored": "Beworben", "applied": "Beworben", "hr_screen": "Gespr\u00e4ch mit der Personalabteilung", "tech": "Fachgespr\u00e4ch", "task": "Aufgabe / Pr\u00e4sentation", "manager": "Gespr\u00e4ch mit dem Vorgesetzten",
          "final": "Letzte Auswahlrunde", "offer": "Angebot erhalten", "negotiation": "Vertragsverhandlung", "signed": "Vertrag unterschrieben", "rejected": "Nicht weiterverfolgt"}
ORDER = list(STATUS)
ABSAGE = "Absage"
TALKS = ("hr_screen", "tech", "task", "manager", "final")
_NO = re.compile(r"\babsage\b|employer (has )?(rejected|declined|said no)|(they|company|firma|recruiter|hr) (has |have )?(rejected|declined)|rejected me|rejection (mail|email|letter)", re.I)
_LOOKS = str.maketrans("\u0410\u0412\u0415\u041a\u041c\u041d\u041e\u0420\u0421\u0422\u0425\u0430\u0435\u043e\u0440\u0441\u0445\u2010\u2011\u2212", "ABEKMHOPCTXaeopcx---")


def plain(s: str) -> str:
    """Text the standard PDF font can print: umlauts stay, other letters lose their accent."""
    out = []
    for ch in unicodedata.normalize("NFC", " ".join(str(s or "").translate(_LOOKS).split())):
        try:
            ch.encode("cp1252")
            out.append(ch)
        except UnicodeEncodeError:
            out.append(unicodedata.normalize("NFKD", ch).encode("cp1252", "ignore").decode("cp1252"))
    return " ".join("".join(out).split())


def day(ts: float) -> str:
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        return datetime.fromtimestamp(ts, ZoneInfo("Europe/Berlin")).strftime("%d.%m.%Y")
    except Exception:
        return time.strftime("%d.%m.%Y", time.gmtime(ts))


def rows(cards: list, mails: dict, noes: set, clicked: dict, since: float = 0) -> list:
    """PURE. cards: tracker rows. mails: {job_id: [when an email left, one per address]}. noes: job ids with a rejection by the employer. clicked: {job_id: when it became "applied"}.
    -> [{ts, about, company, title, mails, stage, status}] newest first."""
    from .tracker import canon_stage
    out: dict = {}
    for r in cards or []:
        jid, st, ms = r.get("job_id") or "", canon_stage(r.get("stage") or "tailored") or "tailored", mails.get(r.get("job_id") or "") or []
        sent = float(r.get("sent_ts") or 0)
        if not sent and not ms and st in ("tailored", "rejected"):
            continue
        ts = min([x for x in [sent, clicked.get(jid) or 0] + list(ms) if x] or [0])
        about, ts = not ts, ts or float(r.get("created_ts") or 0)
        no = st == "rejected" and (jid in noes or bool(_NO.search(str(r.get("note") or ""))))
        one = {"ts": ts, "about": about, "company": plain(r.get("employer")) or "(nicht genannt)", "title": plain(r.get("title")) or "(nicht genannt)", "mails": len(ms), "stage": st, "status": ABSAGE if no else STATUS[st]}
        key = (one["company"].lower(), re.sub(r"\W+", " ", one["title"].lower()).strip())
        old = out.get(key)
        if old:                                              # the same position twice is one application: the first date, the furthest status
            live = [x for x in (old, one) if x["stage"] != "rejected"] or [old, one]
            best = max(live, key=lambda x: ORDER.index(x["stage"]))
            one = dict(best, ts=min(old["ts"], one["ts"]), about=old["about"] and one["about"], mails=old["mails"] + one["mails"])
        out[key] = one
    return sorted((x for x in out.values() if x["ts"] >= since), key=lambda x: (-x["ts"], x["company"].lower()))


def collect(owner: str, since: float = 0) -> list:
    from . import autopilot as AP, mailapply as MA, tracker as T
    owner = str(owner or "").strip().lower()
    mails: dict = {}
    clicked: dict = {}
    with AP._lock, AP._con() as c:
        MA._table(c)
        for r in c.execute("SELECT i.job_id, m.ts, m.rcpt FROM mail_apply m JOIN items i ON i.id=m.item WHERE m.state='sent' AND LOWER(i.owner)=? AND i.job_id<>''", (owner,)):
            mails.setdefault(r["job_id"], []).extend([r["ts"]] * len([a for a in r["rcpt"].split(",") if a.strip()]))
        for r in c.execute("SELECT i.job_id, m.ts FROM mail_people m JOIN items i ON i.id=m.item WHERE m.state='sent' AND LOWER(i.owner)=? AND i.job_id<>''", (owner,)):
            mails.setdefault(r["job_id"], []).append(r["ts"])
        for r in c.execute("SELECT i.job_id, MIN(e.ts) t FROM events e JOIN items i ON i.id=e.item WHERE e.line LIKE 'APPLIED%' AND LOWER(i.owner)=? AND i.job_id<>'' GROUP BY i.job_id", (owner,)):
            clicked[r["job_id"]] = r["t"]
    with T._conn() as c:
        noes = {r[0] for r in c.execute("SELECT DISTINCT job_id FROM mails WHERE kind='rejection' AND job_id<>''")}
    return rows([r for r in T.rows(limit=20000) if str(r.get("email") or "").strip().lower() == owner], mails, noes, clicked, since)


def name_of(owner: str) -> str:
    try:
        from . import electronic as EL, rebuild as RB
        return plain(EL._basics(RB.profile_for(owner)).get("name"))
    except Exception as e:
        print('{"service": "jhw-web", "evt": "arbeitsamt_name", "err": "%s"}' % type(e).__name__, flush=True)
        return ""


def pdf(items: list, name: str, now: float, since: float = 0) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    B, N = "Helvetica-Bold", "Helvetica"
    h1 = ParagraphStyle("h1", fontName=B, fontSize=16, leading=20, spaceAfter=2)
    p = ParagraphStyle("p", fontName=N, fontSize=10, leading=14)
    cell, head = ParagraphStyle("c", fontName=N, fontSize=8.5, leading=10.5), ParagraphStyle("h", fontName=B, fontSize=8.5, leading=10.5)
    say = lambda t, s=p: Paragraph(escape(t), s)  # noqa: E731
    first = min((x["ts"] for x in items), default=now)
    n = lambda f: sum(1 for x in items if f(x))  # noqa: E731
    facts = [("Name", name or "_" * 34), ("Kundennummer", "_" * 34), ("Zeitraum", "%s bis %s" % (day(max(first, since)), day(now))), ("Bewerbungen", "%d bei %d Firmen" % (len(items), len({x["company"].lower() for x in items}))),
             ("E-Mails mit Lebenslauf", str(sum(x["mails"] for x in items))), ("Im Gespr\u00e4ch", str(n(lambda x: x["stage"] in TALKS))), ("Angebote", str(n(lambda x: x["stage"] in ("offer", "negotiation", "signed")))),
             ("Absagen", str(n(lambda x: x["status"] == ABSAGE)))]
    top = Table([[say(k), Paragraph("<b>%s</b>" % escape(v), p)] for k, v in facts], colWidths=[48 * mm, 126 * mm], hAlign="LEFT")
    top.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("LEFTPADDING", (0, 0), (0, -1), 0)]))
    data = [[say(x, head) for x in ("Nr.", "Gesendet am", "Firma", "Position", "E-Mails", "Status")]]
    for i, x in enumerate(items, 1):
        data.append([say(str(i), cell), say(("ca. " if x["about"] else "") + day(x["ts"]), cell), say(x["company"][:80], cell), say(x["title"][:160], cell), say(str(x["mails"]), cell), say(x["status"], cell)])
    t = Table(data, colWidths=[9 * mm, 23 * mm, 40 * mm, 60 * mm, 14 * mm, 28 * mm], repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8edf5")), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b8c2d3")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]))
    note = "E-Mails: Zahl der E-Mails mit Lebenslauf und Anschreiben an diese Firma, zus\u00e4tzlich zum Online-Formular oder an dessen Stelle. Nicht zustellbare E-Mails sind nicht mitgez\u00e4hlt. " \
           "Nicht weiterverfolgt: nach der Bewerbung beendet, ohne Absage der Firma. Die Stellentitel stehen so in der Liste, wie die Firma sie ver\u00f6ffentlicht hat."
    end = [Spacer(1, 6 * mm), say(note, ParagraphStyle("n", parent=p, fontSize=8, leading=10.5)), Spacer(1, 14 * mm), say("_" * 34 + "        " + "_" * 34), say("Ort, Datum".ljust(78, "\u00a0") + "Unterschrift", ParagraphStyle("s", parent=p, fontSize=8))]

    def foot(cv, doc):
        cv.setFont(N, 8)
        cv.drawString(18 * mm, 10 * mm, "Nachweis der Bewerbungen%s, Stand %s" % (" - " + name if name else "", day(now)))
        cv.drawRightString(A4[0] - 18 * mm, 10 * mm, "Seite %d" % doc.page)
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm, title="Nachweis der Bewerbungen", author=name, lang="de").build(
        [say("Nachweis der Bewerbungen", h1), say("Zur Vorlage bei der Agentur f\u00fcr Arbeit"), Spacer(1, 4 * mm), top, Spacer(1, 5 * mm)] + ([t] if items else [say("In diesem Zeitraum gibt es keine Bewerbungen.")]) + [KeepTogether(end)], onFirstPage=foot, onLaterPages=foot)
    return buf.getvalue()


def report(owner: str, days: int = 0, now=None) -> bytes:
    now = now or time.time()
    since = now - days * 86400 if days else 0
    return pdf(collect(owner, since), name_of(owner), now, since)
