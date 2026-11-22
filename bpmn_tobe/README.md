# To-Be diagrams: AI Job Application Copilot (BPMN 2.0)
1. ToBe0_Overview.bpmn: one Job Seeker pool, three collapsed sub-processes (profile and fit, resume, apply and track) and a "more jobs?" loop, with the "Replaces ..." contrasts.
2. ToBe1_Profile_and_Fit_Check.bpmn: first-time profile build and confirmation, then the job description fit check (strong / partial / poor) and the apply-or-skip decision.
3. ToBe2_Resume_Engine.bpmn: format fix, tailoring from profile facts only, ATS score loop (3 tries), user review loop and approval.
4. ToBe3_Apply_and_Track.bpmn (earlier single version, kept unchanged) is split into ToBe3a_Fill_and_Submit.bpmn (login, form fill, submission check) and ToBe3b_Track_and_Follow_Up.bpmn (logging, two waits, withdrawal, outcome, preparation tip, notification).
5. Pools: Job Seeker and AI Platform (both expanded), plus collapsed Company Portal / ATS and Employer / Recruiter Email where needed.
6. Service tasks are software, business rule tasks are scoring, "Learn:" tasks write to the data store "Candidate Profile and Learning Store".
7. Hand-offs between files are End/Start events with matching names (link events do not work across files).
8. png/ holds a rendered image of each diagram.
9. Open a .bpmn in Camunda Modeler (File > Open) or drag it onto demo.bpmn.io. .bpmnlintrc is copied from the As-Is folder.
10. Lint: 0 errors, 11 warnings (labels on event-based gateway branches in ToBe3, ToBe3b; kept to label every split arrow).
