# Form filling: published schemas, open-source adapters, and his improvement plan (2026-12-11)

Two questions he asked, answered with what was measured:

1. *Did the GitHub ATS projects give us the full form fields of each ATS, so Playwright can fill
   them without an LLM?*
2. *How do we make form filling precise, accurate and fast?* (his `jobhw_org_autopilot_improvement_plan.md`)

## 1. Where the full form fields actually come from

The GitHub projects we found earlier describe **how to drive** an ATS: selectors, click order and
success markers. None of them ship a field catalogue. **The real catalogue is the ATS itself.**
Three of the big ones publish each job's complete form, with labels, types, required flags and
every option. I measured all three in a real browser on 2026-12-11:

| ATS | Where the form is published | What it returns | Measured on |
|---|---|---|---|
| Greenhouse | `GET boards-api.greenhouse.io/v1/boards/<board>/jobs/<id>?questions=true` (public, no key) | every question, its `name` (`question_<n>`), type, required flag and options (314 countries, gender, race, ...) | Canonical 5569916: 20 questions |
| Ashby | `POST jobs.ashbyhq.com/api/non-user-graphql?op=ApiJobPosting` (the page's own call) | `applicationForm.sections[].fieldEntries[].field`: path (= `data-field-path` in the DOM), title, type, `selectableValues` | n8n engineering-manager posting |
| Rippling | `__NEXT_DATA__` of the job page | `additionalQuestions[].form.questions[]`: uniqueKey, title, SHORT_ANSWER / KNOCKOUT / SINGLE_SELECT_RADIO / MULTI_SELECT_CHECKBOX, choices | summithq posting |

Fixtures of all three live in `agent/flows/fixtures/formschema/`.

**Not published (an employer or partner key is needed):** Lever (its API has no custom questions and
needs the employer's key to submit), Workable and SmartRecruiters (partner/employer credentials).
Workday CXS is listing-only. These stay on the DOM reader.

### The open-source projects, and what is reusable

| Project | License | Useful part |
|---|---|---|
| ymuromcev/ai-job-searcher | MIT | Greenhouse and Ashby Playwright adapters shaped readSchema → fill → checkFilled → submit → isSuccess; Ashby `[data-field-path]` / `button[data-option]` / success container |
| andrewmillercode/Autofill-Jobs | MIT | field-name maps for Greenhouse, Lever (`urls[...]`, `eeo[...]`) and Workday `data-automation-id` |
| berellevy/job_app_filler | BSD-3 | Workday widget handling |
| hejazi-zarkawi/universal-job-autofill | MIT | an adapter-contract document |
| applykar, LeiLiYang/AutoFill | **no license** | not reusable |

No open repo covers SmartRecruiters, Workable, Rippling or BambooHR.

## 2. What is built now: schema-first filling (`agent/flows/formschema.py`)

On every new page, `llm_driver._schema_prefill()` does this:

1. It reads the published form (Greenhouse API, Ashby GraphQL or Rippling page data).
2. It answers each field **without a model, where it can**, in this order:
   - his US-company answers (`us_presence`);
   - his written self-declarations (`candidate.md`);
   - his recordings and learned answers;
   - his profile.

   Closed lists are matched against the ATS's own options. When his answer is not on the list, the
   list's own "Other" is used, never a neighbouring option.
3. Everything left goes to **one** batched model call (`{"answers": {key: value}}`). Each value is
   validated against the field's options; an invalid value is dropped and goes back down the ladder.
4. **Salary, gender, race, veteran, disability, nationality and passwords never reach the model.**
   This is asserted against the actual prompt text.
5. The DOM ladder reads that table first (rung `schema:`). The fill is still read back field by field.

`agent.py` sends a Greenhouse, Ashby or Rippling URL **straight to this driver, with no Stagehand**.

Measured on the Canonical fixture: 20 published fields, 18 answered, **one** model call.

## 3. His plan, point by point

| His point | Status |
|---|---|
| Link scraper picks `.css` / logos / bare marketing domains | **Done earlier** (`resolve.py` refuses assets and slug-less URLs) |
| browser-use 1.0 broke the runner | **Done** (exact pin `browser-use==0.x`, asserted) |
| Stagehand 500s on every unknown ATS | **Partly**: skipped wherever a schema is published. It is still the first try on other unknown ATS |
| Never apply on Jobicy / boards; block ad networks | Boards: **done earlier**. Ads: **done now** (`flows/adblock.py`, both browsers). Captcha hosts are never blocked, and that is asserted |
| Password through the LLM, plaintext in logs | **Done earlier** (`atscreds` intercepts, logs show `***`). Rotation was his call: he keeps it |
| `Next job` leaked into the LLM | **Done earlier** (control words go to the control file and stop the process group, never to guidance) |
| Re-fetch / re-tailor on resume | **Done now** (`reusable()`: posting, verdict and documents are reused; only the PDFs are re-placed) |
| One batched call + Python validation instead of a ReAct loop | **Done** for the three schema ATS. Other ATS still use the step loop: a generic one-shot DOM mapper is NEXT |
| Typed `CandidateProfile` | Agreed. It is NEXT; `candidate.md` stays the human-edited source |
| Mistral 14B for form filling | Agreed. The schema batch uses the `driver` role (deepseek). The 3-model panel stays only for closed lists the schema cannot answer |
| Non-blocking human questions | **Partly**: a captcha parks the job and the run moves on. A field question still waits up to 3 minutes. Parking those too is NEXT |
| Qualify/tailor in parallel with apply | Agreed, NEXT. Today the 4 GB twin runs one Chrome |
| Patchright / Camoufox / stealth browser services | **No.** That is bot-detection evasion. A blocked site gets his documents on the card for his own browser |
| Chrome extension / local companion on his own browser and IP | **Yes, the right answer for WAF-blocked sites.** NEXT |
| Temporal / Celery / Redis | Not now (KISS). One worker on one droplet does not need a distributed scheduler |
| One canonical email | His order stands: `feranicus@s4biz.io` first (`login_emails:`) |

## 4. The qualifier now reads his project list

"Bank IT project manager, not cyber/cloud" was a wrong rejection. The models were judging against a
keyword list. Now:

- `agent/userdata/project_portfolio.md` (his own portfolio PDF) goes **first** in the profile;
- the prompt says: if the role resembles a project he delivered, in any industry, score 6+;
- banking / payments / fintech / database words pass the keyword gate;
- a model rejection made by an older qualifier version (`QUALIFIER_V`) is **re-judged on the next
  Start**. His Skip and a title veto never are.

## 5. Latency (his 56 s idle and 22 s per WTTJ fetch)

- Idle poll: 60 s → 10 s.
- A WAF block page over plain HTTP no longer triggers the 20 s browser render; the render loop also
  stops the moment it sees one.
- A re-claimed job skips fetch, qualify and tailor.
