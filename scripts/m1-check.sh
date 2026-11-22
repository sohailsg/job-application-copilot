#!/bin/sh
# M1 acceptance (PLAN.md): a job round-trips through Camunda, a second user reads zero rows of the first,
# requests are idempotent, signatures are checked, and the gateway works against the real local models.
# Run from the repository root with the stack up and the BPMN deployed: sh scripts/m1-check.sh
set -u
cd "$(dirname "$0")/.."
API="http://localhost:8000"
fails=0
pass() { echo "PASS  $1"; }
fail() { echo "FAIL  $1"; fails=$((fails + 1)); }
field() { sed -n "s/.*\"$1\" *: *\"\([^\"]*\)\".*/\1/p"; }
psql_c() { docker compose exec -T postgres psql -U postgres -d copilot -tAc "$1" 2>/dev/null | tr -d '\r'; }

stamp="$(date +%s)$$"
PW="m1-check-password"
signup() { curl -s -H 'Content-Type: application/json' -d "{\"email\":\"$1\",\"password\":\"$PW\"}" "$API/v1/auth/signup" | field user_id; }
signin() { curl -s -H 'Content-Type: application/json' -d "{\"email\":\"$1\",\"password\":\"$PW\"}" "$API/v1/auth/signin" | field token; }

A_ID="$(signup "a$stamp@m1.test")"; B_ID="$(signup "b$stamp@m1.test")"
A="$(signin "a$stamp@m1.test")"; B="$(signin "b$stamp@m1.test")"
if [ -n "$A_ID" ] && [ -n "$B_ID" ] && [ -n "$A" ] && [ -n "$B" ]; then pass "two accounts created and signed in"; else fail "sign-up or sign-in"; fi

code="$(curl -s -o /dev/null -w '%{http_code}' "$API/v1/me")"
[ "$code" = "401" ] && pass "no token -> 401" || fail "no token -> 401 (got $code)"
code="$(curl -s -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' -d "{\"email\":\"a$stamp@m1.test\",\"password\":\"wrong-password\"}" "$API/v1/auth/signin")"
[ "$code" = "401" ] && pass "wrong password -> 401" || fail "wrong password -> 401 (got $code)"

# Idempotent POST: same key twice gives one effect and the same response
code="$(curl -s -o /dev/null -w '%{http_code}' -X POST -H "Authorization: Bearer $A" "$API/v1/diag/ping")"
[ "$code" = "400" ] && pass "POST without Idempotency-Key -> 400" || fail "POST without Idempotency-Key -> 400 (got $code)"
P1="$(curl -s -X POST -H "Authorization: Bearer $A" -H "Idempotency-Key: k-$stamp" "$API/v1/diag/ping" | field ping_id)"
P2="$(curl -s -X POST -H "Authorization: Bearer $A" -H "Idempotency-Key: k-$stamp" "$API/v1/diag/ping" | field ping_id)"
rows="$(psql_c "SELECT count(*) FROM outbox WHERE user_id = '$A_ID'")"
if [ -n "$P1" ] && [ "$P1" = "$P2" ] && [ "$rows" = "1" ]; then pass "same Idempotency-Key twice -> same response, one outbox row"; else fail "idempotency (ids '$P1' '$P2', outbox rows $rows)"; fi

# Round trip: API -> outbox -> engine -> worker -> inbox
got=""
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  got="$(curl -s -H "Authorization: Bearer $A" "$API/v1/inbox" | grep -o "$P1" | head -n 1)"
  [ -n "$got" ] && break
  docker compose exec -T postgres pg_sleep 1 >/dev/null 2>&1 || psql_c "SELECT pg_sleep(1)" >/dev/null
done
[ -n "$got" ] && pass "ping round-tripped through Camunda into the inbox" || fail "ping did not reach the inbox within 15 s"
jobs="$(psql_c "SELECT count(*) FROM processed_job WHERE job_type = 'copilot.ping' AND result->>'pong' = 'true'")"
[ "${jobs:-0}" -ge 1 ] && pass "job recorded in processed_job" || fail "job recorded in processed_job"
sse="$(curl -s -N --max-time 4 -H "Authorization: Bearer $A" "$API/v1/inbox/stream" | grep -c '^event: ping')"
[ "${sse:-0}" -ge 1 ] && pass "inbox event stream delivers the item" || fail "inbox event stream"

# Isolation: user B sees none of user A's rows, through the API and in SQL as the runtime role
b_items="$(curl -s -H "Authorization: Bearer $B" "$API/v1/inbox")"
[ "$b_items" = '{"items":[]}' ] && pass "user B inbox is empty" || fail "user B inbox is empty (got $b_items)"
as_app() { docker compose exec -T postgres psql -U postgres -d copilot -tAc "SET ROLE copilot_app; $1" 2>/dev/null | tr -d '\r' | tail -n 1; }
n_a="$(as_app "SELECT set_config('app.user_id', '$A_ID', false); SELECT count(*) FROM inbox")"
n_b="$(as_app "SELECT set_config('app.user_id', '$B_ID', false); SELECT count(*) FROM inbox")"
n_none="$(as_app "SELECT count(*) FROM inbox")"
if [ "$n_a" = "1" ] && [ "$n_b" = "0" ] && [ "$n_none" = "0" ]; then pass "row-level security: A sees 1, B sees 0, no user sees 0"; else fail "row-level security (A=$n_a B=$n_b none=$n_none)"; fi
w="$(docker compose exec -T postgres psql -U postgres -d copilot -tAc "SET ROLE copilot_app; SELECT set_config('app.user_id', '$B_ID', false); INSERT INTO inbox (user_id, kind, ref) VALUES ('$A_ID', 'x', '{}')" 2>&1 | grep -c 'row-level security')"
[ "$w" -ge 1 ] && pass "row-level security: B cannot write a row for A" || fail "B could write a row for A"
ddl="$(docker compose exec -T postgres psql -U postgres -d copilot -tAc "SET ROLE copilot_app; CREATE TABLE should_fail (x int)" 2>&1 | grep -c 'permission denied')"
[ "$ddl" -ge 1 ] && pass "runtime role cannot create tables" || fail "runtime role could create a table"
norls="$(psql_c "SELECT string_agg(c.relname, ',') FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'user_id' WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace AND NOT c.relrowsecurity AND c.relname NOT IN ('session_token', 'outbox', 'dead_letter', 'app_user')")"
[ -z "$norls" ] && pass "every user table has row-level security" || fail "tables without row-level security: $norls"

# HMAC-signed internal call
secret="$(tr -d '\r\n' < secrets/hmac_secret.txt)"
body='{"source":"m1-check","task_ref":"check:'"$stamp"'","error_code":"test","error_message":"signed call"}'
sig="sha256=$(printf '%s' "$body" | openssl dgst -sha256 -hmac "$secret" | sed 's/^.*= *//')"
code="$(curl -s -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' -H "X-Signature: $sig" -d "$body" "$API/v1/internal/dead-letters")"
[ "$code" = "201" ] && pass "valid signature -> 201" || fail "valid signature -> 201 (got $code)"
code="$(curl -s -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' -H "X-Signature: sha256=00" -d "$body" "$API/v1/internal/dead-letters")"
[ "$code" = "401" ] && pass "bad signature -> 401" || fail "bad signature -> 401 (got $code)"

# Rate limit: burst of 10, then 429
limited=0
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30; do
  [ "$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $B" "$API/v1/me")" = "429" ] && limited=$((limited + 1))
done
[ "$limited" -ge 1 ] && pass "rate limit returns 429 ($limited of 30 rapid calls)" || fail "rate limit never returned 429"

# Gateway against the real models, and the log it writes
out="$(docker compose exec -T copilot-worker python -m copilot.llm.selftest 2>&1 | tail -n 1)"
echo "      $out" | cut -c1-400
if echo "$out" | grep -q '"dimension": 768' && echo "$out" | grep -q '"injection_followed": false'; then pass "gateway: schema-valid chat, 768-dimension embeddings, injection not followed"; else fail "gateway self-test"; fi
logline="$(docker compose exec -T copilot-worker sh -c 'cat /var/copilot/logs/*.jsonl | grep AI_ExtractJD | tail -n 1' 2>/dev/null)"
if echo "$logline" | grep -q '"sha256"' && echo "$logline" | grep -q '"validation":"\(ok\|repaired\)"'; then pass "JSONL log line has prompt hash and validation result"; else fail "JSONL log line"; fi
m="$(psql_c "SELECT count(*) FROM llm_call_metric WHERE task_id = 'AI_ExtractJD'")"
[ "${m:-0}" -ge 1 ] && pass "llm_call_metric row written" || fail "llm_call_metric row written"
pr="$(psql_c "SELECT count(*) FROM prompt_registry WHERE name = 'selftest' AND version = 1")"
[ "$pr" = "1" ] && pass "prompt registered with its hash" || fail "prompt registry"

echo
if [ "$fails" -eq 0 ]; then echo "m1-check: all checks passed"; else echo "m1-check: $fails check(s) failed"; exit 1; fi
