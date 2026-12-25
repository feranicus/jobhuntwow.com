#!/usr/bin/env python3
"""READ THE FORM FROM THE ATS, NOT FROM THE PIXELS - schema-first form filling (2026-12-11).

His words: "now it's a total disaster" - the driver read ~25-180 DOM elements, asked a model what to
do, clicked ONE thing, and repeated up to 45 times; a 3-model panel voted on every dropdown. Three of
the ATS he meets most PUBLISH the exact form the page renders, with every question, its type, whether
it is required and every allowed option. Measured 2026-12-11, in a real browser / on the real API:

  * Greenhouse  GET boards-api.greenhouse.io/v1/boards/<board>/jobs/<id>?questions=true  (public)
                Canonical 5569916 -> 20 questions incl. 314 country options, gender, race, nationality
  * Ashby       POST jobs.ashbyhq.com/api/non-user-graphql  ApiJobPosting { applicationForm }
                (the query the page itself runs; only from the page's own origin) n8n EM -> 22 fields
  * Rippling    __NEXT_DATA__ props.pageProps.apiData.jobPost.activeJobApplication
                .additionalQuestions[].form.questions  (embedded in the page) summithq -> salary, state...

So every field is answered ONCE, up front, per page:
  1. deterministic - his recordings, candidate.md, US rules, the profile   (no model, no cost)
  2. ONE batched model call for everything left, with the allowed options in the prompt
  3. Python validation - a choice must be one of the published options; salary and self-declarations
     never come from a model; a password never comes from here at all (atscreds owns it).
The driver then fills from this table (rung "schema") and only falls back to its step loop for what
the table could not answer. Never raises; no schema -> [] and the old path runs unchanged."""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
SELF_DECL = re.compile(r"gender|\bsex\b|pronoun|race|ethnic|hispanic|latin[oa]|veteran|disabilit|sexual|"
                       r"orientation|transgender|religio|nationality|citizenship", re.I)
NEVER_MODEL = re.compile(SELF_DECL.pattern + r"|salary|compensation|pay expectation|expected pay|password|"
                         r"passwort|social security|\bssn\b|date of birth|birth ?date", re.I)


def norm(s: str) -> str:
    """PURE. The key a schema label and a DOM label share (the DOM side is cut at 70 chars)."""
    s = re.sub(r"<[^>]+>", " ", str(s or ""))
    s = re.sub(r"[*:?]+", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()[:60]


def field(key, label, ftype, required, options=(), source="", selector=""):
    return {"key": str(key), "label": re.sub(r"\s+", " ", str(label or "")).strip(), "type": ftype,
            "required": bool(required), "options": [str(o) for o in (options or []) if str(o).strip()],
            "source": source, "selector": selector}


# ------------------------------------------------------------------------------- readers
_GH_TYPES = {"input_text": "text", "textarea": "textarea", "input_file": "file",
             "multi_value_single_select": "select", "multi_value_multi_select": "multiselect"}


def greenhouse_ids(url: str) -> tuple:
    """(board, job_id) from any Greenhouse URL shape, or ('', '')."""
    u = urllib.parse.urlparse(url or "")
    q = urllib.parse.parse_qs(u.query)
    if "greenhouse.io" not in u.netloc:
        if q.get("gh_jid") and q.get("for"):
            return q["for"][0], q["gh_jid"][0]
        return "", ""
    if q.get("for") and (q.get("token") or q.get("gh_jid")):
        return q["for"][0], (q.get("token") or q.get("gh_jid"))[0]
    m = re.search(r"/([^/]+)/jobs/(\d+)", u.path)
    return (m.group(1), m.group(2)) if m else ("", "")


def parse_greenhouse(d: dict) -> list:
    """PURE. The boards-api ?questions=true JSON -> fields."""
    out = []
    for q in (d or {}).get("questions") or []:
        fs = q.get("fields") or []
        main = next((f for f in fs if f.get("type") != "textarea" or len(fs) == 1), fs[0] if fs else {})
        if not main:
            continue
        opts = [v.get("label") for v in (main.get("values") or []) if isinstance(v, dict)]
        out.append(field(main.get("name"), q.get("label"), _GH_TYPES.get(main.get("type"), "text"),
                         q.get("required"), opts, "greenhouse-api"))
    return out


def read_greenhouse(url: str, opener=None) -> list:
    board, jid = greenhouse_ids(url)
    if not board:
        return []
    api = "https://boards-api.greenhouse.io/v1/boards/%s/jobs/%s?questions=true" % (board, jid)
    try:
        req = urllib.request.Request(api, headers={"User-Agent": UA, "Accept": "application/json"})
        with (opener or urllib.request.urlopen)(req, timeout=20) as r:
            return parse_greenhouse(json.loads(r.read().decode("utf-8", "replace")))
    except Exception as e:
        print("[schema] greenhouse api failed: %s" % type(e).__name__, flush=True)
        return []


_ASHBY_TYPES = {"String": "text", "Email": "text", "Phone": "text", "LongText": "textarea", "File": "file",
                "ValueSelect": "select", "MultiValueSelect": "multiselect", "Boolean": "boolean",
                "Location": "location", "Date": "date", "Number": "text", "Score": "select"}
ASHBY_JS = r"""
async ([org, jid]) => {
  const q = `query ApiJobPosting($organizationHostedJobsPageName: String!, $jobPostingId: String!) {
    jobPosting(organizationHostedJobsPageName: $organizationHostedJobsPageName, jobPostingId: $jobPostingId) {
      id applicationForm { sections { fieldEntries { ... on FormFieldEntry { id field isRequired } } } } } }`;
  const r = await fetch('/api/non-user-graphql?op=ApiJobPosting', {method: 'POST',
    headers: {'content-type': 'application/json'},
    body: JSON.stringify({operationName: 'ApiJobPosting', query: q,
                          variables: {organizationHostedJobsPageName: org, jobPostingId: jid}})});
  return await r.json();
}
"""


def parse_ashby(d: dict) -> list:
    """PURE. ApiJobPosting JSON -> fields (key = the field PATH the page uses in data-field-path)."""
    out = []
    jp = ((d or {}).get("data") or {}).get("jobPosting") or {}
    for s in ((jp.get("applicationForm") or {}).get("sections") or []):
        for fe in s.get("fieldEntries") or []:
            f = fe.get("field") or {}
            if not f.get("path"):
                continue
            opts = [v.get("label") or v.get("value") for v in (f.get("selectableValues") or []) if isinstance(v, dict)]
            out.append(field(f["path"], f.get("title"), _ASHBY_TYPES.get(f.get("type"), "text"),
                             fe.get("isRequired"), opts, "ashby-graphql"))
    return out


RIPPLING_JS = r"""
() => { const n = document.getElementById('__NEXT_DATA__'); if (!n) return null;
  const d = JSON.parse(n.textContent);
  const a = (((d.props || {}).pageProps || {}).apiData || {}).jobPost || {};
  return (a.activeJobApplication || {}).additionalQuestions || null; }
"""


def parse_rippling(blocks) -> list:
    """PURE. additionalQuestions[] -> fields."""
    out = []
    for b in blocks or []:
        for q in ((b or {}).get("form") or {}).get("questions") or []:
            opts = [c if isinstance(c, str) else (c.get("label") or c.get("value") or "") for c in (q.get("strChoices") or [])]
            qt = str(q.get("questionType") or "")
            # measured: Rippling sets isMultiSelectEnabled on a single Yes/No KNOCKOUT combobox; only a
            # MULTI_* question type is really multi-choice
            t = ("multiselect" if "MULTI" in qt else "select") if opts else \
                ("textarea" if "LONG" in qt else "boolean" if "BOOL" in qt or "YES_NO" in qt else "text")
            out.append(field(q.get("uniqueKey"), q.get("title"), t, q.get("isRequired"), opts, "rippling-nextdata"))
    return out


# LEVER (MEASURED 2026-12-12 on planettechnologies/91cc1a74 in a real browser): every custom question is
# a hidden `cards[<uuid>][baseTemplate]` JSON (text, type text|textarea|multiple-choice|..., required,
# options) and its input is `cards[<uuid>][field<N>]`; the standard fields have fixed names (name, email,
# phone, org, urls[LinkedIn], ...) and the EEO selects are eeo[gender|race|veteran|disability]. Stable
# NAMES = Playwright can fill the whole form directly, in seconds, with no model and no DOM guessing.
LEVER_JS = r"""
() => {
  const out = [];
  for (const h of document.querySelectorAll('input[type=hidden][name$="[baseTemplate]"]')) {
    let j; try { j = JSON.parse(h.value); } catch (e) { continue; }
    const card = h.name.replace(/\[baseTemplate\]$/, '');
    (j.fields || []).forEach((f, i) => out.push({name: card + '[field' + i + ']', text: f.text, type: f.type,
      required: !!f.required, options: (f.options || []).map(o => o.text)}));
  }
  const std = [['name','Full name'],['email','Email'],['phone','Phone'],['org','Current company'],
               ['urls[LinkedIn]','LinkedIn URL'],['urls[GitHub]','GitHub URL'],['urls[Portfolio]','Portfolio URL'],
               ['urls[Other]','Other website'],['location','Current location']];
  for (const [n, t] of std) { const el = document.querySelector('[name="' + n + '"]');
    if (el) out.push({name: n, text: t, type: 'text', required: !!el.required, options: []}); }
  for (const s of document.querySelectorAll('select[name^="eeo["]')) {
    const lab = {"eeo[gender]": "Gender", "eeo[race]": "Race", "eeo[veteran]": "Veteran status",
                 "eeo[disability]": "Disability status"}[s.name] || s.name;
    out.push({name: s.name, text: lab, type: 'select', required: false,
              options: [...s.options].map(o => o.text).filter(t => t && !/^select/i.test(t))});
  }
  return out;
}
"""
_LEVER_TYPES = {"text": "text", "textarea": "textarea", "multiple-choice": "radio", "multiple-select": "multiselect",
                "dropdown": "select", "file-upload": "file"}


def parse_lever(rows) -> list:
    """PURE. LEVER_JS rows -> fields, each with the stable CSS selector of its own input."""
    out = []
    for r in rows or []:
        if not r.get("name"):
            continue
        t = _LEVER_TYPES.get(str(r.get("type") or ""), "text")
        out.append(field(r["name"], r.get("text"), t, r.get("required"), r.get("options"), "lever-basetemplate",
                         selector='[name="%s"]' % str(r["name"]).replace('"', '\\"')))
    return out


SELECTED_JS = "(s) => { const e = document.querySelector(s); const o = e && e.options && e.options[e.selectedIndex]; return o ? o.text : ''; }"
SET_SELECT_JS = """(a) => { const e = document.querySelector(a.sel); if (!e || !e.options) return '';
  const n = t => (t || '').replace(/\\s+/g, ' ').trim(); const o = [...e.options].find(o => n(o.text) === n(a.text)); if (!o) return '';
  Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(e, o.value);
  for (const t of ['input', 'change']) e.dispatchEvent(new Event(t, {bubbles: true}));
  const p = e.options[e.selectedIndex]; return p ? p.text : ''; }"""


def same(a, b) -> bool:
    return " ".join(str(a or "").split()) == " ".join(str(b or "").split()) != ""


async def fill_direct(page, fields: list, table: dict, log=print, on_refused=None) -> int:
    """PLAYWRIGHT, NO MODEL: every field that has a stable selector AND an answer in `table` is written
    by its own name, then READ BACK (a write is not done until it is read back). -> fields that took."""
    took = 0
    for f in fields:
        sel = f.get("selector")
        hit = lookup(table, f["label"]) if sel else ("", "")
        val = hit[0]
        if not sel or not val or f["type"] == "file":
            continue
        try:
            if f["type"] == "radio":
                opt = pick_option(val, f["options"]) or val
                loc = page.locator('%s[value="%s"]' % (sel, opt.replace('"', '\\"')))
                await loc.first.check(timeout=4000)
                ok = await loc.first.is_checked()
            elif f["type"] == "select":
                opt = pick_option(val, f["options"])
                if not opt:
                    continue
                # 25 Dec 2026, Planet: all four voluntary lists stayed on "Select ..." and the log said only "Error". Two ways now,
                # each read back, and the reason is written down.
                ok, why = False, ""
                try:
                    await page.select_option(sel, label=opt, timeout=4000)
                    ok = same(await page.evaluate(SELECTED_JS, sel), opt)
                except Exception as e:
                    why = " ".join(str(e).split())[:140]
                if not ok:
                    ok = same(await page.evaluate(SET_SELECT_JS, {"sel": sel, "text": opt}), opt)
                    if why or not ok:
                        log("[schema] %r: the list was set %s (%s)" % (f["label"][:40], "by its own value" if ok else "NOT", why or "it did not keep the choice"))
            else:
                await page.fill(sel, str(val), timeout=4000)
                ok = (await page.input_value(sel)) == str(val)
        except Exception as e:
            log("[schema] direct fill %r failed: %s: %s" % (f["label"][:40], type(e).__name__, " ".join(str(e).split())[:200]))
            continue
        if not ok:
            log("[schema] %r did NOT keep the value (read back differs)" % f["label"][:50])
            if on_refused is not None and str(hit[1]).startswith("tier1:"):
                on_refused(f)                  # a cached signature the site refused is forgotten
            continue
        if ok:
            took += 1
            log("[schema] %r = %r  (direct, by name, via %s, read back)" % (
                f["label"][:50], "***" if SELF_DECL.search(f["label"]) else str(val)[:40], hit[1]))
    return took


def publishes_schema(url: str) -> bool:
    """PURE. True when this ATS publishes its form (read() has a reader for it). The engine then goes
    STRAIGHT to the schema-first driver: Stagehand's agent only added a 500 and minutes here (2026-12-11)."""
    u = str(url or "")
    host = urllib.parse.urlparse(u).netloc.lower()
    return ("greenhouse.io" in host or "gh_jid=" in u or bool(re.search(r"ashbyhq\.com/[^/?#]+/[0-9a-f-]{36}", u))
            or "rippling.com" in host or "jobs.lever.co" in host)


async def read(page, url: str = "", opener=None) -> list:
    """Dispatch by host. Never raises; [] = no published schema (the old path runs)."""
    url = url or getattr(page, "url", "") or ""
    host = urllib.parse.urlparse(url).netloc.lower()
    try:
        if "greenhouse.io" in host or "gh_jid=" in url:
            return read_greenhouse(url, opener)
        if "ashbyhq.com" in host:
            m = re.search(r"ashbyhq\.com/([^/?#]+)/([0-9a-f-]{36})", url)
            if not m:
                return []
            return parse_ashby(await page.evaluate(ASHBY_JS, [m.group(1), m.group(2)]))
        if "rippling.com" in host:
            return parse_rippling(await page.evaluate(RIPPLING_JS))
        if "jobs.lever.co" in host:
            return parse_lever(await page.evaluate(LEVER_JS))
    except Exception as e:
        print("[schema] %s reader failed: %s %s" % (host, type(e).__name__, str(e)[:100]), flush=True)
    return []


# ------------------------------------------------------------------------------- answering
def pick_option(value: str, options: list) -> str:
    """PURE. The published option this value means, or '' - never a guess between two."""
    v = norm(value)
    if not v or not options:
        return value if not options else ""
    for o in options:
        if norm(o) == v:
            return o
    hits = [o for o in options if v in norm(o) or (len(norm(o)) >= 2 and norm(o) in v)]
    if len(hits) == 1:
        return hits[0]
    if v in ("yes", "no"):
        hits = [o for o in options if norm(o).startswith(v)]
        return hits[0] if len(hits) == 1 else ""
    return ""


def _batch_prompt(fields: list, facts: str, job: str) -> list:
    rows = []
    for f in fields:
        line = "- key=%s | %s | type=%s%s" % (f["key"], f["label"][:300], f["type"], " | REQUIRED" if f["required"] else "")
        if f["options"]:
            line += " | options=" + json.dumps(f["options"][:60], ensure_ascii=False)
        rows.append(line)
    return [
        {"role": "system", "content":
         "You fill a job application form for ONE candidate, from his facts only. Reply with ONLY a JSON "
         "object {\"answers\": {\"<key>\": <value or null>}}. For a field with options the value MUST be one "
         "option copied exactly (a list of options for multiselect). Free text: concise, first person, true "
         "to the facts. If the facts do not answer a field, use null - never invent employers, dates, "
         "numbers, credentials or legal statements."},
        {"role": "user", "content": "CANDIDATE FACTS:\n%s\n\nJOB:\n%s\n\nFIELDS:\n%s" % (facts[:9000], job[:1500], "\n".join(rows))}]


def validate(f: dict, value) -> str:
    """PURE. A model's value for f, or '' when it breaks the field's contract."""
    if value is None:
        return ""
    if f["type"] == "multiselect":
        vals = value if isinstance(value, list) else [value]
        got = [pick_option(str(x), f["options"]) for x in vals]
        got = [g for g in got if g]
        return "; ".join(dict.fromkeys(got))
    if f["options"]:
        return pick_option(str(value), f["options"])
    s = str(value).strip()
    if f["type"] == "boolean":
        return "Yes" if norm(s) in ("yes", "true") else "No" if norm(s) in ("no", "false") else ""
    if not s or len(s) > 3000 or re.search(r"\b(n/?a|lorem|placeholder|todo|\[.*?\])\b", s, re.I) and len(s) < 12:
        return ""
    return s


async def answer_all(fields: list, deterministic, llm=None, facts: str = "", job: str = "", router=None) -> dict:
    """{norm(label): (value, via)} for every field we can answer. `deterministic(label, field) -> (v, via)`
    is the driver's own ladder (no model); `llm(messages) -> str` is ONE call for the rest."""
    out, todo = {}, []
    for f in fields:
        if f["type"] == "file" or re.search(r"password|passwort", f["label"], re.I):
            continue                                   # documents are attached, passwords are atscreds'
        v, via = "", ""
        try:
            v, via = deterministic(f["label"], f) or ("", "")
        except Exception as e:
            print("[schema] deterministic %r failed: %s" % (f["label"][:40], type(e).__name__), flush=True)
        if v and f["options"]:
            want = v
            v = (validate(f, [x.strip() for x in str(v).split(";")]) if f["type"] == "multiselect"
                 else pick_option(v, f["options"]))
            if not v and not SELF_DECL.search(f["label"]):
                # his answer is not on the list ("Delaware" among 33 hiring states): the list's own
                # "Other" says exactly that - never a neighbouring real option
                v = next((o for o in f["options"] if norm(o) == "other"), "")
                if v:
                    print("[schema] %r: %r is not offered - chose the list's 'Other'" % (f["label"][:50], want), flush=True)
        if v:
            out[norm(f["label"])] = (v, via or "fact")
        elif not NEVER_MODEL.search(f["label"]) and f["type"] != "location":
            todo.append(f)
    if todo and router is not None:
        # JEV ROUTES, HIS VALUES (intents.py): a question his stored answers cover is filled from them -
        # the text model below only sees what nothing of his covers
        try:
            import asyncio
            routed = await asyncio.to_thread(router, todo) or {}
        except Exception as e:
            print("[schema] intent routing failed: %s" % type(e).__name__, flush=True)
            routed = {}
        for f in list(todo):
            if f["label"] in routed:
                out[norm(f["label"])] = routed[f["label"]]
                todo.remove(f)
    if todo and llm is not None:
        try:
            raw = await llm(_batch_prompt(todo, facts, job))
            m = re.search(r"\{.*\}", raw or "", re.S)
            ans = (json.loads(m.group(0)) if m else {}).get("answers") or {}
        except Exception as e:
            print("[schema] the batched model call failed: %s" % type(e).__name__, flush=True)
            ans = {}
        for f in todo:
            v = validate(f, ans.get(f["key"]))
            if v:
                out[norm(f["label"])] = (v, "schema-model")
    return out


def lookup(table: dict, label: str) -> tuple:
    """(value, via) for a DOM label from the schema table - exact, else a unique 40-char prefix."""
    k = norm(label)
    if not k or not table:
        return ("", "")
    if k in table:
        return table[k]
    hits = [v for kk, v in table.items() if len(k) >= 12 and (kk.startswith(k[:40]) or k.startswith(kk[:40]))]
    return hits[0] if len(hits) == 1 else ("", "")


if __name__ == "__main__":
    import asyncio
    import os
    import sys
    fails = []

    def ck(c, n, d=""):
        print(("  ok   " if c else "  FAIL ") + n + (("  - %s" % (d,)) if d not in ("", None) else ""))
        if not c:
            fails.append(n)
    here = os.path.dirname(os.path.abspath(__file__))
    fx = os.path.join(here, "fixtures", "formschema")
    gh = parse_greenhouse(json.load(open(os.path.join(fx, "greenhouse_canonical_5569916.json"), encoding="utf-8")))
    ck(len(gh) >= 18 and gh[0]["key"] == "first_name" and any(f["type"] == "select" and len(f["options"]) > 300 for f in gh),
       "Greenhouse: the public API gives every question, its type and all options (314 countries)", len(gh))
    ck(greenhouse_ids("https://job-boards.greenhouse.io/canonical/jobs/5569916") == ("canonical", "5569916")
       and greenhouse_ids("https://job-boards.greenhouse.io/embed/job_app?for=okx&token=123") == ("okx", "123")
       and greenhouse_ids("https://www.acme.com/careers?gh_jid=77&for=acme") == ("acme", "77"),
       "Greenhouse ids from the job page, the embed and a gh_jid company page")
    ash = parse_ashby(json.load(open(os.path.join(fx, "ashby_n8n_em.json"), encoding="utf-8")))
    ck(any(f["key"] == "_systemfield_email" for f in ash) and any(f["type"] == "multiselect" and f["options"] for f in ash),
       "Ashby: the page's own GraphQL gives field paths, types and options", len(ash))
    rip = parse_rippling(json.load(open(os.path.join(fx, "rippling_summithq.json"), encoding="utf-8")))
    ck(any("salary" in f["label"].lower() for f in rip) and any("sponsorship" in f["label"].lower() and f["options"] for f in rip),
       "Rippling: the questions embedded in the page, with their choices", [f["label"][:40] for f in rip])
    ck(pick_option("yes", ["Yes", "No"]) == "Yes" and pick_option("Germany", ["Germany", "Georgia"]) == "Germany"
       and pick_option("Maybe", ["Yes", "No"]) == "" and pick_option("No", ["No, I do not", "Not applicable"]) == "",
       "an answer becomes a PUBLISHED option or nothing - never a guess between two")

    async def fake_llm(msgs):
        fake_llm.prompt = msgs[-1]["content"]
        return json.dumps({"answers": {f["key"]: (f["options"][0] if f["options"] else "I led cloud migrations.") for f in gh}})
    def det(label, f):
        if norm(label) == "first name":
            return ("Evgeny", "profile")
        if "gender" in label.lower():
            return ("Male", "candidate.md")
        return ("", "")
    table = asyncio.run(answer_all(gh, det, fake_llm, "facts", "job"))
    ck(table.get("first name") == ("Evgeny", "profile"), "deterministic answers come first, with no model")
    ck(not any(("race" in k or "nationality" in k) for k in table) and "Which gender" in "".join(f["label"] for f in gh)
       and lookup(table, "Which gender do you identify as?")[1] == "candidate.md",
       "self-declarations are NEVER sent to the model - race/nationality stay unanswered, gender from candidate.md")
    ck("race" not in getattr(fake_llm, "prompt", "").lower(), "...and they are not even in the model's prompt")
    ck(sum(1 for v in table.values() if v[1] == "schema-model") >= 3, "everything else is answered by ONE batched call")
    ck(lookup(table, "Describe any publicly listed company experience, multi-national compan")[0] != "",
       "a DOM label cut at 70 chars still finds its schema answer")
    print("formschema selftest: %d check(s) failed" % len(fails))
    sys.exit(1 if fails else 0)
