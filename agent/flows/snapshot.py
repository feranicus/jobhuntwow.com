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
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from deepdom import deep  # noqa: E402

MAX_Q = 12

# The facts of a half-filled form, read in ONE pass. A control is "required" by the HTML attribute,
# aria-required, or a * / "required" in its label; its label comes from the same sources the driver uses.
MISSING_JS = r"""
() => {
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const txt = e => (e && (e.innerText || e.textContent) || '').replace(/\s+/g, ' ').trim();
  const lab = el => {
    const rt = el.getRootNode(), host = hostOf(el);
    const ids = (el.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean);
    let t = ids.map(i => txt((rt.getElementById ? rt : document).getElementById(i))).join(' ').trim();
    if (!t && el.id) t = txt(rt.querySelector('label[for="' + CSS.escape(el.id) + '"]'));
    if (!t) t = txt(el.closest('label'));
    if (!t && host) t = host.getAttribute('label') || host.getAttribute('aria-label') || '';
    if (!t) { let u = el; for (let k = 0; k < 6 && u && !t; k++) { u = upOf(u);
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
    if (type === 'password' && value) value = '***';      // a password never reaches form.json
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
MISSING_JS = deep(MISSING_JS)



def right_page(pages: list, host_hint: str = ""):
    """PURE. The newest page of THIS job's site, or None. ANOTHER JOB'S PAGE IS NEVER A FALLBACK (2026-12-23): the
    engine's own window closes with the engine, so the last open page was an old form, and four jobs in a
    row were saved with somebody else's fields - then he was asked that form's questions."""
    pages = [p for p in pages if str(p.url).startswith("http")]
    if not host_hint:
        return pages[-1] if pages else None
    want = _site(host_hint.split(":")[0])
    return next((p for p in reversed(pages) if _site(re.sub(r"^https?://([^/:?#]+).*$", r"\1", str(p.url))) == want), None)


def _write(d: str, facts: dict, html: str, png: bytes, state: dict) -> dict:
    """One folder per save: form.json, page.html, screen.png and the site's own session (chmod 600)."""
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "page.html"), "w", encoding="utf-8") as fh:
        fh.write(html or "")
    if png:
        with open(os.path.join(d, "screen.png"), "wb") as fh:
            fh.write(png)
    facts["session"] = write_session(state, facts.get("url", ""), d)
    with open(os.path.join(d, "form.json"), "w", encoding="utf-8") as fh:
        json.dump(facts, fh, indent=1)
    facts["dir"] = d
    print("[snapshot] saved %s - %s - %d required field(s) empty, %d error(s), %d filled" % (
        d, str(facts.get("url") or "")[:80], len(facts.get("missing") or []), len(facts.get("errors") or []), len(facts.get("filled") or [])), flush=True)
    return facts


async def take_live(page, reason: str) -> dict:
    """SAVED BY THE ENGINE, FROM ITS OWN PAGE, while that page still exists (JHW_ITEM_ID / JHW_OUT from the worker).
    -> facts or {}. Never raises: a bookkeeping step never costs an application."""
    item, out = os.getenv("JHW_ITEM_ID", ""), os.getenv("JHW_OUT", "/agent/out")
    if not item:
        return {}
    try:
        facts = await page.evaluate(MISSING_JS) or {}
        facts.update(reason=reason, item=item, ts=time.time(), by="engine")
        try:
            png = await page.screenshot(full_page=True)
        except Exception:
            png = b""
        d = os.path.join(out, "snapshots", re.sub(r"[^\w.-]", "_", item), time.strftime("%Y%m%d-%H%M%S"))
        state = await page.context.storage_state()
        try:
            state = dict(state, tab=await page.evaluate(TAB_JS))
        except Exception:
            pass
        return _write(d, facts, await page.content(), png, state)
    except Exception as e:
        print("[snapshot] the engine could not save its page: %s: %s" % (type(e).__name__, str(e)[:120]), flush=True)
        return {}


def take(cdp: str, out_dir: str, item_id: str, reason: str, host_hint: str = "", connect=None) -> dict:
    """SAVE. -> {'dir', 'url', 'missing', 'filled', 'errors'} or {} when there is no page of this job. Never raises."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        print("[snapshot] no page saved: Playwright is not installed on this machine. Normal on the PC, where only the tests run; the browser lives on the server (%s)" % type(e).__name__, flush=True)
        return {}
    try:
        with sync_playwright() as pw:
            b = (connect or pw.chromium.connect_over_cdp)(cdp)
            page = right_page([p for c in b.contexts for p in c.pages], host_hint)
            if page is None:
                print("[snapshot] no open page of %s - nothing saved (another job's page is never used)" % (host_hint or "this job"), flush=True)
                return {}
            facts = page.evaluate(MISSING_JS) or {}
            d = os.path.join(out_dir, "snapshots", re.sub(r"[^\w.-]", "_", item_id), time.strftime("%Y%m%d-%H%M%S"))
            try:
                png = page.screenshot(full_page=True)
            except Exception:
                png = b""
            facts.update(reason=reason, item=item_id, ts=time.time())
            state = page.context.storage_state()
            try:
                state = dict(state, tab=page.evaluate(TAB_JS))
            except Exception:
                pass
            return _write(d, facts, page.content(), png, state)
    except Exception as e:
        print("[snapshot] could not save: %s: %s" % (type(e).__name__, str(e)[:120]), flush=True)
        return {}


# ─────────────────────────────────────────────── THE SESSION, so "finish it yourself" resumes (2026-12-14)
# His words: "it needs to give me its saved state just before it skipped or received captcha ... not begin
# from nothing". The page's own site session (cookies + localStorage of THAT site only) is kept beside the
# snapshot, chmod 600, never in git (out/ is gitignored), never printed. handoff() restores it into the
# live Chrome, opens the saved URL and puts the saved values back - no model call.
def _site(host: str) -> str:
    parts = [p for p in str(host or "").lower().split(".") if p]
    n = 3 if len(parts) >= 3 and parts[-2] in ("co", "com", "org", "ac", "gov", "net") and len(parts[-1]) == 2 else 2
    return ".".join(parts[-n:])


def site_only(state: dict, url: str) -> dict:
    """PURE. The storage_state reduced to the page's own site - never every site the browser has seen."""
    from urllib.parse import urlparse
    site = _site(urlparse(str(url or "")).hostname or "")
    if not site:
        return {"cookies": [], "origins": []}
    ck = [c for c in (state or {}).get("cookies", []) or []
          if str(c.get("domain", "")).lstrip(".").lower().endswith(site)]
    og = [o for o in (state or {}).get("origins", []) or []
          if (urlparse(str(o.get("origin", ""))).hostname or "").lower().endswith(site)]
    return {"cookies": ck, "origins": og}


TAB_JS = """() => { const o = {}; try { for (let i = 0; i < sessionStorage.length; i++) { const k = sessionStorage.key(i);
  o[k] = sessionStorage.getItem(k); } } catch (e) {} return {origin: location.origin, items: o}; }"""


def write_session(state: dict, url: str, d: str) -> str:
    """-> 'saved N cookie(s)' / the reason it was not. Never raises, never logs a value."""
    try:
        st = site_only(state, url)
        if (state or {}).get("tab"):
            st["tab"] = state["tab"]                 # sessionStorage of this one tab: where a wizard keeps its step
        path = os.path.join(d, "session.json")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(st, fh)
        return "saved %d cookie(s), %d origin(s)" % (len(st["cookies"]), len(st["origins"]))
    except Exception as e:
        return "session not saved: %s" % type(e).__name__


def form_url(url: str) -> str:
    """PURE. The page that carries the FORM. The engine reaches it by a click, so the saved address is the posting's: Ashby
    and Lever keep the form one step further (2026-12-25: his job came back on the Overview tab, 0 values put back)."""
    m = re.match(r"^(https?://jobs\.(?:eu\.)?(ashbyhq\.com|lever\.co)/[^/?#]+/[0-9a-f-]{36})/?(\?[^#]*)?$", str(url or ""), re.I)
    if not m:
        return str(url or "")
    return m.group(1) + ("/application" if "ashby" in m.group(2).lower() else "/apply") + (m.group(3) or "")


FIELDS_JS = """() => [...document.querySelectorAll('input,textarea,select')].filter(e => { const r = e.getBoundingClientRect();
  return r.width > 2 && r.height > 2 && !/^(hidden|submit|button|file)$/i.test(e.type || ''); }).length"""
# which document an upload box asks for. An "autofill from resume" box is none: it rewrites the whole form.
UPLOAD_JS = """e => { if (e.closest('[class*=autofill]')) return ''; let u = e; for (let i = 0; i < 6 && u; i++) { u = u.parentElement;
  const t = (u && u.innerText || '').trim().slice(0, 80); if (/cover|anschreiben|motivation/i.test(t)) return 'cover';
  if (/r[e\u00e9]sum[e\u00e9]|\\bcv\\b|lebenslauf/i.test(t)) return 'resume'; } return ''; }"""


def restore(cdp: str, snap: dict, fill_js: str = "", select_js: str = "", connect=None, docs=None) -> dict:
    """FINISH IT YOURSELF FROM WHERE IT STOPPED. Puts the saved session into the live Chrome, opens the saved
    URL in a NEW tab (left open for him), and puts back every saved value - text by FILL_JS, a list by
    SELECT_JS, read back by the page itself. Passwords ('***') and ticks are never replayed.
    -> {'ok', 'url', 'cookies', 'refilled', 'missed', 'why'}. Never raises."""
    res = {"ok": False, "url": str((snap or {}).get("url") or ""), "cookies": 0, "refilled": 0, "missed": [], "docs": [], "why": ""}
    res["url"] = form_url(res["url"])
    d = str((snap or {}).get("dir") or "")
    if not res["url"].startswith("http"):
        res["why"] = "no saved page for this job"
        return res
    try:
        st = json.load(open(os.path.join(d, "session.json"), encoding="utf-8")) if d else {}
    except (OSError, ValueError):
        st = {}
    if connect is not None:
        # an INJECTED browser (tests, or a caller that already holds one) needs no Playwright import -
        # his PC has no Playwright, and a check that only runs where it is installed is not a check
        import contextlib
        _pw_cm = contextlib.nullcontext(None)
    else:
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:
            res["why"] = "playwright unavailable: %s" % type(e).__name__
            return res
        _pw_cm = sync_playwright()
    try:
        with _pw_cm as pw:
            b = (connect or pw.chromium.connect_over_cdp)(cdp)
            ctx = b.contexts[0] if b.contexts else b.new_context()
            if st.get("cookies"):
                ctx.add_cookies(st["cookies"])
                res["cookies"] = len(st["cookies"])
            page = ctx.new_page()
            for o in st.get("origins") or []:
                if o.get("localStorage"):
                    try:
                        page.goto(o["origin"], wait_until="domcontentloaded", timeout=30000)
                        page.evaluate("(kv)=>{for(const x of kv){try{localStorage.setItem(x.name,x.value)}catch(e){}}}",
                                      o["localStorage"])
                    except Exception:
                        pass
            page.goto(res["url"], wait_until="domcontentloaded", timeout=45000)
            tab = st.get("tab") or {}
            if tab.get("items"):
                # only on the very origin it came from; the page then starts again with its own step in place
                try:
                    if page.evaluate("(t)=>{if(location.origin!==t.origin)return false;for(const k in t.items)sessionStorage.setItem(k,t.items[k]);return true}", tab):
                        page.goto(res["url"], wait_until="domcontentloaded", timeout=45000)
                except Exception:
                    pass
            page.wait_for_timeout(1500)
            for _ in range(12):                      # the form is drawn by scripts: wait for its boxes, 18 s at most
                try:
                    n = page.evaluate(FIELDS_JS)
                except Exception:
                    break
                if not isinstance(n, int) or n:
                    break
                page.wait_for_timeout(1500)
            if docs:
                # HIS DOCUMENTS FIRST: a saved page cannot give a file back
                try:
                    for el in page.query_selector_all("input[type=file]"):
                        kind = el.evaluate(UPLOAD_JS)
                        if docs.get(kind) and kind not in res["docs"]:
                            el.set_input_files(docs[kind])
                            res["docs"].append(kind)
                            page.wait_for_timeout(1500)
                except Exception as e:
                    print("[snapshot] the documents were not put back: %s" % type(e).__name__, flush=True)
            for f in (snap.get("filled") or []):
                lab, val, typ = str(f.get("label") or ""), str(f.get("value") or ""), str(f.get("type") or "")
                if not lab or not val or val == "***" or typ in ("checkbox", "radio", "password", "file"):
                    continue
                try:
                    if typ == "select" and select_js:
                        r = page.evaluate(select_js, {"label": lab, "want": val}) or {}
                    elif fill_js:
                        r = page.evaluate(fill_js, {"label": lab, "value": val}) or {}
                    else:
                        r = {}
                    ok = bool(r.get("ok"))
                except Exception:
                    ok = False
                if ok:
                    res["refilled"] += 1
                else:
                    res["missed"].append(lab[:60])
            res["url"] = page.url
            if res["missed"] and not res["refilled"]:
                # NOTHING WAS PUT BACK = NOT REOPENED (2026-12-25: "0 value(s) put back" was announced as READY FOR YOU)
                res["why"] = "none of the %d saved values found its box" % len(res["missed"])
                try:
                    page.close()
                except Exception:
                    pass
            else:
                res["ok"] = True
    except Exception as e:
        res["why"] = "%s: %s" % (type(e).__name__, str(e)[:100])
    return res


_PASSWORD = re.compile(r"passwor[dt]|kennwort|mot de passe", re.I)      # the engine's own to fill, never a question for him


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
    return {"answerable": answerable, "ask": [m["label"] for m in missing if m["label"] not in answerable
                                             and str(m.get("type") or "") != "password" and not _PASSWORD.search(m["label"])]}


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
    st = {"cookies": [{"name": "sid", "domain": ".personio.com"}, {"name": "x", "domain": "tracker.example"},
                      {"name": "a", "domain": "acme.jobs.personio.com"}],
          "origins": [{"origin": "https://acme.jobs.personio.com", "localStorage": [{"name": "k", "value": "v"}]},
                      {"origin": "https://www.google.com", "localStorage": []}]}
    so = site_only(st, "https://acme.jobs.personio.com/job/9")
    if [c["name"] for c in so["cookies"]] != ["sid", "a"] or [o["origin"] for o in so["origins"]] != ["https://acme.jobs.personio.com"]:
        fails.append("only the page's OWN site session is kept - never another site's cookies")
    if _site("jobs.example.co.uk") != "example.co.uk":
        fails.append("a two-label public suffix keeps three labels")
    if "type === 'password' && value) value = '***'" not in MISSING_JS:
        fails.append("a password value never reaches form.json")
    for f in fails:
        print("  FAIL  " + f)
    print("snapshot selftest: %d check(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(selftest())
