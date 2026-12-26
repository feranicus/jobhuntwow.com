"""WHERE CAN THIS EMPLOYER BE WRITTEN TO? (2026-12-24, his order). No model.

  1  an address the POSTING gives, best when the words around it speak of applying;
  2  jobs@ and info@ at the employer's OWN domain. The domain is proven, not derived from the name alone: its home page
     has to name the company and the domain has to accept mail (an MX record). No proof, no mail.
jobhw.org decides again before it sends (backend/app/mailapply.py)."""
from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request

ADDR = re.compile(r"[a-z0-9][a-z0-9._%+-]{0,62}@(?:[a-z0-9-]{1,63}\.)+[a-z]{2,24}", re.I)
BAD = re.compile(r"^(no-?_?reply|do-?not-?reply|noreply|mailer|postmaster|abuse|privacy|datenschutz|dataprotection|gdpr|dpo|legal|support|help|security|press|presse|"
                 r"media|billing|sales|accommodation|accessib|disabilit|eeo|webmaster|compliance|fraud)", re.I)
THIRD = re.compile(r"(^|\.)(greenhouse|lever|ashbyhq|myworkday(jobs)?|workable|smartrecruiters|personio|recruitee|teamtailor|bamboohr|breezy|icims|jobvite|rippling|"
                   r"linkedin|indeed|glassdoor|stepstone|xing|arbeitsagentur|jobgether|himalayas|builtin|remoteok|jobicy|google|facebook|twitter|x|instagram|youtube|tiktok|"
                   r"github|apple|cloudflare|gstatic|googleapis|w3|schema|sentry|cookiebot|onetrust|kununu|trustpilot|medium|vimeo|wikipedia|example)\.[a-z.]{2,12}$", re.I)
NEAR = re.compile(r"appl(y|ication)|\bcv\b|resume|resumé|send|bewerb|lebenslauf|unterlagen|schick|kontakt|contact|recruit|career|karriere|talent|\bjobs?\b|\bhr\b|personal", re.I)
LEGAL = re.compile(r"\b(inc|ltd|llc|llp|gmbh|ag|se|sa|sas|plc|bv|nv|co|corp|corporation|company|limited|group|holding|kg|ohg|ug|pvt|private|the|und|and|mbh|oy|ab|as|srl|spa)\b\.?", re.I)
HIDDEN = re.compile(r"\b(confidential|undisclosed|anonym\w*|partner company|jobgether|unser(e)? kunde|our client)\b", re.I)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


# "careers@acme.test (we do not accept applications to this email address)", 26 Dec 2026, Williams Lea: the only address of the posting was for people with a disability
NOT_HERE = re.compile(r"(do(es)? not|don.?t|cannot|can.?t|won.?t|not) (be )?(accept|consider|process|review|read|monitor)\w*[^.]{0,40}(application|cv|resum|email)|not (be )?for applications|"
                      r"accommodation|reasonable adjustment|disabilit|different format|keine bewerbung|nicht f(\u00fc|ue)r bewerbung|bewerbungen? (per|via|an) (diese )?e-?mail[^.]{0,40}(nicht|keine)", re.I)


def from_text(text: str) -> list:
    """PURE. The posting's own addresses, best first."""
    t = html.unescape(str(text or ""))
    t = re.sub(r"\s*[\[({]\s*(?:at|ät)\s*[\])}]\s*", "@", t, flags=re.I)
    t = re.sub(r"\s*[\[({]\s*(?:dot|punkt)\s*[\])}]\s*", ".", t, flags=re.I)
    hits = {}
    for m in ADDR.finditer(t):
        a = m.group(0).lower().rstrip(".")
        if BAD.search(a) or THIRD.search(a.split("@")[1]):
            continue
        if NOT_HERE.search(t[max(0, m.start() - 170):m.end() + 110]):
            hits[a] = -99
            continue
        s = len(NEAR.findall(t[max(0, m.start() - 160):m.end() + 60])) + (3 if re.match(r"jobs?|career|karriere|bewerb|recruit|talent|hr\b|people|personal", a) else 0)
        hits[a] = hits[a] if hits.get(a, 0) < 0 else max(hits.get(a, 0), s)
    return [a for a, s in sorted(hits.items(), key=lambda x: -x[1]) if s > 0][:2]


def words(company: str) -> list:
    return [w for w in re.findall(r"[a-z0-9à-ÿ]+", LEGAL.sub(" ", str(company or "").lower())) if len(w) > 1]


def named(page: str, company: str) -> bool:
    """PURE. Does this home page belong to the company? Its title or first part has to carry the whole name."""
    w = words(company)
    t = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", str(page or "")))).lower()
    if re.search(r"domain (is )?(for sale|parked)|parked domain|buy this domain|domain steht zum verkauf", t[:4000]):
        return False
    head = " ".join(re.findall(r"(?is)<title[^>]*>(.*?)</title>", str(page or ""))).lower() + " " + t[:6000]
    return bool(w) and all(re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(x), head) for x in w[:3])


def workday(url: str, get) -> tuple:
    """(employer, posting text) from Workday's public record. The link says only "wlt"; the record says Williams Lea Limited. ('', '') when it cannot be read."""
    m = re.match(r"https?://([a-z0-9-]+)(\.wd\d+)?\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/?#]+)/job/([^?#]+)", str(url or ""), re.I)
    if not m:
        return "", ""
    try:
        d = json.loads(get("https://%s%s.myworkdayjobs.com/wday/cxs/%s/%s/job/%s" % (m.group(1), m.group(2) or "", m.group(1), m.group(3), m.group(4).strip("/"))) or "{}")
        return re.sub(r"^[A-Z]{0,3}\d+[\s_-]+", "", str((d.get("hiringOrganization") or {}).get("name") or "")).strip(), str((d.get("jobPostingInfo") or {}).get("jobDescription") or "")
    except Exception as e:
        print("[mail] workday record not read: %s" % type(e).__name__, flush=True)
        return "", ""


def guesses(company: str, page: str = "", url: str = "") -> list:
    """PURE. Domains that could be the employer's: links on the posting first, then the name with the usual endings."""
    out = []
    w = words(company)
    if not w or HIDDEN.search(company or ""):
        return []
    slug, dash = "".join(w), "-".join(w)
    for h in [urllib.parse.urlparse(url or "").netloc] + re.findall(r"""href=["']https?://([^/"'?#]+)""", str(page or ""), re.I) + [a.split("@")[1] for a in ADDR.findall(html.unescape(str(page or "")))]:
        h = h.lower().split(":")[0]
        h = h[4:] if h.startswith("www.") else h
        if not h or THIRD.search(h):
            continue
        reg = ".".join(h.split(".")[-3:] if re.search(r"\.(co|com|org)\.[a-z]{2}$", h) else h.split(".")[-2:])
        if (slug[:8] in reg.replace("-", "") or w[0] in reg) and reg not in out:
            out.append(reg)
    for s in dict.fromkeys((slug, dash)):
        for tld in ("com", "de", "io", "ai", "eu", "net", "co"):
            if "%s.%s" % (s, tld) not in out and len(s) > 2:
                out.append("%s.%s" % (s, tld))
    return out[:10]


def fetch(url: str, opener=None) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/dns-json"})
    with (opener or urllib.request.urlopen)(req, timeout=10) as r:
        return r.read(600_000).decode("utf-8", "replace")


def takes_mail(domain: str, get=fetch) -> bool:
    try:
        d = json.loads(get("https://dns.google/resolve?name=%s&type=MX" % urllib.parse.quote(domain)) or "{}")
        return any(int(a.get("type") or 0) == 15 and str(a.get("data") or "").split()[-1:] != ["."] for a in d.get("Answer") or [])
    except Exception:
        return False


def find(company: str, jd: str, page: str = "", url: str = "", get=fetch) -> dict:
    """{to, guessed, why}. Never raises; an empty `to` with a reason when there is nobody to write to."""
    name, text = workday(url, get)
    company, page = name or company, "%s %s" % (page or "", text)
    got = from_text("%s %s" % (jd or "", re.sub(r"<[^>]+>", " ", re.sub(r'href=["\']mailto:([^"\'?]+)', r"> \1 <", str(page or "")))))
    if got:
        return {"to": got[:1], "guessed": False, "why": "the posting gives this address"}
    if HIDDEN.search(company or "") or not words(company):
        return {"to": [], "guessed": True, "why": "the employer's name is hidden"}
    if len("".join(words(company))) < 4:                 # "wlt": three letters are many companies, and a stranger would get his papers
        return {"to": [], "guessed": True, "why": "the company name %r is too short to find its website safely" % company}
    for d in guesses(company, "%s %s" % (page, jd or ""), url):
        try:
            home = get("https://" + d + "/")
        except Exception:
            continue
        if named(home, company) and takes_mail(d, get):
            return {"to": ["jobs@" + d, "info@" + d], "guessed": True, "why": "%s names the company and takes mail" % d}
    return {"to": [], "guessed": True, "why": "no website of this company could be proven"}


def selftest() -> int:
    bad = []

    def ck(c, m, d=""):
        print(("  ok   " if c else "  FAIL ") + m + (("  - %s" % (d,)) if not c else ""))
        if not c:
            bad.append(m)
    t = "Fragen zum Datenschutz: datenschutz@acme.test. Bitte senden Sie Ihre Bewerbung an a.muster [at] acme [dot] test"
    ck(from_text(t) == ["a.muster@acme.test"], "the application address of a posting, also when it is written with [at]", from_text(t))
    ck(from_text("For accommodations contact accommodations@acme.test") == [] and from_text("Mail us: jobs@boards.greenhouse.io") == [], "never the accommodation desk, never the ATS")
    pages = {"https://acmerobotics.com/": "<title>Acme Robotics</title> This domain is for sale", "https://acmerobotics.de/": "<title>Acme Robotics - Home</title>",
             "https://dns.google/resolve?name=acmerobotics.de&type=MX": '{"Answer":[{"type":15,"data":"10 mx.acme.test."}]}'}
    r = find("Acme Robotics GmbH", "We are hiring.", get=lambda u: pages[u])
    ck(r["to"] == ["jobs@acmerobotics.de", "info@acmerobotics.de"] and r["guessed"], "the domain whose home page names the company, not the one for sale", r)
    ck(find("Acme Robotics GmbH", "x", get=lambda u: pages["https://acmerobotics.de/"] if "dns" not in u else "{}")["to"] == [], "no MX record, no mail")
    ck(find("jobgether", "x", get=lambda u: 1 / 0)["to"] == [], "a hidden employer is never guessed")
    WL = ("If you have a disability and would prefer to apply in a different format please contact us at <a href=\"mailto:careersatwl@acmelea.test\">careersatwl@acmelea.test</a>"
          "(we do not accept applications to this email address).")
    ck(from_text(WL) == [] and from_text("Send your application to jobs@acmelea.test. " + "x " * 120 + WL) == ["jobs@acmelea.test"], "an address that refuses applications is never used, another one is", from_text(WL))
    cxs = {"https://wlt.wd3.myworkdayjobs.com/wday/cxs/wlt/c/job/UK/IM_R1": json.dumps({"jobPostingInfo": {"jobDescription": WL}, "hiringOrganization": {"name": "Acme Lea Limited"}}),
           "https://acmelea.test/": "<title>Acme Lea</title>", "https://dns.google/resolve?name=acmelea.test&type=MX": '{"Answer":[{"type":15,"data":"10 mx.acmelea.test."}]}'}
    r = find("wlt", "x", url="https://wlt.wd3.myworkdayjobs.com/c/job/UK/IM_R1", get=lambda u: cxs[u])
    ck(r["to"] == ["jobs@acmelea.test", "info@acmelea.test"] and r["guessed"], "Workday: the employer's real name, his own domain, not the refused address", r)
    ck(find("wlt", "x", get=lambda u: "<title>wlt</title>")["to"] == [], "three letters are not a company")
    print("employer mail selftest: %d check(s) failed" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(selftest())
