"""His documents: files he sends in Telegram, kept for every future form. ONE HOME.

2026-12-12 (DIGIT4U, Personio): a required 'Arbeitszeugnis' upload. He sent 'AWS Amazon
Recommendation letter.pdf' in Telegram - and the bot only read TEXT, so the file was dropped and the
engine asked again. Now: the bot SAVES the file here (OUT/documents + index.json), answers the open
question with FILE:<path>, and the driver attaches it. Next time a form asks for a reference letter
the file is already here - nobody is asked twice.

Which file fits which upload box is ARITHMETIC on words, never a model: the box's own label and the
file's name/caption must share a KIND (reference, certificate, diploma). No kind in common -> nothing
is attached; an empty required box is better than the wrong document. Identity documents are never
auto-attached (a passport goes only where he sends it himself).
"""
from __future__ import annotations
import json, os, re, time

OUT = os.getenv("JHW_OUT_DIR", os.getenv("JHW_OUT", "/agent/out"))
MAX_BYTES = 20 * 1024 * 1024          # Telegram's own getFile ceiling
ALLOWED = (".pdf", ".doc", ".docx", ".png", ".jpg", ".jpeg", ".txt", ".odt")
PREFIX = "FILE:"

KINDS = {
    "reference": r"arbeitszeugnis|zwischenzeugnis|zeugnis|referenz|refer+ence|recommendation|empfehlung|"
                 r"testimonial|letter of recommendation|employment (?:certificate|letter)",
    "certificate": r"zertifikat|certificate|certification|certified|aws certified|ccna|ccnp|ccie|pmp|prince2|itil|cissp",
    "diploma": r"diplom|diploma|degree|bachelor|master|abschluss|transcript|studium|university|hochschule",
}
_IDENT = re.compile(r"passport|reisepass|personalausweis|id card|identity|ausweis", re.I)


def doc_dir(out: str = "") -> str:
    return os.path.join(out or OUT, "documents")


def kinds_of(text: str) -> set:
    t = str(text or "").lower().replace("_", " ").replace("-", " ")
    return {k for k, rx in KINDS.items() if re.search(rx, t)}


def safe_name(name: str) -> str:
    base = os.path.basename(str(name or "").replace("\\", "/")).replace("\x00", "")
    stem, ext = os.path.splitext(base)
    stem = re.sub(r"[^\w .()-]+", "", stem).strip(" .")[:80] or "document"
    ext = ext.lower() if ext.lower() in ALLOWED else ""
    return stem + ext


def given() -> list:
    """The files that came with his profile (userdata/documents, put there by learned_sync.sync_documents). Older than anything
    he sends in Telegram, so what he sends wins. A standby slot has its own userdata and never sees them."""
    d = os.path.join(os.path.dirname(os.getenv("JHW_PROFILE", "/agent/userdata/candidate.md")), "documents")
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return []
    return [{"name": n, "path": os.path.join(d, n), "kinds": sorted(kinds_of(n)), "ident": bool(_IDENT.search(n)), "ts": 0} for n in names if n.lower().endswith(ALLOWED)]


def load(out: str = "", all_=False) -> list:
    try:
        d = json.load(open(os.path.join(doc_dir(out), "index.json"), encoding="utf-8"))
        mine = [x for x in d if isinstance(x, dict) and os.path.isfile(x.get("path", ""))]
    except Exception:
        mine = []
    return (given() if all_ else []) + mine


def save(name: str, data: bytes, label: str = "", out: str = "") -> dict:
    """Store his file. Returns the index row, or {'error': why} - never raises."""
    nm = safe_name(name)
    if not nm.endswith(ALLOWED):
        return {"error": "only %s files are kept (got %r)" % (", ".join(ALLOWED), name)}
    if not data:
        return {"error": "the file was empty"}
    if len(data) > MAX_BYTES:
        return {"error": "the file is over 20 MB"}
    d = doc_dir(out)
    os.makedirs(d, exist_ok=True)
    stem, ext = os.path.splitext(nm)
    path, n = os.path.join(d, nm), 2
    while os.path.exists(path):
        path, n = os.path.join(d, "%s_%d%s" % (stem, n, ext)), n + 1
    tmp = path + ".part"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)
    row = {"name": os.path.basename(path), "path": path, "label": str(label or "")[:300],
           "kinds": sorted(kinds_of(nm + " " + str(label or ""))), "ident": bool(_IDENT.search(nm + " " + str(label or ""))),
           "ts": int(time.time()), "bytes": len(data)}
    rows = load(out) + [row]
    ip = os.path.join(d, "index.json")
    with open(ip + ".part", "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1)
    os.replace(ip + ".part", ip)
    return row


def remember_kind(path: str, question: str, out: str = "") -> None:
    """He sent this file AS THE ANSWER to `question`: the question's kinds become the file's too, so the
    same box on the next form finds it. Best-effort."""
    rows = load(out)
    add = kinds_of(question)
    if not add:
        return
    for r in rows:
        if r.get("path") == path:
            r["kinds"] = sorted(set(r.get("kinds") or []) | add)
    try:
        ip = os.path.join(doc_dir(out), "index.json")
        with open(ip + ".part", "w", encoding="utf-8") as fh:
            json.dump(rows, fh, ensure_ascii=False, indent=1)
        os.replace(ip + ".part", ip)
    except Exception as e:
        print("[docstore] could not update kinds: %s" % type(e).__name__, flush=True)


def pick(box_label: str, out: str = "") -> str:
    """The newest stored document that fits this upload box, or ''. Never a resume/cover box, never an ID."""
    want = kinds_of(box_label)
    if not want:
        return ""
    for r in reversed(load(out, all_=True)):          # append order IS age order (ts ties within a second)
        if r.get("ident"):
            continue
        if want & set(r.get("kinds") or []):
            return r["path"]
    return ""


def file_answer(reply: str) -> str:
    """'FILE:/path' -> '/path' when that file exists, else ''."""
    s = str(reply or "").strip()
    if not s.startswith(PREFIX):
        return ""
    p = s[len(PREFIX):].split("\n", 1)[0].strip()
    return p if os.path.isfile(p) else ""


def _selftest() -> int:
    import tempfile
    fails = []

    def ck(n, c, x=""):
        print(("  ok   " if c else "  FAIL ") + n + ("   " + str(x) if x and not c else ""))
        if not c:
            fails.append(n)

    o = tempfile.mkdtemp()
    ck("Arbeitszeugnis is a reference box", kinds_of("Arbeitszeugnis* (erforderlich) Datei hinzufügen") == {"reference"})
    ck("his AWS recommendation letter is a reference document", "reference" in kinds_of("AWS Amazon Recommendation letter.pdf"))
    ck("a resume box has no kind - never filled from here", kinds_of("Lebenslauf / Resume") == set())
    r = save("AWS Amazon Recommendation letter.pdf", b"%PDF-1.4 x", "Here is one Reference letter", o)
    ck("the file is saved and indexed", os.path.isfile(r.get("path", "")) and load(o), r)
    ck("the next Arbeitszeugnis box finds it", pick("Arbeitszeugnis* (erforderlich)", o) == r["path"])
    ck("a certificate box does NOT take a reference letter", pick("Zertifikate hochladen", o) == "")
    r2 = save("AWS Amazon Recommendation letter.pdf", b"%PDF-1.4 y", "", o)
    ck("a second file with the same name is numbered, never overwritten", r2["path"] != r["path"] and os.path.isfile(r["path"]))
    ck("the newest fitting file wins", pick("Referenzschreiben", o) == r2["path"])
    p = save("scan.pdf", b"%PDF z", "", o)
    ck("a file with no kind is kept but fits nothing", pick("Arbeitszeugnis", o) != p["path"])
    remember_kind(p["path"], "Please upload your Arbeitszeugnis", o)
    ck("sent AS THE ANSWER to a reference question, it becomes a reference document", pick("Arbeitszeugnis", o) == p["path"])
    ck("an identity document is never auto-attached",
       not pick("Reisepass hochladen", o) and save("passport.pdf", b"x", "reference", o).get("ident") and pick("Referenz", o) != load(o)[-1]["path"])
    ck("an executable is refused", "error" in save("evil.exe", b"MZ", "", o))
    ck("a traversal name is one segment", "/" not in safe_name("../../etc/passwd.pdf") and safe_name("../../etc/passwd.pdf").endswith(".pdf"))
    ck("FILE: answers resolve only to a real file", file_answer(PREFIX + r["path"]) == r["path"] and file_answer(PREFIX + "/nope.pdf") == "")
    ck("a plain text answer is not a file", file_answer("Yes") == "")
    print("docstore selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    import sys
    sys.exit(_selftest())
