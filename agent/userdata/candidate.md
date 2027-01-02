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
- phone: "+4915785541545"          # HIS number (2026-12-12). CVs and plain phone boxes get this.
# A form with a SEPARATE country selector gets +49 / Germany in the selector and phone_national in
# the number box (Workday and Greenhouse reject a number that repeats the country code there).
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
- cert_2:
    name: ZEDEDA Certified Edge Computing Associate, Edge Administration Specialist and Edge Orchestration Essentials
    issuer: ZEDEDA

## work_experience
# GENERATED from his baseline resume (agent/userdata/baseline_resume.*) by `python ship.py` -
# one to one with it: edit the BASELINE, never this section (baseline.sync_candidate rewrites it).
- work_1:
    title: "Founder and Senior Programme Manager, Cloud and AI"
    company: S4Biz Group OÜ
    currently_work_here: true
    from_year: 2024
    to_year: ""
    description: >-
      Post-M&A transition and transformation for a major plastics manufacturer, three merged businesses across
      the US and EU: Cloud Centre of Excellence built, 200 applications migrated to Microsoft Azure, CI/CD built
      from scratch on Azure DevOps, and three ERP systems consolidated onto one Microsoft Dynamics. Major EU
      airline: Cloud Centre of Excellence created, two data centres migrated to Microsoft Azure, MuleSoft
      replaced by Azure Logic Apps, ERP migrated to Microsoft Dynamics. Volkswagen D3 edge programme: over
      10,000 edge points of presence across more than 140 countries on K3s and EVE-OS with Fortinet Secure
      SD-WAN, rollout, lifecycle management and observability. New database software development programme for
      50 million subscribers at a major telecommunications provider: functional and technical specification,
      cross- functional streams across data modelling, OSS, CI/CD and migration, delivered to go-live.
      herkos.net, AI attack-surface management and EU compliance SaaS in production: a company name in, a
      board-grade cyber risk package out, zero packets to the target; risk priced with FAIR; NIS2, CRA and EU AI
      Act checks. jobhw.org: 24/7 AI job-application agent on LangGraph, Playwright and Stagehand; six
      serverless models by API, from DeepSeek to Kimi; Python, React.
- work_2:
    title: "Senior Customer Solutions Manager, Telecom"
    company: Amazon Web Services (AWS)
    currently_work_here: false
    from_year: 2021
    to_year: "2024"
    description: >-
      Telefónica Germany, EUR 200M+: 400 plus applications moved from three data centres to AWS, including ERP,
      OSS and BSS and Oracle to PostgreSQL, with CI/CD and security rebuilt. Tech Mahindra and Wipro delivered
      to one plan, one dependency map and one risk register.
- work_3:
    title: "Global Cloud Architect"
    company: NetApp
    currently_work_here: false
    from_year: 2020
    to_year: "2021"
    description: >-
      Hybrid-cloud, storage and data-protection architectures for large enterprises, business case to approved
      design.
- work_4:
    title: "Principal NFV Telecom Manager"
    company: Red Hat
    currently_work_here: false
    from_year: 2019
    to_year: "2020"
    description: >-
      Deutsche Telekom and Orange: a portfolio of 26 programmes at 135% of target, vEPC, vIMS, SDN, SD-WAN,
      OpenShift Kubernetes and IT clouds, including the OpenStack private clouds behind the EPC core and IMS
      voice.
- work_5:
    title: "Business Development Manager"
    company: Canonical Ltd
    currently_work_here: false
    from_year: 2016
    to_year: "2018"
    description: >-
      Ubuntu cloud line across EMEA: NFV, private and public cloud, containers, PaaS, OpenStack and Kubernetes.
      Displaced Cisco, VMware and NetApp at a national defence ministry and a defence radar manufacturer, both
      onto an Ubuntu OpenStack private cloud.
- work_6:
    title: "Senior Solutions Sales Manager, IT, NFV and Big Data, EMEA Elite Team"
    company: Huawei Technologies
    currently_work_here: false
    from_year: 2014
    to_year: "2016"
    description: >-
      Data centre, OpenStack, NFV, PaaS and big-data platforms sold and delivered to tier-1 carriers, leading
      the presales teams behind them. Western Europe Data Centre Award, 2015.
- work_earlier: >-
    Earlier career: Evolving Systems, programme manager for MTS Russia on subscriber provisioning and M2M · presales and sales engineering at Cogent Communications, a tier-1 ISP in Frankfurt, technical owner for 12 global account managers · Mobotix AG, IP video for projects above 400 cameras across CIS · WaveIP, OFDM wireless professional services · Telmap (Intel), navigation delivered to MTS, Vodafone, Orange and Airtel · Starhome (Comverse), GSM value-added services for tier-1 operators · ComServe LR Group, Angola, WiMAX built from nothing for MSTelcom and Sonangol plus the national RF spectrum programme · Verint (Comverse), SIGINT integration abroad including LUKOIL · D-Link, technical country manager at CTO level · Bezeq International, wireless and firewall support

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
- AI: LangGraph agents, Exa.ai AI search, Playwright, Stagehand, multi-model voting (DeepSeek, Kimi, Mistral, Nemotron, GPT-OSS)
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
# HIS WORDS, 2026-12-12: Latvian citizenship = automatic work permit in every EU country AND Switzerland;
# Israeli citizenship = automatic work permit in Israel. No sponsorship is needed in any of them.
- citizenship: Latvian (EU) and Israeli
- authorized_countries: [EU, Switzerland, Israel]
- authorized_in_germany_eu: "Yes"
- authorized_in_switzerland: "Yes"
- authorized_in_israel: "Yes"
- requires_visa_sponsorship: "No"
- work_permit_type: "EU citizen (Latvia) - no permit needed in the EU or Switzerland; Israeli citizen - no permit needed in Israel"
- authorized_in_us: "No"
- authorized_in_uk: "No"
- subject_to_export_control: "No"
- immediate_family_in_government: "No"
- security_clearance: "None"

## us_presence
# HIS RULE, 2026-12-11: for every job with a US employer / US location. He owns CyberGod LLC (Delaware;
# address = its registered office, per the Certificate of Formation). He does NOT live in the US and
# needs no US visa: he works remotely from Germany during US/Canadian hours, B2B through the LLC.
# He also has companies in Germany, Portugal and Estonia.
- us_company: CyberGod LLC
- us_address_line: 16192 Coastal Highway
- us_city: Lewes
- us_state: Delaware
- us_state_code: DE
- us_postal_code: "19958"
- us_county: Sussex                      # the county of Lewes, Delaware
- us_country: United States
- us_phone: "+13025157794"
- us_phone_national: "3025157794"
- us_salary_expectation_usd: "130000"
- us_resides_in_us: "No"                 # he lives in Europe; the Delaware address is his COMPANY's
- us_residence_answer: Delaware          # HIS RULE (2026-12-11): a "which US state do you reside in" box gets his
                                         # company's state; the cover letter says plainly he works from Europe via B2B
- us_requires_visa_sponsorship: "No"     # ALWAYS No - he will not work FROM the US
- us_authorized_to_work_in_us: "No"      # as written in work_authorization; he works remotely from Europe
# HIS WORDS, 2026-12-28 (his letter "Working with US companies (B2B)") - printed by CODE as its own paragraph in EVERY cover letter for a US or CANADIAN job
- us_cover_letter_note: "I provide my services through my US company, CyberGod LLC, registered in Delaware (16192 Coastal Highway, Lewes, DE 19958), on a B2B contract basis. Your company would engage CyberGod LLC as an independent contractor under a standard Master Services Agreement and Statement of Work, which requires no visa sponsorship, no relocation and no US payroll on your side. I am based in Germany and available during US and Canadian business hours. I have been employed by leading US technology companies while based in Europe: AWS, Red Hat and NetApp, each a Gartner Magic Quadrant leader in its field."

## b2b_presence
# HIS WORDS, 2026-12-26 - printed by CODE as its own paragraph in every cover letter for a job in the UK or another country outside the EU
# (not US, Canada, Israel: they have their own). It replaces a sentence a model had written: "I do not hold UK right to work".
- b2b_cover_letter_note: "I run my own companies and can start as a freelancer on a B2B contract through my Estonian company, Stars4Business OÜ, so no visa or sponsorship is needed on your side. The company has held contracts with many UK companies, among them Canonical, the maker of Ubuntu Linux, and Colt Technology Services. I work remotely from Germany and align my working hours with your team."

## il_presence
# HIS RULE, 2026-12-12: for every job in ISRAEL - his Israeli address and phone.
- il_address_line: Sivan 8
- il_city: Ashdod
- il_postal_code: "77000"
- il_country: Israel
- il_phone: "+972522982913"
- il_phone_national: "0522982913"
- il_phone_country_code: "+972"
- il_salary_expectation: "30000"           # HIS WORDS 2026-12-12: minimum 30,000 NIS PER MONTH
- il_salary_currency: ILS
- il_salary_period: month
- il_salary_annual_ils: "360000"           # = 12 x 30,000, for a form that asks a YEARLY figure
- il_authorized_to_work: "Yes"             # Israeli citizen
- il_requires_visa_sponsorship: "No"
- il_residence_answer: Ashdod, Israel
# HIS WORDS, 2026-12-28 (his Israeli CV) - printed by CODE as its own paragraph in every English cover letter for a job in Israel
- il_cover_letter_note: "I returned to Israel after 16 years in Germany. I am an Israeli citizen, so no visa or work permit is needed on your side."

## job_focus
# HIS WORDS, 2026-12-26 - put in front of every model that scores a job for him
- wants: "AI roles (AI project, product, program, strategy, transformation, solutions), innovation (cyber, AI, cloud), project or programme management, presales and sales engineering at any level from senior up, any director, head of or VP role in IT, telecom, cloud or cyber security, senior business development (director, head of, VP), telecom projects such as fibre rollout"
- does_not_want: "very technical hands-on roles such as SRE, DevOps, software or security engineer; consultant; architect with many technical responsibilities; jobs in India, Latin America, Eastern Europe (Poland, Ukraine, Bulgaria and so on), they pay too little"

## letter_header
# HIS WORDS, 2026-12-28 - as on his v5 letter: the yellow WhatsApp line, the links and the minimum salary, printed by CODE on every resume and letter
- whatsapp_eu: "+49 157 8554 1545"
- whatsapp_us: "+1 302 515 7794"
- whatsapp_il: "+972 52 298 2913"
- portfolio: "feranicus.github.io/feranicus=https://feranicus.github.io/feranicus/"
- references: "AWS=https://feranicus.github.io/feranicus/AWS%20Amazon%20Recommendation%20letter.pdf | Red Hat=https://feranicus.github.io/feranicus/Redhat%20Reference%20Letter.pdf | NetApp=https://feranicus.github.io/feranicus/Netapp%20reference%20recommendation%20letter.pdf | Huawei=https://feranicus.github.io/feranicus/Huawei%20Referrence%20Letter.pdf"
- certificates: "B.Sc. diploma, Champlain College=https://feranicus.github.io/feranicus/Champlain.jpg | AWS Certified Cloud Practitioner=https://feranicus.github.io/feranicus/AWS%20Certified%20Cloud%20Practitioner%20certificate%20%281%29%20%282%29.pdf"
- min_salary_eu_en: "Minimum salary: EUR 120,000 gross base per year."
- min_salary_eu_de: "Mindestgehalt: 120.000 EUR brutto Grundgehalt pro Jahr."
- min_salary_us_en: "Minimum salary: USD 130,000 gross base per year."
- min_salary_il_en: "Minimum salary: ILS 30,000 gross per month."

## role_focus
# HIS WORDS, 2026-12-28 - which facts lead the resume and letter for a role of that kind (backend/app/wanted.py picks them)
- role_presales: "Presales leader and sales engineer for years: presales and sales engineering at Cogent Communications (technical owner for 12 global account managers) and leading the presales teams at Huawei."
- role_quota: "Was responsible for quota in large companies such as Canonical and Colt."
- role_telecom: "Telecom background with B2B carriers and vendors: Cogent Communications and Colt (B2B internet and network carriers), Bezeq International, Huawei (DWDM and carrier networks), and agent for BTI Systems (optical networking)."
- role_founder: "Built several companies from scratch: SIA Enterfreelance, Stars4Business OÜ, S4Biz UG, S4Biz LDA and CyberGod LLC."
- role_ai: "Built two AI products from the first line and runs them in production: herkos.net, AI attack-surface management and EU compliance, where several models from different vendors vote and code decides; and jobhw.org, an AI agent that searches, scores, writes and applies for jobs 24 hours a day."
- role_ai_stack: "AI stack used every day: LangGraph agents with retries and proof, Playwright and Stagehand browser automation, Exa.ai AI search, and the models DeepSeek, Kimi, Mistral, Nemotron, GPT-OSS and Jev by API, each chosen by measured quality and price."

## logistics
- salary_expectation: "120000"             # HIS WORDS 2026-12-14: Germany / EU, EUR gross BASE per year
- salary_plus_bonus: "Yes"                # HIS WORDS 2026-12-14: "+ bonus if there is a place for bonus"
- salary_currency: EUR
- notice_period: "1 month"
- earliest_start_date: ASK
- willing_to_relocate: "Open within Germany"
- remote_preference: "Remote or hybrid; Frankfurt Rhine-Main on-site"
- willing_to_travel_pct: "20"
- currently_employed: "Yes"               # HIS WORDS 2026-12-23: "I'm still at S4Biz group"

## eeo_voluntary
- gender: Male
- veteran_status: "I am not a protected veteran"
- disability_status: "No, I do not have a disability"   # his own declaration, 2026-12-12
- race_ethnicity: White                # his own declaration, 2026-12-11
- hispanic_latino: "No"
- eeo_note: "Voluntary self-identification; declining is always acceptable."

## languages
# ONE HOME for his languages (flows/standing.py reads it). Level None = he does NOT speak it:
# postings that require it are rejected at qualify, and 'Do you speak X?' is answered No without asking.
- English: Fluent
- German: B2       # HIS WORDS 2026-12-23: "German level B2"
- Russian: Fluent
- Hebrew: Fluent
- French: None   # HIS WORDS 2026-12-13/14: "I do not speak French", never apply to French positions

## links
- linkedin: https://www.linkedin.com/in/feranicus/
- website: https://herkos.net
- portfolio: https://feranicus.github.io/feranicus/   # HIS WORDS 2026-12-25
- github: https://github.com/feranicus

## cover_letter
# HIS WORDS, 2026-12-19: reason #1 of EVERY cover letter's top five, word for word (backend doclang.signature).
# A German posting gets signature_reason_de. Edit here; it ships to the twin with `python ship.py --autopilot`.
- signature_reason: "What sets me apart from every other applicant. I am a Getting Things Done bulldozer. I love the technology, so my hands stay dirty, and I never leave my team behind. When it is needed, like a good magician, I will pull a mammoth out of the hat, whatever it takes."
- signature_reason_de: "Was mich von allen anderen Bewerbern unterscheidet. Ich bin ein Getting-Things-Done-Bulldozer. Ich liebe die Technologie, deshalb mache ich mir weiterhin die Hände schmutzig, und ich lasse mein Team nie im Stich. Wenn es darauf ankommt, ziehe ich wie ein guter Zauberer ein Mammut aus dem Hut, koste es, was es wolle."
- letter_reasons_de: "Vier Marktführer von innen. | Huawei bei Netzwerk und Sicherheit, NetApp bei Storage, AWS bei Cloud, Red Hat bei Containern. Ich war bei allen vier angestellt, nicht Kunde, und kenne ihre Plattformen von der technischen Seite. || Programme in seltener Größe. | Über 400 Anwendungen und mehr als 200 Mio. EUR auf dem Weg zu AWS, mit zwei globalen Systemintegratoren nach einem Plan; dazu über 10.000 Edge-Standorte in 140 Ländern auf K3s mit Fortinet Secure SD-WAN. || Zwei KI-Produkte im Betrieb. | Herkos (https://herkos.net) für Angriffsflächen und EU-Compliance und jobhw.org (https://www.jobhw.org), ein KI-Agent für Bewerbungen. Jedes Modell wird nach dem Ergebnis für das Geschäft ausgewählt. || Entwicklung von Anfang bis Ende. | Ich schreibe das Fach- und das technische Konzept selbst, baue CI/CD mit Sicherheitsprüfungen auf Azure DevOps und programmiere weiterhin in Python, React und Go."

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
- salary_expectation_eur: "120000"          # EUR gross BASE p.a. + bonus (his words, 2026-12-14)
- IF AN OPTION IS NOT LISTED: choose the closest available option; never leave a required
  screening question empty and never invent an employer, date or figure.

# HIS STANDING ANSWERS, 2026-12-13 (Telegram): "I do not have any relatives in any company for future jobs";
# "my motivation you need to always take from the cover letter for this job".
- relatives_working_at_employer: "No"
- motivation_to_apply: "use the tailored cover letter written for THIS job (its text, not a summary)"

## quick_answers
# ADDED 2026-12-23 from his CV v4, his LinkedIn export, his portfolio and his own Telegram answers since August.
# flows/known.py answers these in any wording, with no model and no message.
- title_salutation: Mr                        # he answered "1" (Mr), 13 Dec
- preferred_first_name: Evgeny
- preferred_last_name: Vainshtein
# his date of birth is in candidate_private.md: this file is in the PUBLIC repository, that one never is
- highest_degree: "Bachelor's Degree"         # B.Sc. Computer Science, Champlain College
- school: Champlain College
- field_of_study: Computer Science
- education_start_year: "2000"
- graduation_year: "2003"
- id_number_policy: "Will be provided at offer stage"   # he does not give his passport / ID number to websites
- referred_by_answer: LinkedIn                # nobody refers him; he always finds jobs on LinkedIn
- lives_in: Germany                           # Friedberg, Hesse (Frankfurt Rhine-Main)
- other_languages: "None"                     # only the languages listed in ## languages
- core_stack: "Python, Go, C-Sharp, React; Claude, Kimi, Gemma, DeepSeek, Mistral, GPT-OSS, Jev; LangGraph, Playwright, Stagehand, Exa.ai AI search"   # his answer, 13 Dec
- pm_methodology: "Agile, Scrum and classic waterfall"
- pm_certification: "Yes, Google Project Management Certification"
- customer_projects_led: "Three large ERP and cloud transformations end to end: Telefonica Germany (400+ applications and several ERP systems, about EUR 200M, 2.5 years), a post-merger consolidation of three ERP systems into MS Dynamics, and an airline migration from its old ERP to MS Dynamics."
- energy_industry_knowledge: "Yes. I hold a practical engineering degree in electricity."
- past_employers: "S4Biz Group, Stars4Business, Colt Technology Services, ZEDEDA, Intellexa, Amazon Web Services, Tosca, Enea Openwave, NetApp, Red Hat, Canonical, Enecuum, Enterfreelance, Huawei Technologies, Evolving Systems, Cogent Communications, Mobotix, WaveIP, Telmap, Starhome, ComServe LR, Extricom, Verint, D-Link, Bezeq International"   # his LinkedIn: "have you ever worked at X" is Yes for these, No for every other company

- work_arrangement: Remote                    # he rejects hybrid jobs (his rule); asked on Ashby forms
- telegram_nickname: feranicus                # his answer, 23 Dec
- current_employer: S4Biz Group
- reason_for_leaving: "I have not left. I am still working at S4Biz Group."   # his answer, 23 Dec
- current_salary_eur: "120000"               # his answer, 23 Dec: the salary in this file is his salary, EUR gross per year
- current_salary_usd: "130000"
- references_answer: "References are available upon request."   # names are in candidate_private.md, given only when a form requires them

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

## learned_answers
# FILLED BY THE AUTOPILOT, NOT BY HAND: every answer you gave on Telegram and every answer a site
# accepted, merged in by `python ship.py` (learned_sync.py). Format: - question :: answer
# Edit or delete a line here and the next ship carries your correction to the autopilot.
- Headline :: Principal Technical Architect and Presales Director with 20+ years delivering multi-million cloud, security and AI transformations across AWS, Azure, GCP, telecom, defence and enterprise. Founder of an independent consultancy group engaged at director level by NetApp, AWS, Enea, Tosca, Intellexa, ZEDEDA, Luxair, Infineon and Colt, and designer and builder of the production multi-LLM cyber-risk platform herkos.net. Expert in Zero Trust / SASE / SD-WAN, DevSecOps, Kubernetes and offensive-cyber p
- Do you have experience in financial services, investment ban :: I have not worked directly inside financial services or investment banking. My sector depth is in telecom, defence and large enterprise, delivered through clients such as NetApp, AWS, Enea, Colt, Luxair and Infineon. What I do bring is regulatory fluency that matters in that sector — DORA, NIS2, CRA, the EU AI Act and GDPR — plus Zero Trust, SASE and DevSecOps architecture work that maps closely onto financial services security and resilience requirements.
- Do you currently hold any Project Management or Agile Certifications? * :: Yes Google Project Management Certification
- Sprechen Sie sehr gutes Deutsch?* (erforderlich) :: ja
- Motivation to apply :: I have spent 20+ years delivering multi-million cloud, security and AI transformations, and I now want to bring that combination of principal-level architecture and presales leadership into a single, focused role. Running my own consultancy group has given me full-stack ownership — from C-level advisory through architecture, code, CI/CD and run — including designing and shipping herkos.net, a production multi-LLM cyber-risk platform. I am motivated by organisations that need someone equally cre
- Hast du Kenntnisse in der Energiebranche, insbesondere im Bereich elektrischer Stromnetze?* (erforderlich) :: I have a practical engineering degree in Electricity. Yes of course I have such knowledge
- Wohnst du bereits in Deutschland oder Spanien oder bist umzu :: Ja, ich lebe bereits in Deutschland/Spanien
- Summary :: Principal Technical Architect and Presales Director with 20+ years delivering multi-million cloud, security and AI transformations across AWS, Azure, GCP, telecom, defence and enterprise. I founded and run an independent consultancy group engaged at director level by NetApp, AWS, Enea, Tosca, Intellexa, ZEDEDA, Luxair, Infineon and Colt, covering strategy and C-level advisory through architecture, code, CI/CD and run. I designed, coded and shipped herkos.net, a production multi-LLM cyber-risk p
- Do you have experience in a Consultancy, Agency, or Software :: Yes. I founded and run my own consultancy group — Stars4Business OÜ, S4Biz and Cybergod LLC — where I am engaged at director and principal level by clients including NetApp, AWS, Enea, Tosca, Intellexa, ZEDEDA, Luxair, Infineon and Colt, delivering cloud and security transformation, presales leadership and applied AI product engineering. On the software side, I designed, coded and shipped herkos.net, a production multi-LLM cyber-risk platform, and I spent several years at Canonical selling the 
- Berufserfahrung in Jahren* (erforderlich) :: mehr als 15 Jahre
- Berufserfahrung im (Digital-)Projektmanagement* (erforderlic :: über 5 Jahre
- Erfahrung mit PM-Methoden* (erforderlich) :: Klassische PM-Methoden (Wasserfall etc.)
- Have you worked in an environment where clients were paying :: Yes. My entire career has been built on paying clients and customers — as Founder of Stars4Business OÜ, S4Biz and Cybergod LLC I have been engaged at director and principal level by organisations including NetApp, AWS, Enea, Tosca, Intellexa, ZEDEDA, Luxair, Infineon and Colt, delivering cloud and security transformation, presales leadership and applied AI product engineering on commercial terms. Before that, as Director of Sales & Business Development for Public Cloud EMEA & APAC at Canonical a
- What was your hands-on job before you started managing proje :: My hands-on background is technical architecture and engineering: as Principal Technical Architect I have designed, coded and shipped production systems myself, including herkos.net, a multi-LLM cyber-risk platform, working right through architecture, code, CI/CD and run. Before that I was in solutions and presales roles — Senior Solutions Sales Manager for IT/NFV/BigData on Huawei's EMEA Elite Team, selling and implementing datacentre, OpenStack, NFV, PaaS and BigData solutions for key carrier
- Describe one technical problem you diagnosed yourself. What :: Building herkos.net as a production multi-LLM cyber-risk platform, I diagnosed a defect in how model outputs and policy context were orchestrated rather than accepting the surface symptom, tracing it from architecture through code, CI/CD and run until I had isolated where the pipeline diverged. I confirmed the fix in production rather than in a test harness, because the failure only surfaced under real multi-model load. That same discipline — separate the symptom from the cause, then verify
- What are you building or tinkering with on your own time rig :: Most of my own time goes into herkos.net, a multi-LLM cyber-risk platform I designed, coded and shipped myself — it is in production rather than a side sketch, and I keep extending it as new models and risk frameworks land. Around that I tinker with the delivery plumbing behind it, CI/CD and Kubernetes, because the platform is also my own test bed for how I would run an engineering workstream. It keeps my hands on architecture and code while I am advising clients on cloud and security transform
- One answer is needed to finish this application (none of my own sources covers it). Q: What is your availability to start a new position? Reply with the answer in your own words. :: This is French job we are not sending to French jobs
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB Successfully Uploaded! Required Options: No Items. :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Options: Select One | Yes | No :: No
- Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom or any of the Broadcom Inc. companies?* Select One Options: Select One | Yes | No :: No
- Application question needs your answer: Were you previously employed at Omnissa?* Yes No Options: ['Were you previously employed at Omnissa?*', 'Yes', 'No'] :: No
- Error-To The field To is required and must have a value. Options: No Items. :: No Items.
- Job Title* Error: The field Job Title is required and must have a value. :: Senior EMEA leadership role at Pantheon — the position I am applying for, as named in my cover letter.
- Company* Error: The field Company is required and must have a value. :: S4Biz Group
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- What is your Legal Name? * :: My legal name is Evgeny Vainshtein. That is the name that appears on my professional profiles and correspondence, and it is how I am registered as founder of Stars4Business OÜ and the associated group entities.
- Please Review the NDA and indicate your agreement by typing your full :: I have reviewed the NDA and agree to its terms. Evgeny Vainshtein
- What is your current job title? * :: I am Founder, Principal Technical Architect and Presales Director at Stars4Business OÜ / S4Biz / Cybergod LLC, the independent consultancy and product group I own and run across Estonia, Germany, Portugal and the USA. In that capacity I am engaged at director and principal level for cloud and security transformation, presales leadership and applied AI product engineering, covering everything from C-level advisory and strategy through architecture, code, CI/CD and run. I also designed, coded and 
- What is the name of your current employer? * :: My current employer is my own consultancy and product group — Stars4Business OÜ, together with S4Biz UG, S4Biz LDA and Cybergod LLC — where I serve as Founder, Principal Technical Architect and Presales Director. I own the group and am engaged at director and principal level for cloud and security transformation, presales leadership and applied AI product engineering.
- School :: Champlain College
- Application question needs your answer: Have you previously worked for SailPoint?* Yes No Options: ['Have you previously worked for SailPoint?*', 'Yes', 'No'] :: No
- Address Line 1 * :: Hermann-J.-Bach-Weg 16
- Zip/Postal Code * :: 61169
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- By checking this box, I agree to allow Veeam Software to store and process my data for the purpose of considering my eligibility regarding my current application for employment.* :: Check the box
- In 2-3 sentences, briefly highlight your experience as it pertains to this role and what excites you about this opportunity?* :: I'm doing cyber security for 20+ years since 2003 first as networking security and then for law enforcement as Sigint and DPI and other cyber security going now to www.herkos.net for agentic security assessments and AI Soc. Everything in cyber security
- Application question needs your answer: Have you worked with us before?* Yes No Options: ['Have you worked with us before?*', 'Yes', 'No'] :: No
- Back to Job Posting Business Development Director completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 :: No Items.
- Are you 18 years of age or older?* Select One Options: Yes | No :: Yes
- Are you an EU, EEA or non-EU national? (Answer No if you are a UK National)* Select One Options: Select One | Yes | No :: Yes
- Errors Found Error-Are you 18 years of age or older? The field Are you 18 years of age or older? is required and must have a value. Options: Yes | No :: Yes
- Error-Are you 18 years of age or older? The field Are you 18 years of age or older? is required and must have a value. Options: Select One | Yes | No :: Yes
- Are you 18 years of age or older?* Select One Error: The field Are you 18 years of age or older? is required and must have a value. Options: Yes | No :: Yes
- Select One Error: The field Are you 18 years of age or older? is required and must have a value. Options: Select One | Yes | No :: Yes
- Do you have a current and valid driver's license? Select One Options: Select One | Yes | No :: No
- Application question needs your answer: Have you previously worked for Salesforce as an employee or contractor, or are you a current Salesforce contractor? If "Yes" please provide at least one piece o :: No
- Back to Job Posting Solutions Architect - Security current step 1 of 6 My Information step 2 of 6 My Experience step 3 of 6 Application Questions step 4 of 6 Voluntary Disclosures step 5 of 6 Self Ide :: Germany (+49)
- Application question needs your answer: Have you worked for GDT before?* Yes No Options: ['Have you worked for GDT before?*', 'Yes', 'No'] :: No
- Application question needs your answer: Have you previously worked at Zendesk?* Yes No Options: ['Have you previously worked at Zendesk?*', 'Yes', 'No'] :: No
- Back to Job Posting Principal Customer Architect completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5  :: No
- My Experience * Indicates a required field Work Experience Add Education Add Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf: Successfully Uploaded! resume.pdf 8.33 KB Su :: No
- Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf: Successfully Uploaded! resume.pdf 8.33 KB Successfully Uploaded! Required Options: Yes | No :: Yes
- Are you currently a Zendesk Employee?* Select One Options: Yes | No :: No
- Errors Found Error-Are you currently a Zendesk Employee? The field Are you currently a Zendesk Employee? is required and must have a value. Options: Yes | No :: No
- Are you currently a Zendesk Employee?* Select One Error: The field Are you currently a Zendesk Employee? is required and must have a value. Options: Yes | No :: No
- Select One Error: The field Are you currently a Zendesk Employee? is required and must have a value. Options: Select One | Yes | No :: No
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Back to Job Posting Business Development Director completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 :: No Items.
- Application question needs your answer: Have you previously worked for Salesforce as an employee or contractor, or are you a current Salesforce contractor? If "Yes" please provide at least one piece o :: No
- Back to Job Posting Solutions Architect - Security current step 1 of 6 My Information step 2 of 6 My Experience step 3 of 6 Application Questions step 4 of 6 Voluntary Disclosures step 5 of 6 Self Ide :: Germany (+49)
- Back to Job Posting Principal Customer Architect completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5  :: No
- My Experience * Indicates a required field Work Experience Add Education Add Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf: Successfully Uploaded! resume.pdf 8.33 KB Su :: No
- Back to Job Posting Senior Project Manager current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 Review My Inform :: Germany (+49)
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Back to Job Posting Business Development Director completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 :: No Items.
- Application question needs your answer: Have you previously worked for Salesforce as an employee or contractor, or are you a current Salesforce contractor? If "Yes" please provide at least one piece o :: No
- Back to Job Posting Solutions Architect - Security current step 1 of 6 My Information step 2 of 6 My Experience step 3 of 6 Application Questions step 4 of 6 Voluntary Disclosures step 5 of 6 Self Ide :: Germany (+49)
- Back to Job Posting Principal Customer Architect completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5  :: No
- My Experience * Indicates a required field Work Experience Add Education Add Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf: Successfully Uploaded! resume.pdf 8.33 KB Su :: No
- Back to Job Posting Senior Project Manager current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 Review My Inform :: Germany (+49)
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Back to Job Posting Business Development Director completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 :: No Items.
- Application question needs your answer: Have you previously worked for Salesforce as an employee or contractor, or are you a current Salesforce contractor? If "Yes" please provide at least one piece o :: No
- Back to Job Posting Solutions Architect - Security current step 1 of 6 My Information step 2 of 6 My Experience step 3 of 6 Application Questions step 4 of 6 Voluntary Disclosures step 5 of 6 Self Ide :: Germany (+49)
- Back to Job Posting Principal Customer Architect completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5  :: No
- My Experience * Indicates a required field Work Experience Add Education Add Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf: Successfully Uploaded! resume.pdf 8.33 KB Su :: No
- Back to Job Posting Senior Project Manager current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 Review My Inform :: Germany (+49)
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Back to Job Posting Business Development Director completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 :: No Items.
- Application question needs your answer: Have you previously worked for Salesforce as an employee or contractor, or are you a current Salesforce contractor? If "Yes" please provide at least one piece o :: No
- Back to Job Posting Solutions Architect - Security current step 1 of 6 My Information step 2 of 6 My Experience step 3 of 6 Application Questions step 4 of 6 Voluntary Disclosures step 5 of 6 Self Ide :: Germany (+49)
- Back to Job Posting Principal Customer Architect completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5  :: No
- My Experience * Indicates a required field Work Experience Add Education Add Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf: Successfully Uploaded! resume.pdf 8.33 KB Su :: No
- Back to Job Posting Senior Project Manager current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 Review My Inform :: Germany (+49)
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Back to Job Posting Business Development Director completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 :: No Items.
- Application question needs your answer: Have you previously worked for Salesforce as an employee or contractor, or are you a current Salesforce contractor? If "Yes" please provide at least one piece o :: No
- Back to Job Posting Solutions Architect - Security current step 1 of 6 My Information step 2 of 6 My Experience step 3 of 6 Application Questions step 4 of 6 Voluntary Disclosures step 5 of 6 Self Ide :: Germany (+49)
- Back to Job Posting Principal Customer Architect completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5  :: No
- My Experience * Indicates a required field Work Experience Add Education Add Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf: Successfully Uploaded! resume.pdf 8.33 KB Su :: No
- Back to Job Posting Senior Project Manager current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 Review My Inform :: Germany (+49)
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Back to Job Posting Business Development Director completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 :: No Items.
- Application question needs your answer: Have you previously worked for Salesforce as an employee or contractor, or are you a current Salesforce contractor? If "Yes" please provide at least one piece o :: No
- Back to Job Posting Solutions Architect - Security current step 1 of 6 My Information step 2 of 6 My Experience step 3 of 6 Application Questions step 4 of 6 Voluntary Disclosures step 5 of 6 Self Ide :: Germany (+49)
- Back to Job Posting Principal Customer Architect completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5  :: No
- My Experience * Indicates a required field Work Experience Add Education Add Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf: Successfully Uploaded! resume.pdf 8.33 KB Su :: No
- Back to Job Posting Senior Project Manager current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 Review My Inform :: Germany (+49)
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Back to Job Posting Business Development Director completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 :: No Items.
- Application question needs your answer: Have you previously worked for Salesforce as an employee or contractor, or are you a current Salesforce contractor? If "Yes" please provide at least one piece o :: No
- Back to Job Posting Solutions Architect - Security current step 1 of 6 My Information step 2 of 6 My Experience step 3 of 6 Application Questions step 4 of 6 Voluntary Disclosures step 5 of 6 Self Ide :: Germany (+49)
- Back to Job Posting Principal Customer Architect completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5  :: No
- My Experience * Indicates a required field Work Experience Add Education Add Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf: Successfully Uploaded! resume.pdf 8.33 KB Su :: No
- Back to Job Posting Senior Project Manager current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 Review My Inform :: Germany (+49)
- Back to Job Posting Technical Project/Program Manager current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions 1 of 2 step 4 of 5 Application Questions 2 of 2 ste :: Germany (+49)
- Application question needs your answer: Please select if you were a previous Unity employee.* Yes No Options: ['Please select if you were a previous Unity employee.*', 'Yes', 'No'] :: No
- My Experience * Indicates a required field Resume/CV + (optional) Cover Letter Upload a file (5MB max)* Drop files here or Select files resume.pdf: Successfully Uploaded! resume.pdf 8.53 KB Successful :: Yes
- For the purpose of determining if an export control license may be required, are you currently a citizen or permanent resident of any of the following countries/regions? If you are not, please select  :: Not Applicable
- Global Data Privacy Notice to Applicants - For more information on how Unity handles the personal data of job applicants, please read our Global Data Privacy Notice to Applicants.* Select One Options: :: Yes
- Select One Error: The field Do you consent to the use of AI to create written transcripts and summaries of your interviews? is required and must have a value. Options: Select One | Yes | No :: Yes
- the form will not accept: Error: The field Global Data Privacy Notice to Applicants - For more information on how Unity handles the personal data of job applicants, please read our Global Data Privacy :: Yes
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Back to Job Posting Business Development Director completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 :: No Items.
- Application question needs your answer: Have you previously worked for Salesforce as an employee or contractor, or are you a current Salesforce contractor? If "Yes" please provide at least one piece o :: No
- Back to Job Posting Solutions Architect - Security current step 1 of 6 My Information step 2 of 6 My Experience step 3 of 6 Application Questions step 4 of 6 Voluntary Disclosures step 5 of 6 Self Ide :: Germany (+49)
- Back to Job Posting Principal Customer Architect completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5  :: No
- My Experience * Indicates a required field Work Experience Add Education Add Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf: Successfully Uploaded! resume.pdf 8.33 KB Su :: No
- Back to Job Posting Senior Project Manager current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 Review My Inform :: Germany (+49)
- Back to Job Posting Technical Project/Program Manager current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions 1 of 2 step 4 of 5 Application Questions 2 of 2 ste :: Germany (+49)
- My Experience * Indicates a required field Resume/CV + (optional) Cover Letter Upload a file (5MB max)* Drop files here or Select files resume.pdf: Successfully Uploaded! resume.pdf 8.53 KB Successful :: Yes
- For the purpose of determining if an export control license may be required, are you currently a citizen or permanent resident of any of the following countries/regions? If you are not, please select  :: Not Applicable
- Global Data Privacy Notice to Applicants - For more information on how Unity handles the personal data of job applicants, please read our Global Data Privacy Notice to Applicants.* Select One Options: :: Yes
- the form will not accept: Error: The field Global Data Privacy Notice to Applicants - For more information on how Unity handles the personal data of job applicants, please read our Global Data Privacy :: Yes
- Application question needs your answer: Have you ever been employed by Broadcom or any of the Broadcom Inc. companies?* Yes No Options: ['Have you ever been employed by Broadcom or any of the Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary D :: No Items.
- Application Questions * Indicates a required field Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary o :: No
- Have you previously interviewed for employment with Broadcom or any of the Broadcom Inc. companies?* Select One Have you ever worked as a temporary or contract employee through a 3rd party at Broadcom :: No
- Back to Job Posting Senior Manager, Field Kubernetes Engineering (EMEA) current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures :: Germany (+49)
- My Experience * Indicates a required field Work Experience Add Education Add Skills Type to Add Skills Expanded Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf 65.06 KB S :: No Items.
- Application question needs your answer: Have you previously been employed by Haemonetics? CURRENT EMPLOYEES: Please apply via your internal Workday account instead.* Yes No Options: ['Have you previou :: No
- Back to Job Posting Project Manager - BloodTrack Implementation completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosur :: No Items.
- Back to Job Posting Business Development Director completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 :: No Items.
- Application question needs your answer: Have you previously worked for Salesforce as an employee or contractor, or are you a current Salesforce contractor? If "Yes" please provide at least one piece o :: No
- Back to Job Posting Solutions Architect - Security current step 1 of 6 My Information step 2 of 6 My Experience step 3 of 6 Application Questions step 4 of 6 Voluntary Disclosures step 5 of 6 Self Ide :: Germany (+49)
- Back to Job Posting Principal Customer Architect completed step 1 of 5 My Information current step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5  :: No
- My Experience * Indicates a required field Work Experience Add Education Add Resume/CV Upload a file (5MB max)* Drop files here or Select files resume.pdf: Successfully Uploaded! resume.pdf 8.33 KB Su :: No
- Back to Job Posting Senior Project Manager current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions step 4 of 5 Voluntary Disclosures step 5 of 5 Review My Inform :: Germany (+49)
- Back to Job Posting Technical Project/Program Manager current step 1 of 5 My Information step 2 of 5 My Experience step 3 of 5 Application Questions 1 of 2 step 4 of 5 Application Questions 2 of 2 ste :: Germany (+49)
- My Experience * Indicates a required field Resume/CV + (optional) Cover Letter Upload a file (5MB max)* Drop files here or Select files resume.pdf: Successfully Uploaded! resume.pdf 8.53 KB Successful :: Yes
- For the purpose of determining if an export control license may be required, are you currently a citizen or permanent resident of any of the following countries/regions? If you are not, please select  :: Not Applicable
- Global Data Privacy Notice to Applicants - For more information on how Unity handles the personal data of job applicants, please read our Global Data Privacy Notice to Applicants.* Select One Options: :: Yes
- the form will not accept: Error: The field Global Data Privacy Notice to Applicants - For more information on how Unity handles the personal data of job applicants, please read our Global Data Privacy :: Yes
