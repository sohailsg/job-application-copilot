#!/bin/sh
# Smoke test of the running stack (TDD 4.9). Run from the repository root: sh scripts/smoke.sh
# Checks that need application code from later milestones print SKIP. Exit status 1 if any check fails.
set -u
cd "$(dirname "$0")/.."

env_value() { sed -n "s/^$1=//p" .env | tr -d '\r' | tail -n 1; }
OLLAMA_PORT="$(env_value OLLAMA_HOST_PORT)"; OLLAMA_PORT="${OLLAMA_PORT:-11435}"
CHAT_MODEL="$(env_value CHAT_MODEL)"; CHAT_MODEL="${CHAT_MODEL:-qwen2.5:3b}"
MIN_TOKENS_PER_S="${MIN_TOKENS_PER_S:-15}"
CAM_PW="$(tr -d '\r\n' < secrets/camunda_worker_password.txt)"
CAM="http://localhost:8080"

fails=0
pass() { echo "PASS  $1"; }
fail() { echo "FAIL  $1"; fails=$((fails + 1)); }
skip() { echo "SKIP  $1"; }
check() { name="$1"; shift; if "$@" >/dev/null 2>&1; then pass "$name"; else fail "$name"; fi; }

# 1 All services healthy
states="$(docker compose ps --format '{{.Service}} {{.Health}}' | tr -d '\r')"
bad="$(echo "$states" | awk '$2 != "healthy" {print $1 "=" $2}' | tr '\n' ' ')"
if [ -n "$states" ] && [ -z "$bad" ]; then pass "all services healthy"; else fail "all services healthy ($bad)"; fi

# 2 Engine topology: one broker with a healthy partition
topology="$(curl -fsS -u "copilot-worker:$CAM_PW" "$CAM/v2/topology" 2>/dev/null || true)"
if echo "$topology" | grep -q '"health" *: *"healthy"'; then pass "engine topology"; else fail "engine topology"; fi

# 3 The four AI Platform processes are deployed
defs="$(curl -fsS -u "copilot-worker:$CAM_PW" -H 'Content-Type: application/json' -d '{}' \
        "$CAM/v2/process-definitions/search" 2>/dev/null || true)"
n="$(echo "$defs" | grep -o '"processDefinitionId" *: *"Copilot_ToBe[^"]*"' | sort -u | wc -l | tr -d ' ')"
if [ "$n" -ge 4 ]; then pass "BPMN deployed ($n processes)"; else fail "BPMN deployed ($n of 4 processes)"; fi

# 4 Engine API refuses anonymous calls
code="$(curl -s -o /dev/null -w '%{http_code}' "$CAM/v2/topology" || true)"
if [ "$code" = "401" ]; then pass "engine requires authentication"; else fail "engine requires authentication (HTTP $code)"; fi

# 5 n8n and API health
check "n8n health" curl -fsS http://localhost:5678/healthz
check "api health" curl -fsS http://localhost:8000/healthz

# 6 pgvector works
dist="$(docker compose exec -T postgres psql -U postgres -d copilot -tAc "SELECT '[1,2,3]'::vector <=> '[1,2,4]'::vector" 2>/dev/null | tr -d '\r')"
case "$dist" in ''|*[!0-9.e-]*) fail "pgvector distance query" ;; *) pass "pgvector distance query ($dist)" ;; esac

# 7 Runtime database role cannot bypass row-level security
rls="$(docker compose exec -T postgres psql -U postgres -d copilot -tAc "SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname='copilot_app'" 2>/dev/null | tr -d '\r')"
if [ "$rls" = "f" ]; then pass "copilot_app has no BYPASSRLS"; else fail "copilot_app has no BYPASSRLS"; fi
skip "cross-user row isolation (needs the M1 schema)"

# 8 Token rate and GPU placement
gen="$(curl -fsS "http://localhost:$OLLAMA_PORT/api/generate" \
        -d "{\"model\":\"$CHAT_MODEL\",\"prompt\":\"Write about 300 words on why tests matter.\",\"stream\":false,\"options\":{\"num_predict\":400}}" 2>/dev/null || true)"
count="$(echo "$gen" | sed -n 's/.*"eval_count":\([0-9]*\).*/\1/p')"
nanos="$(echo "$gen" | sed -n 's/.*"eval_duration":\([0-9]*\).*/\1/p')"
if [ -n "$count" ] && [ -n "$nanos" ] && [ "$nanos" -gt 0 ]; then
  rate="$(awk "BEGIN { printf \"%.1f\", $count / ($nanos / 1000000000) }")"
  if awk "BEGIN { exit !($rate >= $MIN_TOKENS_PER_S) }"; then pass "token rate $rate tokens/s"; else fail "token rate $rate tokens/s (minimum $MIN_TOKENS_PER_S)"; fi
else
  fail "token rate (no response from Ollama on port $OLLAMA_PORT)"
fi
ps_out="$(docker compose exec -T ollama ollama ps 2>/dev/null | tr -d '\r')"
if echo "$ps_out" | grep -q "100% GPU"; then pass "GPU placement 100% GPU"; else fail "GPU placement ($(echo "$ps_out" | tail -n 1))"; fi

# 9 No route to the internet in the default profile
# A plain TCP connect to a public address: an HTTP error page would still mean the internet is reachable.
for svc in copilot-worker copilot-api; do
  if docker compose exec -T "$svc" python -c "import socket;socket.create_connection(('1.1.1.1',443),5)" >/dev/null 2>&1; then
    fail "egress blocked from $svc (connected to 1.1.1.1:443)"
  else
    pass "egress blocked from $svc"
  fi
done
if docker compose exec -T n8n node -e "require('net').connect({host:'1.1.1.1',port:443,timeout:5000}).on('connect',()=>process.exit(0)).on('error',()=>process.exit(1)).on('timeout',()=>process.exit(1))" >/dev/null 2>&1; then
  fail "egress blocked from n8n (connected to 1.1.1.1:443)"
else
  pass "egress blocked from n8n"
fi
for svc in camunda ollama; do
  if docker compose exec -T "$svc" bash -c "exec 3<>/dev/tcp/1.1.1.1/443" >/dev/null 2>&1; then
    fail "egress blocked from $svc (connected to 1.1.1.1:443)"
  else
    pass "egress blocked from $svc"
  fi
done

# 10 Later milestones
skip "idempotent POST /hooks/jobs (needs WF-02, M2)"

echo
if [ "$fails" -eq 0 ]; then echo "smoke: all checks passed"; else echo "smoke: $fails check(s) failed"; exit 1; fi
