# BIRDS: AI Job Application Copilot

Business Integration, Requirements & Design Specification · Oct 28, 2026 · @soahil

## 1. Executive Summary & Alignment

The To-Be model replaces a 14-20 minute manual loop per job (reading, OTP waiting, form re-entry) plus 2-4 resume rework loops with five AI-assisted modules on one master profile, where the candidate approves every output and the platform learns from each application.

### 1.1 Purpose, scope and sources

This BIRDS converts the PID objectives and the gap between the As-Is and To-Be BPMN models into testable requirements, interface specifications, role definitions and a migration plan. It is written for business sign-off and engineering hand-off.

Source assets reviewed: the Project Initiation Document (28 Oct 2026); As-Is BPMN Process0 (overview), Process1 (discovery and screening), Process2 (resume tailoring), Process3 (submission and tracking); To-Be BPMN ToBe0 (overview), ToBe1 (profile and fit check), ToBe2 (resume engine), ToBe3a (fill and submit), ToBe3b (track and follow up). The single As-Is Process3 is split into ToBe3a and ToBe3b.

Conventions: BRD-nnn functional requirement, NFR-nnn non-functional requirement, INT-nn interface, VAL-nn validation rule, EH-nn error-handling rule, G-nn model gap. BPMN element IDs (for example AI\_Score, JS\_Review) are quoted exactly as in the models. All numeric targets are PID proposals to be validated in the pilot, not measured results.

### 1.2 PID objectives mapped to the To-Be process

| PID objective | Proposed target | To-Be mechanism (BPMN elements) | As-Is pain replaced | Requirements |
| --- | --- | --- | --- | --- |
| Stop wasted reading | Fit decision under 1 min (from about 5 min) | ToBe1: AI\_ExtractJD, AI\_Compare, AI\_Check, AI\_Score, AI\_Fit, then AI\_SendStrong / AI\_SendPartial / AI\_SendPoor | Process1: Task\_Read, Gw\_Match, Gw\_Eligible | BRD-008 to BRD-017 |
| Faster resume tailoring | Under 10 min, at most 1 rework loop | ToBe2: AI\_Analyze, AI\_Map, AI\_Draft, AI\_Layout, AI\_Rule, AI\_Target / AI\_Tries / AI\_Improve loop, then JS\_Review | Process2: rework loop of 2-4 times (Flow\_29, Flow\_37) | BRD-018 to BRD-029 |
| ATS-ready output | At least 95% of fields parsed correctly | ToBe2: AI\_Analyze and AI\_Layout (ATS-safe format), AI\_Rule (ATS score) | Process2: Task\_Review, Gw\_Format, Task\_FixFormat | BRD-019, BRD-022, NFR-005 |
| Less form filling | At least 80% of repeated fields auto-filled | ToBe3a: AI\_Classify, AI\_DraftAns, AI\_SendForm | Process3: Task\_Fix, 8-12 min manual re-entry | BRD-031 to BRD-036, NFR-006 |
| Full visibility | 100% of applications logged, including referrals | ToBe3b: AI\_Start, AI\_Log, tracker view | Process3: Task\_Log (Excel / Notion) | BRD-043, BRD-044, BRD-056 |
| Timely follow-up | A reminder for every silent application | ToBe3b: AI\_Timer (P21D), AI\_SendRem, JS\_Followup, AI\_Timer2 (P14D) | Process3: Timer\_Week1, Task\_FollowUp, Timer\_Week2 | BRD-046 to BRD-048 |
| Improve with use | Time per application falls; unedited acceptance rises | Learning Store written by AI\_LearnJD, AI\_LearnSkip, AI\_Learn, AI\_LearnAns, AI\_LearnNR, AI\_LearnOut; read by AI\_Compare, AI\_Check, AI\_Map, AI\_Classify | None (new capability) | BRD-057 to BRD-062 |

### 1.3 What changes from As-Is to To-Be

| Dimension | As-Is | To-Be |
| --- | --- | --- |
| Entry point | Job search with filters, alerts, recruiter and careers-page entries (Process1) | Starts at "Found a job I want to consider"; job search stays out of scope (ToBe0) |
| Fit decision | Candidate reads each JD (about 5 min) and judges skills and eligibility | AI fit report with three bands, reasons and gaps; candidate decides (ToBe1) |
| Resume | Hand-edited in Word, Docs, Canva or LaTeX; exported, reviewed, optionally sent to an external ATS checker | Platform analyses layout, maps profile to JD, drafts from profile facts, scores ATS; candidate reviews and approves (ToBe2) |
| Data | Resumes, projects, trackers and answers scattered across tools | One Candidate Profile and Learning Store shared by all modules |
| Portal work | Manual account, OTP, upload, field fixing and re-typing | Login and OTP remain manual; extension fills repeated fields and drafts extra answers (ToBe3a) |
| Tracking | Manual log in Excel or Notion; follow-up after 7 + 7 days | Automatic log; reminder with draft email after 21 days, no-response after 14 more (ToBe3b) |
| Learning | None; every application starts from scratch | Per-user learning from fit results, skips, edits, approved answers and outcomes |
| Swimlanes | Job Seeker plus external parties | Job Seeker, AI Platform, plus external Company Portal / ATS and Employer / Recruiter Email |

### 1.4 Model observations requiring a decision

Reviewing the To-Be diagrams against the As-Is flow and the PID found eleven gaps. Each has a recommendation and a requirement that carries it, so design review can accept or reject them explicitly.

| ID | Observation and evidence | Recommendation | Carried by |
| --- | --- | --- | --- |
| G-01 | ToBe2: the "Skip this job" end event (JS\_EndSkipped) sends nothing to the platform, so skip reasons are not learned. ToBe1 does send one (JS\_SendSkip). | Add a send task mirroring JS\_SendSkip. | BRD-029 |
| G-02 | As-Is Process2 has "Write or adapt cover letter" (Task\_Cover). ToBe2 and the PID scope list omit it. | Decide: include as optional (Could). | BRD-028 |
| G-03 | ToBe3a has no failed-submission path. As-Is Process3 has "Fix errors and resubmit" (Flow\_33, Flow\_34); ToBe3a JS\_Confirm has one path and AI\_Detect has no timeout. | Add a "Did you submit?" branch with No and timeout outcomes. | BRD-036, EH-08 |
| G-04 | ToBe3a "Job closed (return to Process 1)" is not signalled to the platform or tracker. | Send a closed-posting event; mark the JD closed. | BRD-039 |
| G-05 | ToBe3b starts only from an extension-confirmed submission, but the PID requires 100% logging including referrals. | Add a manual "Add application" entry into AI\_Log. | BRD-044 |
| G-06 | Timer values differ: As-Is 7 + 7 days, ToBe3b 21 + 14 days, PID "for example 21 days", annotations "14-21 days". | Make both waits configurable; default 21 and 14 days. | BRD-047, BRD-048 |
| G-07 | One withdraw action is routed to two catch events (Message\_Flow\_35 and \_36) behind two event-based gateways. | Correlate by application ID and current wait state. | BRD-051, INT-23 |
| G-08 | ToBe2 learns only on approval (AI\_Learn). Revise feedback and abandoned reviews are lost. | Log revise feedback as learning signals. | BRD-026 |
| G-09 | ToBe1 runs the duplicate and closed check (AI\_Check) after extraction and comparison, wasting model calls on repeats. | Run a cheap URL / title duplicate check first. | BRD-011 |
| G-10 | Not modelled: consent for email access (needed by AI\_CatchReply), cold-start preference questions, and viewing, correcting or resetting learned data (all in the PID). | Add an onboarding step to the ToBe1 setup flow. | BRD-058, BRD-060, NFR-009 |
| G-11 | AI\_Check must fetch the employer's posting to detect "closed", but no external participant is drawn. | Model a "Job posting page" participant or document the outbound call. | INT-06 |

## 2. Functional & Non-Functional Requirements

The matrix below is prioritised with MoSCoW. Must means required for the five-module competition demo or for user trust and safety; Should is planned but can slip; Could is optional; Won't is excluded from this release. Acceptance criteria use Given-When-Then, and VAL-nn, EH-nn and INT-nn references point to Section 3.

### 2.1 Master profile and job-fit check (ToBe1)

| ID | Requirement | Priority | Source traceability | Acceptance criteria (Given-When-Then) |
| --- | --- | --- | --- | --- |
| BRD-001 | **Document intake.** Accept resumes (PDF, DOCX) and supporting documents (project write-ups, certificates, links) during first-time setup. | Must | ToBe1: JS\_StartA, JS\_Upload, JS\_SendDocs, AI\_Docs (Message\_Flow\_38); PID scope: master profile | Given a new user on setup, when they upload 1-10 files or links, then the platform acknowledges "Documents received" listing each item as accepted or rejected with a reason within 5 s (VAL-01, EH-01). |
| BRD-002 | **Entity extraction.** Extract skills, experience, projects, education, achievements and links, tagging each entity with its source file and position. | Must | AI\_Extract; PID pain point 3; approach row 5 | Given an accepted resume, when extraction runs, then every entity has a source document ID and a confidence value, and entities below threshold are marked "needs review" (EH-02). |
| BRD-003 | **Draft master profile.** Merge entities across documents into one structured draft, de-duplicating repeats and keeping provenance. | Must | AI\_Build, AI\_SendDraft, JS\_CatchDraft (Message\_Flow\_39) | Given three documents describing the same project, when the draft is built, then the profile shows one project entry linked to all three sources. |
| BRD-004 | **Confirmation gate.** Nothing enters the master profile until the user reviews, corrects and explicitly confirms it. | Must | JS\_Review, JS\_SendConfirm, AI\_Confirmed (Message\_Flow\_40); PID trust principle | Given a draft profile, when the user edits a field and confirms, then the edited version is saved; and when the user leaves without confirming, then no other module can use the draft. |
| BRD-005 | **Profile persistence.** Save the confirmed profile in the per-user Candidate Profile and Learning Store. | Must | AI\_Save, DataAssociation\_01 | Given a confirmed profile, when saved, then it is readable by AI\_Compare, AI\_Map and AI\_Classify for that user only; and on a save failure the user's edits are kept and an error is shown (EH-11). |
| BRD-006 | **Profile maintenance.** Let the user add or edit items later (new project, certificate) with version history. | Should | PID assumption "keep master profile current"; pain point 3 | Given a confirmed profile, when the user adds a project, then a new profile version is stored and later fit checks and resumes use it. |
| BRD-007 | **Conflict detection.** Flag contradictory facts across documents (two end dates for one role) for the user to resolve. | Could | AI\_Build; VAL-06 | Given two documents with different end dates for one role, when the draft is built, then the conflict is flagged and must be resolved before confirmation. |
| BRD-008 | **Job description intake.** Accept a pasted JD or a link, falling back to paste if the link cannot be read. | Must | JS\_StartB, JS\_Paste, JS\_SendJD, AI\_JD (Message\_Flow\_41) | Given a job link, when the page cannot be fetched, then the user is asked to paste the text and the earlier input is kept (EH-03, VAL-03). |
| BRD-009 | **JD extraction.** Extract required skills, minimum experience, location or remote rule, eligibility conditions and employer expectations. | Must | AI\_ExtractJD; PID objective 1 | Given a valid JD, when extracted, then each requirement is labelled must-have or nice-to-have and linked to its supporting JD sentence. |
| BRD-010 | **Profile-to-JD comparison.** Compare JD requirements with the master profile by semantic similarity, not keywords alone. | Must | AI\_Compare, DataAssociation\_02; approach row 1 | Given the requirement "data visualisation" and a profile skill "Power BI dashboards", when compared, then the requirement is marked matched and the profile evidence is cited. |
| BRD-011 | **Duplicate and closed check.** Detect an already-applied or closed posting before the fit score is shown. | Must | AI\_Check, AI\_App, DataAssociation\_03; G-09, G-11 | Given a posting already in the tracker (same URL, or same company, title and location), when a JD is submitted, then the report says "already applied on \<date>" and shows the not-apply reasons; a posting detected as closed is reported the same way. |
| BRD-012 | **Fit and eligibility scoring.** Score skill fit and eligibility rules (experience, location) separately; an eligibility failure caps the band at Poor. Bands are Strong, Partial and Poor, with configurable thresholds. | Must | AI\_Score, AI\_Fit (Flow\_24 for Score to Fit; Flow\_33 to Flow\_35 for the three fit outputs); Process1 Note\_Eligible (filters differ from real JD rules) | Given a JD requiring 5+ years and a profile with 1 year, when scored, then the band is Poor with the reason "experience below stated minimum", whatever the skill match. |
| BRD-013 | **Fit report content.** Strong: apply recommendation. Partial: gaps and what to improve. Poor: reasons not to apply. Every statement cites JD text and profile evidence. | Must | AI\_SendStrong, AI\_SendPartial, AI\_SendPoor (Message\_Flow\_42 to \_44), JS\_CatchFit | Given a Partial result, when the report is returned, then each gap lists the JD requirement, the closest profile evidence and one improvement suggestion. |
| BRD-014 | **Candidate override.** The user can apply to any job whatever the band; the platform never blocks. | Must | JS\_Apply gateway; PID risk "Wrong do-not-apply advice" | Given a Poor-fit report, when the user chooses Apply, then the job is accepted and the warning is stored with it. |
| BRD-015 | **Hand-off of an accepted job.** Pass JD, fit report and profile version to the resume engine. | Must | JS\_EndAccepted; ToBe2 JS\_Start | Given an accepted job, when ToBe2 starts, then the request carries job ID, fit report ID and profile version, and the user re-uploads nothing. |
| BRD-016 | **Learn from every fit result.** Record JD, extracted requirements, band and the user's decision for every report. | Must | AI\_Merge, AI\_LearnJD, DataAssociation\_04; PID learning loop | Given reports in all three bands, when each completes, then one learning record per report exists in the Store with the apply or skip decision attached. |
| BRD-017 | **Skip capture.** On "No" the user may pick a reason (skills, location, seniority, pay, company, other); it is recorded for learning. | Should | JS\_SendSkip, AI\_Skip, AI\_LearnSkip (Message\_Flow\_45) | Given a skip, when the user picks a reason or none, then a skip record is stored and the same JD is not re-scored unless resubmitted. |

### 2.2 Resume engine (ToBe2)

| ID | Requirement | Priority | Source traceability | Acceptance criteria (Given-When-Then) |
| --- | --- | --- | --- | --- |
| BRD-018 | **Tailoring request with feedback.** The user requests a tailored resume for an accepted job and may add feedback (tone, emphasis, sections to keep). | Must | ToBe2: JS\_Start, JS\_JoinReq, JS\_SendReq, AI\_Req (Message\_Flow\_27) | Given an accepted job, when the user requests a resume, then generation starts with the profile version, JD and feedback, and progress is shown; on a Revise loop earlier feedback is retained. |
| BRD-019 | **Layout analysis and ATS-safe correction.** Analyse length, fonts, columns, tables, images and headings, and fix what hurts ATS parsing. | Must | AI\_Analyze, AI\_Layout; PID objective 3; Process2 Task\_Review, Gw\_Format, Task\_FixFormat | Given a resume with a two-column table layout, when analysed, then the output is single-column with standard headings and the layout changes are listed; a parse test returns at least 95% of fields correctly (NFR-005). |
| BRD-020 | **Profile-to-JD mapping with extra items.** Rank profile items for the JD and pull in relevant projects, achievements or skills that sit in the master profile but not on the main resume. | Must | AI\_Map, DataAssociation\_01 (ToBe2); PID pain point 3 | Given a JD asking for Kafka, when a confirmed Kafka project exists in the profile but not on the resume, then it is proposed for inclusion with its source. |
| BRD-021 | **Grounded drafting.** Draft summary, experience, project and skills text only from master profile facts; each statement links to a profile item and invented employers, dates, metrics or credentials are blocked. | Must | AI\_Draft; PID constraint "never invent"; risk "AI invents or exaggerates" | Given a drafted resume, when the grounding check runs, then 100% of statements map to a profile item; an unmapped statement is removed or marked "unsupported" and is not exported (EH-05, NFR-004). |
| BRD-022 | **ATS score and shortlisting estimate.** Calculate keyword and skill coverage, format checks and an estimate of shortlisting likelihood, labelled as an estimate, with gap explanations. | Must | AI\_Rule; Note\_Estimate; PID objective 3 and risk "Misleading ATS score" | Given a drafted resume and JD, when scored, then the user sees a 0-100 score, its breakdown and the missing keywords, with the label "Estimate, not a guarantee" visible (VAL-09). |
| BRD-023 | **Automatic improvement loop.** If the score is below the user's target, improve keywords and wording and re-score up to 3 times, then return the best version with a below-target warning. | Must | AI\_Target, AI\_Tries, AI\_Improve, AI\_JoinDraft (Flow\_22 to Flow\_26); Note\_Warning | Given a score below target, when 3 rounds do not reach it, then the best-scoring version is returned with a warning and the gap list; the loop never exceeds 3 rounds (EH-06). |
| BRD-024 | **Return resume, score and suggestions.** Show the resume with a change view against the previous version, the score and the suggestions. | Must | AI\_SendResume, JS\_CatchResume (Message\_Flow\_28), JS\_Review | Given a returned resume, when the user opens it, then each added, changed or removed line is highlighted with its reason and can be edited inline. |
| BRD-025 | **Three-way decision.** The user chooses Revise (new cycle with feedback), Approve (send the edited version) or Skip this job. | Must | JS\_Choice (Flow\_06 to Flow\_08), JS\_SendApprove (Message\_Flow\_29) | Given a reviewed resume, when the user picks Revise, then a new cycle starts with their feedback; Approve sends the edited version; Skip ends the job. |
| BRD-026 | **Learn from edits.** On approval, compare the suggested and final text and store what the user changed; also store revise feedback and abandoned reviews as signals. | Must | AI\_Approved, AI\_Learn, DataAssociation\_02 (ToBe2); G-08; PID learning loop | Given the user changed 3 phrases, when the resume is approved, then 3 before-and-after edit records tagged with job type and section are stored; revise feedback is stored even if the user never approves. |
| BRD-027 | **Final version and export.** Save the approved resume under a job-specific file name and offer PDF and DOCX download. | Must | AI\_SaveFinal, JS\_End; Process2 Task\_SaveVersion, Task\_SaveFinal | Given an approved resume for "Acme - Data Analyst", when saved, then the file name holds company, role and date, the version is linked to the job ID, and PDF and DOCX downloads are available (VAL-10). |
| BRD-028 | **Cover letter.** Draft an optional cover letter from profile facts for the job. | Could | Process2 Task\_Cover (absent from ToBe2); G-02 | Given a cover letter request, when drafted, then it uses only profile facts and follows the same review and approval as the resume. |
| BRD-029 | **Record skip at resume stage.** Send the skip decision and reason to the platform when the user skips after reviewing. | Should | ToBe2 JS\_EndSkipped; G-01 | Given a skip at the resume decision, when confirmed, then a skip record with reason is stored (as BRD-017) and the job is marked "skipped after tailoring". |

### 2.3 Application assistant (ToBe3a)

| ID | Requirement | Priority | Source traceability | Acceptance criteria (Given-When-Then) |
| --- | --- | --- | --- | --- |
| BRD-030 | **Extension pairing.** Install the browser extension, link it to the user's account and use least-privilege site access. | Must | ToBe3a JS\_SendAsk (implicit client); PID scope: browser extension; NFR-014 | Given an installed extension, when the user signs in, then it is paired to their account and acts only on pages the user activates it for. |
| BRD-031 | **Form read request.** When the user asks on an open application page, the extension reads the form structure (labels, types, options) and sends it to the platform. | Must | JS\_Open, JS\_SendAsk, AI\_Form (Message\_Flow\_19) | Given an open application page, when the user clicks Read form, then the platform receives labels, types and options only (no password fields or typed values) and responds within 10 s (INT-18). |
| BRD-032 | **Field classification and fill.** Classify each field and fill repeated details (name, contact, education, experience, links, notice period) from the profile. | Must | AI\_Classify, DataAssociation\_01 (ToBe3a); PID objective 4 | Given a form of 20 fields where 16 are repeated personal or education items, when filled, then at least 16 are populated correctly (80%). |
| BRD-033 | **Visible confidence, no silent fill.** Show fill confidence per field; low-confidence or unmapped fields stay empty and are highlighted. | Must | AI\_Classify, AI\_SendForm; Process3 Gw\_Parsed | Given a field below the confidence threshold, when the form is returned, then the field is left empty, flagged and explained (EH-07). |
| BRD-034 | **Extra-question drafts.** Draft answers to non-standard questions (project overview, video script, notes) from profile and job, offering similar approved earlier answers first. | Must | AI\_DraftAns, JS\_CatchForm (Message\_Flow\_20); PID approach row 7 | Given the question "Describe a project using data pipelines", when drafted, then the answer uses only profile facts, names its source project and is editable. |
| BRD-035 | **Review-before-submit gate.** The user reviews, edits and clicks submit; the platform never submits for the user. | Must | JS\_SendSubmit (Message\_Flow\_21); PID out of scope "applying without review" | Given a filled form, when the user has not clicked the portal's own submit control, then neither platform nor extension submits anything. |
| BRD-036 | **Submission detection and check.** Detect the submit click and ask "Did you submit?" with Yes, No or Later; on No or no reply, keep the draft and remind the user. | Must | AI\_Detect, AI\_SendCheck, JS\_CatchCheck (Message\_Flow\_22); G-03 | Given a detected submit click, when the check appears, then Yes triggers BRD-037; No keeps the application open with a reminder; no reply in 24 h creates the same reminder (EH-08). |
| BRD-037 | **Confirmation and hand-off.** The user's "Confirmed submitted" is sent to the platform and starts the tracker flow. | Must | JS\_Confirm, JS\_SendConfirm, AI\_Confirmed (Message\_Flow\_23); ToBe3b AI\_Start | Given the user confirms, when received, then exactly one tracker record is created for that job and resume version and the confirmation is acknowledged (EH-10). |
| BRD-038 | **No credential handling.** The platform and extension never read, store or transmit portal passwords or OTPs; login and OTP stay manual. | Must | JS\_Login; Note\_Login "Not automated: portal security"; Process3 Gw\_Account to Catch\_Otp | Given a login page, when the extension runs, then password and OTP fields are excluded from capture and from every payload (verified by payload tests). |
| BRD-039 | **Closed-posting signal.** When the user finds the posting closed, send a closed event; the platform marks the JD closed. | Should | JS\_Open\_Gw, JS\_EndClosed; G-04 | Given a closed posting, when the user marks it closed, then the job status becomes Closed and any pending reminder for it is removed. |
| BRD-040 | **Graceful degradation.** If a portal cannot be filled, show copy-ready suggestions and allow manual field mapping. | Should | PID risk "Portals block or break auto-fill" | Given an unsupported portal, when the form cannot be read, then the user gets a copy panel with profile values and may map a field by hand. |
| BRD-041 | **Portal coverage plan.** Support portals and ATS platforms common in India, in priority order, growing site by site. | Should | PID constraints "gradual, site by site" and "India only" | Given the supported-portal list, when a user visits a listed portal, then the extension offers Read form; unsupported domains show the BRD-040 fallback. |
| BRD-042 | **Correction learning.** Store fields the user corrects after fill as mapping signals per portal. | Should | AI\_Classify; Process3 Task\_Fix (re-entry loop); PID learning loop | Given the user corrects a field, when the form is submitted, then a record (portal domain, field label, corrected profile path) is stored and used next time. |

### 2.4 Tracker and follow-up (ToBe3b)

| ID | Requirement | Priority | Source traceability | Acceptance criteria (Given-When-Then) |
| --- | --- | --- | --- | --- |
| BRD-043 | **Automatic application log.** Log each confirmed application with source, date, portal, job ID and resume version. | Must | ToBe3b AI\_Start, AI\_Log, DataAssociation\_01; PID objective 5 | Given a confirmed submission, when logged, then the record holds job ID, company, role, source, applied date, portal URL and resume version ID. |
| BRD-044 | **Manual add for outside applications.** Let the user add an application made outside the extension (referral, recruiter, email) and attach a resume version. | Must | PID objective "including referrals"; Process1 Start\_Recruiter; G-05 | Given a referral application, when the user adds it with company, role, date and source "referral", then it appears in the tracker and follows the same follow-up timers. |
| BRD-045 | **Save approved answers.** Store answers the user approved so they can be reused for similar questions. | Must | AI\_LearnAns, DataAssociation\_02 (ToBe3b); PID learning loop | Given an approved project-overview answer, when logged, then question, final answer, job context and edit distance are stored and retrievable by similarity. |
| BRD-046 | **Outcome wait.** After logging, wait for one of: withdrawal, reply, or no reply for the follow-up period; the first event cancels the others. | Must | AI\_Wait event-based gateway (Flow\_25 to Flow\_27) | Given a logged application, when a reply arrives on day 10, then the 21-day timer is cancelled and no reminder is sent. |
| BRD-047 | **Follow-up reminder with draft.** After the configured wait (default 21 days) with no reply, remind the user with a drafted follow-up email; the user reviews and sends it. | Must | AI\_Timer (P21D), AI\_SendRem, JS\_Reminder, JS\_Followup (Message\_Flow\_37); PID objective 6; G-06 | Given 21 days without a reply, when the timer fires, then a reminder with a draft naming role, company and applied date is sent to the user, and nothing is emailed to the employer until the user sends it. |
| BRD-048 | **No-response status.** If a further wait (default 14 days) passes after the reminder with no reply, mark "No response" and learn from it. | Must | AI\_Wait2, AI\_Timer2 (P14D), AI\_UpdateNR, AI\_LearnNR | Given 14 days after the reminder with no reply, when the timer fires, then the status becomes No response and a learning record is stored. |
| BRD-049 | **Manual status update.** The user can set status (replied, rejected, interview, test, offer, withdrawn) at any time. | Must | AI\_CatchReply label "email or manual update" | Given an application, when the user sets Interview, then the status updates, timers stop and the BRD-052 outcome flow runs. |
| BRD-050 | **Email reply detection (opt-in).** With consent, read-only mailbox access detects employer replies and proposes Rejected, Interview, Test or Other. | Should | AI\_CatchReply, AI\_CatchReply2 (Message\_Flow\_38, \_39); PID dependency "email access with permission" | Given consent and a reply from the employer's domain, when received, then the application is matched, a status is proposed and the user can confirm or correct it (EH-09). |
| BRD-051 | **Withdrawal.** The user can withdraw an application at either wait stage; status updates and timers stop. | Must | JS\_StartWithdraw, JS\_SendWithdraw, AI\_CatchWd, AI\_CatchWd2, AI\_UpdateWd, AI\_UpdateWd2 (Message\_Flow\_35, \_36); G-07 | Given an application in the first or second wait, when the user withdraws, then the status is Withdrawn and no further reminder is sent. |
| BRD-052 | **Outcome recording.** Record the outcome (rejected, interview, test) and store it for learning. | Must | AI\_JoinReply, AI\_UpdateReply, AI\_LearnOut, DataAssociation\_04 (ToBe3b) | Given an outcome, when recorded, then the application status and a learning record (resume version, fit band, outcome) are written together. |
| BRD-053 | **Preparation suggestions.** For an interview or test invite, suggest preparation from the JD and the profile. | Should | AI\_Invite, AI\_Suggest; Process3 Sub\_Prepare | Given an interview invite, when received, then the user gets a list of at most 5 topics tied to JD requirements and profile projects. |
| BRD-054 | **Outcome notification.** Notify the user of every outcome in the app and by email. | Must | AI\_Notify, JS\_Outcome (Message\_Flow\_40) | Given a new outcome, when recorded, then the user is notified within 5 min and the notice links to the application. |
| BRD-055 | **Consistent application states.** Keep one status per application with allowed transitions (Applied, Following up, No response, Replied, Interview, Test, Rejected, Withdrawn, Offer, Closed) and ignore duplicate or out-of-order messages. | Must | ToBe3b state flow; EH-10 | Given status Rejected, when a late no-reply timer fires, then the status stays Rejected. |
| BRD-056 | **Single tracker view.** Show all applications in one list or board with filters for status, source and date. | Must | PID objective 5; Process3 Task\_Log | Given 30 applications from mixed sources, when the user filters by No response, then only those are shown. |

### 2.5 Learning loop, consent and data rights (cross-cutting)

| ID | Requirement | Priority | Source traceability | Acceptance criteria (Given-When-Then) |
| --- | --- | --- | --- | --- |
| BRD-057 | **Per-user learning isolation.** Learned data is stored and used only for its owner; nothing is shared across users. | Must | PID out of scope "learning across users"; decision "Learning: private to each user" | Given two users, when user A's data shapes suggestions, then no record or derived value from A appears in B's results (tested with seeded data). |
| BRD-058 | **Learning centre.** The user can view, correct and reset what the platform has learned (preferences, edits, answers, mappings). | Must | PID learning loop paragraph; G-10 | Given learned records, when the user resets, then all are deleted and later suggestions use defaults. |
| BRD-059 | **Outcome-weighted learning.** Weight real outcomes (reply, interview) above edits when ranking which projects and skills to highlight. | Should | PID risk "Learning from wrong signals"; approach row 9; AI\_LearnOut | Given two projects where one led to interviews for similar roles, when ranking for a similar JD, then it ranks higher and the reason is shown. |
| BRD-060 | **Cold-start defaults.** At sign-up ask a few preference questions (tone, length, target roles, ATS target) and use strong defaults until about 10 applications exist. | Should | PID risk "cold start"; assumption of 10-20 applications; G-10 | Given a new user, when onboarding completes, then preferences are stored and used from the first resume. |
| BRD-061 | **Noisy-signal guard.** Give zero weight to suggestions accepted within 5 s of display. | Could | PID risk "rushed accept" | Given a suggestion accepted within 5 s, when learning runs, then the signal is stored with weight 0 and is not used for ranking. |
| BRD-062 | **Acceptance metrics.** Record time per application stage and the share of suggestions accepted without edits. | Should | PID objective "Improve with use" | Given a closed application, when finished, then stage times and the acceptance share are saved for the user's progress view and the pilot report. |
| BRD-063 | **Consent management.** Record separate, revocable consent for data processing, learning and email access. | Must | PID constraint "consent"; NFR-008; G-10 | Given no email consent, when the tracker runs, then no mailbox is read; on revocation, reading stops within 1 min and retrieved message content is deleted. |
| BRD-064 | **Data export and deletion.** The user can export profile and tracker data and delete the account and all data. | Must | PID constraint "clear deletion option" | Given a confirmed deletion request, when processed, then documents, profile, embeddings and learning records are deleted within 30 days (proposed) and a confirmation is sent. |

### 2.6 Non-functional requirements

Thresholds marked "proposed" are starting points to calibrate in the pilot.

| ID | Category | Requirement | Priority | Source traceability | Acceptance criteria (Given-When-Then) |
| --- | --- | --- | --- | --- | --- |
| NFR-001 | Performance | Fit report returned fast enough for a decision in under 1 min. | Must | PID objective 1; ToBe1 AI\_Score | Given a JD of up to 1,500 words and a confirmed profile, when submitted, then the report arrives within 30 s at p95 (proposed). |
| NFR-002 | Performance | A tailored resume cycle, including up to 3 internal improvement rounds, completes quickly; the user's total effort stays under 10 min. | Must | PID objective 2; ToBe2 AI\_Analyze to AI\_SendResume | Given an accepted job, when the user requests a resume, then the draft returns within 90 s at p95 (proposed), and in the pilot median user time is under 10 min with at most 1 revise loop. |
| NFR-003 | Performance | Form read and fill respond within a page-load time; draft answers may take longer. | Should | PID objective 4; ToBe3a AI\_Classify, AI\_DraftAns | Given a standard application page, when the user clicks Read form, then fields are filled within 5 s at p95 and extra-question drafts within 20 s (proposed). |
| NFR-004 | Groundedness | No exported resume statement without a profile source. | Must | PID constraint "never invent"; BRD-021 | Given 100 generated resumes in a test set, when the grounding check runs, then 0 exported statements lack a source. |
| NFR-005 | Accuracy | ATS parse accuracy of generated resumes. | Must | PID objective 3 | Given the pilot test set parsed with common ATS tools, when fields are compared with the master profile, then at least 95% are parsed correctly. |
| NFR-006 | Accuracy | Auto-fill coverage and correctness. | Must | PID objective 4 | Given a test set of portal forms, when auto-filled, then at least 80% of repeated fields are filled and no more than 2% of filled fields are wrong (error limit proposed). |
| NFR-007 | Security | Encrypt data in transit and at rest; isolate each user's rows; keep secrets out of code. | Must | PID constraint "encryption" | Given a security review, when data stores and links are inspected, then TLS 1.2 or higher is enforced, stored data is encrypted and cross-user queries return nothing. |
| NFR-008 | Privacy and compliance | Collect minimum data, record consent, support deletion; legal review to confirm alignment with India's Digital Personal Data Protection Act, 2023. | Must | PID constraints on personal data; BRD-063, BRD-064 | Given a data inventory, when reviewed, then every stored field has a stated purpose and a consent record, and legal sign-off is recorded before pilot. |
| NFR-009 | Transparency | Label every AI output as a suggestion with its sources; show what has been learned. | Must | PID trust principle; BRD-058 | Given any AI output, when displayed, then an "AI suggestion" label and source links are visible. |
| NFR-010 | Isolation | Per-user isolation of profile, embeddings and learning data. | Must | PID decision "Learning: private to each user"; BRD-057 | Given two test users, when queries run with one user's token, then the other user's data is never returned. |
| NFR-011 | Availability | Best-effort availability for the demo and early users; the extension keeps the current form usable if the API is down. | Should | ToBe3a interfaces; PID risk "free-tier limits" | Given an API outage, when the user is on a portal, then already-filled fields stay and a retry prompt is shown. |
| NFR-012 | Cost and portability | Open-source or free-tier tools only; model access behind one swappable interface; cache repeated calls. | Must | PID constraints and risk "free-tier limits"; Note\_Platform on all To-Be diagrams | Given a model change in configuration, when requests run, then no module code changes are needed and cost remains at zero licence fees. |
| NFR-013 | Auditability | Log model ID, inputs' versions, suggestion, user edit and time for each AI output. | Should | PID risk "AI invents or exaggerates" | Given a disputed resume line, when the log is queried, then the source profile item, model ID and edit history are shown. |
| NFR-014 | Extension safety | Manifest V3, host permissions requested per portal, no remote code, no password or OTP capture. | Must | PID dependency "extension store rules"; BRD-038 | Given the extension package, when audited, then permissions are minimal and payload tests show no credential fields. |
| NFR-015 | Usability | New user completes setup in 15 min or less; core screens meet WCAG 2.1 AA. | Should | PID target users incl. fresh graduates | Given a first-time tester, when they upload documents and confirm a profile, then setup finishes in 15 min or less. |
| NFR-016 | Localisation | English first; Indian formats (+91 phone, PIN code, INR, LPA, notice period in days, DD/MM/YYYY). | Should | PID market: India only | Given an Indian application form, when filled, then phone, date and pay formats match the field's expected format. |
| NFR-017 | Observability | Track latency, error rate per interface and timer lag; alert on breach. | Should | All To-Be message flows | Given a breach of NFR-001 to NFR-003, when detected, then an alert is raised within 5 min. |
| NFR-018 | Timer reliability | Timers fire within 15 min of due time and are caught up after downtime. | Must | AI\_Timer, AI\_Timer2; EH-12 | Given a restart across a due time, when the service resumes, then the missed timer fires once and no duplicate reminder is sent. |

### 2.7 Excluded from this release (Won't)

| ID | Excluded item | Reason | Source |
| --- | --- | --- | --- |
| WNT-01 | Searching for or recommending jobs | Job boards already serve it | PID scope; ToBe0 start event |
| WNT-02 | Applying on the candidate's behalf without review | Trust principle | PID scope; BRD-035 |
| WNT-03 | Learning across users | Privacy | PID scope and decisions |
| WNT-04 | Recruiter-side tools | Different user group | PID scope |
| WNT-05 | Markets outside India at launch | Portal coverage grows site by site | PID scope and decisions |
| WNT-06 | Guaranteeing interviews, offers or shortlisting | The ATS score is an estimate | PID scope; ToBe2 Note\_Estimate |
| WNT-07 | Automated login, account creation or OTP entry | Portal security; credentials never handled | ToBe3a JS\_Login, Note\_Login; BRD-038 |
| WNT-08 | Recording or submitting video answers | Only scripts are drafted, for the user to edit | PID approach row 7; ToBe3a AI\_DraftAns |
| WNT-09 | Sending follow-up emails to employers without user review | The user reviews and sends | ToBe3b JS\_Followup |
| WNT-10 | Paid licences in the first release | Free or open-source tools only | PID constraints |

### 2.8 BPMN element to requirement trace

Every task, message event, timer and decision outcome in the five To-Be diagrams maps to at least one requirement. Start, end and merge gateways are structural and carry no requirement of their own.

| To-Be diagram | BPMN elements and the requirements that implement them |
| --- | --- |
| ToBe1 profile setup | JS\_Upload, JS\_SendDocs, AI\_Docs: BRD-001 · AI\_Extract: BRD-002 · AI\_Build, AI\_SendDraft, JS\_CatchDraft: BRD-003, BRD-007 · JS\_Review, JS\_SendConfirm, AI\_Confirmed: BRD-004 · AI\_Save: BRD-005, BRD-006 |
| ToBe1 job fit | JS\_Paste, JS\_SendJD, AI\_JD: BRD-008 · AI\_ExtractJD: BRD-009 · AI\_Compare: BRD-010 · AI\_Check, AI\_App: BRD-011 · AI\_Score, AI\_Fit: BRD-012 · AI\_SendStrong, AI\_SendPartial, AI\_SendPoor, JS\_CatchFit: BRD-013 · JS\_Apply, JS\_EndAccepted: BRD-014, BRD-015 · AI\_LearnJD: BRD-016 · JS\_SendSkip, AI\_Skip, AI\_LearnSkip: BRD-017 |
| ToBe2 resume engine | JS\_SendReq, AI\_Req: BRD-018 · AI\_Analyze, AI\_Layout: BRD-019 · AI\_Map: BRD-020 · AI\_Draft: BRD-021 · AI\_Rule: BRD-022 · AI\_Target, AI\_Tries, AI\_Improve: BRD-023 · AI\_SendResume, JS\_CatchResume, JS\_Review: BRD-024 · JS\_Choice, JS\_SendApprove: BRD-025 · AI\_Approved, AI\_Learn: BRD-026 · AI\_SaveFinal: BRD-027 · JS\_EndSkipped: BRD-029 · (cover letter, not drawn): BRD-028 |
| ToBe3a fill and submit | JS\_Open, JS\_Open\_Gw, JS\_EndClosed: BRD-039 · JS\_Login: BRD-038 · JS\_SendAsk, AI\_Form: BRD-030, BRD-031 · AI\_Classify: BRD-032, BRD-033, BRD-042 · AI\_DraftAns: BRD-034 · AI\_SendForm, JS\_CatchForm, JS\_SendSubmit: BRD-035 · AI\_Detect, AI\_SendCheck, JS\_CatchCheck: BRD-036 · JS\_Confirm, JS\_SendConfirm, AI\_Confirmed: BRD-037 · portal fallback: BRD-040, BRD-041 |
| ToBe3b track and follow up | AI\_Start, AI\_Log: BRD-043 (manual entry: BRD-044) · AI\_LearnAns: BRD-045 · AI\_Wait: BRD-046 · AI\_Timer, AI\_SendRem, JS\_Reminder, JS\_Followup: BRD-047 · AI\_Wait2, AI\_Timer2, AI\_UpdateNR, AI\_LearnNR: BRD-048 · AI\_CatchReply, AI\_CatchReply2: BRD-049, BRD-050 · JS\_StartWithdraw, JS\_SendWithdraw, AI\_CatchWd, AI\_CatchWd2, AI\_UpdateWd, AI\_UpdateWd2: BRD-051 · AI\_JoinReply, AI\_UpdateReply, AI\_LearnOut: BRD-052 · AI\_Invite, AI\_Suggest: BRD-053 · AI\_Notify, JS\_Outcome: BRD-054 · state model and tracker view: BRD-055, BRD-056 |
| Cross-cutting | Learning Store reads and writes: BRD-057 to BRD-062 · consent, export and deletion: BRD-063, BRD-064 · quality attributes: NFR-001 to NFR-018 |

## 3. System & Interface Design

This section turns the To-Be message flows, service tasks, timers and data-store links into a build specification: one architecture, a data model, an interface catalogue, event and error rules, validation rules and sample payloads.

### 3.1 Logical architecture

&#91;embedded content: logical architecture · 2 clients, orchestrator, 8 services, 1 store\]

The web app and the browser extension are the only clients. Every To-Be service task runs behind the orchestrator, and all modules share one per-user store, which is what lets the learning loop cross modules. The posting fetcher and email connector are the two outbound integrations; the fetcher is not drawn in the BPMN (G-11). Technology choices stay open per the PID next steps; candidates are PDF and DOCX parsers such as PyMuPDF and python-docx, PostgreSQL with pgvector, and a local or free-tier LLM behind one interface (NFR-012). These are examples, not decisions.

### 3.2 Data entity mapping: As-Is to To-Be

Sixteen entities live in the Candidate Profile and Learning Store. The first table defines them; the second lists the As-Is data that must move in to support the To-Be flow. In the first table, Written by and Read by include accesses implied by the task descriptions as well as the store links drawn in the diagrams (ToBe1 DataAssociation\_01 to \_05, ToBe2 \_01 and \_02, ToBe3a \_01, ToBe3b \_01 to \_04). The drawn links are the minimum; the rest are design assumptions to confirm.

| Entity | Key fields | Written by (BPMN) | Read by (BPMN) | Rules |
| --- | --- | --- | --- | --- |
| SourceDocument | doc\_id, user\_id, file name, type, size, hash, uploaded\_at, parse\_status | JS\_SendDocs, AI\_Docs | AI\_Extract | VAL-01 |
| CandidateProfile | user\_id, profile\_version, name, email, phone, location, links, summary, notice period, preferred roles | AI\_Save after AI\_Confirmed | AI\_Compare, AI\_Map, AI\_Classify | VAL-04, VAL-05 |
| ProfileItem (education, experience, project, skill, achievement) | item\_id, type, title, organisation, start, end, bullets, skill tags, evidence links, source\_doc\_id, confidence, confirmed | AI\_Build, AI\_Save | AI\_Map, AI\_Draft, AI\_Classify, AI\_Suggest | VAL-05, VAL-06 |
| JobDescription | job\_id, url, canonical\_url, raw\_text, company, title, location, work mode, source, posted\_date, status (open, closed, unknown), requirements (text, must or nice, skill tags), minimum experience, eligibility rules | AI\_ExtractJD | AI\_Compare, AI\_Map, AI\_DraftAns, AI\_Suggest | VAL-03 |
| FitReport | report\_id, job\_id, profile\_version, skill\_score, eligibility\_result, band, matched, gaps, reasons, user\_decision, decided\_at | AI\_Score, AI\_LearnJD | JS\_CatchFit, learning | VAL-07, VAL-08 |
| ResumeVersion | resume\_id, job\_id, profile\_version, layout\_id, content blocks with source item IDs, ats\_score, score\_breakdown, shortlist\_estimate, iterations, status, file\_name, pdf and docx refs | AI\_Draft, AI\_Rule, AI\_SaveFinal | AI\_Log, ToBe3a | VAL-09, VAL-10 |
| EditRecord | edit\_id, resume\_id, section, suggested\_text, final\_text, diff, job\_type, timestamp | AI\_Learn | AI\_Map, AI\_Draft | none |
| FormFieldMapping | mapping\_id, portal\_domain, field\_label, field\_type, options, profile\_path, confidence, user\_corrected | AI\_Classify, corrections | AI\_Classify | VAL-12 |
| ApprovedAnswer | answer\_id, question\_text, question\_embedding, answer\_text, job\_id, source\_item\_ids, edit\_distance, approved\_at, reuse\_count | AI\_LearnAns | AI\_DraftAns | none |
| ApplicationRecord | application\_id, job\_id, resume\_id, source, portal\_url, applied\_at, status, status\_history, withdrawn\_at | AI\_Log, AI\_UpdateWd, AI\_UpdateNR, AI\_UpdateReply | Tracker view, AI\_Wait, AI\_Wait2 | VAL-11, BRD-055 |
| FollowUp | followup\_id, application\_id, due\_at, draft\_subject, draft\_body, state (pending, sent by user, dismissed), sent\_at | AI\_SendRem | JS\_Followup | none |
| OutcomeEvent | event\_id, application\_id, type (rejected, interview, test, no\_response, withdrawn, offer, other), received\_at, detected\_by (email, manual, timer), message\_ref | AI\_UpdateReply, AI\_UpdateNR, AI\_UpdateWd | AI\_LearnOut, AI\_Notify | none |
| LearningSignal | signal\_id, user\_id, type (fit\_result, skip, edit, answer, outcome, no\_response, mapping\_correction), ref IDs, payload, weight, created\_at | AI\_LearnJD, AI\_LearnSkip, AI\_Learn, AI\_LearnAns, AI\_LearnNR, AI\_LearnOut | AI\_Map, AI\_Draft, AI\_Classify | BRD-061 |
| UserPreference | tone, length, target roles, ATS target, fit-band thresholds, follow-up days (21 and 14), notification channel, locale | Onboarding, settings | All modules | VAL-08 |
| ConsentRecord | consent\_type (processing, learning, email), granted\_at, revoked\_at, scope | Onboarding, settings | All connectors | BRD-063 |
| AuditLog | log\_id, entity, action, model\_id, input versions, user\_id, timestamp | All services | Support, review | NFR-013 |

**As-Is data that must carry into the To-Be store**

| As-Is artefact | Fields to carry | Target entity |
| --- | --- | --- |
| Master resume (Word, Docs, Canva, LaTeX, resume builder) | Name, contact, education, experience bullets, projects, skills, links | CandidateProfile, ProfileItem |
| Unlisted projects, certificates and achievements kept elsewhere (PID problem 3) | Title, description, dates, skills used, evidence link | ProfileItem, SourceDocument |
| Job-specific resume files named by hand | File, role and company from the file name, version date | ResumeVersion (history, status approved) |
| Saved JDs and links (Process1 Task\_Save) | URL, text, company, title, date saved | JobDescription |
| Tracker in Excel or Notion (Process3 Task\_Log) | Company, role, link, applied date, source, status, notes, follow-up date | ApplicationRecord, FollowUp |
| Rejection and interview emails (opt-in) | Date, sender domain, outcome | OutcomeEvent |
| Details retyped on every portal | Contact, notice period, expected pay, work authorisation, links | CandidateProfile, FormFieldMapping |
| Past answers to project-overview and similar questions | Question, answer, job | ApprovedAnswer |
| Skip decisions and reasons | Not recorded today | LearningSignal (starts empty; cold-start defaults apply) |

### 3.3 Interface catalogue

Every message flow, data-store link, outbound call and service task that crosses a component boundary in the To-Be diagrams has one row. Paths are proposals under the base path /v1. "Push" means server-sent events, websocket or notification, to be chosen in design.

| ID | BPMN element(s) | From to | Mechanism | Key payload | Trigger, response and failure rule |
| --- | --- | --- | --- | --- | --- |
| INT-01 | JS\_SendDocs to AI\_Docs (Message\_Flow\_38) | Web app to Orchestrator | POST /documents, multipart | files (1-10), links, consent IDs | Returns 202 and document IDs within 5 s. EH-01 |
| INT-02 | AI\_SendDraft to JS\_CatchDraft (Message\_Flow\_39) | Orchestrator to Web app | Push, or GET /profile/draft | draft\_id, items (item\_id, type, fields, source\_doc\_id, position, confidence, needs\_review), conflicts | Sent when the draft is ready. EH-02, EH-04 |
| INT-03 | JS\_SendConfirm to AI\_Confirmed (Message\_Flow\_40) | Web app to Orchestrator | POST /profile/confirm | draft\_id, edited\_items, deleted\_item\_ids, confirmed\_at | Returns profile\_version; idempotent on draft\_id |
| INT-04 | AI\_Save (DataAssociation\_01, ToBe1) | Orchestrator to Store | Database transaction | CandidateProfile, ProfileItems, version | Commits before "Master profile saved". EH-11 |
| INT-05 | JS\_SendJD to AI\_JD (Message\_Flow\_41) | Web app or extension to Orchestrator | POST /jobs | input\_type (text or url), text or url, source | Returns 202 and job\_id; report within 30 s p95. VAL-03 |
| INT-06 | AI\_Check, AI\_ExtractJD when input is a link (not drawn; G-11) | Posting fetcher to Job posting page | HTTPS GET, no login, polite rate | url, timeout | Returns page text and open or closed signal. EH-03 |
| INT-07 | AI\_Compare, AI\_Check (DataAssociation\_02, \_03) | Orchestrator to Store | Query and vector search | user\_id, profile\_version, requirement embeddings, canonical\_url, company, title, location | Returns top matches with similarity, and duplicate hits |
| INT-08 | AI\_SendStrong, AI\_SendPartial, AI\_SendPoor to JS\_CatchFit (Message\_Flow\_42, \_43, \_44) | Orchestrator to Web app | Push, or GET /jobs/{job\_id}/fit | band, skill\_score, eligibility\_result, matched, gaps, reasons, already\_applied, closed | One report per job; all three bands arrive at the same catch event |
| INT-09 | JS\_SendSkip to AI\_Skip (Message\_Flow\_45) | Web app to Orchestrator | POST /jobs/{job\_id}/skip | job\_id, reason\_code, free\_text | Returns 204 and triggers INT-10 |
| INT-10 | AI\_LearnJD, AI\_LearnSkip (DataAssociation\_04, \_05) | Learning service to Store | Database write | LearningSignal (fit\_result or skip), FitReport.user\_decision | Asynchronous with retry. EH-11 |
| INT-11 | JS\_SendReq to AI\_Req (ToBe2 Message\_Flow\_27) | Web app to Orchestrator | POST /jobs/{job\_id}/resume-requests | profile\_version, fit\_report\_id, feedback, ats\_target, cycle\_no | Returns 202 and request\_id; draft within 90 s p95 |
| INT-12 | AI\_ExtractJD, AI\_Analyze, AI\_Map, AI\_Draft, AI\_Improve, AI\_DraftAns, AI\_Suggest | Orchestrator to LLM service | One model interface, JSON-schema output | template ID, context (profile items with IDs, JD requirements), output schema, token limit | Returns structured JSON that cites source\_item\_ids. EH-04, EH-05 |
| INT-13 | AI\_Extract, AI\_Analyze | Orchestrator to Document parser | Internal call | file ref, file type | Returns text blocks with positions and layout features (columns, tables, fonts, pages). EH-01, EH-02 |
| INT-14 | AI\_Score, AI\_Layout, AI\_Rule | Orchestrator to Rules engine | Internal call | JD requirements, resume blocks, layout features, thresholds | Returns 0-100 scores, breakdown, missing keywords, layout issues |
| INT-15 | AI\_SendResume to JS\_CatchResume (ToBe2 Message\_Flow\_28) | Orchestrator to Web app | Push, or GET /resume-requests/{id} | resume\_id, content blocks with source IDs, diff, ats\_score, breakdown, shortlist\_estimate, below\_target, suggestions | Sent on completion, or after the third improvement round |
| INT-16 | JS\_SendApprove to AI\_Approved (ToBe2 Message\_Flow\_29) | Web app to Orchestrator | POST /resumes/{resume\_id}/approve | resume\_id, final\_blocks, export formats | Idempotent; triggers INT-17 |
| INT-17 | AI\_Learn, AI\_SaveFinal (DataAssociation\_02, ToBe2) | Learning service to Store; Orchestrator to file storage | Database write; file write | EditRecords, ResumeVersion (approved), file refs | Commits both or neither. VAL-10 |
| INT-18 | JS\_SendAsk to AI\_Form (ToBe3a Message\_Flow\_19) | Extension to Orchestrator | POST /applications/forms | portal\_domain, page URL without query string, fields (field\_id, label, type, options, required) | Responds within 10 s; carries no typed values and no password fields. EH-07 |
| INT-19 | AI\_SendForm to JS\_CatchForm (Message\_Flow\_20) | Orchestrator to Extension | Response to INT-18 | fills (field\_id, value, profile\_path, confidence), unmapped, answers (draft, source\_item\_ids, reused\_from) | One response per form read |
| INT-20 | JS\_SendSubmit to Company portal (Message\_Flow\_21); AI\_Detect | User's browser to Portal; extension observes | Browser form post; DOM event | submit\_clicked, portal\_domain, timestamp (no field values) | The extension never submits; it only reports the click |
| INT-21 | AI\_SendCheck to JS\_CatchCheck (Message\_Flow\_22) | Orchestrator to Extension and Web app | Push | application\_draft\_id, prompt, options (yes, no, later) | No reply in 24 h raises a reminder. EH-08 |
| INT-22 | JS\_SendConfirm to AI\_Confirmed (Message\_Flow\_23) | Extension or Web app to Orchestrator | POST /applications | application\_draft\_id, job\_id, resume\_id, source, portal\_url, applied\_at, confirmed\_answers | Returns 201 and application\_id; idempotent. EH-10 |
| INT-23 | JS\_SendWithdraw to AI\_CatchWd, AI\_CatchWd2 (ToBe3b Message\_Flow\_35, \_36) | Web app to Orchestrator | POST /applications/{id}/withdraw | application\_id, reason | Routed by the application's current wait state (G-07) |
| INT-24 | AI\_SendRem to JS\_Reminder (Message\_Flow\_37) | Scheduler and notifier to Web app, email, push | Notification | application\_id, days\_waiting, draft\_follow\_up (subject, body), actions (open, dismiss, snooze) | Sent when the timer fires |
| INT-25 | Participant\_Email to AI\_CatchReply, AI\_CatchReply2 (Message\_Flow\_38, \_39) | Employer mailbox to Email connector | Read-only mailbox API with user OAuth, for example the Gmail API | message\_id, from\_domain, subject, received\_at, snippet, classification, matched application\_id, confidence | Opt-in only; full bodies are not stored. EH-09 |
| INT-26 | AI\_Notify to JS\_Outcome (Message\_Flow\_40) | Notifier to Web app and email | Notification | application\_id, outcome, prep\_suggestions, link | Within 5 min of the outcome |
| INT-27 | AI\_Log, AI\_LearnAns, AI\_UpdateWd, AI\_UpdateWd2, AI\_UpdateNR, AI\_UpdateReply, AI\_LearnNR, AI\_LearnOut (StoreA, StoreB) | Orchestrator and Learning service to Store | Transaction with outbox | ApplicationRecord, status\_history, ApprovedAnswer, OutcomeEvent, LearningSignal | Exactly-once effect through idempotency keys. EH-10, EH-11 |
| INT-28 | AI\_Timer (P21D), AI\_Timer2 (P14D) | Scheduler to Orchestrator | Durable timer with stored due\_at | application\_id, timer\_type, due\_at | Fires within 15 min; cancelled on reply or withdrawal. EH-12, NFR-018 |

### 3.4 Message and timer event handling

The To-Be diagrams contain message events and two timers but no error events. Correlation keys below keep one user's events from reaching another's, and tie the many catch events to the right application. Error handling is derived in 3.5.

| Event | BPMN element | Trigger | Correlation key | Handling rule |
| --- | --- | --- | --- | --- |
| Documents received | AI\_Docs | INT-01 | user\_id, batch\_id | Create SourceDocuments, start extraction, acknowledge within 5 s |
| Profile confirmed | AI\_Confirmed (ToBe1) | INT-03 | draft\_id | Save once; repeat calls return the same profile\_version |
| Job description received | AI\_JD | INT-05 | job\_id | Start AI\_ExtractJD; one fit report per job and profile\_version |
| Skip decision received | AI\_Skip | INT-09 | job\_id | Record skip; also accepted after a fit report of any band |
| Resume request received | AI\_Req | INT-11 | job\_id, cycle\_no | A new cycle never overwrites an earlier one; feedback is carried forward |
| Resume approved | AI\_Approved (ToBe2) | INT-16 | resume\_id | Run AI\_Learn then AI\_SaveFinal; repeat approvals are ignored |
| Application form detected | AI\_Form | INT-18 | page session ID, job\_id | One response per read; a second read replaces the first |
| Submission confirmed | AI\_Confirmed (ToBe3a), AI\_Start (ToBe3b) | INT-22 | application\_draft\_id | Create one ApplicationRecord; repeats return the same application\_id |
| Withdrawal | AI\_CatchWd, AI\_CatchWd2 | INT-23 | application\_id | Valid in first and second wait; cancels the active timer (G-07) |
| Reply detected | AI\_CatchReply, AI\_CatchReply2 | INT-25 or manual update | application\_id | Cancels the active timer; the user confirms a proposed status |
| Client-side catch events | JS\_CatchDraft, JS\_CatchFit, JS\_CatchResume, JS\_CatchForm, JS\_CatchCheck, JS\_Reminder, JS\_Outcome | INT-02, 08, 15, 19, 21, 24, 26 | request, job or application ID | Deliver live if the client is open; otherwise hold in the user's inbox for the next session |
| Follow-up timer | AI\_Timer, P21D | Application logged | application\_id | Default 21 days, configurable (G-06). Fires only if still waiting. Sends the reminder, then starts the second wait |
| Second timer | AI\_Timer2, P14D | Reminder sent | application\_id | Default 14 days. Fires only if still waiting. Sets No response and records learning |
| Submission check timer (derived) | Not drawn (G-03) | Submit click detected | application\_draft\_id | After 24 h with no answer, raise a reminder and keep the draft |
| Retired As-Is timers | Timer\_NoEmail (PT5M), Timer\_Week1 (P7D), Timer\_Week2 (P7D) | None | None | No To-Be equivalent: login and OTP stay manual, and the 7 + 7 day waits become 21 + 14 days |

### 3.5 Error-handling rules

| ID | Condition | Handling | What the user sees |
| --- | --- | --- | --- |
| EH-01 | Upload is unsupported, oversize, corrupt or password-protected | Reject that item with a reason; continue with the others | Per-file status and reason, with retry |
| EH-02 | Extraction fails or confidence is low (for example a scanned PDF) | Mark entities "needs review"; ask for a text-based file if no text is found | Flagged fields on the profile review screen |
| EH-03 | Job link blocked, behind a login or timed out | At most 2 tries, then ask for pasted text | Paste prompt with the link kept |
| EH-04 | Model call times out or fails | One retry with backoff, then fallback model if configured, else queue the task | "Taking longer than usual" with a retry button |
| EH-05 | Draft contains an ungrounded statement | Remove or mark it unsupported; regenerate that section once | List of removed lines |
| EH-06 | Score below target after 3 improvement rounds | Return the best version with a warning and gap list | Warning banner on the resume screen |
| EH-07 | Form unreadable or fields unmapped | Return no fills for those fields; offer the copy panel and manual mapping | Highlighted empty fields |
| EH-08 | Submit not detected, or user answers No | Keep the draft application; remind after 24 h | Reminder to finish or discard |
| EH-09 | Mailbox access fails or consent is revoked | Stop reading, keep all data, fall back to manual status updates | Reconnect banner |
| EH-10 | Duplicate or out-of-order message | Ignore duplicates through idempotency keys; reject illegal status transitions and log them | None |
| EH-11 | Store write fails | Retry up to 3 times with backoff; keep the user's input on the client; alert on persistent failure | Error with retry; nothing lost |
| EH-12 | Timer missed during downtime | Fire once on recovery if the application is still waiting; mark as catch-up | A late but single reminder |

### 3.6 Data validation rules

Values marked "proposed" are defaults to calibrate in the pilot.

| ID | Applies to | Rule | On failure |
| --- | --- | --- | --- |
| VAL-01 | Uploaded files | Resumes: PDF or DOCX. Supporting files: PDF, PNG or JPG. Maximum 10 MB each and 10 items per batch; not password-protected; malware-scanned | Reject the item with a reason (EH-01) |
| VAL-02 | Uploaded links | Valid HTTPS URL; private and local addresses refused | Reject the link |
| VAL-03 | JD input | Text of 200 to 20,000 characters, or a URL with tracking parameters removed to form canonical\_url | Ask for more text or a paste (EH-03) |
| VAL-04 | Profile identity | Name required; email in valid format; phone in +91 ten-digit or E.164 format | Block confirmation until fixed |
| VAL-05 | Profile items | Each has a type and title and a source document or "added by user" | Mark needs review |
| VAL-06 | Dates | End not before start; no future end date unless "present"; overlapping full-time roles flagged | Warn, and ask the user to resolve |
| VAL-07 | Fit result | skill\_score an integer 0-100; band derived only from thresholds and the eligibility result; eligibility failure forces Poor | Recompute; never store an inconsistent band |
| VAL-08 | Preferences | Fit bands default Strong 75 or more, Partial 50 to 74, Poor below 50 (proposed); ATS target default 80, range 50 to 95 (proposed); follow-up waits 7 to 60 days, default 21 and 14 | Clamp to range and tell the user |
| VAL-09 | ATS score | Integer 0-100 whose breakdown adds up to the total; always labelled an estimate | Withhold the score if no breakdown |
| VAL-10 | Resume export | Single column, standard headings, fonts embedded; file name Company\_Role\_Name\_YYYYMMDD, sanitised, at most 100 characters | Return to layout fix (AI\_Layout) |
| VAL-11 | Application record | job\_id and resume\_id present; applied\_at not in the future; one active record per job per user; source from a fixed list | Prompt to merge duplicates |
| VAL-12 | Field fills | profile\_path exists in the schema; confidence 0 to 1; fill only at or above 0.8 (proposed); password, OTP, captcha and file-upload inputs excluded | Leave empty and flag (EH-07) |

### 3.7 Sample payloads

Values are illustrative. Fit report (INT-08):

```json
{
  "job_id": "job_8f21",
  "profile_version": 3,
  "band": "partial",
  "skill_score": 68,
  "eligibility_result": { "experience": "met", "location": "met" },
  "matched": [ { "requirement": "SQL", "profile_item_id": "pi_12", "similarity": 0.91 } ],
  "gaps": [ { "requirement": "Airflow", "type": "must", "closest_item_id": "pi_31", "suggestion": "Add scheduling details to the Kafka project if accurate" } ],
  "reasons": [],
  "already_applied": false,
  "closed": false
}
```

Resume response (INT-15):

```json
{
  "resume_id": "rv_204",
  "job_id": "job_8f21",
  "cycle_no": 1,
  "blocks": [ { "section": "projects", "text": "...", "source_item_ids": ["pi_31"] } ],
  "diff": { "added": 2, "changed": 5, "removed": 1 },
  "ats_score": 82,
  "score_breakdown": { "keyword_coverage": 34, "skill_coverage": 26, "format": 22 },
  "shortlist_estimate": { "label": "estimate", "value": "medium" },
  "below_target": false,
  "iterations": 2
}
```

Form fill response (INT-19):

```json
{
  "form_id": "fm_77",
  "portal_domain": "careers.example.com",
  "fills": [ { "field_id": "f3", "value": "+91XXXXXXXXXX", "profile_path": "profile.phone", "confidence": 0.97 } ],
  "unmapped": ["f9"],
  "answers": [ { "field_id": "f12", "draft": "...", "source_item_ids": ["pi_31"], "reused_from": "ans_5" } ]
}
```

Follow-up reminder (INT-24):

```json
{
  "application_id": "app_311",
  "days_waiting": 21,
  "draft_follow_up": { "subject": "Following up on my application for Data Analyst", "body": "..." },
  "actions": ["open", "dismiss", "snooze"]
}
```

## 4. User Experience & Role Matrix

The candidate keeps every decision; the AI Platform lane does the reading, drafting, filling, logging and waiting. This section assigns ownership of each swimlane, defines the screen behind each user task, and sets out what changes for each role and integration.

### 4.1 Swimlane ownership

| Lane | Diagrams | Type | Business owner | Technical owner | Interfaces |
| --- | --- | --- | --- | --- | --- |
| Job Seeker | ToBe1, ToBe2, ToBe3a, ToBe3b | Human actor: fresh graduates, early-career and experienced candidates in India | The candidate (end user); the business analyst owns the experience requirements | Web app and extension developers | Web app, browser extension, notifications |
| AI Platform | ToBe1, ToBe2, ToBe3a, ToBe3b | Internal system | Business analyst (requirements and acceptance) | ML engineer: extraction, matching, scoring, drafting, learning. Developer: orchestrator, store, scheduler, extension | INT-01 to INT-28 |
| Company Portal / ATS | ToBe3a | External system | The employer (not owned by the team) | None | INT-18, INT-20 (observed through the extension) |
| Employer / Recruiter Email | ToBe3b | External party | The employer | None | INT-25 (read-only, opt-in) |
| Job posting page (not drawn, G-11) | ToBe1 | External system | The employer | None | INT-06 |

Team responsibilities by module (R does the work, A signs off requirements and acceptance, C is consulted):

| Module | Business analyst | ML engineer | Developer | Designer |
| --- | --- | --- | --- | --- |
| Master profile (ToBe1) | A | R | R | C |
| JD fit check (ToBe1) | A | R | R | C |
| Resume engine (ToBe2) | A | R | R | R |
| Browser extension (ToBe3a) | A | C | R | R |
| Tracker and follow-up (ToBe3b) | A | C | R | R |

### 4.2 User task and interface matrix

Each row ties a Job Seeker task or send task to the screen it needs (screens are defined in 4.3).

| BPMN task | Screen | What the user provides | What the platform shows | Guard or validation | Hand-off |
| --- | --- | --- | --- | --- | --- |
| JS\_Upload, JS\_SendDocs (ToBe1) | S-01 | Resumes, certificates, project documents, links | Per-file status and reason | VAL-01, VAL-02 | INT-01 |
| JS\_Review, JS\_SendConfirm (ToBe1) | S-02 | Corrections, conflict choices, confirmation | Items beside source excerpts with confidence | VAL-04 to VAL-06; nothing saved before confirmation | INT-03 |
| JS\_Paste, JS\_SendJD | S-03 | JD text or link | Progress against the 1-minute goal | VAL-03 | INT-05 |
| JS\_Apply decision, JS\_SendSkip | S-04 | Apply or skip; optional skip reason | Band, matched items, gaps, reasons, duplicate notice | Apply always allowed (BRD-014) | Apply starts ToBe2; skip sends INT-09 |
| JS\_SendReq | S-05 | Feedback, ATS target | Progress and loop count | VAL-08 | INT-11 |
| JS\_Review, JS\_Choice, JS\_SendApprove (ToBe2) | S-05 | Inline edits; Revise, Approve or Skip | Change view with reasons, source links, score breakdown, below-target warning | VAL-09, VAL-10; ungrounded lines never shown as final | INT-16 |
| JS\_Open, JS\_Open\_Gw (ToBe3a) | Portal page, S-06 | Open the page; mark closed if so | Extension panel offers Read form | BRD-039 | None, or closed event |
| JS\_Login | Portal (manual) | Credentials typed on the portal | Nothing captured | BRD-038 | None |
| JS\_SendAsk | S-06 | Click Read form | Field list and status | VAL-12 | INT-18 |
| JS\_SendSubmit (review, edit, submit) | S-06 and portal | Edits, accepted or edited answers, the portal's own submit click | Confidence flags, unmapped fields, answer drafts with sources | No auto-submit (BRD-035) | INT-20 |
| JS\_Confirm, JS\_SendConfirm (ToBe3a) | S-06 | Yes, No or Later | "Did you submit?" prompt | EH-08 | INT-22 |
| JS\_Followup (ToBe3b) | S-08 | Edits the draft and sends from their own email | Draft with role, company and dates | WNT-09 | None; the user sends |
| JS\_StartWithdraw, JS\_SendWithdraw | S-07 | Withdraw | Status change, timers stopped | Allowed in either wait | INT-23 |
| Manual add and status update (BRD-044, BRD-049) | S-07 | Company, role, date, source; status | Record in the list | VAL-11 | INT-22 |

### 4.3 Screen inventory

| Screen | Used for | Key elements |
| --- | --- | --- |
| S-01 Setup and upload | First-time setup | Drop zone, per-file status, consent choices, preference questions (BRD-060) |
| S-02 Profile review | Confirm the master profile | Items with source excerpts, confidence badges, conflict flags, Confirm button |
| S-03 Job intake | Start a fit check | Paste box or link field, progress |
| S-04 Fit report | Decide apply or skip | Band, matched and gap lists with JD sentence and profile evidence, Apply and Skip |
| S-05 Resume workspace | Tailor and approve | Editable resume, change view, source links, ATS score and breakdown with "estimate" label, Revise, Approve, Skip |
| S-06 Extension panel | Fill and submit on a portal | Read form, field list with confidence, answer drafts, submit prompt |
| S-07 Tracker | One view of all applications | List or board, filters, Add application, status change, Withdraw |
| S-08 Follow-up composer | Chase a silent application | Draft email, application summary, Snooze and Dismiss |
| S-09 Learning centre | Control learning | Learned preferences, edits, answers and mappings; correct and Reset (BRD-058) |
| S-10 Privacy and consent | Data rights | Consent toggles, email access, export and delete (BRD-063, BRD-064) |

Design rules that apply to every screen:

- Every AI output is labelled as a suggestion and carries its sources (NFR-009).
- Evidence sits beside each claim: the JD sentence and the profile item.
- The user can always override; a Poor fit never blocks Apply.
- Events that arrive while the user is away wait in an inbox for the next session.
- The extension panel stays small and never covers the portal's own buttons.

### 4.4 Process change impact

The candidate moves from author to reviewer, and four external tools or habits are replaced by platform components. The tables separate role change from integration change, then set the effort targets against the As-Is baseline.

**Role changes**

| Role or lane | As-Is | To-Be | Change |
| --- | --- | --- | --- |
| Job Seeker: choosing jobs | Reads each JD (about 5 min), judges skills and eligibility | Reads a fit report and decides | Reduced effort; decision stays with the user |
| Job Seeker: resume | Edits by hand, exports, checks layout, optionally uses an external ATS checker, loops 2-4 times | Reviews and edits an AI draft, then approves | Shifts from author to reviewer |
| Job Seeker: portals | Creates accounts, enters OTP, fixes and retypes fields (8-12 min) | Login and OTP stay manual; reviews filled fields and drafted answers | Reduced effort |
| Job Seeker: tracking | Updates Excel or Notion, guesses when to follow up | Confirms submission, reviews reminder drafts, sets status | Reduced effort |
| Job Seeker: new duties | None | Keeps the profile current, grants or revokes consent, reviews what was learned | Added |
| Resume / ATS Checker (external lane) | Receives resume and JD, returns a match score (Process2) | Replaced by the in-platform rules engine | Removed |
| Job Board / Email Alerts and Recruiter lanes | Start job discovery (Process1) | Outside the To-Be scope; the flow starts at "Found a job" | Unchanged, out of scope |
| Company Portal / ATS | Receives manual entry and upload | Same, with the extension reading the form | Unchanged owner; new reader |
| Employer / Recruiter Email | Read by the candidate | Optionally read by the email connector, with consent | Added integration |
| AI Platform | Not present | New lane that owns extraction, scoring, drafting, filling, logging and timers | Added |
| Project team (business analyst, ML engineer, developer, designer) | Not applicable | Build and, during the pilot, review model quality and support users | New run duty to assign |

**Integration changes**

| Integration | As-Is | To-Be | Change |
| --- | --- | --- | --- |
| Resume tools (Word, Docs, Canva, LaTeX, resume builder) | Authoring and editing | Source of uploads; exports come from the platform | Authoring replaced by input and export |
| External resume or ATS checker | Message flows to the checker and back (Process2) | Rules engine, INT-14 | Replaced |
| Tracker in Excel or Notion | Manual log | Store plus tracker view, INT-27 | Replaced after one-time import |
| Browser autofill and retyping | Manual | Extension, INT-18 and INT-19 | Replaced |
| Candidate's inbox | Read by hand | Email connector, INT-25 | Added, opt-in |
| Job boards and alerts | Entry points | Unchanged, outside scope | Unchanged |
| LLM service, scheduler and notifier, posting fetcher | None | INT-12, INT-24 and INT-28, INT-06 | Added |

**Effort targets against the As-Is baseline** (PID proposals, to validate in the pilot)

| Activity | As-Is | To-Be target | Source |
| --- | --- | --- | --- |
| Decide whether a job fits | About 5 min | Under 1 min | PID objective 1; Process1 Note\_ReadTime |
| Tailor a resume | 2-4 rework loops | Under 10 min, at most 1 loop | PID objective 2; Process2 Note\_Rework |
| Re-enter portal fields | 8-12 min | At least 80% of repeated fields filled | PID objective 4; Process3 Note\_Reenter |
| Wait for an OTP | 1-3 min | Unchanged: login stays manual | Process3 Note\_Otp; BRD-038 |
| Log applications | Manual, source varies | 100% logged, including referrals | PID objective 5 |
| Chase silent applications | No reply after 14 days, no prompt | Reminder with draft after 21 days by default | PID objective 6; Process3 Note\_Silence |

## 5. Migration & Transition Strategy

This is a new platform, not a replacement system, so migration means moving the data candidates already hold into the Learning Store, changing their habits module by module, and rolling out in the PID's four phases.

### 5.1 Transition principles

- Migrate the user's data, not a system: there is no legacy platform to switch off, and the user's original files stay untouched.
- Nothing migrated is trusted until the user confirms it (BRD-004).
- Run in parallel: the old tracker stays alive until the import is verified and 5 applications have been logged in the platform (proposed).
- Anything that reads email is opt-in (BRD-063).
- Everything is reversible through export and deletion (BRD-064).

### 5.2 Data migration steps

| Step | Source | Method | Target | Validation | Owner |
| --- | --- | --- | --- | --- | --- |
| M-01 | Master and job-specific resumes (Word, Docs, Canva, LaTeX) | Candidate exports to PDF or DOCX and uploads on S-01 | SourceDocument | VAL-01 | Candidate |
| M-02 | Uploaded documents | AI\_Extract and AI\_Build create a draft profile | ProfileItem | VAL-05, VAL-06; user confirms (BRD-004) | ML engineer, Candidate |
| M-03 | Projects, certificates and achievements kept elsewhere | Upload or add by hand on S-02 | ProfileItem | Source document or "added by user" | Candidate |
| M-04 | Tracker in Excel or Notion | Export to CSV, then an import wizard with column mapping (5.3) | ApplicationRecord, FollowUp | VAL-11; duplicates merged by canonical URL or company, title and date | Developer, Candidate |
| M-05 | Job-specific resume files | Match to tracker rows by company, role and date; mark approved | ResumeVersion | Unmatched files kept unlinked | Developer |
| M-06 | Saved JDs and links | Optional bulk intake on S-03; fit is not re-run unless asked | JobDescription | VAL-03 | Candidate |
| M-07 | Past employer emails (optional) | With consent, scan employer-domain messages for a window the user picks | OutcomeEvent | User confirms each proposed outcome | Candidate |
| M-08 | Details retyped on portals | Entered once in the profile; mappings learned from the first fills | CandidateProfile, FormFieldMapping | VAL-04, VAL-12 | Candidate |
| M-09 | Past answers to project and similar questions | Paste into the answer library | ApprovedAnswer | None | Candidate |
| M-10 | Preferences and consent | Onboarding questions | UserPreference, ConsentRecord | VAL-08 | Candidate |
| M-11 | All of the above | Reconciliation report: files received against parsed, rows imported against rejected, duplicates merged | None | Every rejected row is listed; no silent drops | Developer |

### 5.3 Tracker import mapping

Tracker columns vary by user, so the wizard proposes a mapping the user can change.

| Typical As-Is column | To-Be field | Rule |
| --- | --- | --- |
| Company | company | Required |
| Role or job title | title | Required |
| Link or URL | canonical\_url | Strip tracking parameters |
| Date applied | applied\_at | Accept DD/MM/YYYY and ISO dates; reject future dates |
| Source | source | Map to a fixed list (job board, referral, recruiter, careers page, other) |
| Status | status | Map to the allowed states (BRD-055); unknown becomes Applied |
| Resume file used | resume\_id | Match by file name, otherwise leave blank |
| Follow-up date | FollowUp.due\_at | If blank, applied\_at plus the configured wait (21 days by default) |
| Notes | notes | Free text |

### 5.4 User transition

| Stage | Users | Activity | Exit criteria |
| --- | --- | --- | --- |
| T1 Team dry run | Project team | Run all five modules on a small test set of resumes and JDs (PID next step) | Every Must requirement passes its acceptance criteria |
| T2 Competition demo | Judges and sponsor | Show each of the five modules at a basic level, end to end | The full flow runs without a manual workaround |
| T3 Pilot | Job seekers interviewed for the PID (proposed cohort of 8-10) | Use the platform for 10-20 applications each, so personal learning has data | Pilot targets in 5.7 measured; legal review of consent and deletion done (NFR-008) |
| T4 Wider release | Job seekers in India | Self-serve onboarding: S-01, S-02, then the first fit check | Pilot targets met, or re-baselined and agreed |

### 5.5 Technical rollout by PID phase

The PID phases set the build order; the competition demo (T2) shows a thin slice of all five modules before the phases complete.

| Phase | Build and migrate | Depends on | Exit criteria | Rollback |
| --- | --- | --- | --- | --- |
| 1 (MVP): profile, fit check, resume format fix and ATS score | Deploy store, parser, model interface and rules engine; build INT-01 to INT-10, INT-13, INT-14; run M-01 to M-03 and M-10 | Model and parsing choice; test set of resumes and JDs | BRD-001 to BRD-017, BRD-019, BRD-022, BRD-063, BRD-064 pass; NFR-001 and NFR-005 met on the test set | Disable the modules; users keep their current resume tools; data stays exportable |
| 2: resume tailoring, content suggestions, first learning loop | Build INT-11, INT-12, INT-15 to INT-17; EditRecord and LearningSignal writes | Confirmed profiles from phase 1 | BRD-018 to BRD-029 and BRD-057 to BRD-062 pass; NFR-002 and NFR-004 met | Fall back to the phase 1 report and manual editing |
| 3: browser extension and answer suggestions | Build INT-18 to INT-22; supported-portal list; extension store submission | Stable profile data; sample portals; store rules | BRD-030 to BRD-042 pass; NFR-003, NFR-006 and NFR-014 met | Remove the extension; the web copy panel remains (BRD-040) |
| 4: tracker, reminders, follow-up | Build INT-23 to INT-28; run M-04 to M-09 | Applications flowing through the platform | BRD-043 to BRD-056 pass; NFR-018 met | Keep Excel or Notion in parallel; export the tracker |

### 5.6 Cutover, parallel running and rollback

- No big-bang cutover. Each user adopts one module at a time, in phase order.
- The reconciliation report (M-11) must show no unexplained rejections before a user relies on imported data.
- Original resume files and exports are never overwritten, so disabling any module returns the user to today's process.
- Export (profile, tracker, resumes) is available at every phase; deletion follows BRD-064.

### 5.7 Pilot measurement plan

| Measure | PID target | Instrument | Baseline |
| --- | --- | --- | --- |
| Time to decide fit | Under 1 min | Time from job submitted to apply or skip | About 5 min (team analysis, to validate) |
| Resume time and rework | Under 10 min, at most 1 loop | Request to approval time; cycle\_no | 2-4 loops |
| ATS parse accuracy | At least 95% of fields | Test-set parse compared with the master profile | None today |
| Auto-fill coverage | At least 80% of repeated fields | Fields filled against fields repeated; fields corrected | 8-12 min of re-entry |
| Tracking completeness | 100% logged | Logged applications against a user self-report of applications made | Excel or Notion habits |
| Follow-up coverage | A reminder for every silent application | Timers fired against applications eligible | No prompt today |
| Improve with use | Time falls, unedited acceptance rises | Per-application time and acceptance share (BRD-062) | Each user's first application |
| Trust checks | No ungrounded exports; overrides understood | Grounding failures; share of Apply after a Poor report | Not applicable |

### 5.8 Risks and open decisions

| Risk | Mitigation | Owner |
| --- | --- | --- |
| Poor extraction creates a wrong profile | Confidence flags and the confirmation gate (BRD-002, BRD-004) | ML engineer |
| Tracker import creates duplicates or drops rows | Dedupe rule and reconciliation report (M-04, M-11) | Developer |
| Portal changes break auto-fill | Fallback copy panel and manual mapping (BRD-040) | Developer |
| Mailbox access raises privacy concerns | Opt-in, read-only, no full bodies stored, manual fallback (BRD-050, BRD-063) | Business analyst |
| Free-tier limits or weaker open-source models | Caching and a swappable model layer (NFR-012) | ML engineer |
| Data-protection compliance gap | Legal review before the pilot (NFR-008) | Business analyst |

Decisions needed from reviewers:

| ID | Decision | Options | Needed before |
| --- | --- | --- | --- |
| D-01 | Language model and parsing approach | Local model, free-tier hosted model; chosen parser library | Phase 1 |
| D-02 | Fit-band thresholds and default ATS target | Proposed 75 and 50, target 80 (VAL-08) | Phase 1 |
| D-03 | Handling of scanned (image-only) resumes | Ask for a text file, or add OCR | Phase 1 |
| D-04 | Cover letter in scope? | Include as Could (BRD-028), or leave out (G-02) | Phase 2 |
| D-05 | Log revise feedback and skips as learning signals | Adopt G-01 and G-08, or learn only on approval | Phase 2 |
| D-06 | Failed-submission and closed-posting paths | Adopt G-03 and G-04 into ToBe3a | Phase 3 |
| D-07 | Initial portal list for the extension | Choose by candidate usage from the pilot cohort | Phase 3 |
| D-08 | Follow-up waits | Default 21 and 14 days, user-configurable (G-06) | Phase 4 |
| D-09 | Manual entry for referrals and recruiter contacts | Adopt G-05 into ToBe3b | Phase 4 |
| D-10 | Retention and deletion period | Proposed 30 days for deletion (BRD-064); audit log retention to set | Before the pilot |
