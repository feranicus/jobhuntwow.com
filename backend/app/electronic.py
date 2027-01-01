"""electronic.py — the CORE product loop: job description IN -> tailored resume + cover OUT.

Endpoints (mounted by main.py: `app.include_router(electronic.router)`):

    POST /api/electronic/jd                    {text?, url?}            -> parsed JD | needs_paste
    POST /api/electronic/generate              {email, jd, profile}     -> tailored docs + manifest
    GET  /api/electronic/jobs                  ?email=...               -> this user's jobs
    GET  /api/electronic/artifacts/{job_id}    ?email=...               -> list the generated files
    GET  /api/electronic/artifacts/{job_id}/{filename}?email=...        -> download one file

TENANCY: every endpoint takes `email` and resolves to DATA_DIR/users/<sha256(email)[:16]>/<job_id>/.
This module does NOT implement auth (another module owns sessions) - it only scopes storage by the
email it is handed. main.py is expected to inject the authenticated email.

TRUTH RULES (these are the product, not decoration):
  * The LLM may only re-angle, reorder and rephrase facts that are IN the supplied profile.
    It may never add an employer, a date, a degree, a certification, a metric or a tool.
  * A deterministic post-check (`_truth_check`) compares every organisation in the generated
    resume against the profile text and reports anything it cannot find. We surface the
    warning; we never silently "fix" it by rewriting prose.
  * If the profile has no number for a claim, the bullet stays qualitative. No invented metrics.
"""
from __future__ import annotations

import hashlib
import httpx
import io
import json
import os
import re
import sys
import time
import uuid
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import doclang, docnames, documents, jd_ingest, portfolio, resume_consensus as RC, runlog
from .settings import DATA_DIR
from .auth import require_user

# EVERY ROUTE HERE REQUIRES A SESSION (2026-09-06). Until today this whole API was PUBLIC and keyed
# on a caller-supplied `email` query/body field: anyone on the internet could list any user's jobs,
# download their tailored CV and cover letter (name, address, phone, employment history) by
# naming their email, and run the four-model tailor chain on our DigitalOcean key without limit.
# The identity now comes from the session cookie and the caller's `email` field is IGNORED.
router = APIRouter(prefix="/api/electronic", tags=["electronic"],
                   dependencies=[Depends(require_user)])

JOB_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,80}$")
FILE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
# THE DOWNLOAD GUARD IS A SHAPE, NOT A LIST. Filenames now carry the employer and the role
# (`resume_cisco_project-manager.pdf`), so a fixed set could not name them — and a stale allowlist
# would refuse to serve a document we had just written. docnames.looks_generated() is the one home.
ALLOWED_FILES = {"resume.docx", "resume.pdf", "cover_letter.docx", "cover_letter.pdf",
                 "job.json", "tailored.json"}          # legacy jobs, generated before the rename
MIME = {".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".pdf": "application/pdf", ".json": "application/json"}


# --------------------------------------------------------------------------- storage
def user_dir(email: str) -> str:
    """DATA_DIR/users/<sha256(email)[:16]> - stable, non-reversible, filesystem-safe."""
    e = (email or "").strip().lower()
    if not e:
        raise HTTPException(status_code=400, detail="email is required (tenant scope)")
    h = hashlib.sha256(e.encode("utf-8")).hexdigest()[:16]
    return os.path.join(str(DATA_DIR), "users", h)


def job_dir(email: str, job_id: str) -> str:
    if not JOB_ID_RE.match(job_id or ""):
        raise HTTPException(status_code=400, detail="invalid job_id")
    return os.path.join(user_dir(email), job_id)


def _prior_jobs(email: str, exclude: str = "") -> list:
    """Every (company, title) this user has tailored before — the input to the `_2` numbering.

    Read from the manifests, because they are the record: a counter in a file would be a second home
    for a fact the directory already holds, and this project's oldest defect is a value with two
    homes. An unreadable manifest is skipped, never guessed at."""
    out = []
    try:
        base = user_dir(email)
    except Exception:
        return out
    if not os.path.isdir(base):
        return out
    for name in sorted(os.listdir(base)):
        if name == exclude or not JOB_ID_RE.match(name):
            continue
        mp = os.path.join(base, name, "job.json")
        if not os.path.isfile(mp):
            continue
        try:
            with open(mp, encoding="utf-8") as f:
                _jd = (json.load(f) or {}).get("jd") or {}
            out.append({"company": _jd.get("company", ""), "title": _jd.get("title", "")})
        except Exception:
            continue
    return out


def _new_job_id(company: str, title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", ("%s-%s" % (company or "", title or "")).lower()).strip("-")
    slug = (slug[:40] or "job").strip("-")
    return "%s-%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), slug, uuid.uuid4().hex[:6])


def _write_json(path: str, data: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# --------------------------------------------------------------------------- LLM plumbing
# ONE HOME per rule. `_json`, `_profile_text`, `_missing_employers` and `_truth_check` are now
# implemented in resume_consensus (which needs them for its own deterministic guardrails) and
# aliased here. Two copies of a truth rule is precisely how the two drift apart - the sibling
# project paid for that four times over with one model chain living in four places.
_json = RC.json_loose


async def _ask(system: str, user: str, max_tokens: int) -> dict:
    """One JSON answer, walking the MEASURED model chain. Returns {'_error': ...} rather than raising.

    It used to resolve the roles "content" -> "content_fb", i.e. `deepseek-v4-pro` with
    `deepseek-3.2` behind it. `deepseek-v4-pro` appears in NO measurement in this repository:
    model-selection-toolkit/MODEL_SELECTION.md measured `deepseek-3.2` and `llama-4-maverick` as
    the winners, and neither names a v4-pro. An unverified id is exactly the phantom-model class the
    sibling project already paid for ("DeepSeek V4 Flash" was a marketing name that returned 404 on
    every call and silently degraded every run). So this path now uses the same measured chain the
    consensus author uses - four vendors, all of them ids we can point at evidence for.
    NOT VERIFIED HERE: whether `deepseek-v4-pro` exists on the account. That needs the live catalog
    (`/api/models`). The `content` role is left untouched in llm.py because the agent uses it too.
    """
    last = None
    for m in RC.chain():
        try:
            txt, _usage, _fin = await RC.call_model(m, system, user, max_tokens=max_tokens,
                                                    timeout=RC.TIMEOUT)
            d = RC.json_loose(txt)
            if d:
                d["_model_role"] = m
                return d
            last = "empty/unparseable answer from %s" % m
        except Exception as e:
            last = "%s: %s" % (type(e).__name__, e)
    return {"_error": last or "no model answered"}


# --------------------------------------------------------------------------- prompts
# The prompts, the recruiter rules and the truth rules now live in resume_consensus, because the
# AUTHOR, the AUDITOR and the REVISION step all have to read the same text - and a prompt is a
# string that reaches a human (via the model), so it may not exist in two versions. These aliases
# keep the names documented in docs/TAILOR_LOGIC.md resolvable.
_TRUTH = RC._TRUTH
_RESUME_SYS = RC.RESUME_SYS
_COVER_SYS = RC.COVER_SYS
RESUME_RULES = RC.RESUME_RULES
COVER_RULES = RC.COVER_RULES
_resume_user = RC.resume_user
_cover_user = RC.cover_user


# --------------------------------------------------------------------------- profile handling
_profile_text = RC.profile_text


def _pget(profile: Any, key: str, default):
    return profile.get(key, default) if isinstance(profile, dict) else default


_RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_RE_PHONE = re.compile(r"(?:\+\d{1,3}[\s./-]?)?(?:\(?\d{2,4}\)?[\s./-]?){2,5}\d{2,4}")
_RE_LI    = re.compile(r"(?:https?://)?(?:[\w-]+\.)?linkedin\.com/in/[\w%-]+/?", re.I)
_RE_SITE  = re.compile(r"(?:https?://)?(?:www\.)?[\w-]+\.[a-z]{2,}(?:/[\w%./-]*)?", re.I)
_RE_LABEL = re.compile(r"^\s*-?\s*([a-z_]+)\s*:\s*(.+?)\s*$", re.I)


def _contacts_from_text(text: str) -> dict:
    """Pull the contact block out of a REAL resume (a PDF/DOCX has no 'email:' labels).

    Without this the header rendered as "Candidate" with an empty contact line — the documents
    were unusable no matter how good the prose was.
    """
    # A MARKDOWN profile (2026-12-13, the staging fixture "# Jane Gate"): the heading marks are not part of
    # the name - the header rendered "# Jane Gate" and a "### Acme ..." heading became the LOCATION.
    out, head = {}, [l.strip().lstrip("#").strip() for l in (text or "").splitlines() if l.strip().lstrip("#").strip()][:12]
    blob = "\n".join(head)

    m = _RE_EMAIL.search(blob)
    if m:
        out["email"] = m.group(0)
    m = _RE_LI.search(blob)
    if m:
        out["linkedin"] = m.group(0).rstrip("/")
    for line in head:
        cand = line
        if out.get("email"):
            cand = cand.replace(out["email"], " ")
        if out.get("linkedin"):
            cand = cand.replace(out["linkedin"], " ")
        m = _RE_PHONE.search(cand)
        # a phone needs enough digits; postcodes and years must not match
        if m and len(re.sub(r"\D", "", m.group(0))) >= 9:
            out.setdefault("phone", m.group(0).strip(" |,;"))
    for line in head:
        for w in _RE_SITE.findall(line):
            lw = w.lower()
            if ("linkedin.com" in lw or "@" in w or lw.endswith((".jpg", ".png"))
                    or (out.get("email") and w in out["email"])):
                continue
            if "." in w and " " not in w and len(w) > 4:
                out.setdefault("website", w.rstrip("/.,;|"))
                break
        if out.get("website"):
            break

    # Name = the first line that is not a contact line and looks like a person's name.
    for line in head:
        if any(t in line for t in ("@", "http", "linkedin.com")) or _RE_PHONE.search(line):
            continue
        words = line.replace(",", " ").split()
        if 1 < len(words) <= 5 and sum(w[:1].isupper() for w in words) >= 2 and len(line) < 60:
            out.setdefault("name", line.strip())
            break
    # Headline = the line right after the name, if it reads like a title.
    if out.get("name") and out["name"] in head:
        i = head.index(out["name"])
        if i + 1 < len(head):
            nxt = head[i + 1]
            if "@" not in nxt and not _RE_PHONE.search(nxt) and 3 < len(nxt) < 140:
                out.setdefault("headline", nxt.strip())
    # Location = the contact line minus phone/email/links (usually "City, Street, ZIP, Country").
    def _real_phone(line):
        m = _RE_PHONE.search(line)
        return bool(m) and len(re.sub(r"\D", "", m.group(0))) >= 9     # "(2019-2026)" is not a phone
    for line in head:
        if _RE_EMAIL.search(line) or _real_phone(line):
            part = line
            for k in ("email", "phone", "linkedin", "website"):
                if out.get(k):
                    part = part.replace(out[k], " ")
            part = " ".join(p.strip(" |,;·•") for p in part.split("|"))
            part = re.sub(r"\s{2,}", " ", part).strip(" |,;·•-")
            if len(part) > 6 and any(c.isalpha() for c in part):
                out.setdefault("location", part)
            break
    return out


# THE HEADER COMES FROM THE CONTACT SECTIONS ONLY (2026-12-19). His mudflap resume and letter were titled
# "AWS Certified Cloud Practitioner": `_basics` matched `name:` on ANY line of candidate.md, and the first
# such line is a CERTIFICATION entry (`  - name: AWS Certified Cloud Practitioner`, indented under
# ## certifications). The same scan took the location from an EDUCATION entry ("Burlington, VT, USA") and
# printed the phone WITH its inline comment ('+4915785541545"  # HIS number ...'). candidate.md is written
# for a human (class 36): only top-level "- key: value" lines of the identity/contact/links sections are
# header facts, the '# comment' and the quotes are stripped, and full_name outranks any `name`.
_HEADER_SECTIONS = {"", "identity", "contact", "links", "basics", "profile", "personal", "header"}
_HEADER_KEYS = ("full_name", "name", "headline", "title", "email", "phone", "location", "city", "country",
                "linkedin", "website", "portfolio", "github")


def _clean_value(v: str) -> str:
    v = re.sub(r"\s+#.*$", "", str(v or "")).strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        v = v[1:-1]
    return v.strip().strip('"').strip("'").strip()


def _labelled_header(text: str) -> dict:
    """`- key: value` lines at COLUMN ZERO inside the header sections. Indented lines are list entries of
    another section (education, certifications, work_experience) and are never header facts."""
    out, sec = {}, ""
    for raw in str(text or "").splitlines():
        if raw.startswith("## "):
            sec = raw[3:].strip().lower()
            continue
        if raw.startswith("# ") or raw.startswith("---"):
            continue
        m = re.match(r"^-\s*([a-z_]+)\s*:\s*(.+?)\s*$", raw, re.I)
        if not m or sec not in _HEADER_SECTIONS:
            continue
        k, v = m.group(1).lower(), _clean_value(m.group(2))
        if k in _HEADER_KEYS and v and v.upper() != "ASK":
            out.setdefault(k, v)
    return out


def _docx_text(path: str) -> str:
    try:
        import docx
        d = docx.Document(path)
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts += [c.text for c in row.cells]
        return "\n".join(parts)
    except Exception as e:
        return "UNREADABLE %s" % type(e).__name__


def region_check(na: str, note: str, contact: dict, files: dict) -> list:
    """[] or the problems with a North American job's DELIVERED documents: his paragraph in the letter, his
    US address on both. Reads the rendered .docx files - the struct is not the artifact."""
    if not na:                                  # an Israeli job: the header must show Israel, not Frankfurt
        return ["Israel job, but the rendered %s does NOT show %s" % (os.path.basename(p), contact["location"]) for p in (files or {}).values() if contact and str(p).endswith(".docx") and contact["location"] not in _docx_text(p)]
    out = []
    docs = {os.path.basename(p): p for p in (files or {}).values() if str(p).endswith(".docx")}
    cover = next((p for n, p in docs.items() if n.startswith("cover_letter")), "")
    resume = next((p for n, p in docs.items() if n.startswith("resume")), "")
    if not note:
        out.append("%s job, but candidate.md has no us_cover_letter_note - the letter carries NO US/Canada paragraph" % na)
    elif cover and note[:60] not in _docx_text(cover):
        out.append("%s job, but the rendered cover letter does NOT contain his US/Canada paragraph" % na)
    if not contact:
        out.append("%s job, but candidate.md ## us_presence has no US address - the documents show his German one" % na)
    else:
        street = contact["location"].split(",")[1].strip() if "," in contact["location"] else contact["location"]
        for name, p in (("resume", resume), ("cover letter", cover)):
            if p and street not in _docx_text(p):
                out.append("%s job, but the rendered %s does NOT show his US address" % (na, name))
    return out


# HIS EXAMPLE LETTERS ARE THE LAYOUT, AND ONLY THEY ARE (2026-12-20: the CNT SAP letter; the Quantexa one for a
# US job). Bump COVER_LAYOUT whenever the layout rule changes: every unsent card with an older value is rebuilt.
COVER_LAYOUT = "example-2026-12-28"          # with the WhatsApp line, the links and the minimum salary of his v5
_NOT_IN_HIS_LETTER = re.compile(r"(?im)^(roles i fit\b|.*\bpassport\b|permanent or contract\b|b\.\s?sc\.|"
                                r"aws certified|english c[12]\b)")


def cover_shape(path: str, name: str, lang: str = "en", region_note: str = "", salary: str = "") -> list:
    """[] or how the DELIVERED letter differs from his example, read from the .docx itself: the picture first,
    his name, headline, contact, (Application for ...), the date, the salutation, ONE opening, the 'Top five'
    line, exactly five numbered reasons, his US paragraph for a US/Canadian job, ONE close, the closing, his
    name - and nothing else."""
    try:
        from docx import Document
        doc = Document(path)
    except Exception as e:
        return ["the cover letter cannot be read (%s)" % type(e).__name__]
    L = doclang.labels(lang)
    paras = list(doc.paragraphs)
    out = []
    if not paras or not paras[0]._p.xpath(".//pic:pic"):
        out.append("the picture is not the first thing on the letter")
    txt = [p.text.strip() for p in paras if p.text.strip()]
    if txt[:1] != [str(name or "").strip()]:
        out.append("his name is not the first line under the picture")
    try:
        i = txt.index(L["top5_intro"])
    except ValueError:
        return out + ["no '%s' line" % L["top5_intro"]]
    nums = []
    for t in txt[i + 1:]:
        m = re.match(r"^(\d)\.\s", t)
        if not m:
            break
        nums.append(int(m.group(1)))
    if nums != [1, 2, 3, 4, 5]:
        out.append("the reasons are numbered %s, not exactly 1-5" % (nums or "nothing"))
    before = txt[:i]
    if not any(t.startswith((L["dear"], L["salutation"])) for t in before):
        out.append("no salutation before the reasons")
    sal = max((k for k, t in enumerate(before) if t.startswith((L["dear"], L["salutation"]))), default=-1)
    if len(before) - sal - 1 != 1:
        out.append("%d paragraph(s) between the salutation and the reasons, his example has ONE opening"
                   % (len(before) - sal - 1))
    after = txt[i + 1 + len(nums):]
    if region_note:
        if not after or not after[0].startswith(region_note[:60]):
            out.append("his own paragraph (US/Canada or his company) does not follow the five reasons")
        else:
            after = after[1:]
    if salary and salary in after:                         # his minimum salary, the line before the greeting (28 Dec 2026)
        after.remove(salary)
    expect_tail = [L["closing"], str(name or "").strip()]
    if after[-2:] != expect_tail:
        out.append("the letter does not end '%s' + his name" % L["closing"])
    if len(after) != 3:
        out.append("%d paragraph(s) after the reasons, his example has ONE close" % max(0, len(after) - 2))
    for t in txt:
        if _NOT_IN_HIS_LETTER.search(t):
            out.append("a line his example does not have: %r" % t[:60])
    return out


def _basics(profile: Any) -> dict:
    """The contact block: a dict profile, the identity/contact/links sections of candidate.md, or - for a
    real resume with no labels - the first lines of the document itself."""
    keys = ("name", "full_name", "headline", "title", "email", "phone", "location", "city",
            "country", "linkedin", "website", "portfolio")
    out = {}
    if isinstance(profile, dict):
        src = profile.get("basics") if isinstance(profile.get("basics"), dict) else profile
        for k in keys:
            v = src.get(k)
            if isinstance(v, (str, int, float)) and str(v).strip():
                out[k] = _clean_value(str(v))
    else:
        txt = str(profile or "")
        out = _labelled_header(txt)
        labelled = bool(out.get("full_name") or out.get("name"))
        # A real resume has no "email:" labels -> parse the contact block out of the text itself. With a
        # labelled identity the text is only allowed to fill a gap, never to name or title the person.
        for k, v in _contacts_from_text(txt).items():
            if labelled and k in ("name", "headline", "location"):
                continue
            out.setdefault(k, v)
    if out.get("full_name"):
        out["name"] = out["full_name"]               # the person's full name outranks any other `name`
    if "headline" not in out and "title" in out:
        out["headline"] = out["title"]
    if "location" not in out:
        loc = ", ".join(x for x in (out.get("city"), out.get("country")) if x)
        if loc:
            out["location"] = loc
    if not out.get("website") and out.get("github"):
        out["website"] = out["github"]
    return out


def _profile_lists(text: str) -> dict:
    """EDUCATION, CERTIFICATIONS AND LANGUAGES FROM candidate.md (2026-12-19). The resume struct took them
    from a DICT profile only, so every resume built from his candidate.md (text) had no Education, no
    Certifications and no Languages section at all - the mudflap resume among them. Deterministic: the
    `## education` entries (edu_N / cert_N with indented fields), `## certifications`, and `## languages`
    ("- English: Fluent"; level None = he does not speak it, never printed)."""
    edu, certs, langs = [], [], []
    sec, cur = "", None

    def close():
        if not cur:
            return
        if cur.get("_kind") == "cert" or (cur.get("name") and not cur.get("school")):
            nm = cur.get("name", "")
            if nm:
                certs.append(nm + ((" - " + cur["issuer"]) if cur.get("issuer") else ""))
        elif cur.get("school") or cur.get("degree"):
            yrs = "-".join(x for x in (cur.get("from_year", ""), cur.get("to_year", "")) if x)
            edu.append({"degree": cur.get("degree", ""), "field_of_study": cur.get("field_of_study", ""),
                        "school": cur.get("school", ""), "years": yrs, "location": cur.get("location", "")})

    for raw in str(text or "").splitlines():
        if raw.startswith("## "):
            close()
            cur, sec = None, raw[3:].strip().lower()
            continue
        if sec in ("education", "certifications"):
            m = re.match(r"^-\s*([a-z_]+\d*)\s*:\s*(.*?)\s*$", raw, re.I)
            if m:
                close()
                key, val = m.group(1).lower(), _clean_value(m.group(2))
                if val:                                  # "- AWS Certified Cloud Practitioner" style line
                    cur = None
                    if sec == "certifications" or key.startswith("cert"):
                        certs.append(val)
                    continue
                cur = {"_kind": "cert" if (sec == "certifications" or key.startswith("cert")) else "edu"}
                continue
            m = re.match(r"^\s+([a-z_]+)\s*:\s*(.+?)\s*$", raw, re.I)
            if m and cur is not None:
                cur[m.group(1).lower()] = _clean_value(m.group(2))
                continue
            m = re.match(r"^-\s+(.+?)\s*$", raw)
            if m and sec == "certifications" and ":" not in m.group(1):
                certs.append(_clean_value(m.group(1)))
        elif sec == "languages":
            m = re.match(r"^-\s*([A-Za-zÀ-ÿ ]+?)\s*:\s*(.+?)\s*$", raw)
            if m:
                lvl = _clean_value(m.group(2))
                if lvl and lvl.lower() not in ("none", "no", "0"):
                    langs.append("%s (%s)" % (m.group(1).strip().title(), lvl))
    close()
    return {"education": edu, "certifications": list(dict.fromkeys(certs)), "languages": langs}


_missing_employers = RC.missing_employers
_truth_check = RC.truth_check


def _audit_warnings(con: dict) -> list:
    """Turn the consensus record into warnings a human reads. Surface, never bury.

    An adversarial reviewer whose findings are stored in a JSON blob nobody renders is decoration.
    These are the four things the candidate must know BEFORE the document goes out under their name:
    a claim the reviewer could not tie to the profile, a revision we refused to accept, an audit
    round we refused entirely, and a review that never happened at all.
    """
    out = []
    aud = con.get("audit") or {}
    if aud.get("skipped"):
        out.append("No independent review was performed: %s" % aud["skipped"])
    for rnd in (aud.get("rounds") or []):
        if rnd.get("error"):
            out.append("Independent review round %s did not complete (%s) - the draft is "
                       "unreviewed." % (rnd.get("round"), rnd["error"]))
        if rnd.get("refused_all"):
            out.append("The second model's review was not used, your draft stands: %s. Please read "
                       "it before sending." % rnd.get("refused_reason", ""))
        for f in (rnd.get("kept") or {}).get("invented_facts") or []:
            out.append("Independent review could not find this in your profile: \"%s\" (%s) - "
                       "verify or remove it." % (str(f.get("claim", ""))[:180],
                                                 str(f.get("where", ""))[:60]))
        for r in (rnd.get("revisions") or []):
            if not r.get("applied"):
                out.append("A correction to the %s was REJECTED and the earlier draft kept: %s"
                           % (r.get("doc"), r.get("why", "")))
    q = con.get("quality") or {}
    if q.get("resume_thin"):
        out.append("The resume is thin (%s chars of prose, floor %s) - every model in the chain "
                   "under-delivered." % (q.get("resume_chars"), q.get("resume_floor")))
    if q.get("cover_thin"):
        out.append("The cover letter is thin (%s chars, floor %s)."
                   % (q.get("cover_chars"), q.get("cover_floor")))
    seen, uniq = set(), []
    for w in out:
        if w not in seen:
            seen.add(w)
            uniq.append(w)
    return uniq


# --------------------------------------------------------------------------- API models
class JDReq(BaseModel):
    text: Optional[str] = ""
    url: Optional[str] = ""


class GenerateReq(BaseModel):
    # NOT REQUIRED, AND NOT TRUSTED. The session identity overwrites it on the first line of the
    # handler (the incident's second defect was exactly a caller naming whose data to operate on),
    # so demanding it in the body only made a correct request fail with a 422.
    email: str = ""
    jd: Any = None                 # the dict from /jd, or a raw JD string
    profile: Any = None            # dict or markdown text (candidate.md)
    job_id: Optional[str] = ""
    item: str = ""                 # Job Scout's job, when there is one: his "wrong country" is stored with it
    answers: Any = None            # {gap question: candidate's answer} from the gap Q&A
    evidence: Any = None           # [{name, text}] extracted from uploaded portfolio/articles
    links: Any = None              # ["https://..."] portfolio / publication URLs
    use_photo: bool = False
    # THE STORED PROJECT PORTFOLIO. Written once on the Tailor page, read by every run after that;
    # the server picks the projects THIS posting is about. `portfolio_ids` lets him override the
    # selection and name the projects himself -- his judgement beats the arithmetic, always.
    # THE RUN LOG. The browser mints a run_id and polls /runlog/<id> while this call is in
    # flight, so every step appears as it happens instead of behind a progress bar that says 35%
    # for forty seconds. Empty = no live log (the run still writes its file).
    run_id: str = ""
    use_portfolio: bool = True
    portfolio_ids: Any = None      # ["p123", ...] or None = let the selector choose
    # "letter" (prose) or "top5" = Top 5 reasons to hire me for this role. His words, his format.
    # SINCE 2026-12-19 EVERY LETTER IS TOP 5 ("the Cover letter should be always in format of top 5
    # reasons ... for every candidate"): COVER_FORMAT decides, a request cannot turn it off.
    cover_format: str = "top5"
    fresh: bool = False            # his button "Write new ones": new words by the models, nothing out of the bank (reuse.py)


# ONE FORMAT FOR EVERY LETTER. JHW_COVER_FORMAT=letter is the operator's way back, never the caller's.
COVER_FORMAT = os.environ.get("JHW_COVER_FORMAT", "top5").strip().lower() or "top5"
# THE BANNER on every cover letter (his "the one" picture - one red match among black ones). A user who
# uploaded their own (<user_dir>/cover_banner.jpg|png) gets theirs. JHW_COVER_BANNER=0 turns it off.
DEFAULT_BANNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "cover_banner.jpg")


def banner_for(email: str) -> str:
    if os.environ.get("JHW_COVER_BANNER", "1") == "0":
        return ""
    for ext in ("jpg", "jpeg", "png"):
        p = os.path.join(user_dir(email), "cover_banner." + ext)
        if os.path.isfile(p):
            return p
    return DEFAULT_BANNER if os.path.isfile(DEFAULT_BANNER) else ""


def signature_for(email: str, profile_txt: str, lang: str) -> tuple:
    """-> (text, translate). HIS reason #1: `## cover_letter` in the profile first, then the profile bank.
    A German letter uses the German version when he wrote one; otherwise the model translates his English
    one (translate=True) and the manifest says so."""
    sig = doclang.signature(profile_txt, lang)
    en = doclang.signature_any(profile_txt)
    if not (sig or en):
        try:
            from . import profiles as _P
            ba = _P.bank_answers(email)
            sig = str(ba.get("signature_reason_" + lang) or "") if lang != "en" else str(ba.get("signature_reason") or "")
            en = str(ba.get("signature_reason") or "")
        except Exception as e:
            print("[tailor] profile bank unreadable for the signature: %s" % type(e).__name__, flush=True)
    sig, en = sig.strip(), en.strip()
    if sig:
        return sig, False
    if en:
        return en, lang != "en"
    return "", False


def fix_first_reason(cover: dict, pair) -> dict:
    """Reason #1 IS his statement, whatever a model wrote there (draft, revision or edit)."""
    if not isinstance(cover, dict) or not pair or not (pair[0] or pair[1]):
        return cover
    rs = [r for r in (cover.get("reasons") or []) if isinstance(r, dict)]
    if not rs:
        return cover
    rs[0] = {"headline": pair[0], "why": pair[1]}
    return dict(cover, reasons=rs, signature_reason=list(pair))


async def _company_from_model(jd_text: str) -> str:
    """Ask the model who the posting belongs to — and REFUSE an answer the posting does not contain.

    HIS POINT, and it is correct: *"in every job description there is a name of the company"*. When
    the deterministic sniff cannot find it (an unusual layout, another language), a model reading the
    text will. The guard is what makes that safe: `jd_ingest.company_in_text()` accepts the answer
    only if it appears VERBATIM in the posting, so an invented employer cannot reach a filename, a
    pipeline card or the record. Failure of any kind returns "" and the ladder moves on."""
    body = " ".join(str(jd_text or "").split())[:4000]
    if len(body) < 40:
        return ""
    try:
        d = await _ask(
            "You read job postings. Answer ONLY with JSON: {\"company\": \"<the hiring company's "
            "name exactly as written in the posting>\"}. If the posting never names the company, "
            "answer {\"company\": \"\"}. Never guess, never abbreviate, never translate.",
            body, 60)
        cand = str((d or {}).get("company") or "")
    except Exception as e:          # never break a generate over a nice-to-have
        print("[jd] company-from-model skipped: %r" % (e,), flush=True)
        return ""
    ok = jd_ingest.company_in_text(cand, jd_text)
    if cand and not ok:
        print("[jd] REFUSED model employer %r — it is not in the posting" % cand[:40], flush=True)
    return ok


# --------------------------------------------------------------------------- endpoints
def extract_text(name: str, blob: bytes) -> tuple[str, str]:
    """Return (text, kind) from an uploaded resume/profile.

    The browser cannot read a PDF or DOCX - FileReader hands back raw bytes, which is how a
    resume arrived as "%PDF-1.4 ..." and the truth-check reported "Profile is
    encrypted/unreadable". Extraction has to happen HERE.
    """
    low = (name or "").lower()
    if low.endswith(".pdf"):
        from pypdf import PdfReader
        rd = PdfReader(io.BytesIO(blob))
        if getattr(rd, "is_encrypted", False):
            try:
                rd.decrypt("")           # many "encrypted" PDFs use an empty owner password
            except Exception:
                raise HTTPException(400, "That PDF is password-protected - save an unlocked copy.")
        pages = [(p.extract_text() or "") for p in rd.pages]
        return "\n".join(pages).strip(), "pdf"
    if low.endswith(".docx"):
        import docx
        d = docx.Document(io.BytesIO(blob))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:                # resumes very often put dates/roles in tables
            for row in t.rows:
                parts.append("\t".join(c.text for c in row.cells))
        return "\n".join(x for x in parts if x.strip()).strip(), "docx"
    if low.endswith(".doc"):
        raise HTTPException(400, "Legacy .doc is not supported - save as .docx or PDF.")
    return blob.decode("utf-8", "replace").strip(), "text"


@router.get("/baseline")
def baseline_get(_user: str = Depends(require_user)):
    """His baseline resume: the name, when, how many roles were read (never the text back)."""
    from . import baseline as _bl
    return _bl.info(_user) or {}


def _company_of(owner: str, job_id: str) -> tuple:
    """(row, manifest, cover) of one card of THIS account. 404 for anybody else's, never a hint that it exists."""
    from . import tracker as _tk
    d, row = job_dir(owner, job_id), _tk.get(job_id) or {}
    if row and str(row.get("email") or "").strip().lower() != str(owner or "").strip().lower():
        row = {}
    man, cover = {}, {}
    for name in ("job.json", "tailored.json"):
        try:
            with open(os.path.join(d, name), encoding="utf-8") as fh:
                got = json.load(fh) or {}
        except (OSError, ValueError):
            got = {}
        if name == "job.json":
            man = got
        else:
            cover = got.get("cover") or {}
    if not row and not man:
        raise HTTPException(404, "No such job for this account.")
    return row, man, cover


@router.get("/prepare/{job_id}")
def prepare(job_id: str, _user: str = Depends(require_user)):
    """The page to read before a call or an interview, and whom he knows there (approach.py, network.py)."""
    from . import approach as _apr, network as _net
    row, man, cover = _company_of(_user, job_id)
    jd = man.get("jd") or {}
    title, company = str(row.get("title") or jd.get("title") or ""), str(row.get("employer") or jd.get("company") or "")
    text, url = str(row.get("jd_text") or ""), str(row.get("jd_url") or jd.get("url") or "")
    lang = man.get("language") or doclang.detect(text)
    known = _net.at(_net.load(_user).get("people") or [], company)
    out = _apr.sheet(title, company, text, man, cover, lang, known)
    me = str((cover.get("basics") or {}).get("name") or "")
    out["known"] = [dict(p, **_net.texts(p, title, company, url, me, lang, out["task"])) for p in known[:8]]
    return dict(out, language=lang)


@router.get("/contacts")
def contacts_get(_user: str = Depends(require_user)):
    """How many contacts are stored for this account, and which open cards are at a company where he knows somebody."""
    from . import network as _net, tracker as _tk
    d = _net.load(_user)
    people, cards = d.get("people") or [], []
    if people:
        for r in _tk.rows(email=_user, limit=2000):
            hit = _net.at(people, r.get("employer") or "") if r.get("stage") in ("tailored", "applied") else []
            if hit:
                cards.append({"job_id": r["job_id"], "title": r.get("title"), "company": r.get("employer"), "stage": r.get("stage"),
                              "people": [{"name": p["name"], "position": p["position"]} for p in hit[:3]], "n": len(hit)})
    return {"count": len(people), "ts": d.get("ts"), "error": d.get("error", ""), "cards": cards[:100]}


@router.post("/contacts")
async def contacts_upload(file: UploadFile = File(...), _user: str = Depends(require_user)):
    """LinkedIn's Connections.csv, or the ZIP it comes in."""
    import io
    import zipfile
    from . import network as _net
    blob = await file.read()
    if len(blob) > 20 * 1024 * 1024:
        raise HTTPException(400, "File is larger than 20 MB.")
    if blob[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                hit = next((i for i in z.infolist() if re.search(r"(^|/)connections\.csv$", i.filename, re.I)), None)
                if not hit or hit.file_size > 20 * 1024 * 1024:
                    raise HTTPException(400, "There is no Connections.csv in this ZIP. In LinkedIn choose 'Connections' when you ask for your data.")
                blob = z.read(hit)
        except zipfile.BadZipFile:
            raise HTTPException(400, "The ZIP could not be opened.")
    people = _net.parse(blob.decode("utf-8", "replace"))
    if not people:
        raise HTTPException(400, "No contacts found. The file needs a name and a company per line, like LinkedIn's Connections.csv.")
    n = _net.save(_user, people)
    from . import works as _wk
    _wk._CACHE.pop(str(_user).lower(), None)
    return {"ok": True, "count": n}


@router.get("/linkedin/todo")
def linkedin_todo(_user: str = Depends(require_user)):
    """His open cards at a company where he knows somebody, or whose responsible people were found (linkedin.py)."""
    from . import linkedin as _li
    return _li.todo(_user)


@router.get("/linkedin/job/{job_id}")
def linkedin_job(job_id: str, _user: str = Depends(require_user)):
    from . import linkedin as _li, tracker as _tk
    row = _tk.get(job_id) or {}
    if str(row.get("email") or "").lower() != str(_user).lower():
        raise HTTPException(404, "No such job for this account.")
    return _li.view(_user, row)


class LinkedInSent(BaseModel):
    job_id: str
    who: str = ""
    what: str = "sent"             # sent, undo, follow, replied, call, no
    slot: str = ""


@router.post("/linkedin/sent")
def linkedin_sent(req: LinkedInSent, _user: str = Depends(require_user)):
    """He pressed Send on LinkedIn himself and says so here."""
    from . import linkedin as _li, tracker as _tk
    if str((_tk.get(req.job_id) or {}).get("email") or "").lower() != str(_user).lower():
        raise HTTPException(404, "No such job for this account.")
    return {"ok": _li.mark(_user, req.job_id, req.who, req.what)}


@router.post("/linkedin/find")
def linkedin_find(req: LinkedInSent, _user: str = Depends(require_user)):
    """Look for VP, HR and manager of this job now (Exa.ai search). Nothing is sent."""
    from . import linkedin as _li, tracker as _tk
    if str((_tk.get(req.job_id) or {}).get("email") or "").lower() != str(_user).lower():
        raise HTTPException(404, "No such job for this account.")
    from .main import _browser_for      # at call time: main imports this module
    return _browser_for(_user, _li.search(_user, req.job_id))


@router.post("/linkedin/email")
def linkedin_email(req: LinkedInSent, _user: str = Depends(require_user)):
    """The email to this one person, on his click."""
    from . import linkedin as _li, tracker as _tk
    if str((_tk.get(req.job_id) or {}).get("email") or "").lower() != str(_user).lower():
        raise HTTPException(404, "No such job for this account.")
    from .main import _browser_for      # at call time: main imports this module
    return _browser_for(_user, _li.email(_user, req.job_id, req.slot))


@router.post("/contacts/forget")
def contacts_forget(_user: str = Depends(require_user)):
    from . import network as _net, works as _wk
    _wk._CACHE.pop(str(_user).lower(), None)
    return {"ok": _net.forget(_user)}


@router.get("/works")
def what_works(_user: str = Depends(require_user)):
    """Which of his applications brought an interview, by group (works.py)."""
    from . import works as _wk
    try:
        return dict(_wk.measure(str(_user).lower()), ok=True)
    except Exception as e:
        print("[works] %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return {"ok": False, "why": "The numbers could not be read (%s). This does not mean zero." % type(e).__name__}


@router.post("/baseline")
async def baseline_upload(file: UploadFile = File(...), _user: str = Depends(require_user)):
    """THE BASELINE RESUME FOR EVERY JOB (2026-12-20): PDF / DOCX / TXT in, stored for this account."""
    from . import baseline as _bl
    blob = await file.read()
    if len(blob) > 8 * 1024 * 1024:
        raise HTTPException(400, "File is larger than 8 MB.")
    text, _kind = extract_text(file.filename or "", blob)
    try:
        return _bl.save(_user, file.filename or "baseline", text)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/profile/upload")
async def profile_upload(file: UploadFile = File(...)):
    """PDF / DOCX / TXT / MD in -> plain text out, so the tailor never sees raw bytes."""
    blob = await file.read()
    if len(blob) > 8 * 1024 * 1024:
        raise HTTPException(400, "File is larger than 8 MB.")
    text, kind = extract_text(file.filename or "", blob)
    words = len(text.split())
    # Floor exists so we never tailor from garbage (a raw-bytes PDF reads as ~0 real words), but
    # it must not reject a genuinely short profile -- and the message must match the actual cause.
    if words < 25:
        if kind == "pdf":
            hint = ("This PDF appears to be a scan/image: there is no selectable text in it. "
                    "Export a text PDF, or paste your resume below.")
        else:
            hint = "Paste more detail below - there is not enough here to tailor honestly."
        raise HTTPException(400, f"Only {words} words could be read from {file.filename!r}. {hint}")
    return {"text": text, "kind": kind, "chars": len(text), "words": words,
            "filename": file.filename}


@router.post("/evidence/upload")
async def evidence_upload(email: str = Depends(require_user), file: UploadFile = File(...)):
    """A supporting artifact: project portfolio, case study, published article, reference letter.

    Same extraction path as the profile (PDF/DOCX/TXT/MD). The text is returned to the browser and
    sent back with the next generate() call, so it becomes evidence the model may cite - it is NOT
    silently merged into the stored profile.
    """
    blob = await file.read()
    if len(blob) > 8 * 1024 * 1024:
        raise HTTPException(400, "File is larger than 8 MB.")
    text, kind = extract_text(file.filename or "", blob)
    if len(text.split()) < 10:
        raise HTTPException(400, f"Almost no text could be read from {file.filename!r}.")
    return {"name": file.filename, "kind": kind, "words": len(text.split()), "text": text}


async def _fetch_link(url: str) -> dict:
    """Best-effort: read an article/portfolio URL. Many sites block bots - we never pretend."""
    try:
        from . import netguard              # the address comes from a stranger: public pages only, redirects included
        async with httpx.AsyncClient(timeout=jd_ingest.TIMEOUT, follow_redirects=True, transport=netguard.transport()) as c:
            r = await c.get(url, headers={"User-Agent": jd_ingest.UA})
        if r.status_code >= 400:
            return {"url": url, "ok": False, "note": f"HTTP {r.status_code}", "text": ""}
        txt = jd_ingest.html_to_text(r.text)[:6000]
        return {"url": url, "ok": bool(txt.strip()), "text": txt,
                "note": "" if txt.strip() else "no readable text"}
    except Exception as e:
        return {"url": url, "ok": False, "note": type(e).__name__, "text": ""}


@router.post("/photo/upload")
async def photo_upload(email: str = Depends(require_user), file: UploadFile = File(...)):
    """Store a CV photo for this user. Optional by design.

    A photo is customary on a German/Austrian/Swiss CV and is a liability in US/UK screening
    (and some ATS parsers choke on images), so the UI must present it as opt-in.
    """
    blob = await file.read()
    if len(blob) > 4 * 1024 * 1024:
        raise HTTPException(400, "Photo is larger than 4 MB.")
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in (".jpg", ".jpeg", ".png"):
        raise HTTPException(400, "Use a JPG or PNG photo.")
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(blob))
        im.verify()                                  # reject anything that is not a real image
    except Exception:
        raise HTTPException(400, "That file is not a readable image.")
    d = user_dir(email)
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "photo" + (".png" if ext == ".png" else ".jpg"))
    with open(path, "wb") as f:
        f.write(blob)
    return {"ok": True, "photo": os.path.basename(path), "bytes": len(blob)}


def _photo_path(email: str) -> str:
    for name in ("photo.jpg", "photo.png"):
        p = os.path.join(user_dir(email), name)
        if os.path.isfile(p):
            return p
    return ""


# ---------------------------------------------------------------- the project portfolio
class PortfolioReq(BaseModel):
    items: Any = None


@router.get("/portfolio")
def portfolio_get(email: str = Depends(require_user)):
    """His projects. Session-scoped: the caller cannot name whose portfolio to read -- the
    `?email=` parameter that let anybody list another user's jobs is exactly how the 2026-09
    incident's second defect worked."""
    items = portfolio.load(email)
    return {"items": items, "count": len(items), "max": portfolio.MAX_ITEMS}


@router.put("/portfolio")
def portfolio_put(req: PortfolioReq, email: str = Depends(require_user)):
    """Replace the whole portfolio. Returns WHAT WAS STORED, not what was sent, so the page renders
    the truth after every bound and drop the store applied."""
    stored = portfolio.save(email, req.items or [])
    return {"items": stored, "count": len(stored), "max": portfolio.MAX_ITEMS}


@router.get("/runlog/{run_id}")
def run_log(run_id: str, after: int = 0, email: str = Depends(require_user)):
    """The live run log, from `after` onwards. Polled by the Tailor page while a run is in flight.

    Session-scoped AND owner-checked: a run log carries the employer, the role, the model chain and
    what the run cost, which belongs to exactly one person. An unknown or expired run answers
    `known: false` rather than 404, because the page polls before the POST has been handled and
    again long after the buffer is gone, and neither of those is an error.
    """
    lines, nxt, state = runlog.read(run_id, after, owner=email)
    return {"lines": lines, "next": nxt, **state}


@router.post("/portfolio/upload")
async def portfolio_upload(email: str = Depends(require_user), file: UploadFile = File(...)):
    """Import projects from a PDF or Word portfolio. PROPOSES, never saves.

    "I have my project portfolio as PDF and it needs also to have ability to add word and pdf
    files." Retyping a portfolio that already exists as a document is exactly the manual data entry
    this product promises not to ask for.

    The split is deterministic (portfolio.parse_text) and every field it proposes is a substring of
    his own file -- nothing here is written by a model. The result is handed back for REVIEW: the
    page shows the projects, he fixes whatever the layout confused, and only his Save writes to the
    store. A parser guessing at somebody's two-column CV must not be able to change stored facts.
    """
    blob = await file.read()
    if len(blob) > 8 * 1024 * 1024:
        raise HTTPException(400, "File is larger than 8 MB.")
    text, kind = extract_text(file.filename or "", blob)
    got = portfolio.parse_text(text, file.filename or "")
    # The EXISTING count comes back beside the proposal, so the page can say "you already have N"
    # before he adds to it.
    return {"proposed": got["items"], "note": got["note"], "chars": got["chars"],
            "kind": kind, "name": file.filename, "existing": len(portfolio.load(email))}


@router.post("/portfolio/preview")
def portfolio_preview(req: JDReq, email: str = Depends(require_user)):
    """WHICH projects would this posting pick, and WHY. No model, no spend, no documents written --
    so he can see the selection before paying for a tailoring run, and override it if he disagrees."""
    text = str(req.text or "")
    if not text.strip() and req.url:
        raise HTTPException(status_code=400, detail="paste the posting text to preview a selection")
    items = portfolio.load(email)
    chosen = portfolio.select(items, text)
    return {"selected": portfolio.used(chosen), "considered": len(items),
            "note": ("" if chosen else
                     ("none of your %d project(s) match this posting - nothing will be added, "
                      "which is better than padding" % len(items)) if items else
                     "your portfolio is empty")}


@router.post("/jd")
async def parse_jd(req: JDReq):
    """Job description IN. Pasted text always works; URLs are best-effort by tier."""
    return await jd_ingest.ingest(text=req.text or "", url=req.url or "")


@router.post("/generate")
async def generate(req: GenerateReq, _user: str = Depends(require_user)):
    """Tailor resume + cover letter to the JD and write DOCX + PDF for both."""
    if isinstance(_user, str):      # FastAPI injected the session identity: it wins over the body.
        req.email = _user           # (a direct in-process call gets the raw Depends marker; tests do that)
    if COVER_FORMAT == "top5":
        req.cover_format = "top5"   # every letter, every candidate (2026-12-19)
    t0 = time.time()
    # THE RUN LOG, from the first line. Everything below says what it DID, as it does it.
    rid = runlog.start(req.run_id, req.email, "JOBHUNTWOW TAILOR")
    runlog.event(rid, evt="tailor_start", user=req.email, run=req.run_id,
                 cover_format=("top5" if RC.is_top5(req.cover_format) else "letter"))
    _spend0 = None
    try:
        from . import llm_meter as _lm
        _u = _lm.usage(req.email)
        _spend0 = _u[0] if _u else None
    except Exception:
        _spend0 = None

    jd = req.jd
    if isinstance(jd, str):
        jd = jd_ingest.from_text(jd)
    if not isinstance(jd, dict):
        raise HTTPException(status_code=400, detail="jd must be an object or a string")
    if jd.get("status") in ("needs_paste", "needs_local_fetch"):
        raise HTTPException(status_code=400, detail=jd.get("note") or "JD could not be fetched")
    if not str(jd.get("text") or "").strip():
        raise HTTPException(status_code=400,
                            detail="jd.text is empty - parse it first via POST /api/electronic/jd")

    runlog.progress(rid, 10, "read the job description")
    runlog.event(rid, evt="jd", title=jd.get("title", ""), company=jd.get("company", ""),
                 location=jd.get("location", ""), source=jd.get("source", ""),
                 chars=len(str(jd.get("text") or "")))

    if not req.profile:
        runlog.line(rid, "[stop] no profile was supplied - we never invent candidate facts")
        raise HTTPException(status_code=400,
                            detail="profile is required - we never invent candidate facts")
    # WHICH COUNTRY (28 Dec 2026): his own word first (the button "Wrong country resume"), then the posting, then what he taught us about this employer
    from . import countryfix as _cf, usjob as _us0
    fix = _cf.of(job_id=str(req.job_id or ""), item=str(req.item or ""))
    jd["location"] = fix["place"] if fix else _cf.place(req.email, str(jd.get("company") or ""), str(jd.get("location") or ""), str(jd.get("text") or ""), str(jd.get("title") or ""))
    country = _us0.country(str(jd.get("location") or ""), str(jd.get("text") or ""), str(jd.get("title") or ""))
    from . import truth as _tr0
    jd["company"] = _tr0.employer(jd.get("company"), str(jd.get("text") or ""))      # "dmd-systems-recovery-llc" stood in his letter
    runlog.line(rid, "[country] papers for: %s%s" % ({"US": "USA", "CA": "Canada", "IL": "Israel"}.get(country, "Germany / EU"), " (your correction)" if fix else ""))
    # HIS BASELINE RESUME LEADS EVERY RUN (2026-12-20, baseline.py) - the Tailor page, the worker and the rebuild.
    from . import baseline as _bl
    req.profile, bl_sha = _bl.profile_with(req.email, req.profile, country)
    if bl_sha:
        runlog.line(rid, "[baseline] his baseline resume leads the profile (%s, %s)"
                    % (_bl.info(req.email, country).get("name"), bl_sha))
    ptxt = _profile_text(req.profile)

    # Gap answers are FACTS THE CANDIDATE CONFIRMED (e.g. "I ran projects for Aldi and AON" —
    # true, but absent from the uploaded CV). They are appended to the profile so the model may
    # use them; the truth-check treats the profile+answers as the permitted source, so this does
    # not weaken the no-invention rule.
    answered = []
    if req.answers:
        items = req.answers.items() if isinstance(req.answers, dict) else [
            (a.get("q", ""), a.get("a", "")) for a in req.answers if isinstance(a, dict)]
        for q, a in items:
            if str(a or "").strip():
                answered.append(f"- {str(q).strip()} -> {str(a).strip()}")
    if answered:
        ptxt += ("\n\nADDITIONAL FACTS CONFIRMED BY THE CANDIDATE (treat as true, use where "
                 "relevant to the target job):\n" + "\n".join(answered))

    # Supporting artifacts: portfolio, case studies, published articles, reference letters.
    # Capped per item so one long PDF cannot crowd the JD out of the prompt window.
    ev_used, link_used, link_notes = 0, 0, []
    for e in (req.evidence or []):
        if isinstance(e, dict) and str(e.get("text") or "").strip():
            ptxt += ("\n\nSUPPORTING DOCUMENT PROVIDED BY THE CANDIDATE (%s):\n%s"
                     % (str(e.get("name") or "attachment")[:120], str(e["text"])[:6000]))
            ev_used += 1
    for u in (req.links or []):
        u = str(u or "").strip()
        if not u.startswith(("http://", "https://")):
            continue
        got = await _fetch_link(u)
        if got["ok"]:
            ptxt += "\n\nLINK PROVIDED BY THE CANDIDATE (%s):\n%s" % (u, got["text"])
            link_used += 1
        else:
            # Say so instead of silently ignoring it - the candidate thinks it was read.
            link_notes.append("%s could not be read (%s)" % (u, got["note"]))
    # THE PROJECT PORTFOLIO. Not another upload box: a store he fills once. The selection is
    # arithmetic (portfolio.select counts the posting's own words against each project's stack,
    # tags and title), so it is instant, free, explainable, and structurally incapable of inventing
    # a project -- the same closed-set rule that governs everything a model is allowed to name here.
    # A posting we have no project for selects NOTHING; padding a cover letter with irrelevant work
    # is the behaviour this replaces.
    port_used = []
    port_note = ""
    if req.use_portfolio:
        try:
            all_items = portfolio.load(req.email)
            if req.portfolio_ids:
                # HIS CHOICE OVERRIDES THE ARITHMETIC. Named projects go in as named, in his order.
                wanted = [str(i) for i in req.portfolio_ids]
                chosen = [{"item": it, "score": 0, "matched": ["chosen by the candidate"]}
                          for w in wanted for it in all_items if it.get("id") == w]
            else:
                chosen = portfolio.select(all_items, str(jd.get("text") or ""))
            blk = portfolio.block(chosen)
            runlog.progress(rid, 18, "picking the projects this posting asks for")
            for u in portfolio.used(chosen):
                runlog.line(rid, "[portfolio] %s%s -> matched: %s"
                            % (u.get("title") or "(untitled)",
                               (" (%s)" % u["org"]) if u.get("org") else "",
                               ", ".join(u.get("matched") or []) or "chosen by you"))
            if blk:
                ptxt += blk
                port_used = portfolio.used(chosen)
            elif all_items:
                port_note = ("none of the %d project(s) in the portfolio matched this posting, so "
                             "none were used - an honest empty is better than padding"
                             % len(all_items))
        except Exception as e:                       # a portfolio fault must never fail a run
            port_note = "the portfolio could not be read (%s)" % type(e).__name__

    if len(ptxt.strip()) < 60:
        raise HTTPException(status_code=400,
                            detail="profile is too thin to tailor from (we need the candidate's "
                                   "real experience; we will not invent it)")

    jid = req.job_id or _new_job_id(jd.get("company", ""), jd.get("title", ""))
    if not JOB_ID_RE.match(jid):
        raise HTTPException(status_code=400, detail="invalid job_id")
    outdir = job_dir(req.email, jid)
    os.makedirs(outdir, exist_ok=True)
    # RE-TAILORED IN PLACE (the 2026-12-19 repair): the documents this folder held are REPLACED. Files the
    # old manifest listed as resume/cover letter are removed first, so a renamed employer can never leave
    # the bad "AWS Certified Cloud Practitioner" letter beside the new one on the same card.
    _oldm = os.path.join(outdir, "job.json")
    if req.job_id and os.path.isfile(_oldm):
        try:
            with open(_oldm, encoding="utf-8") as _fh:
                _old = json.load(_fh) or {}
            for _f in _old.get("files") or []:
                _f = os.path.basename(str(_f))
                if _f.startswith(("resume_", "cover_letter_")) and _f.endswith((".pdf", ".docx")):
                    try:
                        os.remove(os.path.join(outdir, _f))
                    except FileNotFoundError:
                        pass
            runlog.line(rid, "[retailor] rebuilding %s in place - the previous documents were removed" % jid)
        except Exception as e:
            runlog.line(rid, "[retailor] the previous manifest could not be read (%s) - files are overwritten" % type(e).__name__)

    # 4-MODEL CONSENSUS. One model AUTHORS, a DIFFERENT model from a DIFFERENT VENDOR AUDITS
    # against the JD + profile, then the author revises - bounded rounds. This replaced a single
    # call per document whose answer WAS the document: nothing measured whether the draft was
    # thin, nothing checked it against the JD, and a well-formed nothing rendered as a finished
    # resume. resume_consensus owns the chain, the depth floors and the guardrail that an audit can
    # never empty or gut a document. It never raises: partial success is legible.
    runlog.progress(rid, 30, "four-model consensus: author -> independent auditor -> revision")

    def _chain_event(**f):
        """One line per thing the chain DID. A rejected draft is the most useful line in the log:
        it names the model, the document, the depth measured and the reason it was refused."""
        e = f.get("evt")
        if e == "chain":
            runlog.line(rid, "[chain] %s | rounds=%s | cover=%s"
                        % (", ".join(f.get("models") or []), f.get("rounds"),
                           f.get("cover_format")))
        elif e == "author":
            runlog.line(rid, "[author] %s is writing: %s"
                        % (f.get("model"), ", ".join(f.get("asked_for") or [])))
        elif e == "draft":
            runlog.line(rid, "[draft] %-8s %-22s %s  depth=%s  %dms%s"
                        % (f.get("doc"), f.get("model"),
                           "ACCEPTED" if f.get("ok") else "REJECTED",
                           f.get("depth"), int(f.get("ms") or 0),
                           ("  <- %s" % f.get("why")) if not f.get("ok") else ""))
        elif e == "audit":
            if f.get("status") == "start":
                runlog.line(rid, "[audit] %s (%s) is reviewing - it did not write either document"
                            % (f.get("auditor"), f.get("vendor")))
            else:
                runlog.line(rid, "[audit] SKIPPED: %s" % f.get("why"))
        elif e == "revision":
            runlog.line(rid, "[revise] %-8s %-22s %s%s"
                        % (f.get("doc"), f.get("model"),
                           "applied" if f.get("applied") else "REFUSED",
                           ("  <- %s" % f.get("why")) if not f.get("applied") else ""))
        runlog.event(rid, **dict(f, evt="tailor_" + str(f.get("evt") or "step")))

    # THE POSTING'S LANGUAGE AND HIS REASON #1 travel to the writers inside the jd (keys with "_").
    lang = fix.get("lang") or doclang.detect(str(jd.get("text") or ""))
    sig, sig_translate = signature_for(req.email, ptxt, lang)
    runlog.line(rid, "[language] the posting is %s - both documents are written in %s"
                % (doclang.labels(lang)["language_name"], doclang.labels(lang)["language_name"]))
    runlog.line(rid, "[top5] reason #1: %s" % ("his own statement, word for word" if sig and not sig_translate else
                                               "his own statement, translated by the model" if sig else
                                               "none on file - the models write all five"))
    if sig and sig not in ptxt:
        # a statement from the profile BANK is his fact like any other: the auditor must be able to find it
        ptxt += "\n\n## cover_letter\n- signature_reason: %s\n" % sig.replace("\n", " ")
    # A US OR CANADIAN JOB (his rule, 2026-12-19): his own paragraph - CyberGod LLC in Delaware, the US
    # companies he worked for, based in Germany, B2B freelancer since 2019, US/Canadian hours, no visa needed -
    # is PRINTED BY CODE in the letter, word for word from candidate.md `## us_presence` (us_cover_letter_note).
    from . import usjob as _us, coverguard as _cg, jd_ingest as _ji
    _was = str(jd.get("company") or "")
    jd["company"] = await _ji.employer_name(_was, str(jd.get("url") or ""))
    if jd["company"] != _was:
        runlog.line(rid, "[employer] the posting names %s (the link said only %r)" % (jd["company"], _was))
    na = _us.north_america(str(jd.get("location") or ""), str(jd.get("text") or ""), str(jd.get("title") or ""))
    region_note = (_us.presence(ptxt).get("us_cover_letter_note", "") if na else "").strip()
    if na:
        runlog.line(rid, "[region] %s job - %s" % (na, "his US/Canada paragraph is printed in the letter" if region_note
                                                       else "NO us_cover_letter_note in the profile - nothing printed"))
    if country == "IL" and lang.startswith("en"):
        region_note = _us.presence(ptxt, "il_presence").get("il_cover_letter_note", "").strip()
        runlog.line(rid, "[region] Israel job - %s" % ("his paragraph for Israel is printed in the letter" if region_note else "NO il_cover_letter_note in the profile - nothing printed"))
    # OUTSIDE THE EU HE WORKS THROUGH HIS OWN COMPANY (26 Dec 2026): his paragraph, by code. A model had written "I do not hold UK right to work" instead.
    b2b = "" if na or not lang.startswith("en") else _cg.b2b(str(jd.get("location") or ""), str(jd.get("text") or ""), str(jd.get("title") or ""))
    if b2b:
        region_note = _us.presence(ptxt, "b2b_presence").get("b2b_cover_letter_note", "").strip()
        runlog.line(rid, "[region] %s job - %s" % (b2b, "his paragraph about his own company is printed in the letter" if region_note
                                                        else "NO b2b_cover_letter_note in the profile - nothing printed"))
    # THEIR TASK FIRST (26 Dec 2026, approach.py): code reads the tasks out of the posting, a model may point at one.
    from . import approach as _apr
    _found = _apr.tasks(str(jd.get("text") or ""), str(jd.get("title") or ""))
    main_task = await _apr.choose(_found, str(jd.get("title") or ""))
    runlog.line(rid, "[task] %s" % ('their main task (picked by %s of %d): "%s"' % (main_task["by"], len(_found), main_task["quote"]) if main_task else
                                    "the posting names no clear task - the letter opens as before"))
    jd_for_models = dict(jd, _lang=lang, _signature=sig, _signature_translate=sig_translate, _region_note=region_note,
                         _main_task=main_task.get("quote", ""))
    # THE KIND OF ROLE (28 Dec 2026, his words: "the resumes and cover letter need to be adjusted"): his own facts for presales, director, business development, innovation, telecom
    from . import wanted as _wa
    role_kind, role_block = _wa.focus(str(jd.get("title") or ""), str(jd.get("text") or ""), ptxt)
    if role_kind:
        runlog.line(rid, "[role] %s role%s" % (role_kind, ": your facts for it lead the profile" if role_block else " - no facts for it in ## role_focus"))
    # HIS OWN PAPERS FIRST (31 Dec 2026, reuse.py). What he added for this one job (answers, files, chosen projects) needs a writer
    from . import reuse as _ru
    con, _why = (None, "he asked for new ones") if req.fresh else (None, "this run has facts of its own") if (answered or ev_used or link_used or req.portfolio_ids or not RC.is_top5(req.cover_format)) else await _ru.take(
        req.email, jid, jd, lang, country, bl_sha, role_block + ptxt, _bl.get(req.email, country).get("text", "") if bl_sha else "", main_task.get("quote", ""), doclang.split_reason(sig) if (sig and not sig_translate) else None)
    runlog.line(rid, "[reuse] %s: %s" % ("YES, no writer needed" if con else "no, the models write", _why))
    con = con or await RC.tailor(role_block + ptxt, jd_for_models, cover_format=req.cover_format, on_event=_chain_event)
    runlog.progress(rid, 70, "documents drafted, audited and revised")
    tailored = con["resume"] or {}
    cover = con["cover"] or {}
    sig_pair = doclang.split_reason(sig) if (sig and not sig_translate) else None
    if sig_pair:
        cover = fix_first_reason(cover, sig_pair)
    # "I", NOT "HE", AND THE RIGHT HOME (28 Dec 2026, firsthand.py): letters had gone out with "he moved 400 applications" and with his Israeli number
    from . import firsthand as _fh
    _me = _basics(req.profile)
    _home, _tel = (", ".join(x for x in (_me.get("city") or "Germany", _me.get("country")) if x), str(_me.get("phone") or "")) if country != "IL" else ("", "")
    _place = lambda t: _fh.at_home(t, country, _home, _tel)  # noqa: E731
    _keep1 = dict((cover.get("reasons") or [{}])[0]) if sig_pair and cover.get("reasons") else None
    _was = json.dumps(cover, ensure_ascii=False, sort_keys=True, default=str)
    cover = _fh.everywhere(cover, lambda t: _place(_fh.i_say(t, _me.get("name", "")) if lang.startswith("en") else t))
    tailored = _fh.everywhere(tailored, _place)
    if _keep1:
        cover["reasons"][0] = _keep1
    if json.dumps(cover, ensure_ascii=False, sort_keys=True, default=str) != _was:
        runlog.line(rid, "[letter] put right by code: written as I, without a passport line, with the address of this country")
    if not str(cover.get("close") or "").strip() and con["cover"]:
        cover["close"] = _cg.END.get(lang[:2], _cg.END["en"])
    cover, _gone = _cg.clean(cover, lang, first_is_his=bool(sig_pair))
    for _g in _gone:
        runlog.line(rid, "[letter] taken out or ended properly: %s" % _g)

    approach_rec = {}
    if main_task:
        approach_rec = {"task": main_task["quote"], "by": main_task["by"], "opening_ok": _apr.opens_with(cover.get("opening", ""), main_task["quote"])}
        runlog.line(rid, "[task] the letter %s" % ("opens with their task" if approach_rec["opening_ok"] else "does NOT open with their task (the writer chose another first sentence)"))

    errors = dict(con["errors"])
    if not con["resume"] and not con["cover"]:
        # EVERY model in the chain failed the contract or the depth floor for BOTH documents.
        # Report what each one actually said instead of a generic 502 - "the model failed" is a
        # conclusion, not an observation.
        raise HTTPException(status_code=502,
                            detail={"error": "no model in the chain produced a usable document",
                                    "per_document": errors, "attempts": con["attempts"]})

    # WHAT IS NOT IN HIS FACTS IS NOT IN HIS PAPERS (28 Dec 2026, truth.py): "99.9% uptime", "within 48 hours" and stars had gone out
    from . import engagement as _eng, truth as _tr
    _btxt = _bl.get(req.email, country).get("text", "") if bl_sha else ""
    _ix = _tr.index("\n".join((_btxt, ptxt, role_block, region_note)))
    _pix = _tr.index(str(jd.get("text") or ""))
    for _w in _tr.letter(cover, _ix, _pix, dict(_tr.own_letter(_btxt), reasons_de=_tr.own_german(ptxt)), lang, bool(sig_pair), str(jd.get("title") or ""), str(jd.get("company") or "")):
        runlog.line(rid, "[truth] taken out of the letter, not in your facts: %s" % _w)
    reach = _tr.reach(_us.presence(ptxt, "letter_header"), country, lang, _eng.classify(str(jd.get("title") or ""), str(jd.get("text") or "")).get("group") == "contract")

    basics = _basics(req.profile)
    # A NORTH AMERICAN JOB GETS HIS US CONTACT BLOCK ON BOTH DOCUMENTS (2026-12-20, his Masabi job): CyberGod
    # LLC's Delaware address and his US phone, from `## us_presence` - by code, never left to a model.
    us_contact = _us.us_contact(_us.presence(ptxt)) if na else _us.il_contact(_us.presence(ptxt, "il_presence")) if country == "IL" else {}
    if not us_contact and not na and country != "IL":
        # GERMANY AND THE EU: his full address (28 Dec 2026, his words)
        _ct = _us.presence(ptxt, "contact")
        if _ct.get("address_line") and _ct.get("city"):
            basics = dict(basics, location=", ".join(x for x in (_ct["address_line"], ("%s %s" % (_ct.get("postal_code", ""), _ct["city"])).strip(), _ct.get("country", "")) if x))
    if us_contact:
        basics = dict(basics, **us_contact)
        runlog.line(rid, "[region] header uses his %s address: %s" % ("US" if na else "Israeli", us_contact.get("location")))
    elif na:
        runlog.line(rid, "[region] %s job but NO US address in ## us_presence - the header keeps the profile's" % na)
    _plists = _profile_lists(req.profile if isinstance(req.profile, str) else "")
    # MEASURED DEFECT, FIXED HERE: documents.py renders `highlights` (line 126) and `earlier`
    # (line 157), and this struct never set either. So the 3-5 CAR highlights that are supposed to
    # LEAD the resume - the top third a recruiter reads in the first 7 seconds - were requested
    # from the model, returned, and thrown away. Worse, `earlier` is the ONLY mechanism that keeps
    # a demoted employer in the document, so every older employer was silently absent from the
    # rendered file while `_missing_employers(tailored)` inspected the model's ANSWER and reported
    # clean. The manifest said the employers were there; the DOCX did not have them.
    # `all_employers` is carried so the employer-drop check runs against what was RENDERED.
    resume_struct = {
        "basics": basics,
        "lang": lang,
        "headline": tailored.get("headline") or "",
        "summary": tailored.get("summary") or _pget(req.profile, "summary", ""),
        "highlights": tailored.get("highlights") or _pget(req.profile, "highlights", []),
        "skills": tailored.get("skills") or _pget(req.profile, "skills", []),
        "experience": tailored.get("experience") or _pget(req.profile, "experience", []),
        "earlier": tailored.get("earlier") or [],
        "all_employers": tailored.get("all_employers") or [],
        "education": _pget(req.profile, "education", []) or _plists["education"],
        "certifications": _pget(req.profile, "certifications", []) or _plists["certifications"],
        "languages": _pget(req.profile, "languages", []) or _plists["languages"],
    }
    # HIS ROLES, BY CODE (2026-12-20): with a baseline, every job title, employer and date range is the baseline's,
    # in its order - the model renamed "Founder and Senior Programme Manager" to "Principal Technical Architect" for
    # an SAP project manager job. The model's tailored bullets survive for every role it matched.
    bl_roles_n = 0
    if bl_sha:
        _bt = _bl.get(req.email, country).get("text", "")
        _roles = _bl.parse_roles(_bt)
        if _roles:
            resume_struct["experience"], _notes = _bl.enforce_roles(resume_struct["experience"], _roles)
            bl_roles_n = len(_roles)
            _early = _bl.earlier_line(_bt)
            if _early:
                resume_struct["earlier"] = _early
            resume_struct["all_employers"] = [r["company"] for r in _roles]
            for _n in _notes:
                runlog.line(rid, "[baseline] " + _n)
            runlog.line(rid, "[baseline] experience = the baseline's %d roles, in its order" % len(_roles))
    for _w in _tr.resume(resume_struct, _ix, _pix, _bl.parse_roles(_btxt), _tr.own_summary(_btxt), lang):
        runlog.line(rid, "[truth] taken out of the resume, not in your facts: %s" % _w)
    if reach:
        resume_struct["reach"] = {"line": reach["line"], "links": reach["links"][:1]}
    # MEASURED DEFECT, FIXED HERE (2026-09-22): this struct carried ONLY `paragraphs`, so a TOP-5
    # letter -- whose entire body lives in `reasons`, with `opening` and `close` around it -- was
    # rendered as a header, a salutation, "Sincerely" and NOTHING IN BETWEEN. The model wrote five
    # reasons, the contract accepted them, documents.py knows how to draw them, and this dict threw
    # them on the floor in between. It is the same defect the resume had with `highlights` and
    # `earlier`, one comment block further up, which is why the suite now reads the RENDERED
    # document rather than trusting the struct.
    cover_struct = {
        "basics": basics,
        "lang": lang,
        "headline": tailored.get("headline") or "",
        "banner": banner_for(req.email),
        "signature_reason": list(sig_pair) if sig_pair else None,
        "region_note": region_note,
        "company": jd.get("company", ""),
        "job_title": jd.get("title", ""),
        "salutation": cover.get("salutation") or "Hiring Team",
        "paragraphs": cover.get("paragraphs") or [],
        "reasons": cover.get("reasons") or [],
        "opening": cover.get("opening") or "",
        "close": cover.get("close") or "",
        "closing": cover.get("closing") or "Sincerely,",
        "reach": reach,
        "salary_line": reach.get("salary", ""),
    }

    photo = _photo_path(req.email) if req.use_photo else ""
    # HOW MANY TIMES HAS THIS EMPLOYER + ROLE ALREADY BEEN TAILORED? That decides the `_2` suffix,
    # and it is counted from what is ON DISK rather than from a counter, so it survives a restart
    # and cannot drift away from the files it names.
    # WHO IS THIS FOR? A LADDER, most certain first — the same shape as the answer ladder in the
    # apply engine, and for the same reason: a guess is only allowed where nothing better exists.
    #   1. the ATS/JSON-LD parser or the pasted text's own header (jd_ingest.sniff_title_company)
    #   2. THE MODEL, reading the posting — accepted ONLY if the name appears VERBATIM in it
    #   3. the posting's address (`app.civi.co.il` -> civi)
    # Every rung is recorded in `company_source`, so a guess is never mistaken for the JD's own word,
    # and NONE of this reaches the resume or the cover letter: those are written from the JD.
    _emp = str(jd.get("company") or "").strip()
    _emp_src = "jd" if _emp else ""
    if not _emp:
        _emp = await _company_from_model(str(jd.get("text") or ""))
        _emp_src = "llm" if _emp else ""
    if not _emp:
        _emp = docnames.employer_from_url(str(jd.get("url") or ""))
        _emp_src = "url" if _emp else "none"
    _seq = docnames.next_seq(_prior_jobs(req.email, exclude=jid), _emp, jd.get("title", ""))
    # "Application for <position> at <company>" on BOTH documents (2026-12-19) - the employer from the ladder.
    _app = doclang.application_line(jd.get("title", ""), _emp, lang)
    for _st in (resume_struct, cover_struct):
        _st["application"], _st["job_title"], _st["company"] = _app, jd.get("title", ""), _emp
    runlog.line(rid, "[header] %s | %s | %s" % (basics.get("name") or "NO NAME", _app or "no application line",
                                                resume_struct.get("headline") or "no headline"))
    written = documents.write_all(resume_struct, cover_struct, outdir, photo=photo,
                                  company=_emp, title=jd.get("title", ""), seq=_seq)
    if written.get("errors"):
        errors.update(written["errors"])
    if not written.get("files"):
        raise HTTPException(status_code=500, detail="document rendering failed: %s" % errors)
    # THE GUARDRAIL READS THE DELIVERED FILES (class: read the delivered artifact). A US/Canadian job whose
    # documents lack his US address or his paragraph is named on the card - never silently shipped again.
    region_problems = region_check(na, region_note, us_contact, written.get("files") or {})
    for _p in (written.get("files") or {}).values():
        _bad = _fh.wrong_home(_docx_text(_p), country) if str(_p).endswith(".docx") else ""
        if _bad:
            region_problems.append("his Israeli address or phone (%s) stands in %s, a job that is not in Israel" % (_bad, os.path.basename(str(_p))))
    for rp in region_problems:
        runlog.line(rid, "[region] CHECK FAILED: %s" % rp)
    text_problems = []
    for _p in (written.get("files") or {}).values():
        if str(_p).endswith(".docx"):
            _t, _cl = _docx_text(_p), os.path.basename(str(_p)).startswith("cover_letter")
            if _tr.marks(_t):
                text_problems.append("%s in %s" % (_tr.marks(_t), os.path.basename(str(_p))))
            text_problems += _tr.missing(_t, reach, _cl)
    for _w in text_problems:
        runlog.line(rid, "[text] CHECK FAILED: %s" % _w)
    _cv = next((p for p in (written.get("files") or {}).values()
                if os.path.basename(str(p)).startswith("cover_letter") and str(p).endswith(".docx")), "")
    shape_problems = text_problems + (cover_shape(_cv, basics.get("name", ""), lang, region_note, reach.get("salary", ""))
                      if _cv else ["no cover letter .docx was written"])
    runlog.line(rid, "[layout] cover letter %s" % ("matches his example" if not shape_problems else
                                                   "DIFFERS from his example: " + "; ".join(shape_problems)))

    manifest = {
        "job_id": jid,
        "email": req.email,          # daily_report attributes the job to a person
        "created": int(t0),
        "elapsed_ms": int((time.time() - t0) * 1000),
        # `company` may be DERIVED from the posting URL when the JD named nobody; `company_source`
        # says which, so a reader (and the Pipeline) never mistakes a guess for the JD's own word.
        "jd": dict({k: jd.get(k, "") for k in ("title", "company", "location", "source", "url", "note")},
                   company=_emp, company_source=_emp_src),
        # WHO wrote it and WHO reviewed it. A reader must be able to see that the auditor was not
        # the author, without taking our word for it.
        "models": {"resume": con["authors"].get("resume"), "cover": con["authors"].get("cover"),
                   "auditor": con["audit"].get("auditor"),
                   "auditor_vendor": con["audit"].get("auditor_vendor")},
        "attempts": con["attempts"],
        "files": sorted(os.path.basename(p) for p in written["files"].values()),
        # THE NAMING IS PART OF THE RECORD. `revise` rebuilds the same documents and must write the
        # SAME filenames; recomputing the sequence there would name a job `_2` that is already `_1`
        # and leave two half-current sets of files in one folder.
        "doc_naming": {"company": jd.get("company", ""), "title": jd.get("title", ""), "seq": _seq},
        "keywords_matched": tailored.get("keywords_matched") or [],
        "gaps": tailored.get("gaps") or [],
        # The employer-drop check now runs on the RENDERED struct, not on the model's answer -
        # the struct is what became the DOCX, and those were not the same thing (see above).
        "warnings": (_truth_check(resume_struct, req.profile)
                     + ["Employer missing from the resume: %s" % m
                        for m in _missing_employers(resume_struct)]
                     + _audit_warnings(con) + region_problems
                     + ["Cover letter layout: %s" % x for x in shape_problems]),
        "employers_missing": _missing_employers(resume_struct),
        # THE CONSENSUS RECORD. Never hidden: the auditor's corroborated findings, what it flagged
        # that we REFUSED to act on, and every rejected revision. Hiding these would defeat the
        # point of having an adversarial reviewer at all.
        "audit": con["audit"],
        "audit_rounds": con["audit_rounds"],
        "reused": con.get("reused") or None,
        "audit_refused": con["audit_refused"],
        "quality": con["quality"],
        "consensus_ms": con["elapsed_ms"],
        "answers_used": len(answered),
        "cover_format": ("top5" if RC.is_top5(req.cover_format) else "letter"),
        "language": lang,
        "region": na,
        "country": country,
        "country_by": "him" if fix else "code",
        "region_note_used": bool(region_note),
        "approach": approach_rec,
        "b2b": b2b,
        "cover_clean": _cg.CLEAN_V,             # coverguard.clean has read this letter
        "baseline_sha": bl_sha,
        "baseline_roles": bl_roles_n,
        "region_contact": us_contact.get("location", ""),
        "region_check": "ok" if (na or country == "IL") and not region_problems else ("FAILED" if region_problems else "n/a"),
        "signature": ("verbatim" if sig_pair else "translated" if sig else "none"),
        "banner_used": bool(cover_struct.get("banner")),
        "cover_layout": COVER_LAYOUT,
        "cover_shape": "ok" if not shape_problems else "FAILED",
        "cover_shape_problems": shape_problems,
        "whatsapp": reach.get("whatsapp", ""),
        "header": {"name": basics.get("name", ""), "application": _app},
        # WHICH PROJECTS WENT IN, AND WHY THEY WERE PICKED. A derived fact is labelled as derived:
        # `matched` carries the posting's own words that selected each project, so he can see the
        # reasoning and drop anything he disagrees with.
        "portfolio_used": port_used,
        "portfolio_note": port_note,
        "evidence_used": ev_used,
        "links_used": link_used,
        "link_notes": link_notes,
        "photo_used": bool(photo),
        "errors": errors,
    }
    # THE RUN LOG BECOMES AN ARTIFACT. Live in the browser AND a .txt beside the documents, so the
    # record outlives the tab -- an incident tool one command away from being lost is a lesson this
    # estate has already paid for once.
    for w in (manifest.get("warnings") or []):
        runlog.line(rid, "[truth-check] %s" % w)
    if not (manifest.get("warnings") or []):
        runlog.line(rid, "[truth-check] no invented facts found against the profile")
    for f_ in manifest.get("files") or []:
        runlog.line(rid, "OK  %s" % f_)
    _spend1 = None
    try:
        from . import llm_meter as _lm2
        _u2 = _lm2.usage(req.email)
        _spend1 = _u2[0] if _u2 else None
    except Exception:
        _spend1 = None
    if _spend0 is not None and _spend1 is not None:
        runlog.event(rid, evt="tailor_cost", run_usd=round(max(0.0, _spend1 - _spend0), 6),
                     day_usd=round(_spend1, 6), cap_usd=getattr(_lm2, "DAILY_USD", None),
                     user=req.email)
    else:
        runlog.line(rid, "[cost] the meter could not be read for this run - NOT zero, unknown")
    runlog.event(rid, evt="tailor_done", job_id=jid, files=len(manifest.get("files") or []),
                 elapsed_ms=manifest["elapsed_ms"], warnings=len(manifest.get("warnings") or []),
                 user=req.email)
    runlog.done(rid, "TAILORING COMPLETE")
    _log_name = docnames.slug("run_log_%s_%s" % (_emp or "job", jd.get("title", "") or "role"))[:60]
    _log_path = runlog.write_file(
        rid, os.path.join(outdir, "%s.txt" % (_log_name or "run_log")),
        header="JobHuntWOW run log - %s - %s - %s"
               % (_emp or "(employer not named)", jd.get("title", "") or "(role not named)",
                  time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(t0))))
    if _log_path:
        manifest["files"] = sorted(set(list(manifest.get("files") or [])
                                       + [os.path.basename(_log_path)]))
        manifest["run_log"] = os.path.basename(_log_path)

    _write_json(os.path.join(outdir, "job.json"), manifest)
    _write_json(os.path.join(outdir, "tailored.json"),
                {"resume": resume_struct, "cover": cover_struct})
    # THE CORRELATION, IN A ROW THAT CAN BE QUERIED. The manifest is one file in one folder; the
    # tracker is what the digest, the Pipeline and the CRM read -- and it is the only place the
    # PASTED job description is kept, which until now was not kept anywhere at all.
    # Best-effort by construction: bookkeeping must never cost him a tailored resume.
    try:
        from . import tracker as _tracker
        _tracker.record_tailored(manifest, jd_text=str(jd.get("text") or ""),
                                 files=manifest.get("files") or [])
    except Exception as _e:                       # pragma: no cover - never breaks the request
        print("[tracker] record_tailored skipped: %r" % (_e,), flush=True)
    # WHAT HE IS APPLYING FOR, AS IT HAPPENS — his ask, 2026-09-21. Telegram only, best-effort:
    # a notification must never cost him a tailored resume, so every failure is printed and swallowed.
    # A card written AGAIN is not a new job (29 Dec 2026: 65 % of December's messages were the same jobs after a release)
    try:
        from . import alerts as _alerts
        _again = bool(req.job_id)
        _again or _alerts.observe_new_job(req.email, _emp, jd.get("title", ""),
                                url=str(jd.get("url") or ""),
                                pasted_chars=len(str(jd.get("text") or "")),
                                files=manifest.get("files") or [], seq=_seq)
    except Exception as _e:                       # pragma: no cover
        print("[usage] new-job notice skipped: %r" % (_e,), flush=True)
    return manifest


class ReviseReq(BaseModel):
    email: str
    job_id: str
    instruction: str
    use_photo: bool = False


@router.post("/revise")
async def revise(req: ReviseReq, _user: str = Depends(require_user)):
    """Iterate on documents already built: 'add Canonical back', 'shorter', 'more formal'.

    Editing the stored STRUCT (not regenerating from the JD) means the tailoring survives and the
    change is cheap. The truth rules still apply: the model may only rearrange, trim or reword
    what is already there.
    """
    if isinstance(_user, str):      # FastAPI injected the session identity: it wins over the body.
        req.email = _user           # (a direct in-process call gets the raw Depends marker; tests do that)
    outdir = job_dir(req.email, req.job_id)
    tp = os.path.join(outdir, "tailored.json")
    if not os.path.isfile(tp):
        raise HTTPException(404, "No such job for this account.")
    cur = json.load(open(tp, encoding="utf-8"))
    instruction = (req.instruction or "").strip()
    if not instruction:
        raise HTTPException(400, "Say what you want changed.")

    system = ("You edit an existing resume/cover-letter JSON. Apply ONLY the requested change. "
              "Never invent facts, never delete an employer, keep every key that exists. "
              "Return the SAME JSON shape, nothing else.")
    user = ("CURRENT DOCUMENT JSON:\n%s\n\nREQUESTED CHANGE:\n%s\n\n"
            "Return the complete updated JSON with keys 'resume' and 'cover'."
            % (json.dumps(cur)[:24000], instruction[:2000]))
    got = await _ask(system, user, 6500)
    if got.get("_error"):
        raise HTTPException(502, "The model could not apply that change: %s" % got["_error"])

    # A REVISE COULD PREVIOUSLY WRITE AN EMPTY DOCUMENT. Any dict was accepted, so a model that
    # answered {"resume": {}} overwrote a good resume with nothing and re-rendered a blank DOCX.
    # The same guardrail the consensus uses applies here: the edit must pass the contract, and it
    # may not silently lose an employer.
    prev_resume = cur.get("resume") or {}
    prev_cover = cur.get("cover") or {}
    resume_struct, cover_struct = prev_resume, prev_cover
    rejected = []
    cand_r = got.get("resume")
    if isinstance(cand_r, dict):
        cand_r = RC.normalise_resume(cand_r)
        # basics/education/certifications/languages are NOT the model's to rewrite - they come from
        # the profile, so they are carried over rather than trusted from the edit.
        for k in ("basics", "education", "certifications", "languages", "lang", "application", "job_title",
                  "company"):
            cand_r.setdefault(k, prev_resume.get(k))
        if not cand_r.get("headline"):
            cand_r["headline"] = prev_resume.get("headline", "")
        ok, why = RC.contract_ok_resume(cand_r)
        if not ok:
            rejected.append("resume edit rejected: %s - the previous version was kept" % why)
        else:
            lost = [c for c in RC.rendered_employers(prev_resume)
                    if not any(RC._norm(c) in RC._norm(x) or RC._norm(x) in RC._norm(c)
                               for x in RC.rendered_employers(cand_r))]
            # An EXPLICIT instruction to remove something IS authorisation - the candidate asked.
            # A drop that happens while doing something else is the bug this rule exists for.
            asked = bool(re.search(r"\b(remove|drop|delete|take out|kill)\b", instruction, re.I))
            if lost and not asked:
                rejected.append("resume edit rejected: it would have dropped %s and you did not "
                                "ask to remove anything - the previous version was kept"
                                % ", ".join(sorted(set(lost))[:6]))
            else:
                resume_struct = cand_r
    cand_c = got.get("cover")
    if isinstance(cand_c, dict):
        cand_c = RC.normalise_cover(cand_c)
        cand_c.setdefault("basics", prev_cover.get("basics"))
        for k in ("company", "job_title", "lang", "headline", "banner", "application", "signature_reason", "region_note"):
            cand_c.setdefault(k, prev_cover.get(k))
        cand_c = fix_first_reason(cand_c, prev_cover.get("signature_reason"))
        # An edit that touched only one reason must not lose the opening and the close around them.
        for k in ("opening", "close"):
            if not cand_c.get(k):
                cand_c[k] = prev_cover.get(k, "")
        # THE EDIT IS JUDGED IN THE FORMAT THE DOCUMENT WAS WRITTEN IN. A top-5 letter carries its
        # body in `reasons`, so judging it as prose rejects every edit with "fewer than 2
        # paragraphs" and silently keeps the old file -- and an edit the model DID make as prose
        # would quietly turn his five reasons back into four paragraphs. The format is read from
        # the job's own manifest: the run recorded it, so nothing has to be guessed here.
        _fmt = "letter"
        try:
            _mp = os.path.join(outdir, "job.json")
            if os.path.exists(_mp):
                with open(_mp, encoding="utf-8") as _fh:
                    _fmt = (json.load(_fh) or {}).get("cover_format") or "letter"
        except Exception:
            _fmt = "top5" if (prev_cover.get("reasons")) else "letter"
        # the document itself is the last word on its own shape: five reasons are a top-5 letter, and an
        # older prose letter (written before every letter became top 5) is edited as the prose it is
        if prev_cover.get("reasons"):
            _fmt = "top5"
        elif prev_cover.get("paragraphs"):
            _fmt = "letter"
        ok, why = RC.contract_ok_cover(cand_c, fmt=_fmt)
        if not ok:
            rejected.append("cover-letter edit rejected: %s - the previous version was kept" % why)
        else:
            cover_struct = cand_c
    for r in rejected:
        print("[revise] %s" % r, file=sys.stderr)
    photo = _photo_path(req.email) if req.use_photo else ""
    # THE SAME FILENAMES AS THE FIRST BUILD — read from the manifest, never recomputed here.
    _prev = {}
    try:
        with open(os.path.join(outdir, "job.json"), encoding="utf-8") as _f:
            _prev = (json.load(_f) or {}).get("doc_naming") or {}
    except Exception:
        _prev = {}
    written = documents.write_all(resume_struct, cover_struct, outdir, photo=photo,
                                  company=_prev.get("company", ""), title=_prev.get("title", ""),
                                  seq=int(_prev.get("seq") or 1))
    _write_json(tp, {"resume": resume_struct, "cover": cover_struct})

    manifest = {}
    mp = os.path.join(outdir, "job.json")
    if os.path.isfile(mp):
        manifest = json.load(open(mp, encoding="utf-8"))
    manifest.update({
        "files": sorted(os.path.basename(x) for x in written["files"].values()),
        "errors": written["errors"],
        "revised": instruction[:200],
        "revise_model": got.get("_model_role"),
        "revise_rejected": rejected,
        "employers_missing": _missing_employers(resume_struct),
        "warnings": (["Employer missing from the resume: %s" % m
                      for m in _missing_employers(resume_struct)] + rejected),
        "photo_used": bool(photo),
    })
    _write_json(mp, manifest)
    return manifest


class AppliedReq(BaseModel):
    email: str
    job_id: Optional[str] = ""
    url: Optional[str] = ""
    company: Optional[str] = ""
    title: Optional[str] = ""
    status: Optional[str] = "applied"
    note: Optional[str] = ""


@router.post("/applied")
def mark_applied(req: AppliedReq, _user: str = Depends(require_user)):
    """The local apply engine reports what it actually submitted, so the Pipeline is real.

    Writes into the job's own manifest when we know the job_id (documents were generated here),
    otherwise creates a stub record - an application driven from a pasted URL still belongs in
    the funnel.
    """
    if isinstance(_user, str):      # FastAPI injected the session identity: it wins over the body.
        req.email = _user           # (a direct in-process call gets the raw Depends marker; tests do that)
    from . import tracker as _own
    if isinstance(_user, str) and req.job_id and _own.get(req.job_id) and not _own.is_mine(_own.get(req.job_id), _user):
        raise HTTPException(404, "No such job for this account.")      # record_sent() below writes by id only
    d = user_dir(req.email)
    os.makedirs(d, exist_ok=True)
    jid = req.job_id or _new_job_id(req.company or "", req.title or "")
    outdir = job_dir(req.email, jid)
    os.makedirs(outdir, exist_ok=True)
    mp = os.path.join(outdir, "job.json")
    man = {}
    if os.path.isfile(mp):
        try:
            man = json.load(open(mp, encoding="utf-8"))
        except Exception:
            man = {}
    man.setdefault("job_id", jid)
    man.setdefault("email", req.email)
    man.setdefault("created", int(time.time()))
    jd = man.get("jd") or {}
    jd.update({k: v for k, v in (("company", req.company), ("title", req.title),
                                 ("url", req.url)) if v})
    man["jd"] = jd
    man["applied"] = {"at": int(time.time()), "status": req.status or "applied",
                      "note": (req.note or "")[:500], "url": req.url or ""}
    _write_json(mp, man)
    # The SAME row the Tailor page created now carries the submission, so one application is one
    # record from job description to sent — which is what the daily digest reports.
    try:
        from . import tracker as _tracker
        _tracker.record_sent(jid, email=req.email, url=req.url or "", employer=req.company or "",
                             title=req.title or "", status=(req.status or "applied"),
                             note=req.note or "", ats=_tracker.ats_of(req.url or ""))
    except Exception as _e:                       # pragma: no cover - never breaks the request
        print("[tracker] record_sent skipped: %r" % (_e,), flush=True)
    return {"ok": True, "job_id": jid, "status": man["applied"]["status"]}


@router.get("/jobs")
def list_jobs(email: str = Depends(require_user)):
    """Every job this user has generated, newest first."""
    base = user_dir(email)
    if not os.path.isdir(base):
        return {"count": 0, "jobs": []}
    jobs = []
    for name in sorted(os.listdir(base), reverse=True):
        if not JOB_ID_RE.match(name) or not os.path.isdir(os.path.join(base, name)):
            continue
        item = {"job_id": name}
        mf = os.path.join(base, name, "job.json")
        if os.path.exists(mf):
            try:
                with open(mf, encoding="utf-8") as f:
                    m = json.load(f)
                jd = m.get("jd", {}) or {}
                item.update({"jd": jd, "created": m.get("created"),
                             "title": jd.get("title", ""), "company": jd.get("company", ""),
                             "files": m.get("files", []), "warnings": m.get("warnings", []),
                             # the Pipeline needs to know what was actually SENT, not just built
                             "applied": m.get("applied")})
            except Exception:
                item["note"] = "manifest unreadable"
        jobs.append(item)
    return {"count": len(jobs), "jobs": jobs}


@router.get("/artifacts/{job_id}")
def artifacts(job_id: str, email: str = Depends(require_user)):
    """List the generated files for one job (with sizes + download URLs)."""
    d = job_dir(email, job_id)
    if not os.path.isdir(d):
        raise HTTPException(status_code=404, detail="job not found")
    files = []
    for name in sorted(os.listdir(d)):
        p = os.path.join(d, name)
        if not os.path.isfile(p) or not FILE_RE.match(name):
            continue
        files.append({"name": name, "bytes": os.path.getsize(p),
                      "url": "/api/electronic/artifacts/%s/%s" % (job_id, name)})
    manifest = {}
    mp = os.path.join(d, "job.json")
    if os.path.exists(mp):
        try:
            with open(mp, encoding="utf-8") as f:
                manifest = json.load(f)
        except Exception:
            manifest = {"note": "manifest unreadable"}
    return {"job_id": job_id, "files": files, "manifest": manifest}


def one_file(email: str, job_id: str) -> bytes:
    """The cover letter and the resume of this job as ONE PDF, the letter first (2026-12-25). Joined when it is asked for, so
    it is always made of the two files that are on the card now. ValueError when one of them is missing or unreadable."""
    import io
    from pypdf import PdfReader, PdfWriter
    d = job_dir(email, job_id)
    names = sorted(f for f in (os.listdir(d) if os.path.isdir(d) else []) if f.endswith(".pdf"))
    out = PdfWriter()
    for kind in ("cover_letter", "resume"):
        hit = [f for f in names if f.startswith(kind)]
        if not hit:
            raise ValueError("no %s PDF on this card" % kind)
        try:
            pages = PdfReader(os.path.join(d, hit[0])).pages
            if not len(pages):
                raise ValueError("no pages")
            for p in pages:
                out.add_page(p)
        except Exception as e:
            raise ValueError("%s: %s" % (hit[0], type(e).__name__))
    b = io.BytesIO()
    out.write(b)
    return b.getvalue()


@router.get("/artifacts/{job_id}/{filename}")
def artifact(job_id: str, filename: str, email: str = Depends(require_user)):
    """Download one generated file. Path traversal is impossible: the name is allow-listed."""
    if not FILE_RE.match(filename or "") or not (
            filename in ALLOWED_FILES or docnames.looks_generated(filename)):
        raise HTTPException(status_code=400, detail="unknown artifact")
    d = job_dir(email, job_id)
    p = os.path.join(d, filename)
    # belt and braces: the resolved path must still be inside the user's job dir
    if os.path.commonpath([os.path.realpath(p), os.path.realpath(d)]) != os.path.realpath(d):
        raise HTTPException(status_code=400, detail="unknown artifact")
    if not os.path.isfile(p):
        raise HTTPException(status_code=404, detail="artifact not found")
    ext = os.path.splitext(filename)[1].lower()
    return FileResponse(p, media_type=MIME.get(ext, "application/octet-stream"), filename=filename)
