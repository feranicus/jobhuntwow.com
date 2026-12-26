"""network.py - WHO DO YOU KNOW THERE (2026-12-26). Most jobs are filled through somebody who knows somebody, and the useful ones are people he rarely thinks of.

He uploads the contact list LinkedIn gives him (Settings, Data privacy, Get a copy of your data, Connections). A job at a company where he knows a person says so, with two texts to copy:
a short question to that person, and the note they can simply forward. HE sends them; the site never writes to a friend of his. Kept per account, email addresses of contacts are not stored, one
click deletes everything."""
from __future__ import annotations

import csv
import io
import json
import os
import re
import time

MAX = 30000
_GENERIC = {"deutsche", "german", "global", "international", "first", "united", "general", "digital", "american", "european", "group", "the", "new", "data", "cloud", "health", "north", "south", "bank"}


def _path(owner: str) -> str:
    from . import portfolio
    return os.path.join(os.path.dirname(portfolio.path_for(owner)), "contacts.json")


def parse(text: str) -> list:
    """PURE. LinkedIn's Connections.csv (a note of some lines stands above the header) or any CSV with a name and a company."""
    lines = str(text or "").lstrip("\ufeff").splitlines()
    at = next((i for i, x in enumerate(lines[:40]) if re.search(r"\b(company|firma|unternehmen)\b", x, re.I) and re.search(r"name|vorname", x, re.I)), None)
    if at is None:
        return []
    head = lines[at]
    out, seen = [], set()
    for row in csv.DictReader(io.StringIO("\n".join(lines[at:])), delimiter=";" if head.count(";") > head.count(",") else ","):
        d = {str(k or "").strip().lower(): " ".join(str(v or "").split()) for k, v in row.items() if not isinstance(v, list)}
        g = lambda *ks: next((d[k] for k in ks if d.get(k)), "")  # noqa: E731
        name = " ".join(x for x in (g("first name", "vorname"), g("last name", "nachname")) if x) or g("name", "full name")
        co = g("company", "firma", "unternehmen", "organization")
        if not name or not co or (name, co) in seen:
            continue
        seen.add((name, co))
        url = g("url", "profile url", "profil")
        out.append({"name": name[:90], "company": co[:120], "position": g("position", "title", "job title")[:120], "url": url[:200] if re.match(r"https://([a-z]+\.)?(linkedin|xing)\.com/", url) else "", "since": g("connected on")[:20]})
        if len(out) >= MAX:
            break
    return out


def save(owner: str, people: list) -> int:
    p = _path(owner)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as fh:
        json.dump({"ts": int(time.time()), "people": people}, fh, ensure_ascii=False)
    os.replace(p + ".tmp", p)
    return len(people)


def load(owner: str) -> dict:
    try:
        with open(_path(owner), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        print(json.dumps({"service": "jhw-web", "evt": "contacts_unreadable", "err": type(e).__name__}), flush=True)
        return {"error": "the contact list could not be read"}


def forget(owner: str) -> bool:
    try:
        os.remove(_path(owner))
        return True
    except FileNotFoundError:
        return False


def _toks(company: str) -> list:
    t = re.findall(r"[a-z0-9\u00e4\u00f6\u00fc\u00df]+", str(company or "").lower())
    while len(t) > 1 and t[-1] in ("gmbh", "ag", "se", "inc", "ltd", "llc", "kg", "co", "corp", "corporation", "limited", "plc", "bv", "sa", "sas", "group", "gruppe", "holding", "careers", "jobs", "e", "v", "mbh", "germany", "deutschland", "europe"):
        t.pop()
    return t


def same_company(a: str, b: str) -> bool:
    """PURE. "Acme" and "Acme GmbH" are one; "Deutsche Bank" and "Deutsche Bahn" are not."""
    x, y = sorted((_toks(a), _toks(b)), key=len)
    if not x or not y or len("".join(x)) < 3:
        return False
    return x == y or (y[:len(x)] == x and (len(x) > 1 or (len(x[0]) >= 5 and x[0] not in _GENERIC)))


def at(people: list, company: str) -> list:
    """PURE. His contacts at this company, decision makers first."""
    hit = [p for p in people or [] if same_company(p.get("company", ""), company)]
    lead = re.compile(r"\b(head|director|vp|vice president|chief|c[teiof]o|founder|owner|lead|manager|leiter\w*|gesch\u00e4ftsf\u00fchr\w*|talent|recruit\w*|hr|people)\b", re.I)
    return sorted(hit, key=lambda p: not lead.search(p.get("position", "")))


def texts(person: dict, title: str, company: str, url: str, me: str, lang: str = "en", task: str = "") -> dict:
    """PURE. {ask, forward}. One question that can be answered with yes, and a note that only has to be forwarded."""
    first = (person.get("name") or "").split(" ")[0]
    link = " (%s)" % url if url else ""
    if lang == "de":
        ask = ("Hallo %s,\n\nich hoffe, es geht dir gut. %s sucht gerade: %s%s. Ich m\u00f6chte mich bewerben und vorher sicher sein, dass ich die Aufgabe richtig verstehe.\n\n"
               "Darf ich dir eine kurze Nachricht schicken, die du an die zust\u00e4ndige Person weiterleiten kannst? Danke dir!\n\n%s" % (first, company, title, link, me))
        fwd = ("Guten Tag,\n\n%s war so freundlich, meine Nachricht weiterzugeben. Ich bereite meine Bewerbung als %s bei %s vor%s.\n\n%sH\u00e4tten Sie f\u00fcnf Minuten f\u00fcr ein kurzes Telefonat? Ich habe nur zwei Fragen.\n\nVielen Dank und freundliche Gr\u00fc\u00dfe\n%s"
               % (person.get("name", ""), title, company, link, "Aus der Anzeige lese ich als wichtigste Aufgabe: \"%s\". Ich m\u00f6chte pr\u00fcfen, ob das stimmt. " % task if task else "Ich m\u00f6chte die wichtigste Aufgabe der Position richtig verstehen. ", me))
        return {"ask": ask, "forward": fwd}
    ask = ("Hi %s,\n\nI hope you are well. %s is hiring: %s%s. I want to apply and first make sure that I understand the job correctly.\n\n"
           "May I send you a short note that you could forward to the person in charge? Thank you!\n\n%s" % (first, company, title, link, me))
    fwd = ("Hello,\n\n%s was kind enough to pass this on. I am preparing my application for %s at %s%s.\n\n%sWould you have five minutes for a short call? I only have two questions.\n\nThank you and kind regards\n%s"
           % (person.get("name", ""), title, company, link, "From the posting I take this as the main task: \"%s\". I would like to check that this is right. " % task if task else "I would like to understand the main task of the position correctly. ", me))
    return {"ask": ask, "forward": fwd}
