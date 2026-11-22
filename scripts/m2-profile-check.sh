#!/bin/sh
# M2 profile half: upload the synthetic resume, review the draft, confirm it, then run a fit check against it.
# Run from the repository root with the stack up and the BPMN deployed.
set -u
cd "$(dirname "$0")/.."
API="http://localhost:8000"; fails=0
pass() { echo "PASS  $1"; }
fail() { echo "FAIL  $1"; fails=$((fails + 1)); }
field() { sed -n "s/.*\"$1\" *: *\"\([^\"]*\)\".*/\1/p"; }
stamp="$(date +%s)"; email="m2p-$stamp@m2.test"; PW="m2-check-password"
auth() { echo "Authorization: Bearer $TOKEN"; }
curl -s -H 'Content-Type: application/json' -d "{\"email\":\"$email\",\"password\":\"$PW\"}" "$API/v1/auth/signup" >/dev/null
TOKEN="$(curl -s -H 'Content-Type: application/json' -d "{\"email\":\"$email\",\"password\":\"$PW\"}" "$API/v1/auth/signin" | field token)"
PDF="../proof_slice/sample_resume_synthetic.pdf"
mkdir -p build
printf 'not a resume\000\001\002' > build/bad.bin
EICAR='X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*'  # piped, never written: Defender would quarantine a file

code="$(curl -s -o /dev/null -w '%{http_code}' -H "$(auth)" -H 'Idempotency-Key: bad-'$stamp -F "files=@build/bad.bin;filename=x.pdf" "$API/v1/documents")"
[ "$code" = "415" ] && pass "binary file named .pdf -> 415 (type checked by content)" || fail "bad type -> 415 (got $code)"
code="$(printf '%s' "$EICAR" | curl -s -o /dev/null -w '%{http_code}' -H "$(auth)" -H 'Idempotency-Key: virus-'$stamp -F "files=@-;filename=eicar.txt" "$API/v1/documents")"
[ "$code" = "422" ] && pass "EICAR test file -> 422 (virus scan)" || fail "EICAR -> 422 (got $code)"

up="$(curl -s -H "$(auth)" -H "Idempotency-Key: up-$stamp" -F "files=@$PDF" "$API/v1/documents")"
batch="$(echo "$up" | field batch_id)"
[ -n "$batch" ] && pass "resume accepted, batch $batch" || fail "upload ($up)"
up2="$(curl -s -H "$(auth)" -H "Idempotency-Key: up-$stamp" -F "files=@$PDF" "$API/v1/documents")"
[ "$(echo "$up2" | field batch_id)" = "$batch" ] && pass "same Idempotency-Key -> same batch" || fail "upload replay ($up2)"

draft=""
for _ in $(seq 1 60); do
  draft="$(curl -s -H "$(auth)" "$API/v1/inbox" | python -c "
import json,sys
for i in json.load(sys.stdin)['items']:
    if i['kind'] == 'draft_profile' and i['ref'].get('draft_id'): print(i['ref']['draft_id']); break")"
  [ -n "$draft" ] && break; sleep 3
done
[ -n "$draft" ] && pass "draft profile arrived in the inbox (draft $draft)" || { fail "no draft profile within 3 minutes"; echo "m2-profile-check: $fails failed"; exit 1; }
d="$(curl -s -H "$(auth)" "$API/v1/profile/draft?draft_id=$draft")"
echo "$d" | python -c "
import json,sys
d=json.load(sys.stdin); print('      draft: %d lines, years %s' % (len(d['items']), d['years_experience']))
for i in d['items'][:40]: print('       ', i['kind'], '|', (i['text'] or '')[:90])"
n="$(echo "$d" | python -c "import json,sys; print(len(json.load(sys.stdin)['items']))")"
[ "$n" -ge 8 ] && pass "draft has $n evidence lines" || fail "draft too small ($n lines)"
echo "$d" | grep -qi 'example.com\|9000000000' && fail "draft contains contact details" || pass "draft contains no email or phone"

curl -s -o /dev/null -w '' -X POST -H "$(auth)" -H "Idempotency-Key: conf-$stamp" -H 'Content-Type: application/json' -d "{\"draft_id\": $draft}" "$API/v1/profile/confirm"
for _ in $(seq 1 40); do
  st="$(curl -s -H "$(auth)" "$API/v1/profile/draft?draft_id=$draft" | field status)"
  [ "$st" = "confirmed" ] && break; sleep 3
done
[ "$st" = "confirmed" ] && pass "profile confirmed and embedded" || fail "profile not confirmed ($st)"
e="$(docker compose exec -T postgres psql -U postgres -d copilot -tAc "SELECT count(*) FROM profile_item_embedding e JOIN app_user u ON u.user_id = e.user_id WHERE u.email = '$email'" | tr -d '\r')"
[ "${e:-0}" -ge 8 ] && pass "$e embeddings stored" || fail "embeddings stored ($e)"

JD='Data Analyst, Acme Retail, Pune (hybrid). We need 1+ years of experience. Required: SQL, Python, data visualisation with a BI tool, building reports for business users. Nice to have: experience with streaming data pipelines, basic machine learning.'
id="$(python -c "import json,sys; print(json.dumps({'text': sys.argv[1]}))" "$JD" | curl -s -X POST -H "$(auth)" -H "Idempotency-Key: jd-$stamp" -H 'Content-Type: application/json' -d @- "$API/v1/jobs" | field job_id)"
band=""
for _ in $(seq 1 40); do
  band="$(curl -s -H "$(auth)" "$API/v1/jobs/$id/fit" | sed -n 's/.*"band": *"\([a-z]*\)".*/\1/p' | head -n 1)"; [ -n "$band" ] && break; sleep 3
done
echo "      fit band from the uploaded resume: ${band:-none}"
[ "$band" = "strong" ] || [ "$band" = "partial" ] && pass "fit report produced from the uploaded resume ($band)" || fail "fit report ($band)"
echo; [ "$fails" -eq 0 ] && echo "m2-profile-check: all checks passed" || { echo "m2-profile-check: $fails check(s) failed"; exit 1; }
