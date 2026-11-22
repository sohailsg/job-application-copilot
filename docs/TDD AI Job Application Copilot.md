# System Architecture & Technical Design Document (TDD): AI Job Application Copilot

## 1. Document Control & Metadata

- **File Target:** `D:\C; drive download main folder here\camunda-modeler-5.52.0-win-x64\Project\TDD AI Job Application Copilot.md`
- **Architecture Version:** v1.0.0-Arch-Spec
- **Status:** Architecture Approved / Ready for Container Provisioning
- **Date:** 28 Oct 2026
- **Audience:** infrastructure engineers, backend and ML engineers, and the reviewers who provision and verify the container stack

| Source document | What this TDD takes from it |
| --- | --- |
| Project Initiation Document (PID) | Constraints: open-source or free-tier tools only, private per-user data, India launch, no job scraping, no unreviewed employer messaging |
| BIRDS (BRD, NFR, INT, EH, VAL IDs) | Interface IDs INT-01 to INT-28, performance and security limits NFR-001 to NFR-018 |
| FRD v1.0.0-Functional-Spec | LLM routes (section 6.2), worker topics `copilot.*` (6.3), n8n workflows WF-01 to WF-12 (6.4), JSON schemas (6.5), pgvector tables (6.6) |
| Product Backlog (30 stories) | Story-level behaviour the architecture must support (for example US-INGEST-001 signed webhooks, US-TRACK-002 telemetry persistence) |
| To-Be BPMN: ToBe1, ToBe2, ToBe3a, ToBe3b | Process logic the engine runs; element IDs (AI_*, JS_*), Message_Flow_nn and timers P21D, P14D |

### 1.1 Architecture decisions and deviations from the brief

| ID | Decision | Brief wording | Reason |
| --- | --- | --- | --- |
| AD-01 | Camunda 8 Self-Managed Orchestration Cluster (`camunda/camunda`), job workers over the REST job-activation API with long polling | "`camunda-bpm-platform:run-latest` or equivalent 7.x/8.x" and "External Task Workers" | The FRD and the Camunda Modeler 5.52 / 8.10 target use Camunda 8. Camunda 7 Community no longer receives updates. Job workers with long polling are the Camunda 8 equivalent of External Task long polling |
| AD-02 | pgvector inside the metadata PostgreSQL 16 instance | "Qdrant, ChromaDB, or pgvector" | One transactional store keeps profile rows, timers and vectors consistent, lets row-level security isolate users (NFR-010), and removes one container. At 500 to 5,000 vectors per user, HNSW in pgvector meets the 300 ms p95 lookup limit |
| AD-03 | Image tags pinned to exact versions and digest-locked at provisioning; no `latest` or `run-latest` tags | "`run-latest`" | Reproducible builds. Section 4.9 gives the verification script that fails if a pinned tag does not exist |
| AD-04 | Elasticsearch single node as Camunda secondary storage | Not specified | Camunda 8 needs a secondary store for Operate, Tasklist and queries. It stays on an internal network and uses a 768 MB heap |
| AD-05 | Outbound internet is off by default; cloud model routes, mailbox polling and the single job-page fetch are enabled only through the `docker-compose.egress.yml` override | "Absolute local network privacy" | Meets FR-AGENT-007 and BRD-063: cloud routes only with consent |
| AD-06 | The BPMN files in `bpmn_tobe/` are documentation-grade (`isExecutable="false"`, no task definitions). A build step produces executable copies | Not specified | Section 4.8 defines the transformation so the engine can deploy the models without hand edits |
| AD-07 | Camunda 8 Self-Managed licence terms must be confirmed before any production or commercial use | "Production-grade" | NFR-012 allows no paid licences. If the terms do not allow the intended use, the same BPMN runs on an open-source engine with the same worker contract (job type = topic) |

## 2. Executive Architectural Overview & Patterns

### 2.1 Architectural style

**Local-first, event-driven microservices orchestrated by a central BPMN state engine.** The To-Be BPMN diagrams are the single source of process state. Camunda 8 owns every process instance, timer and wait state (the event-based gateways AI_Wait and AI_Wait2 and the timers AI_Timer and AI_Timer2). n8n is a stateless data router: it verifies signatures, normalises payloads and turns HTTP webhooks into Camunda messages. Python job workers are the only components that do work: parsing, embeddings, scoring, drafting, logging. Ollama is a private inference node reached only through one gateway module. PostgreSQL is the system of record and holds the vectors.

| Pattern | Where it applies | Effect |
| --- | --- | --- |
| Orchestration by process engine | All To-Be diagrams | No business state in n8n or in workers; a restart resumes from the engine |
| Webhook router (API gateway pattern) | n8n WF-01 to WF-07 | Clients never talk to Camunda or workers directly |
| Competing consumers with long-polling workers | Camunda job types `copilot.*` | Workers scale by count; a slow worker never blocks a fast one |
| Transactional outbox and idempotency keys | `outbox`, `idempotency_key` tables (INT-27, EH-10) | Exactly-once effect on top of at-least-once delivery |
| Gateway with fallback routes (LLM gateway) | `copilot.llm` | One place for model routing, consent checks, JSON repair and token budgets |
| Bulkhead and back-pressure | GPU semaphore, bounded queues, n8n concurrency limit | Overload degrades to queued tasks, never to GPU out-of-memory failures |
| Row-level security | PostgreSQL `app.user_id` policies | One user can never read another user's rows |

### 2.2 Core design principles and measurable requirements

| Principle | Requirement | Verification |
| --- | --- | --- |
| Absolute local network privacy | All service ports bind to `127.0.0.1`. The `edge` network has IP masquerade disabled so containers have no route to the internet. `data`, `core` and `inference` are Docker `internal` networks. No telemetry leaves the host (n8n diagnostics, version checks and personalization off) | `docker exec` of `curl -m 3 https://example.org` from every container returns a failure in the default profile; `ss -ltn` shows no listener on a non-loopback address |
| Consented egress only | Cloud LLM routes, Gmail polling and the single job-page fetch work only after `docker-compose.egress.yml` is applied and the user has the matching consent record (FR-SEC-002) | With no override file and no consent, a cloud route call is refused by the gateway and by the network |
| Local hardware GPU optimisation | Ollama gets the NVIDIA GPU through the container runtime; models are kept loaded (`OLLAMA_KEEP_ALIVE=30m`); flash attention and a quantised KV cache are on; the chat model plus the embedding model fit in the VRAM floor | `nvidia-smi` shows the Ollama process; first-token latency under 2 s with a warm model; section 4.7 |
| Memory footprint limits | Total container limits sum to at most 12.5 GB on a 16 GB host (WSL2 limit 14 GB); every container has a hard `mem_limit` and, where applicable, a JVM heap flag | Section 2.3 budget table; `docker stats` stays under each limit during the load test in 6.5 |
| Loose decoupling through webhook routers | Components share only three contracts: signed webhooks (n8n), Camunda job types and PostgreSQL tables. No worker calls n8n, and n8n never calls Ollama | Dependency check in CI: no HTTP client to `ollama` outside `copilot.llm`; no job worker imports an n8n client |
| Idempotency everywhere | Every POST carries `Idempotency-Key`; every worker job handler is safe to run twice | Fault-injection test: kill a worker mid-job and confirm one effect |
| Reproducible and secret-safe | Pinned image digests; secrets from Docker secrets files, never in the compose file, images or n8n workflow JSON | `gitleaks` over the repository and a workflow export; `docker inspect` shows no secret in environment values |

### 2.3 Host sizing and memory budget

Reference host: Windows 11 with Docker Desktop (WSL2 backend) or Ubuntu 22.04 or later, 16 GB RAM, 8-core CPU, NVIDIA GPU with 8 GB VRAM (compute capability 7.5 or higher), 60 GB free SSD. A CPU-only host needs 32 GB RAM and runs the `cpu` model profile.

| Container | RAM limit | CPU limit | VRAM | Notes |
| --- | --- | --- | --- | --- |
| postgres (PostgreSQL 16 with pgvector) | 1.0 GB | 2.0 | 0 | `shared_buffers=256MB`, `work_mem=16MB`, `max_connections=60` |
| elasticsearch (Camunda secondary storage) | 1.5 GB | 1.5 | 0 | Heap 768 MB, single node |
| camunda (Orchestration Cluster) | 1.8 GB | 2.0 | 0 | JVM `-Xms512m -Xmx1024m`, 1 partition, replication factor 1 |
| n8n | 0.8 GB | 1.0 | 0 | Node.js heap `--max-old-space-size=512` |
| copilot-api (FastAPI) | 0.8 GB | 1.0 | 0 | 2 uvicorn workers |
| copilot-worker (Python job workers) | 1.5 GB | 2.0 | 0 | Parsing (PyMuPDF) is the memory peak |
| clamav | 1.6 GB | 1.0 | 0 | Signature database in memory |
| ollama | 3.0 GB | 4.0 | up to 7.0 GB | Weights live in VRAM; host RAM holds buffers and the CPU fallback |
| **Total** | **12.0 GB** | **14.5** (shared) | **7.0 GB** | Leaves 2 GB for Windows and WSL2 overhead on a 14 GB WSL2 allocation |

## 3. High-Level Component & Data Flow Topology (Textual Diagrams)

### 3.1 System blueprint mapping

```mermaid
flowchart LR
  subgraph HOST["Local host (Windows or Linux)"]
    USER["User input: web app, browser extension, file assets (resumes, JDs)"]
    VAULT[("Local folders: uploads, exports, notes vault, logs")]
    GPU["NVIDIA GPU (CUDA through container runtime)"]
  end
  subgraph EDGE["Docker network edge (no NAT, loopback ports only)"]
    N8N["n8n 5678: signature check, idempotency, webhook proxy"]
    API["copilot-api 8000: REST, uploads, fit and resume endpoints"]
    CAM["Camunda 8 Orchestration Cluster 8080 REST, 26500 gRPC"]
  end
  subgraph CORE["Docker network core (internal)"]
    WRK["copilot-worker: job workers copilot.*"]
  end
  subgraph INFER["Docker network inference (internal)"]
    OLL["Ollama 11434: chat and embedding models"]
  end
  subgraph DATA["Docker network data (internal)"]
    PG[("PostgreSQL 16 + pgvector 5432: relational store, vectors, outbox, timers mirror")]
    ES[("Elasticsearch 9200: Camunda secondary storage")]
    AV["ClamAV 3310: upload scan"]
  end
  subgraph EGRESS["Optional egress network (override file, consent required)"]
    CLOUD["Cloud LLM routes: OpenRouter, Gemini, Anthropic"]
    MAIL["Mailbox read API (opt-in)"]
    WEB["Single user-supplied job page"]
  end
  USER -->|"HTTPS-local REST + signed webhooks"| N8N
  USER -->|"upload and read endpoints"| API
  N8N -->|"publish message, correlate by key"| CAM
  N8N -->|"validated calls"| API
  CAM <-->|"long-poll job activation, complete, fail, throw error"| WRK
  CAM --> ES
  WRK -->|"embed and chat, semaphore-gated"| OLL
  OLL --- GPU
  WRK <-->|"SQL, pgvector, outbox"| PG
  API <-->|"SQL, row-level security"| PG
  API -->|"scan"| AV
  N8N <-->|"workflow metadata"| PG
  USER --- VAULT
  WRK -. "only with override and consent" .-> CLOUD
  N8N -. "only with override and consent" .-> MAIL
  WRK -. "one GET per user action" .-> WEB
```

### 3.2 Network map and trust zones

```text
+--------------------------- Local host (127.0.0.1 only) ----------------------------+
|  browser / extension / web app           host folders (uploads, notes, logs)        |
|        |  published loopback ports                                                  |
|  +-----v--------------- network: edge (bridge, ip_masquerade=false) -------------+  |
|  | n8n :5678      copilot-api :8000      camunda :8080 / :26500     ollama :11434|  |
|  +---+----------------+-------------------------+----------------------+--------+  |
|      |                |                         |                      |           |
|  +---v----------------v-------- network: core (internal) ----------------v-----+   |
|  |  n8n  <->  api  <->  camunda  <->  copilot-worker                          |   |
|  +---+-------------------+----------------------+------------------------------+   |
|      |                   |                      |                                    |
|  +---v------- network: data (internal) ---------v-----+   +-- network: inference --+ |
|  | postgres :5432  elasticsearch :9200  clamav :3310  |   | ollama :11434 (GPU)     | |
|  +----------------------------------------------------+   | api, worker             | |
|                                                           +-------------------------+ |
+--------------------------------------------------------------------------------------+
        optional: network egress (NAT on) joined only to n8n and copilot-worker by
        docker-compose.egress.yml  ->  cloud LLM hosts, mailbox API, job page
```

| Trust zone | Networks | Members | Rule |
| --- | --- | --- | --- |
| Z0 host | none | Browser, extension, user files | Talks only to loopback ports |
| Z1 edge | `edge` | n8n, copilot-api, camunda, ollama (for published ports) | No outbound NAT; inbound only from loopback |
| Z2 core | `core` | n8n, copilot-api, camunda, copilot-worker | Service-to-service calls, authenticated with a shared HMAC secret and basic credentials for the engine |
| Z3 data | `data` | postgres, elasticsearch, clamav, and clients (n8n, api, worker, camunda) | No published ports except loopback Postgres in the `debug` profile |
| Z4 inference | `inference` | ollama, copilot-api, copilot-worker | Only the gateway module calls Ollama |
| Z5 egress | `egress` | n8n, copilot-worker (override file only) | Allow-listed hosts only, per consent |

### 3.3 Token and context lifecycle

The path of one job description from the web app to a delivered fit report (BPMN: ToBe1 AI_JD, AI_ExtractJD, AI_Compare, AI_Check, AI_Score, AI_Fit, AI_SendStrong, AI_SendPartial, AI_SendPoor, AI_LearnJD; INT-05, INT-08):

```mermaid
sequenceDiagram
  autonumber
  participant U as User (web app)
  participant N as n8n WF-02
  participant C as Camunda 8
  participant W as copilot-worker
  participant G as llm gateway
  participant O as Ollama
  participant P as PostgreSQL + pgvector
  U->>N: POST /hooks/jobs (JD text, Idempotency-Key, X-Signature)
  N->>N: verify HMAC, hash text (sha256), cache lookup
  N->>P: INSERT idempotency_key, job row (status=received)
  N->>C: publish message job_description_received (correlationKey=job_id)
  N-->>U: 202 job_id (under 5 s)
  C->>W: activate job copilot.extract-jd (variables: job_id only)
  W->>P: load JD text (not passed through the engine)
  W->>G: chat(task=AI_ExtractJD, schema=job_extraction)
  G->>O: POST /api/chat (num_ctx 8192, temperature 0.1)
  O-->>G: JSON (at most 1500 output tokens)
  G-->>W: validated job_extraction (one repair retry if invalid)
  W->>G: embed(requirements, batch of 16)
  G->>O: POST /api/embeddings (nomic-embed-text, 768 dims)
  W->>P: vector search top_k=5 per requirement (HNSW cosine, filtered by model id)
  W->>P: write matches, gaps, skill_score, band (one transaction)
  W->>C: complete job copilot.score-fit (variables: job_id, band)
  C->>C: gateway AI_Fit routes Flow_33, Flow_34 or Flow_35
  C->>W: activate job copilot.notify (send fit_report)
  W->>P: outbox row, LearningSignal fit_result
  W-->>U: push fit_report via inbox (30 s p95 from step 1)
  C->>C: wait for apply or skip (JS_Apply) and finalise state
```

| Stage | Context carried | Token budget (proposed) | State written | Limit that applies |
| --- | --- | --- | --- | --- |
| 1 Webhook ingestion (n8n) | JD text up to 20,000 characters, key, signature | 0 model tokens | `idempotency_key`, `job` | VAL-03; response within 5 s |
| 2 Correlation (Camunda) | `job_id`, `user_id`, `profile_version` only; never document text | 0 | Process instance, message | Variable size under 4 KB per job (keeps Zeebe log small) |
| 3 Extraction (AI_ExtractJD) | JD (about 2,000 tokens for 1,500 words) plus prompt (about 700) | Input at most 6,000, output at most 1,500 | `job_description`, `jd_requirement` | Timeout 45 s; EH-04 |
| 4 Embedding (AI_Compare) | Up to 30 requirement texts of about 40 tokens | About 1,200 input in 2 batches of 16 | `jd_requirement_embedding` | 400 ms per item; GPU semaphore |
| 5 Vector lookup (AI_Compare) | 768-dimension query vector, `embedding_model_id` | 0 | Read only | 300 ms p95 for top 5 over 500 vectors |
| 6 Re-rank (AI_Compare) | Top 3 candidates per requirement, about 600 tokens | Input at most 3,000, output at most 600 | None | Timeout 30 s; falls back to similarity order |
| 7 Scoring (AI_Score) | Numbers only | 0 | `fit_report` | Deterministic, under 50 ms |
| 8 Delivery (AI_SendStrong, AI_SendPartial, AI_SendPoor) | Report JSON about 3 KB | 0 | `outbox`, inbox row, LearningSignal | NFR-001: 30 s p95 end to end |
| 9 State finalisation | `user_decision` | 0 | `fit_report.user_decision`, signal | Idempotent on `job_id` |

## 4. Deployment Architecture & Container Orchestration

The stack runs from one Compose project named `copilot` on a single Windows (Docker Desktop, WSL2 backend) or Linux (Docker Engine 26 or later with Compose v2.27 or later) host. Directory layout used by every command in this section:

```text
copilot/
  docker-compose.yml            base stack (section 4.1)
  docker-compose.egress.yml     optional internet access (section 4.2)
  docker-compose.cpu.yml        CPU-only inference override (section 4.2)
  .env                          non-secret settings (section 4.3)
  secrets/*.txt                 one secret per file, never committed (section 4.3)
  initdb/01-init.sh             database and role bootstrap (section 4.4)
  config/llm_routes.yaml        FRD section 6.2 routes
  config/bpmn_job_map.json      BPMN element to job type map (section 4.8)
  services/Dockerfile           api and worker images (section 4.5)
  scripts/                      verify-images.sh, smoke.sh, pull-models.sh, prepare_bpmn.py
  bpmn_tobe/                    source diagrams ToBe1, ToBe2, ToBe3a, ToBe3b
```

### 4.1 Docker Compose topology (`docker-compose.yml`)

```yaml
name: copilot

x-logging: &default-logging
  driver: json-file
  options:
    max-size: "20m"
    max-file: "5"

x-hardening: &hardening
  security_opt:
    - no-new-privileges:true
  cap_drop:
    - ALL

networks:
  edge:
    driver: bridge
    driver_opts:
      com.docker.network.bridge.enable_ip_masquerade: "false"
      com.docker.network.bridge.host_binding_ipv4: "127.0.0.1"
  core:
    driver: bridge
    internal: true
  data:
    driver: bridge
    internal: true
  inference:
    driver: bridge
    internal: true

volumes:
  pg_data:
  es_data:
  camunda_data:
  n8n_data:
  ollama_models:
  clam_db:
  copilot_files:
  copilot_logs:

secrets:
  pg_superuser_password:
    file: ./secrets/pg_superuser_password.txt
  app_pg_password:
    file: ./secrets/app_pg_password.txt
  owner_pg_password:
    file: ./secrets/owner_pg_password.txt
  n8n_pg_password:
    file: ./secrets/n8n_pg_password.txt
  n8n_encryption_key:
    file: ./secrets/n8n_encryption_key.txt
  hmac_secret:
    file: ./secrets/hmac_secret.txt
  camunda_admin_password:
    file: ./secrets/camunda_admin_password.txt
  camunda_worker_password:
    file: ./secrets/camunda_worker_password.txt

services:
  postgres:
    image: pgvector/pgvector:0.8.1-pg16
    <<: *hardening
    cap_add: [CHOWN, DAC_OVERRIDE, FOWNER, SETGID, SETUID]
    restart: unless-stopped
    environment:
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD_FILE: /run/secrets/pg_superuser_password
      POSTGRES_INITDB_ARGS: "--encoding=UTF8 --data-checksums"
      TZ: ${TZ:-Asia/Kolkata}
    command:
      - postgres
      - -c
      - shared_buffers=256MB
      - -c
      - work_mem=16MB
      - -c
      - maintenance_work_mem=128MB
      - -c
      - max_connections=60
      - -c
      - effective_cache_size=640MB
      - -c
      - wal_compression=on
      - -c
      - hnsw.ef_search=64
    volumes:
      - pg_data:/var/lib/postgresql/data
      - ./initdb:/docker-entrypoint-initdb.d:ro
    secrets:
      - pg_superuser_password
      - app_pg_password
      - owner_pg_password
      - n8n_pg_password
    networks: [data]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U postgres -d copilot || exit 1"]
      interval: 10s
      timeout: 5s
      retries: 10
      start_period: 30s
    deploy:
      resources:
        limits:
          cpus: "2.0"
          memory: 1g
    logging: *default-logging

  elasticsearch:
    image: docker.elastic.co/elasticsearch/elasticsearch:8.17.0
    <<: *hardening
    cap_add: [CHOWN, DAC_OVERRIDE, FOWNER, SETGID, SETUID]
    restart: unless-stopped
    environment:
      discovery.type: single-node
      xpack.security.enabled: "false"
      cluster.routing.allocation.disk.threshold_enabled: "false"
      ES_JAVA_OPTS: "-Xms768m -Xmx768m"
    ulimits:
      nofile:
        soft: 65535
        hard: 65535
    volumes:
      - es_data:/usr/share/elasticsearch/data
    networks: [data]
    healthcheck:
      test: ["CMD-SHELL", "curl -fsS 'http://localhost:9200/_cluster/health?wait_for_status=yellow&timeout=5s' >/dev/null || exit 1"]
      interval: 15s
      timeout: 10s
      retries: 12
      start_period: 60s
    deploy:
      resources:
        limits:
          cpus: "1.5"
          memory: 1536m
    logging: *default-logging

  camunda:
    image: camunda/camunda:8.10.0
    <<: *hardening
    restart: unless-stopped
    depends_on:
      elasticsearch:
        condition: service_healthy
    entrypoint:
      - /bin/sh
      - -c
      - |
        export CAMUNDA_SECURITY_INITIALIZATION_USERS_0_PASSWORD="$$(cat /run/secrets/camunda_admin_password)"
        export CAMUNDA_SECURITY_INITIALIZATION_USERS_1_PASSWORD="$$(cat /run/secrets/camunda_worker_password)"
        exec /usr/local/camunda/bin/camunda
    environment:
      JAVA_TOOL_OPTIONS: "-Xms512m -Xmx1024m -XX:+ExitOnOutOfMemoryError"
      CAMUNDA_DATABASE_TYPE: elasticsearch
      CAMUNDA_DATABASE_URL: http://elasticsearch:9200
      CAMUNDA_SECURITY_AUTHENTICATION_METHOD: basic
      CAMUNDA_SECURITY_AUTHORIZATIONS_ENABLED: "true"
      CAMUNDA_SECURITY_INITIALIZATION_USERS_0_USERNAME: admin
      CAMUNDA_SECURITY_INITIALIZATION_USERS_0_NAME: Administrator
      CAMUNDA_SECURITY_INITIALIZATION_USERS_0_EMAIL: admin@copilot.local
      CAMUNDA_SECURITY_INITIALIZATION_USERS_1_USERNAME: copilot-worker
      CAMUNDA_SECURITY_INITIALIZATION_USERS_1_NAME: Copilot Worker
      CAMUNDA_SECURITY_INITIALIZATION_USERS_1_EMAIL: worker@copilot.local
      ZEEBE_BROKER_CLUSTER_CLUSTERSIZE: "1"
      ZEEBE_BROKER_CLUSTER_PARTITIONSCOUNT: "1"
      ZEEBE_BROKER_CLUSTER_REPLICATIONFACTOR: "1"
      ZEEBE_BROKER_DATA_DISK_FREESPACE_PROCESSING: 512MB
      ZEEBE_BROKER_DATA_DISK_FREESPACE_REPLICATION: 256MB
      TZ: ${TZ:-Asia/Kolkata}
    ports:
      - "127.0.0.1:8080:8080"
      - "127.0.0.1:26500:26500"
    volumes:
      - camunda_data:/usr/local/camunda/data
    secrets:
      - camunda_admin_password
      - camunda_worker_password
    networks: [edge, core, data]
    healthcheck:
      test: ["CMD-SHELL", "wget -qO- http://localhost:9600/actuator/health/readiness | grep -q UP || exit 1"]
      interval: 15s
      timeout: 10s
      retries: 20
      start_period: 90s
    deploy:
      resources:
        limits:
          cpus: "2.0"
          memory: 1800m
    logging: *default-logging

  n8n:
    image: docker.n8n.io/n8nio/n8n:1.110.1
    <<: *hardening
    restart: unless-stopped
    depends_on:
      postgres:
        condition: service_healthy
      camunda:
        condition: service_healthy
      copilot-api:
        condition: service_healthy
    environment:
      DB_TYPE: postgresdb
      DB_POSTGRESDB_HOST: postgres
      DB_POSTGRESDB_PORT: "5432"
      DB_POSTGRESDB_DATABASE: n8n
      DB_POSTGRESDB_USER: n8n
      DB_POSTGRESDB_PASSWORD_FILE: /run/secrets/n8n_pg_password
      N8N_ENCRYPTION_KEY_FILE: /run/secrets/n8n_encryption_key
      N8N_HOST: localhost
      N8N_PORT: "5678"
      N8N_PROTOCOL: http
      WEBHOOK_URL: http://localhost:5678/
      N8N_SECURE_COOKIE: "false"
      N8N_DIAGNOSTICS_ENABLED: "false"
      N8N_VERSION_NOTIFICATIONS_ENABLED: "false"
      N8N_TEMPLATES_ENABLED: "false"
      N8N_PERSONALIZATION_ENABLED: "false"
      N8N_BLOCK_ENV_ACCESS_IN_NODE: "true"
      N8N_PAYLOAD_SIZE_MAX: "110"
      N8N_CONCURRENCY_PRODUCTION_LIMIT: "5"
      EXECUTIONS_DATA_SAVE_ON_SUCCESS: none
      EXECUTIONS_DATA_SAVE_ON_ERROR: all
      EXECUTIONS_DATA_PRUNE: "true"
      EXECUTIONS_DATA_MAX_AGE: "168"
      EXECUTIONS_TIMEOUT: "300"
      NODE_OPTIONS: "--max-old-space-size=512"
      GENERIC_TIMEZONE: ${TZ:-Asia/Kolkata}
      TZ: ${TZ:-Asia/Kolkata}
    ports:
      - "127.0.0.1:5678:5678"
    volumes:
      - n8n_data:/home/node/.n8n
      - ${NOTES_DIR:-./notes}:/data/notes
    tmpfs:
      - /tmp
    secrets:
      - n8n_pg_password
      - n8n_encryption_key
    networks: [edge, core, data]
    healthcheck:
      test: ["CMD-SHELL", "wget -qO- http://localhost:5678/healthz | grep -q ok || exit 1"]
      interval: 15s
      timeout: 5s
      retries: 10
      start_period: 40s
    deploy:
      resources:
        limits:
          cpus: "1.0"
          memory: 800m
    logging: *default-logging

  ollama:
    image: ollama/ollama:0.12.0
    restart: unless-stopped
    security_opt:
      - no-new-privileges:true
    environment:
      OLLAMA_HOST: 0.0.0.0:11434
      OLLAMA_KEEP_ALIVE: 30m
      OLLAMA_NUM_PARALLEL: ${OLLAMA_NUM_PARALLEL:-1}
      OLLAMA_MAX_LOADED_MODELS: ${OLLAMA_MAX_LOADED_MODELS:-2}
      OLLAMA_MAX_QUEUE: "64"
      OLLAMA_CONTEXT_LENGTH: "8192"
      OLLAMA_FLASH_ATTENTION: "1"
      OLLAMA_KV_CACHE_TYPE: q8_0
      OLLAMA_NOPRUNE: "1"
      NVIDIA_VISIBLE_DEVICES: all
      NVIDIA_DRIVER_CAPABILITIES: compute,utility
    ports:
      - "127.0.0.1:11434:11434"
    volumes:
      - ollama_models:/root/.ollama
    networks: [edge, inference]
    healthcheck:
      test: ["CMD", "ollama", "list"]
      interval: 15s
      timeout: 10s
      retries: 10
      start_period: 30s
    deploy:
      resources:
        limits:
          cpus: "4.0"
          memory: 3g
        reservations:
          devices:
            - driver: nvidia
              count: 1
              capabilities: [gpu]
    logging: *default-logging

  clamav:
    image: clamav/clamav:1.4
    restart: unless-stopped
    environment:
      CLAMAV_NO_FRESHCLAMD: "true"
      CLAMAV_NO_MILTERD: "true"
    volumes:
      - clam_db:/var/lib/clamav
    networks: [data]
    healthcheck:
      test: ["CMD", "/usr/local/bin/clamdcheck.sh"]
      interval: 30s
      timeout: 10s
      retries: 10
      start_period: 180s
    deploy:
      resources:
        limits:
          cpus: "1.0"
          memory: 1600m
    logging: *default-logging

  copilot-api:
    build:
      context: ./services
      target: api
    image: copilot/api:1.0.0
    <<: *hardening
    restart: unless-stopped
    read_only: true
    depends_on:
      postgres:
        condition: service_healthy
      camunda:
        condition: service_healthy
      clamav:
        condition: service_healthy
    environment:
      DB_HOST: postgres
      DB_NAME: copilot
      DB_USER: copilot_app
      DB_PASSWORD_FILE: /run/secrets/app_pg_password
      HMAC_SECRET_FILE: /run/secrets/hmac_secret
      CAMUNDA_REST_URL: http://camunda:8080
      CAMUNDA_USER: copilot-worker
      CAMUNDA_PASSWORD_FILE: /run/secrets/camunda_worker_password
      OLLAMA_BASE_URL: http://ollama:11434
      CLAMAV_HOST: clamav
      CLAMAV_PORT: "3310"
      COPILOT_HOME: /var/copilot
      UVICORN_WORKERS: "2"
      MAX_UPLOAD_MB: "10"
      MAX_BATCH_FILES: "10"
      PER_USER_MAX_INFLIGHT: "2"
      TZ: ${TZ:-Asia/Kolkata}
    ports:
      - "127.0.0.1:8000:8000"
    volumes:
      - copilot_files:/var/copilot/files
      - copilot_logs:/var/copilot/logs
      - ./config:/app/config:ro
    tmpfs:
      - /tmp
    secrets:
      - app_pg_password
      - hmac_secret
      - camunda_worker_password
    networks: [edge, core, data, inference]
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/healthz', timeout=3).status == 200 else 1)"]
      interval: 15s
      timeout: 5s
      retries: 10
      start_period: 40s
    deploy:
      resources:
        limits:
          cpus: "1.0"
          memory: 800m
    logging: *default-logging

  copilot-worker:
    build:
      context: ./services
      target: worker
    image: copilot/worker:1.0.0
    <<: *hardening
    restart: unless-stopped
    read_only: true
    depends_on:
      postgres:
        condition: service_healthy
      camunda:
        condition: service_healthy
      ollama:
        condition: service_healthy
    environment:
      DB_HOST: postgres
      DB_NAME: copilot
      DB_USER: copilot_app
      DB_PASSWORD_FILE: /run/secrets/app_pg_password
      CAMUNDA_REST_URL: http://camunda:8080
      CAMUNDA_USER: copilot-worker
      CAMUNDA_PASSWORD_FILE: /run/secrets/camunda_worker_password
      OLLAMA_BASE_URL: http://ollama:11434
      LLM_ROUTES_FILE: /app/config/llm_routes.yaml
      LLM_CLOUD_ENABLED: "false"
      GPU_SEMAPHORE_SIZE: ${OLLAMA_NUM_PARALLEL:-1}
      WORKER_LONG_POLL_MS: "30000"
      WORKER_JOB_TIMEOUT_MS: "120000"
      WORKER_MAX_JOBS_IO: "8"
      WORKER_MAX_JOBS_GPU: ${OLLAMA_NUM_PARALLEL:-1}
      COPILOT_HOME: /var/copilot
      TZ: ${TZ:-Asia/Kolkata}
    volumes:
      - copilot_files:/var/copilot/files
      - copilot_logs:/var/copilot/logs
      - ./config:/app/config:ro
    tmpfs:
      - /tmp
    secrets:
      - app_pg_password
      - camunda_worker_password
    networks: [core, data, inference]
    healthcheck:
      test: ["CMD-SHELL", "test -n \"$$(find /tmp/worker.alive -mmin -1 2>/dev/null)\""]
      interval: 20s
      timeout: 5s
      retries: 6
      start_period: 40s
    deploy:
      resources:
        limits:
          cpus: "2.0"
          memory: 1536m
    logging: *default-logging

  ollama-pull:
    image: ollama/ollama:0.12.0
    profiles: ["init"]
    depends_on:
      ollama:
        condition: service_healthy
    environment:
      OLLAMA_HOST: ollama:11434
    entrypoint:
      - /bin/sh
      - -c
      - |
        set -e
        for m in qwen2.5:7b-instruct nomic-embed-text; do ollama pull "$$m"; done
        ollama run qwen2.5:7b-instruct "Reply with the single word ready." --keepalive 30m
    networks: [inference]
```

Run order: `docker compose up -d --build`, then once `docker compose --profile init run --rm ollama-pull` (needs the egress override for the download, section 4.2), then `docker compose ps` shows every service `healthy`.

### 4.2 Override files

`docker-compose.egress.yml` adds internet access only to the services that need it, and only for the time the operator keeps the file applied. It does not grant consent: the LLM gateway still refuses a cloud route without a consent record.

```yaml
networks:
  egress:
    driver: bridge

services:
  n8n:
    networks: [egress]
  copilot-worker:
    networks: [egress]
    environment:
      LLM_CLOUD_ENABLED: "true"
  clamav:
    networks: [egress]
    environment:
      CLAMAV_NO_FRESHCLAMD: "false"
  ollama:
    networks: [egress]
```

Apply with `docker compose -f docker-compose.yml -f docker-compose.egress.yml up -d`. For the one-time model download, apply it, run `ollama-pull`, then re-run `docker compose up -d` without the override to remove the route (the `ollama` service leaves the `egress` network).

`docker-compose.cpu.yml` removes the GPU reservation for hosts without an NVIDIA GPU and selects the CPU model profile:

```yaml
services:
  ollama:
    environment:
      OLLAMA_NUM_PARALLEL: "1"
      OLLAMA_MAX_LOADED_MODELS: "1"
      NVIDIA_VISIBLE_DEVICES: void
    deploy:
      resources:
        limits:
          cpus: "6.0"
          memory: 8g
        reservations:
          devices: !reset []
```

### 4.3 Environment and secrets

`.env` (no secrets):

```dotenv
COMPOSE_PROJECT_NAME=copilot
TZ=Asia/Kolkata
NOTES_DIR=D:/Notes/Copilot
OLLAMA_NUM_PARALLEL=1
OLLAMA_MAX_LOADED_MODELS=2
```

Secret files live in `./secrets/` with owner-only permissions and are listed in `.gitignore`. Generate them once (each file holds one value, no trailing text):

```bash
umask 077
mkdir -p secrets
for f in pg_superuser_password app_pg_password owner_pg_password n8n_pg_password camunda_admin_password camunda_worker_password; do
  openssl rand -base64 32 | tr -d '\n' > "secrets/$f.txt"
done
openssl rand -hex 32 | tr -d '\n' > secrets/n8n_encryption_key.txt
openssl rand -hex 32 | tr -d '\n' > secrets/hmac_secret.txt
```

```powershell
New-Item -ItemType Directory -Force secrets | Out-Null
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
foreach ($f in 'pg_superuser_password','app_pg_password','owner_pg_password','n8n_pg_password','camunda_admin_password','camunda_worker_password','n8n_encryption_key','hmac_secret') {
  $b = New-Object byte[] 32; $rng.GetBytes($b)
  [IO.File]::WriteAllText("secrets\$f.txt", [Convert]::ToBase64String($b))
}
```

Cloud API keys (`OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`) are never placed in `.env` or compose. When the user enables a cloud route, the key is added as a Docker secret file `secrets/<name>.txt` and listed under `copilot-worker.secrets` in the egress override; the gateway reads it from `/run/secrets/<name>` (FR-SEC-001).

### 4.4 Database bootstrap (`initdb/01-init.sh`)

```sh
#!/bin/sh
set -eu
APP_PW="$(cat /run/secrets/app_pg_password)"
OWNER_PW="$(cat /run/secrets/owner_pg_password)"
N8N_PW="$(cat /run/secrets/n8n_pg_password)"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<SQL
CREATE ROLE copilot_owner LOGIN PASSWORD '${OWNER_PW}' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE ROLE copilot_app   LOGIN PASSWORD '${APP_PW}'   NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE n8n           LOGIN PASSWORD '${N8N_PW}'   NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE copilot OWNER copilot_owner ENCODING 'UTF8';
CREATE DATABASE n8n     OWNER n8n           ENCODING 'UTF8';
SQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname copilot <<SQL
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
REVOKE ALL ON DATABASE copilot FROM PUBLIC;
GRANT CONNECT ON DATABASE copilot TO copilot_app;
GRANT USAGE ON SCHEMA public TO copilot_app;
ALTER DEFAULT PRIVILEGES FOR ROLE copilot_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO copilot_app;
ALTER DEFAULT PRIVILEGES FOR ROLE copilot_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO copilot_app;
SQL
```

Schema migrations (the tables in FRD section 6.6, with `ENABLE ROW LEVEL SECURITY` and the `app.user_id` policy on every table) run as `copilot_owner` through Alembic at API start; the runtime role `copilot_app` has no `BYPASSRLS` and cannot create tables, so a bug in application code cannot read across users. Each request runs `SET LOCAL app.user_id = '<uuid>'` inside its transaction.

### 4.5 Service images (`services/Dockerfile`)

```dockerfile
# syntax=docker/dockerfile:1.7
FROM python:3.11-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 tini \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --home /app --shell /usr/sbin/nologin copilot
WORKDIR /app
COPY requirements.lock /app/requirements.lock
RUN pip install --require-hashes -r /app/requirements.lock
COPY copilot /app/copilot

FROM base AS api
USER 10001:10001
EXPOSE 8000
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["uvicorn", "copilot.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--no-server-header"]

FROM base AS worker
USER 10001:10001
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "copilot.worker.main"]
```

`requirements.lock` is produced by `pip-compile --generate-hashes` so installs are reproducible. Python packages (with the versions in section 5): FastAPI, uvicorn, SQLAlchemy 2, psycopg 3, pgvector, httpx, PyMuPDF, python-docx, pydantic 2, jsonschema, PyYAML, prometheus-client. The worker writes `/tmp/worker.alive` every 10 s; the Compose health check treats a file older than one minute as unhealthy.

### 4.6 Local network routing, port allocations and security context

| Service | Container port | Host binding | Network(s) | Purpose and access rule |
| --- | --- | --- | --- | --- |
| camunda REST, Operate, Tasklist | 8080 | `127.0.0.1:8080` | edge, core, data | Engine REST API (`/v2`), BPMN deployment, Operate UI; basic authentication |
| camunda gRPC gateway | 26500 | `127.0.0.1:26500` | edge, core | Tooling and optional gRPC workers; basic authentication |
| camunda management | 9600 | none | core | Health and metrics, reachable only inside the project |
| n8n | 5678 | `127.0.0.1:5678` | edge, core, data | Webhook proxy `/hooks/*`, editor UI; owner account created on first start |
| copilot-api | 8000 | `127.0.0.1:8000` | edge, core, data, inference | REST (`/v1`), uploads, health `/healthz`, metrics `/metrics` |
| ollama | 11434 | `127.0.0.1:11434` | edge, inference | Model API; services call `http://ollama:11434`, the host loopback port is for `ollama pull` and debugging |
| postgres | 5432 | none (loopback `127.0.0.1:5432` only in the `debug` profile) | data | PostgreSQL 16 with pgvector |
| elasticsearch | 9200 | none | data | Camunda secondary storage |
| clamav | 3310 | none | data | Upload scan (`clamd`) |
| copilot-worker | none | none | core, data, inference | Camunda job workers; no listener |

| Security control | Setting | Applies to |
| --- | --- | --- |
| Loopback-only publishing | Every `ports` entry starts with `127.0.0.1:` | camunda, n8n, copilot-api, ollama |
| No outbound route by default | `edge` has `enable_ip_masquerade: "false"`; `core`, `data`, `inference` are `internal: true` | All services in the default profile |
| Non-root user | UID 10001 for api and worker; image defaults for postgres (postgres), n8n (node), camunda (UID 1001), elasticsearch (elasticsearch) | All except ollama and clamav, which run as root inside the container as their images require |
| Read-only root filesystem | `read_only: true` plus `tmpfs: /tmp` | copilot-api, copilot-worker |
| Capabilities | `cap_drop: [ALL]`; postgres and elasticsearch add back only CHOWN, DAC_OVERRIDE, FOWNER, SETGID, SETUID for data-directory setup | All except ollama and clamav |
| No privilege escalation | `no-new-privileges:true` | All services |
| Secrets | Docker secrets mounted at `/run/secrets`, `_FILE` variables | postgres, n8n, camunda, copilot-api, copilot-worker |
| n8n hardening | `N8N_BLOCK_ENV_ACCESS_IN_NODE`, diagnostics and templates off, payload limit 110 MB, execution data pruned after 168 h | n8n |
| Resource limits | `deploy.resources.limits` on every service (section 2.3) | All services |
| Authentication between services | HMAC-SHA256 `X-Signature` n8n to API; Camunda basic credentials for the worker user `copilot-worker` | n8n, copilot-api, copilot-worker |
| Log hygiene | json-file driver, 20 MB times 5 files; redaction in the application logger (FR-LOG-001) | All services |

### 4.7 Hardware and GPU access blueprint

**Goal:** give the Ollama container direct CUDA access so token generation runs on the GPU, and keep the models resident in VRAM.

**Windows 11 (Docker Desktop, WSL2 backend)**

1. Install the current NVIDIA Windows driver (version 535 or later, with WSL CUDA support). Do not install a Linux NVIDIA driver inside WSL: WSL2 uses the Windows driver.
2. Enable "Use the WSL 2 based engine" in Docker Desktop and turn on the Ubuntu distribution under Resources, WSL integration.
3. Create `%UserProfile%\.wslconfig`, then run `wsl --shutdown` and restart Docker Desktop:

```ini
[wsl2]
memory=14GB
processors=8
swap=4GB
localhostForwarding=true
[experimental]
autoMemoryReclaim=gradual
```

4. Verify the GPU is visible to containers:

```powershell
docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi
```

**Linux (Ubuntu 22.04 or later)**

```bash
# NVIDIA driver 535 or later is already installed (check with nvidia-smi)
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list | \
  sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' | \
  sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list
sudo apt-get update && sudo apt-get install -y nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker
docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi
```

**Compose GPU grant.** The `ollama` service requests one NVIDIA device through `deploy.resources.reservations.devices` with `capabilities: [gpu]` and sets `NVIDIA_VISIBLE_DEVICES=all` and `NVIDIA_DRIVER_CAPABILITIES=compute,utility`. With several GPUs, replace `count: 1` with `device_ids: ["0"]`.

**Inference tuning by hardware profile** (set `OLLAMA_NUM_PARALLEL` in `.env`; the worker GPU semaphore uses the same value):

| Profile | Hardware | Chat model (extractor and drafter) | Embedding model | `OLLAMA_NUM_PARALLEL` | `OLLAMA_MAX_LOADED_MODELS` | Approx. VRAM in use |
| --- | --- | --- | --- | --- | --- | --- |
| gpu-8gb | NVIDIA, 8 GB VRAM | `qwen2.5:7b-instruct` for both roles (Q4 quantisation, about 4.7 GB) | `nomic-embed-text` (about 0.3 GB) | 1 | 2 | 5.5 to 7.0 GB with an 8,192-token context and `q8_0` KV cache |
| gpu-12gb | NVIDIA, 12 GB or more | `qwen2.5:7b-instruct` extractor and `llama3.1:8b-instruct` drafter (as in the FRD routes) | `nomic-embed-text` | 2 | 3 | 9.5 to 11.5 GB |
| cpu | No GPU, 32 GB RAM, 6 or more cores | `qwen2.5:3b-instruct` for both roles | `nomic-embed-text` | 1 | 1 | 0 VRAM, 6 to 8 GB RAM |

On the gpu-8gb profile `config/llm_routes.yaml` maps `drafter.primary` to `ollama:qwen2.5:7b-instruct` so only one chat model is resident. Verify placement with `docker compose exec ollama ollama ps` (the PROCESSOR column must read `100% GPU`) and with `nvidia-smi --query-gpu=memory.used,memory.total --format=csv` while a draft runs. Expected token generation on a modern 8 GB card is 35 to 60 tokens per second for a 7B model, which keeps a 1,500-token draft under 45 s and inside the 90 s p95 resume budget (NFR-002); a profile that reads less than 15 tokens per second fails the acceptance check in section 4.9.

### 4.8 Executable BPMN profile and deployment

The diagrams in `bpmn_tobe/` are documentation-grade (`isExecutable="false"`, no task definitions). `scripts/prepare_bpmn.py` reads them and writes executable copies to `build/bpmn/`. Only the AI Platform processes execute in the engine. The Job Seeker processes stay documentation, because their user tasks are screens in the web app and the extension; their messages enter the engine through n8n.

| Transformation | Rule |
| --- | --- |
| Definitions | Add the `zeebe` and `modeler` namespaces, `modeler:executionPlatform="Camunda Cloud"` and `modeler:executionPlatformVersion="8.10.0"` |
| Process flag | `isExecutable="true"` for `Process_AIPlatform` in ToBe1, ToBe2, ToBe3a and ToBe3b; unchanged (`false`) for `Process_JobSeeker` |
| Service, business rule and send tasks | Add `zeebe:taskDefinition type="<job type>" retries="3"` from `config/bpmn_job_map.json`; send tasks that push to the client use `copilot.notify` with the header `channel` |
| Message start events | Add `zeebe:message` name equal to the message name (for example "Documents received"); no correlation key is needed for a start |
| Message catch events and event-based gateway branches | Add `zeebe:subscription correlationKey="=application_id"` (or the key in FRD section 5.4: `job_id`, `draft_id`, `resume_id`) |
| Timers | Keep the ISO durations P21D and P14D, but read them from the process variable `followup_wait` (`=followup_wait` and `=second_wait`) so user preferences apply (FR-ORCH-005) |
| Variables | Process variables hold IDs only (`user_id`, `job_id`, `application_id`, `profile_version`), never document text |

`config/bpmn_job_map.json` (job type per AI Platform element, from FRD section 6.3):

```json
{
  "AI_Extract": "copilot.extract",
  "AI_Build": "copilot.build-profile",
  "AI_Save": "copilot.save-profile",
  "AI_ExtractJD": "copilot.extract-jd",
  "AI_Compare": "copilot.compare",
  "AI_Check": "copilot.check-applied",
  "AI_Score": "copilot.score-fit",
  "AI_LearnJD": "copilot.learn",
  "AI_LearnSkip": "copilot.learn",
  "AI_Learn": "copilot.learn",
  "AI_LearnAns": "copilot.learn",
  "AI_LearnNR": "copilot.learn",
  "AI_LearnOut": "copilot.learn",
  "AI_Analyze": "copilot.layout-analyze",
  "AI_Layout": "copilot.layout-analyze",
  "AI_Map": "copilot.map-profile",
  "AI_Draft": "copilot.draft-resume",
  "AI_Improve": "copilot.draft-resume",
  "AI_Rule": "copilot.ats-score",
  "AI_SaveFinal": "copilot.save-resume",
  "AI_Classify": "copilot.classify-form",
  "AI_DraftAns": "copilot.draft-answers",
  "AI_Detect": "copilot.detect-submit",
  "AI_Log": "copilot.log-application",
  "AI_UpdateWd": "copilot.update-status",
  "AI_UpdateWd2": "copilot.update-status",
  "AI_UpdateNR": "copilot.update-status",
  "AI_UpdateReply": "copilot.update-status",
  "AI_Suggest": "copilot.suggest-prep",
  "AI_Notify": "copilot.notify",
  "AI_SendRem": "copilot.notify",
  "AI_SendDraft": "copilot.notify",
  "AI_SendStrong": "copilot.notify",
  "AI_SendPartial": "copilot.notify",
  "AI_SendPoor": "copilot.notify",
  "AI_SendResume": "copilot.notify",
  "AI_SendForm": "copilot.notify",
  "AI_SendCheck": "copilot.notify"
}
```

Deploy and check:

```bash
python scripts/prepare_bpmn.py --src bpmn_tobe --map config/bpmn_job_map.json --out build/bpmn
curl -fsS -u copilot-worker:"$(cat secrets/camunda_worker_password.txt)" \
  -F "resources=@build/bpmn/ToBe1_Profile_and_Fit_Check.bpmn" \
  -F "resources=@build/bpmn/ToBe2_Resume_Engine.bpmn" \
  -F "resources=@build/bpmn/ToBe3a_Fill_and_Submit.bpmn" \
  -F "resources=@build/bpmn/ToBe3b_Track_and_Follow_Up.bpmn" \
  http://localhost:8080/v2/deployments
```

### 4.9 Provisioning verification

`scripts/verify-images.sh` fails if any pinned tag does not exist, so a wrong tag is caught before the first `up`:

```bash
#!/bin/sh
set -eu
for img in \
  pgvector/pgvector:0.8.1-pg16 \
  docker.elastic.co/elasticsearch/elasticsearch:8.17.0 \
  camunda/camunda:8.10.0 \
  docker.n8n.io/n8nio/n8n:1.110.1 \
  ollama/ollama:0.12.0 \
  clamav/clamav:1.4 \
  python:3.11-slim-bookworm ; do
  docker manifest inspect "$img" >/dev/null 2>&1 || { echo "MISSING TAG: $img"; exit 1; }
  echo "ok $img"
done
docker compose config -q && echo "compose file valid"
```

`scripts/smoke.sh` checks the running stack:

| Check | Command or call | Pass condition |
| --- | --- | --- |
| All services healthy | `docker compose ps --format json` | Every service `healthy`; `ollama-pull` exited 0 |
| Engine topology | `curl -u copilot-worker:... http://localhost:8080/v2/topology` | One broker, partition 1 healthy |
| BPMN deployed | `GET /v2/process-definitions/search` | 4 AI Platform processes listed |
| n8n health | `curl http://localhost:5678/healthz` | HTTP 200 |
| API health and RLS | `GET /healthz`; SQL as `copilot_app` selecting another user's row | 200; zero rows |
| pgvector | `SELECT '[1,2,3]'::vector <=> '[1,2,4]'::vector` | Returns a number |
| GPU placement | `ollama ps` | `100% GPU` on the gpu profiles |
| Token rate | One 400-token generation through the gateway | At least 15 tokens per second |
| Egress block | `docker compose exec copilot-worker python -c "import urllib.request;urllib.request.urlopen('https://example.org',timeout=3)"` in the default profile | Raises a connection error |
| Idempotency | Two identical `POST /hooks/jobs` calls with one key | One `job` row |

## 5. Technology Stack & Framework Matrix

Versions are the production targets for provisioning on 28 Oct 2026. Each image is pinned to the exact tag in the Compose file and digest-locked after `scripts/verify-images.sh` passes (section 4.9). Resource figures are the container limits from section 2.3.

| Sub-system layer | Primary software and framework | Exact production target version | Technical purpose and hardware allocation |
| --- | --- | --- | --- |
| Container runtime | Docker Engine with Compose v2 (Docker Desktop on Windows 11 with WSL2 backend; Docker Engine on Ubuntu 22.04 or later) | Docker Engine 26.1 or later; Compose 2.27 or later (needed for `!reset`) | Runs the whole project; WSL2 limited to 14 GB RAM, 8 vCPU, 4 GB swap |
| GPU runtime | NVIDIA driver plus NVIDIA Container Toolkit (Linux) or Windows WSL CUDA driver | Driver 535 or later; Container Toolkit 1.16 or later; CUDA 12.4 base image for verification | Exposes the GPU to the Ollama container only; compute capability 7.5 or higher; 8 GB VRAM floor |
| BPMN process engine | Camunda 8 Self-Managed Orchestration Cluster (Zeebe engine, REST API, Operate, Tasklist in one image) | `camunda/camunda:8.10.0`; bundled JRE 21; Camunda Modeler 5.52.0 for authoring | State orchestration, timers, message correlation. 1 broker, 1 partition, replication factor 1. 1.8 GB RAM, 2 CPU, heap 512 MB to 1 GB. Confirm licence terms before production use (AD-07) |
| Engine secondary storage | Elasticsearch single node | `docker.elastic.co/elasticsearch/elasticsearch:8.17.0` | Operate and query indices. 1.5 GB RAM, 1.5 CPU, heap 768 MB, security off on an internal network |
| Workflow and webhook router | n8n (self-hosted, regular execution mode) | `docker.n8n.io/n8nio/n8n:1.110.1`; Node.js runtime as bundled in the image (Node.js 20 LTS line or later, confirmed with `node --version` in the image) | Signature check, idempotency, webhook to Camunda message, mailbox poll, notifier, note export (WF-01 to WF-12). 0.8 GB RAM, 1 CPU, heap 512 MB, concurrency limit 5 |
| Local LLM inference | Ollama | `ollama/ollama:0.12.0` | Chat and embedding inference. 3 GB host RAM, 4 CPU, GPU 5.5 to 11.5 GB VRAM by profile (section 4.7) |
| Chat models | Qwen2.5 7B Instruct (extractor, drafter on gpu-8gb), Llama 3.1 8B Instruct (drafter on gpu-12gb), Qwen2.5 3B Instruct (cpu profile) | `qwen2.5:7b-instruct`, `llama3.1:8b-instruct`, `qwen2.5:3b-instruct` (4-bit quantised builds from the Ollama library) | One resident chat model on 8 GB VRAM; context 8,192 tokens, `q8_0` KV cache, flash attention on |
| Embedding model | nomic-embed-text | `nomic-embed-text` (768 dimensions) | 0.3 GB VRAM, resident; batch 16 texts; about 400 ms per item or faster on GPU |
| Relational and vector store | PostgreSQL with pgvector | `pgvector/pgvector:0.8.1-pg16` (PostgreSQL 16, pgvector 0.8.1) | System of record, row-level security, HNSW cosine index, outbox, timers mirror. 1 GB RAM, 2 CPU; 20 GB volume |
| Upload scanner | ClamAV | `clamav/clamav:1.4` | Antivirus scan of uploads (VAL-01). 1.6 GB RAM, 1 CPU |
| Application runtime | Python | Python 3.11 (`python:3.11-slim-bookworm`) | API and worker images, non-root UID 10001 |
| API framework | FastAPI with Uvicorn, Pydantic | FastAPI 0.115, Uvicorn 0.32, Pydantic 2.9 | `/v1` REST, schema validation, 2 workers. 0.8 GB RAM, 1 CPU |
| Data access | SQLAlchemy, psycopg, pgvector client, Alembic | SQLAlchemy 2.0, psycopg 3.2, pgvector-python 0.3, Alembic 1.13 | Row-level security sessions, migrations as `copilot_owner` |
| Job workers | In-house async worker loop over HTTP (`copilot.worker`) using httpx | httpx 0.27, asyncio from Python 3.11 | Long-polling job activation for the `copilot.*` job types. 1.5 GB RAM, 2 CPU |
| Document processing | PyMuPDF, python-docx, Tesseract (optional OCR) | PyMuPDF 1.24, python-docx 1.1, Tesseract 5.3 (OCR off by default, D-03) | Positioned text blocks and layout features; memory peak of the worker |
| Validation and rules | jsonschema, PyYAML, deterministic rules engine | jsonschema 4.23, PyYAML 6.0 | Schema checks at every boundary, grounding validator, ATS and layout rules |
| Observability | JSONL structured logs, prometheus-client, Camunda and Postgres metrics | prometheus-client 0.21 | Local logs and metrics (FR-LOG-001, NFR-017); alert rules evaluated in WF-10 |
| Testing | pytest, Testcontainers, k6 | pytest 8.3, Testcontainers 4, k6 0.54 | Unit, integration, and the overload tests in section 6.5 |
| Browser client | Chrome extension (Manifest V3), web app | Manifest V3; Chrome 120 or later | S-01 to S-10 screens and the extension panel; no remote code |

## 6. Sub-System Communication Protocols & Concurrency Control

### 6.1 Synchronous and asynchronous boundary specification

Rule: anything the user waits on within 10 seconds is a synchronous REST call that returns 202 with an ID and no heavy work; anything that calls a model, parses a file or waits on a timer is an asynchronous Camunda job or a BPMN wait state, and its result comes back through a push or a GET.

| Boundary | Mode | Protocol and contract | Timeout and retry | Interfaces |
| --- | --- | --- | --- | --- |
| Client to n8n webhook | Synchronous | HTTP POST, JSON or multipart, `X-Signature`, `Idempotency-Key`; response 202 within 5 s | Client retries with the same key | INT-01, INT-05, INT-09, INT-11, INT-16, INT-18, INT-22, INT-23 |
| n8n to copilot-api | Synchronous | HTTP REST on `core` | 10 s timeout, 3 retries (2 s, 8 s, 30 s) | INT-01 to INT-03, INT-16 |
| n8n to Camunda | Synchronous | `POST /v2/messages/publication` with `messageName`, `correlationKey`, `variables` (IDs only), TTL 60 s | 5 s timeout; 3 retries; duplicates ignored by message ID | All message start and catch events |
| Camunda to worker | Asynchronous (pull) | Job activation by long polling: `POST /v2/jobs/activation` with `type`, `worker`, `timeout`, `maxJobsToActivate`, `requestTimeout`, `fetchVariable` | Poll holds the request open for `requestTimeout` 30 s; job lock `timeout` 120 s | All service and rule tasks (`copilot.*`) |
| Worker to Camunda | Synchronous | `POST /v2/jobs/{jobKey}/completion`, `/failure`, `/error` | 5 s; retried idempotently on the job key | Task results |
| Worker to Ollama | Synchronous inside a job, gated | HTTP `POST /api/chat`, `/api/embeddings`, non-streaming JSON | 60 s chat, 30 s re-rank, 20 s classify; one repair retry; route fallback (FRD 6.2) | INT-12 |
| Worker and API to PostgreSQL | Synchronous | psycopg pool, `SET LOCAL app.user_id` per transaction | 5 s statement timeout, 3 retries on serialisation failure | INT-04, INT-07, INT-10, INT-27 |
| Result delivery to client | Asynchronous push | Server-sent events or notification plus inbox GET | Held in the per-user inbox if the client is closed | INT-02, INT-08, INT-15, INT-19, INT-21, INT-24, INT-26 |
| Timers | Asynchronous (engine-owned) | BPMN timers P21D and P14D from `followup_wait` and `second_wait`; mirror row in `timer`; WF-10 catch-up cron every 5 min | Fire within 15 min of due time | INT-28 |
| Mailbox poll | Asynchronous, scheduled | n8n cron every 15 min, read-only mailbox API, at most 50 messages | Backoff on 429; stop on 401 | INT-25 |
| Posting fetch | Synchronous inside a job | One HTTPS GET, 15 s timeout, 2 tries, robots.txt honoured | Falls back to pasted text | INT-06 |

Camunda job worker settings (one pool per resource class, because the GPU and the CPU are limited differently):

| Pool | Job types | `maxJobsToActivate` per poll | Concurrent jobs | Job timeout | Poll `requestTimeout` |
| --- | --- | --- | --- | --- | --- |
| io | `copilot.extract` (parsing part), `copilot.build-profile`, `copilot.save-profile`, `copilot.check-applied`, `copilot.score-fit`, `copilot.log-application`, `copilot.update-status`, `copilot.learn`, `copilot.save-resume`, `copilot.detect-submit`, `copilot.notify` | 8 | 8 | 120 s | 30 s |
| gpu | `copilot.extract-jd`, `copilot.compare`, `copilot.layout-analyze` (LLM part), `copilot.map-profile`, `copilot.draft-resume`, `copilot.ats-score`, `copilot.classify-form`, `copilot.draft-answers`, `copilot.suggest-prep` | `GPU_SEMAPHORE_SIZE` (1 on gpu-8gb) | `GPU_SEMAPHORE_SIZE` | 120 s | 30 s |

Activation and completion calls follow this shape (REST, JSON):

```json
{
  "type": "copilot.compare",
  "worker": "copilot-worker-gpu-1",
  "timeout": 120000,
  "maxJobsToActivate": 1,
  "requestTimeout": 30000,
  "fetchVariable": ["job_id", "user_id", "profile_version"]
}
```

```json
{
  "retries": 2,
  "retryBackOff": 8000,
  "errorMessage": "model_timeout: route ollama:qwen2.5:7b-instruct after 60 s"
}
```

A technical failure uses `/failure` with a decreasing `retries` value (3, then 2, then 1, then incident). A business outcome that the BPMN models as a path, for example a closed posting, completes the job normally and returns the variable that the gateway reads (`band`, `already_applied`). No worker throws a BPMN error for a normal outcome.

### 6.2 Concurrency and overload protection layers

The GPU holds one or two inference streams. Every layer in front of it limits the load so the model never needs to be evicted and VRAM never overflows.

| Layer | Mechanism | Setting | What it prevents |
| --- | --- | --- | --- |
| 1 API per-user limit | Token bucket in `copilot-api` plus `PER_USER_MAX_INFLIGHT` | 30 requests per minute per user, burst 10; 2 in-flight heavy requests per user; 5 upload batches per hour *(proposed)* | One user flooding the queue; returns 429 with `Retry-After` |
| 2 n8n concurrency | `N8N_CONCURRENCY_PRODUCTION_LIMIT` and per-workflow "Execute once" on WF-08 and WF-10 | 5 production executions at once; webhook executions beyond the limit wait in n8n's queue | Many webhooks starting many Camunda instances at once |
| 3 Camunda activation | `maxJobsToActivate` and the job lock timeout per pool | gpu pool equals `GPU_SEMAPHORE_SIZE`; io pool 8 | Workers taking more GPU jobs than they can run; jobs stay in the engine, not in memory |
| 4 Worker GPU semaphore | `asyncio.Semaphore(GPU_SEMAPHORE_SIZE)` in `copilot.llm`, priority queue (interactive before batch) | Size equals `OLLAMA_NUM_PARALLEL` (1 on gpu-8gb, 2 on gpu-12gb) | More concurrent model calls than Ollama has slots |
| 5 Ollama queue | `OLLAMA_NUM_PARALLEL`, `OLLAMA_MAX_QUEUE=64`, `OLLAMA_MAX_LOADED_MODELS` | 1 or 2 parallel; queue 64; 2 loaded models | Out-of-memory on the GPU; a full queue returns 503 and the gateway retries after 2 s |
| 6 Batch chunking | Resume parsing and embedding loops run in chunks | Parse 1 document at a time per worker; embed 16 texts per call; re-embed at most 1 chunk per 2 s while interactive jobs wait | A large upload or a model change starving interactive fit checks |
| 7 Circuit breaker | Per route in `copilot.llm` | Opens after 5 failures in 60 s, stays open 30 s, then one probe call | A failing route absorbing retries and delaying fallbacks |
| 8 Back-pressure to the user | Queue depth gauge and task state `queued` | Above 50 queued tasks the API accepts the request with status `queued` and an estimated wait | Silent timeouts; the user sees "Taking longer than usual" |

GPU semaphore and priority admission (module `copilot.llm.gate`):

```python
import asyncio
import heapq
import itertools

class GpuGate:
    """Admits at most `size` model calls at once; interactive calls go before batch calls."""

    def __init__(self, size: int) -> None:
        self._free = size
        self._waiters: list[tuple[int, int, asyncio.Future]] = []
        self._order = itertools.count()
        self._lock = asyncio.Lock()

    async def acquire(self, priority: int) -> None:  # 0 interactive, 1 batch
        async with self._lock:
            if self._free > 0 and not self._waiters:
                self._free -= 1
                return
            fut = asyncio.get_running_loop().create_future()
            heapq.heappush(self._waiters, (priority, next(self._order), fut))
        await fut

    async def release(self) -> None:
        async with self._lock:
            while self._waiters:
                _, _, fut = heapq.heappop(self._waiters)
                if not fut.done():
                    fut.set_result(None)
                    return
            self._free += 1
```

Every `chat` and `embed` call runs `await gate.acquire(priority)` before the HTTP request and `await gate.release()` in a `finally` block. Batch work (profile extraction of an upload batch, re-embedding after a model change) uses priority 1 and releases the gate between chunks, so a fit check (priority 0) waits at most one chunk of 16 embeddings (under 7 s on the gpu-8gb profile).

### 6.3 Large-batch resume parsing and vector generation

| Workload | Trigger | Control | Limit |
| --- | --- | --- | --- |
| Resume batch (1 to 10 files) | `POST /v1/documents` through WF-01 | API validates and scans, then creates one `copilot.extract` job per document; the worker parses on the io pool (CPU) and sends text to the gpu pool one chunk at a time | At most 4 documents parsed at once (io pool memory); LLM extraction one document per GPU slot |
| Profile embedding | AI_Save | 16 items per call, one transaction per chunk, resumable by `item_id` | 40 items in under 20 s |
| Re-embed after a model change | Configuration change of `embedder.primary` | Background job, priority 1, rate 1 chunk per 2 s when interactive jobs wait, idle rate unthrottled | Old vectors stay queryable under their `embedding_model_id` until the new set is complete |
| JD requirement embedding | AI_Compare | 2 batches of 16 for up to 30 requirements | Under 1 s on GPU |
| Mailbox classification | WF-08 | At most 50 messages per poll, classified as one batch of 10 per call | Skipped when the GPU queue depth is above 8 |

### 6.4 Failure and recovery behaviour

| Failure | Detection | System response | User effect |
| --- | --- | --- | --- |
| Ollama container restarts or the model is evicted | Health check, HTTP 503, `ollama ps` shows no model | Gateway retries once after 2 s, then follows the route order (FRD 6.2) or queues the task; the model reloads on the next call (keep-alive 30 m) | One slower response |
| GPU out of memory | Ollama error `out of memory` in the response | Gate size is halved for 5 minutes, call retried once on the same route, then queued; alert raised | "Taking longer than usual" |
| Worker container killed mid-job | Job lock timeout (120 s) expires | Camunda reassigns the job; handlers are idempotent (job key, outbox) | None |
| PostgreSQL unavailable | Connection errors, health check | Workers fail jobs with backoff; the API returns 503 with `Retry-After`; clients keep their input | Retry prompt, no data loss |
| Camunda restarts | Health check, message publication error | n8n retries publication 3 times; state is recovered from the broker log; timers resume | None, a late reminder is fired once (EH-12) |
| n8n down | Health check | Clients retry with the same `Idempotency-Key`; Camunda keeps running; WF-10 catch-up runs on return | Short delay |
| Elasticsearch down | Health check | Camunda keeps processing; Operate queries pause until it returns | Operator view only |
| Disk above 85% | Host metric, Zeebe disk watermark (processing paused at 512 MB free) | Alert; uploads refused with `storage_low`; running instances unaffected | New uploads wait |

### 6.5 Overload and acceptance tests

These k6 and pytest scenarios run on the reference host (section 2.3). The stack passes only if every row passes.

| ID | Scenario | Load | Pass condition |
| --- | --- | --- | --- |
| OT-01 | Fit-check burst | 20 users each submit one JD within 10 s (gpu-8gb profile) | All 20 reports complete; p95 under 30 s for the first 5 and no task failed; GPU memory used stays under 7.5 GB; no Ollama OOM log line |
| OT-02 | Large resume batch | 10 resumes of 10 MB uploaded while 5 fit checks run | Fit checks keep p95 under 45 s; batch finishes without error; worker memory stays under 1.5 GB |
| OT-03 | Embedding storm | Change `embedder.primary` with 5,000 stored vectors while 3 fit checks run | Re-embed runs at the throttled rate; fit checks unaffected beyond one chunk wait; no mixed-model comparison occurs |
| OT-04 | Webhook flood | 200 identical POSTs with the same key and 200 with distinct keys at 50 per second | One instance for the same key; extra distinct requests return 429 or `queued`; n8n memory under 800 MB |
| OT-05 | Model kill | Stop the Ollama container during 10 running drafts | Tasks end in `queued` or complete on a fallback route; none lost; the service recovers within 60 s of restart |
| OT-06 | Worker crash | Kill the worker during 10 running jobs | Every job completes once after the 120 s lock expiry; no duplicate records |
| OT-07 | Timer catch-up | Stop the stack for 2 hours across 20 due timers | Each fires once within 15 min of recovery |
| OT-08 | Isolation under load | 2 users in parallel with seeded data | Zero cross-user rows in any response or log line |
