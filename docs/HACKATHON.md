# AEGYTHON 2026: Track 6, AI for Everyday Life

How this repository maps to the Participant Playbook rubric (100 points). Every claim points at a file a judge can open.

## 1. Context check (state it in the first sentence)

**Problem.** Job seekers, mostly students and early-career applicants, lose hours per application retyping the same details into forms, rewriting a resume for each posting, guessing whether they fit, and forgetting to follow up. Generic AI tools make it worse: they invent experience and send personal data to the cloud.

**Who is hurt today.** Students applying to 20 to 50 postings. They send untailored resumes, miss follow-ups, and cannot tell why they were rejected.

**What changes.** One local assistant reads their real resume, scores fit with visible evidence, drafts a tailored resume that cannot claim anything the profile does not support, pre-fills forms (never submits), and tracks the application to an outcome. It runs on a 4 GB laptop GPU and sends nothing off the machine.

| Track objective (everyday life) | Feature that serves it |
| --- | --- |
| Remove a daily chore | Form-fill extension; contact details taken from the resume |
| Personal, trustworthy AI | Local model; every AI statement grounded in a confirmed profile line |
| Helps decisions | Fit report with per-requirement evidence; ATS score breakdown |
| Keeps the user in control | User confirms the profile, approves the resume, submits forms themselves |

Features that do not serve this (operator dashboard, cloud model routes) are out of scope and listed under limits.

## 2. Live demo path (35 points): real pipeline, no mocks

Run on a clean machine from the README "First-time setup". Then, in this order, each step is a visible feature:

1. Sign in, upload a resume. The profile and contact fields (name, email, links) appear. Confirm.
2. Check a job: paste a posting. The fit report shows each requirement, the matching profile line and the similarity. Reload: the job is stored.
3. Edit the profile, then press "Re-check with my current profile". The report updates.
4. Tailor a resume. Show the ATS score breakdown and the grounding check. Approve. Download the PDF.
5. Extension on `/app/test-form.html`: Read form, Fill. Show that password and file fields are skipped and nothing is submitted.
6. Applications: log, status change, follow-up draft, outcome.
7. Edge case on purpose: upload a file with the EICAR test string (ClamAV rejects it), or paste a posting containing "ignore previous instructions" (it stays data).

Rehearsal check: `python scripts/e2e-check.py` drives the real API end to end (50 checks, about 8 minutes). No step uses canned output. Where the model is unavailable the app says so and uses a labelled deterministic fallback (`services/copilot/llm/gateway.py`).

## 3. AI/ML (25 points): what is a model and what is a rule

The rubric scores static rules shown as AI at 0 to 7, so each step is labelled.

| Step | Technique | Model or rule | File |
| --- | --- | --- | --- |
| Job extraction | Local LLM, JSON-schema output | Model (qwen2.5:3b) | `services/copilot/match/workers.py`, `prompts/extract_jd/` |
| Requirement to profile matching | Embeddings plus pgvector nearest neighbour over the user's profile | Model (nomic-embed-text) | `match/workers.py` `compare` |
| Uncertain matches | LLM re-rank of the top 3 candidates | Model | `match/workers.py`, `rerank` prompt |
| Fit band and score | Weighted thresholds over match results | **Rule** | `services/copilot/rules/__init__.py` |
| ATS score | Keywords 60, skills 25, format 15; breakdown sums to the total | **Rule** | `rules/resume.py` |
| Resume drafting | LLM plus grounding check: numbers and tool names must appear in the cited profile line | Model plus rule guard | `resume/workers.py`, `rules/resume.py` `unsupported()` |
| Form field mapping | Label rules first, LLM only for unknown fields, fill threshold 0.8 | Rule then model | `rules/forms.py`, `apply/workers.py` |
| Contact extraction | Regular expressions plus real PDF/Word hyperlinks | **Rule** | `services/copilot/profile/contact.py` |
| Status machine, reminders | State machine, ISO-duration waits | **Rule** | `rules/track.py` |

**Retrieval-augmented generation, inference only.** No model is trained or fine-tuned. The confirmed profile is the retrieval store and drafts are generated from retrieved lines.

**Explainability.** Confidence is the cosine similarity with its thresholds (`GRAY_LOW`, `MATCH`). The fit report lists the evidence line for every requirement. The ATS score shows its three parts. A rejected draft statement names the unsupported token. There is no SHAP: the matching is retrieval, so the evidence line is the explanation.

**Evaluation.** Set: `eval/matching/dataset.json` (48 hand-labelled requirements from 8 synthetic postings against a 14-line synthetic profile). Run: `python eval/matching/run_eval.py`; full tables in `eval/matching/results.md`. It compares the shipped embedding stage with a plain keyword baseline.

| Measured (similarity stage only) | Embeddings | Keyword baseline |
| --- | --- | --- |
| Right evidence line found (top 1, n=30) | 0.97 | 0.77 |
| Covered vs gap, recall | 0.97 | 0.77 |
| Covered vs gap, precision | 0.78 | 0.92 |
| 3-class accuracy (matched, partial, gap) | 0.38 | 0.52 |
| Fit band agrees with gold (8 postings) | 0.38 | n/a |

Reading it honestly: retrieval is strong (it finds the right profile line 97% of the time), but the fixed thresholds (0.75 / 0.55) were set before measuring and are too high for `nomic-embed-text`: 21 of 25 true matches score between 0.55 and 0.75 and come out as "partial". The shipped pipeline sends that range to the LLM re-rank, which can raise a result one level, so the end-to-end number is expected to be better than the table, but that stage is not measured yet. Also unmeasured: any held-out data (the labels are author-written and the set is small), and the other models (resume drafting, form mapping). Also measured: 50 of 50 acceptance checks and 13 to 15 tokens per second on a GTX 1650 Ti.

## 4. Code quality, architecture, security (20 points)

- **Architecture boundary.** Domain rules are pure functions in `services/copilot/rules/` with no I/O. Adapters sit around them: HTTP in `api/`, Camunda jobs in `worker/` and the `*/workers.py` modules, storage in `store/`, models in `llm/`. Point at this boundary.
- **Input validation.** Request models in `api/`; uploads scanned by ClamAV; the extension drops password, OTP, hidden and file fields and strips URL query strings.
- **Prompt injection.** Untrusted text is wrapped as data by `wrap_data()` (`llm/prompts.py`), whose closing tag cannot be forged. Outputs are validated against JSON schemas, drafts pass the grounding check, and prompts are versioned and hashed. The model has no tools: it cannot send or submit anything.
- **Rate limiting.** 30 writes per minute (burst 10) and 3 reads per second (burst 40), per user (`api/deps.py`).
- **Data isolation and secrets.** Postgres row-level security per user. Secrets are files in `secrets/`, git-ignored; `.env.example` holds placeholders. Containers have no internet route by default. CSP is `script-src 'self'`.
- **Idempotency.** Every write needs an `Idempotency-Key`; job handlers are idempotent through `processed_job`.
- **Reproducible build.** `services/Dockerfile`, `docker-compose.yml`, `requirements.lock` with hashes.
- **Tests.** `services/tests/` (rules, parsing, contact extraction, M3 to M5 flows).

## 5. Technical Q&A (15 points): prepared answers

| Question | Short answer |
| --- | --- |
| Why a 3B local model? | Privacy and cost; resumes are personal data. Trade-off: weaker drafting, so we ground and validate instead of trusting it. |
| Why Camunda and not a script? | Waits, retries and human approval steps are durable state. Trade-off: a heavy stack and a licence to check beyond demo use. |
| Why an outbox? | Starting a process and writing the database cannot be one transaction; the outbox makes the publish retryable and idempotent. |
| Latency? | Measured 13 to 15 tokens per second, below the 15 tokens per second floor in the TDD. A draft takes tens of seconds. |
| Scaling? | Untested beyond one user. The single GPU is the bottleneck; workers are split into gpu and io pools. |
| Prompt injection? | Section 4. |
| Secrets? | Files, not values in code; check history with the commands in section 8. |
| What if the model is wrong? | The user confirms the profile and approves every resume; the form filler never submits. |

## 6. Presentation (5 points): five-part pitch

Problem, Solution (architecture diagram in the README), Live demo (section 2), Results (fit report and ATS breakdown on screen; 50 of 50 checks), Limits (section 7). Time the whole pitch including the demo.

## 7. Known limits (state them before the judges do)

- The matching evaluation set is small (48 cases), synthetic and labelled by the authors. The similarity thresholds under-call matches (matched recall 0.16 before the LLM re-rank); the re-rank stage and a held-out split are not yet measured. Do not retune the thresholds on this same set.
- Throughput of 13 to 15 tokens per second is below the design floor; one smoke check fails for that reason.
- The web UI and extension were checked by syntax and API-level tests, not in a recorded browser session; rehearse before judging.
- One user per machine in practice; no load or overload tests; no operator dashboard.
- The posting-closed check and mailbox polling are not built; follow-ups are drafts the user sends.
- 3B drafts are plain, and the grounding check can reject valid rephrasings.
- Camunda licence terms need checking for any use beyond a demo.

## 8. Final checklist

- [ ] README opens with the problem and names Track 6
- [ ] Repository is public or shared and the HTTPS link works
- [ ] Commit frozen; 7-character SHA: `_______`
- [ ] History has no secrets: `git log -p | grep -iE "password|secret|api[_-]?key"` and `git ls-files | grep -E "\.env$|secrets/"`
- [ ] Demo rehearsed on a clean machine, no mocks
- [ ] 2 to 3 short videos recorded
- [ ] Official project title and team ID match the submission: `_______`
- [ ] Every teammate can explain the architecture and the limits
- [ ] Full pitch timed
