# The captcha problem: what blocks us and what we do about it

23 December 2026. Sources: the Telegram export (14 July to 23 December), the engine log of 12-14 December, the worker
log of 23 December, and the uploaded "CAPTCHA Handling & Automated Form Submission Architecture".

## The answer in short

- **No architecture removes a captcha.** Its job is to stop software. A site that shows one gets a tick from you.
- **Most applications never meet one.** Those go out with nobody involved.
- **Our own faults made it much worse than it had to be.** Four of them are fixed in this release.
- **Your part is now one tick.** Electronic fills, submits, waits for the tick, submits again if needed and reads the answer.

## What the messages show

43 "TICK NEEDED" messages for 28 different jobs. Two of those 28 jobs were applied to in the end.

| Site | Messages | Different jobs |
|---|---|---|
| Lever (`jobs.lever.co`) | 20 | 10 |
| Workable | 9 | 5 |
| arbeitsagentur.de | 4 | 3 |
| Ashby | 3 | 3 |
| Seven other sites | 7 | 7 |

- **19 of the 20 Lever messages are one company, Jobgether.** It lists jobs for other employers and usually hides their name.
- **One job rang 11 times:** Jobgether's "Project Manager (French language required)". The French rule has
  blocked it since 14 December.

How often a challenge appears after Submit (engine log, 12-14 December):

| Site | Submits | Visible challenge |
|---|---|---|
| Lever | 17 | 15 |
| Workable | 7 | 0 |

Workable is the surprise. Nothing was on the screen to tick. The form had open YES / NO questions, or the site simply did
not answer. On 17 December we began to treat any loaded check as a captcha, so Workable started to ring your phone.

## Four faults of ours, now fixed

| Fault | Effect | Fix |
|---|---|---|
| With "home IP for every site" on, each job ran in a private window. That window closed together with the engine. | When you came to tick, the form was gone. | The job runs in the main window, which stays open. |
| The "saved page" was then taken from the last open tab, which was another job. | "Finish it myself" could reopen the wrong form, and you were asked questions from a different application. | The engine saves its own page. If there is no page of this job, nothing is saved. |
| A check that was only loaded counted as a captcha. | You were called to tick something that was not there. | Only a challenge on the screen, or the site's own words, calls you. Otherwise we wait 30 seconds and look for missing fields. |
| After your tick, Submit was not pressed again. | A ticked form could still end as "not submitted". | Submit is pressed once more, then the answer is read. |

The wrong saved page is visible in the 23 December log: four jobs in a row were saved with the identical "9 fields empty,
9 filled". The closing window follows from Playwright's own code (`disposeOnDetach: true`); I have not watched it happen live.

## How it works now

```
form filled from your facts -> Submit
   |
   |- the site confirms ......................... APPLIED, nobody involved
   |- the site names empty fields ............... filled, submitted again
   |- silence, nothing to tick .................. 30 s wait, then missing fields are looked for
   |- a challenge on the screen
         |- you wrote to the bot in the last 15 min ... held 5 min for you
         |- you are away ............................... parked after 25 s, next job starts
                 |
                 '-> one Telegram message in 3 hours lists them all
                       "ticks" -> each form is filled again, submitted, held 4 min
                                  you tick -> Submit -> answer read -> next one
```

Sites where the last attempts all ended at a captcha are tried last, so they do not delay the others.

## The uploaded proposal, point by point

| Proposal | Decision | Reason |
|---|---|---|
| Do not try to bypass captchas | Agreed | Bypassing puts your name and applications at risk and breaks with every update of the check. |
| Tier 1: submit through the ATS API | Not possible for a candidate | Lever, Greenhouse, Ashby and Workable all want a key that only the employer can create. We use their public data to read the form in advance. |
| Tier 2: a persistent browser profile | Adopted now | The main window keeps its cookies. The private window threw them away. |
| Tier 2: check every field before Submit | Already there | Required fields must be filled and read back. |
| Tier 3: pause, notify, resume | Adopted, in a batch | One list and one session instead of a message per job. |
| `CAPTCHA_REQUIRED` state that frees the worker | Already there | Shown as "Waiting for your tick". |
| Question memory with embeddings | Rejected | Fixed rules answer in milliseconds and never pick a similar but wrong fact. |
| Fill at 60-89% confidence and review later | Rejected | A sent application cannot be corrected. |

## What we will not build

- Captcha-solving services, or an AI model that solves the challenge.
- Hiding that the browser is automated, or changing addresses to avoid a check.
- Clicking the box for you.

## Options that would reduce ticks further

1. **Skip Jobgether.** It caused 19 of 43 messages and led to one application. This is the biggest single saving.
2. **Find the same job on the employer's own site.** This already runs for job boards. It cannot work for Jobgether while
   the employer's name is hidden.
3. **Apply by email when the posting itself gives an address.** Many German postings do. It needs your permission,
   because the mail goes out in your name. How many postings have an address is not measured yet.

## What to measure after the release

| Number | Before | Goal |
|---|---|---|
| Minutes spent waiting at captchas, per hour of applying | about 35 (23 Dec) | under 5 |
| Captcha messages per day | 10 (23 Dec, in 1.5 hours) | 8 at most |
| Ticked forms that end as APPLIED | 2 of 28 jobs | most of them |
| Calls with nothing to tick | not counted before | 0 |

## Not proved yet

- None of this has run on a live site. The tests use a simulated site.
- We do not know whether the Workable stops of 23 December showed a real challenge: that engine log was not in the export.
  From now on the engine saves a picture of each stop.
- When only one site goes through your home connection ("auto" mode), its private window still closes with the engine.
  A tick session is not affected, because the engine stays open while you tick.

## Sources

[Lever postings API](https://github.com/lever/postings-api) ·
[Greenhouse Job Board API](https://developers.greenhouse.io/job-board.html) ·
[Ashby applicationForm.submit](https://developers.ashbyhq.com/reference/applicationformsubmit) ·
[Workable: create a candidate](https://workable.readme.io/reference/job-candidates-create) ·
[How Jobgether works](https://jobgether.com/how-jobgether-works)
