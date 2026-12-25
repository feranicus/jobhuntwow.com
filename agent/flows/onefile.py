"""onefile.py - ONE UPLOAD BOX = ONE FILE WITH BOTH (2026-12-25, his idea: "in places where we send only one document, stitch both of them
together as single application"). His letter was written for every job and most forms with one box never got it.

jobhw.org joins the two PDFs (letter first, as in his own CV file) and the worker stores the result as application.pdf with the
fingerprint of the two files it was made of: a leftover of another job is never sent."""
import hashlib
import os

NAME = "application.pdf"
LETTER_JS = r"""() => { const T = e => ((e && e.innerText) || '').replace(/\s+/g, ' ').trim();
  const all = [...document.querySelectorAll('input[type=file]')].filter(e => !e.closest('[class*=autofill]'));
  return all.some(e => { let u = e, t = (e.id || '') + ' ' + (e.name || '');
    for (let i = 0; i < 8 && u.parentElement; i++) { u = u.parentElement;
      if (all.some(o => o !== e && u.contains(o)) || u.tagName === 'FORM' || u.tagName === 'BODY') break; t += ' ' + T(u).slice(0, 200); }
    return /cover.?letter|anschreiben|motivation|lettre de/i.test(t) && !/r[e\u00e9]sum[e\u00e9]|\bcv\b|lebenslauf/i.test(t); }); }"""


def mark(resume: str, cover: str) -> str:
    h = hashlib.sha256()
    for p in (resume, cover):
        with open(p, "rb") as fh:
            h.update(hashlib.sha256(fh.read()).digest())
    return h.hexdigest()


def joined(resume: str, cover: str) -> str:
    """The joined file of exactly these two documents, or ''."""
    p = os.path.join(os.path.dirname(resume or ""), NAME)
    try:
        with open(p + ".of", encoding="utf-8") as fh:
            return p if os.path.getsize(p) > 0 and fh.read().strip() == mark(resume, cover) else ""
    except OSError:
        return ""


async def choose(page, resume: str, cover: str, log=print) -> tuple:
    """-> (what goes into the CV box, what goes into the letter box). A form with its own letter box gets two files as before."""
    both = joined(resume, cover) if resume and cover else ""
    if not both:
        return resume, cover
    try:
        if await page.evaluate(LETTER_JS):
            return resume, cover
    except Exception as e:
        log("[one file] the upload boxes could not be read (%s) - two files" % type(e).__name__)
        return resume, cover
    log("[one file] this form has no box for a cover letter - letter and CV go in as one PDF")
    return both, ""
