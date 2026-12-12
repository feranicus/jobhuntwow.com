# Autopilot: 10 sprints to a much better success rate (2026-12-12)

## Where we start: the night run, measured from his downloaded logs

Run: "project manager", 2026-12-11 18:59 → 2026-12-12 03:01 UTC (8.0 h).

| What | Value |
|---|---|
| Jobs processed | 137 |
| Rejected | 116 |
| On hold | 17 |
| Needs him | 2 |
| Failed | 2 |
| **Applied** | **0** |
| Cost (`Run cost` button) | **$1.91**: models $1.65 + twin droplet $0.26 |
| Model cost by step | apply $1.26 · tailor $0.24 · qualify $0.08 · fetch $0.07 |
| Time by step | apply 201 min · tailor 21 min · fetch 14 min · qualify 7 min |

Where the 8 hours went:

1. **Wrong rejections.** In the night's own graph log, 13 rejections were a single mistral-3-14B call
   deciding alone ("one clear no ends it", ~1 s each). Earlier runs did the same: his re-score
   screenshot shows "Senior IT-Projektleiter – Plattformmigration" and "Projektmanager ERP"
   rejected this way. Mistral also called "Software dev PM", "Generic IT project manager",
   "Finance/SAP procurement PM" and "French government IT project" not tech. Those reasons
   appear in the run's graph log, but that log does not say which model wrote each one.
2. **Wrong inputs.** "project manager" pulls in construction, electrical, marketing and healthcare
   jobs. Most of the 116 rejections were correct, but they were paid for one model call at a time.
3. **Dead ends in apply:**
   - jobsbylevel.com: 7 jobs stuck for 4–16 min each;
   - LinkedIn job pages: 6 failures with "logged out";
   - arbeitsagentur.de: a captcha twice;
   - Welcome to the Jungle: 403 from the server's address.
4. **Fragile driver.** Of the 22 failed attempts, 8 were the browser-use import error (fixed at
   19:07). The others were the 45-step model loop or "llm error:".

## Sprint 1 — the qualifier stops rejecting his field (DONE in this change)

- deepseek judges first.
- **No model rejects alone**: a rejection needs two models.
- A title that names technology (IT, Infra, SAP, ERP, software, cloud, data, digital, informatique,
  …) clears a lower bar (5 instead of 6).
- The prompt carries calibrated examples:

  | Role | Score |
  |---|---|
  | IT PM | 8 |
  | Software delivery PM | 7 |
  | SAP/ERP | 7 |
  | Banking IT | 8 |
  | Public-sector IT | 7 |

- His project list goes first.
- **Re-score old rejections** button: every rejection made by an older qualifier is re-judged and
  gets a plain one-line reason. His Skips stay skipped.
- *Success measure:* of the rejections Re-score queues, how many now qualify (read off the
  Results table and the Run cost button).

## Sprint 2 — stop paying for obvious non-tech, before any model (DONE in part)

- Done: free title vetoes for the night's non-tech titles (marketing, construction, electrical,
  switchgear, wind/solar farm, …). These vetoes are skipped when the title ALSO names technology.
- Next: send Scout's search to the autopilot as **tech titles** ("IT project manager",
  "technical project manager", "Projektleiter IT", "chef de projet SI/infra", "SAP project
  manager", …) instead of a bare "project manager". Titles come from `titles.py`.
- *Measure:* rejected share below 50 %, qualify cost per job below $0.001.

## Sprint 3 — never apply where the employer doesn't take applications (DONE in part)

- Done: jobsbylevel.com, arbeitsagentur.de and LinkedIn are boards. The worker looks up the
  employer's own posting or skips the job in seconds. LinkedIn is allowed again with
  `AUTOPILOT_LINKEDIN_APPLY=1` once the LinkedIn login on the twin is fixed.
- Next: the resolver also follows the board's "Apply" link to the employer's ATS (today it
  searches our ATS index and the web).
- *Measure:* stuck outcomes 0; board_only under 10 %.

## Sprint 4 — schema-first filling on the big three (BUILT, ships now)

- Greenhouse, Ashby and Rippling publish their forms. Every field is answered up front from his
  facts, plus one validated model call for the rest. Stagehand is skipped for these.
- *Measure:* apply time on these ATS under 3 min; model calls per application 1 or 2, down from
  20–45.

## Sprint 5 — one-shot mapping for every other ATS

- Read the page's controls once (the existing ENUM_JS reader).
- Fill deterministic fields first, then ONE batched call for the rest, validated against the
  options. Repeat once per page, never once per click. This replaces the 45-step loop.
- *Measure:* the apply step's model cost drops from $1.26/night toward $0.20.

## Sprint 6 — never wait, never repeat

- A field question parks the job: Telegram message plus saved page state. The worker moves on in
  seconds, and his reply resumes it later.
- Qualify and tailor run ahead, in parallel with the one browser (API work, no Chrome).
- *Measure:* no idle browser minutes while a question is open; jobs per hour up 3×.

## Sprint 7 — learn from every confirmed submission

- Every answer the SITE accepted goes into `memory.py`, keyed by ATS and question.
- The next form on the same ATS fills from memory with no model.
- *Measure:* the share of fields answered from memory grows run over run.

## Sprint 8 — blocked sites go through his own browser

- A small Chrome extension (his browser, his IP) takes the parked "blocked" jobs, with the same
  schema and the same answers.
- No stealth browsers and no proxies: those are bot-detection evasion.
- *Measure:* blocked jobs applied with one click from him.

## Sprint 9 — cost and success on one screen

- The `Run cost` button (DONE) shows total, per job, per application, by step and by model.
- Next: the same per campaign in the progress card, with a funnel: found → qualified → tailored →
  applied → confirmed.
- *Measure:* cost per confirmed application, tracked week over week.

## Sprint 10 — prove it before each night

- A canned set of 30 real postings he has already judged (15 yes, 15 no) runs through the
  qualifier on every ship.
- A drop in agreement with HIS judgement fails the ship, the same way the staging gate does.
- *Measure:* the qualifier agrees with him at least 90 % of the time.

---

# Update 2026-12-12 (afternoon): his review, the research, and what changed

## "Only Greenhouse, Ashby and Rippling?" No.

Those three are the ATS that **publish their form as data** before a page is touched. His own
material covers much more, and the engine already uses it:

| Source | ATS | Where it is used |
|---|---|---|
| His Playwright recordings (`playrecord/` → `flows/knowledge/*.json`) | Workday, Greenhouse, Ashby, iCIMS, Pinpoint, LinkedIn | Rung 1 of the answer ladder: what he typed wins over everything else |
| Dedicated drivers | Workday (`workday_wd.py`: phone in 3 controls, date spinners, `Job_Application_ID`), Phenom/NTT (`phenom.py`), iCIMS, LinkedIn Easy Apply | Routed before any generic driver |

**Workday's application questions are not published anywhere.** The research found only the job
list and job detail (CXS). **Phenom: nothing verifiable either.** Those two stay on recordings plus
the DOM.

The gap is not coverage. **A recording is replayed as answers, label by label, not as the sequence
of actions he took.** Sprint B below fixes that.

## What the research says actually moves speed and accuracy

Report with every source: in the session; summarised here.

1. **Replay a successful run; use the model only on a miss.** Skyvern's "code caching" and
   Stagehand v3's `cacheDir` both skip model inference entirely on a cache hit.
   → **Sprint B.** Every run the SITE confirmed is stored per ATS and page as the actions taken.
   The next posting on that ATS replays them and asks the model only where a field differs.
   His recordings seed the cache.
2. **Read the accessibility tree, not the raw DOM.** Playwright MCP and Stagehand both do this.
   `page.aria_snapshot()` returns role, name and `[required]`/`[invalid]`, scoped to the form.
   - Today the driver reads 25-336 raw elements and, on jobsbylevel, clicked an "AI Engineer 4"
     card: a different job.
   - → **Sprint C.** One snapshot per page, refs as the only clickable handles (the INDEX contract
     stays), and a hard rule: never click a link to another job posting.
3. **One model call per page, executed by code, read back once.** Playwright MCP's
   `browser_fill_form` works this way, and so does our schema path. → **Sprint D** extends it to
   every page: the snapshot goes in, a validated `{ref: value}` comes out.
4. **Models that declare structured output, and vision as a fallback.** DigitalOcean's catalog,
   verified 12 Dec:
   - `glm-5.3-flash` and `qwen3.8-max` declare structured outputs;
   - `deepseek-v4.1-flash-1017`, which we already use, has native vision;
   - `nemotron-3.5-super-vl` is built for GUI screenshots.

   → **Sprint D** runs a bake-off on 20 recorded pages. The fastest model that keeps 100 % valid
   JSON becomes the `driver` role. A screenshot goes to a vision model ONLY when the tree reader
   finds nothing.
5. **Widgets by their handler, not by clicking around.** React inputs commit on change or blur
   (job_app_filler's finding, which matches our own class 5: blur commits, Escape reverts).
   → **Sprint E** adds deterministic handlers for typeahead, react-select, date spinner and
   radio group, each read back.

## Built today (in this ship)

- **Screen first** (his order): every job of a run is fetched and SCORED first and waits as
  `qualified`. Nothing is tailored or applied while any job is unscored. Then the qualified ones
  are applied to, best score first. The posting and score are reused, never fetched twice.
- **Jev** (his question): TypeSafe's calibrated scorer is the qualifier's first vote. It answers in
  ~0.1-0.5 s at $0.042 per million input tokens with free output (DigitalOcean's Jev article).
  - It is one vote: an unsure Jev abstains, and no model rejects alone.
  - It is gated and recorded in the wallet like every paid call.
  - It is OFF until `JEV_API_KEY` is in `.env`.
  - Next for Jev: closed-list answers on forms (its `choice` primitive returns one of the options
    with a confidence, which is exactly the dropdown problem).
- **The home bridge** (his Tailscale idea): sites that refuse the twin are read and applied to
  through his PC.
  - It is measured, not assumed: an IP echo through the bridge must differ from the twin's own
    address, or Job Scout says "NOT leaving through your PC".
  - It is used only for a refused site.
  - The apply runs in its own proxied browser context (Playwright per-context proxy over CDP,
    confirmed in Playwright's source).
- **Telegram in human words**: every engine question is rewritten by a model with the job, the
  page and the options before it reaches him. The model may rephrase, never answer. If the
  models are down, a plain template still names the job.
  - The night's 37 questions came from a run that held each page 3 minutes for a reply. Sprint 6
    (park instead of wait) remains the real fix.

