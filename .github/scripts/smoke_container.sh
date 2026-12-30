#!/usr/bin/env bash
# Starts the image, signs in with the access code, and runs a real automation.
# Usage: smoke_container.sh IMAGE
set -euo pipefail

name=zqautonxg-smoke
code=ci-only-access-code
base=http://127.0.0.1:8000
jar=$(mktemp)

docker run --detach --name "$name" --publish 8000:8000 --env ZQ_ACCESS_CODE="$code" "$1"
trap 'docker logs "$name" || true; docker rm --force "$name" >/dev/null 2>&1 || true' EXIT

for attempt in {1..30}; do
  curl --fail --silent "$base/readyz" >/dev/null && break
  [ "$attempt" -lt 30 ] || { echo "The app did not become ready"; exit 1; }
  sleep 1
done

call() {
  curl --fail-with-body --silent --show-error --cookie "$jar" --cookie-jar "$jar" \
    --header "X-ZQ-Request: 1" --header "Content-Type: application/json" "$@"
}

curl --fail --silent "$base/" | grep -q "ZQAutoNXG"
curl --fail --silent "$base/version" >/dev/null
curl --fail --silent "$base/metrics" | grep -q zqautonxg_clock_running
[ "$(curl --silent --output /dev/null --write-out '%{http_code}' "$base/api/v1/workflows")" = 401 ]

call --data "{\"code\": \"$code\"}" "$base/api/v1/session" >/dev/null
flow=$(call --data '{"name": "Smoke test", "trigger": {"type": "manual", "config": {}}, "steps": [{"id": "s1", "type": "notify", "config": {"title": "Hello from CI"}}]}' \
  "$base/api/v1/workflows" | jq --exit-status --raw-output .id)
call --data '{}' "$base/api/v1/workflows/$flow/run" >/dev/null
for attempt in {1..20}; do
  call "$base/api/v1/inbox" | grep -q "Hello from CI" && { echo "A real automation ran."; exit 0; }
  sleep 0.5
done
echo "The automation did not run"
exit 1
