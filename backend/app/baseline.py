"""baseline.py - HIS BASELINE RESUME, for EVERY job (2026-12-20).

His words: "THIS ALWAYS ALWAYS SHOULD BE MY BASELINE RESUME FOR ALL JOBS ... and based on this TAILOR NEED TO change it
according to other jobs. In your resume my last job is Principal Technical Architect for a position of SAP (Senior)
Project Manager - REALLY?!" The tailor wrote from candidate.md's older, differently-worded history, and the model
was free to rename his roles. Now an account can hold ONE baseline resume (stored here, per account, on the server):

  1. it LEADS the profile every tailor run gets (the Tailor page, the 24/7 worker, the rebuild) - the source of
     truth for claims, structure and emphasis;
  2. CODE puts his roles back after the model: every job title, employer and date range in the EXPERIENCE section
     is the baseline's, in the baseline's order; the model only tailors the wording of the bullets, the summary,
     the headline and the skills. A role the baseline does not have is dropped (it was invented or renamed).

Storage: DATA_DIR/baseline/<sha(owner)>.json {name, text, sha, ts}. Never in git (it carries his contact details).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time


def _dir() -> str:
    try:
        from .settings import DATA_DIR
    except Exception:
        DATA_DIR = os.getenv("DATA_DIR", "/data")
    d = os.path.join(os.getenv("JHW_BASELINE_DIR", "") or os.path.join(str(DATA_DIR), "baseline"))
    os.makedirs(d, exist_ok=True)
    return d


# ONE BASELINE PER COUNTRY (28 Dec 2026, his order): the German one serves Germany, the EU and, with his US company's address and paragraph, the US and Canada; a job in Israel is written from his Israeli one.
VARIANTS = ("IL",)


def _path(owner: str, country: str = "") -> str:
    return os.path.join(_dir(), hashlib.sha256(str(owner or "").strip().lower().encode()).hexdigest()[:24] + (("." + country) if country in VARIANTS else "") + ".json")


def save(owner: str, name: str, text: str, country: str = "") -> dict:
    if country and country not in VARIANTS:
        raise ValueError("no baseline of its own for %r" % country)
    if not country and re.search(r"_(%s)\.\w+$" % "|".join(VARIANTS), str(name or "")):
        raise ValueError("%s is the resume for one country, not the main one" % name)      # 28 Dec 2026: an older server took it for the main one, and Ashdod stood in papers for the EU
    text = str(text or "").strip()
    if len(text) < 800:
        raise ValueError("only %d characters of text could be read - is it a scanned PDF? Upload a text PDF or "
                         "a Word file" % len(text))
    rec = {"name": str(name or "baseline")[:200], "text": text[:60000],
           "sha": hashlib.sha256(text.encode()).hexdigest()[:16], "ts": time.time(),
           "roles": len(parse_roles(text))}
    p = _path(owner, country)
    with open(p + ".part", "w", encoding="utf-8") as f:
        json.dump(rec, f)
    os.replace(p + ".part", p)
    return dict({k: rec[k] for k in ("name", "sha", "ts", "roles")}, country=country)


def get(owner: str, country: str = "") -> dict:
    """The baseline for a job in this country; the main one when the country has none of its own."""
    for c in ([country] if country in VARIANTS else []) + [""]:
        try:
            with open(_path(owner, c), encoding="utf-8") as f:
                return dict(json.load(f), country=c)
        except Exception:
            continue
    return {}


def info(owner: str, country: str = "") -> dict:
    b = get(owner, country)
    if not b:
        return {}
    from . import approach
    return dict({k: b.get(k) for k in ("name", "sha", "ts", "roles")}, gaps=approach.gaps(parse_roles(b.get("text", ""))))


_LETTER = re.compile(r"(?ms)^Dear [^\n]*\n.*?^(?:Kind regards|Best regards|Sincerely|Mit freundlichen Gr\S+)[^\n]*\n[^\n]*\n?")


def cv_text(text: str) -> str:
    """PURE. His baseline WITHOUT the cover letter it opens with (2026-12-20): the v4 file is a letter AND a CV,
    and the writers copied the letter's own lines ('Roles I fit', the passport line) into every letter. The
    letter layout is OURS (his example letters); his facts are the CV. Kept whole if no CV follows the letter."""
    t = str(text or "")
    m = _LETTER.search(t)
    if not m or not re.search(r"(?im)^\s*(EXECUTIVE SUMMARY|WORK EXPERIENCE|EXPERIENCE|BERUFSERFAHRUNG)\s*$", t[m.end():]):
        return t
    head = t[:m.start()]
    # the letter's own header (name, headline, contact, its title line) repeats at the top of the CV
    return t[m.end():].lstrip() if len(head) < 600 else (head + t[m.end():])


def profile_with(owner: str, profile, country: str = "") -> tuple:
    """(profile, sha) - his baseline LEADS the profile; his facts (contact, preferences, projects) follow."""
    b = get(owner, country)
    if not b or not isinstance(profile, (str, type(None))):
        return profile, ""
    facts = str(profile or "")
    cv = cv_text(b["text"])
    if b["text"][:200] in facts or cv[:200] in facts:
        return facts, b["sha"]                                     # already carried (a worker that sent it)
    return ("BASELINE RESUME - HIS OWN, ALWAYS THE SOURCE OF TRUTH (%s). Keep every job title, employer and date "
            "EXACTLY as written here and in this order; tailor only the wording, the emphasis, the summary, the "
            "headline and the order of the skills to the job:\n%s\n\n---\nHIS FACTS (contact, preferences, projects, "
            "screening answers):\n%s" % (b.get("name", "baseline"), cv, facts)), b["sha"]


# ------------------------------------------------------------------------------------------ the roles, by code
_GLYPH = re.compile(r"[\x7f\uf000-\uf8ff•▪●◦]")
_HEAD = re.compile(r"^(?P<title>[^·\n]{3,140}?)\s+·\s+(?P<company>[^·\n]{2,100}?)\s+·\s*(?P<dates>(?:19|20)\d\d\s*[–-]\s*"
                   r"(?:Present|Heute|heute|present|(?:19|20)\d\d))\s*$")


def _section(text: str, start: str, stops) -> str:
    m = re.search(r"(?im)^\s*%s\s*$" % start, text)
    if not m:
        return ""
    rest = text[m.end():]
    ends = [mm.start() for s in stops for mm in [re.search(r"(?im)^\s*%s" % s, rest)] if mm]
    return rest[:min(ends)] if ends else rest


def parse_roles(text: str) -> list:
    """[{title, company, dates, bullets:[...]}] from the WORK EXPERIENCE section, in the baseline's order. PURE."""
    sec = _section(str(text or ""), r"(WORK EXPERIENCE|PROFESSIONAL EXPERIENCE|EXPERIENCE|BERUFSERFAHRUNG)",
                   [r"Earlier career", r"TECHNICAL ENVIRONMENT", r"EDUCATION", r"CERTIFICATIONS", r"LANGUAGES",
                    r"AUSBILDUNG"])
    lines = [l.rstrip() for l in sec.splitlines()]
    # a header can wrap: "Title · Company ·" + "2021 – 2024" -> one line
    merged, i = [], 0
    while i < len(lines):
        l = lines[i].strip()
        if l.endswith("·") and i + 1 < len(lines):
            l = l + " " + lines[i + 1].strip()
            i += 1
        merged.append(l)
        i += 1
    roles, cur, fresh = [], None, False
    for l in merged:
        if not l:
            continue
        m = _HEAD.match(l)
        if m:
            cur = {"title": m.group("title").strip(), "company": m.group("company").strip(),
                   "dates": re.sub(r"\s*[–-]\s*", " - ", m.group("dates").strip()), "bullets": []}
            roles.append(cur)
            fresh = False
            continue
        if cur is None:
            continue
        t = _GLYPH.sub("", l, count=1).strip() if _GLYPH.match(l) else l.strip()
        if _GLYPH.match(l) and not t:
            fresh = True                       # the PDF puts the bullet glyph on its own line
            continue
        if _GLYPH.match(l) or fresh or not cur["bullets"]:
            cur["bullets"].append(t)
        else:
            cur["bullets"][-1] += " " + t      # a wrapped line of the same bullet
        fresh = False
    return roles


def earlier_line(text: str) -> list:
    """The baseline's 'Earlier career (2001 - 2014): A · B · C' -> [{title: 'A'}, ...] for the EARLIER section."""
    m = re.search(r"(?is)Earlier career\s*\(([^)]*)\)\s*:\s*(.+?)(?:\n\s*[A-Z][A-Z ]{6,}\s*\n|$)", str(text or ""))
    if not m:
        return []
    body = re.sub(r"\s+", " ", m.group(2)).replace("value- added", "value-added")
    return [{"title": seg.strip(" ."), "company": ""} for seg in body.split(" · ") if seg.strip(" .")]


def _tok(s: str) -> set:
    return {t for t in re.findall(r"[a-z0-9]+", str(s or "").lower()) if len(t) > 2 and t not in
            {"the", "and", "ltd", "gmbh", "inc", "llc", "group", "senior", "manager", "director"}}


def enforce_roles(experience: list, roles: list) -> tuple:
    """(experience, notes). The baseline's roles, its order, its titles, employers and dates - the model's bullets for
    a role kept when it wrote that role (matched by employer words), the baseline's bullets otherwise. PURE."""
    if not roles:
        return experience, []
    model = [e for e in (experience or []) if isinstance(e, dict)]
    out, notes, used = [], [], set()
    for r in roles:
        best, score = None, 0
        for i, e in enumerate(model):
            if i in used:
                continue
            s = len(_tok(r["company"]) & _tok(e.get("company"))) * 3 + len(_tok(r["title"]) & _tok(e.get("title") or e.get("role")))
            if s > score:
                best, score = i, s
        bullets = r["bullets"]
        if best is not None and score >= 3:
            used.add(best)
            mb = [b for b in (model[best].get("bullets") or model[best].get("highlights") or []) if str(b).strip()]
            if mb:
                bullets = mb
            if (model[best].get("title") or model[best].get("role") or "") != r["title"]:
                notes.append("role title put back from the baseline: '%s' -> '%s'"
                             % (model[best].get("title") or model[best].get("role") or "", r["title"]))
        out.append({"title": r["title"], "company": r["company"], "dates": r["dates"], "bullets": bullets})
    for i, e in enumerate(model):
        if i not in used:
            notes.append("dropped a role the baseline does not have: '%s - %s'" % (e.get("title") or e.get("role") or "",
                                                                                 e.get("company") or ""))
    return out, notes


# ------------------------------------------------------------------ candidate.md, one to one with the baseline
def certifications(text: str) -> list:
    """The baseline's CERTIFICATIONS line(s) -> ['AWS Certified Cloud Practitioner', 'ZEDEDA Certified ...']."""
    sec = _section(str(text or ""), r"CERTIFICATIONS", [r"LANGUAGES", r"EDUCATION", r"TECHNICAL ENVIRONMENT"])
    body = re.sub(r"\s+", " ", sec).strip()
    return [c.strip(" .") for c in body.split(" · ") if c.strip(" .")] if body else []


def _years(dates: str) -> tuple:
    ys = re.findall(r"(?:19|20)\d\d", dates or "")
    cur = bool(re.search(r"(?i)present|heute", dates or ""))
    return (ys[0] if ys else ""), ("" if cur else (ys[1] if len(ys) > 1 else "")), cur


def work_block(roles: list, earlier: list) -> str:
    """candidate.md `## work_experience`, written FROM the baseline - the same roles, titles, employers and years."""
    out = ["## work_experience",
           "# GENERATED from his baseline resume (agent/userdata/baseline_resume.*) by `python ship.py` -",
           "# one to one with it: edit the BASELINE, never this section (baseline.sync_candidate rewrites it)."]
    for i, r in enumerate(roles, 1):
        fy, ty, cur = _years(r["dates"])
        desc = " ".join(r["bullets"]).replace('"', "'")
        out += ["- work_%d:" % i, '    title: "%s"' % r["title"].replace('"', "'"), "    company: %s" % r["company"],
                "    currently_work_here: %s" % ("true" if cur else "false"), "    from_year: %s" % fy,
                '    to_year: "%s"' % ty, "    description: >-"]
        words, line = desc.split(), "     "
        for w in words:
            if len(line) + len(w) + 1 > 112:
                out.append(line)
                line = "     "
            line += " " + w
        if line.strip():
            out.append(line)
    if earlier:
        out.append("- work_earlier: >-")
        out.append("    Earlier career: " + " · ".join(e["title"] for e in earlier))
    return "\n".join(out) + "\n"


def _replace_section(md: str, name: str, block: str) -> str:
    m = re.search(r"(?m)^## %s\s*$" % re.escape(name), md)
    if not m:
        return md.rstrip() + "\n\n" + block
    nxt = re.search(r"(?m)^## [A-Za-z_()]", md[m.end():])
    end = m.end() + nxt.start() if nxt else len(md)
    return md[:m.start()] + block + ("\n" if nxt else "") + md[end:]


def sync_candidate(md: str, text: str) -> tuple:
    """(new candidate.md, changes). work_experience = the baseline's roles; every baseline certification present in
    `## education` as a cert_N; `## resume` names the baseline. PURE - nothing else in candidate.md is touched."""
    roles, changes = parse_roles(text), []
    if not roles:
        return md, ["the baseline has no readable WORK EXPERIENCE section - candidate.md left as it is"]
    new = _replace_section(md, "work_experience", work_block(roles, earlier_line(text)))
    if new != md:
        changes.append("work_experience = the baseline's %d roles (%s)" % (len(roles), ", ".join(r["company"] for r in roles)))
    have = set(re.findall(r"(?m)^\s*name:\s*(.+?)\s*$", new))
    n = len(re.findall(r"(?m)^- cert_\d+:", new))
    add = []
    for c in certifications(text):
        if not any(c.lower()[:30] in h.lower() or h.lower()[:30] in c.lower() for h in have):
            n += 1
            add.append("- cert_%d:\n    name: %s\n    issuer: %s" % (n, c, c.split(" ")[0]))
            changes.append("certification added from the baseline: %s" % c)
    if add:
        m = re.search(r"(?m)^## education\s*$", new)
        if m:
            nxt = re.search(r"(?m)^## ", new[m.end():])
            at = m.end() + nxt.start() if nxt else len(new)
            new = new[:at].rstrip() + "\n" + "\n".join(add) + "\n\n" + new[at:]
    return new, changes


def selftest() -> int:
    import tempfile
    fails = []

    def ck(c, m, d=""):
        print("  %s   %s%s" % ("ok" if c else "FAIL", m, ("   " + str(d)[:160]) if d != "" else ""))
        if not c:
            fails.append(m)

    cv = ("EXECUTIVE SUMMARY\nSenior Project and Programme Manager.\nWORK EXPERIENCE\n"
          "Founder and Senior Programme Manager, Cloud and AI · S4Biz Group OÜ · 2024 – Present\n"
          "\uf0b7\nPost-M&A transition for a plastics manufacturer: 200 applications migrated to Azure.\n"
          "\uf0b7\nVolkswagen D3 edge programme: over 10,000 edge points of presence\nacross 140 countries.\n"
          "Senior Customer Solutions Manager, Telecom · Amazon Web Services (AWS) ·\n2021 – 2024\n"
          "\uf0b7\nTelefónica Germany, EUR 200M+: 400 plus applications moved to AWS.\n"
          "Global Cloud Architect · NetApp · 2020 – 2021\n\uf0b7\nHybrid-cloud architectures.\n"
          "Earlier career (2001 – 2014): Evolving Systems, programme manager for MTS · Cogent Communications, presales\n"
          "TECHNICAL ENVIRONMENT\nAgile\n")
    roles = parse_roles(cv)
    ck([r["company"] for r in roles] == ["S4Biz Group OÜ", "Amazon Web Services (AWS)", "NetApp"],
       "the roles are read in the baseline's order, a wrapped header included", [r["company"] for r in roles])
    ck(roles[0]["title"] == "Founder and Senior Programme Manager, Cloud and AI" and roles[1]["dates"] == "2021 - 2024",
       "title and dates exactly as written", roles[0])
    ck(len(roles[0]["bullets"]) == 2 and roles[0]["bullets"][1].endswith("across 140 countries."),
       "bullets are kept whole across a line break", roles[0]["bullets"])
    ck([e["title"] for e in earlier_line(cv)] == ["Evolving Systems, programme manager for MTS", "Cogent Communications, presales"],
       "the earlier-career line becomes the EARLIER section", earlier_line(cv))
    model = [{"title": "Principal Technical Architect - Cyber, Cloud (Presales Director)", "company": "Stars4Business OÜ",
              "bullets": ["invented"]},
             {"title": "Cloud Migration Lead", "company": "Amazon Web Services", "bullets": ["Tailored AWS bullet."]}]
    exp, notes = enforce_roles(model, roles)
    ck([e["title"] for e in exp] == [r["title"] for r in roles] and [e["company"] for e in exp] == [r["company"] for r in roles],
       "HIS SAP CASE: the model's 'Principal Technical Architect' role never survives - the baseline's roles do", exp)
    ck(exp[1]["bullets"] == ["Tailored AWS bullet."] and exp[0]["bullets"] == roles[0]["bullets"],
       "the model's tailored bullets are kept for a role it matched; the baseline's otherwise")
    ck(any("dropped" in n and "Stars4Business" in n for n in notes) and any("put back" in n for n in notes),
       "every change is NAMED for the run log", notes)
    cand = ("# Candidate\n## identity\n- full_name: Me\n\n## education\n- edu_1:\n    school: Champlain College\n- cert_1:\n"
            "    name: AWS Certified Cloud Practitioner\n\n## work_experience\n- work_1:\n    title: \"Principal Technical "
            "Architect\"\n    company: Stars4Business OÜ\n- work_2:\n    title: Client Partner\n    company: Colt\n\n## skills\n- AWS\n")
    cvc = cv.replace("TECHNICAL ENVIRONMENT", "CERTIFICATIONS\nAWS Certified Cloud Practitioner · ZEDEDA Certified Edge "
                     "Computing Associate\nLANGUAGES\nEnglish C2\nTECHNICAL ENVIRONMENT")
    new, ch = sync_candidate(cand, cvc)
    ck("Stars4Business" not in new and "Colt" not in new and "Founder and Senior Programme Manager, Cloud and AI" in new
       and "company: Amazon Web Services (AWS)" in new, "candidate.md work_experience becomes the baseline's roles, nothing else", ch)
    ck("## skills\n- AWS" in new and "## identity\n- full_name: Me" in new, "...every other section is untouched")
    ck("ZEDEDA Certified Edge Computing Associate" in new and new.count("AWS Certified Cloud Practitioner") == 1,
       "a baseline certification missing from candidate.md is added, an existing one is not doubled")
    ck(sync_candidate(new, cvc) == (new, []), "a second sync changes nothing (one to one is a fixed point)")
    with tempfile.TemporaryDirectory() as d:
        os.environ["JHW_BASELINE_DIR"] = d
        try:
            save("me@x.org", "short.pdf", "too short")
            ck(False, "a scanned (empty) PDF is refused")
        except ValueError:
            ck(True, "a scanned (empty) PDF is refused, with the reason")
        big = cv + ("x " * 500)
        r = save("me@x.org", "cv.pdf", big)
        ck(r["roles"] == 3 and info("me@x.org")["name"] == "cv.pdf", "stored per account", r)
        p, sha = profile_with("me@x.org", "## identity\n- full_name: Me")
        ck(p.startswith("BASELINE RESUME") and "## identity" in p and sha == r["sha"], "it LEADS the profile, his facts follow")
        ck(profile_with("other@x.org", "facts") == ("facts", ""), "another account has no baseline from his")
        ck(profile_with("me@x.org", p)[0] == p, "a profile that already carries it is not wrapped twice")
        os.environ.pop("JHW_BASELINE_DIR", None)
    print("baseline selftest: %d failure(s)" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    import sys
    sys.exit(selftest())
