"""people_mail.py - WHO DECIDES THERE? (2026-12-26, his order: "the smart one does not climb the mountain, he walks around it")

When a form cannot be sent, the application goes to the company's general address and to three people: the VP or Head of the field, the Head of HR in that
country, and the Director or manager who would be the boss. This file only FINDS them; jobhw.org decides again and sends (backend/app/mailapply.py).
  * An X-ray search over public search results (site:linkedin.com/in, in German-speaking countries also site:xing.com). No page of LinkedIn or XING is opened, nobody
    signs in, and only name, role and the link of the result are kept: what is needed to write one business letter.
  * CODE reads the results and sorts them by role; one model (DeepSeek) only picks a NUMBER out of the list of that role. It cannot add a person.
  * A person counts only when the result names this company as the present employer ("former", "ex-" is out).
  * The address is a guess: the pattern seen at this company first, then the usual ones. jobhw.org sends to one and takes the next only when it comes back."""
from __future__ import annotations

import html
import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
HR = re.compile(r"\b(hr|human resources|human capital|people|talent|recruit\w*|personal(leit\w*|abteilung|wesen|chef\w*)?|chro)\b", re.I)
TOP = re.compile(r"\b(s?vp|evp|vice president|head of|head|chief|cto|cio|coo|ciso|cpo|chro|bereichsleit\w+|abteilungsleit\w+|leiter(in)?|gesch\u00e4ftsf\u00fchr\w+|managing director|global head)\b", re.I)
MID = re.compile(r"\b(director|senior manager|manager|team ?lead\w*|teamleit\w+|lead|personalleit\w+)\b", re.I)
NOT_BOSS = re.compile(r"\b((it |technical |senior |junior |associate )*([\w&/-]+ )*(project|program(me)?|product|account|customer success|community|social media|marketing|event|office) managers?|assistant|intern|student|trainee|coordinator|consultant|freelanc\w+|recruiter for)\b", re.I)
# "Senior Program Manager, CTO Office" works FOR the CTO (Microsoft, the live test of 27 Dec 2026: he was taken for the VP)
AT_THE_TOP = re.compile(r"\b(office of the (ceo|cto|cio|coo|ciso|cpo)|(ceo|cto|cio|coo|ciso|cpo|chief \w+ officer)('s)? (office|staff|org\w*|team)|chief of staff|(assistant|advisor|adviser|reporting|referent\w*) (to|of|der|des) (the )?(s?vp|evp|vice president|ceo|cto|cio|coo|head))\b", re.I)
PAST = re.compile(r"\b(former(ly)?|ex-|previously|past|ehemalig\w*|bis 20\d\d|retired|alumni|seeking|open to work)\b", re.I)
FIELDS = ((r"pre-?sales|sales engineer|solutions? engineer|bid", ("Presales", "Solutions Engineering", "Sales")), (r"security|cyber|iam|soc\b", ("Security", "Information Security", "IT")),
          (r"\bai\b|machine learning|data|automation", ("AI", "Data", "Technology")), (r"cloud|infrastructure|network|datacent|data cent|devops|platform", ("Infrastructure", "Cloud", "IT")),
          (r"innovation|transformation|digital", ("Digital", "Transformation", "Innovation")), (r"project|program|projekt|pmo|delivery|implementation|onboarding", ("Delivery", "PMO", "Operations")))
DACH = re.compile(r"\b(germany|deutschland|austria|\u00f6sterreich|switzerland|schweiz|berlin|munich|m\u00fcnchen|hamburg|frankfurt|cologne|k\u00f6ln|stuttgart|d\u00fcsseldorf|vienna|wien|z\u00fcrich|zurich)\b|\(m/w/d\)|\(w/m/d\)", re.I)
UML = {"\u00e4": "ae", "\u00f6": "oe", "\u00fc": "ue", "\u00df": "ss", "\u00f8": "o", "\u0142": "l", "\u00e6": "ae"}


def field(title: str) -> tuple:
    return next((v for rx, v in FIELDS if re.search(rx, title or "", re.I)), ("Operations", "Technology", "IT"))


def queries(company: str, title: str, country: str, domain: str) -> dict:
    """PURE. The four searches."""
    who = "(site:linkedin.com/in OR site:xing.com/profile)" if DACH.search("%s %s" % (country, title)) else "site:linkedin.com/in"
    f = " OR ".join('"%s"' % x for x in field(title))
    return {"VP": '%s "%s" ("VP" OR "Vice President" OR "Head of") (%s)' % (who, company, f),
            "HR": '%s "%s" ("Head of HR" OR "HR Director" OR "Head of People" OR "Head of Talent" OR "Personalleiter") %s' % (who, company, country or ""),
            "MANAGER": '%s "%s" ("Director" OR "Manager") (%s)' % (who, company, f),
            "ADDRESS": '"@%s" email' % domain}


def ddg_rows(page: str) -> list:
    """PURE. [(title, url, text)] of DuckDuckGo's plain page."""
    out = []
    for m in re.finditer(r'(?s)<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]+class="result__a"|\Z)', str(page or "")):
        u = html.unescape(m.group(1))
        q = urllib.parse.parse_qs(urllib.parse.urlparse(u).query).get("uddg")
        clean = lambda s: " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())  # noqa: E731
        sn = re.search(r'(?s)class="result__snippet"[^>]*>(.*?)</a>', m.group(3))
        out.append((clean(m.group(2)), q[0] if q else u, clean(sn.group(1)) if sn else ""))
    return out


def search(q: str, opener=None) -> list:
    """Brave's search service when he has a key for it (BRAVE_SEARCH_KEY), else DuckDuckGo's plain page. Raises when the answer is not a result page."""
    go = opener or urllib.request.urlopen
    key = os.getenv("BRAVE_SEARCH_KEY", "").strip()
    if key:
        req = urllib.request.Request("https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({"q": q, "count": 15}), headers={"X-Subscription-Token": key, "Accept": "application/json"})
        with go(req, timeout=20) as r:
            d = json.loads(r.read(2_000_000).decode("utf-8", "replace") or "{}")
        return [(re.sub(r"<[^>]+>", "", html.unescape(x.get("title") or "")), x.get("url") or "", re.sub(r"<[^>]+>", "", html.unescape(x.get("description") or ""))) for x in (d.get("web") or {}).get("results") or []]
    req = urllib.request.Request("https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": q}), headers={"User-Agent": UA})
    with go(req, timeout=20) as r:
        body = r.read(1_500_000).decode("utf-8", "replace")
    if "result__a" not in body and not re.search(r"no-results|No results", body):
        raise RuntimeError("the search engine did not answer this server")
    return ddg_rows(body)


def person(row: tuple, company: str) -> dict:
    """PURE. One search result -> {name, role, source}, or {} when it is not a present employee of this company."""
    title, url, text = row
    if not re.search(r"linkedin\.com/in/|xing\.com/profile/", url or ""):
        return {}
    head = re.sub(r"\s*[|\u2013\u2014-]\s*(LinkedIn|XING)\b.*$", "", title or "", flags=re.I)
    parts = [p.strip() for p in re.split(r"\s+[|\u2013\u2014-]\s+|\s*\|\s*", head) if p.strip()]
    if not parts:
        return {}
    name = re.sub(r"^(dr|prof|dipl\.?-?\w*|ing|mr|ms|mrs)\.?\s+|,.*$|\s*\(.*?\)", "", parts[0], flags=re.I).strip()
    if not re.fullmatch(r"[^\W\d_][\w'\u2019.-]*(\s+[^\W\d_][\w'\u2019.-]*){1,3}", name) or HR.search(name) or TOP.search(name) or MID.search(name):
        return {}
    co = re.escape(re.sub(r"\s+(gmbh|ag|inc|llc|ltd|limited|se|plc|corp)\.?.*$", "", company.strip(), flags=re.I))
    rest, body = " - ".join(parts[1:]), "%s . %s" % (" - ".join(parts[1:]), text or "")
    m = re.search(r"\b%s\b" % co, body, re.I)
    if not m or PAST.search(body[max(0, m.start() - 45):m.end() + 12]):
        return {}
    role = re.sub(r"\s*(\bat\b|@|\bbei\b|[-,|])\s*%s\b.*$" % co, "", rest, flags=re.I).strip(" -,|")
    if not role or re.fullmatch(co, role, re.I):                    # "Jane Roe - Acme | LinkedIn": the role stands in the text
        r = re.search(r"([A-Z][^.\u00b7|]{3,60}?)\s+(?:at|@|bei)\s+%s\b" % co, text or "", re.I)
        role = r.group(1).strip() if r else ""
    return {"name": name, "role": role[:90], "source": url.split("?")[0], "text": (text or "")[:220]} if role else {}


def slot_of(role: str) -> str:
    """PURE. Which of the three letters is for this role?"""
    role = AT_THE_TOP.sub(" ", role)
    if HR.search(role):
        return "HR" if TOP.search(role) or MID.search(role) else ""
    if NOT_BOSS.search(role) and not TOP.search(role):
        return ""
    return "VP" if TOP.search(role) else "MANAGER" if MID.search(role) else ""


def fold(s: str) -> str:
    s = "".join(UML.get(c, c) for c in str(s or "").lower())
    return re.sub(r"[^a-z]", "", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode())


SHAPES = (("first.last", "%(f)s.%(l)s"), ("flast", "%(i)s%(l)s"), ("first", "%(f)s"), ("f.last", "%(i)s.%(l)s"), ("firstlast", "%(f)s%(l)s"), ("first_last", "%(f)s_%(l)s"), ("lastf", "%(l)s%(i)s"))


def learned(texts: list, domain: str, names: list) -> str:
    """PURE. The shape of the addresses this company really uses: a dot between two words, or one that fits a person we know."""
    seen: dict = {}
    for a in re.findall(r"([a-z0-9._-]+)@%s\b" % re.escape(domain), " ".join(texts).lower()):
        if re.fullmatch(r"(info|jobs?|careers?|hr|sales|support|press|privacy|contact|hello|office|admin|team|mail|legal|security|billing|kontakt|bewerbung(en)?|noreply|no-reply|datenschutz)", a):
            continue
        k = ("f.last" if re.fullmatch(r"[a-z]\.[a-z-]{3,}", a) else "first.last" if re.fullmatch(r"[a-z-]{2,}\.[a-z-]{2,}", a) else "first_last" if re.fullmatch(r"[a-z]{2,}_[a-z]{2,}", a) else "")
        for n in names:
            w = [fold(x) for x in n.split()]
            k = next((s for s, p in SHAPES if len(w) > 1 and a == p % {"f": w[0], "i": w[0][:1], "l": w[-1]}), k)
        if k:
            seen[k] = seen.get(k, 0) + 1
    return max(seen, key=seen.get) if seen else ""


def addresses(name: str, domain: str, shape: str = "") -> list:
    """PURE. At most three, the likeliest first."""
    w = [fold(x) for x in str(name or "").split()]
    w = [x for x in w if x]
    if len(w) < 2:
        return []
    v = {"f": w[0], "i": w[0][:1], "l": w[-1]}
    order = [p for s, p in SHAPES if s == shape] + [p for s, p in SHAPES if s != shape]
    return list(dict.fromkeys((p % v) + "@" + domain for p in order))[:3]


def find(company: str, domain: str, title: str, country: str = "", look=None, ask=None, pause: float = 2.0, log=print) -> dict:
    """{'people': [{slot, name, role, source, addresses}], 'why': {slot: reason nobody}}. Never raises."""
    qs, rows, why = queries(company, title, country, domain), [], {}
    for k in ("VP", "HR", "MANAGER", "ADDRESS"):
        try:
            rows += [(k, r) for r in (look or search)(qs[k])]
        except Exception as e:
            why[k] = "search failed: %s" % (" ".join(str(e).split())[:90] or type(e).__name__)
            log("[people] %s: %s" % (k, why[k]))
        time.sleep(pause)
    lists: dict = {"VP": [], "HR": [], "MANAGER": []}
    for _k, r in rows:
        p = person(r, company)
        s = slot_of(p["role"]) if p else ""
        if s and p["name"].lower() not in {x["name"].lower() for v in lists.values() for x in v}:
            near = "%s %s" % (p["role"], p["text"])
            p["score"] = 3 * any(re.search(r"\b%s\b" % re.escape(f), p["role"], re.I) for f in field(title)) + 2 * bool(country and re.search(r"\b%s\b" % re.escape(country), near, re.I)) + bool(re.search(r"\bglobal|group\b", near, re.I))
            lists[s].append(p)
    shape = learned([" ".join(r) for _k, r in rows], domain, [p["name"] for v in lists.values() for p in v])
    out = []
    for s, v in lists.items():
        v.sort(key=lambda p: -p["score"])
        v[:] = v[:8]
        if not v:
            why.setdefault(s, "nobody found in public search results")
            continue
        p = v[0]
        if len(v) > 1 and ask is not None:
            try:                                       # the model names a number of THIS list, or nothing
                n = re.search(r"\d+", str(ask("Job: %s at %s, %s. Which ONE of these people most likely %s? Answer with the number only.\n%s" % (
                    title, company, country or "country not known", {"VP": "heads the department this job belongs to", "HR": "heads hiring for that country", "MANAGER": "would be the direct boss"}[s],
                    "\n".join("%d. %s, %s. %s" % (i, x["name"], x["role"], x["text"][:120]) for i, x in enumerate(v, 1))))) or "")
                p = v[int(n.group(0)) - 1] if n and 1 <= int(n.group(0)) <= len(v) else p
            except Exception as e:
                log("[people] the model did not choose (%s), the best match by code is taken" % type(e).__name__)
        out.append({"slot": s, "name": p["name"], "role": p["role"], "source": p["source"], "addresses": addresses(p["name"], domain, shape)})
    why.pop("ADDRESS", None)
    return {"people": [p for p in out if p["addresses"]], "why": {k: v for k, v in why.items() if k not in {p["slot"] for p in out}}, "shape": shape}


def selftest() -> int:
    bad = []

    def ck(c, m, d=""):
        print(("  ok   " if c else "  FAIL ") + m + (("  - %s" % (d,)) if not c else ""))
        if not c:
            bad.append(m)
    L = "https://www.linkedin.com/in/x"
    P = lambda t, s="": person((t, L, s), "Acme Lea")  # noqa: E731
    ck(P("Eva Example - VP Delivery - Acme Lea | LinkedIn")["role"] == "VP Delivery" and P("Dr. Eva Example \u2013 Head of People at Acme Lea | LinkedIn")["name"] == "Eva Example", "name and role out of a result", P("Dr. Eva Example \u2013 Head of People at Acme Lea | LinkedIn"))
    ck(P("Eva Example - Acme Lea | LinkedIn", "Berlin. Director of Operations at Acme Lea. 500+ connections").get("role") == "Director of Operations", "the role out of the text")
    ck(not P("Eva Example - VP Delivery - Other Corp | LinkedIn") and not P("Eva Example - Consultant | LinkedIn", "Former VP Delivery at Acme Lea") and not P("500+ VP Delivery profiles - Acme Lea | LinkedIn")
       and not person(("Eva Example - VP - Acme Lea", "https://blog.test/eva", ""), "Acme Lea"), "another company, a former employee, a list page, another site: nobody")
    for r, s in (("VP Delivery", "VP"), ("Head of PMO", "VP"), ("Chief Technology Officer", "VP"), ("HR Director", "HR"), ("Head of Talent Acquisition", "HR"), ("Personalleiterin", "HR"), ("Director Operations", "MANAGER"), ("Senior Project Manager", ""), ("Recruiter", ""), ("Software Engineer", ""), ("Leiter IT", "VP")):
        ck(slot_of(r) == s, "%s -> %s" % (r, s or "nobody for us"), slot_of(r))
    ck(addresses("J\u00fcrgen M\u00fcller-L\u00fcd", "acme.test")[0] == "juergen.muellerlued@acme.test" and addresses("Eva Example", "acme.test", "flast")[0] == "eexample@acme.test" and addresses("Eva", "acme.test") == [], "addresses, umlauts written out")
    ck(learned(["mail tom.sample@acme.test or info@acme.test"], "acme.test", []) == "first.last" and learned(["tsample@acme.test"], "acme.test", ["Tom Sample"]) == "flast" and learned(["info@acme.test"], "acme.test", []) == "", "the company's own pattern")
    page = '<a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.linkedin.com%2Fin%2Feva">Eva <b>Example</b> - VP Delivery - Acme Lea | LinkedIn</a> <a class="result__snippet" href="x">Berlin &amp; more</a>'
    ck(ddg_rows(page) == [("Eva Example - VP Delivery - Acme Lea | LinkedIn", "https://www.linkedin.com/in/eva", "Berlin & more")], "a result page is read", ddg_rows(page))
    asked = []

    def look(q):
        if "Head of HR" in q:
            return [("Ina Sample - Head of People - Acme Lea | LinkedIn", L, "Germany")]
        if q.startswith('"@'):
            raise RuntimeError("blocked")
        return [("Eva Example - VP Delivery - Acme Lea | LinkedIn", L, ""), ("Tom Test - VP Finance - Acme Lea | LinkedIn", L, ""), ("Ole Muster - Director Operations - Acme Lea | LinkedIn", L, "")]
    r = find("Acme Lea", "acme.test", "Project Manager (m/w/d)", "Germany", look=look, ask=lambda q: asked.append(q) or "7", pause=0, log=lambda t: None)
    ck([(p["slot"], p["name"]) for p in r["people"]] == [("VP", "Eva Example"), ("HR", "Ina Sample"), ("MANAGER", "Ole Muster")], "three people, a number that is not on the list changes nothing", r)
    ck(len(asked) == 1 and re.search(r"xing\.com", queries("A", "PM", "Germany", "a.test")["HR"]) and "xing" not in queries("A", "PM", "France", "a.test")["HR"], "the model is asked only when there is a choice; XING only where it is used")
    r = find("Acme Lea", "acme.test", "PM", look=lambda q: 1 / 0, pause=0, log=lambda t: None)
    ck(r["people"] == [] and set(r["why"]) == {"VP", "HR", "MANAGER"}, "no search, no people, and each says why", r)
    print("people mail selftest: %d check(s) failed" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(selftest())
