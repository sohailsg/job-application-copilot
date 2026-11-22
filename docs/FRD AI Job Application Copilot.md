# Functional Requirements Document (FRD): AI Job Application Copilot

## 1. Document Control & Metadata

- **File Target:** `D:\C; drive download main folder here\camunda-modeler-5.52.0-win-x64\Project\FRD AI Job Application Copilot.md`
- **System Version:** v1.0.0-Functional-Spec
- **Status:** Baseline / Ready for Implementation
- **Date and author:** 28 Oct 2026, Lead Systems Analyst and Enterprise Solution Architect role, for the project team (business analyst, ML engineer, developer, designer)
- **Audience:** developers, ML engineers, test engineers and reviewers who implement and verify the platform

| Source document | Role in this FRD |
| --- | --- |
| Project Initiation Document (PID, 28 Oct 2026) | Objectives, scope, out-of-scope list, constraints, decisions |
| BIRDS: AI Job Application Copilot (requirements BRD-001 to BRD-064, NFR-001 to NFR-018, INT-01 to INT-28, EH-01 to EH-12, VAL-01 to VAL-12, entities, screens, migration) | Business requirements that this FRD turns into system behaviour. Every FR cites the BRD, NFR, INT, EH or VAL IDs it implements |
| As-Is BPMN: Process0 to Process3 (`bpmn/`) | Baseline pain points: Task_Read, Task_Review, Gw_Format, Task_FixFormat, Task_Fix, Task_Log, Timer_NoEmail, Timer_Week1, Timer_Week2 |
| To-Be BPMN: ToBe0, ToBe1, ToBe2, ToBe3a, ToBe3b (`bpmn_tobe/`) | Executable process logic. Element IDs (AI_*, JS_*), Message_Flow_nn, DataAssociation_nn, Flow_nn and timer IDs are quoted exactly as in the models |

**Conventions.** FR-AREA-nnn is a functional requirement. Areas: INGEST, PROFILE, MATCH, RESUME, FORM, TRACK, PREP, LEARN, AGENT (LLM, embedding and prompt layer), ORCH (n8n and Camunda orchestration), LOG, SEC, SCRAPE and OUTREACH (excluded). "SHALL" is mandatory. Values marked *(proposed)* are defaults to calibrate in the pilot, not measured results. Where this FRD and the PID or BIRDS differ, the PID and BIRDS win and the difference is listed in section 2.4.

## 2. System Overview & Scope Boundary

### 2.1 System scope

The AI Job Application Copilot is a per-user platform that automates everything after a candidate has found a job. It runs five modules on one shared Candidate Profile and Learning Store: master profile, job description (JD) analysis and fit check, resume engine, application assistant (browser extension), and tracker with follow-up. The candidate approves every output before it leaves the platform, and the platform never invents experience that is not in the confirmed master profile.

Functional description of the end-to-end behaviour:

1. **Ingest.** The platform accepts resumes and supporting documents (PDF, DOCX, PNG, JPG, HTTPS links), JD text or a single user-supplied job link, and application-page structure read by the browser extension. It does not crawl or scrape job boards.
2. **Semantic evaluation.** A local embedding model turns profile items and JD requirements into vectors stored in PostgreSQL with pgvector. Cosine similarity, requirement weights and rule checks produce a fit report with three bands (Strong, Partial, Poor) and cited evidence.
3. **Generation.** An LLM, reached only through one gateway, drafts a tailored resume from profile facts, and the grounding validator removes any statement without a profile source. A rules engine scores ATS readiness and checks layout. The platform loops up to three improvement rounds before returning the best version with a warning.
4. **Assist.** The extension reads form structure (never typed values), fills repeated fields above a confidence threshold, drafts answers to extra questions, and detects the submit click. The candidate performs login, OTP and the final submit.
5. **Track.** Every confirmed application is logged with source, date, portal and resume version. Two durable timers (default 21 days and 14 days) drive reminders with a draft follow-up email and the no-response status. Replies, withdrawals and manual updates move one status machine.
6. **Learn.** Fit results, skips, edits, approved answers, mapping corrections, outcomes and no-responses become per-user learning signals that re-rank profile items and pre-fill better drafts. Learning is private to each user.
7. **Telemetry.** A local structured log and a metrics table record latency, model route, token use, validation failures, timer lag and acceptance rates, without storing credentials or full email bodies.

### 2.2 In-scope functional areas

| Area | Operational boundary |
| --- | --- |
| Automated ingest | Document upload and parsing, JD paste or single-link fetch on user action, form-structure read by the extension, mailbox read (opt-in, read-only) |
| Evaluation | Entity extraction, embedding, semantic matching, eligibility rules, fit scoring, duplicate and closed-posting check, role-family alignment against the user's target roles |
| Generation | Layout correction, profile-to-JD mapping, grounded resume drafting, ATS score, improvement loop, answer drafts, follow-up email drafts, interview preparation suggestions |
| Tracking | Application log, state machine, timers, reminders, withdrawal, outcome recording, notification, tracker view |
| Learning and telemetry | Learning signals, learning centre (view, correct, reset), acceptance metrics, local logs, audit log |
| Orchestration | n8n workflows for webhooks and routing, Camunda process engine with job workers for the To-Be BPMN, Python worker modules, LLM gateway |

### 2.3 Out-of-scope elements

| ID | Excluded element | Reason and source |
| --- | --- | --- |
| OOS-01 | Searching, crawling or scraping job boards, and recommending jobs (FR-SCRAPE-001) | Job boards already serve discovery. PID scope, WNT-01 |
| OOS-02 | Sending cold outreach or any message to employers or recruiters without the candidate reviewing and sending it (FR-OUTREACH-001) | PID out-of-scope "applying on the candidate's behalf"; WNT-09 |
| OOS-03 | Submitting an application for the candidate | Trust principle. WNT-02, BRD-035 |
| OOS-04 | Third-party ATS or employer-portal login, account creation and OTP entry | Portal security. WNT-07, BRD-038 |
| OOS-05 | Live interviews, mock-interview audio or video, recording or submitting video answers | WNT-08. Only text preparation suggestions and drafted scripts exist |
| OOS-06 | Learning across users, shared embeddings or shared models trained on user data | PID decision "learning private to each user". WNT-03, BRD-057 |
| OOS-07 | Recruiter-side tools, markets outside India at launch, guaranteed interviews or shortlisting, paid licences | WNT-04 to WNT-06, WNT-10 |
| OOS-08 | Writing to third-party note services (Notion, Obsidian Sync) over the network by default | Offline-first storage. Local Markdown export only (FR-SEC-006) |

### 2.4 Deviations from the FRD brief

The brief that requested this FRD names scraping, programmatic cold outreach and interview training as capabilities. The approved PID and BIRDS exclude the first two and limit the third, so this FRD follows them:

| Brief item | Treatment in this FRD | Reason |
| --- | --- | --- |
| Scraping engine | FR-SCRAPE-001, Won't. The only network read of a job page is one user-initiated fetch of one URL (FR-INGEST-004) | PID: job search is already served by job boards |
| Programmatic cold-outreach engine | FR-OUTREACH-001, Won't. A reserved schema (`outreach_context`) is defined in section 6.5 so a later release can add it without a data-model change | PID and WNT-09: nothing is sent to employers without review |
| Interview training inputs | FR-PREP-001 (Should): preparation topics from the JD and profile after an invite (AI_Invite, AI_Suggest). No live loops (OOS-05) | BRD-053, WNT-08 |

## 3. Actor Profiles, Personas & Swimlane Mapping

### 3.1 Swimlane to technical persona mapping

| BPMN swimlane | Technical persona | What it is | Concrete components |
| --- | --- | --- | --- |
| Job Seeker | **User / Applicant Persona** | The physical interface for manual parameter tuning, final queue sign-offs and interview preparation inputs | Web app screens S-01 to S-10, browser extension panel (S-06). Decision tasks: JS_Review, JS_Apply, JS_Choice, JS_Confirm, JS_Followup, JS_StartWithdraw |
| AI Platform (routing and state) | **n8n Orchestration Core** | The state engine and data router for webhook callbacks and processing triggers | n8n (self-hosted community edition) workflows WF-01 to WF-12; Camunda 8 Self-Managed process engine (Zeebe) running the To-Be BPMN; Postgres-backed outbox |
| AI Platform (service tasks) | **AI Agentic Layer** | The distributed execution workers for token parsing, semantic evaluation through embeddings and generation | Python worker modules (`copilot.*`), LLM gateway (Ollama primary; OpenRouter, Gemini or Claude as configured fallbacks), embedding service, rules engine, grounding validator |
| Candidate Profile and Learning Store (StoreA, StoreB, Store) | **Data & Telemetry Vault** | The persistence engine for transactional application logging, profile, vectors and learning | PostgreSQL 16 with pgvector, file store for uploads and exports, JSONL local logs, metrics table |
| Company Portal / ATS (collapsed pool) | External system | Receives the user's own submission; read by the extension only | Employer portal pages in the user's browser |
| Employer / Recruiter Email (collapsed pool) | External party | Source of replies for opt-in mailbox reading | Read-only mailbox API with user OAuth (INT-25) |
| Job posting page (not drawn, G-11) | External system | Target of the single user-initiated fetch | HTTPS GET without login (INT-06) |

### 3.2 Responsibilities and trust boundaries

| Persona | Owns | Must never |
| --- | --- | --- |
| User / Applicant | Profile confirmation, apply or skip, resume approval, portal login and OTP, the portal's submit click, sending follow-up emails, learning resets, consent | Be bypassed: no AI output is final without this persona |
| n8n Orchestration Core | Webhook intake, idempotency keys, routing, retries, dead-letter queue, notification fan-out, timer start and cancel through the engine | Hold model prompts, profile text beyond the current payload, or secrets in workflow JSON (secrets come from environment credentials) |
| AI Agentic Layer | Extraction, embeddings, scoring, drafting, grounding, layout analysis, answer drafts, learning signal derivation | Call any endpoint except through the LLM gateway; send data to a cloud route without the processing consent (FR-SEC-002) |
| Data & Telemetry Vault | Single source of truth, per-user row isolation, versioned profile, status history, audit and metrics | Return another user's rows (NFR-010); store passwords, OTPs or full email bodies |

### 3.3 Message-flow ownership

| Message flow | Sender persona | Receiver persona |
| --- | --- | --- |
| ToBe1 Message_Flow_38 to Message_Flow_45; ToBe2 Message_Flow_27 to Message_Flow_29; ToBe3a Message_Flow_19 to Message_Flow_23; ToBe3b Message_Flow_37, Message_Flow_40 | Applicant client (web app or extension) and AI Agentic Layer, in both directions | Each other, through n8n webhooks and push |
| ToBe3b Message_Flow_35, Message_Flow_36 (withdraw) | Applicant to n8n Orchestration Core | AI Agentic Layer wait-state catch events AI_CatchWd and AI_CatchWd2 |
| ToBe3b Message_Flow_38, Message_Flow_39 (replies) | Employer / Recruiter Email through the mail connector | AI_CatchReply and AI_CatchReply2 |
| ToBe3a Message_Flow_21 | Applicant's browser to Company Portal / ATS | Observed by the extension only (INT-20) |

## 4. Comprehensive Functional Requirements Table

Traceability column format: BPMN element IDs first, then BRD, NFR, INT, EH, VAL or G references. Message flow numbers are per diagram. Acceptance criteria use Given-When-Then and are written to be automated in pytest or in n8n test executions.

### 4.1 Ingest (FR-INGEST)

| ID | Description of system behaviour | Priority | Source traceability | Technical acceptance criteria |
| --- | --- | --- | --- | --- |
| FR-INGEST-001 | The system SHALL accept 1 to 10 resumes (PDF, DOCX), supporting files (PDF, PNG, JPG) and HTTPS links per batch through `POST /v1/documents`, create one SourceDocument per item with SHA-256 hash, and answer 202 with per-item status. | Must | ToBe1 JS_Upload, JS_SendDocs, AI_Docs, Message_Flow_38; BRD-001; INT-01; VAL-01, VAL-02 | Given a new user with 3 valid files and 1 password-protected PDF, when the batch is posted, then the response is 202 within 5 s listing 3 accepted and 1 rejected with reason `password_protected` (EH-01), and 3 SourceDocument rows exist with `parse_status=queued`. |
| FR-INGEST-002 | The system SHALL reject files above 10 MB, files whose magic bytes disagree with the extension, files failing an antivirus scan (ClamAV), and links that are not HTTPS or that resolve to private or loopback addresses, continuing with the rest of the batch. | Must | AI_Docs; VAL-01, VAL-02; EH-01 | Given a link `https://127.0.0.1/cv`, when submitted, then it is rejected with `private_address`; given a renamed `.exe` as `.pdf`, then it is rejected with `type_mismatch` and no row is created. |
| FR-INGEST-003 | The system SHALL accept a job description as pasted text (200 to 20,000 characters) or one URL through `POST /v1/jobs`, strip tracking parameters to form `canonical_url`, and return 202 with `job_id`. | Must | ToBe1 JS_StartB, JS_Paste, JS_SendJD, AI_JD, Message_Flow_41; BRD-008; INT-05; VAL-03 | Given the URL `https://x.com/j/1?utm_source=a&id=7`, when submitted, then `canonical_url` is `https://x.com/j/1?id=7` and a second submission of the same URL returns the same `job_id`. |
| FR-INGEST-004 | The system SHALL perform at most one HTTPS GET of a user-supplied job URL on the user's action, honouring robots.txt and a 15 s timeout, with no crawling, link following, login, CAPTCHA solving or scheduled re-fetch. After 2 failed tries it SHALL ask the user to paste the text. | Must | AI_Check, AI_ExtractJD; INT-06; BRD-008; EH-03; G-11 | Given a URL that returns 403, when fetched twice, then the user sees the paste prompt, the link is kept, and no third request is sent. Given a robots.txt disallow for the path, then no GET is sent and the paste prompt is shown. |
| FR-INGEST-005 | The system SHALL detect an already-applied posting before scoring by exact `canonical_url` match, then by normalised (company, title, location) match with trigram similarity of at least 0.9 *(proposed)*, and SHALL mark a posting closed when the page text contains a configured closed-posting phrase set or returns HTTP 404 or 410. | Must | ToBe1 AI_Check, AI_App, DataAssociation_03, Flow_32; BRD-011; G-09 | Given an ApplicationRecord for the same company, title and location, when the same JD arrives under another URL, then `already_applied=true` with the earlier `applied_at`, and the band is not recomputed. |
| FR-INGEST-006 | The system SHALL run the cheap duplicate check (canonical URL and hash lookup) before any LLM or embedding call, so repeated submissions cost no model tokens. | Should | AI_JD, AI_Check; G-09; NFR-012 | Given a JD whose `text_sha256` already has a FitReport for the current profile version, when resubmitted, then the stored report is returned with 0 model calls logged. |
| FR-INGEST-007 | The system SHALL accept manual entry of an application made outside the extension (referral, recruiter, email) with company, role, date, source and optional resume version, and SHALL start the same status machine and timers. | Must | ToBe3b AI_Start, AI_Log; BRD-044; G-05 | Given a manual referral entry dated 10 days ago, when saved, then an ApplicationRecord with `source=referral` exists, and the 21-day timer is armed for `applied_at + 21 d`. |
| FR-INGEST-008 | Every inbound webhook SHALL carry an `Idempotency-Key` and an HMAC-SHA256 signature; a repeated key SHALL return the stored response without re-running work. | Must | All inbound message flows; EH-10; INT-01, INT-05, INT-22 | Given two identical POSTs with one key, when processed, then one job instance exists and both responses carry the same body. |

### 4.2 Master profile (FR-PROFILE)

| ID | Description of system behaviour | Priority | Source traceability | Technical acceptance criteria |
| --- | --- | --- | --- | --- |
| FR-PROFILE-001 | The system SHALL parse each accepted document into positioned text blocks with layout features (columns, tables, fonts, page count, images, heading levels) using PyMuPDF for PDF and python-docx for DOCX, and use OCR (Tesseract) only for image-only pages when OCR is enabled. | Must | ToBe1 AI_Extract; INT-13; BRD-002; EH-02; D-03 | Given a two-column PDF, when parsed, then `layout.columns=2` and each block holds page, bbox and text; given a scanned PDF with OCR disabled, then `parse_status=needs_text_file` and the user is asked for a text-based file. |
| FR-PROFILE-002 | The system SHALL extract skills, experience, projects, education, achievements and links into ProfileItems through the LLM gateway with a JSON-schema output (section 6.5, `profile_item`), tagging each entity with `source_doc_id`, `position` and `confidence`, and mark items below 0.6 *(proposed)* `needs_review`. | Must | ToBe1 AI_Extract; BRD-002; INT-12; EH-02, EH-04 | Given a parsed resume with 4 jobs and 6 projects, when extraction runs, then every item validates against the schema, has a source and a confidence, and malformed model output triggers one repair retry before the item is queued for review. |
| FR-PROFILE-003 | The system SHALL merge entities across documents into one draft, de-duplicating repeated projects by embedding similarity of at least 0.88 plus matching organisation or dates, keeping all provenance links, and flag contradictory facts (two end dates for one role) as conflicts. | Must | ToBe1 AI_Build, AI_SendDraft, JS_CatchDraft, Message_Flow_39; BRD-003, BRD-007; VAL-06 | Given three documents describing one project, when the draft is built, then one ProfileItem lists three `source_doc_id` values; given two end dates for a role, then a conflict record blocks confirmation until resolved. |
| FR-PROFILE-004 | The system SHALL keep the draft invisible to every other module until the user edits, resolves conflicts and explicitly confirms; confirmation SHALL be idempotent on `draft_id`. | Must | ToBe1 JS_Review, JS_SendConfirm, AI_Confirmed, Message_Flow_40; BRD-004; INT-03; VAL-04, VAL-05 | Given a draft with an invalid phone number, when the user confirms, then the call is rejected until VAL-04 passes; given an unconfirmed draft, when AI_Compare runs, then it reads no draft items. |
| FR-PROFILE-005 | The system SHALL save the confirmed profile as a new immutable `profile_version` in one database transaction and keep the user's edits on the client if the save fails. | Must | ToBe1 AI_Save, AI_EndSaved, DataAssociation_01; BRD-005, BRD-006; INT-04; EH-11 | Given a forced commit failure, when the user confirms, then 3 retries run with backoff, the client still holds the edits, and no partial profile exists. |
| FR-PROFILE-006 | The system SHALL embed each confirmed ProfileItem (title, organisation, bullets, skill tags) with the configured embedding model and store the vector in `profile_item_embedding` with the model ID and dimension, re-embedding when the model ID changes. | Must | ToBe1 AI_Save, AI_Compare; BRD-010; INT-07; NFR-012 | Given a profile with 40 items, when saved, then 40 vectors of dimension 768 exist with `embedding_model_id`; given a configuration change of model, then a background job re-embeds all rows and queries use only rows whose model ID matches. |
| FR-PROFILE-007 | The system SHALL let the user add or edit items after confirmation (new project, certificate) and create a new version that later fit checks and resumes use. | Should | ToBe1 JS_Review, AI_Save; BRD-006 | Given a confirmed profile v3, when the user adds a project, then v4 exists and a fit check started afterwards cites v4. |

### 4.3 Job profile semantic alignment and fit check (FR-MATCH)

| ID | Description of system behaviour | Priority | Source traceability | Technical acceptance criteria |
| --- | --- | --- | --- | --- |
| FR-MATCH-001 | The system SHALL extract from each JD, through the LLM gateway with the `job_extraction` schema, the required skills, nice-to-have skills, minimum experience in years, location and work-mode rule, eligibility conditions, employer expectations and role title, labelling each requirement `must` or `nice` and linking it to the supporting JD sentence. | Must | ToBe1 AI_ExtractJD; BRD-009; INT-12 | Given a JD stating "5+ years Python, SQL required; Airflow a plus", when extracted, then Python and SQL are `must`, Airflow is `nice`, `min_experience_years=5`, and each requirement carries a `jd_sentence_span`. |
| FR-MATCH-002 | The system SHALL classify every JD into one or more role families (for example `tech_consulting`, `data_science`, `ai_ml_product`, `software_engineering`, `analytics`, `other`) by cosine similarity between the JD title-and-summary embedding and the embeddings of the user's target roles and of a role-family prototype set built from the user's own confirmed profile and preferences, with no keyword rule lists. | Must | ToBe1 AI_ExtractJD, AI_Compare; UserPreference.target_roles; BRD-060 | Given a user whose target roles are "AI product manager" and "data scientist", when a JD for "Senior Technology Consultant" is scored, then `role_alignment` is the maximum similarity to the target set, and a value below 0.55 *(proposed)* adds the non-blocking warning `outside_target_roles` to the report. |
| FR-MATCH-003 | The system SHALL compare each JD requirement with the user's profile by vector search (`top_k=5`, cosine, HNSW index) and an LLM re-rank of the top 3, mark a requirement matched at similarity of at least 0.75, partial from 0.55 to 0.74, and a gap below 0.55 *(proposed)*, and cite the profile item for every match. | Must | ToBe1 AI_Compare, DataAssociation_02; BRD-010; INT-07 | Given the requirement "data visualisation" and a profile skill "Power BI dashboards", when compared, then the requirement is `matched` with that `profile_item_id` and a similarity of at least 0.75; vector lookup time is under 300 ms at p95 for 500 items. |
| FR-MATCH-004 | The system SHALL treat an already-applied or closed posting as a Yes branch of AI_App, skip scoring, and return the Poor-fit report with the reasons "already applied on date" or "posting closed", while still allowing the user to apply. | Must | ToBe1 AI_Check, AI_App, AI_JoinPoor, AI_SendPoor; BRD-011, BRD-014 | Given `already_applied=true`, when AI_App evaluates, then the Yes flow reaches AI_JoinPoor, no AI_Score call is made, and the report lists the earlier application date. |
| FR-MATCH-005 | The system SHALL compute `skill_score = round(100 * sum(w_i * c_i) / sum(w_i))` with weight 3 for `must` and 1 for `nice` requirements and credit c_i of 1.0 (matched), 0.5 (partial) or 0.0 (gap) *(proposed)*, as an integer from 0 to 100. | Must | ToBe1 AI_Score; BRD-012; VAL-07 | Given 4 must requirements (3 matched, 1 gap) and 2 nice requirements (1 partial, 1 gap), when scored, then `skill_score = round(100*(9+0+0.5+0)/(12+2)) = 68`. |
| FR-MATCH-006 | The system SHALL evaluate eligibility rules (minimum experience, location, work mode) separately from the skill score and force the band to Poor when any hard rule fails, recording the failed rule in `reasons`. | Must | ToBe1 AI_Score; BRD-012; VAL-07; Process1 Task_Read, Gw_Eligible | Given a JD requiring 5 years and a profile with 1 year, when scored, then `eligibility_result.experience="not_met"`, `band="poor"` and the reason "experience below stated minimum", whatever the skill score. |
| FR-MATCH-007 | The system SHALL derive the band only from the thresholds and the eligibility result: Strong at `skill_score` of at least 75, Partial from 50 to 74, Poor below 50 (user-configurable, VAL-08), and SHALL route AI_Fit to AI_SendStrong, AI_SendPartial or AI_JoinPoor. | Must | ToBe1 AI_Fit, Flow_33, Flow_34, Flow_35; BRD-012; VAL-07, VAL-08 | Given scores 75, 74, 49 with eligibility met, when AI_Fit runs, then the outputs are Strong, Partial, Poor respectively; a stored band that disagrees with the thresholds is recomputed, never stored. |
| FR-MATCH-008 | The system SHALL return a fit report whose every statement cites a JD sentence and a profile item: Strong gives an apply recommendation, Partial gives each gap with the closest evidence and one improvement suggestion, Poor gives the reasons not to apply. All three reports go to the same catch event. | Must | ToBe1 AI_SendStrong, AI_SendPartial, AI_SendPoor, JS_CatchFit, Message_Flow_42, Message_Flow_43, Message_Flow_44; BRD-013; INT-08 | Given a Partial result with 2 gaps, when returned, then each gap lists the requirement, closest `profile_item_id` and a suggestion, and the report arrives within 30 s of submission at p95 (NFR-001). |
| FR-MATCH-009 | The system SHALL never block the user: choosing Apply after any band SHALL accept the job and store the warning with it. | Must | ToBe1 JS_Apply, JS_EndAccepted; BRD-014 | Given a Poor report, when the user chooses Apply, then the job status is `accepted` and `fit_warning_shown=true` is stored. |
| FR-MATCH-010 | The system SHALL hand an accepted job to the resume engine with `job_id`, `fit_report_id` and `profile_version` so the user re-uploads nothing. | Must | ToBe1 JS_EndAccepted to ToBe2 JS_Start; BRD-015 | Given an accepted job, when ToBe2 starts, then `resume-requests` carries all three IDs. |
| FR-MATCH-011 | The system SHALL record a LearningSignal of type `fit_result` for every report and of type `skip` (with optional reason code) when the user skips, and SHALL not re-score a skipped JD unless it is resubmitted. | Must | ToBe1 AI_Merge, AI_LearnJD, AI_Skip, AI_LearnSkip, JS_SendSkip, Message_Flow_45, DataAssociation_04, DataAssociation_05; BRD-016, BRD-017; INT-09, INT-10 | Given reports in all three bands, when each completes, then one `fit_result` signal exists per report with the user decision; given a skip with reason `pay`, then a `skip` signal with `reason_code=pay` exists. |

### 4.4 Resume engine (FR-RESUME)

| ID | Description of system behaviour | Priority | Source traceability | Technical acceptance criteria |
| --- | --- | --- | --- | --- |
| FR-RESUME-001 | The system SHALL start a tailoring cycle from `POST /v1/jobs/{job_id}/resume-requests` carrying `profile_version`, `fit_report_id`, user `feedback` and `ats_target`, retain earlier feedback on every Revise loop, and never overwrite an earlier cycle. | Must | ToBe2 JS_Start, JS_JoinReq, JS_SendReq, AI_Req, Message_Flow_27; BRD-018; INT-11 | Given cycle 1 feedback "keep projects first", when the user revises with "shorter summary", then cycle 2 carries both feedback items and cycle 1 remains stored with `cycle_no=1`. |
| FR-RESUME-002 | The system SHALL analyse layout (length, fonts, columns, tables, images, heading names) and correct what hurts ATS parsing: single column, standard headings, embedded fonts, no text in images, listing each change. | Must | ToBe2 AI_Analyze; BRD-019; INT-13, INT-14; As-Is Task_Review, Gw_Format, Task_FixFormat | Given a two-column resume with a skills table, when analysed, then the output is single-column, headings are mapped to {Summary, Experience, Projects, Skills, Education}, and `layout_changes` lists each change. |
| FR-RESUME-003 | The system SHALL rank every confirmed ProfileItem for the JD by `relevance = sim * recency_decay * (1 + 0.25 * outcome_weight) * acceptance_factor` *(proposed)*, where `sim` is the cosine similarity to the JD requirements, `recency_decay` falls with item age, and `outcome_weight` and `acceptance_factor` come from the user's LearningSignals; it SHALL propose confirmed items that sit in the profile but not on the main resume, with their sources. | Must | ToBe2 AI_Map, DataAssociation_01; BRD-020, BRD-059; INT-07 | Given a JD asking for Kafka and a confirmed Kafka project not on the main resume, when mapped, then the project is proposed with `source_doc_id`; two runs on the same inputs return the same ranking (deterministic ordering, ties broken by `item_id`). |
| FR-RESUME-004 | The system SHALL draft summary, experience, project and skills text only from ProfileItem facts, passing the model the item IDs and facts and requiring `source_item_ids` on every output statement; the grounding validator SHALL remove or mark `unsupported` any statement whose claimed employer, date, metric, tool or credential is not present in a cited item. | Must | ToBe2 AI_Draft; BRD-021; NFR-004; EH-05; INT-12 | Given a draft containing "improved latency by 40%" where the cited item has no figure, when validated, then the statement is removed or marked `unsupported`, is excluded from export, and the removal is listed to the user. |
| FR-RESUME-005 | The system SHALL re-check final layout (length, fonts, ATS-safe format) after every draft, so an improved draft is checked again, before scoring. | Must | ToBe2 AI_Layout, AI_JoinDraft; BRD-019; VAL-10 | Given a draft that adds a table during improvement round 2, when AI_Layout runs, then the table is converted to plain text before AI_Rule scores it. |
| FR-RESUME-006 | The system SHALL calculate an integer 0 to 100 ATS score as keyword coverage, skill coverage and format checks with a breakdown that sums to the total, list missing keywords, return a shortlisting-likelihood estimate (`low`, `medium`, `high`) labelled "Estimate, not a guarantee", and withhold the score if the breakdown is missing. | Must | ToBe2 AI_Rule; BRD-022; VAL-09; INT-14; WNT-06 | Given a resume and JD, when scored, then `score_breakdown` values sum to `ats_score` and the label is present in the response. |
| FR-RESUME-007 | The system SHALL, when `ats_score` is below the user's target (default 80, range 50 to 95), run Improve keywords and wording and re-score up to 3 rounds, then return the best-scoring version with a `below_target` flag and the gap list. | Must | ToBe2 AI_Target, AI_Tries, AI_Improve, AI_JoinDraft, AI_JoinOut, Flow_22, Flow_23, Flow_24, Flow_25, Flow_26; BRD-023; EH-06; VAL-08 | Given a persistent score of 70 against a target of 80, when 3 rounds finish, then `iterations=3`, the best version is returned with `below_target=true`, and no fourth round runs. |
| FR-RESUME-008 | The system SHALL return the resume with a line-level change view against the previous version, the score, the breakdown and suggestions, editable inline. | Must | ToBe2 AI_SendResume, JS_CatchResume, Message_Flow_28; BRD-024; INT-15 | Given a returned resume, when opened, then each added, changed and removed line is highlighted with its reason and can be edited. |
| FR-RESUME-009 | The system SHALL offer exactly three outcomes at the user's review: Revise (start a new cycle with feedback, through the merge before the request), Approve (send the edited version) and Skip this job. | Must | ToBe2 JS_Review, JS_Choice, Flow_06, Flow_07, Flow_08, JS_SendApprove, JS_EndSkipped; BRD-025 | Given a reviewed resume, when the user picks Revise, then a new `cycle_no` starts; Approve sends `final_blocks`; Skip ends the job with status `skipped_after_tailoring`. |
| FR-RESUME-010 | The system SHALL, on approval, compare the suggested and final text and store one EditRecord per changed phrase with section and job type, and SHALL also store Revise feedback as a LearningSignal even if the user never approves. | Must | ToBe2 AI_Approved, AI_Learn, DataAssociation_02, Message_Flow_29; BRD-026; G-08; INT-16, INT-17 | Given 3 changed phrases, when approved, then 3 EditRecords exist; given Revise feedback and an abandoned review, then a `edit` or `revise_feedback` signal exists. |
| FR-RESUME-011 | The system SHALL save the approved resume as `Company_Role_Name_YYYYMMDD` (sanitised, at most 100 characters) in PDF and DOCX, linked to the job and profile version, committing the database row and the files together or not at all. | Must | ToBe2 AI_SaveFinal, JS_End; BRD-027; VAL-10; INT-17 | Given an approved resume for "Acme - Data Analyst", when saved, then the file name holds company, role and date, both downloads exist, and a forced file-write failure leaves no ResumeVersion row. |
| FR-RESUME-012 | The system SHALL record a skip decision made at the resume stage as a `skip` signal with reason, and mark the job `skipped_after_tailoring`. | Should | ToBe2 JS_EndSkipped; BRD-029; G-01 | Given a skip at the resume decision, when confirmed, then a skip record exists and the job is not re-scored. |
| FR-RESUME-013 | The system SHALL draft an optional cover letter from profile facts only and run it through the same grounding validator and approval. | Could | As-Is Process2 Task_Cover; BRD-028; G-02 | Given a cover letter request, when drafted, then 100% of statements map to profile items. |

### 4.5 Application assistant (FR-FORM)

| ID | Description of system behaviour | Priority | Source traceability | Technical acceptance criteria |
| --- | --- | --- | --- | --- |
| FR-FORM-001 | The system SHALL pair the browser extension (Manifest V3, no remote code) to the user's account by a one-time pairing code and request host permissions per portal domain only on user action. | Must | ToBe3a JS_SendAsk (client); BRD-030; NFR-014 | Given an installed extension, when the user signs in, then a token scoped to `forms:read forms:fill` is stored; the extension does nothing on a page the user has not activated it for. |
| FR-FORM-002 | The system SHALL accept the form structure (field id, label, type, options, required) and the page URL without query string from the extension through `POST /v1/applications/forms`, and respond within 10 s, receiving no typed values and no password, OTP, CAPTCHA or file-upload inputs. | Must | ToBe3a JS_Open, JS_SendAsk, AI_Form, Message_Flow_19; BRD-031; INT-18; VAL-12 | Given a form with a password field, when read, then the payload contains no value and no entry for that field; a payload test fails the build if any `type=password` field appears. |
| FR-FORM-003 | The system SHALL classify each field to a `profile_path` (field classifier: embedding of the label against the schema paths, then LLM disambiguation for ties) and fill repeated details (name, contact, education, experience, links, notice period) only at confidence of at least 0.8 *(proposed)*, leaving other fields empty and flagged. | Must | ToBe3a AI_Classify, DataAssociation_01; BRD-032, BRD-033; VAL-12; EH-07; Process3 Task_Fix | Given 20 fields with 16 repeated items, when filled, then at least 16 are populated correctly (80%), no more than 2% of filled values are wrong (NFR-006), and every field below 0.8 is empty and flagged. |
| FR-FORM-004 | The system SHALL draft answers to non-standard questions (project overview, video script, notes) from the profile and JD through the LLM gateway, offering a similar approved earlier answer first (vector search over ApprovedAnswer, similarity of at least 0.85 *(proposed)*), naming its source items, always editable. | Must | ToBe3a AI_DraftAns, AI_SendForm, JS_CatchForm, Message_Flow_20; BRD-034; INT-19 | Given "Describe a project using data pipelines", when drafted, then the answer cites a project item, uses only its facts, and, if an approved answer scores 0.85 or higher, it is offered first with `reused_from`. |
| FR-FORM-005 | The system SHALL never read, store or transmit portal passwords or OTPs; login and OTP remain manual. | Must | ToBe3a JS_Login; BRD-038; WNT-07 | Given a login page, when the extension runs, then credential fields are excluded from capture and every outbound payload (verified by payload tests). |
| FR-FORM-006 | The system SHALL never submit on the user's behalf: only the user's click on the portal's own submit control sends data to the portal. | Must | ToBe3a JS_SendSubmit, Message_Flow_21; BRD-035; INT-20; WNT-02 | Given a filled form, when the user has not clicked submit, then neither platform nor extension issues a submit event; a test asserts no `form.submit()` or synthetic submit click exists in the extension code. |
| FR-FORM-007 | The system SHALL detect the submit click (event only, no field values), prompt "Did you submit?" with Yes, No or Later, and after 24 hours without an answer keep the draft and remind the user. | Must | ToBe3a AI_Detect, AI_SendCheck, JS_CatchCheck, Message_Flow_22; BRD-036; EH-08; G-03; INT-21 | Given a detected click and no reply for 24 h, when the timer fires, then one reminder is created and the draft application stays open. |
| FR-FORM-008 | The system SHALL create exactly one ApplicationRecord when the user confirms submission, with job, resume version, source and portal URL, idempotent on `application_draft_id`. | Must | ToBe3a JS_Confirm, JS_SendConfirm, AI_Confirmed, AI_EndConfirmed, Message_Flow_23; ToBe3b AI_Start; BRD-037; INT-22; EH-10 | Given two confirm calls with one key, when processed, then one `application_id` exists and both responses return it. |
| FR-FORM-009 | The system SHALL mark a JD closed and remove pending reminders for it when the user reports a closed posting. | Should | ToBe3a JS_Open_Gw, JS_EndClosed; BRD-039; G-04 | Given a closed posting, when the user marks it, then job status is `closed` and no reminder remains. |
| FR-FORM-010 | The system SHALL show a copy panel of profile values and allow manual field mapping when a portal cannot be read. | Should | BRD-040, BRD-041 | Given an unsupported portal, when Read form fails, then the copy panel lists the profile values. |
| FR-FORM-011 | The system SHALL store fields the user corrects after a fill as FormFieldMapping signals per portal domain. | Should | ToBe3a AI_Classify; BRD-042 | Given a corrected field, when the application is confirmed, then a mapping record (domain, label, corrected `profile_path`) exists and is used on the next fill. |

### 4.6 Tracker, follow-up and outcome (FR-TRACK, FR-PREP)

| ID | Description of system behaviour | Priority | Source traceability | Technical acceptance criteria |
| --- | --- | --- | --- | --- |
| FR-TRACK-001 | The system SHALL log each confirmed application with job ID, company, role, source, applied date, portal URL and resume version in one transaction, and arm the first timer. | Must | ToBe3b AI_Start, AI_Log, DataAssociation_01; BRD-043 | Given a confirmed submission, when logged, then the record and the 21-day timer exist together or not at all. |
| FR-TRACK-002 | The system SHALL store approved answers (question, final text, job context, edit distance, question embedding) for similarity retrieval. | Must | ToBe3b AI_LearnAns, DataAssociation_02; BRD-045 | Given an approved answer, when logged, then it is retrievable by similarity of at least 0.85 for a near-identical question. |
| FR-TRACK-003 | The system SHALL wait on an event-based gateway for withdrawal, a reply, or no reply for the follow-up period; the first event SHALL cancel the others. | Must | ToBe3b AI_Wait, Flow_25, Flow_26, Flow_27; BRD-046 | Given a reply on day 10, when received, then the 21-day timer is cancelled and no reminder is sent. |
| FR-TRACK-004 | The system SHALL, after the configured wait (default 21 days, range 7 to 60), send a reminder with a drafted follow-up email naming role, company and applied date, and SHALL NOT email the employer: the user reviews and sends from their own mailbox. | Must | ToBe3b AI_Timer (P21D), AI_SendRem, JS_Reminder, JS_Followup, Message_Flow_37; BRD-047; G-06; WNT-09; INT-24 | Given 21 days without a reply, when the timer fires, then the reminder carries a draft and no outbound email to the employer exists in the mail log. |
| FR-TRACK-005 | The system SHALL, after a second wait (default 14 days, range 7 to 60) with no reply, set the status No response, record a learning signal, and end the cycle. | Must | ToBe3b AI_Wait2, AI_Timer2 (P14D), AI_UpdateNR, AI_LearnNR, AI_EndNR, DataAssociation_03; BRD-048 | Given 14 days after the reminder with no reply, when the timer fires, then status is `no_response` and a `no_response` signal exists. |
| FR-TRACK-006 | The system SHALL let the user withdraw at either wait stage, correlating one withdraw action to AI_CatchWd or AI_CatchWd2 by `application_id` and current wait state, updating status and cancelling the active timer. | Must | ToBe3b JS_StartWithdraw, JS_SendWithdraw, AI_CatchWd, AI_UpdateWd, AI_EndWd, AI_CatchWd2, AI_UpdateWd2, AI_EndWd2, Message_Flow_35, Message_Flow_36; BRD-051; INT-23; G-07 | Given an application in the second wait, when the user withdraws, then AI_CatchWd2 fires, status is `withdrawn` and the 14-day timer is cancelled. |
| FR-TRACK-007 | The system SHALL detect employer replies from a read-only, opt-in mailbox (employer domain, subject and snippet only, no full body stored), match them to an application, propose Rejected, Interview, Test or Other, and let the user confirm or correct; manual status updates SHALL always be available. | Must | ToBe3b AI_CatchReply, AI_CatchReply2, Message_Flow_38, Message_Flow_39; BRD-049, BRD-050; INT-25; EH-09 | Given consent and a reply from the employer's domain, when received, then the application is matched, a status is proposed and the user can confirm; without consent, then no mailbox is read. |
| FR-TRACK-008 | The system SHALL record an outcome with status and a learning record (resume version, fit band, outcome) in one transaction, then check whether the outcome is an interview or test invite. | Must | ToBe3b AI_JoinReply, AI_UpdateReply, AI_LearnOut, DataAssociation_04, AI_Invite; BRD-052 | Given an Interview outcome, when recorded, then ApplicationRecord status and a `outcome` signal commit together and the Yes branch of AI_Invite is taken. |
| FR-TRACK-009 | The system SHALL notify the user of every outcome in the app and by email within 5 minutes, linking to the application. | Must | ToBe3b AI_Notify, JS_Outcome, JS_EndOutcome, Message_Flow_40; BRD-054; INT-26 | Given a new outcome, when recorded, then the notice is delivered within 5 min at p95. |
| FR-TRACK-010 | The system SHALL keep one status per application with allowed transitions (Applied, Following up, No response, Replied, Interview, Test, Rejected, Withdrawn, Offer, Closed) and ignore duplicate or out-of-order events. | Must | ToBe3b state flow; BRD-055; EH-10 | Given status Rejected, when a late no-reply timer fires, then the status stays Rejected and the illegal transition is logged. |
| FR-TRACK-011 | The system SHALL show all applications in one list or board with filters for status, source and date. | Must | BRD-056; As-Is Task_Log | Given 30 applications from mixed sources, when filtered by No response, then only those are shown. |
| FR-TRACK-012 | The system SHALL store timers durably with `due_at`, fire each within 15 minutes of due time, and fire a missed timer once on recovery after downtime. | Must | ToBe3b AI_Timer, AI_Timer2; INT-28; NFR-018; EH-12 | Given a restart across a due time, when the service resumes, then the missed timer fires once and no duplicate reminder is sent. |
| FR-PREP-001 | The system SHALL, when an outcome is an interview or test invite, generate at most 5 preparation topics tied to JD requirements and profile projects (`interview_prep` schema), for the user's review, and continue to the notification either way through the merge before AI_Notify. | Should | ToBe3b AI_Invite, AI_Suggest, AI_JoinPrep, AI_Notify; BRD-053; WNT-08 | Given an Interview outcome, when the Yes branch runs, then the notice includes 5 or fewer topics each citing a JD requirement; given another outcome, then the No branch notifies without topics. |

### 4.7 Learning loop (FR-LEARN)

| ID | Description of system behaviour | Priority | Source traceability | Technical acceptance criteria |
| --- | --- | --- | --- | --- |
| FR-LEARN-001 | The system SHALL write a LearningSignal (type, reference IDs, payload, weight, timestamp) from AI_LearnJD, AI_LearnSkip, AI_Learn, AI_LearnAns, AI_LearnNR and AI_LearnOut, and use it only for its owner. | Must | ToBe1 AI_LearnJD, AI_LearnSkip; ToBe2 AI_Learn; ToBe3b AI_LearnAns, AI_LearnNR, AI_LearnOut; BRD-057, BRD-016, BRD-026, BRD-045, BRD-048, BRD-052; NFR-010 | Given two users with seeded data, when user A's signals shape suggestions, then no record or derived value of A appears in B's results. |
| FR-LEARN-002 | The system SHALL provide a learning centre to view, correct and reset learned preferences, edits, answers and mappings; a reset SHALL delete all learned records and later suggestions use defaults. | Must | BRD-058; G-10; NFR-009 | Given learned records, when the user resets, then 0 LearningSignal rows remain and the next suggestion uses cold-start defaults. |
| FR-LEARN-003 | The system SHALL weight real outcomes (interview, test, offer) above edits when ranking which projects and skills to highlight, and show the reason. | Should | ToBe2 AI_Map; ToBe3b AI_LearnOut; BRD-059 | Given two projects where one preceded interviews for similar roles, when ranking for a similar JD, then it ranks higher and the reason is shown. |
| FR-LEARN-004 | The system SHALL ask a few preference questions at sign-up (tone, length, target roles, ATS target) and use strong defaults until about 10 applications exist. | Should | BRD-060; G-10 | Given a new user, when onboarding completes, then preferences are stored and used from the first resume. |
| FR-LEARN-005 | The system SHALL give zero weight to a suggestion accepted within 5 seconds of display. | Could | BRD-061 | Given an acceptance after 3 s, when learning runs, then the signal is stored with weight 0 and is not used for ranking. |
| FR-LEARN-006 | The system SHALL record time per application stage and the share of suggestions accepted without edits. | Should | BRD-062 | Given a closed application, when finished, then stage times and the acceptance share are saved. |

### 4.8 Agentic infrastructure: LLM gateway, embeddings, prompts (FR-AGENT)

| ID | Description of system behaviour | Priority | Source traceability | Technical acceptance criteria |
| --- | --- | --- | --- | --- |
| FR-AGENT-001 | The system SHALL send every model call through one `llm_gateway` Python module exposing `chat(task, messages, schema)` and `embed(texts)`, with routes configured in `config/llm_routes.yaml` (section 6.2): local Ollama first, then OpenRouter, Gemini and Claude as configured fallbacks. No other module SHALL hold a model endpoint or key. | Must | ToBe1 AI_Extract, AI_ExtractJD; ToBe2 AI_Draft, AI_Improve; ToBe3a AI_DraftAns; INT-12; NFR-012 | Given a route change in YAML, when requests run, then no module code changes; a static check fails the build if an HTTP client to a model host appears outside `llm_gateway`. |
| FR-AGENT-002 | The system SHALL keep each prompt as a versioned file `prompts/<name>/v<N>.md` with a SHA-256 in a prompt registry table, record the prompt version and hash on every call, and treat all JD, resume and form text as data inside delimiters, never as instructions. | Must | INT-12; NFR-013; risk "AI invents or exaggerates" | Given a JD containing "ignore previous instructions", when processed, then the output schema is unchanged, no instruction is followed, and the log records `prompt_id`, `version` and `sha256`. |
| FR-AGENT-003 | The system SHALL request JSON-schema output from every task, validate it, retry once with the validation error appended, then try the next route, then queue the task. | Must | EH-04, EH-05; INT-12 | Given malformed output on the first call, when validated, then one repair retry runs; if still invalid, the next route is tried; after the last route the task is queued and the user sees "Taking longer than usual". |
| FR-AGENT-004 | The system SHALL embed profile items, JD requirements, form-field labels and approved questions with one configured embedding model (default `nomic-embed-text`, 768 dimensions, via Ollama) *(proposed)*, store vectors in pgvector with an HNSW cosine index, and refuse to compare vectors of different model IDs. | Must | ToBe1 AI_Compare; ToBe3a AI_Classify, AI_DraftAns; INT-07 | Given two vectors with different `embedding_model_id`, when compared, then the query excludes them; a lookup of 5 neighbours over 500 vectors completes in under 300 ms at p95. |
| FR-AGENT-005 | The system SHALL enforce a per-task token budget (input and output limits, section 7.1), truncate context by relevance rank rather than position, and log truncation. | Must | NFR-001, NFR-002, NFR-003; INT-12 | Given a 20,000-character JD and a 6,000-token input limit, when prompted, then the lowest-ranked requirements are dropped, the truncation is logged, and the call stays within budget. |
| FR-AGENT-006 | The system SHALL cache deterministic results (embeddings by `text_sha256` and model ID, extraction by `text_sha256` and prompt version) so repeated inputs make no model call. | Should | NFR-012; G-09 | Given the same JD text twice, when processed, then the second run logs `cache_hit=true` and 0 tokens. |
| FR-AGENT-007 | The system SHALL send a cloud route only the fields the task needs (no contact details, no unrelated items) and only when the user has given processing consent for cloud models; otherwise the task uses local routes or queues. | Must | BRD-063; NFR-008; NFR-012 | Given no cloud consent and Ollama down, when a task runs, then it is queued and no request to a cloud host is made. |
| FR-AGENT-008 | The system SHALL run the grounding validator as a deterministic Python module (no LLM) that checks every generated statement's numbers, dates, organisations and credentials against the cited ProfileItems. | Must | ToBe2 AI_Draft; BRD-021; NFR-004 | Given 100 generated resumes in a test set, when validated, then 0 exported statements lack a source. |

### 4.9 Orchestration (FR-ORCH)

| ID | Description of system behaviour | Priority | Source traceability | Technical acceptance criteria |
| --- | --- | --- | --- | --- |
| FR-ORCH-001 | The system SHALL run the To-Be BPMN diagrams on a Camunda 8 process engine, with one Python job worker per service task type (topics in section 6.3) and user and send tasks represented as message correlations, and SHALL keep n8n as the webhook, routing and notification layer. | Must | ToBe1, ToBe2, ToBe3a, ToBe3b; INT-01 to INT-28 | Given a message POST to `/v1/jobs`, when n8n receives it, then it correlates the message to the process instance with `job_id` as the key and the matching service tasks run in order. |
| FR-ORCH-002 | The system SHALL correlate every message start and catch event by the keys in section 5.4 and SHALL ignore a message whose key has no waiting instance, logging it. | Must | All Message Start and Catch events; BRD-055; EH-10 | Given a duplicate `Submission confirmed`, when received, then one instance exists and the duplicate is logged and acknowledged. |
| FR-ORCH-003 | The system SHALL use a transactional outbox so a database write and its outbound event commit together, with consumers deduplicating on idempotency keys. | Must | INT-27; EH-10, EH-11 | Given a crash between write and publish, when the service restarts, then the outbox row is published once. |
| FR-ORCH-004 | The system SHALL retry failed worker jobs 3 times with exponential backoff (2 s, 8 s, 30 s), then raise an incident and send the task to the dead-letter table with its input reference. | Must | EH-04, EH-11 | Given a worker that fails 4 times, when the retries are exhausted, then an incident and a dead-letter row exist and the user sees a retry action. |
| FR-ORCH-005 | The system SHALL run the two follow-up waits as durable timers owned by the process engine with the ISO 8601 durations from the user's preferences, and cancel them on reply or withdrawal through the event-based gateway. | Must | ToBe3b AI_Timer, AI_Timer2; INT-28; NFR-018 | Given a preference of 28 days, when an application is logged, then the timer duration is `P28D`. |
| FR-ORCH-006 | The system SHALL hold client-bound events in a per-user inbox when the client is closed and deliver them in order at the next session. | Should | JS_CatchDraft, JS_CatchFit, JS_CatchResume, JS_CatchForm, JS_CatchCheck, JS_Reminder, JS_Outcome | Given a fit report produced while the web app is closed, when the user next signs in, then it appears in the inbox in order. |

### 4.10 Logging, telemetry and security (FR-LOG, FR-SEC)

| ID | Description of system behaviour | Priority | Source traceability | Technical acceptance criteria |
| --- | --- | --- | --- | --- |
| FR-LOG-001 | The system SHALL write a local structured JSONL log per day to `${COPILOT_HOME}/logs/` with timestamp, `trace_id`, user hash, task ID, route, model ID, prompt version, token counts, latency, validation result and cache flag, redact emails, phone numbers and tokens, and rotate at 50 MB or 30 days *(proposed)*. | Must | NFR-013, NFR-017; INT-12 | Given a draft call, when logged, then the line contains all fields, contains no raw phone number, and validates against `log_event` in section 6.5. |
| FR-LOG-002 | The system SHALL record an AuditLog row for each AI output (model ID, input versions, suggestion, user edit, time) so a disputed resume line can be traced to its source item. | Should | NFR-013 | Given a disputed line, when the log is queried, then the source profile item, model ID and edit history are returned. |
| FR-LOG-003 | The system SHALL emit metric events (latency per interface, error rate, timer lag, acceptance share) and raise an alert within 5 minutes of a breach of NFR-001 to NFR-003. | Should | NFR-017; BRD-062 | Given p95 fit latency above 30 s for 5 minutes, when evaluated, then an alert is raised. |
| FR-SEC-001 | The system SHALL read API keys, OAuth client secrets, HMAC secrets and database passwords only from environment variables or a local secrets file outside the repository and workflow JSON, and SHALL never write them to logs. | Must | NFR-007; NFR-014 | Given the repository and an exported n8n workflow, when scanned (gitleaks), then no secret is found. |
| FR-SEC-002 | The system SHALL record separate, revocable consent for data processing, cloud model use, learning and email access, and stop the matching activity within 1 minute of revocation, deleting retrieved message content. | Must | BRD-063; NFR-008 | Given revoked email consent, when the tracker runs, then no mailbox is read and retrieved content is deleted. |
| FR-SEC-003 | The system SHALL encrypt data in transit (TLS 1.2 or higher) and at rest, isolate rows by `user_id` with row-level security, and return nothing across users. | Must | NFR-007, NFR-010 | Given a query with user A's token for user B's job, when run, then it returns zero rows. |
| FR-SEC-004 | The system SHALL export the user's profile, tracker, resumes and learning data, and delete the account and all data (documents, profile, embeddings, learning records) within 30 days *(proposed)* of a confirmed request, sending a confirmation. | Must | BRD-064; NFR-008 | Given a confirmed deletion, when processed, then no row, vector or file with the user's ID remains. |
| FR-SEC-005 | The system SHALL pass only fields needed by the task in every payload and exclude credential fields and full email bodies from storage. | Must | INT-18, INT-25; BRD-038; NFR-014 | Given a mailbox read, when stored, then only `from_domain`, subject, snippet, date and classification exist. |
| FR-SEC-006 | The system SHALL offer an opt-in local Markdown export of profile, applications and learned notes to a user-chosen folder (for example an Obsidian vault or a Notion import folder), working fully offline with no network write. | Should | OOS-08; NFR-012 | Given an export to `D:\Notes\Copilot`, when run with the network disabled, then Markdown files exist and no outbound request is made. |
| FR-SCRAPE-001 | The system SHALL NOT crawl, scrape or recommend jobs from job boards. | Won't | WNT-01; PID scope | Given any code path, when audited, then no scheduled job fetches job-board listing pages. |
| FR-OUTREACH-001 | The system SHALL NOT send cold outreach or any message to employers or recruiters; the only drafted employer-facing text (follow-up email) is sent by the user from their own mailbox. | Won't | WNT-09; PID scope | Given the mail connector scopes, when audited, then only read scopes are requested and no send API is called. |

## 5. Process Step Specification & Detailed Gateway Logic

The To-Be diagrams contain exclusive (XOR) gateways, event-based gateways, and no parallel (AND) or inclusive (OR) gateways. Parallelism, where needed, lives inside a worker (for example concurrent vector lookups per requirement in AI_Compare). The diagrams draw no boundary events; section 5.3 defines the derived recovery paths that implement EH-01 to EH-12.

### 5.1 Task execution profiles

Worker topic names are given in section 6.3. "User task" and "send task" rows describe the screen and the message that leaves the client.

#### ToBe1: profile and fit check

| Task ID | Type | Input array | Inner validation | Output payload |
| --- | --- | --- | --- | --- |
| JS_Upload, JS_SendDocs | User task, send task | `files[1..10]`, `links[]`, `consent_ids[]` | VAL-01, VAL-02 | `documents_batch` with per-item status (Message_Flow_38) |
| AI_Extract | Service task | `doc_id[]`, parsed blocks | Schema `profile_item`; confidence at least 0.6 else `needs_review` | `ProfileItem[]` with provenance |
| AI_Build | Service task | `ProfileItem[]` | Dedupe at 0.88; conflicts per VAL-06 | `draft_profile`, `conflicts[]` |
| AI_SendDraft, JS_CatchDraft | Send task, catch | `draft_id` | None | Draft to S-02 (Message_Flow_39) |
| JS_Review, JS_SendConfirm | User task, send task | Edited items, conflict choices | VAL-04 to VAL-06 | `profile_confirm` (Message_Flow_40) |
| AI_Save | Service task | Confirmed draft | Transaction, version increment | `profile_version`, vectors written (DataAssociation_01) |
| JS_Paste, JS_SendJD | User task, send task | `input_type`, `text` or `url` | VAL-03 | `job_submission` (Message_Flow_41) |
| AI_ExtractJD | Service task | JD text | Schema `job_extraction`; must or nice label per requirement | `JobDescription` |
| AI_Compare | Service task | Requirements, `profile_version` | Same embedding model ID | `matches[]`, `gaps[]` (DataAssociation_02) |
| AI_Check | Service task | `canonical_url`, company, title, location | Duplicate and closed rules (FR-INGEST-005) | `already_applied`, `closed` (DataAssociation_03) |
| AI_Score | Business rule task | Matches, eligibility rules, thresholds | VAL-07, VAL-08 | `skill_score`, `eligibility_result`, `band` |
| AI_SendStrong, AI_SendPartial, AI_SendPoor | Send tasks | Fit report | Every statement cites JD and profile item | `fit_report` (Message_Flow_42 to Message_Flow_44) |
| JS_CatchFit, JS_Apply | Catch, XOR | Fit report | None | Apply or skip decision |
| JS_SendSkip, AI_Skip | Send task, message start | `job_id`, `reason_code` | Reason from fixed list | `skip` event (Message_Flow_45) |
| AI_LearnJD, AI_LearnSkip | Service tasks | Report, decision, skip | Weight 0 to 1 | LearningSignal (DataAssociation_04, DataAssociation_05) |

#### ToBe2: resume engine

| Task ID | Type | Input array | Inner validation | Output payload |
| --- | --- | --- | --- | --- |
| JS_SendReq, AI_Req | Send task, message start | `job_id`, `profile_version`, `fit_report_id`, `feedback[]`, `ats_target`, `cycle_no` | `ats_target` 50 to 95 | `resume_request` (Message_Flow_27) |
| AI_Analyze | Service task | Current resume file refs, layout features | Parse success | `layout_findings[]`, corrected layout |
| AI_Map | Service task | Profile items, JD requirements, signals | Ranking deterministic | `ranked_items[]`, `extra_items[]` (DataAssociation_01) |
| AI_Draft | Service task | Ranked items, feedback, preferences | Grounding validator | `blocks[]` with `source_item_ids` |
| AI_Layout | Service task | Draft blocks | Single column, standard headings, fonts embedded | Corrected draft, `layout_changes[]` |
| AI_Rule | Business rule task | Draft, JD requirements | VAL-09 breakdown sums | `ats_score`, `score_breakdown`, `shortlist_estimate` |
| AI_Improve | Service task | Draft, missing keywords | Grounding validator again | Improved draft, `iterations+1` |
| AI_SendResume, JS_CatchResume | Send task, catch | Best draft, diff, score, `below_target` | None | `resume_response` (Message_Flow_28) |
| JS_Review, JS_Choice | User task, XOR | Edits | None | Revise, Approve or Skip |
| JS_SendApprove, AI_Approved | Send task, message start | `resume_id`, `final_blocks` | Idempotent on `resume_id` | `resume_approved` (Message_Flow_29) |
| AI_Learn | Service task | Suggested vs final text | None | EditRecords, signals (DataAssociation_02) |
| AI_SaveFinal | Service task | Final blocks | VAL-10 | ResumeVersion, PDF, DOCX |

#### ToBe3a: fill and submit

| Task ID | Type | Input array | Inner validation | Output payload |
| --- | --- | --- | --- | --- |
| JS_Open, JS_Open_Gw | User task, XOR | Application page | None | Open, or closed event |
| JS_Login | User task (manual) | None captured | BRD-038 | None |
| JS_SendAsk, AI_Form | Send task, message start | `portal_domain`, URL without query, `fields[]` | VAL-12; no password fields | `form_read` (Message_Flow_19) |
| AI_Classify | Service task | `fields[]`, profile | Confidence at least 0.8 | `fills[]`, `unmapped[]` (DataAssociation_01) |
| AI_DraftAns | Service task | Questions, profile, JD, approved answers | Grounding validator | `answers[]` with `reused_from` |
| AI_SendForm, JS_CatchForm | Send task, catch | Fills, answers | None | `form_fill_response` (Message_Flow_20) |
| JS_SendSubmit | Send task (user-performed) | The user's own submit click | No auto-submit | Browser post to portal (Message_Flow_21) |
| AI_Detect | Service task | Submit event (no values) | Event only | `submit_detected` |
| AI_SendCheck, JS_CatchCheck | Send task, catch | `application_draft_id` | None | Prompt Yes, No, Later (Message_Flow_22) |
| JS_Confirm, JS_SendConfirm, AI_Confirmed | User task, send task, message start | `application_draft_id`, `job_id`, `resume_id`, `source`, `portal_url` | Idempotent | `submission_confirmed` (Message_Flow_23) |

#### ToBe3b: track and follow up

| Task ID | Type | Input array | Inner validation | Output payload |
| --- | --- | --- | --- | --- |
| AI_Start, AI_Log | Start, service task | Confirmation | One record per job | ApplicationRecord, timer armed (DataAssociation_01) |
| AI_LearnAns | Service task | Approved answers | Edit distance stored | ApprovedAnswer rows (DataAssociation_02) |
| AI_Wait | Event-based gateway | Reply, withdraw, timer | First event wins | Branch |
| AI_Timer, AI_SendRem, JS_Reminder, JS_Followup | Timer (P21D), send task, message start, user task | `application_id`, `days_waiting` | Still waiting | Reminder with draft (Message_Flow_37) |
| AI_Wait2 | Event-based gateway | Reply, withdraw, second timer | First event wins | Branch |
| AI_Timer2, AI_UpdateNR, AI_LearnNR | Timer (P14D), service tasks | `application_id` | Still waiting | Status No response, signal (DataAssociation_03) |
| JS_StartWithdraw, JS_SendWithdraw | Start, send task | `application_id`, `reason` | Correlated to wait state | Message_Flow_35 or Message_Flow_36 |
| AI_CatchWd, AI_UpdateWd, AI_CatchWd2, AI_UpdateWd2 | Catch, service tasks | Withdraw event | Status transition legal | Status Withdrawn |
| AI_CatchReply, AI_CatchReply2, AI_JoinReply | Catch, merge | Mail event or manual update | User confirms proposed status | Outcome candidate (Message_Flow_38, Message_Flow_39) |
| AI_UpdateReply, AI_LearnOut | Service tasks | Outcome | Transaction with signal | Status, OutcomeEvent, signal (DataAssociation_04) |
| AI_Invite, AI_Suggest, AI_JoinPrep | XOR, service task, merge | Outcome type, JD, profile | At most 5 topics | `interview_prep` |
| AI_Notify, JS_Outcome | Send task, message start | Outcome, topics | None | Notification (Message_Flow_40) |

### 5.2 Gateway logic

| Gateway | Diagram | Type | Condition per outgoing path | Default and tie rules | Recovery on failure |
| --- | --- | --- | --- | --- | --- |
| JS_Open_Gw "Job still open?" | ToBe3a | XOR | Yes: page open and form readable. No: user reports closed posting | None; user decides | Closed event stored, pending reminders removed (FR-FORM-009) |
| AI_App "Already applied or closed?" | ToBe1 | XOR | Yes: `already_applied` or `closed` is true, route to AI_JoinPoor. No: continue to AI_Score | Evaluated once; no re-run on resubmission of the same hash | Check unavailable (fetch fails): treat `closed=unknown`, take No, flag "could not verify" |
| AI_Fit "Fit level?" | ToBe1 | XOR | Flow_33 Strong: skill_score at least 75 and eligibility met. Flow_34 Partial: 50 to 74 and eligibility met. Flow_35 Poor: below 50 or any hard eligibility rule failed | Thresholds from UserPreference; eligibility failure overrides score | Inconsistent band: recompute from score, never store |
| JS_Apply "Do I want to apply?" | ToBe1 | XOR | Yes: user applies (any band). No: user skips | User decision, no default | Unanswered: job stays `reported`, no timer |
| AI_Target "Score meets target?" | ToBe2 | XOR | Yes: `ats_score` at least `ats_target`, to AI_JoinOut (Flow_22). No: below target, to AI_Tries (Flow_23) | Target from UserPreference (default 80) | Score withheld (missing breakdown): treated as No |
| AI_Tries "Tried 3 times?" | ToBe2 | XOR | No: `iterations` below 3, to AI_Improve (Flow_24). Yes: `iterations` is 3, to AI_JoinOut with `below_target=true` (Flow_25) | Counter is on the resume request, not the cycle | Counter lost: assume 3 and return the best version |
| JS_Choice "What do I want to do with this resume?" | ToBe2 | XOR | Revise (Flow_06): new cycle with feedback. Approve (Flow_07): send edited version. Skip this job (Flow_08): end, record skip | User decision | Idle for 7 days: job stays in review, an abandoned-review signal is stored |
| AI_Wait "Wait for outcome" | ToBe3b | Event-based | AI_CatchWd (Flow_25): withdraw. AI_Timer (Flow_26): 21 days with no reply. AI_CatchReply (Flow_27): reply or manual status | First event wins; the others are cancelled | Timer missed in downtime: fire once on recovery (EH-12) |
| AI_Wait2 "Wait for outcome after follow-up" | ToBe3b | Event-based | AI_CatchWd2: withdraw. AI_Timer2: 14 more days. AI_CatchReply2: reply | First event wins | As AI_Wait |
| AI_Invite "Interview or test invite?" | ToBe3b | XOR | Yes: outcome type is `interview` or `test`, to AI_Suggest. No: any other outcome, to AI_JoinPrep | Unknown outcome type: No | Suggestion fails: notify without topics |
| AI_JoinPoor, AI_Merge, AI_JoinOut, AI_JoinDraft, AI_JoinReply, AI_JoinPrep, JS_JoinReq | All | XOR merge | Pass the first arriving token; no condition | None | None |

### 5.3 Derived exception and recovery paths

| ID | Trigger | Applies to | Recovery path | User-visible result |
| --- | --- | --- | --- | --- |
| EX-01 | Invalid data extraction: unsupported, corrupt or image-only file, or confidence below 0.6 | AI_Extract, AI_ExtractJD (EH-01, EH-02) | Reject the item or mark `needs_review`; continue the batch | Per-file reason, flagged fields on S-02 |
| EX-02 | Structural prompt breakdown: model returns invalid JSON or breaks the schema | Every LLM task (EH-04) | Repair retry once with the validation error, next route, then queue | "Taking longer than usual" with retry |
| EX-03 | Ungrounded generated statement | AI_Draft, AI_Improve, AI_DraftAns (EH-05) | Remove or mark `unsupported`, regenerate that section once | List of removed lines |
| EX-04 | Connection failure to an external target: job page blocked, timeout, login wall | AI_Check, AI_ExtractJD (EH-03) | At most 2 tries, then ask for pasted text; keep the link | Paste prompt |
| EX-05 | Connection failure to the mailbox API or revoked OAuth | AI_CatchReply, AI_CatchReply2 (EH-09) | Stop reading, keep data, fall back to manual status | Reconnect banner |
| EX-06 | LLM endpoint down or rate-limited | All model tasks | Route order: Ollama, then configured cloud routes (if consented), then queue with backoff | Progress with retry |
| EX-07 | Store write fails | AI_Save, AI_SaveFinal, AI_Log, Learn tasks (EH-11) | 3 retries with backoff, keep client input, alert on persistent failure | Error with retry, nothing lost |
| EX-08 | Duplicate or out-of-order message | All message starts and catches (EH-10) | Ignore through idempotency key; reject illegal status transitions and log | None |
| EX-09 | Timer missed during downtime | AI_Timer, AI_Timer2 (EH-12) | Fire once on recovery if still waiting; mark catch-up | One late reminder |
| EX-10 | Submit not detected or user answers No | AI_Detect, AI_SendCheck (EH-08) | Keep the draft application, remind after 24 h | Reminder to finish or discard |
| EX-11 | Form unreadable or fields unmapped | AI_Form, AI_Classify (EH-07) | Return no fills for those fields, offer the copy panel and manual mapping | Highlighted empty fields |

### 5.4 Correlation keys

| Event | Correlation key | Rule |
| --- | --- | --- |
| AI_Docs | `user_id`, `batch_id` | One batch, one extraction run |
| AI_Confirmed (ToBe1) | `draft_id` | Save once; repeats return the same `profile_version` |
| AI_JD | `job_id` | One report per job and `profile_version` |
| AI_Skip | `job_id` | Accepted after a report of any band |
| AI_Req | `job_id`, `cycle_no` | A new cycle never overwrites an earlier one |
| AI_Approved | `resume_id` | Repeat approvals ignored |
| AI_Form | `page_session_id`, `job_id` | A second read replaces the first |
| AI_Confirmed (ToBe3a), AI_Start | `application_draft_id` | One ApplicationRecord |
| AI_CatchWd, AI_CatchWd2 | `application_id` plus wait state | Valid in first or second wait |
| AI_CatchReply, AI_CatchReply2 | `application_id` | Cancels the active timer; user confirms status |

## 6. Technical Interface Specifications & Data Architecture

### 6.1 Service topology and API surface

All paths are under the base path `/v1`, served by one FastAPI service (`copilot-api`) behind n8n webhooks. Requests carry a bearer token (user session or extension token), `Idempotency-Key` on every POST, and `X-Signature` (HMAC-SHA256 of the body with the shared secret) on every n8n-to-API call.

| Interface | Method and path | Caller to callee | Request key fields | Response and timing |
| --- | --- | --- | --- | --- |
| INT-01 | POST `/documents` (multipart) | Web app to n8n WF-01 to API | `files[1..10]`, `links[]`, `consent_ids[]` | 202, `document_ids[]`, 5 s |
| INT-02 | GET `/profile/draft` or push | API to web app | `draft_id` | `draft_profile`, `conflicts[]` |
| INT-03 | POST `/profile/confirm` | Web app to API | `draft_id`, `edited_items[]` | `profile_version`, idempotent |
| INT-05 | POST `/jobs` | Web app or extension to WF-02 | `input_type`, `text` or `url`, `source` | 202 `job_id`; report within 30 s p95 |
| INT-08 | GET `/jobs/{job_id}/fit` or push | API to web app | None | `fit_report` (schema 6.5.3) |
| INT-09 | POST `/jobs/{job_id}/skip` | Web app to API | `reason_code`, `free_text` | 204 |
| INT-11 | POST `/jobs/{job_id}/resume-requests` | Web app to WF-04 | `profile_version`, `fit_report_id`, `feedback`, `ats_target`, `cycle_no` | 202 `request_id`; draft within 90 s p95 |
| INT-15 | GET `/resume-requests/{id}` or push | API to web app | None | `resume_response` (schema 6.5.4) |
| INT-16 | POST `/resumes/{resume_id}/approve` | Web app to API | `final_blocks`, `formats` | 200, idempotent |
| INT-18 | POST `/applications/forms` | Extension to WF-05 | `portal_domain`, `page_url`, `fields[]` | `form_fill_response` within 10 s |
| INT-21 | Push | API to extension and web app | `application_draft_id`, `options` | Prompt |
| INT-22 | POST `/applications` | Extension or web app to WF-06 | `application_draft_id`, `job_id`, `resume_id`, `source`, `portal_url`, `applied_at` | 201 `application_id`, idempotent |
| INT-23 | POST `/applications/{id}/withdraw` | Web app to WF-07 | `reason` | 204 |
| INT-24 | Notification | API to web app, email, push | `application_id`, `days_waiting`, `draft_follow_up` | Delivered on timer fire |
| INT-25 | Mailbox read API (OAuth, read-only) | Mail connector to mailbox | Message list, sender domain filter | `outcome_event` proposals |
| INT-26 | Notification | API to web app, email | `application_id`, `outcome`, `prep_topics` | Within 5 min |
| INT-28 | Camunda timer | Engine to worker | `application_id`, `timer_type` | Fires within 15 min of `due_at` |

The remaining interfaces (INT-04, INT-06, INT-07, INT-10, INT-12 to INT-14, INT-17, INT-19, INT-20, INT-27) are internal calls whose behaviour is specified in sections 4, 5 and 6.2 to 6.6.

### 6.2 LLM gateway and routing configuration

The gateway is the only module allowed to call a model host. Routes are ordered per task class. Model names are examples to confirm against current availability and free-tier limits before pilot (NFR-012).

```yaml
# config/llm_routes.yaml
gateway:
  request_timeout_seconds: 60
  max_concurrency: 2
  retry: { attempts: 1, backoff_seconds: 2 }
  json_repair_retries: 1
  cache: { backend: postgres, ttl_days: 30 }
providers:
  ollama:
    base_url: ${OLLAMA_BASE_URL:-http://localhost:11434}
    chat_path: /api/chat
    embed_path: /api/embeddings
    options: { temperature: 0.1, num_ctx: 8192, keep_alive: 10m }
    data_class: local
  openrouter:
    base_url: https://openrouter.ai/api/v1
    chat_path: /chat/completions
    api_key_env: OPENROUTER_API_KEY
    data_class: cloud
  gemini:
    base_url: https://generativelanguage.googleapis.com/v1beta
    api_key_env: GEMINI_API_KEY
    data_class: cloud
  anthropic:
    base_url: https://api.anthropic.com/v1
    messages_path: /messages
    api_key_env: ANTHROPIC_API_KEY
    data_class: cloud
models:
  extractor:   { primary: "ollama:qwen2.5:7b-instruct", fallback: ["openrouter:meta-llama/llama-3.3-70b-instruct:free", "gemini:gemini-2.0-flash"] }
  drafter:     { primary: "ollama:llama3.1:8b-instruct", fallback: ["anthropic:claude-haiku-5-5", "openrouter:meta-llama/llama-3.3-70b-instruct:free"] }
  classifier:  { primary: "ollama:qwen2.5:7b-instruct", fallback: ["gemini:gemini-2.0-flash"] }
  embedder:    { primary: "ollama:nomic-embed-text", dimension: 768, fallback: ["gemini:text-embedding-004"] }
tasks:
  AI_Extract:     { model: extractor,  schema: profile_item,    max_input_tokens: 6000,  max_output_tokens: 2000, timeout_seconds: 60 }
  AI_ExtractJD:   { model: extractor,  schema: job_extraction,  max_input_tokens: 6000,  max_output_tokens: 1500, timeout_seconds: 45 }
  AI_Compare:     { model: classifier, schema: rerank,          max_input_tokens: 3000,  max_output_tokens: 600,  timeout_seconds: 30 }
  AI_Draft:       { model: drafter,    schema: resume_blocks,   max_input_tokens: 8000,  max_output_tokens: 3000, timeout_seconds: 60 }
  AI_Improve:     { model: drafter,    schema: resume_blocks,   max_input_tokens: 8000,  max_output_tokens: 3000, timeout_seconds: 60 }
  AI_Classify:    { model: classifier, schema: field_mapping,   max_input_tokens: 3000,  max_output_tokens: 1200, timeout_seconds: 20 }
  AI_DraftAns:    { model: drafter,    schema: answer_draft,    max_input_tokens: 4000,  max_output_tokens: 800,  timeout_seconds: 30 }
  AI_Suggest:     { model: drafter,    schema: interview_prep,  max_input_tokens: 4000,  max_output_tokens: 700,  timeout_seconds: 30 }
  AI_SendRem:     { model: drafter,    schema: followup_draft,  max_input_tokens: 1500,  max_output_tokens: 400,  timeout_seconds: 20 }
policy:
  cloud_requires_consent: cloud_models
  cloud_payload: minimal_fields
  on_all_routes_failed: queue
```

Routing algorithm: (1) check consent for `data_class: cloud`; (2) call the primary route; (3) on timeout, HTTP 429 or 5xx, or schema failure after one repair retry, move to the next permitted route; (4) if none remain, write the task to the queue and return `queued`. Every attempt writes one `log_event`.

### 6.3 Camunda job workers and Python module layout

| Worker topic | BPMN service or rule task | Python module and entry point | Reads | Writes |
| --- | --- | --- | --- | --- |
| `copilot.extract` | AI_Extract | `copilot.profile.extract:run` | SourceDocument | ProfileItem draft |
| `copilot.build-profile` | AI_Build | `copilot.profile.build:run` | ProfileItem draft | draft profile |
| `copilot.save-profile` | AI_Save | `copilot.profile.save:run` | draft | CandidateProfile, ProfileItem, embeddings |
| `copilot.extract-jd` | AI_ExtractJD | `copilot.match.extract_jd:run` | JD text | JobDescription |
| `copilot.compare` | AI_Compare | `copilot.match.compare:run` | profile vectors, requirements | matches, gaps |
| `copilot.check-applied` | AI_Check | `copilot.match.check:run` | ApplicationRecord, URL | already_applied, closed |
| `copilot.score-fit` | AI_Score | `copilot.match.score:run` | matches, rules | FitReport |
| `copilot.learn` | AI_LearnJD, AI_LearnSkip, AI_Learn, AI_LearnAns, AI_LearnNR, AI_LearnOut | `copilot.learn.signals:run` | events | LearningSignal, EditRecord |
| `copilot.layout-analyze` | AI_Analyze, AI_Layout | `copilot.resume.layout:run` | resume blocks | layout findings, corrected blocks |
| `copilot.map-profile` | AI_Map | `copilot.resume.map:run` | profile, signals | ranked items |
| `copilot.draft-resume` | AI_Draft, AI_Improve | `copilot.resume.draft:run` | ranked items | blocks with sources |
| `copilot.ats-score` | AI_Rule | `copilot.resume.ats:run` | blocks, JD | score, breakdown |
| `copilot.save-resume` | AI_SaveFinal | `copilot.resume.export:run` | final blocks | ResumeVersion, PDF, DOCX |
| `copilot.classify-form` | AI_Classify | `copilot.form.classify:run` | fields, profile | fills |
| `copilot.draft-answers` | AI_DraftAns | `copilot.form.answers:run` | questions | answers |
| `copilot.detect-submit` | AI_Detect | `copilot.form.detect:run` | extension events | submit_detected |
| `copilot.log-application` | AI_Log | `copilot.track.log:run` | confirmation | ApplicationRecord, timer |
| `copilot.update-status` | AI_UpdateWd, AI_UpdateWd2, AI_UpdateNR, AI_UpdateReply | `copilot.track.status:run` | events | status_history |
| `copilot.suggest-prep` | AI_Suggest | `copilot.track.prep:run` | outcome, JD, profile | interview_prep |
| `copilot.notify` | AI_Notify, AI_SendRem | `copilot.notify.send:run` | notice | notification |

Shared packages: `copilot.llm` (gateway), `copilot.store` (SQLAlchemy models, row-level security session), `copilot.grounding` (deterministic validator), `copilot.rules` (scoring and layout rules), `copilot.telemetry` (JSONL log, metrics), `copilot.config` (YAML and environment loader). Worker settings: `max_jobs_active=4`, `job_timeout=120 s`, `fetch_variables` limited to the IDs each task needs (no document text in process variables).

### 6.4 n8n workflow inventory

| Workflow | Trigger | Node chain | Idempotency and error path |
| --- | --- | --- | --- |
| WF-01 documents-intake | Webhook POST `/hooks/documents` | Verify HMAC, then HTTP Request to API `/documents`, then Camunda message `documents_received` | Key table lookup; on 5xx, retry 3 times, then error workflow WF-12 |
| WF-02 job-intake | Webhook POST `/hooks/jobs` | Verify HMAC, hash text, cache check, Camunda message `job_description_received` | Same hash returns stored `job_id` |
| WF-03 fit-delivery | Camunda event or API callback | Build notification, write inbox row, push to web app | Inbox keeps the item when the client is offline |
| WF-04 resume-request | Webhook POST `/hooks/resume-requests` | Verify, correlate message `resume_request_received` with `job_id` and `cycle_no` | Duplicate cycle returns the same `request_id` |
| WF-05 form-read | Webhook POST `/hooks/forms` | Verify token scope, strip any value fields, Camunda message `application_form_detected` | Payload with a password-type field is rejected and logged |
| WF-06 submission-confirmed | Webhook POST `/hooks/applications` | Verify, correlate `submission_confirmed` with `application_draft_id` | Duplicate returns the same `application_id` |
| WF-07 withdraw | Webhook POST `/hooks/withdraw` | Look up wait state, correlate `withdrawn` to the active gateway | No waiting instance: acknowledge and log |
| WF-08 mail-poll | Cron every 15 minutes (consented users only) | Gmail read node with sender-domain filter, classify through API, Camunda message `reply_detected` | Token failure sets the reconnect flag and stops polling (EH-09) |
| WF-09 notifier | Camunda job `copilot.notify` | Template, email send (to the user only), in-app push | Failure retries 3 times, then inbox only |
| WF-10 timer-watchdog | Cron every 5 minutes | Query timers with `due_at` in the past and no `fired_at`, trigger catch-up | Fires once per timer (EH-12) |
| WF-11 note-export | Manual trigger | Read profile and tracker, write Markdown files to a local folder | No network node in the workflow (FR-SEC-006) |
| WF-12 error-handler | Error trigger on all workflows | Write dead-letter row, increment alert counter, notify the operator | Never forwards payload bodies, only references |

Workflow rules: credentials are stored in n8n credential entries backed by environment variables, never inline; workflow JSON exports are scanned for secrets in CI (FR-SEC-001); execution data retention is 7 days with payload saving off for WF-01, WF-04, WF-05 and WF-08.

### 6.5 Core input and output JSON schemas

All schemas use JSON Schema draft 2020-12 and are enforced at the gateway (model output) and at each API boundary (payloads). Every schema rejects unknown properties.

#### 6.5.1 Job extraction (`job_extraction`, output of AI_ExtractJD)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://copilot.local/schemas/job_extraction.json",
  "type": "object",
  "additionalProperties": false,
  "required": ["job_id", "title", "company", "requirements", "min_experience_years", "role_family", "location_rule", "text_sha256"],
  "properties": {
    "job_id": { "type": "string", "pattern": "^job_[a-z0-9]{4,}$" },
    "title": { "type": "string", "minLength": 2, "maxLength": 200 },
    "company": { "type": "string", "minLength": 1, "maxLength": 200 },
    "canonical_url": { "type": ["string", "null"], "format": "uri" },
    "text_sha256": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "role_family": { "type": "array", "minItems": 1, "items": { "enum": ["tech_consulting", "data_science", "ai_ml_product", "software_engineering", "analytics", "other"] } },
    "min_experience_years": { "type": ["number", "null"], "minimum": 0, "maximum": 40 },
    "location_rule": {
      "type": "object",
      "additionalProperties": false,
      "required": ["work_mode"],
      "properties": {
        "work_mode": { "enum": ["onsite", "hybrid", "remote", "unspecified"] },
        "cities": { "type": "array", "items": { "type": "string" } },
        "country": { "type": ["string", "null"] }
      }
    },
    "requirements": {
      "type": "array",
      "minItems": 1,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["requirement_id", "text", "level", "skill_tags", "jd_sentence_span"],
        "properties": {
          "requirement_id": { "type": "string" },
          "text": { "type": "string", "maxLength": 400 },
          "level": { "enum": ["must", "nice"] },
          "skill_tags": { "type": "array", "items": { "type": "string" } },
          "jd_sentence_span": { "type": "array", "items": { "type": "integer", "minimum": 0 }, "minItems": 2, "maxItems": 2 }
        }
      }
    },
    "eligibility_rules": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["rule", "hard"],
        "properties": {
          "rule": { "enum": ["experience", "location", "work_authorisation", "education", "notice_period", "other"] },
          "value": { "type": ["string", "number", "null"] },
          "hard": { "type": "boolean" }
        }
      }
    },
    "employer_expectations": { "type": "array", "items": { "type": "string", "maxLength": 300 } },
    "status": { "enum": ["open", "closed", "unknown"] }
  }
}
```

#### 6.5.2 Profile item (`profile_item`, output of AI_Extract, stored by AI_Save)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://copilot.local/schemas/profile_item.json",
  "type": "object",
  "additionalProperties": false,
  "required": ["item_id", "type", "title", "source_doc_id", "confidence"],
  "properties": {
    "item_id": { "type": "string", "pattern": "^pi_[a-z0-9]+$" },
    "type": { "enum": ["education", "experience", "project", "skill", "achievement", "certificate", "link"] },
    "title": { "type": "string", "maxLength": 200 },
    "organisation": { "type": ["string", "null"] },
    "start": { "type": ["string", "null"], "pattern": "^\\d{4}-\\d{2}(-\\d{2})?$" },
    "end": { "type": ["string", "null"], "pattern": "^(\\d{4}-\\d{2}(-\\d{2})?|present)$" },
    "bullets": { "type": "array", "items": { "type": "string", "maxLength": 400 } },
    "skill_tags": { "type": "array", "items": { "type": "string" } },
    "evidence_links": { "type": "array", "items": { "type": "string", "format": "uri" } },
    "source_doc_id": { "type": "string" },
    "position": { "type": "object", "additionalProperties": false, "properties": { "page": { "type": "integer" }, "bbox": { "type": "array", "items": { "type": "number" }, "minItems": 4, "maxItems": 4 } } },
    "confidence": { "type": "number", "minimum": 0, "maximum": 1 },
    "needs_review": { "type": "boolean" },
    "confirmed": { "type": "boolean" }
  }
}
```

#### 6.5.3 Fit report (`fit_report`, INT-08)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://copilot.local/schemas/fit_report.json",
  "type": "object",
  "additionalProperties": false,
  "required": ["report_id", "job_id", "profile_version", "band", "skill_score", "eligibility_result", "matched", "gaps", "reasons", "already_applied", "closed"],
  "properties": {
    "report_id": { "type": "string" },
    "job_id": { "type": "string" },
    "profile_version": { "type": "integer", "minimum": 1 },
    "band": { "enum": ["strong", "partial", "poor"] },
    "skill_score": { "type": "integer", "minimum": 0, "maximum": 100 },
    "role_alignment": { "type": "number", "minimum": 0, "maximum": 1 },
    "warnings": { "type": "array", "items": { "enum": ["outside_target_roles", "could_not_verify_posting"] } },
    "eligibility_result": {
      "type": "object",
      "additionalProperties": { "enum": ["met", "not_met", "unknown"] }
    },
    "matched": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["requirement", "profile_item_id", "similarity"],
        "properties": {
          "requirement": { "type": "string" },
          "profile_item_id": { "type": "string" },
          "similarity": { "type": "number", "minimum": 0, "maximum": 1 }
        }
      }
    },
    "gaps": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["requirement", "type", "suggestion"],
        "properties": {
          "requirement": { "type": "string" },
          "type": { "enum": ["must", "nice"] },
          "closest_item_id": { "type": ["string", "null"] },
          "suggestion": { "type": "string", "maxLength": 300 }
        }
      }
    },
    "reasons": { "type": "array", "items": { "type": "string", "maxLength": 300 } },
    "already_applied": { "type": "boolean" },
    "earlier_applied_at": { "type": ["string", "null"], "format": "date" },
    "closed": { "type": "boolean" },
    "user_decision": { "enum": ["apply", "skip", "pending"] }
  }
}
```

#### 6.5.4 Resume response (`resume_response`, INT-15)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://copilot.local/schemas/resume_response.json",
  "type": "object",
  "additionalProperties": false,
  "required": ["resume_id", "job_id", "cycle_no", "blocks", "ats_score", "score_breakdown", "shortlist_estimate", "below_target", "iterations"],
  "properties": {
    "resume_id": { "type": "string" },
    "job_id": { "type": "string" },
    "cycle_no": { "type": "integer", "minimum": 1 },
    "blocks": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["section", "text", "source_item_ids"],
        "properties": {
          "section": { "enum": ["summary", "experience", "projects", "skills", "education", "other"] },
          "text": { "type": "string" },
          "source_item_ids": { "type": "array", "minItems": 1, "items": { "type": "string" } },
          "status": { "enum": ["grounded", "unsupported"] }
        }
      }
    },
    "layout_changes": { "type": "array", "items": { "type": "string" } },
    "diff": { "type": "object", "additionalProperties": false, "properties": { "added": { "type": "integer" }, "changed": { "type": "integer" }, "removed": { "type": "integer" } } },
    "ats_score": { "type": "integer", "minimum": 0, "maximum": 100 },
    "score_breakdown": {
      "type": "object",
      "additionalProperties": false,
      "required": ["keyword_coverage", "skill_coverage", "format"],
      "properties": {
        "keyword_coverage": { "type": "integer", "minimum": 0 },
        "skill_coverage": { "type": "integer", "minimum": 0 },
        "format": { "type": "integer", "minimum": 0 }
      }
    },
    "missing_keywords": { "type": "array", "items": { "type": "string" } },
    "shortlist_estimate": {
      "type": "object",
      "additionalProperties": false,
      "required": ["label", "value"],
      "properties": { "label": { "const": "estimate" }, "value": { "enum": ["low", "medium", "high"] } }
    },
    "below_target": { "type": "boolean" },
    "iterations": { "type": "integer", "minimum": 0, "maximum": 3 }
  }
}
```

#### 6.5.5 Form fill response (`form_fill_response`, INT-19)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://copilot.local/schemas/form_fill_response.json",
  "type": "object",
  "additionalProperties": false,
  "required": ["form_id", "portal_domain", "fills", "unmapped", "answers"],
  "properties": {
    "form_id": { "type": "string" },
    "portal_domain": { "type": "string" },
    "fills": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["field_id", "value", "profile_path", "confidence"],
        "properties": {
          "field_id": { "type": "string" },
          "value": { "type": "string" },
          "profile_path": { "type": "string", "pattern": "^profile\\.[a-z_.\\[\\]0-9]+$" },
          "confidence": { "type": "number", "minimum": 0.8, "maximum": 1 }
        }
      }
    },
    "unmapped": { "type": "array", "items": { "type": "string" } },
    "answers": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["field_id", "draft", "source_item_ids"],
        "properties": {
          "field_id": { "type": "string" },
          "draft": { "type": "string" },
          "source_item_ids": { "type": "array", "minItems": 1, "items": { "type": "string" } },
          "reused_from": { "type": ["string", "null"] }
        }
      }
    }
  }
}
```

#### 6.5.6 Follow-up draft and reminder (`followup_draft`, INT-24)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://copilot.local/schemas/followup_draft.json",
  "type": "object",
  "additionalProperties": false,
  "required": ["application_id", "days_waiting", "draft_follow_up", "actions"],
  "properties": {
    "application_id": { "type": "string" },
    "days_waiting": { "type": "integer", "minimum": 1 },
    "draft_follow_up": {
      "type": "object",
      "additionalProperties": false,
      "required": ["subject", "body"],
      "properties": {
        "subject": { "type": "string", "maxLength": 150 },
        "body": { "type": "string", "maxLength": 1500 }
      }
    },
    "actions": { "type": "array", "items": { "enum": ["open", "dismiss", "snooze"] }, "minItems": 1 }
  }
}
```

#### 6.5.7 Outcome event and learning signal

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://copilot.local/schemas/outcome_and_signal.json",
  "$defs": {
    "outcome_event": {
      "type": "object",
      "additionalProperties": false,
      "required": ["event_id", "application_id", "type", "received_at", "detected_by"],
      "properties": {
        "event_id": { "type": "string" },
        "application_id": { "type": "string" },
        "type": { "enum": ["rejected", "interview", "test", "no_response", "withdrawn", "offer", "other"] },
        "received_at": { "type": "string", "format": "date-time" },
        "detected_by": { "enum": ["email", "manual", "timer"] },
        "from_domain": { "type": ["string", "null"] },
        "message_ref": { "type": ["string", "null"] },
        "confirmed_by_user": { "type": "boolean" }
      }
    },
    "learning_signal": {
      "type": "object",
      "additionalProperties": false,
      "required": ["signal_id", "user_id", "type", "ref_ids", "weight", "created_at"],
      "properties": {
        "signal_id": { "type": "string" },
        "user_id": { "type": "string" },
        "type": { "enum": ["fit_result", "skip", "edit", "revise_feedback", "answer", "outcome", "no_response", "mapping_correction"] },
        "ref_ids": { "type": "array", "items": { "type": "string" }, "minItems": 1 },
        "payload": { "type": "object" },
        "weight": { "type": "number", "minimum": 0, "maximum": 1 },
        "created_at": { "type": "string", "format": "date-time" }
      }
    }
  },
  "oneOf": [ { "$ref": "#/$defs/outcome_event" }, { "$ref": "#/$defs/learning_signal" } ]
}
```

#### 6.5.8 Interview preparation configuration (`interview_prep`, output of AI_Suggest)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://copilot.local/schemas/interview_prep.json",
  "type": "object",
  "additionalProperties": false,
  "required": ["application_id", "outcome_type", "topics"],
  "properties": {
    "application_id": { "type": "string" },
    "outcome_type": { "enum": ["interview", "test"] },
    "topics": {
      "type": "array",
      "minItems": 1,
      "maxItems": 5,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["topic", "jd_requirement", "profile_item_ids", "practice_prompt"],
        "properties": {
          "topic": { "type": "string", "maxLength": 120 },
          "jd_requirement": { "type": "string" },
          "profile_item_ids": { "type": "array", "items": { "type": "string" } },
          "practice_prompt": { "type": "string", "maxLength": 300 }
        }
      }
    },
    "user_reviewed": { "type": "boolean", "default": false }
  }
}
```

#### 6.5.9 Local log event (`log_event`, FR-LOG-001)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://copilot.local/schemas/log_event.json",
  "type": "object",
  "additionalProperties": false,
  "required": ["ts", "trace_id", "user_hash", "task_id", "route", "latency_ms", "validation"],
  "properties": {
    "ts": { "type": "string", "format": "date-time" },
    "trace_id": { "type": "string" },
    "user_hash": { "type": "string", "pattern": "^[a-f0-9]{16}$" },
    "task_id": { "type": "string" },
    "route": { "type": "string" },
    "model_id": { "type": ["string", "null"] },
    "prompt": { "type": "object", "additionalProperties": false, "properties": { "name": { "type": "string" }, "version": { "type": "integer" }, "sha256": { "type": "string" } } },
    "tokens_in": { "type": "integer", "minimum": 0 },
    "tokens_out": { "type": "integer", "minimum": 0 },
    "latency_ms": { "type": "integer", "minimum": 0 },
    "cache_hit": { "type": "boolean" },
    "validation": { "enum": ["ok", "repaired", "failed", "grounding_removed"] },
    "error_code": { "type": ["string", "null"] }
  }
}
```

#### 6.5.10 Cold-outreach context record (`outreach_context`, reserved, Won't in v1.0.0)

This schema is reserved so a later release can add outreach drafting without a data-model change. No worker, route or workflow in v1.0.0 produces or consumes it (FR-OUTREACH-001).

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://copilot.local/schemas/outreach_context.json",
  "type": "object",
  "additionalProperties": false,
  "required": ["context_id", "application_id", "recipient_role", "profile_item_ids", "user_must_send"],
  "properties": {
    "context_id": { "type": "string" },
    "application_id": { "type": "string" },
    "recipient_role": { "enum": ["recruiter", "hiring_manager", "referrer"] },
    "company": { "type": "string" },
    "jd_requirement_ids": { "type": "array", "items": { "type": "string" } },
    "profile_item_ids": { "type": "array", "minItems": 1, "items": { "type": "string" } },
    "tone": { "type": "string" },
    "user_must_send": { "const": true }
  }
}
```

### 6.6 Data architecture

The Candidate Profile and Learning Store is one PostgreSQL 16 database with the pgvector extension. Every table carries `user_id` with row-level security (`USING (user_id = current_setting('app.user_id')::uuid)`).

| Table | Purpose | Key columns and indexes |
| --- | --- | --- |
| `source_document` | Uploaded files | `doc_id`, `sha256` unique per user, `parse_status` |
| `candidate_profile`, `profile_item` | Versioned profile | `(user_id, profile_version)`, `item_id`, `confirmed` |
| `profile_item_embedding` | Vectors | `item_id`, `embedding vector(768)`, `embedding_model_id`; HNSW index `vector_cosine_ops`, `m=16`, `ef_construction=64` |
| `job_description`, `jd_requirement_embedding` | JD and requirements | `canonical_url` unique per user, `text_sha256`, `status` |
| `fit_report` | Reports | `(job_id, profile_version)` unique, `band`, `skill_score` |
| `resume_version`, `edit_record` | Resumes and edits | `cycle_no`, `ats_score`, file refs |
| `form_field_mapping`, `approved_answer` (with `question_embedding vector(768)`) | Mapping and answer library | `(portal_domain, field_label)`, HNSW index |
| `application_record`, `status_history`, `follow_up`, `outcome_event` | Tracker | `application_id`, `status`, `due_at` |
| `timer` | Durable timers mirror | `timer_type` (P21D, P14D), `due_at`, `fired_at`, index on `(fired_at, due_at)` |
| `learning_signal` | Signals | `type`, `weight`, `created_at` |
| `user_preference`, `consent_record` | Settings and consent | JSON preferences, `consent_type`, `revoked_at` |
| `idempotency_key`, `outbox`, `dead_letter`, `prompt_registry`, `audit_log` | Platform tables | Key unique per user, `sha256` per prompt, task reference |

```sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE profile_item_embedding (
  item_id uuid PRIMARY KEY REFERENCES profile_item(item_id) ON DELETE CASCADE,
  user_id uuid NOT NULL,
  embedding vector(768) NOT NULL,
  embedding_model_id text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX profile_item_embedding_hnsw ON profile_item_embedding
  USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64);
ALTER TABLE profile_item_embedding ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_rows ON profile_item_embedding
  USING (user_id = current_setting('app.user_id')::uuid);
-- Top-5 neighbours for one requirement vector, same model only
SELECT item_id, 1 - (embedding <=> $1) AS similarity
FROM profile_item_embedding
WHERE embedding_model_id = $2
ORDER BY embedding <=> $1
LIMIT 5;
```

## 7. Non-Functional System Constraints

All numeric limits are *(proposed)* defaults to calibrate in the pilot unless tied to a PID target.

### 7.1 Performance and latency

| ID | Constraint | Limit | Source |
| --- | --- | --- | --- |
| NFR-001 | Fit report from JD submission | 30 s at p95 for a JD of up to 1,500 words | PID objective 1 (decision under 1 min) |
| NFR-002 | Resume cycle including up to 3 internal improvement rounds | 90 s at p95; user effort under 10 min at median in the pilot | PID objective 2 |
| NFR-003 | Form read and fill; extra-question drafts | 5 s at p95; 20 s at p95 | PID objective 4 |
| NFR-PERF-04 | Token generation window per call | Output at most 3,000 tokens for drafting, 2,000 for extraction, 800 for answers; hard timeout 60 s local, 30 s cloud | Section 6.2 |
| NFR-PERF-05 | Vector lookup | Top-5 over 500 vectors under 300 ms at p95; embedding of one item under 400 ms local | FR-AGENT-004 |
| NFR-PERF-06 | Context budget | Input at most 8,000 tokens for drafting; truncation by relevance rank | FR-AGENT-005 |
| NFR-PERF-07 | Mailbox poll interval | Every 15 min, consented users only, at most 50 messages per poll | WF-08 |
| NFR-PERF-08 | Notification delivery | Within 5 min at p95 | BRD-054 |
| NFR-018 | Timer lag | Within 15 min of due time; catch-up fires once after downtime | EH-12 |
| NFR-PERF-09 | Concurrency | 2 concurrent local model calls; 4 active worker jobs; queue depth alert at 50 | Section 6.2, 6.3 |

### 7.2 Security and data privacy

| ID | Constraint | Requirement |
| --- | --- | --- |
| NFR-007 | Encryption and isolation | TLS 1.2 or higher in transit; disk or column encryption at rest; row-level security by `user_id`; cross-user queries return zero rows |
| NFR-SEC-02 | Credential insulation | API keys (`OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`), OAuth secrets, HMAC secret and database password come from environment variables or a local secrets file outside the repository; none appear in code, n8n workflow JSON, logs or the extension package |
| NFR-SEC-03 | Local validation | Uploaded files are type-checked, size-limited and antivirus-scanned before parsing; payloads are validated against the schemas in section 6.5 at every boundary; unknown properties are rejected |
| NFR-014 | Extension safety | Manifest V3, per-portal host permissions, no remote code, no password, OTP, CAPTCHA or file-upload capture, payload tests in CI |
| NFR-008 | Privacy and consent | Minimum data, separate revocable consent for processing, cloud models, learning and email; deletion within 30 days; legal review against India's Digital Personal Data Protection Act, 2023 before the pilot |
| NFR-010 | Per-user learning isolation | No cross-user reads, shared vectors or shared model training |
| NFR-SEC-07 | Prompt-injection resistance | JD, resume and form text are data inside delimiters; outputs are schema-validated; no tool or network access is granted to a model |
| NFR-SEC-08 | Cloud data minimisation | Cloud routes receive only task fields, no contact details, only with cloud-model consent |

### 7.3 Offline storage and note repositories

| ID | Constraint | Requirement |
| --- | --- | --- |
| NFR-OFF-01 | Local-first operation | The platform runs with Ollama, PostgreSQL, n8n and the Camunda engine on the user's machine or one self-hosted server; with no network, profile, fit checks (local routes), resume drafting and tracker views continue to work, and cloud routes and mailbox polling pause |
| NFR-OFF-02 | Offline note repositories | Markdown export of profile summaries, application notes and learned preferences to a local folder (Obsidian vault or Notion import folder) through WF-11, with no network node and no write to a third-party service |
| NFR-OFF-03 | Local logs | JSONL logs and metrics stay in `${COPILOT_HOME}/logs`; nothing is shipped off the machine unless the operator configures it |
| NFR-OFF-04 | Backup and recovery | Nightly `pg_dump` and file-store copy to a local path, encrypted; restore tested before the pilot |

### 7.4 Reliability, auditability and cost

| ID | Constraint | Requirement |
| --- | --- | --- |
| NFR-011 | Availability | Best effort for the demo and early users; the extension keeps filled fields and shows a retry prompt if the API is down |
| NFR-012 | Cost and portability | Open-source or free-tier tools only; one swappable model interface; cached repeated calls; no paid licence in v1.0.0 (confirm Camunda 8 Self-Managed licence terms before any commercial use, otherwise run the BPMN on an open-source engine) |
| NFR-013 | Auditability | Model ID, input versions, suggestion, user edit and time per AI output |
| NFR-017 | Observability | Latency, error rate per interface, timer lag, acceptance share; alert within 5 min of a breach |
| NFR-004 | Groundedness | 0 exported statements without a profile source in the test set |
| NFR-005 | ATS parse accuracy | At least 95% of fields parsed correctly on the pilot test set |
| NFR-006 | Auto-fill coverage | At least 80% of repeated fields filled, no more than 2% of filled fields wrong |
