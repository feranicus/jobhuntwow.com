"""ashby_form.py - THE WHOLE ASHBY FORM, QUESTION BY QUESTION (2026-12-25, Mudflap: filled three times, never sent).

What the page does, measured on the live form: a Yes/No answer is two buttons, and a SECOND click on the chosen one takes the
answer away again. The old recovery pressed all of them on every round, so what was right became empty; and it looked for a
"No" on the box "Yes, I have read and understand ...", which was therefore never ticked.

Here: 1 read every question with its kind, options and present answer; 2 answer it from his facts, then from the ladder, never from
a guess; 3 set only what is not set already; 4 read it back. The same reading, without values, is the RECORDING of the form."""
import json
import os
import re
import time

READ_JS = r"""() => {
  const T = e => ((e && (e.innerText || e.textContent)) || '').replace(/\s+/g, ' ').trim();
  const all = [...document.querySelectorAll('[class*=field-entry],[class*=_fieldEntry],fieldset')];
  const out = [];
  all.filter(e => !all.some(o => o !== e && o.contains(e))).forEach((e, i) => {
    e.setAttribute('data-jhw-q', i);
    const h = e.querySelector('[class*=question-title],legend,label');
    const f = {i, q: T(h).slice(0, 400), note: T(e.querySelector('[class*=question-description]')).slice(0, 500), kind: '', options: [], value: '',
               required: /_required/.test(h ? h.className : '') || !!e.querySelector('[required],[aria-required=true]')};
    const lab = x => T((x.labels && x.labels[0]) || x.closest('label')) || x.getAttribute('aria-label') || '';
    const yn = [...e.querySelectorAll('button[aria-pressed]')], ra = [...e.querySelectorAll('input[type=radio]')];
    const cb = [...e.querySelectorAll('input[type=checkbox]')], file = e.querySelector('input[type=file]');
    const combo = e.querySelector('[role=combobox]'), sel = e.querySelector('select');
    const box = e.querySelector('textarea,input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=file])');
    if (yn.length) { f.kind = 'yesno'; f.options = yn.map(T); f.value = T(yn.find(b => b.getAttribute('aria-pressed') === 'true')); }
    else if (ra.length) { f.kind = 'radio'; f.options = ra.map(lab); f.value = lab(ra.find(r => r.checked) || document.createElement('input')); }
    else if (cb.length) { f.kind = 'checks'; f.options = cb.map(lab); f.value = cb.filter(c => c.checked).map(lab).join('; '); }
    else if (file) { f.kind = 'file'; f.value = file.files.length ? file.files[0].name : ((T(e).match(/\S+\.(pdf|docx?|rtf|txt)\b/i) || [''])[0]); }
    else if (sel) { f.kind = 'select'; f.options = [...sel.options].filter(o => o.value).map(T); f.value = sel.value ? T(sel.selectedOptions[0]) : ''; }
    else if (combo) { f.kind = 'combo'; f.value = (combo.value || '').trim(); }
    else if (box) { f.kind = box.tagName === 'TEXTAREA' ? 'long' : 'text'; f.value = (box.value || '').trim(); }
    if (f.kind) out.push(f);
  });
  return out;
}"""
STUB = re.compile(r"^\s*(unknown|ask|tbd|n/?a|none|\?+|-+|null)\s*$", re.I)
# never a model's word: declarations about himself, money, permits (the candidate's file or he himself answers these)
HIS_ONLY = re.compile(r"gender|\bsex\b|\brace\b|ethnic|hispanic|latin[oax]|veteran|disab|orientation|pronoun|transgender|salary|compensation|"
                      r"\bpay\b|\bvisa\b|sponsor|authori[sz]ed to work|work permit|criminal|convict|citizen", re.I)
CONSENT = re.compile(r"\b(read|understand|understood|agree|acknowledge|consent|confirm|accept|certify)\b", re.I)


async def read(page) -> list:
    """Every question of the form, or [] when this is not such a form."""
    try:
        return [f for f in (await page.evaluate(READ_JS) or []) if isinstance(f, dict) and f.get("q")]
    except Exception as e:
        print("[ashby] form not read: %s" % type(e).__name__, flush=True)
        return []


def open_ones(fields: list) -> list:
    """PURE. The required questions without an answer."""
    return [f for f in fields if f.get("required") and not str(f.get("value") or "").strip()]


def fits(f: dict, value: str) -> str:
    """PURE. The option this answer means, or '' - never an option nobody named."""
    v = str(value or "").strip()
    if not v or STUB.match(v):
        return ""
    if not f.get("options"):
        return v
    n = lambda s: re.sub(r"\W+", " ", str(s).lower()).strip()  # noqa: E731
    for o in f["options"]:
        if n(o) == n(v):
            return o
    first = n(v).split(" ")[0]
    if first in ("yes", "no"):
        hit = [o for o in f["options"] if n(o).split(" ")[0] == first]
        return hit[0] if len(hit) == 1 else ""
    hit = [o for o in f["options"] if len(n(v)) > 3 and (n(v) in n(o))]
    return hit[0] if len(hit) == 1 else ""


async def answer(f: dict, known=None, ladder=None) -> tuple:
    """-> (value, from where). His written facts first; the ladder second; nothing third."""
    if f["kind"] == "file":
        return "", ""
    if known:
        v = fits(f, (known(f["q"], f["options"]) or ("", ""))[0])
        if v:
            return v, "his facts"
    if f["kind"] == "checks" and len(f["options"]) == 1:
        # ONE required box is a statement to confirm ("I have read and understand ..."); any other single box is his decision
        return (f["options"][0], "to confirm") if f["required"] and CONSENT.search(f["options"][0] + " " + f["q"]) else ("", "")
    if ladder and not HIS_ONLY.search(f["q"]):
        try:
            v = fits(f, str(await ladder(f["q"], f["options"]) or ""))
        except Exception as e:
            print("[ashby] %r: the ladder failed (%s)" % (f["q"][:40], type(e).__name__), flush=True)
            v = ""
        if v:
            return v, "ladder"
    return "", ""


async def put(page, f: dict, value: str) -> bool:
    """Set ONE answer. What is already right is not touched: on a Yes/No the second click deletes it."""
    if str(f.get("value") or "").strip().lower() == str(value).strip().lower():
        return True
    e = page.locator('[data-jhw-q="%d"]' % f["i"])
    k = f["kind"]
    if k == "yesno":
        await e.locator("button[aria-pressed]").nth(f["options"].index(value)).click(timeout=5000)
    elif k in ("radio", "checks"):
        box = e.locator("input[type=%s]" % ("radio" if k == "radio" else "checkbox")).nth(f["options"].index(value))
        if not await box.is_checked():
            await box.check(timeout=5000, force=True)
    elif k == "select":
        await e.locator("select").select_option(label=value, timeout=5000)
    elif k == "combo":
        value = re.sub(r"\s*\([^)]*\)", "", value)            # "Friedberg (Hessen), Germany": the list is searched by the bare name
        c = e.locator("[role=combobox]")
        await c.click(timeout=5000)
        await c.fill("")
        await c.type(value.split(",")[0], delay=40)
        want = re.compile(r"\b%s\b" % re.escape(value.split(",")[0].strip()), re.I)
        opts = page.locator("[role=listbox] [role=option]")
        for _ in range(8):
            await page.wait_for_timeout(500)
            texts = [(await opts.nth(i).inner_text() or "").strip() for i in range(min(await opts.count(), 12))]
            good = [i for i, t in enumerate(texts) if want.search(t)]
            # "Friedberg, Germany": of several towns with that name the one in the named country
            tail = value.split(",")[-1].strip().lower()
            good = [i for i in good if tail in texts[i].lower()] or good
            if good:
                await opts.nth(good[0]).click(timeout=4000)
                break
        else:
            return False
    else:
        b = e.locator("textarea,input:not([type=hidden])").first
        await b.fill(value, timeout=5000)
        await b.blur()
    await page.wait_for_timeout(300)
    return True


async def settle(page, known=None, ladder=None, rounds: int = 3) -> list | None:
    """Answer what is open and correct what contradicts his facts, until nothing changes. -> the questions still open, None when
    the page could not be read as such a form."""
    fields = await read(page)
    if not fields:
        return None
    tried = set()
    for _ in range(rounds):
        moved = False
        for f in fields:
            have = str(f.get("value") or "").strip()
            if have and f["kind"] != "yesno":
                continue                                # typed or chosen already
            if not have and not f["required"]:
                continue
            v, src = await answer(f, known, None if have else ladder)
            if not v or v == have or (f["q"], v) in tried:
                continue
            tried.add((f["q"], v))
            try:
                done = await put(page, f, v)
            except Exception as e:
                done = False
                print("[ashby]   %r: %s" % (f["q"][:44], type(e).__name__), flush=True)
            now = next((x for x in await read(page) if x["q"] == f["q"]), {})
            ok = done and bool(str(now.get("value") or "").strip())
            print("[ladder] '%s' = %s (%s)%s" % (f["q"][:44], v[:40] if f["options"] else "...", src, "" if ok else " DID NOT STAY"), flush=True)
            moved = moved or ok
        fields = await read(page) or fields
        if not open_ones(fields) or not moved:
            break
    return [f["q"] for f in open_ones(fields)]


def script(url: str, fields: list) -> str:
    """PURE. The form as a Playwright recording: what to do for each question, without any of his values."""
    L = ["await page.goto(%s)" % json.dumps(url)]
    for f in fields:
        q, k = json.dumps(f["q"][:120], ensure_ascii=False), f["kind"]
        act = {"yesno": "get_by_role('button', name=ANSWER).click()   # once: a second click removes it", "radio": "get_by_label(ANSWER).check()",
               "checks": "get_by_role('checkbox').check()", "select": "locator('select').select_option(label=ANSWER)", "file": "locator('input[type=file]').set_input_files(FILE)",
               "combo": "get_by_role('combobox').type(ANSWER)   # then choose from the list"}.get(k, "get_by_role('textbox').fill(ANSWER)")
        L.append("q(%s).%s%s%s" % (q, act, "" if f["required"] else "   # optional", "" if f.get("value") else "   # EMPTY when the run ended"))
        if f["options"]:
            L.append("    # options: %s" % " | ".join(o[:60] for o in f["options"][:12]))
    return "\n".join(L)


def save(url: str, fields: list, result: str, note: str = "", out: str = "", item: str = "") -> str:
    """The recording of this run: questions, kinds, options, filled or empty. Never a value. '' when nothing was written."""
    item = item or os.getenv("JHW_ITEM_ID", "")
    if not item or not fields:
        return ""
    d = os.path.join(out or os.getenv("JHW_OUT", "/agent/out"), "recordings")
    try:
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, re.sub(r"[^\w.-]", "_", item) + ".json")
        rec = {"ts": time.time(), "url": url, "result": result, "note": str(note)[:300], "script": script(url, fields),
               "fields": [{k: f[k] for k in ("q", "kind", "options", "required")} | {"filled": bool(f.get("value"))} for f in fields]}
        with open(p + ".part", "w", encoding="utf-8") as fh:
            json.dump(rec, fh, indent=1, ensure_ascii=False)
        os.replace(p + ".part", p)
        return p
    except Exception as e:
        print("[ashby] recording not written: %s" % type(e).__name__, flush=True)
        return ""
