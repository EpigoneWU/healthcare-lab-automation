#!/usr/bin/env bash
# Only run against the disposable CI database.
set -euo pipefail
if [[ "${GITHUB_ACTIONS:-}" != true || "${COMPOSE_PROJECT_NAME:-}" != lab_ci_* ]]; then
  echo "This test requires a disposable GitHub Actions Compose project." >&2
  exit 1
fi
base="http://127.0.0.1:${LAB_PORT:-8000}"
auth=(-H "Authorization: Bearer ${LAB_ACCESS_TOKEN:?}")
curl -fsS "$base/ready" >/dev/null
html=$(curl -fsS "$base/")
asset=$(printf '%s' "$html" | grep -oE '/assets/[^"]+\.js' | head -1)
test -n "$asset"
curl -fsS "$base$asset" >/dev/null
test "$(curl -sS -o /dev/null -w '%{http_code}' "$base/api/records")" = 401
curl -fsS "${auth[@]}" -F file=@data/synthetic_lab_results.csv "$base/api/upload" |
  python3 -c 'import json,sys; r=json.load(sys.stdin); assert (r["imported"],r["invalid"]) == (8,5)'
docker compose up -d --force-recreate --no-deps --wait --wait-timeout 120 web
curl -fsS "${auth[@]}" "$base/api/summary" |
  python3 -c 'import json,sys; r=json.load(sys.stdin); assert (r["total_records"],r["invalid_records"]) == (8,5)'
curl -fsS "${auth[@]}" -F file=@data/synthetic_lab_results.csv "$base/api/upload" |
  python3 -c 'import json,sys; r=json.load(sys.stdin); assert r["skipped_duplicates"] == 8'
curl -fsS "${auth[@]}" -F file=@data/synthetic_observations.json "$base/api/fhir/import" |
  python3 -c 'import json,sys; r=json.load(sys.stdin); assert (r["imported"],r["invalid"]) == (2,0)'
curl -fsS "${auth[@]}" "$base/api/fhir/export" |
  python3 -c 'import json,sys; b=json.load(sys.stdin); assert b["resourceType"]=="Bundle" and len(b["entry"])==5'
