"""KEEP candidate.md UP TO DATE (2026-12-12, his order: "It MUST BE UPDATED WITH ALL THE NEW QUESTIONS AND
NEW INFORMATION"). Run by `python ship.py` on every ship, before the commit:

    twin memory.sqlite  --(worker uploads answers_json every minute)-->  jobhw.org
    jobhw.org /api/autopilot/worker/answers  --(this, with AUTOPILOT_TOKEN)-->  candidate.md `## learned_answers`

* ADD-ONLY: a question already in the section is never rewritten - a line there is HIS (he may have
  corrected it), and the engine reads candidate.md FIRST. New questions are appended as
  `- question :: answer`.
* Never a secret (learned.is_secret, the one rule), never a question ABOUT one employer
  (memory._about_employer), never an empty answer.
* Never fatal: no token, no network, no section -> says so and changes nothing.
The engine does not wait for this: every answer is live in memory.sqlite the second it is stored
(intents.learned_answers reads both). This makes it visible, editable and committed.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CAND = os.path.join(HERE, "agent", "userdata", "candidate.md")
SECTION = "learned_answers"


def _env(name: str) -> str:
    if os.getenv(name):
        return os.environ[name]
    try:
        for ln in open(os.path.join(HERE, ".env"), encoding="utf-8"):
            if ln.startswith(name + "="):
                return ln.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return ""


def testing() -> bool:
    """A TEST NEVER TALKS TO THE REAL SITE (28 Dec 2026): test_gate_integrity.py runs ship.main() with the steps stubbed; this module was not, so the TEST sent his resumes to jobhw.org before the release."""
    return os.environ.get("JHW_TEST") == "1"


def fetch(base: str = "", token: str = "", opener=None) -> tuple:
    """-> (answers, rules). THE DATABASE FIRST (2026-12-14): GET /api/autopilot/worker/learned is his profile
    store on jobhw.org (profiles.py) - every answer from Telegram, the site chat and the forms, plus his
    standing rules. Falls back to the old answers_json blob only when that route does not exist yet (404)."""
    from urllib.error import HTTPError
    base = (base or _env("JHW_AUTOPILOT_API") or "https://jobhw.org").rstrip("/")
    token = token or _env("AUTOPILOT_TOKEN")
    if not token:
        raise RuntimeError("no AUTOPILOT_TOKEN in .env")
    op = opener or urllib.request.urlopen
    try:
        req = urllib.request.Request(base + "/api/autopilot/worker/learned", headers={"Authorization": "Bearer " + token})
        with op(req, timeout=20) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        ans = [a for a in (d.get("answers") or []) if isinstance(a, dict) and str(a.get("scope") or "global") == "global"]
        return ans, [r for r in (d.get("rules") or []) if isinstance(r, dict)]
    except HTTPError as e:
        if e.code != 404:
            raise
    req = urllib.request.Request(base + "/api/autopilot/worker/answers", headers={"Authorization": "Bearer " + token})
    with op(req, timeout=20) as r:
        d = json.loads(r.read().decode("utf-8", "replace"))
    return [a for a in (d.get("answers") or []) if isinstance(a, dict)], []


def merge_rules(md: str, rules: list) -> tuple:
    """PURE. reject_language:<x> rules -> '- X: None' in `## languages` (standing.languages reads it), add-only:
    a language line he wrote himself is never rewritten."""
    langs = [str(r.get("kind", "")).split(":", 1)[1] for r in rules or []
             if str(r.get("kind", "")).startswith("reject_language:")]
    if not langs:
        return md, []
    m = re.search(r"^##\s*languages\s*$(.*?)(?=^##\s|\Z)", md, re.M | re.S)
    if not m:
        md = md.rstrip("\n") + "\n\n## languages\n"
        m = re.search(r"^##\s*languages\s*$(.*?)(?=^##\s|\Z)", md, re.M | re.S)
    have = {x.group(1).strip().lower() for x in re.finditer(r"(?m)^\s*-\s*([A-Za-z ]+?)\s*:", m.group(1))}
    add = ["- %s: None   # a standing rule you gave Electronic (jobhw.org)" % l.title()
           for l in dict.fromkeys(langs) if l.lower() not in have]
    if not add:
        return md, []
    block = m.group(1).rstrip("\n") + "\n" + "\n".join(add) + "\n\n"
    return md[:m.start(1)] + block + md[m.end(1):].lstrip("\n"), add


def _norm(q: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(q).lower()).strip()


def merge(md: str, answers: list, is_secret=None, about=None) -> tuple:
    """PURE. -> (new_md, added_questions). Add-only, into `## learned_answers` (created if absent)."""
    is_secret = is_secret or (lambda q, a: bool(re.search(r"password|passwort|secret|token|api.?key|\bpin\b", q, re.I)))
    about = about or (lambda q: False)
    m = re.search(r"^##\s*%s\s*$(.*?)(?=^##\s|\Z)" % SECTION, md, re.M | re.S)
    if not m:
        md = md.rstrip("\n") + "\n\n## %s\n# FILLED BY THE AUTOPILOT (learned_sync.py). Format: - question :: answer\n" % SECTION
        m = re.search(r"^##\s*%s\s*$(.*?)(?=^##\s|\Z)" % SECTION, md, re.M | re.S)
    have = {_norm(x.group(1)) for x in re.finditer(r"(?m)^\s*-\s*(.+?)\s*::", m.group(1))}
    add = []
    for a in answers:
        q = re.sub(r"\s+", " ", str(a.get("question") or "")).strip().replace("::", ":")
        v = re.sub(r"\s+", " ", str(a.get("answer") or "")).strip()
        if not q or not v or _norm(q) in have or is_secret(q, v) or about(q):
            continue
        have.add(_norm(q))
        add.append("- %s :: %s" % (q[:200], v[:500]))
    if not add:
        return md, []
    end = m.end(1)
    block = m.group(1).rstrip("\n") + "\n" + "\n".join(add) + "\n"
    new = md[:m.start(1)] + block + md[end:]
    return new, add


def sync(path: str = CAND, fetcher=None, say=print) -> int:
    """-> lines added to candidate.md (0 on any failure, said out loud)."""
    try:
        got = (fetcher or fetch)()
        answers, rules = got if isinstance(got, tuple) else (got, [])
    except Exception as e:
        say("  learned answers: not synced (%s: %s) - candidate.md unchanged" % (type(e).__name__, str(e)[:120]))
        return 0
    sys.path.insert(0, os.path.join(HERE, "agent", "flows"))
    try:
        import learned as LN
        is_secret = LN.is_secret
    except Exception:
        is_secret = None
    try:
        import memory as MEM
        about = MEM._about_employer
    except Exception:
        about = None
    try:
        import learned as _LN2
        _about0 = about or (lambda q: False)
        about = lambda q: bool(_about0(q) or _LN2.is_junk(q, ""))   # noqa: E731
        answers = [a for a in answers if not _LN2.is_junk(str(a.get("question") or ""), str(a.get("answer") or ""))]
    except Exception:
        pass
    md = open(path, encoding="utf-8").read()
    new, added = merge(md, answers, is_secret, about)
    new, radded = merge_rules(new, rules)
    added = added + radded
    if added:
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(new)
        os.replace(tmp, path)
    say("  learned answers: %d new line(s) added to candidate.md (%d answers + %d rules in your profile on jobhw.org)"
        % (len(added), len(answers), len(rules)))
    for ln in added[:20]:
        say("    + " + ln[:140])
    return len(added)


BASELINE_GLOB = os.path.join(HERE, "agent", "userdata", "baseline_resume.*")


def baseline_text(path: str) -> str:
    """The text of his baseline file - the same readers the server uses (pypdf / python-docx / plain)."""
    low = path.lower()
    if low.endswith(".pdf"):
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(path).pages)
    if low.endswith(".docx"):
        import docx
        return "\n".join(p.text for p in docx.Document(path).paragraphs)
    return open(path, encoding="utf-8", errors="replace").read()


def sync_candidate_from_baseline(path: str = CAND, say=print) -> list:
    """candidate.md ONE TO ONE with his baseline resume (2026-12-20, his order): `## work_experience` is rewritten from
    the baseline's roles and its certifications are added - BEFORE the commit, so git, the twin and every form carry
    the same history as every tailored resume. Returns the changes. Never raises."""
    import glob
    files = sorted(f for f in glob.glob(BASELINE_GLOB) if os.path.splitext(f)[1].lower() in (".pdf", ".docx", ".txt", ".md"))
    if not files or not os.path.exists(path):
        return []
    try:
        sys.path.insert(0, os.path.join(HERE, "backend"))
        from app import baseline as _bl
        md = open(path, encoding="utf-8").read()
        from app import names as _names
        new, changes = _bl.sync_candidate(md, _names.current(baseline_text(files[0])))     # his CV file still names the old site
        if new != md:
            with open(path + ".part", "w", encoding="utf-8", newline="") as f:
                f.write(new)
            os.replace(path + ".part", path)
        say("  candidate.md vs baseline resume: %s" % ("; ".join(changes) if changes else "one to one, nothing to change"))
        return changes
    except Exception as e:
        say("  [!] candidate.md not synced with the baseline: %s: %s" % (type(e).__name__, str(e)[:160]))
        return []


PORTFOLIO_URL = "https://feranicus.github.io/feranicus/"
DOCS_MD = os.path.join(HERE, "agent", "userdata", "candidate_documents.md")          # gitignored: the repository is public
DOCS_OUT = os.path.join(HERE, "agent", "userdata", "documents")                     # gitignored too
# facts that belong to nobody else's form: his birth date and the employers' bank lines
_PRIVATE = re.compile(r"(?m)^.*\b(?:IBAN|BIC|Bankleitzahl|Kontonummer|Konto-Nr)\b.*$|\s*,?\s*\bborn (on|in)\b[^.;\n]{0,30}?\d{4}|\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b|\bgeb(oren|\.)[^.;\n]{0,25}?\d{4}", re.I)


def docs_dir() -> str:
    return _env("JHW_DOCS_DIR") or os.path.join(os.path.expanduser("~"), "Downloads", "Resumes and positions", "Additional documents")


def page_text(html: str) -> str:
    import html as H
    s = re.sub(r"(?is)<(script|style|svg|head)\b.*?</\1>", " ", html)
    s = re.sub(r"(?i)</?(p|div|li|h\d|section|article|br|tr)\b[^>]*>", "\n", s)
    return re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t]+", " ", H.unescape(re.sub(r"<[^>]+>", " ", s)))).strip()


def sync_documents(say=print, src: str = "", md: str = DOCS_MD, out: str = DOCS_OUT, opener=None) -> list:
    """HIS SPECIAL DOCUMENTS (2026-12-25, his order): the letters, certificates and the portfolio page become text the answer book
    reads BEFORE he is asked, and the PDF letters themselves are there when a form wants a reference. A source that cannot be read
    today keeps the text it had. -> what changed. Never raises."""
    import shutil
    src, changed = src or docs_dir(), []
    try:
        try:
            with open(md, encoding="utf-8") as fh:
                old = dict(re.findall(r"(?ms)^## (.+?)\n(.*?)(?=^## |\Z)", fh.read()))
        except OSError:
            old = {}
        new = dict(old)
        try:
            with (opener or urllib.request.urlopen)(urllib.request.Request(PORTFOLIO_URL, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
                t = page_text(r.read(2_000_000).decode("utf-8", "replace"))
            if len(t) > 2000:
                new["Portfolio page " + PORTFOLIO_URL] = t
        except Exception as e:
            say("  portfolio page: not read (%s) - the text from last time stays" % type(e).__name__)
        names = sorted(n for n in os.listdir(src) if n.lower().endswith((".pdf", ".docx"))) if os.path.isdir(src) else []
        if not names:
            say("  special documents: nothing in %s - what was read before stays" % src)
        for n in names:
            try:
                t = baseline_text(os.path.join(src, n)).strip()
            except Exception:
                t = ""
            if len(t) > 100:
                new[n] = t
            elif n not in new:
                say("  [!] %s is a picture without text - it can be attached, not read" % n)
            if not re.search(r"portfolio|resume|\bcv\b", n, re.I):         # these have their own upload boxes
                to = os.path.join(out, n)
                if not os.path.exists(to) or os.path.getsize(to) != os.path.getsize(os.path.join(src, n)):
                    os.makedirs(out, exist_ok=True)
                    shutil.copy2(os.path.join(src, n), to)
                    changed.append("file " + n)
        new = {k: re.sub(r"(?m)^#", " #", _PRIVATE.sub("", v)).strip() + "\n\n" for k, v in new.items()}
        changed += [k for k in new if new[k].strip() != (old.get(k) or "").strip()]
        if changed:
            with open(md + ".part", "w", encoding="utf-8", newline="\n") as fh:
                fh.write("# His documents as text, made by learned_sync.py. The CV wins where they differ.\n\n" + "".join("## %s\n%s" % (k, new[k]) for k in sorted(new)))
            os.replace(md + ".part", md)
        say("  special documents: %d read%s" % (len(new), ", new: " + "; ".join(changed) if changed else ", nothing new"))
    except Exception as e:
        say("  [!] special documents not read: %s: %s" % (type(e).__name__, str(e)[:120]))
    return changed


def mailboxes(say=print, opener=None) -> list:
    """After a release: may the server send from every person's own address? (backend/app/members.py asks Google.) Never raises."""
    if opener is None and testing():
        return []
    try:
        req = urllib.request.Request((_env("JHW_AUTOPILOT_API") or "https://jobhw.org").rstrip("/") + "/api/autopilot/worker/mailboxes", headers={"Authorization": "Bearer " + _env("AUTOPILOT_TOKEN")})
        with (opener or urllib.request.urlopen)(req, timeout=60) as r:
            boxes = json.loads(r.read().decode("utf-8", "replace") or "{}").get("boxes") or []
    except Exception as e:
        say("  mailboxes: not checked (%s)" % type(e).__name__)
        return []
    for b in boxes:
        say("  mailbox %s: %s%s%s" % (b.get("box"), "can send" if b.get("send") else "CANNOT SEND", ", answers can be read" if b.get("read") else "", ". " + b["why"] if b.get("why") else ""))
    return boxes


def push_baseline(say=print, poster=None, base: str = "", token: str = "") -> str:
    """The main baseline, then the one per country (28 Dec 2026): agent/userdata/baseline_resume_IL.pdf leads every job in Israel."""
    # THE MAIN ONE LAST (28 Dec 2026): a server that did not know "country" stored the Israeli file, sent second, as THE baseline, and every job got Ashdod
    il = _push_baseline(say, poster, base, token, "IL")
    out = _push_baseline(say, poster, base, token)
    return out if il in ("none", "unchanged") or out.startswith("error") else ("sent" if il == "sent" else il)


def _push_baseline(say=print, poster=None, base: str = "", token: str = "", country: str = "") -> str:
    """HIS BASELINE RESUME (2026-12-20): agent/userdata/baseline_resume.pdf|docx|txt (gitignored - it carries his
    contact details) is pushed to jobhw.org when it CHANGED, and every tailor of his leads with it from then on.
    Returns 'sent' / 'unchanged' / 'none' / 'error: ...'. Never raises."""
    if poster is None and testing():
        return "none"
    import base64
    import glob
    import hashlib
    files = sorted(glob.glob(BASELINE_GLOB.replace("baseline_resume.", "baseline_resume%s." % (("_" + country) if country else ""))))
    files = [f for f in files if os.path.splitext(f)[1].lower() in (".pdf", ".docx", ".txt", ".md")]
    if not files:
        return "none"
    f = files[0]
    blob = open(f, "rb").read()
    sha = hashlib.sha256(blob).hexdigest()[:16]
    mark = os.path.join(HERE, "out", ".baseline_sent" + (("_" + country) if country else ""))
    try:
        if open(mark, encoding="utf-8").read().strip() == sha:
            say("  baseline resume%s: unchanged (%s) - already on jobhw.org" % (" for " + country if country else "", os.path.basename(f)))
            return "unchanged"
    except OSError:
        pass
    try:
        base = (base or _env("JHW_AUTOPILOT_API") or "https://jobhw.org").rstrip("/")
        token = token or _env("AUTOPILOT_TOKEN")
        if not token:
            raise RuntimeError("no AUTOPILOT_TOKEN in .env")
        body = json.dumps({"name": os.path.basename(f), "b64": base64.b64encode(blob).decode(), "country": country}).encode()
        req = urllib.request.Request(base + "/api/autopilot/worker/account-baseline", data=body, method="POST",
                                     headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        with (poster or urllib.request.urlopen)(req, timeout=60) as r:
            d = json.loads(r.read().decode("utf-8", "replace") or "{}")
        if country and any(isinstance(v, dict) and v.get("country") != country for v in d.values()):
            say("  [!] the server does not know a resume per country yet - the next ship sends it again")
            return "error: old server"
        os.makedirs(os.path.dirname(mark), exist_ok=True)
        open(mark, "w", encoding="utf-8").write(sha)
        roles = sorted({str(v.get("roles")) for v in d.values() if isinstance(v, dict)})
        say("  baseline resume%s: %s sent to jobhw.org (%s role(s) read) - every unsent card is rebuilt from it"
            % (" for " + country if country else "", os.path.basename(f), "/".join(roles) or "?"))
        return "sent"
    except Exception as e:
        say("  [!] baseline resume NOT sent: %s: %s - the next ship tries again" % (type(e).__name__, str(e)[:160]))
        return "error: %s" % type(e).__name__


def selftest() -> int:
    fails = []
    md = "## contact\n- phone: x\n\n## learned_answers\n# header\n- Can you pass a background check? :: Yes, I can\n"
    ans = [{"question": "Can you pass a background check?", "answer": "No"},          # his line stays
           {"question": "Do you hold an active PMP certification?", "answer": "No"},   # new -> added
           {"question": "Your ATS password", "answer": "hunter2"},                     # secret -> never
           {"question": "Why do you want to work at Acme?", "answer": "Because"},      # about one employer
           {"question": "Empty", "answer": ""}]
    new, added = merge(md, ans, about=lambda q: q.lower().startswith("why"))
    if added != ["- Do you hold an active PMP certification? :: No"]:
        fails.append("add-only: a new question is appended; his line, a secret, an employer question and an empty answer are not (%s)" % added)
    if "- Can you pass a background check? :: Yes, I can" not in new or new.count("## learned_answers") != 1:
        fails.append("his existing line is never rewritten")
    if merge(new, ans, about=lambda q: q.lower().startswith("why"))[1]:
        fails.append("a second sync adds nothing (idempotent)")
    n2, a2 = merge("## contact\n- phone: x\n", [{"question": "Q?", "answer": "A"}])
    if "## learned_answers" not in n2 or a2 != ["- Q? :: A"]:
        fails.append("the section is created when missing")
    said = []
    if sync(path="/nonexistent", fetcher=lambda: (_ for _ in ()).throw(OSError("offline")), say=said.append) != 0 \
            or "not synced" not in said[0]:
        fails.append("offline: nothing changes, and it says so")
    nm, ra = merge_rules("## languages\n- English: Fluent\n- French: None\n\n## x\n- a: b\n",
                         [{"kind": "reject_language:french"}, {"kind": "reject_language:spanish"}, {"kind": "avoid:x"}])
    if ra != ["- Spanish: None   # a standing rule you gave Electronic (jobhw.org)"] or "## x" not in nm:
        fails.append("a stored language rule lands in ## languages once; a line he wrote is kept (%s)" % ra)
    for f in fails:
        print("  FAIL  " + f)
    print("learned_sync selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(selftest())
    raise SystemExit(0 if sync() >= 0 else 1)
