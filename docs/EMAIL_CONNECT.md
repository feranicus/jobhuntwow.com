# Connect my email: how every user sends from their own mailbox

Code: `backend/app/mailconnect.py`. Page: Connections, "My email". Test: `tests/test_mailconnect.py`.

## From A to Z, for a user

1. Signs up on jobhw.org, answers the onboarding questions, uploads a resume.
2. Connections, My email. Three buttons:
   - **Connect Gmail**: Google's own page asks "may jobhw.org send email for you?". Yes. Back on jobhw.org.
   - **Connect Outlook**: the same at Microsoft.
   - **Proton or another mailbox: I send it myself**: no permission, nothing to connect.
3. "Send me a test": a short mail from the mailbox to itself.
4. Job Scout: search, "Start Qualifying & Applying". Electronic sorts out and scores the jobs, then writes resume and cover letter for the ones that fit.
5. For each such job it finds the company's website and up to three people, and writes up to four letters.
6. Gmail or Outlook: the letters leave from the user's own mailbox and stand in its Sent folder. "I send it myself": they stand ready in the job on Job Scout: download the two papers, "Open in my email", press Send, "I sent it".
7. One message per job in the chat on the site: to whom.
8. Then the forms, on the employer's own site.
9. Answers of companies arrive in the user's own mailbox. The user moves the card on the Pipeline.

## Rules

- We never see a password. The permission is stored encrypted (vault key, per person) and deleted by "Disconnect" (at Google it is taken back too).
- Sending only. The site can not read the mailbox, so it does not see answers or mails that come back.
- The mailbox is chosen by the account, never by the From line. One mailbox belongs to one account.
- Limits: 100 emails in 24 hours per mailbox (`JHW_CONNECTED_MAILS_DAY`), 10 jobs with letters per user and day (`JHW_CONNECTED_JOBS_DAY`), 100 for all connected users together (`JHW_CONNECTED_JOBS_ALL`). The web search for company and people is paid by the site.
- The permission ended: nothing is sent, the user is told once.
- Main account and members of s4biz.io: as before, through Google Workspace. LinkedIn messages and the home address stay with them.

## Switch on Gmail (the owner, once, about 10 minutes)

1. console.cloud.google.com: a NEW project "jobhw mail" (not the one with the service account).
2. APIs & Services, Library: enable **Gmail API**.
3. Google Auth Platform: Branding (name jobhw.org, home page https://jobhw.org, privacy page https://jobhw.org/privacy, authorised domain jobhw.org). Audience: **External**, then **Publish app**. Data access: add the scope `gmail.send`.
4. Clients, Create client, **Web application**, redirect address exactly: `https://jobhw.org/api/mail/callback/google`
5. Put the client id into `.env`: `GOOGLE_OAUTH_CLIENT_ID=...` and run `python ship.py`: it asks for the client secret (hidden) and stores it.
6. Verification centre: send the app to Google for checking (sensitive scope: a short video of the button and the reason). Until it is approved a user sees "Google hasn't verified this app" and at most 100 people in total can connect (support.google.com/cloud/answer/15549945, read 29 Dec 2026). No security assessment is needed for sending only (developers.google.com/workspace/gmail/api/auth/scopes).

## Switch on Outlook (the owner, once)

1. entra.microsoft.com, App registrations, New registration, "any organizational directory and personal Microsoft accounts", redirect (Web): `https://jobhw.org/api/mail/callback/microsoft`
2. API permissions, Microsoft Graph, Delegated: `Mail.Send`, `email`, `offline_access`, `openid`, `profile`.
3. Certificates & secrets: new client secret. `MS_OAUTH_CLIENT_ID=...` into `.env`, `python ship.py` asks for the secret. It runs out after the time chosen there (24 months at most): make a new one before.

## Not built

- Automatic sending from paid Proton: its SMTP tokens need a paid plan with an own domain (proton.me/support/smtp-submission), and DigitalOcean blocks the mail ports (docs.digitalocean.com/support/why-is-smtp-blocked). It needs a small relay server at another company.
- Reading answers of connected mailboxes.
