#!/bin/sh
# M2 web app: the bundle is served by the API and the API routes still win. The signup to fit-report flow
# itself is covered by m2-profile-check.sh (same endpoints the UI calls).
API="${API:-http://127.0.0.1:8000}"; fails=0
pass() { echo "PASS  $1"; }; fail() { echo "FAIL  $1"; fails=$((fails+1)); }
page="$(curl -s "$API/")"
echo "$page" | grep -q '<div id="root">' && pass "index page served at /" || fail "index page missing"
js="$(echo "$page" | sed -n 's/.*src="\(\/assets\/[^"]*\.js\)".*/\1/p')"
[ -n "$js" ] && [ "$(curl -s -o /dev/null -w '%{http_code}' "$API$js")" = 200 ] && pass "script bundle served ($js)" || fail "script bundle not served"
[ "$(curl -s "$API/healthz")" = '{"status":"ok"}' ] && pass "/healthz unchanged" || fail "/healthz shadowed"
[ "$(curl -s -o /dev/null -w '%{http_code}' "$API/v1/me")" = 401 ] && pass "/v1 routes still reach the API (401 without token)" || fail "/v1 shadowed"
echo; [ "$fails" -eq 0 ] && echo "m2-web-check: all checks passed" || { echo "m2-web-check: $fails failed"; exit 1; }
