# AI Job Application Copilot: build plan and current status

Status date: 15 Nov 2026. This file is the working plan for building the system described in the design
documents in `docs/` (BIRDS, FRD, TDD, Backlog) and `bpmn_tobe/`. It records what is done, what blocks
progress, and every remaining step in order.

## 1. Where things stand

Status date: 16 Nov 2026. M0 and M1 are complete except the items below.

| Item | State |
| --- | --- |
| Design documents, To-Be BPMN, proof slice (`proof_slice/proof_slice.py`) | Done before this build started |
| Repo `Project/copilot/` (git initialised, nothing committed) | Created |
| Compose files, `.env`, `initdb/`, `services/` (Dockerfile, lock file, stub API and worker) | Built and running |
| `secrets/*.txt` | Generated (not committed) |
| `config/` (`llm_routes.yaml`, `bpmn_job_map.json`, `bpmn_conditions.json`), `edge-proxy/` | Written |
| `scripts/` (`prepare_bpmn.py`, `deploy-bpmn.sh`, `pull-models.sh`, `smoke.sh`, `gen-secrets.*`, `verify-images.sh`) | Written and run |
| Stack started, all 8 services healthy | Done |
| Four AI Platform processes deployed to Camunda | Done |
| `scripts/smoke.sh` | 14 pass, 2 skipped (need M1, M2), 1 fail: token rate 13 to 15 tokens/s against a floor of 15 |
| M1 shared core | Built; `scripts/m1-check.sh` passes 20 of 20 (round trip through Camunda, idempotency, row-level security, HMAC, rate limit, gateway on the real models); 16 unit tests pass |
| M2 job half (extract-jd, compare, check-applied, score-fit, notify, learn, `POST /v1/jobs`, `GET /v1/jobs/{id}/fit`) | Built; `scripts/m2-check.sh` runs the three synthetic job descriptions end to end in 16 to 17 s each: A strong and C poor as expected, B scores 47 (poor) where the proof slice expected partial |
| M2 profile half (`POST /v1/documents` with content-based type check and ClamAV scan, extract with grounding check, build-profile, `GET /v1/profile/draft`, `POST /v1/profile/confirm`, save-profile with embeddings) | Built; `scripts/m2-profile-check.sh` passes 11 of 11: upload, draft in the inbox, confirm, embeddings, then a fit check from the uploaded resume gives strong. 28 unit tests pass |
| M2 web app (`services/web`: sign-in, S-01 to S-04; built by the Dockerfile `web` stage, served by the API at `/`) | Built; `scripts/m2-web-check.sh` passes 4 of 4; not yet driven in a browser (Chrome extension was not connected) |
| M2 remaining: n8n WF-01/WF-02/WF-03 (the API publishes through the outbox instead), single job-page fetch | Not built; the outbox replaces the n8n routing |
| M3 resume engine (`resume/`, `rules/resume.py`; migration 0003; routes `/v1/jobs/{id}/resume-requests`, `/v1/resumes/*`) | Built; grounding check, ATS score, 3-round improve loop, Markdown/PDF/DOCX written atomically, revise and approve |
| M4 form fill (`apply/`, `rules/forms.py`, `extension/` MV3 side panel, `web/test-form.html`) | Built; password, OTP, hidden and file fields never accepted; the extension has no submit code (unit-tested) |
| M5 tracking (`track/`, `rules/track.py`; `/v1/applications*`) | Built; status machine, follow-up draft with template fallback, timers read from preferences, withdraw, reply, interview prep, notes export |
| Web app: 10 screens (jobs, check, fit, resume review, forms, applications, application detail, profile, learning, settings, updates) | Built as plain JS; NOT yet driven in a browser (the Chrome extension was not connected on 22 Nov) |
| `scripts/e2e-check.py` | 50 of 50 pass on 22 Nov 2026 (real engine, workers and model; waits set to 1 minute) |
| M6 operator dashboard, CI static checks, overload tests OT-01 to OT-08, n8n WF-04 to WF-11 | Not started |

## 2. Docker on this machine

The image store failed on 15 Nov 2026 because C: filled up and Docker's disk image could not grow. A clean
restart with free space repaired it. What remains:

1. Docker's disk image is still on C: (`%LOCALAPPDATA%\Docker\wsl\disk\docker_data.vhdx`, about 30 GB) and
   C: has 11 to 19 GB free depending on the Windows page file. Move it to D:: Docker Desktop, Settings,
   Resources, Advanced, Disk image location. Until then, check free space on C: before pulling images.
2. The unpacked base layer of `camunda/camunda:8.10.8` and `8.10.9` is damaged (empty files) and Docker reuses
   it on every pull, so the stack is pinned to `8.10.5`. Other older images on this machine may be damaged the
   same way.
3. Backups taken before the repair are in `D:\docker-backup\` (full disk image copy, 21 GB, plus one tar per
   data volume of the older containers). Delete them once the older projects are confirmed working.
4. `%UserProfile%\.wslconfig` now gives Docker 14 GB RAM and 8 CPUs and keeps the WSL swap file on D:.

## 3. Facts about this machine that shaped the design

| Fact | Consequence |
| --- | --- |
| GPU is a GTX 1650 Ti with 4 GB VRAM (TDD assumes 8 GB) | `gpu-4gb` profile in `.env`: `qwen2.5:3b` + `nomic-embed-text`, 1 parallel call, 4,096-token context |
| Host Ollama already uses port 11434 and has both models downloaded | Container Ollama is published on 11435 and mounts the host model folder, so no second download |
| Camunda 8.10 no longer bundles Elasticsearch and supports PostgreSQL as secondary storage | No Elasticsearch container; Camunda uses database `camunda` in our PostgreSQL (replaces TDD decision AD-04) |
| All TDD image tags exist; Camunda is pinned to a patch whose image is intact on this host | `camunda/camunda:8.10.5` |
| Host Python is 3.14, containers use 3.11 | All code runs and is tested in containers |

## 4. Design gaps found in the documents (must be handled in M1 and M2)

1. All four BPMN files use the same process id `Process_AIPlatform`. `prepare_bpmn.py` must give each a
   unique id, or each deployment replaces the previous one.
2. The gateways have no condition expressions, and TDD 4.8 does not mention adding them. `prepare_bpmn.py`
   must inject FEEL conditions (FRD 5.2) and a default flow, from a new `config/bpmn_conditions.json`.
3. The proof slice scored the "expect strong" job at 68 (partial): "data visualisation with a BI tool"
   matched Power BI at only 0.56. The LLM re-rank step (FR-MATCH-003) is required for correct bands.
4. Verified on first start: the Camunda environment variable names work, the image bundles the PostgreSQL
   JDBC driver, and Ollama reads the host model folder mounted from Windows (`qwen2.5:3b` runs 100% on GPU).
5. An unrelated hospital-billing `agents.yaml` from the parent folder is not part of this repository.
6. The TDD's `edge` network (IP masquerade off) does not block outbound traffic on Docker Desktop. Fixed with
   the `edge-proxy` service; see README.
7. The engine rejects the diagrams' one-ended data-store associations and requires a subscription on every
   message used by a catch event, including the Job Seeker process. `prepare_bpmn.py` handles both.

## 5. Remaining work, in order

### M0 Foundation
Done, except the first commit (not made) and the token-rate check. Decide whether to accept the lower rate
for the 4 GB profile (set `MIN_TOKENS_PER_S`), shorten prompts, or use a consented cloud route.

### M1 Shared core
1. `copilot.config` (YAML and environment loader, `_FILE` secrets).
2. `copilot.store`: SQLAlchemy models for the FRD 6.6 tables, Alembic migration run as `copilot_owner`,
   row-level security policy on every table, session that runs `SET LOCAL app.user_id`.
3. `copilot.llm`: `config/llm_routes.yaml`, Ollama client, `GpuGate` (TDD 6.2), JSON-schema validation with
   one repair retry, route fallback with consent check, circuit breaker, prompt registry with SHA-256 check
   (`prompts/<name>/v1.md`), `<data>` delimiters. Port `chat` and `embed` from the proof slice.
4. `copilot.telemetry`: redacted JSONL `log_event`, `llm_call_metric` row.
5. `copilot.worker`: async long-poll loop on Camunda REST (`/v2/jobs/activation`, completion, failure),
   io and gpu pools, idempotent handler wrapper, outbox.
6. Done in M0: `scripts/prepare_bpmn.py`, `scripts/deploy-bpmn.sh`, `config/bpmn_job_map.json`,
   `config/bpmn_conditions.json`. Workers must set the variables the gateway conditions read.
7. API base: local sign-in and bearer token, `Idempotency-Key` middleware, HMAC check, per-user rate limit,
   inbox table and server-sent events.
8. n8n workflow import script and WF-12 error handler.

Done when: four processes are deployed, a dummy job round-trips through Camunda, a second user reads zero
rows of the first user, unit tests pass. Stories: US-GENERATE-001, 002, 005; US-TRACK-002; US-INGEST-001.

### M2 ToBe1: profile and fit check (first full demo)
1. Upload: `POST /v1/documents`, magic-byte and size checks, ClamAV scan, PyMuPDF and python-docx blocks, WF-01.
2. Workers `extract`, `build-profile` (merge, conflicts), `save-profile` (embeddings, HNSW index).
3. Job path: WF-02, `extract-jd`, `check-applied`, `compare` (vector top 5 plus LLM re-rank), `score-fit`
   (port `score_fit`), band routing, `notify`, `learn`, WF-03, single job-page fetch.
4. Web app (React, Vite, TypeScript, served by the API): S-01 upload, S-02 profile review, S-03 job submit,
   S-04 fit report.

Done when: in the browser, the synthetic resume and the three synthetic job descriptions give strong,
partial and poor reports with cited evidence. Stories: US-INGEST-001 to 004, 006; US-MATCH-001 to 006.

### M3 ToBe2: resume engine
Workers `layout-analyze`, `map-profile`, `draft-resume` with `copilot.grounding` (port `grounding_check`),
`ats-score`, improve loop capped at 3 rounds, `save-resume` (Markdown, PDF, DOCX, written atomically),
`learn` from edits; WF-04; screen S-05 with Revise, Approve, Skip.

Done when: a fit report leads to a tailored resume, seeded ungrounded bullets are removed, three files are
written, a revise cycle works. Stories: US-GENERATE-003, 004, 006, 007.

### M4 ToBe3a: form fill and submit
Chrome MV3 extension (reads field labels, never password values; side panel; fills on user action; detects
submit); workers `classify-form`, `draft-answers`, `detect-submit`; WF-05, WF-06; a local test form page.

Done when: the extension proposes fills on the test form and a confirmed submission creates an application.

### M5 ToBe3b: track, follow up, learn
1. Workers `log-application` (record and timer in one transaction), `update-status` (one status machine),
   `suggest-prep`, follow-up draft with a deterministic fallback; timers read from `followup_wait`.
2. WF-07 withdraw, WF-09 notifier, WF-10 timer watchdog, WF-11 note export; WF-08 mailbox poll only with
   consent and the egress override.
3. Screens S-06 tracker, S-07 application detail, S-08 follow-up draft, S-09 learning centre, S-10 settings.

Done when: with waits shortened to minutes, reply, withdraw and no-response each end in the right status,
and note export writes Markdown with no network call. Stories: US-TRACK-001, 003 to 006; US-INGEST-005;
US-OUTREACH-001, 002.

### M6 Hardening and acceptance
1. Operator dashboard (p50, p95, error rate per task and route) and alert rules.
2. CI: unit and integration tests, static check that only `copilot.llm` calls model hosts, `gitleaks`,
   50-string prompt-injection corpus.
3. `scripts/smoke.sh` (TDD 4.9) and overload tests OT-01 to OT-08, with latency targets restated for the
   4 GB profile.
4. README with setup steps and a demo script.
5. Optional, only if the PID change is approved: US-OUTREACH-003 to 005 (stay off behind
   `outreach.send_enabled=false`).

## 6. Sources to copy from

| Source | What to take |
| --- | --- |
| `proof_slice/proof_slice.py` | `chat`, `embed` (with `search_query:` / `search_document:` prefixes), `score_fit`, `grounding_check`, schemas, synthetic resume and job descriptions (test fixtures) |
| TDD 4.8, 4.9, 6.1, 6.2 | BPMN transformation rules, job map, smoke checks, worker pool settings, `GpuGate` |
| FRD 5.2, 5.4, 6.2, 6.3, 6.4, 6.5, 6.6 | Gateway logic, correlation keys, LLM routes, worker modules, n8n workflows, JSON schemas, tables |
| Backlog | Each story's Given-When-Then scenarios are the test cases for its milestone |

## 7. Final acceptance

1. `scripts/smoke.sh` passes.
2. One manual run in the browser: resume upload, profile confirm, fit report, tailored resume, form fill on
   the test page, logged application, shortened timers, follow-up reminder; every instance completes in Operate.
3. Privacy: no container reaches the internet in the default profile; a two-user seeded test shows zero
   cross-user rows.

## 8. Risks

- A 3B model on 4 GB VRAM drafts more slowly and less accurately than the design assumes; the 90 s resume
  budget may not hold. Options: smaller context, deterministic fallbacks, or the consented cloud route.
- Camunda licence terms must be confirmed before any non-demo use (TDD AD-07).
- The build is large (about 20 workers, 12 workflows, 10 screens, one extension). M0 to M2 is the smallest
  set that shows the whole pattern working end to end.

## 9. M1 notes

- Built: `copilot.config`, `store` (schema migration 0001, RLS on every user table, `user_tx`), `llm` (gateway,
  `GpuGate`, prompt registry, circuit breaker, fallback routes, consent check), `telemetry`, `camunda`, worker
  loop (io and gpu pools, idempotent `processed_job`, dead letters, outbox dispatcher), API (accounts, bearer
  tokens, idempotency, rate limit, HMAC, inbox GET and SSE, `/v1/diag/ping`), WF-12 workflow.
- Not done from the M1 list: the response cache (FR-AGENT-006) and cloud provider adapters (cloud routes fail
  over as `provider_not_implemented`). Add the cache in M2 with the extraction task.
- WF-12 is imported but inactive and not yet attached to other workflows as their error workflow (there are no
  other workflows yet). Its signing code was checked by hand inside the n8n container.
- One gateway chat call to qwen2.5:3b took 30 s in the self-test; the 30 s fit-report target in M2 will need
  short prompts or fewer model calls on this GPU.
- Nothing is committed.

## 10. M2 notes (job half)

- The fit check runs ToBe1 for real: API -> outbox -> Camunda -> workers -> `fit_report` -> inbox. Model calls
  take 4 to 5 s each once the model is loaded (the 30 s seen in M1 was the cold load), so a fit check takes
  about 17 s.
- The 3B re-rank is unreliable (it dropped a Power BI line for "BI tool" and upgraded a Kafka line to "MLOps").
  `rules.apply_verdict` lets the model raise a requirement by one level but never lower it. With a stronger
  model, relax that.
- Job B scores 47, three points under the partial band. Its requirements really are mostly gaps for this
  candidate; do not tune thresholds to match the proof slice. Decide whether to accept it or adjust FR-MATCH
  thresholds with the requirements owner.
- Not yet built on this path: the single job-page fetch (so `closed` is always false), `fit_report` fields beyond
  the reduced report, n8n WF-02 (the API publishes the message through the outbox instead).
- Next: profile half (upload endpoint with magic-byte check and ClamAV, PyMuPDF/python-docx parse,
  `copilot.extract`, `build-profile`, `save-profile` on top of `copilot.profile.save`, confirm endpoint),
  then the web screens S-01 to S-04.

## 11. M2 notes (profile half)

- Extraction is grounded: a line the model returns is kept only if its numbers and most of its words occur in
  the source text (`profile.parse.grounded`); leading bullet markers are stripped. On the synthetic resume 13
  lines were kept and 0 dropped.
- Years of experience came out as 3.0 (the resume implies about 2). The draft is editable and
  `POST /v1/profile/confirm` accepts a corrected `years_experience`, so the client must show it for review.
- Not done in this half: conflict detection between documents (build-profile only removes exact duplicates),
  link inputs, consent ids on upload, OCR (off by default).
- The EICAR virus-scan test sends the string from a pipe, because Windows Defender quarantines it as a file.
- Next: web app screens S-01 to S-04 (React, Vite, TypeScript, served by the API), then M3.

## 12. M2 notes (web screens)

- Plain HTML, CSS and JavaScript with no build step, instead of React, Vite and TypeScript: no Node image or
  node_modules on a machine with a tight C: drive, and nothing to compile. Revisit if the screens grow past M2.
- The app polls `/v1/inbox` (the SSE stream cannot send the bearer header from `EventSource`). The token is kept
  in sessionStorage, so it is gone when the tab closes.
- All server text is written with `textContent`; the CSP allows only same-origin script and style.
- To do next: open http://localhost:8000/, sign up, upload `proof_slice/sample_resume_synthetic.pdf`, confirm
  the profile, paste a job description and check the report. Then fix whatever the browser shows.

## 13. M3 to M5 notes (22 Nov 2026)

- Built in one pass: resume engine, form fill with the Chrome extension, tracking and follow-up, the ten-screen web
  app and `scripts/e2e-check.py`. 51 unit tests pass (`tests/test_m3_m5.py` adds 16).
- n8n workflows WF-04 to WF-11 are not built. The API publishes to the engine through the outbox
  (`enqueue_message`, `enqueue_instance`), so the engine, workers and database do all the work.
- ToBe3b is started by the API (`Copilot_ToBe3b_TrackAndFollowUp`) through the outbox when a submission is confirmed.
- Waits come from preferences. Demo mode (Settings, minutes instead of days) lets the whole cycle run in minutes.
- Resume Improve adds confirmed profile lines and skills that cover missing keywords and makes no model call, so only
  real facts can raise the score. A genuine gap stays a gap and is reported as `below_target`.
- Deterministic fallbacks: resume lines as written, template follow-up email, fit-report-based interview prep.
- Mailbox poll (FR-TRACK-007 automatic detection) is not built; replies are recorded by hand.
- To do: open http://localhost:8000/ in a browser and walk the screens; load `extension/` unpacked in Chrome and fill
  `http://localhost:8000/app/test-form.html`; then M6.
