"""quickfill.py - A PLAIN FORM IS FILLED IN SECONDS, WITHOUT A MODEL (2026-12-26, his words about Personio: "its super easy to fill").

envelio, 26 Dec: eleven ordinary fields took five minutes and 20 model steps, and Submit stayed grey. Two causes, both here:
  * only fields KNOWN to be required were filled from his file, one by one; the rest went to a model, one step each;
  * Personio keeps Submit disabled until Cloudflare's human check has passed. Nothing said so, and the engine kept re-filling a finished form.
`fill` reads every native field of the page at once, answers from candidate.md (known.answer), types, reads back. `gate` says what a grey Submit
waits for. The check itself is never solved or worked around: it passes by itself, or it is held for HIS tick."""
import re

FIELDS_JS = r"""() => { const T = s => (s || '').replace(/\s+/g, ' ').trim(); const out = [];
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 4 && r.height > 4 && s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0' && !e.closest('[inert]'); };
  const star = t => /[*\u2731]|\(required\)|erforderlich|pflichtfeld/i.test(t);
  for (const e of document.querySelectorAll('input,textarea,select')) {
    if (e.disabled || e.readOnly || !vis(e) || !/^(text|email|tel|url|number|date|textarea|select-one)$/.test(e.type)) continue;
    if (e.tagName === 'INPUT' && (e.getAttribute('role') === 'combobox' || e.getAttribute('aria-autocomplete') || e.getAttribute('aria-owns') || e.getAttribute('aria-haspopup'))) continue;
    const by = (e.getAttribute('aria-labelledby') || '').split(/\s+/).map(i => document.getElementById(i)).filter(Boolean).map(x => x.innerText).join(' ');
    const label = T((e.labels && e.labels[0] && e.labels[0].innerText) || by || e.getAttribute('aria-label') || '');
    const box = e.closest('[class*=fieldWrapper],[class*=form-group],[class*=field],fieldset,li');
    const css = e.id ? '#' + CSS.escape(e.id) : e.name ? e.tagName.toLowerCase() + '[name="' + CSS.escape(e.name) + '"]' : '';
    if (!label || !css || document.querySelectorAll(css).length !== 1) continue;
    out.push({css, label: label.slice(0, 400), type: e.type, value: T(e.value), placeholder: e.placeholder || '',
      required: e.required || e.getAttribute('aria-required') === 'true' || star(label) || (/^(vor|nach|first|last)/i.test(label) && !!box && star(T(box.innerText).slice(0, 60))),
      options: e.tagName === 'SELECT' ? [...e.options].filter(o => o.value !== '').map(o => T(o.text)) : []}); }
  return out; }"""
GATE_JS = r"""(words) => { const rx = new RegExp('^\\s*(?:' + words + ')\\s*[!.>\u203a]*\\s*$', 'i');
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
  const b = [...document.querySelectorAll('button,input[type=submit]')].filter(x => vis(x) && rx.test((x.innerText || x.value || '').trim()));
  const inputs = [...document.querySelectorAll('input,textarea')].filter(x => /turnstile|cf-chl-widget|h-captcha-response|g-recaptcha-response/i.test((x.name || '') + ' ' + (x.id || '')));
  const kind = (document.documentElement.innerHTML.match(/challenges\.cloudflare\.com\/turnstile|hcaptcha\.com|recaptcha\/(api|enterprise)/i) || [''])[0];
  return {submit: b.length, grey: b.length > 0 && b.every(x => x.disabled || x.getAttribute('aria-disabled') === 'true'), check: kind ? (/cloudflare/i.test(kind) ? 'Cloudflare' : /hcap/i.test(kind) ? 'hCaptcha' : 'reCAPTCHA') : '',
          passed: inputs.some(x => !!x.value)}; }"""
SKIP = re.compile(r"robots only|leave (this|it) (field )?(blank|empty)|honeypot|job alert|newsletter|search|suche", re.I)


def _date(v: str, f: dict) -> str:
    if f["type"] == "date" or not re.fullmatch(r"\d{4}-\d\d-\d\d", v):
        return v
    try:
        import standing as ST
        return ST.format_date(v, f["label"], f["placeholder"])
    except Exception as e:
        print("[quick] date format: %s" % type(e).__name__, flush=True)
        return v


async def fill(page, employer: str = "", log=print, answer=None) -> dict:
    """{'filled': n, 'open': [required questions his file does not answer], 'fields': n}. Never raises; a field that has a value is left alone."""
    import known as KN
    try:
        rows = [f for f in await page.evaluate(FIELDS_JS) or [] if not SKIP.search(f["label"])]
    except Exception as e:
        log("[quick] the form could not be read: %s" % type(e).__name__)
        return {"filled": 0, "open": [], "fields": 0}
    if len(rows) < 3:                                # a newsletter box or a search line is not an application
        return {"filled": 0, "open": [], "fields": len(rows)}
    KN.note_region([f["label"] for f in rows])
    n, left = 0, []
    for f in rows:
        if f["value"]:
            continue
        v, why = (answer or KN.answer)(f["label"], f["options"], employer=employer)
        ok = False
        if v:
            v = _date(str(v), f)
            try:
                if f["options"]:
                    await page.select_option(f["css"], label=v, timeout=4000)
                else:
                    await page.fill(f["css"], v, timeout=4000)
                now = next((x["value"] for x in await page.evaluate(FIELDS_JS) or [] if x["css"] == f["css"]), "")
                ok = bool(now)
            except Exception as e:
                why += ", %s" % type(e).__name__
            log("[quick] %r = %s   (%s, no model)%s" % (f["label"][:44], "***" if why == "his declaration" else v[:40], why, "" if ok else "  [DID NOT STICK]"))
        n += ok
        if not ok and f["required"]:
            left.append(f["label"])
    return {"filled": n, "open": left, "fields": len(rows)}


async def gate(page, words: str = "submit") -> dict:
    try:
        return await page.evaluate(GATE_JS, words) or {}
    except Exception as e:
        print("[quick] the Submit button could not be read: %s" % type(e).__name__, flush=True)
        return {}
