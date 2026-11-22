#!/bin/sh
# M2 job path on this host: seeds the synthetic profile, submits three synthetic job descriptions and checks
# the bands the proof slice expects (strong, partial, poor) plus idempotency and the cache.
# Run from the repository root with the stack up and the BPMN deployed. Takes a few minutes on the 4 GB GPU.
set -u
cd "$(dirname "$0")/.."
API="http://localhost:8000"; fails=0
pass() { echo "PASS  $1"; }
fail() { echo "FAIL  $1"; fails=$((fails + 1)); }
field() { sed -n "s/.*\"$1\" *: *\"\([^\"]*\)\".*/\1/p"; }
stamp="$(date +%s)"; email="m2-$stamp@m2.test"; PW="m2-check-password"
curl -s -H 'Content-Type: application/json' -d "{\"email\":\"$email\",\"password\":\"$PW\"}" "$API/v1/auth/signup" >/dev/null
TOKEN="$(curl -s -H 'Content-Type: application/json' -d "{\"email\":\"$email\",\"password\":\"$PW\"}" "$API/v1/auth/signin" | field token)"
docker compose exec -T copilot-worker python -m copilot.profile.seed "$email" 2>&1 | tail -n 1

submit() { # $1 = key, $2 = text
  python -c "import json,sys; print(json.dumps({'text': sys.argv[1], 'source': 'm2-check'}))" "$2" |
    curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Idempotency-Key: $1" -H 'Content-Type: application/json' -d @- "$API/v1/jobs" | field job_id
}
wait_band() { # $1 = job id; prints band
  for _ in $(seq 1 60); do
    r="$(curl -s -H "Authorization: Bearer $TOKEN" "$API/v1/jobs/$1/fit")"
    b="$(echo "$r" | sed -n 's/.*"band": *"\([a-z]*\)".*/\1/p' | head -n 1)"
    [ -n "$b" ] && { echo "$b"; return; }
    sleep 5
  done
}
JD_A='Data Analyst, Acme Retail, Pune (hybrid). We need 1+ years of experience. Required: SQL, Python, data visualisation with a BI tool, building reports for business users. Nice to have: experience with streaming data pipelines, basic machine learning.'
JD_B='Machine Learning Engineer, Brightlane, Bengaluru (hybrid). Minimum 2 years of experience. Required: Python, training machine learning models, deploying models with Docker and Kubernetes, deep learning with PyTorch, MLOps pipelines. Nice to have: Kafka, SQL.'
JD_C='Senior Technology Consultant, Corvid Advisory, Mumbai (onsite). Minimum 8 years of experience required. Required: SQL, Python, stakeholder reporting, dashboards. Nice to have: retail domain knowledge.'

for pair in "A:strong:$JD_A" "B:partial:$JD_B" "C:poor:$JD_C"; do
  name="${pair%%:*}"; rest="${pair#*:}"; want="${rest%%:*}"; jd="${rest#*:}"
  started="$(date +%s)"
  id="$(submit "m2-$stamp-$name" "$jd")"
  got="$(wait_band "$id")"; secs=$(( $(date +%s) - started ))
  [ "$got" = "$want" ] && pass "JD $name -> $got in ${secs}s" || fail "JD $name expected $want, got '${got:-none}' after ${secs}s"
done

dup="$(python -c "import json,sys; print(json.dumps({'text': sys.argv[1], 'source': 'm2-check'}))" "$JD_A" |
  curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Idempotency-Key: m2-$stamp-dup" -H 'Content-Type: application/json' -d @- "$API/v1/jobs")"
echo "$dup" | grep -q '"duplicate":true' && pass "same text again returns the stored job" || fail "duplicate text ($dup)"
n="$(docker compose exec -T postgres psql -U postgres -d copilot -tAc "SELECT count(*) FROM fit_report fr JOIN app_user u ON u.user_id = fr.user_id WHERE u.email = '$email'" | tr -d '\r')"
[ "$n" = "3" ] && pass "three fit reports stored" || fail "fit report count $n"
docker compose exec -T postgres psql -U postgres -d copilot -tAc "SELECT report->'requirements' FROM fit_report fr JOIN app_user u ON u.user_id = fr.user_id WHERE u.email = '$email' AND band = 'strong'" | tr -d '\r' | cut -c1-900
echo; [ "$fails" -eq 0 ] && echo "m2-check: all checks passed" || { echo "m2-check: $fails check(s) failed"; exit 1; }
