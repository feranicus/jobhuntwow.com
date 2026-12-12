"""SAVE -> LEARN -> CONTINUE: what happens to a form the engine could not finish (2026-12-12, his order:
"store those bad recordings ... save to continue them later ... learn what is missing ... continue the left
process ... fully automated").

  1. SAVE      take(): the page as it stands - HTML, a screenshot, and the facts that matter: every
               REQUIRED control still empty (label, type, options), every validation error, every
               control that HAS a value (so a wrong pick like "Bulgaria" is visible). Written under
               out/snapshots/<item>/<ts>/ and attached to the Pipeline card.
  2. LEARN     plan(): the missing questions go to Jev (intents.route) against HIS stored answers;
               what Jev cannot route becomes ONE Telegram question listing them all, numbered.
  3. STORE     parse_answers() + learn(): his numbered reply is split and every answer is stored in the
               one answer store (memory.sqlite) - from then on every form that asks it, in any words,
               is filled from it by tier 1 / Jev.
  4. CONTINUE  the job is re-queued; the engine runs with JHW_RESUME_TAB=1, so a form that is still
               open is continued where it stopped, not reloaded.

Nothing here decides a value: a value is HIS (candidate.md, his answers) or it is asked. Never raises.
"""
from __future__ import annotations

import json
import os
import re
import time

MAX_Q = 12

# The facts of a half-filled form, read in ONE pass. A control is "required" by the HTML attribute,
# aria-required, or a * / "required" in its label; its label comes from the same sources the driver uses.
MISSING_JS = r"""
() => {
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const txt = e => (e && (e.innerText || e.textContent) || '').replace(/\s+/g, ' ').trim();
  const lab = el => {
    const ids = (el.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean);
    let t = ids.map(i => txt(document.getElementById(i))).join(' ').trim();
    if (!t && el.id) t = txt(document.querySelector('label[for="' + CSS.escape(el.id) + '"]'));
    if (!t) t = txt(el.closest('label'));
    if (!t) { let u = el; for (let k = 0; k < 6 && u && !t; k++) { u = u.parentElement;
      const q = u && u.querySelector('label, legend, [class*=label], [class*=question]'); t = txt(q); } }
    return (t || el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.name || '').slice(0, 200);
  };
  const out = {url: location.href, title: document.title, missing: [], filled: [], errors: []};
  const seen = new Set();
  for (const el of document.querySelectorAll('input, select, textarea, [role=combobox]')) {
    const type = (el.getAttribute('type') || el.tagName).toLowerCase();
    if (['hidden', 'submit', 'button', 'file', 'image', 'reset'].includes(type) || !vis(el)) continue;
    const label = lab(el);
    const required = el.required || el.getAttribute('aria-required') === 'true' || /\*|required/i.test(label);
    let value = '';
    if (type === 'checkbox' || type === 'radio') {
      const group = el.name ? [...document.querySelectorAll('input[name="' + CSS.escape(el.name) + '"]')] : [el];
      const key = 'g:' + (el.name || label); if (seen.has(key)) continue; seen.add(key);
      const on = group.filter(g => g.checked);
      value = on.map(g => lab(g)).join('; ');
      const opts = group.map(g => lab(g)).slice(0, 20);
      const glabel = txt(el.closest('fieldset, [role=radiogroup], [role=group]')?.querySelector('legend, [class*=label], [class*=question]')) || label;
      (value ? out.filled : (required ? out.missing : [])).push({label: glabel.slice(0, 200), type, options: opts, value});
      continue;
    }
    value = el.tagName === 'SELECT' ? (el.selectedIndex > 0 ? txt(el.options[el.selectedIndex]) : '') : (el.value || '').trim();
    const opts = el.tagName === 'SELECT' ? [...el.options].map(o => txt(o)).filter(Boolean).slice(0, 40) : [];
    if (value) out.filled.push({label, type, value: value.slice(0, 120)});
    else if (required) out.missing.push({label, type, options: opts});
  }
  for (const e of document.querySelectorAll('[role=alert], [aria-invalid=true], .error, [class*=error]')) {
    const t = txt(e); if (t && t.length < 200 && vis(e)) out.errors.push(t);
  }
  out.errors = [...new Set(out.errors)].slice(0, 20);
  return out;
}
"""


def take(cdp: str, out_dir: str, item_id: str, reason: str, host_hint: str = "", connect=None) -> dict:
    """SAVE. -> {'dir', 'url', 'missing', 'filled', 'errors'} or {} when there is no page. Never raises."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        print("[snapshot] playwright unavailable: %s" % type(e).__name__, flush=True)
        return {}
    try:
        with sync_playwright() as pw:
            b = (connect or pw.chromium.connect_over_cdp)(cdp)
            pages = [p for c in b.contexts for p in c.pages if str(p.url).startswith("http")]
            page = next((p for p in reversed(pages) if host_hint and host_hint in p.url), None) or (pages[-1] if pages else None)
            if page is None:
                return {}
            facts = page.evaluate(MISSING_JS) or {}
            d = os.path.join(out_dir, "snapshots", re.sub(r"[^\w.-]", "_", item_id), time.strftime("%Y%m%d-%H%M%S"))
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "page.html"), "w", encoding="utf-8") as fh:
                fh.write(page.content())
            try:
                page.screenshot(path=os.path.join(d, "screen.png"), full_page=True)
            except Exception:
                pass
            facts.update(reason=reason, item=item_id, ts=time.time())
            with open(os.path.join(d, "form.json"), "w", encoding="utf-8") as fh:
                json.dump(facts, fh, indent=1)
            facts["dir"] = d
            print("[snapshot] saved %s - %d required field(s) empty, %d error(s), %d filled" % (
                d, len(facts.get("missing") or []), len(facts.get("errors") or []), len(facts.get("filled") or [])), flush=True)
            return facts
    except Exception as e:
        print("[snapshot] could not save: %s: %s" % (type(e).__name__, str(e)[:120]), flush=True)
        return {}


def plan(facts: dict, route=None) -> dict:
    """LEARN, step 1 - PURE apart from `route` (intents.route bound to his answers).
    -> {'answerable': {label: value}, 'ask': [labels his stored answers do not cover]}"""
    missing = [m for m in (facts.get("missing") or []) if str(m.get("label") or "").strip()][:MAX_Q]
    routed = {}
    if route is not None and missing:
        try:
            routed = route([{"label": m["label"], "type": m.get("type") or "text", "options": m.get("options") or []}
                            for m in missing]) or {}
        except Exception as e:
            print("[snapshot] routing failed: %s" % type(e).__name__, flush=True)
    answerable = {k: (v[0] if isinstance(v, (tuple, list)) else v) for k, v in routed.items()}
    return {"answerable": answerable, "ask": [m["label"] for m in missing if m["label"] not in answerable]}


def question_text(job: str, labels: list) -> str:
    lines = ["To finish %s I need %d answer%s from you:" % (job or "this application", len(labels), "" if len(labels) == 1 else "s")]
    lines += ["%d. %s" % (i + 1, l) for i, l in enumerate(labels)]
    if len(labels) > 1:
        lines.append("Reply in one message, one line each: 1: your answer, 2: your answer ...")
    lines.append("I remember every answer for all future applications, then continue this one where it stopped.")
    return "\n".join(lines)


def parse_answers(reply: str, labels: list) -> dict:
    """PURE. His reply -> {label: answer}. One question: the whole reply. Several: '1: x' / '1) x' / '1. x'
    lines; a question he did not number is left unanswered (never guessed)."""
    reply = str(reply or "").strip()
    if not reply or not labels:
        return {}
    if len(labels) == 1:
        return {labels[0]: reply}
    out = {}
    for m in re.finditer(r"(?m)^\s*(\d{1,2})\s*[:.)\-]\s*(.+?)\s*$", reply):
        n = int(m.group(1)) - 1
        if 0 <= n < len(labels) and m.group(2).strip():
            out[labels[n]] = m.group(2).strip()
    return out


def learn(answers: dict, remember) -> int:
    """STORE: every answer into the one answer store (memory.remember(q, a, source='human')). -> stored."""
    n = 0
    for q, a in (answers or {}).items():
        try:
            if remember(q, a):
                n += 1
        except Exception as e:
            print("[snapshot] could not store %r: %s" % (q[:40], type(e).__name__), flush=True)
    return n


def selftest() -> int:
    fails = []
    facts = {"missing": [{"label": "Location*", "type": "text", "options": []},
                         {"label": "Can you pass a security background check?*", "type": "text", "options": []},
                         {"label": "Do you hold an active PMP certification?*", "type": "radio", "options": ["Yes", "No"]}]}
    p = plan(facts, route=lambda fs: {"Location*": ("Friedberg, Germany", "intent:city p=0.95")})
    if p["answerable"] != {"Location*": "Friedberg, Germany"} or p["ask"] != [
            "Can you pass a security background check?*", "Do you hold an active PMP certification?*"]:
        fails.append("plan: Jev-routed fields are answerable, the rest are asked")
    q = question_text("Senior PM at blp", p["ask"])
    if "1. Can you pass" not in q or "2. Do you hold" not in q or "1: your answer" not in q:
        fails.append("ONE numbered question listing them all")
    a = parse_answers("1: Yes, I can\n2) No", p["ask"])
    if a != {"Can you pass a security background check?*": "Yes, I can", "Do you hold an active PMP certification?*": "No"}:
        fails.append("a numbered reply is split per question")
    if parse_answers("Yes", ["Q?"]) != {"Q?": "Yes"} or parse_answers("just yes", p["ask"]) != {}:
        fails.append("one question takes the whole reply; an unnumbered reply to several answers NOTHING (no guess)")
    stored = []
    if learn(a, lambda q_, a_: stored.append((q_, a_)) or True) != 2 or len(stored) != 2:
        fails.append("every answer is stored")
    if plan({"missing": []})["ask"] != [] or plan(facts, route=lambda fs: (_ for _ in ()).throw(OSError("x")))["ask"].__len__() != 3:
        fails.append("nothing missing = nothing to ask; routing down = ask them all")
    for f in fails:
        print("  FAIL  " + f)
    print("snapshot selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(selftest())
