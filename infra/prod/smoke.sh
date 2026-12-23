#!/usr/bin/env bash
# Post-deploy smoke test: health, the public launch config, the public fee page, and one anonymous
# compare against seeded catalog data. Exits non-zero on any failure (deploy.sh then rolls back).
#   API_URL=https://api.aslitotal.example WEB_URL=https://aslitotal.example ./smoke.sh
set -euo pipefail
API_URL=${API_URL:?set API_URL}
WEB_URL=${WEB_URL:-}
PIN=${SMOKE_PINCODE:-560034}
fail() { echo "SMOKE FAIL: $*"; exit 1; }
j() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)"; }

curl -fsS --max-time 10 "$API_URL/v1/health" | j "d['status']" | grep -qx ok || fail health
curl -fsS --max-time 10 "$API_URL/v1/launch" | j "len(d['cities'])" | grep -qv '^0$' || fail launch

# Anonymous device session, a product search, then one compare.
token=$(curl -fsS --max-time 10 -X POST "$API_URL/v1/auth/device" -H 'content-type: application/json' \
  -d "{\"device_id\":\"smoke-check-$(date +%s)-$RANDOM\"}" | j "d['access_token']") || fail auth
auth=(-H "authorization: Bearer $token")
pid=$(curl -fsS --max-time 10 "${auth[@]}" "$API_URL/v1/catalog/search?q=milk&limit=1" | j "d['results'][0]['id']") || fail search
code=$(curl -sS -o /tmp/smoke-compare.json -w '%{http_code}' --max-time 20 "${auth[@]}" -X POST "$API_URL/v1/compare" \
  -H 'content-type: application/json' -d "{\"pincode\":\"$PIN\",\"items\":[{\"product_id\":\"$pid\",\"qty\":1}]}")
[ "$code" = 200 ] || fail "compare http $code: $(head -c 300 /tmp/smoke-compare.json)"
j "len(d['options'])" < /tmp/smoke-compare.json | grep -qv '^0$' || fail "compare returned no options"

if [ -n "$WEB_URL" ]; then
  curl -fsS --max-time 10 "$WEB_URL/" | grep -q "Not affiliated with any platform" || fail "web home"
fi
echo "smoke ok ($API_URL)"
