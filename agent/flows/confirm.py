"""DID THE SITE CONFIRM THE APPLICATION? ONE HOME (2026-12-12).

His report: "most of the Personio ones were perfect ... when everything was submitted it still showed
not submitted; the same with Workable". Measured in engine.log 2026-12-12:
  * Personio: the model chose `done` on 'Bewerbung senden' and SUBMIT_JS knew only 'Absenden' ->
    "submit: no Submit button on this page". He ticked the captcha and sent it; the run had ended.
  * Workable: Submit WAS clicked, the captcha appeared, the check ran 2.5 s later, saw the form, and
    said "NO confirmation" - nothing looked again after he ticked it.
  * Lever: the page said 'RESUME.PDF Success!' - the UPLOAD succeeded, not the application.
So: a STRONG phrase (an explicit thank-you-for-applying / received / submitted) counts on its own; a
WEAK one ('thank you', 'success', 'vielen dank') counts only when the form is GONE. Used by the driver
after Submit, at the end of every run, and on every saved snapshot (page.html) - the postmortem.
"""
from __future__ import annotations
import html as _html
import re

STRONG = re.compile(
    r"thank(?:s| you) for (?:your )?(?:application|applying|submitting)"
    r"|application (?:has been |was |is )?(?:successfully )?(?:submitted|received|sent|complete)"
    r"|successfully (?:submitted|applied)|you(?:'ve| have) (?:successfully )?applied"
    r"|we(?:'ve| have) received your application|your application (?:has been|was) (?:received|submitted|sent)"
    r"|vielen dank f(?:ü|ue)r (?:ihre|deine|die) bewerbung|danke f(?:ü|ue)r (?:ihre|deine) bewerbung"
    r"|(?:ihre|deine) bewerbung (?:ist|wurde) .{0,40}?(?:eingegangen|(?:ü|ue)bermittelt|versendet|gesendet|abgeschickt|erhalten)"
    r"|bewerbung (?:erfolgreich|wurde erfolgreich)"
    r"|merci (?:pour|de) votre candidature|votre candidature a (?:bien )?(?:été|ete) (?:envoy|transmis|reçu|recu)"
    r"|gracias por (?:tu|su) (?:solicitud|postulaci(?:ó|o)n|candidatura)"
    r"|bedankt voor (?:je|jouw|uw) sollicitatie|grazie per (?:la tua|la sua) candidatura"
    r"|tack f(?:ö|o)r din ans(?:ö|o)kan", re.I)
WEAK = re.compile(r"\bthank you\b|\bthanks\b|vielen dank|\bdanke\b|\bmerci\b|\bsuccess(?:ful(?:ly)?)?\b|\bdone\b|\bgracias\b", re.I)
URL_OK = re.compile(r"/(?:thank[-_]?you|thanks|confirmation|confirmed|success|application[-_]?submitted|danke)\b"
                    r"|[?&](?:submitted|success)=(?:1|true)\b|Job_Application_ID=", re.I)
SUBMIT_WORDS = (r"submit|submit application|submit my application|send application|send my application|"
                r"complete application|complete my application|"
                r"absenden|bewerbung absenden|bewerbung senden|bewerbung abschicken|jetzt absenden|senden|abschicken|"
                r"envoyer|envoyer ma candidature|soumettre|postuler maintenant|"
                r"enviar|enviar solicitud|enviar candidatura|verzenden|sollicitatie versturen|invia|invia candidatura|skicka")
SUBMIT_RX = re.compile(r"^\s*(?:%s)\s*[!.›>]*\s*$" % SUBMIT_WORDS, re.I)


WEAK_MAX_CHARS = 1200


def confirmed(text: str, url: str = "", form_open: bool = True, before: str = "") -> tuple:
    """`before` = the page's text before Submit was pressed. WORDS THAT STOOD THERE ALREADY SAY NOTHING (26 Dec 2026, found by the bench:
    "Thank you for applying at Acme! Fill in the form" above an open form was called submitted).
    PURE. (True, evidence) only on the SITE's own words. form_open = the page still shows a submit
    button or required inputs - then only a STRONG phrase or a confirmation URL counts."""
    t = " ".join(str(text or "").split())
    m = STRONG.search(t)
    if m and form_open and STRONG.search(" ".join(str(before or "").split())):
        m = None
    if m:
        return True, m.group(0)
    if url and URL_OK.search(url):
        return True, "url " + url[:120]
    # A WEAK PHRASE IS A CONFIRMATION ONLY ON A PAGE THAT SAYS LITTLE ELSE (2026-12-24): ATOSS was
    # marked APPLIED with nothing filled in. Its form sits in a frame, so the career page around it looked like "the
    # form is gone", and somewhere in its long text stood "Danke" or "success".
    if not form_open and len(t) <= WEAK_MAX_CHARS:
        w = WEAK.search(t)
        if w:
            return True, w.group(0) + " (and the form is gone)"
    return False, ""


def html_text(html: str) -> str:
    """Visible text of a saved page.html - scripts, styles and tags dropped."""
    s = re.sub(r"(?is)<(script|style|noscript|template)\b.*?</\1>", " ", str(html or ""))
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    return " ".join(_html.unescape(s).split())


def html_form_open(html: str) -> bool:
    """A saved page still holds a form if it has a text/email input or a submit-worded button."""
    h = str(html or "")
    if re.search(r"(?i)<iframe\b[^>]*(?:greenhouse|grnhse|lever\.co|ashbyhq|workable|smartrecruiters|personio|apply|application|career|job)", h):
        return True                       # the form is INSIDE the frame: this page cannot say that it is gone
    if re.search(r"(?i)<input\b[^>]*type=[\"']?(?:text|email|tel)\b", h) or re.search(r"(?i)<textarea\b", h):
        return True
    for b in re.findall(r"(?is)<button\b[^>]*>(.*?)</button>", h):
        if SUBMIT_RX.search(html_text(b)):
            return True
    return False


def page_confirmed(html: str, url: str = "") -> tuple:
    """The postmortem: a saved page.html -> (confirmed, evidence)."""
    return confirmed(html_text(html), url, html_form_open(html))


def _selftest() -> int:
    fails = []

    def ck(n, c, x=""):
        print(("  ok   " if c else "  FAIL ") + n + ("   " + str(x) if x and not c else ""))
        if not c:
            fails.append(n)

    ck("Personio's thank-you (German) is a confirmation", confirmed("Vielen Dank für deine Bewerbung! Wir melden uns.")[0])
    ck("'Deine Bewerbung ist bei uns eingegangen' too", confirmed("Deine Bewerbung ist bei uns eingegangen.")[0])
    ck("Workable's 'Application submitted' too", confirmed("Application submitted! Thank you for applying to Thrive")[0])
    ck("Lever's upload 'RESUME.PDF Success!' on an OPEN form is NOT a confirmation (measured 2026-12-12)",
       not confirmed("SUBMIT YOUR APPLICATION Resume/CV RESUME.PDF Success! Full name Email", form_open=True)[0])
    ck("a bare 'Vielen Dank für Ihr Interesse' on the job page is NOT a confirmation",
       not confirmed("Vielen Dank für Ihr Interesse an dieser Stelle. Bewerbung senden", form_open=True)[0])
    ck("...but 'Thank you!' with the form GONE is", confirmed("Thank you! We will be in touch.", form_open=False)[0])
    ck("words that stood above the form before Submit are no answer to it", not confirmed("Thank you for applying at Acme! First name", form_open=True, before="Thank you for applying at Acme! First name")[0]
       and confirmed("Thank you for applying!", form_open=False, before="Thank you for applying at Acme!")[0] and confirmed("First name. Application submitted", form_open=True, before="First name")[0])
    ck("a confirmation URL counts", confirmed("", "https://x.jobs.personio.com/job/1/apply/success")[0]
       and confirmed("", "https://wd5.myworkdayjobs.com/x?Job_Application_ID=123")[0])
    ck("an apply URL does not", not confirmed("", "https://apply.workable.com/thrive-7/j/6C3DDB1570/apply/")[0])
    for b in ("Bewerbung senden", "Submit Application", "SUBMIT APPLICATION", "Absenden", "Envoyer ma candidature", "Submit ›"):
        ck("submit button recognised: %r" % b, bool(SUBMIT_RX.search(b)))
    for b in ("Jetzt bewerben auf LinkedIn", "Apply with LinkedIn", "Apply", "Apply for This Job", "Save draft", "Link to This Job", "Weiter"):
        ck("not a submit button: %r" % b, not SUBMIT_RX.search(b))
    form = '<form><input type="text" name="email"><button>Bewerbung senden</button></form><p>Vielen Dank für Ihr Interesse</p>'
    thanks = '<html><script>var x="thank you for applying"</script><h1>Vielen Dank!</h1><p>Wir melden uns bald.</p></html>'
    ck("postmortem: a saved FORM page is not confirmed", not page_confirmed(form)[0])
    ck("postmortem: a saved thank-you page is confirmed (form gone, weak phrase)", page_confirmed(thanks)[0], page_confirmed(thanks))
    ck("postmortem: text inside a <script> is never evidence", "thank you for applying" not in html_text(thanks))
    ck("a long career page with 'success' in it is NOT a confirmation", not confirmed("Our success story. " * 90, form_open=False)[0])
    ck("a page whose form sits in a frame is an OPEN form", not page_confirmed('<h1>Career</h1><iframe src="https://boards.greenhouse.io/embed/job_app?token=1"></iframe><p>Danke</p>')[0])
    print("confirm selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    import sys
    sys.exit(_selftest())
