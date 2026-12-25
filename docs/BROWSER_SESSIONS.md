# Kept browser sessions, and the canary that says whether they help

25 December 2026. Built from "Browser Continuity, Fingerprint Hardening & Production Validation Spec". Everything here is OFF until
you start a canary.

## What was already there

The spec assumes a cold, headless Chromium for every job. Ours is not: the live window is the real Google Chrome, headed, on a
virtual screen, with its profile on a docker volume (`agent/run-chrome.sh`). Ordinary cookies already survive. Three things did not:

| Lost | When | Now |
|---|---|---|
| Session cookies (no expiry date) | at every restart of Chrome, which is every 10 jobs | put back after the restart |
| The whole session of the private window | at the end of every job that goes through your PC in "auto" mode | saved every 60 s and at the end, loaded for the next job |
| The step of a half-filled wizard (`sessionStorage`) | when you finish a form later | put back, only on the same site |

## The canary: 30 real jobs

```
python ship.py                  1. bring this version live (once)
python ship.py --canary 30      2. the next 30 jobs use the kept sessions
python ship.py --canary report  3. at any time: the numbers so far
```

* Step 2 deploys and restarts nothing. It writes one small file on the test server.
* Jobs you are not asked about go by themselves. To fill the canary faster, answer `send` on Telegram: the repaired
  applications that wait for your word count too.
* After 30 jobs it stops by itself, goes back to the old way and sends the report on Telegram.
* A job that fails through our own fault (your PC off, Chrome down) does not use up a place.

The report compares with the 30 jobs before the start: confirmed by the site, human checks met, how long your tick took, steps, time,
our own faults, and confirmed per site. It says BETTER only when luck explains the difference in fewer than 1 of 20 cases. With 30 jobs that
needs a big step, for example from 6 to 15. NOT PROVEN is the likely answer for a small effect; then run 100.

Two limits. "Before" also ran an older version of the agent, so start the canary some 30 jobs after this release if you want a clean
comparison. And another mix of sites moves the numbers as much as the browser does; the per-site lines show it.

## Switches, and the way back

| Setting | Where | Meaning |
|---|---|---|
| `python ship.py --canary off` | your PC | **back to the old way from the next job on. One command, no deploy** |
| `JHW_PERSISTENT_PROFILE=1` | `agent/.env`, then `python ship.py` | always on, after a good canary |
| `JHW_PERSISTENT_PROFILE=0` | same | never, whatever a canary says |
| absent | | off, except during a canary |

Saved sessions: `/opt/jhw-autopilot/out/browser_profiles/`, readable by root only, never in git.

## Rules in the code

* One folder per person and country (`agent/flows/session_keep.py`). A folder made in Germany is refused in Israel. The country is measured, not set.
  Cannot be measured: the job runs the old way and counts as "before".
* In another country the live Chrome gets a profile of its own and the clock of that place, so dates in forms are right.
* Another user's worker has its own folder, which is wiped with everything else after use.
* A cookie the browser holds is never overwritten. Nothing older than a week is used. Tidying the tabs touches no cookie.
* Before Chrome starts, whatever a crash left running is ended: one Chrome per profile.

## What was left out of the spec, and why

| Item | Decision |
|---|---|
| Patchright (hides that the browser is automated) | Not built. It exists to get past the sites' bot detection. |
| External captcha solver, also as a switched-off adapter | Not built. It answers a check for a human with something that is not one. |
| `JHW_PATCHRIGHT`, `JHW_CAPTCHA_SOLVER` | Do not exist. A switch without a function would only mislead. |
| Real Chrome, headed, Xvfb, no fixed window size | Already there. |
| "Is the browser there, is your PC there" before every job | Already there since 24 December (`preflight`, `BROWSER_DOWN`). |

The human check stays your tick (`ticks` on Telegram). New is that it is measured: how often, on which site, how long. If a site
asks every time, the numbers will say so, and the ways around it are the employer's own site and the mail, both built.

Not proven yet: no run in a real Chrome. The tests use stand-ins for the browser; the canary is the first real use.
Tests: `tests/test_browser_sessions.py`.
