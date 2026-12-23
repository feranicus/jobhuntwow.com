# Architecture review, 23 December 2026

Two proposals were reviewed: a self-hosted stack (PostgreSQL 18 + pgvector + Valkey) and a Supabase + Redis stack.
The question was which one makes form filling faster, more accurate and free of questions. Every number below comes
from Electronic's own logs.

## Where the time goes

| Measured | Value |
|---|---|
| Apply phase on 23 Dec | 17 attempts, 91 minutes, 1 application sent |
| The one that was sent | 43 seconds |
| Waiting for a person at a captcha page (Workable 4, Lever 3) | 53 minutes |
| Waiting for a person to answer a question | 36 minutes |
| "database is locked" in the logs | 0 |
| A known answer read from candidate.md | about 3 ms |
| Resume reviewer (mistral-3-14B), 512 calls | median 50 s, 95th percentile 110 s |
| Resume author (deepseek) | 3.5 s |
| Form agent (Nemotron 3.5 Super VL), short plan | about 2 s |

89 of 91 minutes were spent waiting for a person. No database makes that shorter.

## Decision

| Proposal | Decision | Why |
|---|---|---|
| PostgreSQL 18 | Not now | One worker writes; SQLite never blocked. Reconsider with several workers writing at once, or when "database is locked" appears. |
| pgvector | Not now | He has a few hundred facts. Rules match them in milliseconds and always give the same answer; a nearest-vector match can return the wrong fact with confidence. |
| Valkey / Redis | Not now | The queue holds tens of jobs and already has leases. |
| Supabase | No | It would move his personal data to another company and gain no speed. |
| Fixed facts before any model | Adopted | `flows/known.py`, then `flows/answerbook.py`. |
| Short, capped model calls | Adopted | Form agent answers are capped; the reviewer has 35 seconds. |
| Read a field back after writing it | Already there | |
| Always stop before Submit | Rejected | He authorised full submission on 21 July 2026. |

## What was built instead

1. Nobody at the phone: a captcha page is held 25 seconds, then parked. The queue goes on.
2. One Telegram message in three hours lists the parked ones. "ticks" opens them one after another.
3. A site that ended at a captcha three times in a row, with no success, is sent last.
4. Resume review: the fast model first, the old one when it gives no usable review.
5. Employment, current salary, references, Telegram nickname and German level are answered from candidate.md.

## Limits

- A captcha needs his tick. Electronic does not solve or avoid one. Every other application can go out without him.
- The fast reviewer has not reviewed a real resume in production yet. The run log names which model reviewed each one.
- The gain has to be measured after the release: applications sent per hour, and minutes spent waiting.
