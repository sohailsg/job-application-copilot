# AI Job Application Copilot: local stack

**Problem.** Students and early-career job seekers lose hours on every application retyping details, rewriting resumes, guessing their fit and forgetting follow-ups, while generic AI tools invent experience and send personal data to the cloud. This project is a local, privacy-first assistant: it reads the user's real resume, shows evidence for every fit score, drafts only what the profile supports, pre-fills forms without submitting, and tracks each application.

**Track:** AEGYTHON 2026, Track 6, AI for Everyday Life. Rubric mapping, demo path, AI/ML breakdown, security controls, Q&A and known limits are in [`docs/HACKATHON.md`](docs/HACKATHON.md).

## Architecture

```mermaid
flowchart LR
  U[Browser app + Chrome extension] --> E[edge-proxy]
  E --> A[FastAPI API<br/>validation, rate limits, RLS]
  A --> DB[(Postgres + pgvector)]
  A --> O[Outbox]
  O --> C[Camunda 8 processes<br/>ToBe1 to ToBe3b]
  C --> W[Python workers<br/>gpu and io pools]
  W --> R[Pure rules<br/>score, ATS, status, forms]
  W --> G[LLM gateway<br/>prompt registry, schema check, grounding]
  G --> L[Ollama: qwen2.5:3b, nomic-embed-text]
  W --> DB
  A --> V[ClamAV upload scan]
```

Domain rules (`services/copilot/rules/`) have no I/O; the API, workers, store and model gateway are adapters around them.

Compose project for the system described in the design documents in `docs/` (BIRDS, FRD, TDD, Backlog; the To-Be diagrams are in `bpmn_tobe/`).
This file covers setup and running. `PLAN.md` holds the build plan and status.

## What runs

| Service | Host address | Purpose |
| --- | --- | --- |
| camunda | `127.0.0.1:8080` (REST, Operate, Tasklist), `127.0.0.1:26500` (gRPC) | BPMN engine |
| n8n | `127.0.0.1:5678` | Signed-webhook router |
| copilot-api | `127.0.0.1:8000` | Web app at `/`, REST API (`/healthz`, `/v1/docs`) |
| ollama | `127.0.0.1:11435` | Local chat and embedding models (GPU) |
| postgres | none | PostgreSQL 16 + pgvector; databases `copilot`, `n8n`, `camunda` |
| clamav | none | Upload scan |
| copilot-worker | none | Camunda job workers |
| edge-proxy | publishes all the ports above | Relays loopback ports to the services; the only container with a route out |

Every port binds to loopback. Containers have no route to the internet unless the egress override is applied.

## Differences from the TDD

| TDD | Here | Why |
| --- | --- | --- |
| 8 GB VRAM, `qwen2.5:7b-instruct`, 8,192-token context | 4 GB VRAM, `qwen2.5:3b`, 4,096-token context (`.env`, `config/llm_routes.yaml`) | The host GPU is a GTX 1650 Ti |
| Ollama on host port 11434, models in a volume | Host port 11435, host model folder mounted (`OLLAMA_MODELS_DIR`) | The host already runs Ollama on 11434 and has the models |
| Elasticsearch as Camunda secondary storage (AD-04) | PostgreSQL database `camunda` | Camunda 8.10 supports PostgreSQL; one container fewer |
| `camunda/camunda:8.10.0` | `camunda/camunda:8.10.5` | Newer patch. 8.10.8 and 8.10.9 do not run on this host: their shared base layer was unpacked with empty files when the disk filled on 15 Nov 2026, and Docker reuses that copy on every pull. Move to the latest patch after Docker's image store is cleaned |
| App services on an `edge` bridge with IP masquerade off | `edge-proxy` is the only container on `edge`; every app service is on internal networks only | On Docker Desktop the masquerade setting did not block outbound traffic (measured: API, n8n, Camunda and Ollama all reached 1.1.1.1:443). The proxy relays the loopback ports and holds no data |
| TDD 4.8 transformation rules | Plus a unique process id per diagram and gateway conditions (`config/bpmn_conditions.json`) | All four diagrams share the id `Process_AIPlatform` and their gateways have no conditions |

`prepare_bpmn.py` also removes the data-store arrows (the diagrams draw them with one end missing, which the
engine rejects) and gives the Job Seeker messages a placeholder subscription (the engine validates them even
though that process never runs).

Known gap: the chat model generates about 13 to 15 tokens per second on this GPU, under the TDD's
15 tokens per second floor, so `scripts/smoke.sh` reports that one check as failed.

`ToBe3b` keeps its plain start event (`AI_Start`). Whatever handles "Submission confirmed" starts it through
the API (`POST /v2/process-instances`); that caller is built in milestone M5.

## First-time setup

Needs Docker Desktop (WSL2 backend) with GPU support, and Git Bash or another `sh` for the scripts.

```sh
cp .env.example .env                # then set OLLAMA_MODELS_DIR to your Ollama model folder
pwsh scripts/gen-secrets.ps1        # or: sh scripts/gen-secrets.sh
sh scripts/verify-images.sh         # every pinned image tag exists, compose file is valid
docker compose up -d --build
docker compose ps                   # wait until every service is healthy (ClamAV takes up to 3 minutes)
sh scripts/pull-models.sh           # confirm the models are visible, warm the chat model
python scripts/prepare_bpmn.py      # bpmn_tobe/ -> build/bpmn/ (executable copies)
sh scripts/deploy-bpmn.sh
sh scripts/smoke.sh
```

`services/requirements.lock` is committed. Regenerate it after editing `services/requirements.in`:

```sh
docker run --rm -v "$PWD/services:/w" -w /w python:3.11-slim-bookworm sh -c \
  "pip install pip-tools && pip-compile --generate-hashes --allow-unsafe -o requirements.lock requirements.in"
```

## Using it

1. Open http://localhost:8000/, create an account, upload a resume (Profile), confirm the draft.
2. Settings: add your contact details; optionally set demo waits (minutes) to watch follow-ups quickly.
3. Check a job (paste text), tailor a resume, review, approve; files download as PDF, DOCX and Markdown.
4. Extension: Chrome, Extensions, Developer mode, Load unpacked, pick `extension/`. Open
   http://localhost:8000/app/test-form.html, press the toolbar button, sign in, Read form, Fill, submit yourself.
5. Applications tracks status, follow-up drafts (you send them from your own mailbox), replies and withdrawals.

Acceptance run over the real API: `python scripts/e2e-check.py` (about 8 minutes).

## Sign-in

| UI | User | Password |
| --- | --- | --- |
| Operate and Tasklist, `http://localhost:8080` | `admin` | contents of `secrets/camunda_admin_password.txt` |
| n8n editor, `http://localhost:5678` | owner account created on first visit | chosen then |

## Override files

| File | Effect | Command |
| --- | --- | --- |
| `docker-compose.egress.yml` | Internet access for n8n, the worker, ClamAV updates and Ollama pulls. Does not grant consent for cloud model routes | `docker compose -f docker-compose.yml -f docker-compose.egress.yml up -d` |
| `docker-compose.cpu.yml` | No GPU | `docker compose -f docker-compose.yml -f docker-compose.cpu.yml up -d` |

Run `docker compose up -d` without the override to remove internet access again.

## Layout

```text
docker-compose.yml, docker-compose.egress.yml, docker-compose.cpu.yml, .env
secrets/                 one secret per file, not committed
initdb/01-init.sh        roles and databases, runs once on an empty pg_data volume
config/llm_routes.yaml   model routes and token budgets
config/bpmn_job_map.json BPMN element -> job type
config/bpmn_conditions.json  process ids, gateway conditions, correlation keys, timers
services/                Dockerfile, requirements, the copilot Python package (API and worker)
scripts/                 gen-secrets, verify-images, pull-models, prepare_bpmn, deploy-bpmn, smoke
bpmn_tobe/               source diagrams (documentation-grade)
build/bpmn/              executable copies, generated, not committed
prompts/, schemas/, n8n/workflows/   filled in from milestone M1
```

## Resetting

`docker compose down` stops the stack and keeps data. `docker compose down -v` also deletes every volume
(database, engine state, n8n workflows); `initdb/01-init.sh` then runs again on the next start.
