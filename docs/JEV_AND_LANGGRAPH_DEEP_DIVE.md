# Jev and LangGraph in jobhw.org: a deep dive you can reuse in another project

Written 2026-12-22 from the code in this repository. Every file, constant and number below was read from
the source, not recalled. Paths are relative to the repo root.

---

## 0. The one-paragraph version

jobhw.org's 24/7 apply agent ("Electronic", code name autopilot) is built from two pieces with very
different jobs:

- **Jev** (TypeSafe's "System One" model, served by DigitalOcean) is a fast, cheap, **calibrated
  chooser**. It never writes text. You give it a `state` and typed questions ("yes/no", "pick one of
  these", "where on this rubric"); it answers all of them in one parallel call, each with a confidence.
  We use it wherever the question is really a *choice*: is this job in his field, which of his stored
  answers a form question asks for, which element on the page to act on next.
- **LangGraph** is the **job state machine** on the worker: `fetch -> qualify -> tailor -> browser_ok ->
  apply -> finish`, with a SQLite checkpointer so a crash or reboot resumes the job at the node it was
  in, per-node retry policies for network faults, and a trace log of every node.

The design rule that ties them together: **models advise, deterministic code decides side effects.**
Jev's answers are votes or routing hints; code types the values, decides the verdict, and submits.

---

## Part A: Jev

### A1. What Jev is (and is not)

| | |
|---|---|
| Model id | `typesafe-jev-1.13.0` (`JEV_MODEL`) |
| Endpoint | `POST https://inference.do-ai.run/v1/systemone` (`JEV_URL`), DigitalOcean Serverless Inference |
| Auth | `Authorization: Bearer <DO model access key>`; we use a dedicated key, `JEV_API_KEY` |
| API shape | **Not OpenAI-compatible.** One body: `{"state": ..., "model": ..., "questions": {...}}`, reply `{"model": ..., "answers": {...}, "usage": {...}}` |
| Output | Typed answers only. It cannot return free text and cannot return a value outside the schema |
| Speed | roughly 0.1-0.5 s per call in our logs |
| Price in our meter | $0.042 per million input tokens, output free (`backend/app/llm_events.py`, prefixes `jev` and `typesafe-jev`) |
| Tier note | an account below the qualifying tier gets "this model is not available for your subscription tier" (HTTP 4xx) |

**Question types** (all three are used here):

| type | meaning | answer fields we read |
|---|---|---|
| `noul` | yes/no as a probability | `noul` (probability), `confidence` |
| `choice` | one key of a `criteria` dict | `choice`, `confidence`, `probabilities` (a distribution over every key) |
| `score` | a position on a rubric given as an ordered `criteria` list | `score` (0..N-1, fractional), `confidence` |

A `choice` question takes up to 255 options (we cap at 254 + `"none"`, `agent/flows/intents.py::MAX_CHOICES`).
Many questions go in one request; they are answered in one parallel pass.

Minimal request (the qualifier's, `backend/app/jev.py`):

```json
{
  "model": "typesafe-jev-1.13.0",
  "state": {"job_title": "...", "employer": "...", "job_description": "...", "candidate": "..."},
  "questions": {
    "fit":     {"type": "score", "instructions": "How well this job fits the candidate described in the state",
                "criteria": ["Unrelated to technology ...", "A project role mostly NOT technology ...",
                             "Adjacent ...", "His field ...", "Squarely his field and level ..."]},
    "tech_pm": {"type": "noul", "instructions": "The job is a technical, IT or digital project or programme management role, in any industry"}
  }
}
```

### A2. The client: `backend/app/jev.py` (132 lines, the one home)

```
key()/enabled()      ON only when JEV_API_KEY is set AND the breaker is not tripped
system_one(state, questions, caller, post=None)
                     gate -> POST -> record. Raises on failure; the CALLER decides what failure means.
vote(...)            the qualifier's wrapper. Never raises: returns (score|None, why)
vote_from(answers)   PURE: Jev answers -> (0-10 score | None, short why)
```

Key behaviours, each earned by an incident:

1. **Gated before, recorded after.** Every call goes through `llm_meter.gate()` before the request and
   `llm_meter.record()` in a `finally`, exactly like every paid LLM call (the budget gate fails OPEN on a
   storage fault and CLOSED on the budget; a refusal is a 429).
2. **Circuit breaker on refusals.** HTTP 401/402/403/404 means the key, tier or model id is wrong and
   will be wrong next time too. The client pauses Jev for `JEV_BREAK_S` (3600 s), logs
   `{"evt": "jev_refused", ...}`, and `enabled()` returns False until it expires. Without this every job
   paid a round-trip for a known "no".
3. **Low confidence is an abstention, not an answer.** `JEV_MIN_CONFIDENCE` = 0.6. Below it,
   `vote_from()` returns `None`.
4. **Hard timeout** `JEV_TIMEOUT_S` = 8 s. Jev is the fast path; if it is slow, the slow path runs.
5. **A network seam for tests:** `post(url, body, headers, timeout) -> dict` is injectable, so the test
   suite never reaches the internet.
6. **OFF by default.** No key means not called, said once ("jev not configured"). A feature nobody has
   seen working stays off.

### A3. One door for every Jev caller: `/v1/systemone` (`backend/app/proxy.py`)

The engine runs on a separate machine (the "twin") and must never hold the Jev key. The website exposes
`POST /v1/systemone`, authenticated with the same proxy token the engine uses for chat models. It
validates `questions` (1-64 typed questions), sets the metered identity, calls `jev.system_one(...,
caller="proxy.systemone")`, turns `BudgetExceeded` into a 429 with `Retry-After`, and returns
`{"model": ..., "answers": ...}`. That exact shape matters: PlayJev's client only accepts a result whose
`model` is a string and `answers` an object.

**Reusable pattern:** keep vendor keys on ONE server; give agents a metered proxy door with its own
token. One wallet, one ledger, one place to rotate the key.

### A4. Use 1: the qualifier vote (`backend/app/qualify.py`)

Order of evaluation inside `qualify()`:

1. **Code vetoes first** (no model at all): title outside his field, a lesson he taught by rejecting,
   his standing rules (low pay, hybrid), contract terms, US-only demands, too few domain words.
2. **Jev votes first** among the models, when enabled: `fit` score (0..4 mapped to 0..10 by `x 2.5`) plus
   the `tech_pm` probability in the "why".
3. **Then the text models vote** one by one (roles from `backend/app/llm.py`), stopping as soon as two agree.
4. **`decide(votes)` is pure and deterministic:** qualified needs 2 votes >= the bar; rejected needs 2
   votes below it; anything else is `hold`. **No model rejects alone**, Jev included. An abstaining Jev
   (`None`) is simply not counted.

Why Jev first: when Jev and the first text model agree, the verdict costs one cheap call plus one chat
call instead of three chat calls.

### A5. Use 2: intents, Jev as a router to HIS stored answers (`agent/flows/intents.py`)

The idea: a form question like "What are your compensation expectations?" is not a writing task. It is
"which of the answers he already gave does this ask for?". Jev picks the KEY; code types the VALUE.

```
form question --Jev choice--> intent KEY (e.g. salary_expectation) --code--> HIS value --> the widget
```

**The three-tier cascade:**

| tier | what | cost |
|---|---|---|
| 1 | signature cache: `sha256(domain :: type :: normalized label :: sorted options) -> key` in `intents.sqlite` | 0 ms, $0, no network |
| 2 | ONE Jev call per page: a `choice` question per field over his intent catalog | ~0.1-0.5 s |
| 3 | the existing answer ladder (recordings, profile, essay model, finally a human on Telegram) | slow |

- **Promotion:** a tier-2 answer with confidence >= `PROMOTE_CONF` (0.88) writes its signature to tier 1.
  The next form on the same ATS fills that field at DOM speed.
- **Demotion:** if the SITE rejects what tier 1 typed, the signature is deleted (`demote()`), so a bad
  cache entry cannot repeat forever.
- **The catalog grows by itself:** every question he answered before (memory.sqlite, plus
  `## learned_answers` in candidate.md) becomes an intent `mem:<sha1[:10]>` described by its own wording.
  Questions about a specific employer ("why do you want to work here?") are excluded: they do not transfer.
- **Region-aware values:** `value_for(key, ..., region="US")` swaps in his US company's phone, address,
  USD salary and sponsorship answer.

**Safety rules in code, not in the prompt:**

- Jev never sees a value, only the question text and the NAMES/descriptions of his answers.
- Acceptance bar `MIN_CONF` 0.8; `"none"` means nothing is filled.
- A self-declaration question (gender, race, veteran, disability, ...) may route **only** to a
  self-declaration key, at a higher bar (`SELF_CONF` 0.9), and only to what he wrote. Mismatch in
  either direction = rejected.
- Passwords, PINs, SSN, date of birth (`NEVER` regex) are never intents.
- For a closed list, the value must still be matched onto the widget's real options (`pick_option`).

### A6. Use 3: PlayJev, Jev places values, Playwright types them

`agent/stagehand-svc/server.ts` uses `@filed/playjev` 0.1.0 (github.com/filedcom/playjev, MIT,
"Stagehand, but with Jev"). The Python driver (`agent/flows/llm_driver.py::_playjev_fill`) sends
`{"url", "fields": {page label: HIS value}}` to the sidecar's `/jev/fill`; PlayJev asks Jev which real
DOM node each label is (it handles shadow DOM, iframes, styled radios, custom dropdowns), Playwright
fills them, and Jev verifies the result (`minTargetConfidence` 0.7, `minVerificationProbability` 0.6).
One round trip for the whole page.

- The values come from tier 1/2 above. Self-declarations are filtered out before the request, because
  their values would travel in PlayJev's payload; the deterministic select code handles those.
- PlayJev is all-or-nothing: if one label cannot be placed, that label is dropped and the rest retried
  ONCE; anything left goes to the ladder.
- `/jev/check` asks a yes/no question about the page ("did the site confirm the application?"). It is
  a probability, never a decision on its own.

### A7. Use 4: jev-step, Jev picks the next browser action (`agent/flows/jevstep.py`)

Ported from github.com/browser-use/jev-ultrafast (MIT): its policy (`action_space`, `choose`,
`validate_choice`, the `NEXT_ACTION` / `TARGET` / `TEXT_VALUE` prompts) on OUR element index and OUR
executor. One Jev request per step:

```
numbered page elements --> ONE Jev call:
    "operation":     choice over {CLICK, TYPE_TEXT, SELECT, DONE, BLOCKED} (only those with targets)
    "click_target":  choice over clickable element ids
    "type_text_target": choice over text inputs
    "select_target": choice over "<element>:<option>" ids
--> one action {action, i, value, why}  OR  None (abstain: the text-model step runs instead)
```

Rules that make it safe:

- **The index is the safety contract.** Jev can only choose an id we enumerated, so a hallucinated
  control is structurally unclickable. File inputs are never offered.
- **`validate_choice()`** rejects an answer whose `choice` is not one of our ids, whose probabilities do
  not cover exactly our ids, are not finite in [0,1], do not sum to 1 (+-0.02), or whose chosen id is
  not the max. A malformed answer executes nothing.
- **Two confidences:** the operation head AND the target head must both be >= `JHW_JEVSTEP_MIN_CONF`
  (0.6). A confident operation with an unsure target abstains.
- **TYPE_TEXT values are never Jev's.** First HIS stored value (schema table, intents, ladder rungs);
  if none, jev-ultrafast's text helper writes ONE field's value from his facts as strict JSON
  `{"text": ...}` (`parse_text` rejects anything else, `null` means abstain). Salary, self-declarations
  and passwords never reach the helper.
- `DONE` means "review page reached"; the driver's own evidence check still decides whether to submit.
- The rules text forbids leaving the application (another posting, a job list, social login).

Net effect: most steps are a ~0.1-0.5 s Jev call; the expensive text model runs only when Jev abstains.

**Since 23 Dec 2026 two layers sit around Jev.** Before it, `agent/flows/known.py` answers what the candidate wrote
down in any wording, with no call at all. Between PlayJev and jev-step, `agent/flows/formagent.py` lets NVIDIA
Nemotron 3.5 Super VL plan a whole page from one screenshot when two or more required fields are still open. Jev
still picks single steps; it no longer sees questions the file answers.

### A8. How we measure it

`agent/flows/improve.py` counts, from `engine.log`, which layer filled each field: tier-1 cache hits,
Jev-routed intents, jev-step actions, PlayJev placements, text-helper writes, Jev abstentions and the
text-model steps. That tells you whether Jev is actually earning its place on a given ATS.

### A9. Configuration (all env vars)

| var | default | where |
|---|---|---|
| `JEV_API_KEY` | (none = off) | website only (asked by `keyprompt.py`) |
| `JEV_URL` | `https://inference.do-ai.run/v1/systemone` | jev.py |
| `JEV_MODEL` | `typesafe-jev-1.13.0` | jev.py, stagehand-svc |
| `JEV_MIN_CONFIDENCE` | 0.6 | qualifier |
| `JEV_TIMEOUT_S` | 8 | jev.py |
| `JEV_BREAK_S` | 3600 | jev.py breaker |
| `JHW_INTENTS` / `JHW_PLAYJEV` / `JHW_JEVSTEP` | 1 | kill switches per use |
| `JHW_INTENT_MIN_CONF` / `_PROMOTE_CONF` / `_SELF_CONF` | 0.8 / 0.88 / 0.9 | intents.py |
| `JHW_JEVSTEP_MIN_CONF` | 0.6 | jevstep.py |
| `JHW_PLAYJEV_TIMEOUT` | 45 s | llm_driver.py |
| `JEV_PROXY_TOKEN`, `JEV_BASE_URL` | proxy token, jobhw.org `/v1` | stagehand-svc |

---

## Part B: LangGraph

### B1. Versions and where it lives

- `agent/requirements.txt`: `langgraph==1.2.25`, `langgraph-checkpoint-sqlite==3.1.3` (exact pins).
- Used ONLY on the worker: `agent/autopilot_worker.py::graph()` (one job) and, since 27 Dec 2026,
  `agent/flows/people_graph.py` (who gets a letter; no checkpointer, a plain loop where LangGraph is missing).
  The website never imports it.
- CI installs just those two lines from the agent requirements (`Dockerfile.ci`), and the autopilot
  deploy gate checks that the graph compiles inside the worker image (`ap_worker_graph_builds`).

### B2. The state

```python
class S(TypedDict, total=False):
    item: dict          # the job claimed from jobhw.org (id, title, company, url, phase, ...)
    profile: str        # candidate profile text
    jd: str             # posting text
    apply_url: str      # employer's own apply target
    blocked: str        # host that refused the server's IP ('' if none)
    region: str         # 'US' -> US contact details
    via_home: str       # '1' -> this site only answers through his home connection
    why: str
    score: dict         # the qualifier verdict, votes and rule
    job_id: str         # the Pipeline card / tailored documents
    outcome: str        # set by any node => route to finish
    outcome_why: str
    apply_tries: int
    files: list         # tailored file names (a re-claim re-places, never re-tailors)
    cached: dict        # what a previous run of this job already paid for
```

`total=False` lets each node return only the keys it changed; LangGraph merges them.

### B3. The graph

```
            +--------+   outcome?   +---------+  outcome?  +--------+  outcome?  +------------+
 entry ---> | fetch  | ----no-----> | qualify | ---no----> | tailor | ---no----> | browser_ok |
            +--------+              +---------+            +--------+            +------------+
                |yes                    |yes                   |yes                 |no   |yes
                v                       v                      v                    v     |
            +-----------------------------------------------------------+       +-------+ |
            |                         finish                            | <---- | apply | |
            +-----------------------------------------------------------+       +-------+ |
                 |                                                   failed_attempt &     |
                END                                                  tries < APPLY_TRIES  |
                                                                          v               |
                                                                   +---------------+      |
                                                                   | reset_browser | ---> browser_ok
                                                                   +---------------+
```

```python
net = RetryPolicy(max_attempts=3, initial_interval=5.0, backoff_factor=3.0, max_interval=120.0,
                  retry_on=(urllib.error.URLError, ConnectionError, TimeoutError, OSError))
g = StateGraph(S)
g.add_node("fetch",   traced("fetch",   n_fetch),   retry_policy=net)
g.add_node("qualify", traced("qualify", n_qualify), retry_policy=net)
g.add_node("tailor",  traced("tailor",  n_tailor),  retry_policy=net)
g.add_node("browser_ok",    traced("browser_ok", n_browser_ok))
g.add_node("apply",         traced("apply", n_apply))           # NO retry policy: not idempotent
g.add_node("reset_browser", traced("reset_browser", n_reset))
g.add_node("finish",  traced("finish",  n_finish),  retry_policy=net)
g.set_entry_point("fetch")
g.add_conditional_edges("fetch",      _route("qualify"),    {"qualify": "qualify", "finish": "finish"})
g.add_conditional_edges("qualify",    _route("tailor"),     {"tailor": "tailor", "finish": "finish"})
g.add_conditional_edges("tailor",     _route("browser_ok"), {"browser_ok": "browser_ok", "finish": "finish"})
g.add_conditional_edges("browser_ok", _route("apply"),      {"apply": "apply", "finish": "finish"})
g.add_conditional_edges("apply",      _after_apply,         {"reset_browser": "reset_browser", "finish": "finish"})
g.add_edge("reset_browser", "browser_ok")
g.add_edge("finish", END)
app = g.compile(checkpointer=SqliteSaver(sqlite3.connect(GRAPH_DB, check_same_thread=False)))
```

The routing is one idea: **any node that sets `outcome` short-circuits to `finish`**
(`_route(nxt) = lambda s: "finish" if s.get("outcome") else nxt`). `finish` is the only node that
reports the final state to the website, sends Telegram, and attaches proof to the card.

What each node does:

| node | job | notes |
|---|---|---|
| `fetch` | read the posting, find the employer's apply URL | reuses `cached.jd`; notes WAF blocks and home-routing; a dead posting (`flows/gone.py`) sets outcome `gone` |
| `qualify` | deterministic language veto, then `POST /api/autopilot/worker/qualify` on the website (Jev + models) | `screen` phase parks a qualified job as `screened` |
| `tailor` | `POST /api/autopilot/worker/tailor` (resume + cover letter), place the PDFs locally | reuses tailored files on a re-claim |
| `browser_ok` | wait for Chrome's CDP (4 x 30 s) | else `failed_attempt` |
| `apply` | the form driver (Jev intents, PlayJev, jev-step, ladder) | honours Skip/Pause; never applies on a job board |
| `reset_browser` | restart Chrome after a failed attempt | then back to `browser_ok` |
| `finish` | map `outcome` to a website report; screenshot + log on the card; Telegram on APPLIED only | |

Since 27 Dec 2026 every tailored job gets its emails before any form opens. Those run outside this graph
(`letters()`, claim phase `mail`), so `browser_ok -> apply -> finish` starts only when no letter can go out.

### B4. Checkpointing and resume (the reason we use LangGraph)

- **Thread id = job id.** `cfg = {"configurable": {"thread_id": item["id"]}, "recursion_limit": 40}`.
- **`SqliteSaver`** writes after every node to `autopilot_graph.sqlite` on the worker's persistent
  volume (`AUTOPILOT_GRAPH_DB`), so state outlives the container.
- **Resume, not restart** (`one()`):

```python
st = app.get_state(cfg)
if st and st.next:                 # interrupted mid-way (crash, reboot, deploy)
    app.invoke(None, cfg)          # continue at the node it was in
else:                              # finished before: a re-claim starts from the top, with a cache
    app.invoke({"item": item, "profile": profile, "apply_tries": 0, "outcome": "",
                "cached": reusable(st, item)}, cfg)
```

- **`reusable(st, item)`** reads the previous thread's final values and reuses what was already paid
  for (posting text, verdict, tailored files) only when the previous run got as far as tailored
  documents, or the job was screened earlier in this run. A `retailor` repair reuses nothing.
- **Other readers of the same state:** the "finish it yourself" hand-off calls
  `graph().get_state(...)` to get the job's files and apply URL, so it refills the right form without
  redoing work.
- `recursion_limit` 40 bounds the `apply -> reset_browser -> browser_ok -> apply` loop on top of
  `APPLY_TRIES` (2).

### B5. Retries: only where they are safe

`RetryPolicy` retries a node when it RAISES one of the listed network errors (5 s, x3 backoff, capped
at 120 s, 3 attempts). It is attached to fetch, qualify, tailor and finish, which are reads or
idempotent server calls. **`apply` has no retry policy**: a timeout there is an unknown outcome (the
form may have been submitted), so it returns `failed_attempt` and the graph's own edge decides
(browser reset, bounded by `APPLY_TRIES`), and the website hands the job out again later, up to its
own attempt limit.

### B6. Tracing every node

`traced(name, fn)` wraps each node and appends to `graph.log`:

```
2026-12-14 10:02:11  qualify       ENTER  ap-123  Senior TPM - Acme
2026-12-14 10:02:14  qualify       LEFT   ap-123  -> next (score,why)  (2871ms)
2026-12-14 10:02:20  tailor        RAISED ap-123  URLError: ...  (5003ms) - the retry policy decides what happens next
```

Each retry shows up as another ENTER line. `jd` and `profile` are left out of the log line. This file
is one of the logs the worker can upload to the website for diagnosis.

---

## Part C: How the two fit together, end to end

```
jobhw.org (website)                                   worker / twin (LangGraph)
---------------------                                 -------------------------
 qualify endpoint:  code vetoes -> Jev vote      <--- qualify node
                    -> text models -> decide()
 tailor endpoint:   4-model consensus            <--- tailor node
 /v1/systemone:     metered Jev door             <--- apply node:
 /v1/chat/...:      metered chat door                   schema answers -> intents (tier1 -> Jev)
                                                        -> PlayJev (Jev places, Playwright types)
                                                        -> jev-step (Jev picks next action)
                                                        -> text model only when Jev abstains
                                                        -> ladder -> human on Telegram
 tracker/pipeline   <--------------------------------- finish node (outcome, proof, Telegram)
```

---

## Part D: Porting this to another project

### D1. Minimal Jev client (Python, standard library only)

```python
import json, os, time, urllib.request, urllib.error

URL = os.getenv("JEV_URL", "https://inference.do-ai.run/v1/systemone")
MODEL = os.getenv("JEV_MODEL", "typesafe-jev-1.13.0")
_BREAK = {"until": 0.0}

def enabled():
    return bool(os.getenv("JEV_API_KEY")) and time.time() >= _BREAK["until"]

def ask(state, questions, timeout=8):
    """-> answers dict. Raises; the caller turns failure into 'abstain'."""
    body = json.dumps({"state": state, "model": MODEL, "questions": questions}).encode()
    req = urllib.request.Request(URL, data=body, method="POST", headers={
        "Authorization": "Bearer " + os.environ["JEV_API_KEY"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode()).get("answers") or {}
    except urllib.error.HTTPError as e:
        if e.code in (401, 402, 403, 404):
            _BREAK["until"] = time.time() + 3600      # same refusal next time: stop asking for an hour
        raise

def pick(label, options: dict, min_conf=0.8):
    """Route one question to one of `options` ({key: description}) or None."""
    a = ask({"question": label}, {"q": {"type": "choice", "instructions": label,
                                        "criteria": dict(options, none="None of the above")}}).get("q") or {}
    return a.get("choice") if a.get("choice") not in (None, "none") and a.get("confidence", 0) >= min_conf else None
```

Add your own budget gate before `ask()` and a usage record after it.

### D2. Minimal LangGraph skeleton with resume

```python
import sqlite3
from typing import TypedDict
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import RetryPolicy

class S(TypedDict, total=False):
    item: dict; data: str; outcome: str; outcome_why: str

def step_a(s): return {"data": "..."}                      # return only what changed
def step_b(s): return {"outcome": "done", "outcome_why": "ok"}
def finish(s): return {}                                   # the ONE place side effects are reported

route = lambda nxt: (lambda s: "finish" if s.get("outcome") else nxt)
net = RetryPolicy(max_attempts=3, initial_interval=5.0, backoff_factor=3.0, max_interval=120.0,
                  retry_on=(ConnectionError, TimeoutError, OSError))

g = StateGraph(S)
g.add_node("a", step_a, retry_policy=net)
g.add_node("b", step_b)                                    # non-idempotent: no retry policy
g.add_node("finish", finish, retry_policy=net)
g.set_entry_point("a")
g.add_conditional_edges("a", route("b"), {"b": "b", "finish": "finish"})
g.add_edge("b", "finish"); g.add_edge("finish", END)
app = g.compile(checkpointer=SqliteSaver(sqlite3.connect("graph.sqlite", check_same_thread=False)))

def run(item):
    cfg = {"configurable": {"thread_id": item["id"]}, "recursion_limit": 40}
    st = app.get_state(cfg)
    app.invoke(None, cfg) if (st and st.next) else app.invoke({"item": item}, cfg)
```

### D3. Rules worth copying as-is

1. **Use Jev for choices, never for values.** If the output is a key from a closed set, Jev; if it is
   prose, a text model; if it is a fact about the person (salary, gender, password), stored data or a
   human, never a model.
2. **Abstain below a confidence bar, and make abstention the normal path.** Every Jev use has a
   fallback that runs when it returns None.
3. **Validate the distribution, not just the choice** (`validate_choice`).
4. **Offer only what you can act on.** The index you hand the model is the safety contract.
5. **Cache confident routes (tier 1) and forget them when the target system refuses them.**
6. **Circuit-break 401/402/403/404**; retry only network faults.
7. **One proxy door for vendor keys**, gated and metered; agents never hold the key.
8. **Thread id = business id; resume with `invoke(None, cfg)` when `get_state().next` is set.**
9. **Retry policies only on idempotent nodes.** A timeout on a write is an unknown outcome.
10. **One `finish` node owns side effects** (reports, notifications, proof), and every other node just
    sets `outcome`.
11. **Trace ENTER / LEFT / RAISED per node** with timings, never the bulky state.
12. **Count which layer did the work** (cache, Jev, text model, human) so you can see the savings.

### D4. Pitfalls we hit

- Jev is not OpenAI-compatible: it needs its own endpoint and response handling, not your chat client.
- A wrong tier, key or model id returns 4xx on every call; without the breaker you pay a round trip
  per job.
- PlayJev rejects a response without a string `model` field; a proxy must pass it through.
- Self-declaration values must not even travel in a request to a placement model; filter before the call.
- `langgraph` is an agent dependency. If your test gate imports the worker, install exactly the pinned
  lines in CI, or the suite dies on `No module named 'langgraph'`.
- `SqliteSaver` needs `check_same_thread=False` when the graph runs from worker threads, and the DB
  must sit on a persistent volume or resume silently starts from scratch.

---

## Source map

| file | what |
|---|---|
| `backend/app/jev.py` | Jev client, breaker, qualifier vote |
| `backend/app/qualify.py` | `qualify()` order, `decide()` quorum |
| `backend/app/proxy.py` | `/v1/systemone` metered door |
| `backend/app/llm_meter.py`, `llm_events.py` | budget gate, pricing |
| `agent/flows/intents.py` | three-tier intent router |
| `agent/flows/jevstep.py` | jev-ultrafast policy port |
| `agent/flows/llm_driver.py` | `_intent_prefill`, `_playjev_fill`, `_jev_next` call sites |
| `agent/stagehand-svc/server.ts` | PlayJev `/jev/fill`, `/jev/check` |
| `agent/flows/improve.py` | per-layer usage counts |
| `agent/autopilot_worker.py` | `graph()`, nodes, `one()`, `reusable()`, `traced()` |
| `keyprompt.py` | asks for and proves `JEV_API_KEY` at `python ship.py` |
