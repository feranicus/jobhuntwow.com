---
# CANDIDATE PROFILE — single source of truth for ALL Workday form fields.
# This file is co-located with the ats-workday skill. The agent MUST read it
# before applying and pull every answer from here. DO NOT ask the user for any
# field that appears in this file. DO NOT invent data not present here.
# Last confirmed: 2026-07-19 (Evgeny Vainshtein).
---

# Candidate Profile — Evgeny Vainshtein

## identity
- full_name: Evgeny Vainshtein
- first_name: Evgeny
- last_name: Vainshtein
- gender: Male            # self-disclosure; required on Voluntary Disclosures despite "optional" label
- linkedin: https://www.linkedin.com/in/feranicus/

## contact
- email: evgeny@s4biz.io
- phone: "+49 15785541545"
# MEASURED FROM THE OPERATOR'S OWN RECORDING, 2026-08-17. On Workday AND Greenhouse the box above is
# REJECTED: the Accenture recording shows `+49 157 8551545`, `+49 1578551545` and `1578551545` each
# producing `Error Phone Number`, and only `15785541545` accepted. The country code belongs in the
# country selector, never in the text. Adapters call `greenhouse.phone_national()` / the same rule in
# workday, so `phone` above stays canonical for documents and CVs and `phone_national` is what a form
# receives. Do not "fix" the value above to match — a CV needs the international form.
- phone_national: "15785541545"
- phone_country: "Germany"
- phone_type: Mobile
- country: Germany
- address_line: Hermann-J.-Bach-Weg 16
- city: Friedberg
# Greenhouse's Location (City) box is an ASYNC react-select: he typed "Friedberg 61169", got NO
# options, and retyped "Friedberg" -> "Friedberg, Hesse, Germany". Query with the city ALONE.
- city_query: Friedberg
- state_region: Hessen
- postal_code: "61169"
- land_bundesland: ""     # optional — leave blank

## workday_account
- email: evgeny@s4biz.io
- password_env: HERMES_ATS_WORKDAY_PASSWORD   # stored secret; reuse on every Workday apply
- former_ge_vernova_employee: "No"
- how_did_you_hear: "LinkedIn"        # select under "Job Board" cascade

## resume
- path: C:\Users\feran\Downloads\Resumes and positions\jevpreDE2025_updated.pdf
- note: ATS-friendly PDF (reportlab). Contains current Colt 2026 role + ZEDEDA certs.

## education
- edu_1:
    school: Champlain College
    degree: "Bachelor of Science (B.S.)"
    field_of_study: Computer Science
    from_year: 2000
    to_year: 2003
    location: Burlington, VT, USA
- edu_2:
    school: The ORT Ashdod Technological School for Naval Officers
    degree: Diploma
    field_of_study: "Navy Officer Practical Engineering (Marine Electricity)"
    from_year: 1995
    to_year: 2000
    location: Ashdod, Israel
- cert_1:
    name: AWS Certified Cloud Practitioner
    issuer: Amazon Web Services
    from_year: 2021
    to_year: 2022

## work_experience
- work_1:
    title: "Principal Technical Architect — Cyber, Cloud, Digital Transformation & AI (Presales Director)"
    company: Stars4Business OÜ
    currently_work_here: true
    from_month: 1
    from_year: 2016
    to_month: ""
    to_year: ""
    description: >-
      Senior T&T director-level freelance across DACH — multi-million cloud
      transformations (AWS/Azure/GCP), DevSecOps, zero-trust security,
      Kubernetes (EKS/AKS), and offensive-cyber programs.
- work_2:
    title: "Cyber Security Client Partner"
    company: Colt Technology Services
    currently_work_here: true
    from_month: 2
    from_year: 2026
    to_month: ""
    to_year: ""
    description: >-
      Client partner for cyber-security solutions across DACH enterprise
      accounts (per LinkedIn export, Feb 2026–Present).
- work_earlier_note: >-
    Earlier roles at Telefónica / AWS, RedHat, NetApp, ENEA, Luxair — NO clean
    dates available; do NOT invent. Omit from structured form fields unless the
    candidate supplies dates; the uploaded CV covers them.

## skills
- Zero Trust / SASE / SD-WAN
- SIEM / XDR / MDR
- IAM / PAM
- CSPM / CWPP
- DevSecOps
- AWS / Azure / GCP
- Kubernetes (EKS / AKS)
- Terraform / Ansible
- Digital Transformation
- Program & Transition & Transformation Management
- MEDDPICC
- GDPR / DORA / NIS2
- Top Skills (LinkedIn): Cybersecurity, Linux, Kubernetes

## application_questions (Workday screening — match by question substring)
- non_competition_agreement: "No"
- confidential_proprietary_info: "Yes, I agree."
- legally_authorized_to_work: "Yes"
- former_government_employee: "No"
- immediate_family_government: "No"   # TRUTHFUL. Answering "Yes" spawns an extra required question — avoid.
- communication_method: "Email"
- consent_terms: CHECKED

## notes
- Never submit bad data. At Review, verify every field against this file.
- Auto-submit at Review is ENABLED (user override 2026-07-19). Only PAUSE for
  email-verification during account creation.

# ============================================================================
# UNIVERSAL BLOCKS — so this ONE file serves every ATS, not just Workday.
# Agents READ this file; they never ask for a field present here.
# "ASK" = genuinely unknown -> ask the candidate ONCE, then write the answer back here.
# ============================================================================

## work_authorization
- authorized_countries: [Germany, EU]
- authorized_in_germany_eu: "Yes"
- requires_visa_sponsorship: "No"
- work_permit_type: "EU / German work authorization"
- authorized_in_us: "No"
- authorized_in_uk: "No"
- subject_to_export_control: "No"
- immediate_family_in_government: "No"
- security_clearance: "None"

## us_presence
# HIS RULE, 2026-12-11: for every job with a US employer / US location. He owns CyberGod LLC (Delaware;
# address = its registered office, per the Certificate of Formation). He does NOT live in the US and
# needs no US visa: he works remotely from Europe/Israel during US hours, or B2B through the LLC.
# He also has companies in Germany, Portugal and Estonia.
- us_company: CyberGod LLC
- us_address_line: 16192 Coastal Highway
- us_city: Lewes
- us_state: Delaware
- us_state_code: DE
- us_postal_code: "19958"
- us_country: United States
- us_phone: "+13025157794"
- us_phone_national: "3025157794"
- us_salary_expectation_usd: "130000"
- us_resides_in_us: "No"                 # he lives in Europe; the Delaware address is his COMPANY's
- us_residence_answer: Delaware          # HIS RULE (2026-12-11): a "which US state do you reside in" box gets his
                                         # company's state; the cover letter says plainly he works from Europe via B2B
- us_requires_visa_sponsorship: "No"     # ALWAYS No - he will not work FROM the US
- us_authorized_to_work_in_us: "No"      # as written in work_authorization; he works remotely from Europe
- us_cover_letter_note: "I work remotely from Europe during EU working hours, so no US visa or sponsorship is needed. I can be engaged on a B2B contract through my US company, CyberGod LLC (Delaware), or through my companies in Germany, Portugal or Estonia."

## logistics
- salary_expectation: "150000"
- salary_currency: EUR
- notice_period: "1 month"
- earliest_start_date: ASK
- willing_to_relocate: "Open within Germany"
- remote_preference: "Remote or hybrid; Frankfurt Rhine-Main on-site"
- willing_to_travel_pct: "20"
- currently_employed: "Yes"

## eeo_voluntary
- gender: Male
- veteran_status: "I am not a protected veteran"
- disability_status: "I do not wish to answer"
- race_ethnicity: White                # his own declaration, 2026-12-11
- hispanic_latino: "No"
- eeo_note: "Voluntary self-identification; declining is always acceptable."

## languages
- English: Fluent
- German: Fluent
- Russian: Fluent
- Hebrew: Fluent

## links
- linkedin: https://www.linkedin.com/in/feranicus/
- website: https://cybergod.ai
- portfolio: https://feranicus.com/me
- github: https://github.com/feranicus

## documents
- resume_default: "C:\\Users\\feran\\Downloads\\Resumes and positions\\Evgeny Vainshtein - CV 2026.pdf"
- resume_master_html: "agent/templates/resume.html"  # CSS source; facts in resume_data.json
- cover_master_html: "agent/templates/cover_letter.html"
- resume_tailored: ""
- cover_letter_tailored: ""
- note: "Tailored files are regenerated per job description; paths written back here."

## screening_defaults
# DECLARED BY THE CANDIDATE IN HIS OWN RECORDING, okx_greenhouse.py (2026-08-17). These are the
# answers HE chose on a real EEOC block, so they are a written declaration, not a guess -- which is
# exactly the standard `flows/choose.py` requires before a self-declaration may be answered without
# asking him. A model is never allowed to decide any of these; without this block the engine asks.
- how did you hear about us: LinkedIn
- how_heard: LinkedIn
- source: LinkedIn
# Ashby asks this as a radio on most boards; answering it from here is what keeps it off Telegram.
- years_account_executive: "7+"
- years_experience: "20+"
- legal gender: Male
- gender: Male
- pronoun: He/Him/His
- pronouns: He/Him/His
- race: White
- ethnicity: White
- protected veteran: I am not a protected veteran
- veteran status: I am not a protected veteran
- disability: No, I do not have a disability
- hispanic or latino: No
- work authorisation: Yes
- legally authorised to work: Yes
- require sponsorship: No
- visa sponsorship: No
- how_did_you_hear: "LinkedIn"             # if LinkedIn is not offered, take the FIRST real option - it does not matter
- former_employee_of_company: "No"
- non_compete_restrictions: "No"
- agree_to_terms: "Yes, I agree."
- preferred_contact_method: Email
- referred_by: ""
- previously_applied: "No"
# The questions NTT (Phenom) asks on step 2. Same wording recurs across most ATS, so answering
# them here stops the model inventing a value 14 times in a row.
- worked_for_company_before: "No"          # ALWAYS No - any "have you worked here before, directly or indirectly / via an agency" question
- current_employee_of_company: "No"         # ALWAYS No, on every form
- willing_to_accept_travel_assignment: "Yes"  # ALWAYS Yes
- willing_to_relocate: "No"                 # ALWAYS No (Frankfurt/DACH commute + remote)
- bound_by_noncompete_or_confidentiality: "No"  # ALWAYS No
- available_start_date: "2026-08-20"       # ALWAYS one month from the application date
- notice_period: "1 month"
- requires_visa_sponsorship: "No"          # EU work authorisation, no sponsorship needed
- salary_expectation_eur: "150000"          # EUR gross p.a.; state the number when asked
- IF AN OPTION IS NOT LISTED: choose the closest available option; never leave a required
  screening question empty and never invent an employer, date or figure.

## ats_accounts
- workday:        {email: evgeny@s4biz.io, password_env: HERMES_ATS_WORKDAY_PASSWORD}
- successfactors: {email: evgeny@s4biz.io, password_env: HERMES_ATS_SF_PASSWORD}
- oracle_hcm:     {email: evgeny@s4biz.io, password_env: HERMES_ATS_ORACLE_PASSWORD}
- icims:          {email: evgeny@s4biz.io, password_env: HERMES_ATS_ICIMS_PASSWORD}
- greenhouse:     {email: evgeny@s4biz.io, password_env: ""}
- adp:            {email: evgeny@s4biz.io, password_env: HERMES_ATS_ADP_PASSWORD}
- ukg:            {email: evgeny@s4biz.io, password_env: HERMES_ATS_UKG_PASSWORD}
- note: "Passwords live ONLY in env/secret store, never in this file."
# HIS RULE, 2026-12-11: sign in / sign up with these, in THIS order; when a site rejects one, the next.
# The password is NOT here: he sets it once in Telegram with /password (kept by atscreds, out/ only).
- login_emails: feranicus@s4biz.io, feranicus@gmail.com, evgeny@s4biz.io
