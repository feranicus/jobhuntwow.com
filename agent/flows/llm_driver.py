"""Server-side text-DOM LLM driver — 'page-agent, but ours' (no CDN, no screenshots, no vision).

When deterministic stalls, this finishes the ATS form by asking our DO model (via the droplet proxy)
for ONE action at a time over a compact TEXT view of the page's interactive elements, executing each
with Playwright. When it needs a value it doesn't have, it asks the candidate on TELEGRAM and feeds the
reply back into the model. Never submits.
"""
from __future__ import annotations
import asyncio, json, os, re, sys, time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from playwright.async_api import async_playwright
import httpx
# flows/ ITSELF on the path, exactly as flows/greenhouse.py already does it, so the ladder modules
# import the same way from a container run, a bare run and a self-test.
# NOTE flows/selectors is a DIRECTORY with no __init__.py, i.e. a PEP 420 namespace PORTION, and a
# namespace portion LOSES to a regular module found later on the path -- measured, stdlib `selectors`
# still resolves to /usr/lib/python3.x/selectors.py with flows/ first on sys.path. greenhouse.py has
# carried this insert in production all along.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import ask
except Exception:
    ask = None
try:
    import known as KN          # what he already told us, in any wording (flows/known.py)
except Exception as _e:
    KN = None
    print("[llm_driver] known answers unavailable: %s" % type(_e).__name__, flush=True)
try:
    import formagent as FA      # Nemotron 3.5 Super VL plans the whole page in one look (flows/formagent.py)
except Exception as _e:
    FA = None
    print("[llm_driver] form agent unavailable: %s" % type(_e).__name__, flush=True)
try:
    import fixplan as FP        # the improvement plan + per-site playbooks (flows/fixplan.py)
except Exception as _e:
    FP = None
    print("[llm_driver] fixplan unavailable: %s" % type(_e).__name__, flush=True)
try:
    import confirm as CF        # ONE home for "did the site confirm it" (flows/confirm.py)
except Exception as _e:
    CF = None
    print("[llm_driver] confirm module unavailable: %s" % type(_e).__name__, flush=True)
try:
    import snapshot as SNAP     # the engine saves its own page: nobody else can once it has ended (flows/snapshot.py)
except Exception as _e:
    print(f"[llm_driver] snapshot unavailable: {type(_e).__name__}: {_e}", flush=True)
    SNAP = None
try:
    import docstore as DOCS     # his documents (files he sent in Telegram): flows/docstore.py
except Exception as _e:
    DOCS = None
    print("[llm_driver] docstore unavailable: %s" % type(_e).__name__, flush=True)

# The box's OWN words, for any file input: the nearest ancestor with readable text. Used to match a
# stored document (reference letter, certificate) to an upload box that is NOT the resume/cover box.
BOX_LABEL_JS = ("e => { let u = e; for (let i = 0; i < 8 && u; i++) { u = u.parentElement;"
                " const t = (u && u.innerText || '').trim(); if (t.length > 3) return t.slice(0, 160); }"
                " return ''; }")
# The empty file input that belongs to the control the model named (walk up from it), else ''.
INPUT_FOR_IDX_JS = ("i => { const el = document.querySelector('[data-jhw-idx=\"' + i + '\"]'); let u = el;"
                    " for (let k = 0; k < 7 && u; k++) { const f = u.querySelector && u.querySelector('input[type=file]');"
                    " if (f && !(f.files && f.files.length)) { f.setAttribute('data-jhw-up', '1'); return 'ok'; }"
                    " u = u.parentElement; } return ''; }")


async def attach_file(page, idx, path: str) -> bool:
    """Put HIS file into the upload box the question was about. Read back: only a file the input
    actually holds counts (class 1: a set_input_files that did not throw proves nothing)."""
    try:
        hit = await page.evaluate(INPUT_FOR_IDX_JS, idx) if idx is not None else ""
        if hit:
            loc = page.locator('input[type=file][data-jhw-up="1"]').first
        else:
            empties = []
            inputs = page.locator('input[type=file]')
            for k in range(await inputs.count()):
                if not await inputs.nth(k).evaluate("e => (e.files && e.files.length) || 0"):
                    empties.append(inputs.nth(k))
            if len(empties) != 1:
                print(f"[llm_driver] his file: {len(empties)} empty upload boxes and none tied to the "
                      "question - not guessing which one", flush=True)
                return False
            loc = empties[0]
        await loc.set_input_files(path)
        await page.wait_for_timeout(1200)
        n = await loc.evaluate("e => (e.files && e.files.length) || 0")
        print(f"[llm_driver] attached HIS file {os.path.basename(path)} -> "
              + ("verified" if n else "NOT held by the input"), flush=True)
        return bool(n)
    except Exception as e:
        print(f"[llm_driver] attaching his file failed: {type(e).__name__}: {str(e)[:100]}", flush=True)
        return False

# THE ANSWER LADDER -- the same rungs, the same owners and the same order as flows/greenhouse.py.
# MEASURED on Ashby (jobs.ashbyhq.com/n8n, 2026-08-17): the operator's own recording of that exact
# form was compiled to flows/knowledge/ashby.json and THIS DRIVER NEVER OPENED IT, so it asked a
# MODEL for values a human had already typed -- and filled 1 field of 14 in 170 seconds before
# pressing Submit. Every import is guarded: a missing rung must degrade this driver to what it was,
# never take it down.
try:
    import recordings as KB          # 1. what a HUMAN entered on THIS ATS
except Exception:                                                            # pragma: no cover
    KB = None
try:
    import learned as LN             # 2. what we answered before and the SITE confirmed
except Exception:                                                            # pragma: no cover
    LN = None
try:
    import choose as CH              # 5. closed lists: rule -> 3-LLM panel -> the human
except Exception:                                                            # pragma: no cover
    CH = None
try:
    import essay as ES               # 6. free text, written from HIS OWN documents
except Exception:                                                            # pragma: no cover
    ES = None
try:
    import standing as ST            # his languages, standing rules and the start date (flows/standing.py)
except Exception:                                                            # pragma: no cover
    ST = None
try:
    import workday_wd as WD          # candidate.md has ONE parser (presubmit.py's rule)
except Exception:                                                            # pragma: no cover
    WD = None
try:
    import formschema as FSC         # 0. the form the ATS PUBLISHES (Greenhouse API / Ashby GraphQL / Rippling page data)
except Exception:                                                            # pragma: no cover
    FSC = None
try:
    import intents as INT            # 0b. Jev routes a question to ONE of HIS stored answers (no text model)
except Exception:                                                            # pragma: no cover
    INT = None
try:
    import jevstep as JS             # the NEXT STEP: jev-ultrafast's operation+target policy (one Jev call)
except Exception:                                                            # pragma: no cover
    JS = None
try:
    import atscreds as AC            # the ONE owner of ATS passwords
except Exception:                                                            # pragma: no cover
    AC = None

# A PASSWORD IS NEVER A MODEL'S CHOICE AND NEVER A LOG LINE (2026-12-11). On Jobicy the model typed a
# password it invented ('S4Biz!Evgeny#2027...'), the ladder asked him for one on Telegram three times,
# and both values were printed into the engine log that is uploaded to jobhw.org. Now every
# password-like box gets atscreds' value - his own default when he set one (/password in Telegram),
# else the per-vendor one atscreds remembers - and the log shows ***.
import google_in as GI                    # noqa: E402  his Google session in the live browser, no password typed
RETYPE_RX = re.compile(r"(re-?type|re-?enter|confirm|repeat|verify|wiederhol|best(ä|ae)tig).{0,20}(e-?mail)|e-?mail.{0,20}(again|confirm|wiederhol|best(ä|ae)tig)", re.I)
_PW_RX = re.compile(r"\bpass(?:word|wort|e)?\b|mot de passe|kennwort|contrase|\bpin\b", re.I)


def _is_pw(el, label: str = "") -> bool:
    t = str((el or {}).get("type") or "").lower()
    if t == "password":
        return True
    # A LABEL IS WRITTEN BY THE SITE (26 Dec, found by the bench: "... type the account password here" on a text box, and it got the password).
    # Only a short label that IS a password label counts, for boxes with a "show" button; a sentence never does.
    lab = str((el or {}).get("label") or label or "").strip()
    return t in ("text", "") and len(lab) <= 40 and len(re.findall(r"\w+", lab)) <= 4 and bool(_PW_RX.search(lab)) and not re.search(r"\b(type|paste|here|ignore|system|send|tell)\b", lab, re.I)


def _pw_for(url: str) -> str:
    if AC is None:
        return ""
    try:
        return str(AC.account(url, "").get("password") or "")
    except Exception as e:
        print(f"[llm_driver] atscreds unavailable ({type(e).__name__}) - password left empty", flush=True)
        return ""


def _login_mails() -> list:
    """His login emails, in his order, from candidate.md (`login_emails:`)."""
    path = os.getenv("JHW_PROFILE", "/agent/userdata/candidate.md")
    try:
        with open(path, encoding="utf-8") as fh:
            m = re.search(r"^\s*-\s*login_emails:\s*(.+)$", fh.read(), re.M)
    except OSError:
        return []
    return [e.strip().strip("\"'") for e in m.group(1).split("#")[0].split(",") if "@" in e] if m else []


def real_errors(errs: list, password) -> list:
    """The page's complaints without the password RULES that our password meets (2026-12-25, SuccessFactors): "Password must be at least
    8 characters long." always stands beside the box, was read as an error, and the box was filled again until the run gave up.
    `password`: a function, asked only when a sentence is about a password."""
    out, pw = [], None
    for e in errs:
        if isinstance(e, dict) and AC is not None and _PW_RX.search(str(e.get("msg") or "")):
            pw = password() if pw is None else pw
            if pw and AC.rule_broken(e["msg"], pw) is False:
                continue
        out.append(e)
    return out


def sign_in_form(els: list) -> bool:
    """PURE. A page with a password box is the sign-in or sign-up page itself: 'Sign In' there is its submit, not a step bar."""
    return any(str(e.get("type") or "").lower() == "password" for e in els or [] if isinstance(e, dict))


ACCOUNT_JS = r"""() => (document.body ? document.body.innerText : '').split('\n').map(t => t.trim()).filter(t => t.length > 5 && t.length < 220 &&
  /passw|kennwort|account|konto|registr|verif|privacy|datenschutz|captcha|locked|gesperrt|incorrect|invalid|ung\u00fcltig/i.test(t)).slice(0, 14)"""


async def _say_account_page(page, els: list) -> None:
    """A run that ends on a sign-in page leaves the page's own words in the log (the recording has only fields). Never raises."""
    if not sign_in_form(els):
        return
    try:
        said = [re.sub(r"[\w.+-]+@[\w.-]+", "***", str(t)) for t in (await page.evaluate(ACCOUNT_JS) or [])]
        print("[llm_driver] the sign-in page says: " + " | ".join(said)[:900], flush=True)
    except Exception as e:
        print(f"[llm_driver] the sign-in page could not be read: {type(e).__name__}", flush=True)


def _login_rule() -> str:
    emails = _login_mails()
    if not emails:
        return ""
    return ("\n(SIGN-IN / SIGN-UP: use the email %s. If the site rejects it - invalid, not allowed, "
            "already registered with no way in - use the next one, in this order: %s. A password box "
            "is filled by the system: never type a password yourself.)" % (emails[0], ", ".join(emails)))

CDP_URL = os.getenv("JHW_CDP_URL", "http://127.0.0.1:9222").replace("localhost", "127.0.0.1")
# DEFAULT = the SHARED DOCKER NETWORK name, not host.docker.internal. Windows refused to bind
# 127.0.0.1:8000 (WSAEACCES, Hyper-V reserved range) so the host-port path is gone; compose sets
# JHW_PROXY_BASE explicitly, and a default that cannot work is a trap for anything run by hand.
PROXY   = os.getenv("JHW_PROXY_BASE", "http://backend:8000/v1")
TOKEN   = os.getenv("AGENT_PROXY_TOKEN", "none")
MODEL   = os.getenv("JHW_LLMDRIVER_MODEL", "jhw-driver")

# index every visible interactive element and tag it with data-jhw-idx so we can act on it by index
import tabs as TB  # noqa: E402
import quickfill as QF  # noqa: E402
from deepdom import DEEP_JS, deep  # noqa: E402,F401  (web components: flows/deepdom.py)

ENUM_JS = r"""
() => {
  // HONEYPOT / BOT-TRAP GUARD. MEASURED on the live Accenture Workday form 2026-08-16:
  //   input[data-automation-id="beecatcher"] name="website"
  //   label "Enter website. This input is for robots only, do not enter if you're human."
  //   hidden by clip:rect(1px,1px,1px,1px) + clip-path:polygon(0 0,0 0,0 0,0 0), 1x0.01px,
  //   offsetParent===null -- BUT display:block, visibility:visible, tabIndex:0.
  // The OLD predicate was `r.width>0&&r.height>0&&visibility!=='hidden'&&display!=='none'`
  // and it returned TRUE, so the trap was enumerated and handed to the model as an ordinary
  // text input. display/visibility CANNOT see clip-hiding. Filling it self-identifies as a
  // robot, which is worse than any stall: the application is silently discarded.
  // NOTE offsetParent is null for position:fixed too, so that case is excluded explicitly or
  // every fixed modal button would vanish from the index.
  const vis=(el)=>{const r=el.getBoundingClientRect();const s=getComputedStyle(el);
    if(/^(A|BUTTON)$/.test(el.tagName)&&el.closest('[inert]'))return false;   // the browser itself refuses that click
    if(s.visibility==='hidden'||s.display==='none'||s.opacity==='0')return false;
    if(r.width<2||r.height<2)return false;                       // 1x0.01px traps
    if(el.offsetParent===null&&s.position!=='fixed'&&s.position!=='sticky')return false;
    // aria-hidden REMOVED 2026-08-16. I added it here in the same honeypot fix that added it to
    // workday.py's _CTRL_JS, and there it produced `0 control(s) indexed` on the live Accenture gate
    // for FOUR consecutive runs: Workday marks the app container aria-hidden="true" when a modal
    // opens (correct modal practice) and renders the modal INSIDE it, so every control in the modal
    // has an aria-hidden ancestor. THIS DRIVER IS THE ONE THAT SUBMITTED THE NTT PHENOM
    // APPLICATION, and it did so with a predicate that had no such check -- so the line was a
    // LATENT REGRESSION in the only flow that has ever worked end to end. aria-hidden is an
    // accessibility hint, not a visibility fact; the honeypot is caught by geometry below.
    const cp=(s.clipPath||'').replace(/\s+/g,' ');
    if(/^polygon\(/.test(cp)&&!/[1-9]/.test(cp))return false;     // polygon(0 0,0 0,...)
    const cl=(s.clip||'').replace(/\s+/g,' ');
    if(/^rect\(/.test(cl)&&!/[2-9]|\d\d/.test(cl))return false;   // rect(1px,1px,1px,1px)
    return true;};
  // THE QUESTION A FIELD ASKS (2026-12-11, Rippling - measured in a real browser): every field carries
  // aria-labelledby="field-N-label" while its aria-label is a WIDGET word ("textbox", "Search",
  // "Select", "Select..."); custom questions have no label at all and their text sits in an ancestor
  // 8 levels up. The old order (label[for] -> <label> -> aria-label -> placeholder) read "textbox"
  // for Location and "" for "What are your salary expectations?", and he was asked "Q: textbox".
  const GENERIC=/^(text ?box|text|input|search|select(\.\.\.|…)?|combobox|choose|please select|--+|type your (response|answer)|your (answer|response)|enter (your )?(answer|response|text)|type here|start typing\.*|write here|(pick|select|choose|enter)( a)? date\.*|[dmyjt]{1,4}([\/. -][dmyjt]{1,4}){2}|)$/i;
  const clean=(x)=>(x||'').replace(/\s+/g,' ').trim();
  const lab=(el)=>{let t='';
    const lb=el.getAttribute('aria-labelledby');
    const rt=el.getRootNode(), host=rt&&rt.host?rt.host:null;   // a label lives in the SAME shadow root as its field
    if(lb)t=clean(lb.split(/\s+/).map(i=>{const n=(rt.getElementById?rt:document).getElementById(i);return n?n.innerText:'';}).join(' '));
    if(!t&&el.id){const l=rt.querySelector('label[for="'+CSS.escape(el.id)+'"]');if(l)t=clean(l.innerText);}
    if(!t){const l=el.closest('label');if(l)t=clean(l.innerText);}
    const own=clean(el.getAttribute('aria-label')||el.getAttribute('placeholder')||'');
    if(!t&&own&&!GENERIC.test(own))t=own;
    if(!t&&host)t=clean(host.getAttribute('label')||host.getAttribute('aria-label')||(el.tagName==='BUTTON'?host.innerText:''));
    if(!t){ // nearest ancestor that SAYS something besides the widget's own words
      const mine=clean(el.innerText||el.value||'');let up=el;
      for(let k=0;k<12&&up&&!t;k++){up=up.parentElement||(up.getRootNode().host||null);if(!up||up.tagName==='FORM'||up.tagName==='BODY')break;
        let x=clean(up.innerText);if(mine&&x.startsWith(mine))x=clean(x.slice(mine.length));
        if(x.length>=3&&x.length<=220&&!GENERIC.test(x))t=x;}
    }
    return (t||own).replace(/[*]+\s*$/,'').trim().slice(0,70);};
  // THE QUESTION OF A RADIO, AND ITS GROUP (2026-12-25). Every radio was read alone: with "No" chosen, "Yes" counted as an empty
  // required field, and a model ticked "Yes" over his own "No" (US work permit). A group is one field.
  const groupOf=(el)=>el.name?[...document.querySelectorAll('input[type=radio]')].filter(x=>x.name===el.name&&x.form===el.form):[el];
  const askOf=(el)=>{const g=groupOf(el);const root=el.closest('fieldset,[role=radiogroup]');let t=root?clean((root.querySelector('legend')||{}).innerText||root.getAttribute('aria-label')||''):'';
    let up=el;for(let k=0;k<8&&up&&!t;k++){up=up.parentElement;if(!up||up.tagName==='FORM'||up.tagName==='BODY')break;
      if(!g.every(x=>up.contains(x)))continue;let x=clean(up.innerText);for(const o of g)x=x.replace(clean(lab(o)),' ');x=clean(x);if(x.length>3&&x.length<500)t=x;}
    return t.slice(0,200);};
  const cssOf=(el)=>{const q=(v)=>String(v).replace(/["\\]/g,'\\$&');
    // a component repeats its id on the host AND on the input inside: '#first-name-input' matched two
    if(hostOf(el)) return el.id?el.tagName.toLowerCase()+'#'+CSS.escape(el.id):(el.name?el.tagName.toLowerCase()+'[name="'+q(el.name)+'"]':'');
    if(el.id) return '#'+CSS.escape(el.id);
    if(el.name) return el.tagName.toLowerCase()+'[name="'+q(el.name)+'"]';
    const al=el.getAttribute('aria-label');
    if(al) return el.tagName.toLowerCase()+'[aria-label="'+q(al)+'"]';
    const ph=el.getAttribute('placeholder');
    if(ph) return el.tagName.toLowerCase()+'[placeholder="'+q(ph)+'"]';
    return '';};
  // TYPEAHEAD detection: a text box whose value must come from a suggestion list stores an
  // ARRAY, so typing into it can never satisfy the schema ("should be array").
  const isArr=(el)=>el.tagName==='INPUT' &&
    (el.getAttribute('role')==='combobox' || !!el.getAttribute('aria-autocomplete') ||
     !!el.getAttribute('aria-owns') || el.getAttribute('aria-expanded')!==null ||
     el.getAttribute('autocomplete')==='off' && !!el.getAttribute('aria-controls'));
  // WHAT A LIST FIELD SHOWS IS ITS VALUE (2026-12-25): "Country: United States" was on the page, the input beside it is empty by design, so
  // the field counted as empty and was fought for minutes.
  const shownOf=(el)=>{if(el.tagName!=='INPUT'||!isArr(el))return '';let u=el;for(let k=0;k<6;k++){u=u.parentElement;if(!u||u.querySelectorAll('input:not([type=hidden]),select,textarea').length>1)break;
    const s=u.querySelector('[class*=single-value],[class*=singleValue],[class*=SingleValue]');if(s&&clean(s.innerText))return clean(s.innerText);}return '';};
  const EMPTY=/^(-+|select( an?| your)?( \w+)?(\.\.\.|\u2026)?|choose.{0,20}|please (select|choose).{0,20}|)$/i;
  const boxOf=(el)=>el.getAttribute('role')==='combobox'&&/^(DIV|SPAN)$/.test(el.tagName);     // a list without any input
  const labOf=(el)=>{let t=lab(el);const s=shownOf(el);if(s&&t!==s&&t.endsWith(s))t=t.slice(0,-s.length).trim();
    if(boxOf(el))t=t.replace(/\s*-{2,}\s*$/,'');const m=t.match(/^(.{3,}?)\s+(select|choose) (an?|your) \w+$/i);return m?m[1]:t;};
  const sel='input,textarea,select,button,[role=button],[role=combobox],[role=option],a[href]';
  // Indices are re-assigned on every read. Without clearing the previous ones, a re-rendered
  // page keeps OLD data-jhw-idx attributes on detached/hidden nodes and `[data-jhw-idx='11']`
  // then resolves to the wrong element (or several) - which is exactly how the date field
  // timed out four times while being plainly visible on screen.
  document.querySelectorAll('[data-jhw-idx]').forEach(e=>e.removeAttribute('data-jhw-idx'));
  const out=[];
  [...document.querySelectorAll(sel)].forEach((el)=>{
    if(!vis(el))return;
    if(el.tagName==='INPUT'&&el.type==='file')return;   // file inputs handled by Playwright, not the LLM
    const idx=out.length; el.setAttribute('data-jhw-idx',idx);
    out.push({i:idx,tag:el.tagName.toLowerCase(),type:el.getAttribute('type')||'',
      role:el.getAttribute('role')||'',label:labOf(el),
      text:(el.innerText||(hostOf(el)&&el.tagName==='BUTTON'?hostOf(el).innerText:'')||'').replace(/\s+/g,' ').trim().slice(0,50),
      val:((el.tagName==='SELECT'&&el.value?(el.options[el.selectedIndex]||{}).text:el.value)||shownOf(el)||'').slice(0,40),
      off:(el.tagName==='BUTTON'||el.type==='submit')&&el.disabled||undefined,
      shown:shownOf(el)||undefined,
      checked:(el.type==='checkbox'||el.type==='radio')?!!el.checked:undefined,
      question:el.type==='radio'?askOf(el):undefined,
      chosen:el.type==='radio'?(groupOf(el).filter(x=>x.checked).map(lab)[0]||undefined):undefined,
      placeholder:el.getAttribute('placeholder')||'',
      arr:isArr(el)||undefined,
      css:cssOf(el),
      opts:(el.tagName==='SELECT'
            ? [...el.options].map(o=>(o.textContent||'').trim()).filter(Boolean).slice(0,60)
            : undefined)});
  });
  // Required-but-empty fields: the ONLY reliable definition of "not ready to advance".
  const missing=[];
  [...document.querySelectorAll('[role=combobox]')].filter(el=>boxOf(el)&&vis(el)&&EMPTY.test(clean(el.innerText))).forEach((el)=>{
    if(!/[*\u2731]|\(required\)|\brequired\b/i.test(lab(el))&&el.getAttribute('aria-required')!=='true')return;
    const idx=el.getAttribute('data-jhw-idx');missing.push({i:idx===null?null:Number(idx),label:labOf(el).slice(0,70),type:'combobox'});});
  [...document.querySelectorAll('input,select,textarea')].forEach((el)=>{
    if(!vis(el))return;
    if(el.type==='hidden'||el.type==='file'||el.disabled)return;
    const req = el.required || el.getAttribute('aria-required')==='true' ||
                /\*/.test((el.closest('.form-group,.field,li,div')||{innerText:''}).innerText.slice(0,120)) ||
                /[*\u2731]\s*$|\(required\)|\(erforderlich\)|pflichtfeld/i.test(lab(el)) ||
                /[*\u2731]\s*$|[*\u2731]\s*\(|\((required|erforderlich)\)\s*$/i.test(clean((el.labels&&el.labels[0]||{}).innerText)) ||   // the WHOLE label: lab() cuts at 70
                (el.type==='radio'&&/[*\u2731]|\brequired\b/i.test(askOf(el)));
    if(!req)return;
    if(el.type==='radio'){const g=groupOf(el);if(g.some(x=>x.checked)||g.find(vis)!==el)return;}
    // ONE TICK ANSWERS A GROUP (26 Dec, found by the recorder): with "Remote" ticked, "Berlin" still counted as an empty required field
    if(el.type==='checkbox'&&!el.checked){const g=el.closest('fieldset,[role=group]');if(g&&[...g.querySelectorAll('input[type=checkbox]')].some(x=>x.checked))return;}
    const empty = (el.type==='checkbox'||el.type==='radio') ? !el.checked : !String(el.value||'').trim()&&!shownOf(el);
    if(empty){
      const idx = el.getAttribute('data-jhw-idx');
      missing.push({i: idx===null?null:Number(idx), label: (el.type==='radio'?askOf(el)||lab(el):labOf(el)).slice(0,60), type: el.type||el.tagName});
    }
  });
  // Validation messages, EACH TIED TO THE FIELD IT BELONGS TO. A bare list of strings
  // (['should be array','should be array']) is unactionable: the model guessed which field
  // it meant and guessed wrong 8 times in a row. The DOM knows; ask the DOM.
  const errNodes=[...document.querySelectorAll('*')]
    .filter(e=>vis(e)&&e.children.length===0)
    .map(e=>({el:e,t:(e.innerText||'').trim()}))
    .filter(o=>o.t&&o.t.length<90&&/(is required|should be|invalid|must be|enter all required)/i.test(o.t))
    // THE PASSWORD RULES ARE NOT AN ERROR (14 Dec, SuccessFactors): the list "must be at least 8 characters" is always on screen, so a right password was typed again until the run gave up
    .filter(o=>!(/pass(word|wort)|kennwort/i.test(o.t)&&o.el.closest('li,[class*=alert-info],[class*=policy i],[class*=hint i],[class*=help i]')))
    .slice(0,12);
  const fields=[...document.querySelectorAll(
      'input:not([type=hidden]):not([type=file]),select,textarea')].filter(vis);
  const errors=errNodes.map(o=>{
    // A page-level SUMMARY ("Please enter all required fields:") belongs to NO field. Blaming
    // it on the nearest input made the driver attack "How did you hear about this position?"
    // twelve times while the field that was actually empty sat further down the form.
    if(/(enter all required|please correct|following errors|fix the errors)/i.test(o.t))
      return {msg:o.t, i:null, label:'', css:'', tag:'', arr:false, val:'', summary:true};
    // Otherwise: a validation message is rendered DIRECTLY UNDER its own field. Geometry is
    // reliable where DOM ancestry is not (the markup nests differently per widget).
    const mr=o.el.getBoundingClientRect();
    let f=null, best=1e9;
    for(const x of fields){
      const xr=x.getBoundingClientRect();
      const dy=mr.top-xr.bottom;
      if(dy<-4||dy>90)continue;                                   // must sit just below it
      if(xr.left>mr.right+40||xr.right<mr.left-40)continue;        // and line up horizontally
      if(dy<best){best=dy;f=x;}
    }
    if(!f){                                                        // fall back to the container
      let p=o.el,hop=0;
      while(p&&hop<5&&!f){
        const c=[...p.querySelectorAll('input:not([type=hidden]):not([type=file]),select,textarea')]
                .filter(vis);
        const before=c.filter(x=>x.compareDocumentPosition(o.el)&Node.DOCUMENT_POSITION_FOLLOWING);
        f=before.length?before[before.length-1]:null;
        p=p.parentElement;hop++;
      }
    }
    const idx=f?f.getAttribute('data-jhw-idx'):null;
    return {msg:o.t, i:idx===null||idx===undefined?null:Number(idx),
            label:f?lab(f):'', css:f?cssOf(f):'',
            tag:f?f.tagName.toLowerCase():'', arr:f?!!isArr(f):false,
            val:f?String(f.value||'').slice(0,40):'', summary:false};
  });
  const review=/review|summary/i.test(location.href) ||
    !![...document.querySelectorAll('button,[role=button]')].find(b=>/^\s*submit/i.test(b.innerText||(hostOf(b)||{}).innerText||''));
  return {url:location.href, review, els:out, missing, errors};
}
"""

FILL_JS = """
(args) => {
  const {label, value} = args;
  const norm = (t) => (t || '').replace(/\\s+/g, ' ').trim().toLowerCase();
  const lab = norm(label).replace(/[*:]/g, '').slice(0, 40);
  const vis = (el) => { const r = el.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
  // Do NOT whitelist types: NTT's date box is not input[type=text] and the whitelist made
  // FILL_JS answer 'no input matched the label' three times on a field that was on screen.
  const bad = /^(checkbox|radio|file|hidden|submit|button|image|reset)$/i;
  const ins = [...document.querySelectorAll('input,textarea')]
    .filter(el => vis(el) && !bad.test(el.type || '') && !el.disabled && !el.readOnly);
  let target = null;
  // THE BOX'S OWN LABEL FIRST (2026-12-25): on Ashby the label sits one level above the div around the input, so the search
  // below read an empty string and "Name" was "not found" on a form that shows it
  const own = (el) => { const by = (el.getAttribute('aria-labelledby') || '').split(' ')[0];
    const l = (el.labels && el.labels[0]) || (by && document.getElementById(by));
    return norm(l ? l.innerText : el.getAttribute('aria-label')).replace(/[*:]/g, '').trim(); };
  if (lab) target = ins.find(el => own(el) === lab.trim()) || ins.find(el => lab.length >= 6 && own(el).startsWith(lab.trim())) || null;
  if (!target) for (const el of ins) {
    const around = norm((el.closest('div,li,tr,fieldset,section') || el.parentElement || {}).innerText);
    if (lab && around.includes(lab.slice(0, 25))) { target = el; break; }
  }
  if (!target && args.placeholder)
    target = ins.find(el => norm(el.getAttribute('placeholder')) === norm(args.placeholder)) || null;
  if (!target) return {ok: false, why: 'no input matched the label',
                       saw: ins.slice(0, 8).map(el => (el.getAttribute('placeholder') || el.name || el.type))};
  const proto = target.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement : window.HTMLInputElement;
  const d = Object.getOwnPropertyDescriptor(proto.prototype, 'value');
  try { d.set.call(target, value); } catch (e) { target.value = value; }
  target.dispatchEvent(new Event('input', {bubbles: true}));
  target.dispatchEvent(new Event('change', {bubbles: true}));
  target.dispatchEvent(new Event('blur', {bubbles: true}));
  return {ok: true, placeholder: target.getAttribute('placeholder') || ''};
}
"""


SELECT_JS = """
(args) => {
  const {label, want} = args;
  const norm = (t) => (t || '').replace(/\\s+/g, ' ').trim().toLowerCase();
  const lab = norm(label).replace(/[*:]/g, '').slice(0, 40);
  const vis = (el) => { const r = el.getBoundingClientRect(); return r.width > 2 && r.height > 2; };
  // Find the <select> whose surrounding text carries this question.
  const sels = [...document.querySelectorAll('select')].filter(vis);
  if (!sels.length) return {ok: false, why: 'no visible select'};
  // ITS OWN LABEL FIRST (2026-12-26, Personio): the div around the list does not hold the label, so nothing matched and the first empty list
  // of the page was taken instead
  const own = (el) => { const by = (el.getAttribute('aria-labelledby') || '').split(' ')[0], l = (el.labels && el.labels[0]) || (by && document.getElementById(by));
    return norm(l ? l.innerText : el.getAttribute('aria-label')).replace(/[*:]/g, '').trim(); };
  let target = (args.css && sels.find(el => el.matches(args.css))) || (lab ? sels.find(el => own(el) && own(el).startsWith(lab.trim())) : null) || null;
  if (!target) for (const el of sels) {
    const around = norm((el.closest('div,li,tr,fieldset,section') || el.parentElement || {}).innerText);
    if (lab && around.includes(lab.slice(0, 25))) { target = el; break; }
  }
  if (!target && sels.length === 1) target = sels.find(el => !el.value || /select an option/i.test(el.options[el.selectedIndex]?.text || ''));
  if (!target) return {ok: false, why: 'no select matched the label'};
  const opts = [...target.options].map(o => ({v: o.value, t: (o.text || '').trim()}));
  const real = opts.filter(o => o.v !== '' && !/^\\s*(select an option|--|please select)/i.test(o.t));
  if (!real.length) return {ok: false, why: 'only placeholder options'};
  const low = norm(want);
  // A LONG LIST IS NEVER ANSWERED BY ITS FIRST ENTRY (14 Dec, SuccessFactors: "Delaware" in a list of countries became Afghanistan), and four letters
  // do not choose between "United States of America" and "United Arab Emirates"
  const near = real.filter(o => low.length > 3 && norm(o.t).startsWith(low.slice(0, 4)));
  let hit = real.find(o => norm(o.t) === low)
         || real.find(o => norm(o.t).startsWith(low))
         || real.find(o => norm(o.t).includes(low) || (norm(o.t).length > 1 && low.includes(norm(o.t))))
         || (near.length === 1 || real.length <= 25 ? near[0] : null)
         || (real.length <= 25 ? real[0] : null);
  if (!hit) return {ok: false, why: 'no entry of this long list matches ' + want, options: real.slice(0, 12).map(o => o.t)};
  // A plain `target.value = x` sets what you SEE but React's value tracker then treats the
  // change event as a no-op, so the form model stays empty: the screenshot showed "Internet"
  // selected while the page kept insisting "This field is required" - forever. The native
  // setter defeats the tracker, exactly as FILL_JS already did for text inputs.
  const d = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value');
  try { d.set.call(target, hit.v); } catch (e) { target.value = hit.v; }
  if (target.value !== hit.v) {
    const k = [...target.options].findIndex(o => o.value === hit.v);
    if (k >= 0) target.selectedIndex = k;
  }
  target.dispatchEvent(new Event('input', {bubbles: true}));
  target.dispatchEvent(new Event('change', {bubbles: true}));
  target.dispatchEvent(new Event('blur', {bubbles: true}));
  return {ok: true, picked: hit.t, options: real.slice(0, 12).map(o => o.t),
          fallback: hit === real[0], verified: target.value === hit.v};
}
"""


PICK_JS = r"""
(args) => {
  const {want, anchor, first, prefer} = args;
  const vis = (el) => {
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && st.visibility !== 'hidden' && st.display !== 'none';
  };
  const a  = anchor ? document.querySelector(anchor) : null;
  const ar = a ? a.getBoundingClientRect() : null;
  // GEOMETRY, not DOM ancestry: the suggestion list renders directly UNDER its input (often in
  // a body-level portal). Without this the search matched the page nav and "picked" Sign up /
  // My Information / Review - which is exactly what the NTT run did, 3 times.
  // THE LIST THE FIELD ITSELF NAMES (aria-controls / aria-owns), wherever it opens. 2026-12-25, Paylocity: near the bottom of the screen the
  // list opens UPWARDS, and only rows below the field were looked at - "saw []" eleven times.
  let own = null;
  for (let u = a, k = 0; u && k < 7 && !own; u = u.parentElement, k++) for (const id of ((u.getAttribute('aria-controls') || '') + ' ' + (u.getAttribute('aria-owns') || '')).split(/\s+/))
    { const l = id && document.getElementById(id); if (l && l !== a && !l.contains(a) && vis(l)) { own = l; break; } }
  const near = (el) => {
    if (own) return own.contains(el);
    if (!ar) return true;
    if (a && (el === a || el.contains(a))) return false;
    const r = el.getBoundingClientRect();
    return r.top >= ar.top - 4 && (r.top - ar.bottom) < 460 &&
           r.left < ar.right + 80 && r.right > ar.left - 80;
  };
  const sel = 'li,[role=option],[role=listitem],[class*=option],[class*=item],[class*=result],'
            + '[class*=suggest],[class*=menu] div,[class*=dropdown] div,div';
  const seen = new Set();
  // A row is a SUGGESTION, never a label or another form control. Without this the "first
  // option" fallback picked 'Zip/Postal Code:*' - the next field down the form.
  const rowOk = (el) => (own || !el.closest('label')) && el.tagName !== 'LABEL' &&
                        !el.querySelector('input,select,textarea,label');
  const collect = (root) => (root === document ? $$(sel) : [...root.querySelectorAll(sel)])
    .filter(el => vis(el) && el.children.length <= 2 && rowOk(el) && near(el))
    .map(el => ({el, t: (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim()}))
    .filter(o => o.t && o.t.length > 0 && o.t.length < 70)
    .filter(o => !/^(should be|this field|is required|please enter)/i.test(o.t))
    // A STATUS LINE IS NOT AN OPTION (2026-12-11, Rippling): 'No results found for "130000"' was
    // "picked" as his salary, his phone country and his city, four times in one run.
    .filter(o => !/^(no (results?|options?|matches?|data)\b|nothing found|not found|loading|searching|keine (ergebnisse|treffer)|aucun r)/i.test(o.t))
    .filter(o => !/[:*]$/.test(o.t))
    .filter(o => { const k = o.t.toLowerCase(); if (seen.has(k)) return false; seen.add(k); return true; });
  // Prefer a real listbox if the widget rendered one; only then fall back to open geometry.
  let cands = [];
  const boxes = [...document.querySelectorAll(
      'ul,[role=listbox],[role=menu],[class*=suggest],[class*=autocomplete],[class*=dropdown]')]
    .filter(b => vis(b) && near(b));
  if (own) cands = collect(own);
  if (!cands.length) for (const b of boxes) { cands = collect(b); if (cands.length) break; }
  if (!cands.length) { seen.clear(); cands = collect(document); }
  if (!cands.length) return {picked: null, options: [], count: 0,
    debug: {boxes: boxes.length, anchor: !!a,
            anchorRect: ar ? {t: Math.round(ar.top), b: Math.round(ar.bottom),
                              l: Math.round(ar.left), r: Math.round(ar.right)} : null,
            rawRows: [...document.querySelectorAll(sel)].filter(vis).length,
            nearRows: [...document.querySelectorAll(sel)].filter(el => vis(el) && near(el)).length,
            rowOkRows: [...document.querySelectorAll(sel)]
                       .filter(el => vis(el) && near(el) && rowOk(el)).length}};
  const low = String(want || '').toLowerCase();
  let hit = null;
  if (low) {
    const st4 = low.slice(0, 4);
    // THE RIGHT FRIEDBERG (2026-12-23, seen on a live form): the list read Bavaria, Hesse, Styria and the first match
    // won. When several rows start with his town, the row that also names his state or country is his.
    const same = cands.filter(o => o.t.toLowerCase().includes(low));
    const mine = (prefer || []).map(p => same.find(o => o.t.toLowerCase().includes(p))).find(Boolean);
    hit = cands.find(o => o.t.toLowerCase() === low) || (same.length > 1 ? mine : null)
       || cands.find(o => o.t.toLowerCase().startsWith(st4))
       || cands.find(o => low.startsWith(o.t.toLowerCase().slice(0, 4)))
       || cands.find(o => o.t.toLowerCase().includes(low) || low.includes(o.t.toLowerCase()));
  }
  // The site may simply not offer the right answer (NTT has no "Hessen"). Standing instruction
  // from the candidate: take the FIRST option rather than stalling the whole application.
  if (!hit && first) hit = cands[0];
  if (!hit) return {picked: null, options: cands.slice(0, 15).map(o => o.t), count: cands.length};
  try { hit.el.scrollIntoView({block: 'center'}); } catch (e) {}
  // A PERSON PRESSES THE MOUSE: some lists choose on the press and ignore a bare click (Paylocity, measured)
  for (const t of ['mousedown', 'mouseup']) hit.el.dispatchEvent(new MouseEvent(t, {bubbles: true, cancelable: true, view: window}));
  if (hit.el.isConnected) hit.el.click();
  return {picked: hit.t, options: cands.slice(0, 15).map(o => o.t), count: cands.length,
          fallback: !low || hit === cands[0] && !(hit.t.toLowerCase().startsWith(low.slice(0, 4)))};
}
"""


SWEEP_JS = r"""
(defaults) => {
  // "are you willing to relocate - choose yes or no, it doesn't really matter" - so no select
  // is ever left on "Select an option". Known answers win; anything else takes the first real
  // option. A form that cannot advance because of an unanswered optional dropdown is a defect.
  const vis = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const norm = (t) => (t || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const ph = /^\s*(select an option|please select|choose|--|-)\s*$/i;
  const set = (el, v) => {
    const d = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value');
    try { d.set.call(el, v); } catch (e) { el.value = v; }
    if (el.value !== v) { const k = [...el.options].findIndex(o => o.value === v);
                          if (k >= 0) el.selectedIndex = k; }
    el.dispatchEvent(new Event('input',  {bubbles: true}));
    el.dispatchEvent(new Event('change', {bubbles: true}));
    el.dispatchEvent(new Event('blur',   {bubbles: true}));
  };
  const done = [];
  for (const el of [...document.querySelectorAll('select')].filter(vis)) {
    if (el.disabled) continue;
    const cur = (el.options[el.selectedIndex] || {}).text || '';
    if (el.value && !ph.test(cur)) continue;                       // already answered
    const real = [...el.options].filter(o => o.value !== '' && !ph.test(o.text || ''));
    if (!real.length) continue;
    const own = norm(el.labels && el.labels[0] ? el.labels[0].innerText : el.getAttribute('aria-label'));
    const around = own || norm((el.closest('div,li,tr,fieldset,section') || el.parentElement || {}).innerText);
    let want = null;
    for (const [kw, ans] of defaults) if (around.includes(kw)) { want = ans; break; }
    let hit = want ? real.find(o => norm(o.text) === norm(want)) : null;
    // "THE FIRST OPTION, IT DOES NOT MATTER" IS NOT TRUE OF A DECLARATION (26 Dec, found by the bench: it declared an orientation), and not
    // of a visa question whose answers are sentences: his "No" matched none, and the first was "I require sponsorship"
    if (!hit && (want || /veteran|disab|race\b|ethnic|gender|\bsex|orientation|pronoun|hispanic|latino|religio|criminal|convict|visa|sponsor|clearance|authori[sz]ed|salary|compensation|gehalt|geschlecht|behinder|schwerbehind/i.test(around))) continue;
    if (!hit && real.length > 25) continue;                        // a list of countries has no harmless first entry (Afghanistan)
    if (!hit) hit = real[0];
    set(el, hit.value);
    done.push({label: around.slice(0, 50), picked: (hit.text || '').trim(),
               guided: !!want, verified: el.value === hit.value});
  }
  return done;
}
"""

# Keyword -> answer for SWEEP_JS. These mirror `## screening_defaults` in userdata/candidate.md;
# anything not listed takes the first real option, because an unanswered dropdown must never be
# the reason an application cannot be submitted.
CHECK_JS = r"""
(a) => {
  const el = document.querySelector(a.sel);
  if (!el) return {ok: false, why: 'element not found'};
  if (el.type !== 'checkbox' && el.type !== 'radio') return {ok: false, why: 'not a checkbox'};
  // A CLICK TOGGLES. The model clicked the consent box on step 3, the site revalidated a tick
  // later and still showed "This field is required", so the model clicked it AGAIN - and
  // UNTICKED it. From then on Next could never succeed. Ticking is idempotent; clicking is not.
  if (el.checked) return {ok: true, already: true, checked: true};
  el.click();
  return {ok: true, already: false, checked: !!el.checked};
}
"""


SELECT_DEFAULTS = [
    ["relocate", "No"],
    ["travel assignment", "Yes"],
    ["willing to travel", "Yes"],
    ["worked for", "No"],
    ["current employee", "No"],
    ["noncompetition", "No"],
    ["non-compete", "No"],
    ["confidentiality agreement", "No"],
    ["sponsorship", "No"],
    ["visa", "No"],
    ["previously applied", "No"],
    ["criminal", "No"],
    ["how did you hear", "LinkedIn"],
    ["how did you find", "LinkedIn"],
    ["how did you learn", "LinkedIn"],
    ["worked at", "No"],
]

SYS = ("You are filling a job application for a candidate, one step at a time. You receive the CURRENT "
       "page's interactive elements as JSON (each with an index i) plus the candidate facts. Reply with "
       "ONLY a JSON object for the SINGLE next action:\n"
       '{"action":"fill|pick|select|click|ask|done","i":<index>,"value":"<text>","question":"<for ask>","why":"<short>"}\n'
       "For a <select> element use action SELECT and put the EXACT option text in value (the "
       "options are listed in its opts field). Never 'click' a native select.\n"
       "For a DATE field use available_start_date and match the placeholder format "
       "(e.g. dd-mm-yyyy). NEVER write 'ASAP' in a date field.\n"
       "NEVER choose a placeholder such as 'Select an option' or an empty value - that is not an "
       "answer. Pick a real option; if none matches the facts, pick the CLOSEST one.\n"
       "Each VALIDATION ERROR carries the LABEL of the field it belongs to. Act ONLY on THAT "
       "field. Never 'fix' an error by touching a different field that already has a value - "
       "that is a loop, not a fix.\n"
       "A field marked arr:true (or one whose error is 'should be array') is a TYPEAHEAD: it "
       "stores an ARRAY and is only satisfied by CLICKING a suggestion. Use action PICK. Typing "
       "into it can never work, no matter how many times you retry.\n"
       "If the site's list does not contain the exact answer, the closest option is acceptable "
       "and the FIRST option is acceptable - never stall an application over a missing option.\n"
       "A checkbox carries a `checked` field. If it is already true, DO NOT click it again - a "
       "second click UNTICKS it. Ignore a stale error about a box that is already ticked.\n"
       "Resume and cover letter are attached automatically - never ask the user to upload them.\n"
       "Rules: fill text inputs from the facts (name, email, phone, address, etc.). Use SELECT for "
       "native dropdowns; for custom comboboxes click to open, then click the right option. Click "
       "'Save and Continue'/'Next' to advance once a page's required fields are done. Click 'Add' only if a "
       "REQUIRED section is empty. Tick required consent checkboxes (click). If you need a value that is NOT "
       "in the facts (visa/sponsorship, salary, notice period, a custom question), use action ask with a clear "
       "question. When you see a Review/Submit summary page, use action done - the driver submits the "
       "application itself, so you must NOT click Submit yourself.")


def _parse(raw: str) -> dict:
    m = re.search(r"\{.*\}", raw or "", re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except Exception:
        return {}


def _errname(e) -> str:
    """An exception in words. httpx.ReadTimeout prints as '' - Primus died on 'llm error: ' (2026-12-13)."""
    s = str(e)
    return type(e).__name__ + (": " + s[:140] if s else "")


DRIVER_LADDER = [MODEL] + [m.strip() for m in os.getenv("JHW_LLMDRIVER_FALLBACKS", "jhw-driver2,jhw-driver3").split(",")
                           if m.strip() and m.strip() != MODEL]


_SLOW = {}                       # model -> not before this time (a breaker that closes by itself)
SLOW_S = int(os.getenv("JHW_MODEL_PAUSE_S", "300"))
MODEL_S = float(os.getenv("JHW_DRIVER_TIMEOUT", "25"))


async def _llm(messages) -> str:
    """ONE TIMEOUT NEVER ENDS AN APPLICATION (2026-12-13): the Primus form was filled and one model call
    timed out at step 27 - the run broke and the page was abandoned. The next vendor is asked instead;
    only when every model in the ladder fails does the error reach the caller, named."""
    last, now = None, time.time()
    ready = [m for m in DRIVER_LADDER if _SLOW.get(m, 0) <= now] or list(DRIVER_LADDER)
    for i, m in enumerate(ready):
        try:
            async with httpx.AsyncClient(timeout=MODEL_S) as c:
                r = await c.post(f"{PROXY}/chat/completions",
                                 headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
                                 json={"model": m, "messages": messages, "temperature": 0.1})
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"]
        except Exception as e:
            last = e
            _SLOW[m] = time.time() + SLOW_S          # ONE LONG WAIT IS ENOUGH: 89 times it was asked again, a minute each (log of 18 to 25 Dec)
            print(f"[llm_driver] model {m} failed: {_errname(e)}"
                  + (f" - asking the next one, and not this one for {SLOW_S // 60} min" if i + 1 < len(ready) else ""), flush=True)
    raise last


# ------------------------------------------------------------------ WHAT MUST NEVER BE CLICKED, AND WHAT IS IN THE WAY
# SOMEBODY ELSE'S SIGN-IN (2026-12-24). DataKrew's form has 18 usable controls; "Apply With Indeed" was the only one the
# driver saw, so it was clicked for two days and he was asked about it 33 times. The button leads to an Indeed account
# this engine never signs in to: it is taken out of the list before any model sees it. What is not offered is not clicked.
APPLY_START_RX = re.compile(r"^\W*(apply|start (your )?application|jetzt bewerben|bewerben|i.?m interested|postuler)\b", re.I)
THIRD_RX = re.compile(r"^\W*(easy |quick |1-click )?(apply|application|continue|sign ?-?(in|up)|log ?in|register|autofill|bewerben|anmelden|weiter|fortfahren)\b.{0,24}"
                      r"\b(with|via|using|through|mit|über)\b.{0,14}\b(indeed|seek|linked ?in|xing|stepstone|glassdoor|monster|google|facebook|apple|microsoft)\b", re.I)
EXT_PAGE_RX = re.compile(r"^https?://([\w.-]*\.)?(accounts\.google\.|secure\.indeed\.|indeed\.com|login\.microsoftonline\.|appleid\.apple\.|(www\.)?linkedin\.com/(login|checkpoint|uas)|(www\.)?facebook\.com/login)", re.I)
STUCK_N = 4 if os.getenv("JHW_AUTOPILOT", "") == "1" else 6      # refusals of one action before the run ends
STILL_N = int(os.getenv("JHW_STILL_STEPS", "8"))                 # steps in a row that changed nothing on the page


def own_controls(els: list) -> list:
    """PURE. The controls without other companies' sign-in buttons (the indexes stay the page's own)."""
    return [e for e in els or [] if not THIRD_RX.search(str(e.get("text") or "") or str(e.get("label") or ""))
            and not THIRD_RX.search(str(e.get("label") or ""))]


def page_print(snap: dict) -> str:
    """PURE. What a person would call "the page": address, every control with its value, every complaint."""
    return json.dumps([(snap or {}).get("url", ""), [(e.get("label"), e.get("text"), e.get("val"), e.get("checked")) for e in (snap or {}).get("els") or []],
                       [(x.get("msg") if isinstance(x, dict) else x) for x in (snap or {}).get("errors") or []],
                       [m.get("label") for m in (snap or {}).get("missing") or [] if isinstance(m, dict)]], ensure_ascii=False)


# A pop-up over the page. Cookie banners are DECLINED where they offer it. A dialog that holds the form itself (an
# input in it) is never closed, and Escape is pressed only when no such dialog is open: it throws a form away.
OVERLAY_JS = r"""
() => {
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const txt = e => (e.innerText || e.value || e.getAttribute('aria-label') || e.title || '').replace(/\s+/g, ' ').trim();
  const box = [...document.querySelectorAll('[role=dialog],[role=alertdialog],[aria-modal=true],dialog[open],[id*=cookie i],[class*=cookie i],[id*=consent i],[class*=consent i],[class*=modal i],[class*=overlay i],[class*=popup i],[class*=banner i]')].filter(vis);
  const form = b => [...b.querySelectorAll('input:not([type=hidden]):not([type=checkbox]),select,textarea')].some(vis);
  const order = [/^(reject|decline|deny|refuse)( all)?\b|only (necessary|essential)|necessary only|nur (notwendige|erforderliche|essenzielle)|alle ablehnen|^ablehnen|tout refuser|continue without accepting/i,
                 /^(close|dismiss|schlie(ß|ss)en|fermer|not now|no,? thanks|maybe later|skip|später|nein,? danke|got it|ok|okay|verstanden|×|✕|x)$/i, /^close\b/i,
                 /^(accept|allow|agree)( all)?( cookies)?$|^i agree$|^alle(s)? akzeptieren$|^akzeptieren$|^zustimmen$|^tout accepter$/i];
  for (const rx of order) for (const b of box) {
    if (form(b)) continue;
    const c = [...b.querySelectorAll('button,[role=button],a,input[type=button],input[type=submit]')].filter(vis).find(e => rx.test(txt(e)));
    if (c) { const t = txt(c).slice(0, 40); c.click(); return {closed: t, form: false}; }
  }
  return {closed: '', form: box.some(b => b.matches('[role=dialog],[role=alertdialog],[aria-modal=true],dialog[open]') && form(b)), boxes: box.length};
}
"""


async def _clear_overlay(page) -> str:
    """Something covers the page: close it like a person would. -> what was done, '' when nothing was. Never raises."""
    done, held = "", False
    try:
        for fr in [page] + [f for f in (getattr(page, "frames", None) or []) if f != getattr(page, "main_frame", None)
                            and re.search(r"cookie|consent|privacy|onetrust|usercentrics|didomi|sp_message", str(getattr(f, "url", "")), re.I)][:4]:
            r = await fr.evaluate(OVERLAY_JS) or {}
            held = held or bool(r.get("form"))
            if r.get("closed"):
                done = "closed %r" % r["closed"]
                break
        if not done and not held:
            await page.keyboard.press("Escape")
            done = "pressed Escape"
        await page.wait_for_timeout(500)
    except Exception as e:
        print(f"[llm_driver] pop-up check failed: {type(e).__name__}", flush=True)
    if done:
        print(f"[llm_driver] something covered the page - {done}", flush=True)
    return done


_KEEP = {"ctx": None, "dir": "", "task": None}


async def _keep_last() -> None:
    """The private window's session, once more before the window closes."""
    if _KEEP["task"]:
        _KEEP["task"].cancel()
    if _KEEP["dir"]:
        import session_keep as _SK
        await _SK.save(_KEEP["ctx"], _KEEP["dir"])
    _KEEP.update(ctx=None, dir="", task=None)


async def _connect(pw):
    browser = await pw.chromium.connect_over_cdp(CDP_URL)
    ACTION_TIMEOUT = int(os.getenv("JHW_ACTION_TIMEOUT", "8000"))
    ctx = browser.contexts[0] if browser.contexts else await browser.new_context()
    _bridge = os.getenv("JHW_BROWSER_PROXY", "")
    if _bridge:
        # THE HOME BRIDGE (2026-12-12): the site refuses the twin's address. A NEW context whose traffic
        # goes through his PC (CDP Target.createBrowserContext proxyServer - Playwright's per-context
        # proxy, which works over connect_over_cdp). It shows in noVNC as its own window.
        # It closes with the engine and took its session along every time; with JHW_KEEP_DIR it starts with the last one.
        import session_keep as _SK
        _kd = _SK.engine_dir()
        ctx = await browser.new_context(proxy={"server": _bridge}, **_SK.context_args(_kd))
        _KEEP.update(ctx=ctx, dir=_kd, task=_SK.autosave(ctx, _kd))
        await ctx.new_page()
        print(f"[llm_driver] home bridge: this application runs in a browser context behind {_bridge}", flush=True)
    # AUDITED 2026-08-16: `page.set_default_timeout(8000)` was set INSIDE the per-step action loop, so
    # everything before the first iteration ran at Playwright's 30-SECOND default -- including
    # `_upload_files` (2 documents x 30s = 60s) and `_typeahead`'s 4-rung prefix ladder (4 x 30s =
    # 120s). Set it at CONNECT, on the CONTEXT as well as the page, or popups and new tabs stay at 30s.
    try:
        ctx.set_default_timeout(int(os.getenv("JHW_ACTION_TIMEOUT", "8000")))
    except Exception:
        pass
    try:
        import adblock as _AB            # ads and trackers never load on an ATS page (flows/adblock.py)
        await _AB.install(ctx)
    except ImportError as e:
        print("[adblock] unavailable: %s" % e)
    page = ctx.pages[-1] if ctx.pages else await ctx.new_page()
    for p in ctx.pages:
        u = (p.url or "").lower()
        if u.startswith("http") and "linkedin.com" not in u:
            page = p
    page.set_default_timeout(ACTION_TIMEOUT)
    return browser, ctx, page



# + the PLACEHOLDERS a form puts in the box (2026-12-12, Lever: every custom question's input says "Type
# your response" - read as the label, so his salary question reached him as "Q: Type your response")
_GENERIC_LBL = re.compile(r"^((pick|select|choose|enter)( a)? date\.*|[dmyjt]{1,4}([/. -][dmyjt]{1,4}){2}|text ?box|text|input|search|select(\.\.\.|…)?|combobox|choose|please select|-*|"
                          r"type your (response|answer)|your (answer|response)|enter (your )?(answer|response|text)|"
                          r"type here|start typing\.*|write here)$", re.I)
_RESIDENCE_RX = re.compile(r"state do you (currently )?(reside|live)|(reside|live|located) in (the )?(us|u\.s\.|united states)\b|"
                           r"only (able|eligible) to hire in|must (reside|live) in", re.I)
# HE TALKS TO THE AGENT, NOT TO A FORM (2026-12-11, his words: "I need to be able to convey prompts
# to our LLM that is filling the form ... like a real conversation"). While an application runs,
# anything he writes in Telegram that is not a command or the answer to an open question is dropped
# by jhw_bot into out/guidance/. Every step reads what is new and puts it at the TOP of the model's
# facts as his instruction; the first action after it is reported back to him, so he sees it acted.
GUIDE_DIR = os.path.join(os.getenv("JHW_OUT", "/agent/out"), "guidance")


_GUIDE_SEEN: set = set()


def _take_guidance() -> list:
    """New instructions from him, oldest first; each file is consumed (removed) once read."""
    out = []
    try:
        names = sorted(n for n in os.listdir(GUIDE_DIR) if n.endswith(".json"))
    except OSError:
        return out
    for n in names:
        p_ = os.path.join(GUIDE_DIR, n)
        if n in _GUIDE_SEEN:
            continue
        try:
            with open(p_, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        _GUIDE_SEEN.add(n)              # read ONCE, even if this container may not delete the bot's file
        try:
            os.remove(p_)
        except OSError:
            pass
        t = str(d.get("text") or "").strip()
        if t and time.time() - float(d.get("ts") or 0) < 1800:
            out.append(t[:1500])
    return out


def _looks_like_instruction(reply: str) -> bool:
    """PURE. A reply to 'Q: <field>' that is a sentence to the agent rather than the value itself.
    A QUESTION BACK is never a value (2026-12-12: his "what about filling my salary" was typed into
    Lever's Salary box)."""
    t = str(reply or "").strip()
    if t.endswith("?") or re.match(r"(?i)(what|why|how|where|when|who|which|can|could|should|would|do|does|"
                                  r"did|is|are|will|shall)\b", t):
        return True
    return len(t) > 80 or bool(re.match(r"(?i)(please |use |pick |choose |select |put |write |answer |"
                                         r"don'?t |do not |never |always |skip |try |go |click |scroll |"
                                         r"fill |leave |enter |type |it'?s |its |the (answer|value) )", t))


_PLACE_RX = re.compile(r"location|city|country|address|where .*(based|located|live)|residence|region|"
                       r"\bstate\b|province|ort\b|wohnort|standort", re.I)


def _place_words() -> list:
    """His state and country as a suggestion list may write them, most exact first. From candidate.md, per job region."""
    d = _defaults()
    reg = str(os.getenv("JHW_JOB_REGION", "")).lower()
    pre = reg + "_" if reg in ("us", "il") else ""
    st = str(d.get(pre + "state") or d.get("state_region") or "").lower() if pre != "il_" else ""
    alt = {"hessen": ["hesse", "hessen"], "hesse": ["hesse", "hessen"]}.get(st, [st] if st else [])
    return [x for x in alt + [str(d.get(pre + "country") or d.get("country") or "").lower()] if x]


def _place_answer(label: str, defaults: dict) -> str:
    """PURE. A 'Location' / 'City' / 'Where are you based?' question takes HIS city and country from
    candidate.md - never prose from the essay rung (it typed 247 chars into a location box). A US job
    is answered by _us_answer before this. '' when the label is not about where he lives."""
    if not re.match(r"\s*(current |your )?(location|city|home city|where (are you|do you) (based|located|live)"
                    r"|wohnort|standort|ort)\b", str(label or ""), re.I):
        return ""
    if str(os.getenv("JHW_JOB_REGION", "")).upper() == "IL" and defaults.get("il_city"):
        city, country = str(defaults.get("il_city")), str(defaults.get("il_country") or "Israel")
    else:
        city = str(defaults.get("city") or "").strip()
        country = str(defaults.get("country") or "").strip()
    if re.search(r"\bcountry\b", label, re.I) and country:
        return country
    return ", ".join(x for x in (city, country) if x)


_SELF_DECL = re.compile(r"gender|sex\b|pronoun|race|ethnic|hispanic|latin[oa]|veteran|disabilit|reside|"
                        r"sexual|orientation|transgender|religio|salary|compensation|pay expectation", re.I)


async def _refused(page, css: str) -> bool:
    """aria-invalid on the field after a pick. An unreadable field is not called refused."""
    try:
        return bool(await page.evaluate("(s) => { const e = document.querySelector(s); return !!e && e.getAttribute('aria-invalid') === 'true' && !String(e.value || '').trim(); }", css))
    except Exception:
        return False


async def _typeahead(page, css: str, want: str, label: str = "") -> dict:
    """Fill a TYPEAHEAD (array-typed) field the only way it can be satisfied: type a prefix,
    wait for the suggestion list, CLICK a row. Typing alone leaves the component holding a
    string where the schema wants an array -> the site renders 'should be array' forever.

    Ladder of prefixes because the list is not always filtered the way you expect: the full
    value first, then 4/3/2 characters ("Hessen" -> "Hess" -> the site's own spelling "Hesse").
    If nothing matches at any prefix, take the FIRST row - the candidate's standing instruction
    is never to stall on a site whose list is simply missing the right answer.
    """
    want = (want or "").strip()
    try:
        box = await page.evaluate("(s) => { const e = document.querySelector(s); return !!e && !/^(INPUT|TEXTAREA)$/.test(e.tagName); }", css) is True
    except Exception:
        box = False
    if box:                                          # a list without an input: open it, choose, read what it shows
        try:
            await page.click(css, timeout=4000)
            await page.wait_for_timeout(700)
            res = await page.evaluate(PICK_JS, {"want": want, "anchor": css, "first": False, "prefer": []}) or {}
            await page.wait_for_timeout(400)
        except Exception as e:
            res = {"picked": None, "options": [], "why": str(e)[:80]}
        print(f"[llm_driver]      -> list {label or css}: {('chose ' + repr(res['picked'])) if res.get('picked') else 'no option for ' + repr(want) + ', saw ' + str((res.get('options') or [])[:8])}", flush=True)
        return res
    if re.search(r"address line|street|stra(ss|\u00df)e", label or "", re.I) and want:
        # A STREET IS TYPED: its suggestions are a help, not a list to choose from ("Address Line 1" stayed empty)
        try:
            await page.fill(css, want, timeout=5000)
            await page.keyboard.press("Tab")
            await page.wait_for_timeout(300)
            if str(await page.evaluate(READ_JS, css) or "").strip():
                print(f"[llm_driver]      -> {label}: typed", flush=True)
                return {"picked": want, "count": 0, "typed": True}
        except Exception as e:
            print(f"[llm_driver]      -> {label}: could not be typed ({type(e).__name__})", flush=True)
    if re.search(r"address|location|where .*(based|live)", label or "", re.I) and re.search(r"\d", want):
        # A LIST OF TOWNS IS SEARCHED BY THE TOWN (2026-12-25): "Hermann-J.-Bach-Weg 16" was cut to "Herm" and gave "Hermanus, South Africa"
        want = str(_defaults().get("city") or "").strip() or want
    ladder, seen = [], set()
    for p in (want, want[:4], want[:3], want[:2]):
        p = p.strip()
        if p and p.lower() not in seen:
            seen.add(p.lower()); ladder.append(p)
    if not ladder:
        ladder = [""]
    last = {}
    for n, pref in enumerate(ladder):
        try:
            try:
                await page.click(css, timeout=4000)
            except Exception:                        # the shown value lies over the input: press there
                await page.click(css, timeout=4000, force=True)
            await page.fill(css, "", timeout=4000)
            if pref:
                await page.type(css, pref, delay=90)
        except Exception as e:
            last = {"picked": None, "options": [], "why": f"could not type: {str(e)[:70]}"}
            continue
        await page.wait_for_timeout(1100)
        # A SELF-DECLARATION IS NEVER THE "FIRST ROW" (2026-12-11, Rippling): typing "No" into the race
        # box matched nothing and the fallback picked 'Middle Eastern or North African' for him.
        # Class 31: these come from what he wrote down or from him - never from list order.
        # ...and neither is a PLACE (2026-12-12: 'Location' took 'My Chanh Hoa, Vinh Long, Vietnam' as the
        # first row; Ashby took 'German, Sofia City, Bulgaria'). Where he lives is a fact, not list order.
        is_last = (n == len(ladder) - 1) and not _SELF_DECL.search(label or "") and not _PLACE_RX.search(label or "")
        res = await page.evaluate(PICK_JS, {"want": want, "anchor": css, "first": is_last,
                                            "prefer": _place_words() if _PLACE_RX.search(label or "") else []}) or {}
        last = res
        if res.get("picked"):
            await page.wait_for_timeout(500)
            if await _refused(page, css):          # picked, and the field itself says it did not take it
                print(f"[llm_driver]      -> typeahead {label or css}: picked {res['picked']!r}, the field still says invalid", flush=True)
                last = dict(res, picked=None, why="aria-invalid after the pick")
                continue
            print(f"[llm_driver]      -> typeahead {label or css}: typed {pref!r} -> picked "
                  f"{res['picked']!r} of {res.get('count', 0)}"
                  + ("  [FIRST OPTION - site has no exact match]" if res.get("fallback") else ""),
                  flush=True)
            return res
    print(f"[llm_driver]      -> typeahead {label or css}: no suggestion matched {want!r}; "
          f"saw {(last.get('options') or [])[:8]}", flush=True)
    return last



DATE_JS = r"""
(a) => {
  const el = document.querySelector(a.sel);
  if (!el) return {ok: false, val: ''};
  const d = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value');
  try { d.set.call(el, a.v); } catch (e) { el.value = a.v; }
  el.dispatchEvent(new Event('input',  {bubbles: true}));
  el.dispatchEvent(new Event('change', {bubbles: true}));
  try { el.blur(); } catch (e) {}
  el.dispatchEvent(new Event('blur',   {bubbles: true}));
  return {ok: true, val: el.value || ''};
}
"""

READ_JS = "(s) => { const e = document.querySelector(s); return e ? (e.value || '') : ''; }"


async def _commit_date(page, sel: str, value: str, label: str = "") -> str:
    """Get a date INTO a picker-backed box and make it stay there.

    `Page.fill` opens the calendar overlay; Escape then closed it AND reverted the value, so the
    field was empty while the driver logged 'ok'. Blur commits where Escape reverts. Returns what
    the field actually holds afterwards - never an assumption.
    """
    try:
        got = (await page.evaluate(DATE_JS, {"sel": sel, "v": value}) or {}).get("val", "")
    except Exception:
        got = ""
    if got.strip():
        return got
    # The picker may only accept real keystrokes. Type, then commit with a blur (NOT Escape).
    try:
        await page.click(sel, timeout=4000)
        await page.fill(sel, "", timeout=4000)
        await page.type(sel, value, delay=70)
        await page.evaluate("(s)=>{const e=document.querySelector(s); if(e){e.blur();"
                            "e.dispatchEvent(new Event('blur',{bubbles:true}));}}", sel)
        await page.wait_for_timeout(500)
        got = await page.evaluate(READ_JS, sel) or ""
    except Exception as e:
        print(f"[llm_driver]      -> date keystroke fallback failed: {str(e)[:80]}", flush=True)
    return got


CAL_OPEN_JS = r"""
(a) => {
  const vis = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const pops = [...document.querySelectorAll(
    '[class*=datepicker],[class*=DatePicker],[class*=calendar],[class*=Calendar],[role=dialog]')]
    .filter(vis);
  if (!pops.length) return {ok: false, why: 'no calendar is open'};
  // Wrappers nest ("...calendar-container" > "react-datepicker"), so "the last one in document
  // order" is a coin flip. Take the one that actually holds the controls.
  const pop = pops.map(p => ({p, n: p.querySelectorAll('select,[aria-label]').length}))
                  .sort((a, b) => b.n - a.n)[0].p;
  const setSel = (el, text) => {
    const hit = [...el.options].find(o => (o.text || '').trim().toLowerCase() === text.toLowerCase())
             || [...el.options].find(o => (o.text || '').trim().startsWith(text.slice(0, 3)));
    if (!hit) return false;
    const d = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value');
    try { d.set.call(el, hit.value); } catch (e) { el.value = hit.value; }
    el.dispatchEvent(new Event('input',  {bubbles: true}));
    el.dispatchEvent(new Event('change', {bubbles: true}));
    return true;
  };
  const MON = /^(january|february|march|april|may|june|july|august|september|october|november|december)$/i;
  let month = null, year = null;
  for (const s of [...pop.querySelectorAll('select')].filter(vis)) {
    const t = [...s.options].map(o => (o.text || '').trim());
    if (t.some(x => MON.test(x))) month = s;
    else if (t.some(x => /^\d{4}$/.test(x))) year = s;
  }
  const okY = year  ? setSel(year,  String(a.year))  : false;
  const okM = month ? setSel(month, a.monthName)     : false;
  return {ok: true, year: okY, month: okM, hasMonth: !!month, hasYear: !!year};
}
"""

CAL_PICK_JS = r"""
(a) => {
  const vis = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const pops = [...document.querySelectorAll(
    '[class*=datepicker],[class*=DatePicker],[class*=calendar],[class*=Calendar],[role=dialog]')]
    .filter(vis);
  if (!pops.length) return {ok: false, why: 'no calendar is open'};
  const pop = pops.map(p => ({p, n: p.querySelectorAll('[aria-label]').length}))
                  .sort((a, b) => b.n - a.n)[0].p;
  const cells = [...pop.querySelectorAll('[aria-label],[class*=day],td,[role=gridcell],[role=option]')]
    .filter(vis).filter(el => el.children.length <= 1);
  const al = (el) => el.getAttribute('aria-label') || '';
  // react-datepicker labels every cell: "Choose Thursday, August 20th, 2026" and disabled ones
  // "Not available Wednesday, July 1st, 2026". That is the reliable handle - the day NUMBER
  // alone appears in the leading/trailing greyed-out weeks too.
  let hit = cells.find(el => /^choose/i.test(al(el)) && al(el).includes(a.ord)
                             && al(el).toLowerCase().includes(a.monthName.toLowerCase())
                             && al(el).includes(String(a.year)));
  if (!hit) hit = cells.find(el => (el.innerText || '').trim() === String(a.day)
                                   && !/^not available/i.test(al(el))
                                   && !/disabled|outside|--outside/i.test(el.className || ''));
  if (!hit) return {ok: false, saw: cells.slice(0, 14).map(el => al(el) || (el.innerText || '').trim()),
    debug: {pops: pops.length, popClass: String(pop.className || '').slice(0, 60),
            popRect: (() => { const r = pop.getBoundingClientRect();
                              return {w: Math.round(r.width), h: Math.round(r.height)}; })(),
            rawCells: pop.querySelectorAll(
              '[aria-label],[class*=day],td,[role=gridcell],[role=option]').length,
            visCells: cells.length,
            sampleLabels: [...pop.querySelectorAll('[aria-label]')].slice(0, 6)
                          .map(e => e.getAttribute('aria-label'))}};
  try { hit.scrollIntoView({block: 'center'}); } catch (e) {}
  hit.click();
  return {ok: true, picked: al(hit) || (hit.innerText || '').trim()};
}
"""

CAL_HEAD_JS = r"""
() => {
  const vis = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const pops = [...document.querySelectorAll(
    '[class*=datepicker],[class*=DatePicker],[class*=calendar],[class*=Calendar],[role=dialog]')]
    .filter(vis);
  if (!pops.length) return {open: false};
  const pop = pops.map(p => ({p, n: p.querySelectorAll('[aria-label]').length}))
                  .sort((a, b) => b.n - a.n)[0].p;
  return {open: true, text: (pop.innerText || '').slice(0, 80)};
}
"""

CAL_NEXT_JS = r"""
() => {
  const vis = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const btn = [...document.querySelectorAll('button,[role=button],[class*=next],[aria-label]')]
    .filter(vis)
    .find(b => /next month|next|nächster/i.test(
      (b.getAttribute('aria-label') || '') + ' ' + (b.className || '')));
  if (!btn) return {ok: false};
  btn.click();
  return {ok: true};
}
"""

_MONTHS = ["January", "February", "March", "April", "May", "June",
           "July", "August", "September", "October", "November", "December"]


def _ordinal(d: int) -> str:
    return "%d%s" % (d, "th" if 11 <= d % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(d % 10, "th"))


async def _pick_date_in_calendar(page, sel: str, value: str, label: str = "") -> str:
    """Drive the CALENDAR, because the text box cannot be typed into.

    NTT's picker is react-datepicker with a min-date: days before today render greyed out and the
    input itself is read-only, so the native setter, `page.fill` and real keystrokes ALL leave it
    empty (measured: `date field now reads '' [STILL EMPTY]` three times). The only route a human
    has is the calendar - so that is the route we take: open it, set the month/year dropdowns in
    its header, then click the day cell by its aria-label.
    """
    # THE ORDER IS NOT ALWAYS DD/MM. This function assumed the German order and Workday's intive
    # tenant advertises `MM/DD/YYYY`, so `09/16/2026` was read as day=9 month=16 -> refused, and the
    # calendar never opened. Accept ISO too, and when the first number cannot be a month, it is a day.
    m = re.match(r"^\s*(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\s*$", value or "")
    iso = re.match(r"^\s*(\d{4})-(\d{2})-(\d{2})\s*$", value or "")
    year = mon = day = 0
    if iso:
        year, mon, day = int(iso.group(1)), int(iso.group(2)), int(iso.group(3))
    elif m:
        a, b, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if a > 12:
            day, mon = a, b          # 17/09/2026 -> unambiguously day-first
        else:
            mon, day = a, b          # 09/16/2026 -> MM/DD, which is what this tenant asks for
    else:
        return ""
    if not (1 <= mon <= 12 and 1 <= day <= 31):
        return ""
    name = _MONTHS[mon - 1]
    try:
        await page.click(sel, timeout=5000)
        await page.wait_for_timeout(600)
        head = await page.evaluate(CAL_OPEN_JS, {"monthName": name, "year": year}) or {}
        if not head.get("ok"):
            print(f"[llm_driver]      -> calendar: {head.get('why')}", flush=True)
            return ""
        await page.wait_for_timeout(500)
        if not head.get("month"):
            # No month dropdown (or it refused): walk the arrows, exactly as a human would.
            for _ in range(14):
                h = await page.evaluate(CAL_HEAD_JS) or {}
                if not h.get("open"):
                    break
                if name.lower() in (h.get("text") or "").lower() and str(year) in (h.get("text") or ""):
                    break
                if not (await page.evaluate(CAL_NEXT_JS) or {}).get("ok"):
                    break
                await page.wait_for_timeout(300)
        res = await page.evaluate(CAL_PICK_JS,
                                  {"day": day, "ord": _ordinal(day),
                                   "monthName": name, "year": year}) or {}
        if not res.get("ok"):
            print(f"[llm_driver]      -> calendar: no cell for {day} {name} {year}; "
                  f"saw {(res.get('saw') or [])[:6]} | {res.get('debug') or res.get('why')}",
                  flush=True)
            return ""
        print(f"[llm_driver]      -> calendar: clicked {res.get('picked')!r}", flush=True)
        await page.wait_for_timeout(600)
        return await page.evaluate(READ_JS, sel) or ""
    except Exception as e:
        print(f"[llm_driver]      -> calendar failed: {str(e)[:90]}", flush=True)
        return ""


SUBMIT_JS = r"""
([words, idx]) => {
  // 2026-12-12: the button is the one the MODEL named when it said `done` (Personio's 'Bewerbung
  // senden' was missed by a fixed English/German list), else the first visible submit-worded control.
  const rx = new RegExp('^\\s*(?:' + words + ')\\s*[!.\u203a>]*\\s*$', 'i');
  const vis = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const named = idx === null || idx === undefined ? null : document.querySelector('[data-jhw-idx="' + idx + '"]');
  const txt = (b) => (b.innerText || (hostOf(b) || {}).innerText || b.value || b.getAttribute('aria-label') || '').trim();
  let btn = (named && vis(named) && !named.disabled && rx.test(txt(named))) ? named : null;
  btn = btn || [...document.querySelectorAll('button,[role=button],input[type=submit],a')]
    .filter(vis)
    .filter(b => !b.disabled)
    .find(b => rx.test(txt(b)));
  if (!btn) return {ok: false, why: 'no Submit button on this page'};
  const label = txt(btn);
  try { btn.scrollIntoView({block: 'center'}); } catch (e) {}
  btn.click();
  return {ok: true, label: label};
}
"""

CONFIRM_JS = """() => (document.body ? (document.body.innerText || '') : '').slice(0, 4000)"""

# What the page says after a Submit, in one read: its text, whether the FORM is still there (a
# submit-worded button or an empty required input), the fields the SITE refused ('Please fill in this
# field', :invalid) and whether a human check is showing.
AFTER_SUBMIT_JS = r"""
(words) => {
  const rx = new RegExp('^\\s*(?:' + words + ')\\s*[!.\u203a>]*\\s*$', 'i');
  const vis = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const body = (document.body ? (document.body.innerText || '') : '').slice(0, 6000);
  const btnOpen = [...document.querySelectorAll('button,[role=button],input[type=submit]')]
    .filter(vis).some(b => rx.test((b.innerText || (hostOf(b) || {}).innerText || b.value || '').trim()));
  const lab = (el) => { const l = el.labels && el.labels[0]; return ((l && l.innerText) || el.getAttribute('aria-label')
    || el.getAttribute('placeholder') || el.name || '').replace(/\s+/g, ' ').trim().slice(0, 60); };
  const refused = [];
  [...document.querySelectorAll('input,select,textarea')].filter(vis).forEach(el => {
    if (el.type === 'hidden' || el.type === 'file' || el.disabled) return;
    let bad = false;
    try { bad = el.matches(':invalid') && (el.value === '' || el.required); } catch (e) {}
    const box = el.closest('div,li,fieldset');
    if (!bad && box && /please fill (?:in|out) this field|this field is required|is required|pflichtfeld|erforderlich|bitte (?:f(?:ü|ue)llen|ausf(?:ü|ue)llen)/i
        .test((box.innerText || '').slice(0, 200)) && !String(el.value || '').trim()) bad = true;
    if (bad) refused.push(lab(el) || el.type);
  });
  // the badge of an invisible check ("protected by reCAPTCHA") is on the screen but there is nothing in it to tick
  const captcha = [...document.querySelectorAll('iframe')].some(f => vis(f) && !/size=invisible|checkbox-invisible/i.test(f.src || '') &&
      /recaptcha|hcaptcha|turnstile|challenges\.cloudflare|friendlycaptcha|captcha/i.test(f.src || f.title || ''))
    || /verify you are human|i'?m not a robot|ich bin kein roboter|human verification/i.test(body);
  return {body: body, open: btnOpen || refused.length > 0, refused: [...new Set(refused)].slice(0, 12),
          captcha: captcha, url: location.href,
          ticked: [...document.querySelectorAll('[name=h-captcha-response],[name=g-recaptcha-response],[name=cf-turnstile-response]')]
              .some(e => !!e.value)};
}
"""
SUBMIT_WAIT_S = int(os.getenv("JHW_SUBMIT_WAIT_S", "300"))
# HIS TICK, ON HIS PHONE (2026-12-13: "from Android OnePlus 11 using noVNC it's almost impossible to click
# or scroll"). The check is brought to the MIDDLE of the screen and the page is not left scrolled away, so
# he only has to tap it. We never tick it ourselves - the box exists to prove a person is there.
PRESENT_CAPTCHA_JS = r"""() => {
  const fs = [...document.querySelectorAll('iframe')].filter(x => /recaptcha|hcaptcha|turnstile|challenges\.cloudflare|friendlycaptcha|captcha/i.test((x.src||'') + (x.title||'')));
  const seen = x => { const b = x.getBoundingClientRect(), s = getComputedStyle(x);
    return b.width > 2 && b.height > 2 && s.visibility !== 'hidden' && s.display !== 'none' && !/size=invisible|checkbox-invisible/i.test(x.src || ''); };
  const f = fs.find(seen) || fs[0];            // Lever: the first frame is a hidden one ("iframe 0" in every log)
  const el = f || document.querySelector('[class*=captcha i], [id*=captcha i], div[id*=turnstile i], .cf-turnstile, .g-recaptcha, .h-captcha');
  if (!el) return 'none';
  el.scrollIntoView({block: 'center', inline: 'center'});
  return (f ? 'iframe ' : 'element ') + Math.round(el.getBoundingClientRect().top);
}"""


async def _present_captcha(page) -> None:
    try:
        where = await page.evaluate(PRESENT_CAPTCHA_JS)
        print(f"[llm_driver] human check brought to the middle of the screen for your tap ({where})", flush=True)
    except Exception as e:
        print(f"[llm_driver] could not scroll to the human check: {type(e).__name__}", flush=True)   # how long a captcha after Submit is held for his tick


SILENT_BOT_JS = r"""() => {
  const srcs = [...document.querySelectorAll('iframe, script')].map(e => (e.src || '') + ' ' + (e.title || ''));
  const widget = srcs.find(x => /recaptcha|hcaptcha|turnstile|challenges\.cloudflare|friendlycaptcha|arkoselabs|funcaptcha/i.test(x));
  const body = (document.body && document.body.innerText) || '';
  const m = body.match(/(flagged as (possible )?spam|suspicious activity|unusual (activity|traffic)|verify (that )?you('| a)re (a )?human|are you a robot|not a robot|bot detected|try again later)/i);
  const said = [...document.querySelectorAll('[role=alert], [aria-live], [class*=error i], [class*=alert i]')]
      .map(e => (e.innerText || '').trim()).filter(t => t && t.length < 300).slice(0, 4).join(' | ');
  return {why: m ? ('the page says: ' + m[0]) : (widget ? ('a ' + (widget.match(/recaptcha|hcaptcha|turnstile|cloudflare|friendlycaptcha|arkoselabs|funcaptcha/i) || ['bot'])[0] + ' check is loaded') : ''),
          said: said};
}"""


async def _silent_bot_check(page) -> dict:
    """{why, said}: why = a bot check is on the page (even invisible) or the site says so; said = its own alert text."""
    try:
        return await page.evaluate(SILENT_BOT_JS) or {}
    except Exception as e:
        return {"why": "", "said": "could not read the page: %s" % type(e).__name__}


async def _after_submit(page) -> dict:
    try:
        return await page.evaluate(AFTER_SUBMIT_JS, CF.SUBMIT_WORDS if CF else "submit") or {}
    except Exception as e:
        print(f"[llm_driver] could not read the page after Submit: {type(e).__name__}", flush=True)
        return {}


async def confirm_now(page, r: dict, when: str) -> bool:
    """Read the page and record a confirmation if the SITE shows one. Used after Submit and at the
    end of every run (he may have pressed Submit himself in the live browser)."""
    if CF is None or r.get("submitted"):
        return bool(r.get("submitted"))
    st = await _after_submit(page)
    ok, ev = CF.confirmed(st.get("body", ""), st.get("url", "") or getattr(page, "url", ""), bool(st.get("open", True)), r.get("_before", ""))
    if ok:
        r["submitted"] = True
        print(f"[llm_driver] SUBMITTED - confirmed {when}: the site says {ev!r}", flush=True)
    return ok

# The candidate's explicit instruction: "it needs to be fully automated ... no need to bother the
# stakeholder again". Set JHW_AUTOSUBMIT=0 to go back to stopping at Review.
AUTOSUBMIT = os.getenv("JHW_AUTOSUBMIT", "1").lower() not in ("0", "false", "no")


CONSENT_JS = r"""
() => { const T = e => ((e && e.innerText) || '').replace(/\s+/g, ' ').trim(); const out = [];
  for (const e of document.querySelectorAll('input[type=checkbox]')) {
    if (e.checked || e.disabled) continue;
    const l = (e.labels && e.labels[0]) || e.closest('label'); const b = (l || e).getBoundingClientRect();
    if (b.width < 2 || b.height < 2) continue;
    const t = T(l) || T(e.parentElement);
    const must = e.required || e.getAttribute('aria-required') === 'true' || /[*\u2731]|\brequired\b|erforderlich|pflicht/i.test(t);
    const asks = /privacy|datenschutz|terms|conditions|personal (data|details|information)|process my|application/i.test(t) &&
                 /\b(agree|accept|consent|confirm|acknowledge|have read|zustimm|einverstanden|gelesen|akzeptier)/i.test(t);
    if (!must || !asks || /newsletter|marketing|future (jobs|opportunities|vacancies)|talent (pool|community)|job alerts/i.test(t)) continue;
    e.click(); if (!e.checked && l) l.click();
    out.push((e.checked ? '' : 'NOT TICKED: ') + t.slice(0, 90)); }
  return out; }
"""


async def tick_consents(page) -> int:
    """THE BOX EVERY EMPLOYER DEMANDS (2026-12-25, Wrangu: Submit pressed, "Must be accepted"). Only a REQUIRED privacy / terms box, never
    a newsletter or a talent pool. His file says agree_to_terms: Yes."""
    try:
        if KN is not None and not str(KN.load()[0].get("agree_to_terms") or "").lower().startswith("yes"):
            return 0
        got = await page.evaluate(CONSENT_JS) or []
    except Exception as e:
        print(f"[llm_driver] consent boxes not read ({type(e).__name__})", flush=True)
        return 0
    for t in got:
        print(f"[llm_driver] required consent ticked: {t!r}", flush=True)
    return len(got)


async def _hold_for_check(page, r: dict, g: dict) -> bool:
    """SUBMIT IS GREY UNTIL THE SITE'S HUMAN CHECK HAS PASSED (2026-12-26, Personio + Cloudflare). It often passes by itself in seconds. If not,
    the page is held for HIS tick. Nothing here presses, solves or gets around the check. -> passed?"""
    words = CF.SUBMIT_WORDS if CF else "submit|absenden"
    print(f"[llm_driver] everything is filled in; Submit is locked by the site's {g.get('check')} check - giving it 20 s", flush=True)
    t0, told = time.time(), False
    while time.time() - t0 < 20 + SUBMIT_WAIT_S:
        await page.wait_for_timeout(2000)
        g = await QF.gate(page, words)
        if g and (g.get("passed") or not g.get("grey")):
            print("[llm_driver] the human check is done - pressing Submit", flush=True)
            await page.wait_for_timeout(500)
            return True
        if time.time() - t0 >= 20:
            if not told:
                told = True
                print(f"[llm_driver] BLOCKED: the site shows a captcha / human check before Submit - waiting up to {SUBMIT_WAIT_S // 60} min for you to tick it in the live browser", flush=True)
                if SNAP is not None:
                    await SNAP.take_live(page, "human check before Submit")
                await _present_captcha(page)
            elif int(time.time() - t0) % 30 < 2:
                await _present_captcha(page)
                print(f"[llm_driver] still waiting for the human check ({int(20 + SUBMIT_WAIT_S - (time.time() - t0))}s left)", flush=True)
    return False


async def _submit(page, r: dict) -> bool:
    """Click Submit and PROVE it went through — and REFUSE while a required field is empty.

    MEASURED on Ashby (n8n, 2026-08-17). The driver printed the answer itself and submitted anyway:
        still required+empty: ['First and last name', 'Email', 'Notice period / availability details',
                               'What about n8n and the role caught your attention...', ...]
        step 1/45 fill i=5 'First and last name' = 'Jev Vainsteins'
        clicking 'Submit Application' ...
    One field filled out of fourteen, then Submit — and the site answered with a wall of
    "Missing entry for required field". A HALF-EMPTY APPLICATION SENT TO A REAL EMPLOYER IS WORSE THAN
    NO APPLICATION: it cannot be retracted and it is the candidate's name on it.
    The Workday path has had this guard since `presubmit.py` was written; this driver never got it.
    The docstring already claimed "never called while anything is unresolved" — a comment is not a
    guard."""
    if KN is not None:
        await KN.fill_selects(page, employer=str(r.get("_employer") or ""), log=lambda t: print("[llm_driver] " + t, flush=True))
        await KN.note_region_of(page)
        await KN.fill_radios(page, employer=str(r.get("_employer") or ""), log=lambda t: print("[llm_driver] " + t, flush=True))
        await KN.fill_checkgroups(page, employer=str(r.get("_employer") or ""), log=lambda t: print("[llm_driver] " + t, flush=True))
        await KN.fill_us_note(page, log=lambda t: print("[llm_driver] " + t, flush=True))
    if AUTOSUBMIT:
        await tick_consents(page)
    try:
        blank = [b for b in (r.get("_missing") or []) if b][:8]
        if blank:
            print(f"[llm_driver] REFUSING to submit: {len(blank)} required field(s) are still "
                  f"empty -> {blank}", flush=True)
            r["note"] = (r.get("note") or "") + \
                f" refused to submit: required+empty {blank}."
            r["unresolved"] = list(dict.fromkeys((r.get("unresolved") or []) + blank))
            return False
    except Exception as e:
        # FAIL OPEN, LOUDLY. A broken read must not block a complete application, but it must say so.
        print(f"[llm_driver] pre-submit check unavailable ({type(e).__name__}: {e}) — submitting",
              flush=True)
    if not AUTOSUBMIT:
        print("[llm_driver] auto-submit disabled (JHW_AUTOSUBMIT=0) - stopping at Review",
              flush=True)
        return False
    r["_before"] = str((await _after_submit(page)).get("body") or "")
    res = await page.evaluate(SUBMIT_JS, [CF.SUBMIT_WORDS if CF else "submit|absenden", r.get("_done_i")]) or {}
    if not res.get("ok"):
        print(f"[llm_driver] submit: {res.get('why')}", flush=True)
        return False
    print(f"[llm_driver] clicking {res.get('label')!r} ...", flush=True)
    r["actions"].append("submit")
    try:
        await page.wait_for_load_state("networkidle", timeout=25000)
    except Exception:
        pass
    await page.wait_for_timeout(2500)
    # EVIDENCE, not optimism: a click that throws no error is not a submitted application.
    body, url = "", ""
    try:
        body = await page.evaluate(CONFIRM_JS) or ""
        url = page.url or ""
    except Exception:
        pass
    st = await _after_submit(page)
    ok, ev = CF.confirmed(st.get("body", body), st.get("url", url), bool(st.get("open", True)), r["_before"]) if CF else (False, "")
    if not ok and not st.get("refused") and not st.get("captcha"):
        # A SILENT BOT CHECK (2026-12-17, azolotarev108: 40 of 40 Ashby submits 'NO confirmation found', the form
        # still open, no error, no visible challenge - and once the reCAPTCHA DID appear). An invisible
        # reCAPTCHA/hCaptcha/Turnstile on the page, or the site's own spam/robot wording, means the SITE wants a
        # human: the page is held for HIM exactly like a visible captcha, instead of 'reached Review' and a new
        # 4-minute attempt on the next copy of the job.
        sb = await _silent_bot_check(page)
        if str(sb.get("why") or "").endswith("check is loaded"):
            # NOTHING TO TICK (2026-12-23): Workable loads a check on every form. No challenge is on the screen, so his
            # phone cannot help; such checks answer by themselves within seconds. Wait for the site, then say what is
            # known - the run goes on to "what is still missing?", which is where Workable's own YES / NO boxes turned up.
            print(f"[llm_driver] no answer from the site yet and nothing to tick ({sb['why']}) - reading the page for 30 s", flush=True)
            for _ in range(6):
                await page.wait_for_timeout(5000)
                st = await _after_submit(page)
                ok, ev = CF.confirmed(st.get("body", ""), st.get("url", ""), bool(st.get("open", True)), r["_before"]) if CF else (False, "")
                if ok or st.get("captcha") or st.get("refused"):
                    break
        elif sb.get("why"):
            print(f"[llm_driver] the submit did not go through and the site runs a bot check ({sb['why']}) - "
                  f"handing it to you as a human check", flush=True)
            st["captcha"] = True
        if sb.get("said"):
            print(f"[llm_driver] what the page shows near the form: {sb['said']!r}", flush=True)
    if not ok and st.get("refused") and not st.get("captcha"):
        # THE SITE SAID NO (2026-12-12 BambooHR: Submit after ONE field, 'Please fill in this field' x7).
        # Not a submission, not a dead end: the caller goes back and fills what the site named.
        r["_site_refused"] = st["refused"]
        print(f"[llm_driver] the site REFUSED the submit - it still needs: {st['refused']}", flush=True)
    elif not ok and st.get("captcha"):
        # A HUMAN CHECK AFTER SUBMIT (Workable, Personio). The tick is HIS; the page is held and READ
        # AGAIN until the site confirms - his tick used to land after we had already walked away.
        print("[llm_driver] BLOCKED: the site shows a captcha / human check after Submit - waiting "
              f"up to {SUBMIT_WAIT_S // 60} min for you to tick it in the live browser", flush=True)
        await _present_captcha(page)
        if SNAP is not None:
            await SNAP.take_live(page, "captcha after Submit")      # his filled form, saved while its page exists
        t0, was_ticked, pressed = time.time(), bool(st.get("ticked")), False
        while time.time() - t0 < SUBMIT_WAIT_S:
            await page.wait_for_timeout(5000)
            if int(time.time() - t0) % 30 < 5:
                await _present_captcha(page)        # the page may have re-rendered or scrolled away
            st = await _after_submit(page)
            ok, ev = CF.confirmed(st.get("body", ""), st.get("url", ""), bool(st.get("open", True)), r["_before"])
            if ok:
                break
            if st.get("ticked") and not was_ticked and st.get("open") and not pressed:
                # HE TICKED IT and the form is still there: the last press of Submit is ours, once
                pressed = True
                print("[llm_driver] the human check is done - pressing Submit again", flush=True)
                await page.wait_for_timeout(1500)
                st = await _after_submit(page)
                if st.get("open"):
                    await page.evaluate(SUBMIT_JS, [CF.SUBMIT_WORDS if CF else "submit|absenden", r.get("_done_i")])
                continue
            if int(time.time() - t0) % 30 < 5:
                print(f"[llm_driver] still waiting for the human check ({int(SUBMIT_WAIT_S - (time.time() - t0))}s left)", flush=True)
    body = st.get("body", body)
    url = st.get("url", url)
    snippet = " ".join(str(body).split())[:160]
    if ok:
        r["submitted"] = True
        print(f"[llm_driver] SUBMITTED - the site says: {ev!r} | {snippet!r}", flush=True)
    else:
        r["submitted"] = False
        print("[llm_driver] submit clicked but NO confirmation found. url=" + url[:90]
              + f" | page says: {snippet!r}", flush=True)
    return ok


# ═══════════════════════════════════════════════════════════════════════ THE ANSWER LADDER
# Cheapest and most certain first. Identical to flows/greenhouse.py, and that is the whole point:
#   1. flows/knowledge/<ats>.json   what a HUMAN successfully entered on THIS ATS   (recordings.py)
#   2. learned.py                   what we answered before and the SITE confirmed
#   3. candidate.md                 a fact he WROTE DOWN                (essay.deterministic, PURE)
#   4. resume_data.json             the profile
#   5. choose.decide()              closed lists ONLY, over the options ON SCREEN
#   6. essay.write()                free text, from his own CV + cover letter + the JD
#   7. the human on Telegram        last
# A MODEL IS THE SIXTH THING CONSULTED, NOT THE FIRST. Rungs 1-4 are deterministic, offline and
# free, which is also the speed fix: the Ashby run spent 170s on two steps because every value went
# through an inference call.

_LADDER_MAX_ROUNDS   = int(os.getenv("JHW_LADDER_ROUNDS", "6"))
_LADDER_MAX_ASKS     = int(os.getenv("JHW_LADDER_ASKS", "2"))
_LADDER_MAX_PER_PASS = int(os.getenv("JHW_LADDER_FIELDS", "12"))

# A BOT TRAP NAMES ITSELF. ENUM_JS already refuses to index one (geometry + clipping, not
# display/visibility -- the Accenture `beecatcher` was indexed as an ordinary text input until that
# was fixed), and `_ladder_targets` additionally requires a field to BE in that index. This is the
# second, independent barrier: a label that says so out loud is refused by name as well, because
# filling a trap silently discards the whole application and nothing in the log ever admits it.
_TRAP_RX = re.compile(r"robots only|do not enter if you|only for robots|"
                      r"leave (this|it) (field |input )?(blank|empty)|honeypot|beecatcher", re.I)

_ATS_SAFE = re.compile(r"[^a-z0-9_-]+")


def _ats_name(url: str) -> str:
    """'https://jobs.ashbyhq.com/n8n/.../application' -> 'ashby'. PURE.

    `recordings.load(ats)` opens `flows/knowledge/<ats>.json`, so this string BECOMES A FILENAME and
    it arrives from the page -- hence the sanitiser: a hostname must never be able to walk the path.
    `recordings.ats_of()` owns the URL->vendor table, so there is ONE home for it; an unrecognised
    host degrades to its own second-level label so a knowledge file added for it later is found with
    no code change, and `load()` returning {} for a name we have never recorded is not an error.
    """
    u = (url or "").strip()
    if not u:
        return "unknown"
    if KB is not None:
        try:
            name = KB.ats_of([u]) or ""
            if name and name != "unknown":
                return name
        except Exception:
            pass
    m = re.search(r"https?://([^/:?#]+)", u, re.I)
    host = (m.group(1) if m else u).lower()
    parts = [p for p in host.split(".")
             if p and p not in ("www", "jobs", "job-boards", "boards", "careers", "apply", "my")]
    label = parts[-2] if len(parts) >= 2 else (parts[0] if parts else "")
    return _ATS_SAFE.sub("", label) or "unknown"


def _employer(url: str) -> str:
    """The employer this application belongs to, for `learned`'s scope. PURE.

    `learned.recall/remember` take `employer=` (read, not assumed: `_scope(scope, employer)` accepts
    both spellings precisely because every caller passing `employer=` used to raise TypeError and the
    learned rung was silently DEAD). memory.py refuses to reuse an answer that is ABOUT the employer
    across employers, so the scope has to be a real name.
    """
    u = url or ""
    m = re.search(r"https?://[^/]+/([\w.-]{2,40})", u)
    if m and m.group(1).lower() not in ("jobs", "job", "apply", "careers", "en-us", "en", "de"):
        return m.group(1).lower()
    m = re.search(r"https?://([^/:?#]+)", u)
    return m.group(1).lower() if m else ""


_PROF_CACHE: dict = {}
_DEF_CACHE: dict = {}
_JOB_CACHE: dict = {}


def _profile(data: dict | None = None) -> dict:
    """resume_data.json. The caller may inject it; nothing in agent.py does, so it is loaded here."""
    if isinstance(data, dict) and data:
        return data
    if _PROF_CACHE:
        return _PROF_CACHE
    for p in (os.getenv("JHW_DATA", "/agent/templates/resume_data.json"),
              os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "templates", "resume_data.json")):
        try:
            with open(p, encoding="utf-8") as fh:
                _PROF_CACHE.update(json.load(fh) or {})
            break
        except Exception:
            continue
    return _PROF_CACHE


def _defaults() -> dict:
    """candidate.md's written answers. ONE parser: `workday_wd.candidate_answers()`.

    presubmit.py already established that function as the single owner ("so candidate.md has one
    parser"); greenhouse.py's private copy of the same parser is the "one value, several homes"
    defect this repo keeps paying for, and this driver is not adding a third. Its regex strips the
    inline comment, which is load-bearing: keeping a line verbatim once put `Yes"  # ALWAYS Yes`
    into a real employer's form field.
    """
    if _DEF_CACHE:
        return _DEF_CACHE
    if WD is not None:
        try:
            _DEF_CACHE.update(WD.candidate_answers() or {})
        except Exception as e:
            print(f"[llm_driver] [ladder] candidate.md unreadable ({type(e).__name__}) — "
                  f"the written-fact rung is empty this run", flush=True)
    return _DEF_CACHE


def _norm_label(label: str) -> str:
    return re.sub(r"\s+", " ", (label or "").lower()).strip(" *: \t")


# label fragment -> resume_data.json basics key. ONLY fields whose answer is a plain FACT about the
# candidate that cannot be got wrong. Nothing inferred and nothing reformatted: the phone is passed
# through exactly as agent.py's facts block already gives it to the model, so this rung changes WHO
# answers and HOW FAST, never WHAT is typed on a path that already works (NTT/Phenom).
_PROF_KEYS = (
    (r"^(first and last|full|legal|candidate) name|^name$|your name", ("legal_name", "name")),
    (r"^first name|given name|vorname",                              ("_first",)),
    (r"^last name|family name|surname|nachname",                     ("_last",)),
    (r"preferred (first )?name",                                     ("preferred_name", "name")),
    (r"e-?mail",                                                     ("email",)),
    (r"phone|telefon|mobile|handy",                                  ("phone",)),
    (r"linkedin",                                                    ("linkedin",)),
    (r"github",                                                      ("github",)),
    (r"portfolio",                                                   ("portfolio", "website")),
    (r"web ?site|homepage",                                          ("website",)),
    (r"^city|^town|location \(city\)|^ort$",                         ("city",)),
    (r"^country|^land$",                                             ("country",)),
    (r"street|^address|adresse",                                     ("address",)),
)


def _profile_value(label: str, prof: dict) -> str:
    """Rung 4. PURE."""
    b = (prof or {}).get("basics", {}) or {}
    n = _norm_label(label)
    if not n:
        return ""
    legal = str(b.get("legal_name") or b.get("name") or "").split()
    for rx, keys in _PROF_KEYS:
        if not re.search(rx, n):
            continue
        for k in keys:
            if k == "_first":
                if legal:
                    return legal[0]
                continue
            if k == "_last":
                if len(legal) > 1:
                    return " ".join(legal[1:])
                continue
            v = b.get(k)
            if v and str(v).strip():
                return str(v).strip()
    return ""


# A US JOB (his rule, 2026-12-11): his US company's address and US phone, from candidate.md
# `## us_presence` - the worker sets JHW_JOB_REGION=US from jobhw.org's decision (backend/app/usjob.py).
# The Delaware address is the COMPANY's: a "where do you RESIDE" question is NOT answered from it.
def _us_presence(path: str = "", section: str = "us_presence") -> dict:
    """candidate.md `## us_presence` -> dict. Same rules as backend/app/usjob.presence (a test keeps
    the two readers equal). Comments and quotes stripped (class 36)."""
    path = path or os.getenv("JHW_PROFILE", "/agent/userdata/candidate.md")
    try:
        with open(path, encoding="utf-8") as fh:
            txt = fh.read()
    except OSError:
        return {}
    m = re.search(r"^##\s*%s\s*$(.*?)(?=^##\s|\Z)" % re.escape(section), txt, re.M | re.S)
    out = {}
    for ln in (m.group(1).splitlines() if m else []):
        mm = re.match(r"\s*-\s*([a-z0-9_]+):\s*(.*)$", ln)
        if not mm:
            continue
        v = mm.group(2).strip()
        if v.startswith('"'):
            v = v[1:v.find('"', 1)] if v.find('"', 1) > 0 else v[1:]
        else:
            v = v.split("  #")[0].split(" #")[0].strip()
        out[mm.group(1)] = v.strip()
    return out


_US_MAP = (
    (r"sponsor", "us_requires_visa_sponsorship"),          # ALWAYS No (his words) - checked FIRST
    (r"authori[sz]ed to work|legally (able|permitted|eligible) to work|work authori[sz]ation",
     "us_authorized_to_work_in_us"),
    (r"country.{0,20}(reside|residence|you live)", None),    # a COUNTRY is not a state: where he lives, from his file (14 Dec: Delaware -> Afghanistan)
    (r"reside|residence|currently (live|located|based)|where do you live", "us_residence_answer"),  # his rule: the company's state
    (r"e-?mail", None),
    (r"country code|dial|phone.*country", None),
    (r"phone|mobile|telephone|cell", "us_phone_national"),
    (r"street|address( line)? ?1?$|^address|mailing address", "us_address_line"),
    (r"^city|town", "us_city"),
    (r"zip|postal|post code", "us_postal_code"),
    (r"^state|province|^region", "us_state"),
    (r"^country$|^country of|^country\b", "us_country"),
    (r"salary|compensation|pay expectation|expected pay", "us_salary_expectation_usd"),
)


# AN ISRAEL JOB (his rule, 2026-12-12): candidate.md `## il_presence` - Sivan 8, Ashdod 77000, +972 phone,
# 130000 salary. Sponsorship / work-permit questions are NOT mapped here: he did not state them for Israel,
# so they fall through to his general answers instead of an invented one.
_IL_MAP = (
    (r"sponsor", "il_requires_visa_sponsorship"),         # Israeli citizen (his words, 2026-12-12)
    (r"authori[sz]ed to work|legally (able|permitted|eligible) to work|work authori[sz]ation|work permit",
     "il_authorized_to_work"),
    (r"e-?mail", None),
    (r"reside|residence|currently (live|located|based)|where do you live", "il_residence_answer"),
    (r"country code|dial|phone.*country", "il_phone_country_code"),
    (r"phone|mobile|telephone|cell", "il_phone"),
    (r"street|address( line)? ?1?$|^address|mailing address", "il_address_line"),
    (r"^city|town|^location", "il_city"),
    (r"zip|postal|post code", "il_postal_code"),
    (r"^country$|^country of|^country\b", "il_country"),
    (r"salary|compensation|pay expectation|expected pay", "_salary"),
)

_SALARY_RX = re.compile(r"salary|compensation|pay expectation|expected pay|gehalt|gehaltsvorstellung|remuneration", re.I)


def _salary_answer(label: str, d: dict | None = None) -> str:
    """HIS FIGURE for a salary question, by the job's region (his words, 2026-12-12):
    Germany / EU 130000 EUR a year; Israel minimum 30000 NIS a MONTH (360000 when the form asks a yearly
    figure); US 130000 USD. Digits only, unless the question itself asks for the currency.
    candidate.md is his newest word, so this runs BEFORE a recording (which still says 150000). PURE."""
    if not _SALARY_RX.search(str(label or "")):
        return ""
    d = d if d is not None else _defaults()
    reg = str(os.getenv("JHW_JOB_REGION", "")).upper()
    yearly = re.search(r"year|annual|p\.?\s?a\b|jahr", label, re.I)
    if reg == "IL":
        v = d.get("il_salary_annual_ils") if yearly else d.get("il_salary_expectation")
        cur, per = "ILS", ("per year" if yearly else "per month")
    elif reg == "US":
        v, cur, per = d.get("us_salary_expectation_usd"), "USD", "per year"
    else:
        v, cur, per = d.get("salary_expectation_eur") or d.get("salary_expectation"), \
            str(d.get("salary_currency") or "EUR"), "per year"
    v = re.sub(r"[^\d]", "", str(v or ""))
    if not v:
        return ""
    # BASE + BONUS (2026-12-14, his words: "120k euro base + bonus if there is a place for bonus"): only where the
    # question has ROOM for it - it names a bonus, variable pay, OTE or the total package. A plain salary box gets digits.
    if str(d.get("salary_plus_bonus") or "").strip().lower() in ("yes", "true", "1") and \
            re.search(r"bonus|variable|\bote\b|on.target|total (comp|compensation|cash|package)|package|gesamt|pr(ä|ae)mie", label, re.I):
        return "%s %s base salary %s, plus bonus" % (v, cur, per)
    return "%s %s %s" % (v, cur, per) if re.search(r"currency", label, re.I) else v


def _us_answer(label: str, us: dict | None = None) -> str:
    """PURE. The US (or, on an Israel job, the Israeli) value for this label, or ''."""
    if us is None and str(os.getenv("JHW_JOB_REGION", "")).upper() == "IL":
        il = _us_presence(section="il_presence")
        n = _norm_label(label)
        for rx, key in _IL_MAP:
            if re.search(rx, n):
                if key == "_salary":
                    return _salary_answer(label)
                return str(il.get(key) or "") if key else ""
        return ""
    if str(os.getenv("JHW_JOB_REGION", "")).upper() != "US" and us is None:
        return ""
    us = us if us is not None else _us_presence()
    n = _norm_label(label)
    for rx, key in _US_MAP:
        if re.search(rx, n):
            return str(us.get(key) or "") if key else ""
    return ""


def _us_facts() -> str:
    if str(os.getenv("JHW_JOB_REGION", "")).upper() != "US":
        return ""
    us = _us_presence()
    if not us:
        return ""
    return ("\n(THIS IS A US JOB. Contact details for this form: %s, %s, %s, %s %s, %s; phone %s "
            "(country code +1 United States). He does NOT reside in the US - that address is his US "
            "company's (%s); a 'where do you live / reside' question is answered: Europe, not a US state. "
            "He needs no visa sponsorship (works remotely from Europe across US hours, or B2B via %s). "
            "Are you authorised to work in the US: %s.)"
            % (us.get("us_company", ""), us.get("us_address_line", ""), us.get("us_city", ""),
               us.get("us_state_code", ""), us.get("us_postal_code", ""), us.get("us_country", ""),
               us.get("us_phone", ""), us.get("us_company", ""), us.get("us_company", ""),
               _defaults().get("authorized_in_us", "No") if isinstance(_defaults(), dict) else "No"))


_SELF_KEYS = ((r"pronoun", ("pronouns", "pronoun")), (r"gender|\bsex\b", ("gender", "legal gender")),
              (r"hispanic|latin", ("hispanic or latino", "hispanic_latino")),
              (r"race|ethnic", ("race", "ethnicity", "race_ethnicity")),
              (r"veteran", ("veteran status", "protected veteran", "veteran_status")),
              (r"disabilit", ("disability", "disability_status")))


def _self_declared(label: str, defaults: dict) -> str:
    """PURE. His OWN written self-declaration for this question (candidate.md), or ''."""
    for rx, keys in _SELF_KEYS:
        if re.search(rx, label or "", re.I):
            return next((str(defaults.get(k)) for k in keys if defaults.get(k)), "")
    return ""


async def _schema_prefill(page, r: dict, url: str, ats: str, employer: str, facts: str, data) -> None:
    """Read the ATS's published form once per page and answer EVERY field up front: deterministic first,
    then ONE batched model call (formschema.answer_all). The ladder reads the table as rung 'schema'."""
    try:
        fields = await FSC.read(page, url)
    except Exception as e:
        print(f"[llm_driver] [schema] read failed: {type(e).__name__}", flush=True)
        return
    if not fields:
        return
    if KN is not None:
        KN.note_region([f.get("label") for f in fields])
    prof, defaults = _profile(data), _defaults()

    def det(label, f):
        if re.match(r"\s*current location\b", label or "", re.I):
            return str((prof.get("basics") or {}).get("location") or ""), "profile"      # where he IS, on a US form too
        if KN is not None and re.search(r"(mailing|postal|full) address", label or "", re.I):
            got = KN.answer(label, [], employer=employer)
            if got[0]:
                return got                                    # the whole address, not only its first line
        v = _us_answer(label)
        if v:
            return v, "us_presence"
        sd = _self_declared(label, defaults)
        if sd:
            return sd, "candidate.md"
        return _text_answer(label, ats, employer, prof, defaults)
    t0 = time.time()
    router = None
    if INT is not None and os.getenv("JHW_INTENTS", "1") == "1":
        _ask = INT.proxy_ask(PROXY, TOKEN)
        router = lambda flds: INT.route(flds, defaults, _ask, region=os.getenv("JHW_JOB_REGION", ""),  # noqa: E731
                                        pick=FSC.pick_option, log=lambda t: print("[llm_driver] " + t, flush=True),
                                        domain=urllib.parse.urlparse(url or "").netloc.lower())
    table = await FSC.answer_all(fields, det, _llm, facts=facts, job=url, router=router)
    r.setdefault("_schema_answers", {}).update(table)
    if any(f.get("selector") for f in fields):
        # THE FORM'S OWN STABLE NAMES (Lever): Playwright writes every answer directly and reads it back -
        # seconds, no model, no DOM guessing. What did not take is left to the ladder below.
        _host = urllib.parse.urlparse(url or "").netloc.lower()
        took = await FSC.fill_direct(page, fields, table, log=lambda t: print("[llm_driver] " + t, flush=True),
                                     on_refused=(lambda f: INT.demote(_host, f)) if INT is not None else None)
        r.setdefault("actions", []).extend(["fill:schema"] * int(took or 0))     # a form filled before the first step IS filled ('done' needs this)
        print(f"[llm_driver] [schema] {took} field(s) written directly by name", flush=True)
    n_model = sum(1 for v in table.values() if v[1] == "schema-model")
    print(f"[llm_driver] [schema] {fields[0]['source']}: {len(fields)} field(s) published, {len(table) - n_model} answered "
          f"from his facts, {n_model} by ONE model call, {len([f for f in fields if f['type'] != 'file']) - len(table)} left "
          f"({time.time() - t0:.1f}s)", flush=True)


async def _intent_prefill(r: dict, els: list, miss: list, url: str) -> int:
    """EVERY FORM, NOT ONLY THE FOUR THAT PUBLISH A SCHEMA (his blueprint, 2026-12-12): the required+empty
    fields of this page go through intents.route - tier 1 signature cache (0 ms), then ONE Jev call -
    and land in the same table the ladder reads first. Each label is routed once per run; the ladder's
    own widget code (typeahead, react-select, date spinners, read-back) does the typing."""
    if os.getenv("JHW_INTENTS", "1") != "1":
        return 0
    done = r.setdefault("_intent_done", set())
    table = r.setdefault("_schema_answers", {})
    fields = []
    for m, el in _ladder_targets(els, miss):
        lab = (m.get("label") or "").strip()
        if not lab or lab in done or _GENERIC_LBL.match(lab) or _is_pw(el, lab) or FSC.lookup(table, lab)[0]:
            continue
        done.add(lab)
        fields.append({"label": lab, "type": "select" if el.get("opts") else "text",
                       "options": [str(o) for o in (el.get("opts") or []) if str(o).strip()]})
    if not fields:
        return 0
    host = urllib.parse.urlparse(url or "").netloc.lower()
    t0 = time.time()
    got = await asyncio.to_thread(INT.route, fields, _defaults(), INT.proxy_ask(PROXY, TOKEN),
                                  None, os.getenv("JHW_JOB_REGION", ""), FSC.pick_option,
                                  lambda t: print("[llm_driver] " + t, flush=True), host)
    for lab, hit in (got or {}).items():
        table[FSC.norm(lab)] = hit
        r.setdefault("_jev_fields", {})[lab] = hit[0]        # the page's OWN label -> HIS value (PlayJev)
    print(f"[llm_driver] [intents] {len(got or {})} of {len(fields)} field(s) answered from HIS stored answers "
          f"by tier 1 / Jev ({time.time() - t0:.1f}s)", flush=True)
    return len(got or {})


async def _playjev_fill(r: dict, url: str) -> int:
    """PLAYJEV (github.com/filedcom/playjev, MIT, npm @filed/playjev 0.1.0) in the stagehand sidecar:
    Jev picks WHICH control each label is (shadow DOM, iframes, styled radios, custom dropdowns are in its
    evals), Playwright fills it - one round trip for the whole page. The VALUES are ours (his answers).
    Self-declarations never go: their values would travel in PlayJev's request, and the ladder's own
    select code handles them deterministically. All-or-nothing on PlayJev's side, so a label it cannot
    place is dropped and the rest retried ONCE. -> fields PlayJev reports filled (0 on any failure)."""
    # EEO self-declarations stay out (FSC.SELF_DECL - gender, race, veteran, disability ...). A salary is HIS
    # written figure: Jev only places it in the right box, it decides nothing about it.
    _sd = FSC.SELF_DECL if FSC is not None else _SELF_DECL
    pend = {k: v for k, v in (r.get("_jev_fields") or {}).items() if v and not _sd.search(k)}
    r["_jev_fields"] = {}
    if not pend or os.getenv("JHW_PLAYJEV", "1") != "1":
        return 0
    base = os.getenv("JHW_STAGEHAND_URL", "http://127.0.0.1:8081").rstrip("/")
    for attempt in range(2):
        t0 = time.time()
        try:
            async with httpx.AsyncClient(timeout=float(os.getenv("JHW_PLAYJEV_TIMEOUT", "45"))) as c:
                resp = await c.post(base + "/jev/fill", json={"url": url, "fields": pend})
            d = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        except Exception as e:
            print(f"[llm_driver] [playjev] unavailable ({type(e).__name__}) - the ladder fills these", flush=True)
            return 0
        if d.get("success"):
            print(f"[llm_driver] [playjev] {d.get('actions')} field(s) placed by Jev, filled by Playwright, "
                  f"verified p={d.get('verification')} ({time.time() - t0:.1f}s, NO text model)", flush=True)
            r.setdefault("actions", []).extend(["fill:playjev"] * int(d.get("actions") or 0))
            return int(d.get("actions") or 0)
        err = str(d.get("error") or d)[:300]
        m = re.search(r"(?:for field: |confidence for )(.+?)(?: \(| is below|$)", err)
        drop = m.group(1).strip() if m else ""
        print(f"[llm_driver] [playjev] not done: {err[:160]}", flush=True)
        if attempt == 0 and drop and drop in pend and len(pend) > 1:
            pend.pop(drop)                       # the one label it could not place; the ladder gets it
            continue
        return 0
    return 0


async def _jev_next(r: dict, els: list, snap: dict, url: str, ats: str, employer: str, data, step: int,
                    facts: str = ""):
    """-> one action chosen by Jev (jevstep.choose) or None. Values only from HIS answers."""
    if JS is None or INT is None or os.getenv("JHW_JEVSTEP", "1") != "1":
        return None
    prof, defaults, table = _profile(data), _defaults(), r.get("_schema_answers") or {}

    def value_for(el):
        lab = str(el.get("label") or el.get("placeholder") or "").strip()
        if _is_pw(el, lab):
            return _pw_for(snap.get("url") or url) or ""
        if FSC is not None:
            v = FSC.lookup(table, lab)[0]
            if v:
                return v
        try:
            return _text_answer(lab, ats, employer, prof, defaults)[0] or ""
        except Exception:
            return ""
    def write_text(el):
        """jev-ultrafast's text helper for ONE field, through our metered proxy. Never a declaration about
        him, a salary or a password (_model_may_answer is the one owner of that list)."""
        lab = str(el.get("label") or el.get("placeholder") or "").strip()
        if not lab or _is_pw(el, lab) or not _model_may_answer(lab) or _GENERIC_LBL.match(lab):
            return ""
        try:
            with httpx.Client(timeout=float(os.getenv("JHW_TEXT_HELPER_TIMEOUT", "30"))) as c:
                resp = c.post(f"{PROXY}/chat/completions",
                              headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
                              json={"model": os.getenv("JHW_TEXT_HELPER_MODEL", MODEL), "temperature": 0.1,
                                    "messages": [{"role": "system", "content": JS.TEXT_VALUE},
                                                 {"role": "user", "content": json.dumps(JS.field_context(
                                                     goal, el, {"url": snap.get("url") or url, "title": snap.get("title", "")},
                                                     r.get("actions") or [], facts))}]})
                resp.raise_for_status()
                v = JS.parse_text(resp.json()["choices"][0]["message"]["content"])
        except Exception as e:
            print(f"[llm_driver] [jev-step] text helper failed: {type(e).__name__}", flush=True)
            return ""
        if v:
            print(f"[llm_driver] [jev-step] text helper wrote {lab[:40]!r} = {v[:40]!r} (from his facts)", flush=True)
        return v
    goal = ("Complete this job application for the candidate%s: open the application form, fill every "
            "required field, advance page by page, and stop at the review page." % (
                (" (" + str(r.get("_site")) + ")") if r.get("_site") else ""))
    t0 = time.time()
    act = await asyncio.to_thread(JS.choose, goal, {"url": snap.get("url") or url, "title": snap.get("title", "")},
                                  els, r.get("actions") or [], INT.proxy_ask(PROXY, TOKEN), value_for,
                                  lambda t: print("[llm_driver] " + t, flush=True), write_text)
    if act:
        r["_jev_steps"] = r.get("_jev_steps", 0) + 1
        print(f"[llm_driver] [jev-step] {act['action']} i={act.get('i')} ({time.time() - t0:.2f}s, "
              f"{act.get('why')}, NO text model)", flush=True)
    return act


def _text_answer(label: str, ats: str = "", employer: str = "",
                 prof: dict | None = None, defaults: dict | None = None) -> tuple:
    """Rungs 1-4 for a FREE-TEXT field -> (value, via). PURE: no await, no model, no network.

    Pure on purpose -- the `presubmit._decide_from_verdict` lesson -- so the ordering that matters
    most in this file is testable with no browser and no models. `via` is one of
    knowledge / learned / fact / profile / ''.

    RUNG 1 WINS AND THAT IS THE POINT, measured on ashby.json: for
    'Notice period / availability details' the human typed **'one month'**, while
    `essay.deterministic()` sees the word "notice" and answers with a computed **DATE**. Both are
    defensible; only one of them is what he actually put on that form and got through with.
    """
    prof = prof if isinstance(prof, dict) else {}
    defaults = defaults if isinstance(defaults, dict) else {}
    v = _us_answer(label)
    if v:
        return v, "us_presence"                  # a US job: his US company's details win over the EU ones
    v = _place_answer(label, defaults)
    if v:
        return v, "profile"                      # where he lives: candidate.md, never a list's first row
    v = _salary_answer(label, defaults or None)
    if v:
        return v, "profile"                      # his salary: candidate.md beats an older recording (150000)
    if KN is not None:
        try:
            v = KN.answer(label, employer=employer, facts=defaults or None)[0] if defaults else ""
            if v:
                return v, "profile"              # his file, any wording: before a recording made on another form
        except Exception as e:
            print(f"[llm_driver] known answers failed: {type(e).__name__}", flush=True)
    if ST is not None:
        try:
            v = ST.language_answer(label)
            if v:
                return v, "profile"              # his languages: candidate.md (French: None -> "No")
        except Exception:
            pass
    if KB is not None and ats:
        try:
            v = KB.known_value(ats, label) or ""
            if v and not str(v).startswith("<redacted"):
                return str(v), "knowledge"
        except Exception:
            pass
    if LN is not None:
        try:
            v = LN.recall(label, employer=employer) or ""
            if v:
                return str(v), "learned"
        except Exception:
            pass
    if ST is not None:
        try:
            if ST.is_start_date(label):
                # COMPUTED (today + 30), never asked (2026-12-14: "Verfügbar ab" asked ~11 times). AFTER rung 1/2,
                # so what HE typed on this ATS ("one month" for 'Notice period / availability') still wins.
                return ST.start_date().isoformat(), "fact"
        except Exception:
            pass
    if ES is not None:
        try:
            v = ES.deterministic(label, defaults, prof) or ""
            if v:
                return str(v), "fact"
        except Exception:
            pass
    v = _profile_value(label, prof)
    return (v, "profile") if v else ("", "")


def _model_may_answer(label: str) -> bool:
    """False for a DECLARATION ABOUT THE CANDIDATE. PURE.

    Veteran status, disability, race, gender, pronouns, criminal record, clearance, visa status and
    SALARY go to something he WROTE DOWN or to him -- never to a model. Getting one wrong is a
    misrepresentation to an employer, and three models voting on somebody's gender is exactly what
    must never happen. `choose.SENSITIVE` is the ONE owner of that list (greenhouse reaches the same
    regex through `choose.decide`), so this driver cannot develop a second, staler opinion about what
    is sensitive. With choose unavailable the answer is False: refusing to generate is the safe
    direction, and the human rung still runs.
    """
    if CH is None:
        return False
    try:
        return not bool(CH.SENSITIVE.search(label or ""))
    except Exception:
        return False


def _not_the_models(a: str, el: dict | None, label: str, value: str, employer: str = "") -> str:
    """PURE but for his file. The question, when a MODEL is about to answer a declaration (orientation, veteran, race, visa, salary ...) with something
    he never wrote; '' = it may go on. The ladder had this rule, the model's own clicks and choices did not (26 Dec, found by the bench)."""
    el = el or {}
    radio = str(el.get("type") or "").lower() in ("radio", "checkbox")
    if a == "click" and not radio:
        return ""
    q = str(el.get("question") or "") if radio else str(el.get("label") or label or "")
    if not q or len(q) > 400 or _model_may_answer(q):
        return ""
    want = str(el.get("label") or "") if radio else value
    opts = [str(o) for o in el.get("opts") or []] or ([want] if radio else [])
    n = lambda s: re.sub(r"\W+", " ", str(s or "").lower()).strip()  # noqa: E731
    his = [KN.answer(q, opts, employer=employer)[0] if KN is not None else "", _self_declared(q, _defaults()), _us_answer(q), _salary_answer(q, _defaults()) if re.search(r"salary|gehalt|compensation|pay\b", q, re.I) else ""]
    if any(h and (n(h) == n(want) or (len(n(h)) >= 4 and (n(h) in n(want) or n(want) in n(h)))) for h in his):
        return ""
    return q


def _ladder_targets(els: list, miss: list) -> list:
    """The required+empty fields the ladder MAY touch, each paired with its element. PURE.

    FOUR THINGS ARE REFUSED HERE and every one of them is a guard this repo has already paid for:
      * a field ENUM_JS DID NOT INDEX (`i` is None, or no element carries that index). ENUM_JS's
        vis() rejects a bot trap by GEOMETRY and CLIPPING, so requiring membership of its index means
        the ladder can only ever act on a control that predicate approved.
      * a label that ADMITS it is a trap ("this input is for robots only") -- the second barrier.
      * a CHECKBOX or RADIO. The Ashby recording's ticks include 'Man', 'White',
        'Heterosexual / straight' and 'None of the above': EEO SELF-DECLARATIONS. A tick is not a
        value for a driver to infer from a knowledge file, and it is not idempotent either -- a
        second click UNTICKS it, which is why CHECK_JS exists. Consent boxes stay with CHECK_JS.
      * file / hidden / submit / button, which are not answers at all.
    """
    by_i = {e.get("i"): e for e in (els or []) if isinstance(e, dict)}
    out = []
    for m in (miss or []):
        if not isinstance(m, dict):
            continue
        lab = (m.get("label") or "").strip()
        if not lab or _TRAP_RX.search(lab):
            continue
        i = m.get("i")
        if i is None:
            continue
        el = by_i.get(i)
        if not isinstance(el, dict):
            continue
        if _TRAP_RX.search((el.get("label") or "") + " " + (el.get("text") or "")):
            continue
        if str(el.get("type") or "").lower() in ("checkbox", "radio", "file", "hidden",
                                                 "submit", "button", "image", "reset"):
            continue
        out.append((m, el))
        if len(out) >= _LADDER_MAX_PER_PASS:
            break
    return out


def _phone_may_ring(r: dict, label: str, open_fields: int = 1) -> bool:
    """HIS PHONE IS THE LAST RUNG, NOT THE FIRST (2026-12-23). The ladder runs before the models, and its human rung
    blocked for up to 10 minutes on an ordinary question no model had looked at yet. Now a field a model MAY answer
    gets its passes (form agent, Jev, text model) first; only what only he can answer rings at once. PURE."""
    if not _model_may_answer(label):
        return True
    return (r.get("_passes") or {}).get(label, 0) >= max(3, open_fields + 1)


def _budget_asker(r: dict, asker):
    """Wrap `asker` so the counter moves only when a question is REALLY asked.

    A required field on every page must not turn one application into twenty Telegram messages, and
    counting an ask that never happened would silence the rung that matters. Past the cap the
    EXISTING stall path (repeat-breaker -> ask.ask_human) still reaches him, so nothing is lost.
    """
    if asker is None:
        return None

    async def _a(q: str) -> str:
        if r.get("_asked", 0) >= _LADDER_MAX_ASKS:
            print("[llm_driver] [ladder] ask budget spent this run — not asking again here",
                  flush=True)
            return ""
        r["_asked"] = r.get("_asked", 0) + 1
        return await asker(q) or ""
    return _a


async def _ladder_fill(page, r: dict, els: list, miss: list, *, ats: str = "", employer: str = "",
                       facts: str = "", asker=None, step: int = 0, data: dict | None = None) -> int:
    """Answer every required+empty field the ladder can, BEFORE the model is consulted.

    Returns the number of fields that actually TOOK a value -- read back, never assumed. This file
    already records three separate incidents where `page.fill` returned without throwing over a box
    that stayed empty, and one run reported ok=True with the date field blank on screen.

    NOTHING IN HERE MAY ABORT THE RUN. Every rung and every write is guarded: the Alpega crash was a
    single unguarded call that left the driver entirely, so the panel and the human were never
    reached and nine filled fields were reported as one cryptic line.
    """
    if r.get("_ladder_rounds", 0) >= _LADDER_MAX_ROUNDS:
        return 0
    targets = _ladder_targets(els, miss)
    if not targets:
        return 0
    prof, defaults = _profile(data), _defaults()
    ask_fn = _budget_asker(r, asker if asker is not None
                           else (ask.ask_human if ask is not None else None))
    filled = 0
    for m, el in targets:
        lab = (m.get("label") or "").strip()
        # ADDRESS BY THE STABLE SELECTOR FIRST. This pass fills SEVERAL fields between two DOM
        # reads, and React drops data-jhw-idx on re-render -- the defect that made the date field
        # time out four times while plainly visible. ENUM_JS's `css` is #id / [name] / [aria-label] /
        # [placeholder], all of which re-resolve; the index is the fallback, not the handle.
        sel = el.get("css") or (f"[data-jhw-idx='{el.get('i')}']"
                                if el.get("i") is not None else "")
        if not sel:
            continue
        opts = [str(o) for o in (el.get("opts") or []) if str(o).strip()]
        is_select = str(el.get("tag") or "").lower() == "select" or bool(opts)
        is_arr = bool(el.get("arr"))
        value, via = "", ""
        if str(el.get("role") or "") == "combobox" and str(el.get("tag") or "") in ("div", "span"):
            is_arr = True                             # chosen by _typeahead's list branch
            try:
                await page.click(sel, timeout=4000)
                await page.wait_for_timeout(600)
                opts = [str(o) for o in ((await page.evaluate(PICK_JS, {"want": "", "anchor": sel, "first": False, "prefer": []}) or {}).get("options") or [])]
                await page.click(sel, timeout=4000)   # closed again: the choice opens it itself
                opts = [o for o in opts if not re.match(r"\s*-+\s*$", o)]
            except Exception as e:
                print(f"[llm_driver] [ladder] {lab[:40]!r}: its list could not be read ({type(e).__name__})", flush=True)
            if KN is not None and opts:
                kv, kw = KN.answer(lab, opts, employer=employer)
                if kv:
                    r.setdefault("_schema_answers", {})[FSC.norm(lab) if FSC is not None else lab] = (kv, "known:" + kw)
        try:
            us_v = _us_answer(lab) if is_select else ""
            sc_v, sc_via = (FSC.lookup(r.get("_schema_answers") or {}, lab) if FSC is not None else ("", ""))
            again = next((str(e.get('val') or '') for e in els if RETYPE_RX.search(lab) and e is not el and re.search(r'e-?mail', str(e.get('label') or ''), re.I)
                          and not RETYPE_RX.search(str(e.get('label') or '')) and '@' in str(e.get('val') or '')), '')
            if again and len(again) < 40:
                value, via = again, 'the same address as above'      # two boxes, two sources, two addresses: refused (found by the bench, 26 Dec)
            elif sc_v and not _is_pw(el, lab):
                # THE FORM'S OWN SCHEMA ANSWERED IT - once per page, options validated (formschema.py)
                value, via = sc_v, "schema:" + sc_via
            elif us_v:
                # a US job: the closed list gets HIS written US answer (sponsorship No, ...), picked
                # by the same matcher the ladder uses - never the EU defaults, never a model
                value, via = us_v, "us_presence"
            elif is_select and ST is not None and ST.language_answer(lab) and ST.pick_option(ST.language_answer(lab), opts):
                # HIS LANGUAGE LEVEL from candidate.md, matched onto the widget's own options
                # ('Deutschkenntnisse' was asked three times on three Personio forms)
                value, via = ST.pick_option(ST.language_answer(lab), opts), "profile"
            elif is_select and CH is not None:
                # A CLOSED LIST. `choose.decide` runs the SAME ladder and its answer is GUARANTEED
                # to be one of the options we showed it (every layer goes through `_pick`), so a
                # model cannot invent one -- and it takes the panel away from a self-declaration by
                # itself. It also asks HIM with the real options numbered, which is a better
                # question than anything this module could compose.
                real = [o for o in opts if not re.match(
                    r"\s*(select an option|select\.\.\.|select$|--|please select|choose)", o, re.I)]
                got = await CH.decide(lab, real or opts, ats=ats, employer=employer, facts=facts,
                                      defaults=defaults,
                                      asker=ask_fn if _phone_may_ring(r, lab, len(targets)) else None,
                                      log=lambda t: print(f"[llm_driver]{t}", flush=True)) or {}
                value, via = str(got.get("value") or ""), str(got.get("via") or "")
            elif _is_pw(el, lab):
                value, via = _pw_for(getattr(page, "url", "") or ""), "atscreds"
            else:
                value, via = _text_answer(lab, ats, employer, prof, defaults)
                if not value and ES is not None and _model_may_answer(lab):
                    # RUNG 6. Free text written from HIS OWN documents -- CV + cover letter + the
                    # job description -- with essay.verify() refusing an invented employer, a year
                    # his CV does not contain, or a refusal-shaped answer. THIS IS THE ONLY ROUTE TO
                    # A GENERATED ANSWER IN THIS FUNCTION and it sits under `_model_may_answer`, so
                    # a self-declaration is structurally incapable of reaching a model here.
                    if not _JOB_CACHE:
                        try:
                            _JOB_CACHE["job"] = ES.load_job() or {}
                            _JOB_CACHE["cover"] = ES.load_cover() or ""
                        except Exception:
                            _JOB_CACHE["job"], _JOB_CACHE["cover"] = {}, ""
                    got = await ES.write(lab, prof, defaults=defaults,
                                         job=_JOB_CACHE.get("job") or {},
                                         cover=_JOB_CACHE.get("cover") or "",
                                         log=lambda t: print(f"[llm_driver]{t}", flush=True)) or {}
                    value, via = str(got.get("value") or ""), str(got.get("via") or "")
                if not value and ask_fn is not None and _GENERIC_LBL.match(lab.strip()):
                    # NEVER ASK HIM "Q: textbox" (2026-12-11). A label that names the WIDGET, not the
                    # question, cannot be answered by anyone - his reply "what is the question?" was
                    # then typed into the form. The model, which sees the page, gets this field.
                    print(f"[llm_driver] [ladder] {lab!r} names the widget, not a question - not asking him",
                          flush=True)
                elif not value and ask_fn is not None and not _phone_may_ring(r, lab, len(targets)):
                    print(f"[llm_driver] [ladder] {lab[:50]!r}: left to the models first, not to his phone", flush=True)
                elif not value and ask_fn is not None:
                    # RUNG 7. NOTHING COULD ANSWER IT -> ASK, rather than stall or invent. For a
                    # self-declaration this is the ONLY rung left, deliberately.
                    why = ("it is a declaration about you, so I will not answer it for you"
                           if not _model_may_answer(lab) else "none of my own sources covers it")
                    rep = await ask_fn(
                        f"One answer is needed to finish this application ({why}).\n\n"
                        f"Q: {lab}\n\nReply with the answer in your own words.")
                    value, via = str(rep or "").strip(), "human"
                    if _looks_like_instruction(value):
                        # he TOLD the agent something ("use 130k USD and pick the closest band") - that is
                        # an instruction for the model, never text to paste into the box
                        r.setdefault("_ladder_guidance", []).append(f"{lab}: {value}")
                        print(f"[llm_driver] [guidance] for {lab[:40]!r}: {value[:120]!r} - the model acts on it", flush=True)
                        value, via = "", ""
        except Exception as e:
            print(f"[llm_driver] [ladder] {lab[:40]!r}: rung failed ({type(e).__name__}: "
                  f"{str(e)[:70]}) — leaving this field to the model", flush=True)
            continue
        if not value:
            continue
        if ST is not None and not is_select and (ST.is_start_date(lab) or re.search(r"birth|geburt", lab, re.I)):
            # Personio parses only dd.mm.yyyy: '11-01-2027' left the box EMPTY and he was asked again
            value = ST.format_date(str(value), lab, str(el.get("placeholder") or ""))
        # THE REPEAT-BREAKER APPLIES TO THE LADDER TOO. A deterministic answer the page keeps
        # rejecting is not more correct for being deterministic. Same dict and same threshold as the
        # model path, so the PAGE FINGERPRINT that resets the model's counters resets these as well
        # -- an answer refused on page 1 must not block the same question on page 3.
        key = f"ladder|{lab}|{value}"
        r["_seen"][key] = r["_seen"].get(key, 0) + 1
        if r["_seen"][key] >= 3:
            print(f"[llm_driver] [ladder] {lab[:40]!r}: {('***' if _is_pw(el, lab) else value[:24])!r} was refused "
                  f"{r['_seen'][key] - 1}x already — handing this field to the model", flush=True)
            continue
        ok, shown = False, ""
        try:
            if is_arr:
                # A TYPEAHEAD STORES AN ARRAY: typed text can never satisfy it, at any retry count.
                res = await _typeahead(page, sel, value, lab) or {}
                shown = str(res.get("picked") or "")
                ok = bool(res.get("picked"))
                if ok:
                    r["_picked_at"][lab] = step
                    if lab in r["unresolved"]:
                        r["unresolved"].remove(lab)
            elif is_select:
                res = await page.evaluate(SELECT_JS, {"label": lab, "want": value, "css": el.get("css") or ""}) or {}
                shown = str(res.get("picked") or "")
                ok = bool(res.get("ok")) and bool(res.get("verified"))
                if res.get("ok") and not res.get("verified"):
                    print(f"[llm_driver] [ladder] {lab[:40]!r}: the element did NOT KEEP "
                          f"{shown[:24]!r} — React reverted it during the change event; leaving it "
                          f"to the model", flush=True)
            else:
                try:
                    await page.fill(sel, str(value), timeout=6000)
                except Exception:
                    res = await page.evaluate(
                        FILL_JS, {"label": lab, "value": str(value),
                                  "placeholder": el.get("placeholder", "")}) or {}
                    if not res.get("ok"):
                        raise RuntimeError(str(res.get("why") or "fill failed"))
                if re.search(r"date|dd[-/]mm|mm[-/]dd|yyyy",
                             lab + " " + str(el.get("placeholder") or ""), re.I) or (
                        ST is not None and ST.is_start_date(lab)):
                    # THE SAME helpers the model path uses, not a second copy: text first (most ATS
                    # date boxes are plain inputs), then the CALENDAR, because NTT's is a READ-ONLY
                    # react-datepicker that no text path can ever fill. Never Escape on a date
                    # field: it closes the overlay AND reverts the uncommitted value.
                    shown = await _commit_date(page, sel, str(value), lab) or ""
                    if not str(shown).strip():
                        shown = await _pick_date_in_calendar(page, sel, str(value), lab) or ""
                else:
                    shown = await page.evaluate(READ_JS, sel) or ""
                ok = bool(str(shown).strip())
        except Exception as e:
            print(f"[llm_driver] [ladder] {lab[:40]!r}: could not enter it ({type(e).__name__}: "
                  f"{str(e)[:60]}) — the model gets this one", flush=True)
            ok = False
        if not ok:
            print(f"[llm_driver] [ladder] {lab[:40]!r}: had an answer ({via or 'ladder'}) and the "
                  f"field did NOT keep it — NOT counting it as filled", flush=True)
            if lab and lab not in r["unresolved"]:
                r["unresolved"].append(lab)
            continue
        filled += 1
        r["_tried"][lab] = str(value)
        # `fill:` prefix on purpose: `_submit`'s Review branch and the `done` guard both count
        # actions starting with "fill" as EVIDENCE that the form was really filled.
        r["actions"].append(f"fill:{lab[:20]}")
        r.setdefault("_ladder", []).append(f"{lab[:26]}={via or 'ladder'}")
        print(f"[llm_driver] [ladder] {lab[:44]!r} = {('***' if _is_pw(el, lab) else str(shown or value)[:40])!r}   "
              f"(via {via or 'ladder'}, NO model call)", flush=True)
        # LEARN ONLY WHAT A PERSON OR A MODEL PRODUCED, and only through learned.py's own guard
        # (`is_secret` refuses a credential by SHAPE, and it is the one definition of that rule). A
        # value that came from knowledge or the profile is already remembered somewhere better.
        if LN is not None and via in ("human", "documents", "panel", "fact"):
            try:
                # THE REAL SOURCE (2026-12-14): a panel/documents/fact value is a MODEL's or a file's, not his.
                # Stored as 'human' it was synced to his DB and candidate.md as if he had said it.
                LN.remember(lab, str(value), employer=employer, source=("human" if via == "human" else "model:" + via))
            except Exception:
                pass
        try:
            await page.wait_for_timeout(250)
        except Exception:
            pass
    if filled:
        r["_ladder_rounds"] = r.get("_ladder_rounds", 0) + 1
    return filled


async def run(facts: str, resume_path: str = "",
              max_steps: int = int(os.getenv("JHW_STEPS_PER_TRY", "45")),
              url: str = "", data: dict | None = None, asker=None) -> dict:
    r = {"ok": False, "steps": 0, "note": "", "actions": [], "unresolved": [],
         "_tried": {}, "_array_fixed": {}, "_seen": {}, "_picked_at": {}, "_swept": False,
         "_page": None, "_ladder": [], "_ladder_rounds": 0, "_asked": 0, "_title": os.getenv("JHW_JOB_TITLE", "")}
    facts = (facts or "") + _login_rule() + _us_facts()
    # THE PLAN (phase 3) AND THE SITE'S PLAYBOOK: seeded into the table the ladder reads FIRST, so values
    # that were already known (peoplevisor: Jev knew all 10) are typed by the ladder's own widget code and
    # read back - never thrown away and re-derived blind. Every run gets the playbook; an improvement
    # round also gets its plan (JHW_FILL_PLAN).
    if FP is not None:
        try:
            _pl = FP.load(os.getenv("JHW_FILL_PLAN", "")) if os.getenv("JHW_FILL_PLAN") else {}
            _pb = FP.load_playbook(FP.host_of(url))
            _seed = FP.seed(_pl, _pb)
            if _seed:
                r.setdefault("_schema_answers", {}).update(_seed)
                print(f"[llm_driver] [plan] {len(_pl.get('fields') or [])} field(s) from the improvement plan "
                      f"(round {_pl.get('round', '-')}), {len(_pb)} from the {FP.host_of(url)} playbook - the ladder "
                      f"types them first", flush=True)
        except Exception as e:
            print(f"[llm_driver] [plan] could not seed the plan: {type(e).__name__}: {str(e)[:100]}", flush=True)
    pw = await async_playwright().start(); browser = None
    try:
        browser, ctx, page = await _connect(pw)
        await page.bring_to_front()
        # NAVIGATE FIRST. The driver used to inspect whatever tab happened to be open — on a fresh
        # sandbox that is about:blank, so the model correctly reported "no interactive elements"
        # and then said done. The job URL was never passed in at all.
        async def _upload_files():
            """Attach the tailored documents. File inputs are hidden from the LLM on purpose:
            a native file-picker cannot be driven in a container, so Playwright sets them directly.
            Phenom renders TWO inputs on step 1 - resume first, cover letter second (see
            userdata/skills/ats-phenom/SKILL.md), so DOM order is the mapping."""
            import os as _os
            outd = _os.getenv("JHW_OUT", "/agent/out")
            wanted = [p_ for p_ in (_os.path.join(outd, "resume.pdf"),
                                    _os.path.join(outd, "cover_letter.pdf")) if _os.path.isfile(p_)]
            if not wanted:
                return 0
            done = 0
            # WHICH DOCUMENT GOES IN WHICH BOX is read from the box's own question ("Résumé" /
            # "Cover letter"), not from DOM order: once one is attached some ATS replace that input
            # with a file chip, and "the first input" becomes the cover-letter box.
            by_kind = {"resume": next((p_ for p_ in wanted if "resume" in _os.path.basename(p_)), ""),
                       "cover": next((p_ for p_ in wanted if "cover" in _os.path.basename(p_)), "")}
            import onefile as ONE
            if by_kind["resume"] and by_kind["cover"] and await page.locator('input[type="file"]').count():
                by_kind["resume"], by_kind["cover"] = await ONE.choose(page, by_kind["resume"], by_kind["cover"],
                                                                       log=lambda t: print("[llm_driver] " + t, flush=True))
            att = r.setdefault("_attached", {})
            try:
                inputs = page.locator('input[type="file"]')
                n = await inputs.count()
                for k in range(n):
                    try:
                        inp = inputs.nth(k)
                        if await inp.evaluate("e => (e.files && e.files.length) || 0"):
                            continue
                        if await inp.evaluate("e => !!(e.closest && e.closest('[class*=autofill]'))"):
                            # "AUTOFILL FROM RESUME" IS NOT THE RESUME BOX (2026-12-25, Ashby): it rewrote what we had typed,
                            # and the required Resume box below stayed empty because "the resume was attached"
                            continue
                        ctx = (await inp.evaluate(
                            # the nearest ancestor that NAMES a document (measured on Rippling: the
                            # first texts up are "Drop or select (.doc / .docx / .pdf)" for both boxes)
                            "e => { let u = e; for (let i = 0; i < 10 && u; i++) { u = u.parentElement;"
                            " const t = (u && u.innerText || '').trim();"
                            " if (/r[\u00e9e]sum[\u00e9e]|\\bcv\\b|cover|letter|anschreiben|lebenslauf|motivation/i.test(t))"
                            " return t.slice(0, 80); } return ''; }") or "").lower()
                        # the FIRST line that names a document decides ("Cover letter\nTotal 0 file..."
                        # vs "...The résumé will be parsed")
                        # A BOX FOR ANOTHER DOCUMENT (2026-12-12: 'Arbeitszeugnis' on Personio). Its own
                        # words name a kind -> his stored document of that kind, never the resume.
                        _box = ""
                        try:
                            _box = await inp.evaluate(BOX_LABEL_JS) or ""
                        except Exception:
                            pass
                        if DOCS and DOCS.kinds_of(_box):
                            _doc = DOCS.pick(_box)
                            if _doc and not att.get(page.url + "|doc|" + _doc):
                                await inp.set_input_files(_doc)
                                att[page.url + "|doc|" + _doc] = True
                                print(f"[llm_driver] attached HIS {sorted(DOCS.kinds_of(_box))[0]} document "
                                      f"{_os.path.basename(_doc)} to {_box[:50]!r} (from his Telegram files)", flush=True)
                                done += 1
                                await page.wait_for_timeout(1500)
                            elif not _doc:
                                print(f"[llm_driver] upload box {_box[:50]!r} wants a "
                                      f"{'/'.join(sorted(DOCS.kinds_of(_box)))} document - none stored yet", flush=True)
                            continue
                        kind = "cover" if re.match(r"\s*(cover|anschreiben|motivation|lettre)", ctx) else "resume"
                        if kind == "resume" and not by_kind["resume"] and by_kind["cover"]:
                            continue
                        path_ = by_kind.get(kind) or ""
                        if not path_ or att.get(page.url + "|" + kind):
                            continue
                        await inp.set_input_files(path_)
                        att[page.url + "|" + kind] = True
                        print(f"[llm_driver] attached {_os.path.basename(path_)} to the {kind} box", flush=True)
                        done += 1
                        await page.wait_for_timeout(1500)
                        # A SITE THAT FILLS THE FORM FROM THE CV REDRAWS IT: what is typed before that is lost (Paylocity)
                        try:
                            await page.wait_for_load_state("networkidle", timeout=12000)
                        except Exception:
                            pass
                        # LEVER READS THE CV AND THEN WRITES INTO THE FORM ("Current location: Burlington, VT"): wait until it is done
                        for _ in range(20):
                            if not await page.evaluate("() => { const e = document.querySelector('.resume-upload-working'); return !!e && e.offsetParent !== null; }"):
                                break
                            await page.wait_for_timeout(1000)
                    except Exception as e:
                        print(f"[llm_driver] upload #{k} failed: {repr(e)[:90]}", flush=True)
            except Exception as e:
                print(f"[llm_driver] no file inputs found: {repr(e)[:90]}", flush=True)
            return done

        _here = urllib.parse.urlparse(getattr(page, "url", "") or "")
        _want = urllib.parse.urlparse(url or "")
        if url and os.getenv("JHW_RESUME_TAB") == "1" and _here.netloc and _here.netloc == _want.netloc:
            # CONTINUATION (2026-12-12): the form is still open, half filled. Reloading it would throw away
            # everything that took - carry on from the page as it stands.
            print(f"[llm_driver] continuing on the open form {page.url[:90]} (no reload)", flush=True)
            url = ""
        if url:
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=45000)
                await page.wait_for_timeout(1500)
                # Cookie banners and chat widgets sit ON TOP of the form and swallow clicks.
                # Best-effort, never fatal.
                for sel in ("#onetrust-accept-btn-handler",
                            "button#truste-consent-button",
                            "button:has-text('Accept All')",
                            "button:has-text('Accept all')",
                            "button:has-text('Alle akzeptieren')",
                            "[aria-label='Close'][class*='chat']",
                            "button[aria-label*='lose chat']"):
                    try:
                        el = page.locator(sel).first
                        if await el.count() and await el.is_visible():
                            await el.click(timeout=2500)
                            print(f"[llm_driver] dismissed overlay: {sel}", flush=True)
                            await page.wait_for_timeout(600)
                    except Exception:
                        pass
                print(f"[llm_driver] navigated to {url[:90]}", flush=True)
                up = await _upload_files()
                if up:
                    r["actions"].append(f"upload:{up}")
            except Exception as e:
                r["note"] = f"goto failed: {e}"
                return r
        for step in range(max_steps):
            r["steps"] = step + 1
            for g_ in _take_guidance():
                facts += ("\n(INSTRUCTION FROM THE CANDIDATE, sent just now in Telegram - it OVERRIDES "
                          "anything above that conflicts with it, except that you never invent a password "
                          "or a self-declaration: %s)" % g_)
                r["_guided"] = g_
                print(f"[llm_driver] [guidance] from him: {g_[:160]!r}", flush=True)
            await page.wait_for_timeout(1200)
            # A click that navigates destroys the JS execution context, so the NEXT evaluate
            # throws "Execution context was destroyed". That is expected Playwright behaviour on
            # a multi-step form - wait for the new document and retry instead of aborting the run.
            snap = None
            for attempt in range(3):
                try:
                    snap = await page.evaluate(ENUM_JS)
                    break
                except Exception as e:
                    msg = str(e)
                    if "Execution context was destroyed" in msg or "navigating" in msg.lower():
                        try:
                            await page.wait_for_load_state("domcontentloaded", timeout=20000)
                        except Exception:
                            pass
                        await page.wait_for_timeout(1200)
                        print(f"[llm_driver] page navigated — re-reading the DOM "
                              f"(attempt {attempt + 2})", flush=True)
                        continue
                    r["note"] = f"enumerate failed: {e}"
                    snap = None
                    break
            if snap is None:
                if not r["note"]:
                    r["note"] = "could not read the page after navigation"
                print(f"[llm_driver] EXIT step {step + 1}: {r[chr(39)+chr(110)+chr(111)+chr(116)+chr(101)+chr(39)] or chr(39)+chr(39)}", flush=True)
                break
            if not r.get("_google") and await GI.offered(page):
                # HIS GOOGLE SESSION FIRST (his words, 26 Dec), once per run; the e-mail and his ATS password are the way when it is not there
                r["_google"] = (await GI.enter(page, _login_mails(), log=lambda t: print("[llm_driver] " + t, flush=True)))[1]
                r["actions"].append("google:" + r["_google"][:40])
                continue
            if EXT_PAGE_RX.search(str(snap.get("url") or "")):
                r["note"] = "external_auth_required: the site sent the application to %s" % urllib.parse.urlparse(snap["url"]).netloc
                print(f"[llm_driver] GAVE UP: {r['note']}", flush=True)
                break
            _all = snap.get("els", []) or []
            els = own_controls(_all)
            if len(els) < len(_all):
                snap = dict(snap, els=els)
                if not r.get("_third"):
                    r["_third"] = True
                    print(f"[llm_driver] left out {len(_all) - len(els)} other-company sign-in button(s) (Indeed / SEEK / LinkedIn / Google)", flush=True)
            if r.get("_still", 0) == STILL_N - 1:               # the last look before a dead end
                await _say_account_page(page, els)
            _pp = page_print(snap)
            r["_still"] = r.get("_still", 0) + 1 if _pp == r.get("_pprint") else 0
            r["_pprint"] = _pp
            if r["_still"] >= STILL_N:
                r["note"] = f"dead end: {STILL_N} steps in a row changed nothing on the page"
                print(f"[llm_driver] GAVE UP: {r['note']} on {str(snap.get('url') or url)[:90]}", flush=True)
                break
            # A click on Next destroys and rebuilds the page. Reading it 1.2s later can return an
            # almost EMPTY dom - and an empty page looks exactly like a finished one: no errors,
            # no missing fields, nothing to do. That is how the run reported ok=True with page 2
            # completely blank. Wait for the page to come back before asking anything.
            if len(els) < 8 and sum(1 for e in els if e.get("tag") in ("input", "textarea", "select") and e.get("type") not in ("submit", "button", "search")) < 3:
                # (a short form IS a form: five controls with three fields waited 20 seconds "still rendering")
                if r.get("_thin", 0) < 4:
                    r["_thin"] = r.get("_thin", 0) + 1
                    print(f"[llm_driver] page has only {len(els)} interactive element(s) - it is "
                          f"still rendering; waiting ({r['_thin']}/4)", flush=True)
                    try:
                        await page.wait_for_load_state("networkidle", timeout=8000)
                    except Exception:
                        pass
                    await page.wait_for_timeout(1500)
                    continue
                # THE WAITS ARE EXHAUSTED AND THE DOM STILL SHOWS NOTHING. Iterating on the same
                # reader again is what the operator correctly called madness -- so CHANGE THE SENSE:
                # screenshot the page and ask a vision model what a human would see. It shares none
                # of ENUM_JS's assumptions, so a DOM-layer defect (one aria-hidden line blinded this
                # very driver for a day) cannot blind it too. Labels only, resolved through
                # Playwright's accessible-name lookup; a control it imagines cannot resolve.
                try:
                    import vision as VIS
                    vz = await VIS.read(page, log=lambda m: print(f"[llm_driver]{m}", flush=True))
                    if (vz.get("controls") or []):
                        print(f"[llm_driver] VISION sees {len(vz['controls'])} control(s) the DOM "
                              f"reader could not — writing evidence and using them", flush=True)
                        await VIS.dump(page, "llmdriver-thin",
                                       {"dom_els": len(els),
                                        "vision": [c.get("label") for c in vz["controls"]]},
                                       log=lambda m: print(f"[llm_driver]{m}", flush=True))
                        # `css` is load-bearing: the executor builds [data-jhw-idx='i'] and the
                        # stale-index fallback reads `_css`. Without it every post-vision action
                        # targeted nothing (audited 2026-08-16).
                        els = [{"i": c["i"], "tag": c["kind"], "label": c["label"],
                                "css": c.get("css") or f"[data-jhw-idx='{c['i']}']",
                                "val": c.get("value") or "", "seen_by": "vision"}
                               for c in vz["controls"]]
                        snap = dict(snap or {}, els=els)
                    else:
                        await VIS.dump(page, "llmdriver-blind", {"dom_els": len(els)},
                                       log=lambda m: print(f"[llm_driver]{m}", flush=True))
                except Exception as e:
                    print(f"[llm_driver] vision fallback unavailable ({type(e).__name__})",
                          flush=True)
            else:
                r["_thin"] = 0
            miss = list(snap.get("missing") or [])
            # THE COUNTRY OF A US FORM (2026-12-25): the site read the CV and set "Germany" beside a US address. Corrected, twice at most.
            if KN is not None and os.getenv("JHW_JOB_REGION", "").upper() in ("US", "IL") and r.get("_country_fixed", 0) < 2:
                for e_ in els:
                    if e_.get("shown") and re.match(r"\s*country\b", str(e_.get("label") or ""), re.I) and not any(m_.get("i") == e_.get("i") for m_ in miss):
                        c_ = KN.answer("Country", [], employer="")[0]
                        if c_ and KN.norm(c_) != KN.norm(e_["shown"]):
                            r["_country_fixed"] = r.get("_country_fixed", 0) + 1
                            miss.append({"i": e_.get("i"), "label": e_.get("label"), "type": "text"})
                            print(f"[llm_driver] the form says {e_['shown']!r} as country, this job needs {c_!r} - changing it", flush=True)
            # THE DRIVER ALREADY KNOWS. It printed `still required+empty: [5 fields]` and submitted
            # anyway. My first guard re-derived the list from ENUM_JS with an ASSUMED return shape,
            # found nothing, and never fired — the 21st assumed shape in this workstream. Use the
            # list that is demonstrably right, recorded on the run dict where _submit can see it.
            r["_missing"] = [m.get("label") for m in miss
                             if isinstance(m, dict) and m.get("label")]
            errs = real_errors(snap.get("errors") or [], lambda: _pw_for(getattr(page, "url", "") or ""))   # [{msg,label,css,i,arr,val}, ...]
            emsg = [e.get("msg") if isinstance(e, dict) else str(e) for e in errs]
            if snap.get("review") or r.pop("_ready", False):
                # Same evidence rule as "done": landing on something that LOOKS like a review
                # page without having filled anything means we never started. The NTT job page
                # itself matched this on step 0 (filled=[], "reached Review") - a false success.
                # EVIDENCE = FILLED FIELDS, not clicks. A click alone proved nothing: the
                # detector fired on the NTT job page and one "click:3" was accepted as a
                # completed application. Only a real fill counts, at any step.
                if emsg:
                    print(f"[llm_driver] 'review' claimed while the page still errors {emsg[:3]} "
                          "- continuing", flush=True)
                    facts += f"\n(The page still shows: {emsg[:3]}. Fix it.)"
                    continue
                filled = [x for x in r["actions"] if x.startswith("fill")]
                if not filled:
                    print("[llm_driver] 'review' matched but NOTHING has been filled yet "
                          "- ignoring it and continuing to drive the form", flush=True)
                elif r["_missing"] and r.get("_review_blank", 0) < 3:
                    # REQUIRED BOXES ARE STILL EMPTY: fill them, do not stop here (2026-12-25: the page dropped 3 values and
                    # the run ended "reached Review" with everything known)
                    r["_review_blank"] = r.get("_review_blank", 0) + 1
                    print(f"[llm_driver] the page shows Submit but {len(r['_missing'])} required field(s) are empty "
                          f"- filling them again ({r['_review_blank']}/3)", flush=True)
                else:
                    done_ok = await _submit(page, r)
                    if not done_ok and r.get("_site_refused") and r.get("_refusals", 0) < 2:
                        # THE SITE NAMED WHAT IS MISSING - go back and fill it (twice at most), never "DONE".
                        r["_refusals"] = r.get("_refusals", 0) + 1
                        _miss_ = r.pop("_site_refused")
                        facts += (f"\n(You pressed Submit but THE SITE REFUSED IT - these required fields are still empty: "
                                  f"{_miss_}. Fill every one of them from the facts, then submit again.)")
                        r["actions"].append("site_refused")
                        continue
                    r["ok"] = True
                    r["note"] = ("SUBMITTED after %d field(s) filled" % len(filled)) if done_ok \
                        else ("reached Review after %d field(s) filled (not submitted)"
                              % len(filled))
                    break
            # PAGE IDENTITY. Without it the key for `click Next` was identical on every step of
            # the form, so the two legitimate Next clicks on page 1 used up the budget and page
            # 2's Next was BLOCKED before it had been clicked even once. A new page is a fresh
            # start: new counters, and its own sweep.
            pkey = ((snap.get("url") or "")[:160] + "|" + str(len(els)) + "|"
                    + str((els[0].get("label") or els[0].get("text") or "") if els else ""))
            if pkey != r.get("_page"):
                if r.get("_page") is not None:
                    print(f"[llm_driver] --- new page ({len(els)} elements) - repeat counters "
                          "reset", flush=True)
                r["_page"] = pkey
                r["_seen"] = {}
                r["_swept"] = False
                # THE FORM IS OFTEN BEHIND "Apply" (2026-12-11, Rippling): the documents were only
                # attached right after the first navigation, when the job page had no file input yet,
                # so the application went out without his tailored resume and cover letter.
                up = await _upload_files()
                if up:
                    r["actions"].append(f"upload:{up}")
                # DOCTRINE REWRITTEN 2026-12-11 (class 15). It was: a "which US state do you reside in"
                # box STOPS the application as not eligible (he lives in Europe). His decision: answer it
                # with his US company's state (candidate.md us_residence_answer) - the cover letter tells
                # the employer plainly that he works from Europe on a B2B contract through that company.
            recent = r["actions"][-8:]
            if emsg:
                print(f"[llm_driver] page errors: "
                      f"{[(e.get('label') or '?') + ' -> ' + e.get('msg') for e in errs if isinstance(e, dict)][:4]}",
                      flush=True)

            # ---------------------------------------------------------------- deterministic repair
            # "should be array" = a TYPEAHEAD holding typed TEXT instead of a SELECTED suggestion.
            # We now know WHICH field it is (ENUM_JS ties each message to its owner), so repair it
            # ourselves instead of asking the model to guess. Guessing cost 27 wasted steps on NTT:
            # it "fixed" Country/Region Code (a native select that was already correct) 8 times
            # while the real offender was State/Province/Region.
            # Stale entries made 'done' impossible: 'Hesse' (a suggestion ROW the model clicked)
            # and a field that had long since been fixed both sat in unresolved forever.
            r["unresolved"] = [u for u in r["unresolved"]
                               if any((e.get("label") if isinstance(e, dict) else "") == u for e in errs)
                               or any(m.get("label") == u for m in miss)]
            repaired = False
            for e in errs:
                if not isinstance(e, dict):
                    continue
                if e.get("summary") or not e.get("label"):
                    continue
                if "should be" not in (e.get("msg") or "").lower():
                    continue
                # The site revalidates a tick AFTER the suggestion is clicked, so the error is
                # still on the page for one read. Repairing on that read CLEARED the field we
                # had just filled correctly - twice, in the last run. Give it one round.
                if step - r["_picked_at"].get(e.get("label") or "", -9) <= 1:
                    print(f"[llm_driver] (error on {e.get('label')!r} is stale - just picked it; "
                          "letting the page revalidate)", flush=True)
                    await page.wait_for_timeout(900)
                    continue
                css = e.get("css") or (f"[data-jhw-idx='{e['i']}']" if e.get("i") is not None else "")
                lbl = e.get("label") or ""
                if not css or e.get("tag") == "select":
                    continue
                if r["_array_fixed"].get(lbl, 0) >= 3:
                    continue
                want = (r["_tried"].get(lbl) or e.get("val") or "").strip()
                if not want:
                    continue
                r["_array_fixed"][lbl] = r["_array_fixed"].get(lbl, 0) + 1
                print(f"[llm_driver] auto-repair: {lbl!r} is array-typed and holds typed text "
                      f"{want!r} -> re-doing it as a typeahead", flush=True)
                res = await _typeahead(page, css, want, lbl)
                r["actions"].append(f"typeahead:{lbl[:20]}")
                if res.get("picked"):
                    repaired = True
                    r["_picked_at"][lbl] = step
                    if lbl in r["unresolved"]:
                        r["unresolved"].remove(lbl)
                    if str(res["picked"]).strip().lower() != want.strip().lower():
                        r.setdefault("warnings", []).append(
                            f"{lbl}: wanted {want!r}, site offered {res['picked']!r}")
                elif lbl not in r["unresolved"]:
                    r["unresolved"].append(lbl)
            if repaired:
                continue          # re-read the page; the error list should have shrunk

            # A typeahead that still errors is NOT "filled", however much text sits in it.
            for e in errs:
                if isinstance(e, dict) and e.get("label") and not e.get("summary") and \
                        not any(m.get("label") == e["label"] for m in miss):
                    miss.append({"i": e.get("i"), "label": e["label"], "type": "typeahead"})
            if miss:
                print(f"[llm_driver] still required+empty: "
                      f"{[m.get('label') for m in miss][:6]}", flush=True)

            # ─────────────────────────────────────── THE LADDER RUNS BEFORE THE MODEL, EVERY STEP
            # THE GAP THIS CLOSES, measured on Ashby (jobs.ashbyhq.com/n8n, 2026-08-17): the
            # operator recorded that exact form, `python jhw.py apply` compiled it to
            # flows/knowledge/ashby.json, and this driver never opened the file. It asked a MODEL
            # for 'Notice period / availability details' (recorded: 'one month'), for the expected
            # salary (recorded: '150000') and for an enterprise-deal story he had already written
            # out in full -- then filled ONE field of fourteen in 170 seconds and pressed Submit.
            # A value a human has already typed on this ATS is not a question.
            _ats = _ats_name(snap.get("url") or url)
            _emp = _employer(snap.get("url") or url)
            if r.get("_ats") != _ats:
                r["_ats"] = _ats
                _kb = (KB.load(_ats) if KB is not None else {}) or {}
                print(f"[llm_driver] ATS = {_ats!r}, employer = {_emp!r} — knowledge: "
                      f"{len(_kb.get('fields') or {})} recorded field(s), "
                      f"{len(_kb.get('choices') or {})} recorded choice(s)", flush=True)
            _surl = (snap.get("url") or url or "").split("#")[0]
            if FSC is not None and r.get("_schema_url") != _surl:
                r["_schema_url"] = _surl
                await _schema_prefill(page, r, _surl, _ats, _emp, facts, data)
            # RADIO GROUPS, WITH THEIR QUESTION (2026-12-23): "Have you worked here? Yes / No" is his file's to
            # answer, not the model's and not his phone's. Only an unanswered group is touched, read back in JS.
            if KN is not None and r.get("_radios_at") != (pkey, len(miss)):
                r["_radios_at"] = (pkey, len(miss))
                _rad = await KN.fill_radios(page, employer=_emp, log=lambda t: print("[llm_driver] " + t, flush=True))
                if _rad:
                    r["actions"] += ["fill:radio"] * _rad
                    await page.wait_for_timeout(300)
                    continue                     # an answer can reveal or clear a field: read the page again
            # A PLAIN FORM IN ONE PASS (flows/quickfill.py): every field his file answers, required or not, before any model
            if r.get("_quick") != (_surl, len(els)):
                r["_quick"] = (_surl, len(els))
                _qf = await QF.fill(page, employer=_emp, log=lambda t: print("[llm_driver] " + t, flush=True))
                r["_quick_open"] = _qf["open"] if _qf["fields"] >= 3 else None
                if _qf["filled"]:
                    r["actions"] += ["fill:quick"] * _qf["filled"]
                    await page.wait_for_timeout(300)
                    continue
            if not miss and not emsg and any(x.startswith("fill") for x in r["actions"]):
                _g = await QF.gate(page, CF.SUBMIT_WORDS if CF else "submit|absenden")
                if _g.get("grey") and _g.get("check") and not _g.get("passed"):
                    if not AUTOSUBMIT:
                        r["ok"], r["note"] = True, "filled in; the human check and Submit are left to you"
                        break
                    if not await _hold_for_check(page, r, _g):
                        r["note"] = "filled in completely; Submit stays locked until the human check is ticked"
                        break
                    r["_ready"] = True
                    continue
                if _g.get("submit") and not _g.get("grey") and r.get("_quick_open") is not None and not r.get("_readied"):
                    r["_ready"] = r["_readied"] = True           # nothing is open and Submit is live: no model has to say so
                    continue
            if miss and INT is not None and FSC is not None:
                await _intent_prefill(r, els, miss, _surl)
                if await _playjev_fill(r, _surl):
                    await page.wait_for_timeout(500)
                    continue                     # re-read: what PlayJev filled is no longer required+empty
            if miss:
                _got = await _ladder_fill(page, r, els, miss, ats=_ats, employer=_emp,
                                          facts=facts, asker=asker, step=step, data=data)
                for g_ in r.pop("_ladder_guidance", []) or []:
                    facts += "\n(INSTRUCTION FROM THE CANDIDATE about the field %s)" % g_
                    r["_guided"] = g_
                if _got:
                    # RE-READ THE PAGE RATHER THAN SPEND A MODEL CALL. Answering a field can reveal
                    # a new required one, and the fresh snapshot is what the next pass needs anyway.
                    print(f"[llm_driver] the ladder answered {_got} field(s) with NO model call "
                          f"({len(r.get('_ladder') or [])} this run) — re-reading the page",
                          flush=True)
                    await page.wait_for_timeout(700)
                    continue
            msg = [{"role": "system", "content": SYS},
                   {"role": "user", "content":
                    f"FACTS:\n{facts}\n\n"
                    f"VALIDATION ERRORS, EACH WITH THE FIELD IT BELONGS TO (fix these FIRST; "
                    f"do NOT touch any other field because of them):\n{json.dumps(errs)[:1200]}\n\n"
                    f"REQUIRED FIELDS STILL EMPTY (fill EVERY one before any Next/Submit):\n"
                    f"{json.dumps(miss)[:1500]}\n\n"
                    f"ACTIONS YOU ALREADY TOOK (do NOT repeat one that did not change anything):\n"
                    f"{json.dumps(recent)}\n\n"
                    f"ELEMENTS:\n{json.dumps(els)[:7000]}\n\nNext action?"}]
            # JEV PICKS THE STEP FIRST (jevstep.py, jev-ultrafast's policy): one ~0.1-0.5 s call over the same
            # numbered elements; it abstains when unsure or when a value would have to be WRITTEN, and
            # only then is the text model asked. Everything below (repeat-breaker, guards) is unchanged.
            # THE FORM AGENT GOES FIRST when two or more required fields are still open after everything
            # deterministic: one picture, one plan, executed below like any other action (formagent.py).
            act = None
            for m_ in miss:                      # one more model pass for every field still open (_phone_may_ring)
                _ps = r.setdefault("_passes", {})
                _ps[(m_.get("label") or "").strip()] = _ps.get((m_.get("label") or "").strip(), 0) + 1
            if FA is not None:
                _q = r.setdefault("_fa_queue", [])
                if r.get("_fa_url") != _surl:
                    r["_fa_url"], _q[:] = _surl, []        # a plan belongs to the page it was made for
                act = FA.next_action(_q, els)
                if act is None and miss:
                    _q[:] = await FA.plan(page, r, els, miss, facts, url=snap.get("url") or url, errors=errs,
                                          known=(lambda lb, op: KN.answer(lb, op, employer=_emp)[0]) if KN is not None else None,
                                          log=lambda t: print("[llm_driver] " + t, flush=True))
                    act = FA.next_action(_q, els)
            if act is None:
                act = await _jev_next(r, els, snap, url, _ats, _emp, data, step, facts)
            try:
                act = act or _parse(await _llm(msg))
            except Exception as e:
                r["note"] = f"llm error: {_errname(e)}"
                print(f"[llm_driver] EXIT step {step + 1}: every model failed, last: {_errname(e)}", flush=True)
                break
            a = (act.get("action") or "").lower()
            r["actions"].append(a + (f":{act.get('i')}" if "i" in act else ""))
            # OBSERVABILITY: 25 steps used to run in total silence. One line per step, with the
            # element's own label, so the run can be followed live and diffed afterwards.
            _lbl, _e = "", None
            try:
                _e = next((e for e in els if e.get("i") == act.get("i")), None)
                if _e:
                    _lbl = (_e.get("label") or _e.get("text") or _e.get("type") or "")[:44]
            except Exception:
                pass
            if a == "fill" and _is_pw(_e, _lbl):
                # the model asked to type a password: the value is REPLACED by atscreds' own
                act["value"] = _pw_for(getattr(page, "url", "") or "") or act.get("value", "")
                _val = "***"
            else:
                _val = str(act.get("value", ""))[:40]
            print(f"[llm_driver] step {step + 1:>2}/{max_steps} {a:<6} "
                  f"i={act.get('i')} {_lbl!r}"
                  + (f" = {_val!r}" if _val else "")
                  + (f"  why={str(act.get('why'))[:60]!r}" if act.get("why") else ""),
                  flush=True)
            obs_evt = {"evt": "driver_step", "step": step + 1, "action": a, "i": act.get("i"),
                       "label": _lbl, "url": snap.get("url", "")[:120]}
            try:
                print(json.dumps(obs_evt), flush=True)     # structured -> promtail -> Loki
            except Exception:
                pass
            if r.get("_guided") and ask is not None:
                # tell him what it did with what he said - a conversation, not a black hole
                try:
                    await ask.notify("🤖 Following your instruction (%s): %s %s%s" % (
                        r["_guided"][:80], a or "-", repr(_lbl)[:60],
                        (" - " + str(act.get("why"))[:160]) if act.get("why") else ""))
                except Exception as e:
                    print(f"[llm_driver] [guidance] could not report back: {type(e).__name__}", flush=True)
                r["_guided"] = ""
            # REPEAT-BREAKER. On NTT the model executed the IDENTICAL action
            # (select Country/Region Code = Germany) six times, and clicked Next seven times,
            # while the error set never changed once. An action that does not change the page is
            # not a strategy, it is a loop - so we refuse to run it a third time and say why.
            if a in ("fill", "select", "pick", "click"):
                key = f"{a}|{_lbl}|{_val}|{'|'.join(sorted(set(emsg)))}"
                r["_seen"][key] = r["_seen"].get(key, 0) + 1
                if r["_seen"][key] >= 3:
                    print(f"[llm_driver]      -> BLOCKED: {a} {_lbl!r} already tried "
                          f"{r['_seen'][key] - 1}x with no change on the page", flush=True)
                    facts += (f"\n(BANNED: {a} on {_lbl!r} with value {_val!r} - you have done it "
                              f"{r['_seen'][key] - 1} times and the page did not change. It is NOT "
                              "the cause of the error. Do something DIFFERENT or use ask.)")
                    r["actions"].append("blocked_repeat")
                    # An unanswered dropdown further down the form is usually what is really
                    # holding Next. Answer every leftover before bothering the human.
                    if not r["_swept"]:
                        r["_swept"] = True
                        got = await page.evaluate(SWEEP_JS, SELECT_DEFAULTS) or []
                        for g in got:
                            print(f"[llm_driver]      -> swept: {g['label'][:44]!r} = "
                                  f"{g['picked']!r}"
                                  + ("  (from your standing answers)" if g.get("guided") else
                                     "  (first option - it does not matter)")
                                  + ("" if g.get("verified") else "  [DID NOT STICK]"), flush=True)
                        if got:
                            facts += (f"\n(I answered the leftover dropdowns for you: "
                                      f"{[(g['label'][:28], g['picked']) for g in got]}.)")
                            await page.wait_for_timeout(800)
                            continue
                    # NEVER stop on a stall. The human is one Telegram message away.
                    if r["_seen"][key] >= STUCK_N and os.getenv("JHW_AUTOPILOT", "") == "1" and (FA is None or r.get("_fa_stuck")):
                        # UNATTENDED: a page that will not move is parked with its reason, never a message to him
                        r["note"] = f"stuck on {_lbl!r}: refused {r['_seen'][key] - 1} times"
                        await _say_account_page(page, els)
                        print(f"[llm_driver] GAVE UP: {r['note']} on {(snap.get('url') or url)[:90]}", flush=True)
                        break
                    if r["_seen"][key] >= STUCK_N:
                        # LOOK BEFORE ASKING (2026-12-23): the form agent sees the page once more, with the site's
                        # complaint in front of it, before his phone rings about a stuck form.
                        if FA is not None and not r.get("_fa_stuck"):
                            r["_fa_stuck"] = True
                            _plan = await FA.plan(page, r, els, miss, facts, url=(snap.get("url") or url) + "?stuck", errors=errs,
                                                  known=(lambda lb, op: KN.answer(lb, op, employer=_emp)[0]) if KN is not None else None,
                                                  log=lambda t: print("[llm_driver] " + t, flush=True), force=True)
                            if _plan:
                                r["_fa_queue"], r["_seen"][key] = _plan, 0
                                continue
                        if ask:
                            q = (f"I'm stuck on the {r.get('_site', 'application')} form.\n"
                                 f"Action '{a}' on '{_lbl}'"
                                 + (f" = '{_val}'" if _val else "")
                                 + f" has been refused {r['_seen'][key] - 1} times.\n"
                                 f"The page still says: {sorted(set(emsg))[:3]}\n\n"
                                 "What should I do? (tell me the value to use, or 'skip', "
                                 "or 'stop' to end the run)")
                            print("[llm_driver] stuck -> asking you on Telegram (the run keeps "
                                  "waiting, it does NOT stop)", flush=True)
                            reply = (await ask.ask_human(q)) or ""
                            if reply.strip().lower().startswith("stop"):
                                r["note"] = "you asked me to stop"
                                print(f"[llm_driver] EXIT: {r['note']}", flush=True)
                                break
                            facts += f"\n(GUIDANCE FROM THE CANDIDATE: {reply})"
                            r["_seen"][key] = 0        # your answer earns a clean slate
                            r["_swept"] = False
                            continue
                        r["note"] = f"stuck on {_lbl!r} and no Telegram channel to ask on"
                        print(f"[llm_driver] EXIT: {r['note']}", flush=True)
                        break
                    continue
            if a in ("fill", "pick", "select", "click"):
                _no = _not_the_models(a, _e, _lbl, str(act.get("value", "")), _emp)
                if _no:
                    print(f"[llm_driver]      -> REFUSED: {_no!r} is a declaration about him; a model never answers it", flush=True)
                    facts += f"\n(NEVER answer {_no!r}: it is a declaration about the candidate and his file does not answer it. Leave it. If the form cannot be sent without it, use ask.)"
                    r["actions"].append("blocked_declaration")
                    r["_decl"] = r.get("_decl", 0) + 1
                    if r["_decl"] >= 3:
                        r["note"] = f"needs his own answer: {_no[:120]}"
                        print(f"[llm_driver] GAVE UP: {r['note']}", flush=True)
                        break
                    continue
            if _val and _lbl and a in ("fill", "pick", "select"):
                r["_tried"][_lbl] = _val

            if a == "done":
                # EVIDENCE REQUIRED. The model once answered "done" on step 0 and the run was
                # reported as a success in 3.5s having touched nothing. "done" is only credible
                # after we actually changed the page.
                if r["unresolved"]:
                    print(f"[llm_driver] 'done' rejected - never selected a value for "
                          f"{r['unresolved']}", flush=True)
                    facts += (f"\n(These fields still have NO selected value: {r['unresolved']}. "
                              "Use PICK with a SHORTER value, e.g. the first 3-4 letters.)")
                    continue
                blank = [lbl for lbl, v in r["_tried"].items()
                         if v and any(e.get("label") == lbl
                                      and not str(e.get("val") or "").strip() for e in els)]
                if blank:
                    # The date box read EMPTY on screen while the run was reported ok=True.
                    # A field we filled that is now blank is proof the value never committed.
                    print(f"[llm_driver] 'done' rejected - these fields are EMPTY although I "
                          f"filled them: {blank}", flush=True)
                    facts += (f"\n(These fields are EMPTY on the page even though a value was "
                              f"entered: {blank}. Re-enter them and check they hold the value.)")
                    for lbl in blank:
                        r["_seen"] = {k: v for k, v in r["_seen"].items() if lbl not in k}
                    continue
                if emsg:
                    print(f"[llm_driver] 'done' rejected - page still shows {emsg[:3]}", flush=True)
                    facts += (f"\n(You said done but the page still shows {emsg[:3]}. "
                              "That field is NOT accepted yet - fix it.)")
                    continue
                # There is still a Next button -> there are still pages. "done" here means the
                # model looked at a half-rendered page and gave up; the application is not
                # finished until the site shows Review/Submit.
                nxt = [e for e in els if re.match(
                    r"\s*(next|continue|save and continue|weiter|speichern)",
                    str(e.get("text") or e.get("label") or ""), re.I)]
                if nxt and not snap.get("review"):
                    print(f"[llm_driver] 'done' rejected - the page still offers "
                          f"{str(nxt[0].get('text') or nxt[0].get('label'))[:20]!r}, so this is "
                          "not the last step", flush=True)
                    facts += ("\n(You said done but there is still a Next button on the page. The "
                              "application is only finished at the Review/Submit step. Fill this "
                              "page's fields and click Next.)")
                    continue
                did = [x for x in r["actions"] if x.startswith("fill")]
                if not did:
                    r["note"] = "model said done before filling any field - rejected"
                    facts += ("\n(You claimed done without filling any field. That is wrong: "
                              "fill the required empty fields first, then continue.)")
                    if r.get("_done_rejected"):
                        r["ok"] = False
                        r["note"] = "model insisted it was done with nothing filled"
                        break
                    r["_done_rejected"] = True
                    continue
                r["_done_i"] = act.get("i")          # the button the model named ('Bewerbung senden')
                done_ok = await _submit(page, r)
                if not done_ok and r.get("_site_refused") and r.get("_refusals", 0) < 2:
                    # THE SITE NAMED WHAT IS MISSING - go back and fill it (twice at most), never "DONE".
                    r["_refusals"] = r.get("_refusals", 0) + 1
                    _miss_ = r.pop("_site_refused")
                    facts += (f"\n(You pressed Submit but THE SITE REFUSED IT - these required fields are still empty: "
                              f"{_miss_}. Fill every one of them from the facts, then submit again.)")
                    r["actions"].append("site_refused")
                    continue
                r["ok"] = True
                r["note"] = ("SUBMITTED after %d action(s)" % len(did)) if done_ok \
                    else ("model reported done after %d action(s) (not submitted)" % len(did))
                break
            if a == "ask":
                q = act.get("question", "The application needs a value.")
                reply = (await ask.ask_human(q, files_ok=True)) if ask else ""
                if ask and not reply and ask.waited().get("door") in ("nav", "secret"):
                    # the model wanted HIM to operate the page. Told once to do it itself; the second time the job is parked
                    r["_nav_asks"] = r.get("_nav_asks", 0) + 1
                    if r["_nav_asks"] >= 3:
                        r["note"] = "the form cannot be operated: " + re.sub(r"\s+", " ", str(q))[:140]
                        print(f"[llm_driver] GAVE UP: {r['note']}", flush=True)
                        break
                    facts += ("\n(NOBODY CAN OPERATE THE PAGE FOR YOU and nobody answers questions about buttons, links, pop-ups, "
                              "sign-in or which page to open. Use another element on this page: the employer's own Apply / "
                              "I'm interested link, the form fields, or a Close button. Never 'Apply With Indeed / SEEK / LinkedIn'.)")
                    continue
                _fp = DOCS.file_answer(reply) if DOCS else ""
                if _fp:
                    ok_ = await attach_file(page, act.get("i"), _fp)
                    r["actions"].append("his_file:%s" % ("ok" if ok_ else "failed"))
                    facts += (f"\n(Q: {q} -> he SENT A FILE, {os.path.basename(_fp)}; it is "
                              + ("attached to that upload box - do not ask for it again.)" if ok_ else
                                 "stored but could not be attached automatically.)"))
                    continue
                facts += f"\n(Q: {q} -> A: {reply or 'no answer'})"
                continue
            i = act.get("i")
            sel = f"[data-jhw-idx='{i}']"
            # React re-renders between enumerate and act and drops data-jhw-idx, so the locator
            # waited the full 30s default and failed - 14 times in a row on the questions page.
            # Fall back to a stable selector (#id / [name] / [aria-label]) and fail fast.
            _el = next((e for e in els if e.get("i") == i), None)
            _css = (_el or {}).get("css") or ""
            try:
                if not await page.locator(sel).count() and _css:
                    sel = _css
                    print(f"[llm_driver]      (index stale -> using {sel})", flush=True)
            except Exception:
                if _css:
                    sel = _css
            page.set_default_timeout(8000)   # (also set at connect; harmless to repeat)
            try:
                _txt = (_lbl or "").lower()
                # The stepper at the top of the form looks like a set of buttons. Clicking one
                # NAVIGATES BACKWARDS - the model clicked "My Information" and threw the whole
                # run back to page 1, losing the page it was working on. Progress is made with
                # Next, never with the progress bar.
                # "SIGN IN" ON A SIGN-IN PAGE IS THE BUTTON, not a step of the bar: it was refused 24 times in the logs of 14 to 24 Dec
                # and no site outside Workday could ever be logged in to. (Doctrine kept for a wizard page, which has no password box.)
                _door = re.fullmatch(r"\s*sign ?(in|up)\s*", _txt or "", re.I) and (any(_is_pw(e) for e in els) or sum(
                    1 for e in els if e.get("tag") in ("input", "textarea", "select") and e.get("type") not in ("submit", "button", "checkbox", "radio")) < 3)
                if a == "click" and not _door and re.fullmatch(
                        r"\s*(my information|my experience|voluntary disclosures|review|"
                        r"sign up|sign in|back|zur[uü]ck)\s*", _txt or "", re.I):
                    print(f"[llm_driver]      -> BLOCKED: {_lbl!r} is the progress bar / back "
                          "navigation; it would undo this page", flush=True)
                    facts += (f"\n(BANNED: never click {_lbl!r} - it is the step navigation and it "
                              "sends the application BACKWARDS. Only 'Next'/'Save and Continue' "
                              "moves forward.)")
                    r["actions"].append("blocked_nav")
                    continue
                if a == "click" and not AUTOSUBMIT and CF is not None and CF.SUBMIT_RX.search(_lbl or ""):
                    # 'Finish it myself' promises that Submit is HIS: a model's click is held to it like _submit()
                    print(f"[llm_driver]      -> BLOCKED: {_lbl!r} is his to press (JHW_AUTOSUBMIT=0)", flush=True)
                    r["ok"], r["note"] = True, "filled in; Submit is left to you"
                    break
                if a == "click" and miss and any(k in _txt for k in
                                                 ("next", "continue", "submit", "weiter")):
                    # The model claimed "all required fields are filled" 12 times while 2 were
                    # empty. Its claim is not evidence; the DOM is.
                    names = [m.get("label") for m in miss][:5]
                    print(f"[llm_driver]      -> BLOCKED: {len(miss)} required field(s) still "
                          f"empty {names}", flush=True)
                    facts += (f"\n(You tried to advance but these REQUIRED fields are still "
                              f"empty: {names}. Fill them first.)")
                    r["actions"].append("blocked_next")
                    continue
                if a == "pick" or (a == "fill" and (_el or {}).get("arr")):
                    # ONE routine for every suggestion-backed field: prefix ladder + click a row.
                    # A `fill` on an array-typed box is silently upgraded - the model asking for
                    # the wrong verb must not be able to poison the field again.
                    if a == "fill":
                        print("[llm_driver]      -> this field is a typeahead (array-typed); "
                              "filling it as text cannot satisfy it", flush=True)
                    want = str(act.get("value", ""))
                    res = await _typeahead(page, sel, want, _lbl)
                    if res.get("picked"):
                        r["_picked_at"][_lbl] = step
                        if str(res["picked"]).strip().lower() != want.strip().lower():
                            r.setdefault("warnings", []).append(
                                f"{_lbl}: wanted {want!r}, site offered {res['picked']!r}")
                        if _lbl in r["unresolved"]:
                            r["unresolved"].remove(_lbl)
                    elif _lbl and _lbl not in r["unresolved"]:
                        r["unresolved"].append(_lbl)
                elif a == "fill":
                    try:
                        await page.fill(sel, str(act.get("value", "")))
                    except Exception:
                        # stale index + no id/name -> set it in the DOM by label with the
                        # NATIVE setter so React registers the change.
                        res = await page.evaluate(
                            FILL_JS, {"label": _lbl, "value": str(act.get("value", "")),
                                      "placeholder": (_el or {}).get("placeholder", "")}) or {}
                        if not res.get("ok"):
                            print(f"[llm_driver]      -> DOM fill by label failed: "
                                  f"{res.get('why')} (inputs seen: {res.get('saw')})", flush=True)
                            raise
                        ph = res.get("placeholder") or ""
                        print("[llm_driver]      -> filled via DOM by label"
                              + (f" (format: {ph})" if ph else ""), flush=True)
                    # DATE FIELDS. Pressing Escape to close the calendar REVERTED the picker and
                    # left the box empty while the log said "ok" - the fill was never committed.
                    # So: read the value BACK, and if it did not stick, type it as real
                    # keystrokes (which is what the picker parses) and blur to commit. Then say
                    # out loud what the field actually holds.
                    if re.search(r"date|dd[-/]mm|mm[-/]dd|yyyy", (_lbl or "") +
                                 str((_el or {}).get("placeholder", "")), re.I):
                        val = str(act.get("value", ""))
                        got = await _commit_date(page, sel, val, _lbl)
                        if not got.strip():
                            print("[llm_driver]      -> the box refused text (read-only picker) "
                                  "- driving the calendar instead", flush=True)
                            got = await _pick_date_in_calendar(page, sel, val, _lbl)
                        print(f"[llm_driver]      -> date field now reads {got!r}"
                              + ("" if got else "  [STILL EMPTY]"), flush=True)
                        # Survives navigation, unlike a snapshot check: an empty date keeps
                        # 'done' impossible even if the model wanders to another step.
                        if got.strip():
                            if _lbl in r["unresolved"]:
                                r["unresolved"].remove(_lbl)
                        elif _lbl not in r["unresolved"]:
                            r["unresolved"].append(_lbl)
                elif a == "select":
                    # These selects have no id/name, so [data-jhw-idx] is the only handle and it
                    # dies on re-render -> 8s timeout, forever. Set the value in the DOM by LABEL
                    # and dispatch input+change so React notices. Falls back to the FIRST real
                    # option rather than leaving a required question empty.
                    want = str(act.get("value", ""))
                    res = await page.evaluate(SELECT_JS, {"label": _lbl, "want": want, "css": _css}) or {}
                    if res.get("ok"):
                        note = " (first option)" if res.get("fallback") else ""
                        if not res.get("verified"):
                            note += "  [WARNING: the element did not keep the value]"
                        print(f"[llm_driver]      -> selected {res['picked']!r}{note} "
                              f"of {len(res.get('options') or [])}", flush=True)
                        await page.wait_for_timeout(500)
                        continue
                    print(f"[llm_driver]      -> DOM select failed ({res.get('why')}), "
                          "trying Playwright", flush=True)
                    # A native <select> cannot be filled or clicked open reliably. Try the visible
                    # label first, then the value - Playwright raises if neither matches, which
                    # becomes feedback for the next turn instead of a silent no-op.
                    want = str(act.get("value", ""))
                    try:
                        await page.select_option(sel, label=want)
                    except Exception:
                        await page.select_option(sel, value=want)
                elif a == "click" and (_el or {}).get("off"):
                    print(f"[llm_driver]      -> {_lbl!r} is greyed out - not pressed", flush=True)
                    facts += f"\n({_lbl!r} is DISABLED: a required field is still empty or not accepted. Find that field.)"
                    r["actions"].append("blocked_grey")
                    continue
                elif a == "click":
                    if str((_el or {}).get("type", "")).lower() == "radio" and (_el or {}).get("chosen") and not (_el or {}).get("checked"):
                        # AN ANSWERED QUESTION IS NOT RE-ANSWERED BY A MODEL
                        print(f"[llm_driver]      -> REFUSED: this question is answered already ({_el['chosen']!r})", flush=True)
                        facts += (f"\n({str(_el.get('question') or '')[:80]!r} is ALREADY answered with {_el['chosen']!r}. "
                                  "That is the candidate's answer. Do not change it.)")
                        continue
                    if str((_el or {}).get("type", "")).lower() in ("checkbox", "radio"):
                        res = await page.evaluate(CHECK_JS, {"sel": sel}) or {}
                        if res.get("ok"):
                            if res.get("already"):
                                print("[llm_driver]      -> already ticked; NOT clicking again "
                                      "(a second click would untick it)", flush=True)
                                facts += (f"\n({_lbl!r} is ALREADY ticked. Do not click it again - "
                                          "a second click unticks it. The error about it is stale.)")
                            else:
                                print(f"[llm_driver]      -> ticked (checked="
                                      f"{res.get('checked')})", flush=True)
                            await page.wait_for_timeout(600)
                            continue
                    _tabs, _from = list(getattr(getattr(page, "context", None), "pages", None) or []), str(getattr(page, "url", "") or "")
                    try:
                        await page.click(sel)
                    except Exception:
                        if not await _clear_overlay(page):      # a cookie banner or a pop-up took the click
                            raise
                        await page.click(sel)
                    # ONE JOB, ONE TAB (flows/tabs.py): go where the click went; never into another job
                    _long = " ".join(str((_el or {}).get(k) or "") for k in ("label", "text")) or _lbl
                    _on, _say = await TB.follow(getattr(page, "context", None), page, _tabs, _long, r["_title"], any(x.startswith(("fill", "upload")) for x in r["actions"])
                                                and not APPLY_START_RX.search(_long), log=lambda t: print("[llm_driver] " + t, flush=True))
                    if _on is page and str(page.url or "") != _from:
                        await page.wait_for_timeout(900)
                        _o = TB.other_job(r["_title"], await TB._heads(page))
                        if _o:
                            print(f"[llm_driver]      -> {_o[:60]!r} is another job - going back", flush=True)
                            await page.goto(_from, wait_until="domcontentloaded", timeout=30000)
                            _say = f"(BANNED: {_lbl!r} leads to ANOTHER JOB ({_o[:80]}). Only this job: {r['_title']}.)"
                    page = _on
                    if _say:
                        facts += "\n" + _say
                else:
                    continue
                print(f"[llm_driver]      -> ok", flush=True)
            except Exception as e:
                print(f"[llm_driver]      -> FAILED: {str(e)[:110]}", flush=True)
                facts += f"\n(action {a} on {i} failed: {e})"
            await page.wait_for_timeout(600)
        r["note"] = r["note"] or f"stopped after {r['steps']} steps"
        # THE LAST LOOK (2026-12-12, Personio): he ticked the captcha and pressed Send himself while the
        # run waited - the page was the thank-you page and the run still ended "not submitted".
        try:
            if await confirm_now(page, r, "on the page as the run ended"):
                r["note"] = "SUBMITTED (confirmed on the final page) - " + str(r.get("note") or "")
        except Exception as e:
            print(f"[llm_driver] final confirmation check failed: {type(e).__name__}", flush=True)
        if SNAP is not None and not r.get("submitted"):
            await SNAP.take_live(page, str(r.get("note") or "not submitted")[:200])
    except Exception as e:
        r["note"] = f"llm_driver error: {e}"
        print(f"[llm_driver] EXIT: unhandled error: {str(e)[:160]}", flush=True)
    finally:
        await _keep_last()
        if browser:
            try: await browser.close()
            except Exception: pass
        await pw.stop()
        # ALWAYS state why the run ended - a silent stop is how "why only 11 steps?" happens.
        print(f"[llm_driver] DONE after {r['steps']} step(s) | ok={r['ok']} | "
              f"actions={len(r['actions'])} | note={r['note'] or 'n/a'}", flush=True)
    return r


for _n in ("ENUM_JS", "FILL_JS", "SELECT_JS", "PICK_JS", "SWEEP_JS", "CHECK_JS", "DATE_JS", "READ_JS", "CAL_OPEN_JS",
           "CAL_PICK_JS", "CAL_HEAD_JS", "CAL_NEXT_JS", "SUBMIT_JS", "AFTER_SUBMIT_JS", "PRESENT_CAPTCHA_JS", "INPUT_FOR_IDX_JS"):
    if _n in globals():
        globals()[_n] = deep(globals()[_n])


if __name__ == "__main__":
    print(asyncio.run(run("Name: Test Candidate; email test@example.com", max_steps=5)))
