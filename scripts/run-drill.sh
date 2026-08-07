#!/usr/bin/env bash
set -euo pipefail

API_URL="${TRACEDRILL_API_URL:-http://localhost:8001}"

post_json() {
  curl -fsS -H 'Content-Type: application/json' -X POST "$1" -d "$2"
}

extract() {
  python3 -c "import json,sys; print(json.load(sys.stdin)$1)"
}

wait_for_run() {
  local run_id="$1"
  for _ in $(seq 1 80); do
    body="$(curl -fsS "$API_URL/api/runs/$run_id")"
    status="$(printf '%s' "$body" | extract "['status']")"
    if [[ "$status" == "completed" || "$status" == "failed" ]]; then
      printf '%s' "$body"
      return 0
    fi
    sleep 0.25
  done
  echo "Run $run_id did not finish" >&2
  return 1
}

uuid() { python3 -c 'import uuid; print(uuid.uuid4())'; }

echo "1/3 Healthy baseline"
healthy="$(post_json "$API_URL/api/runs" "{\"scenario_id\":\"support_refund_01\",\"seed\":42,\"faults\":[],\"policy_version\":\"v1\",\"provider_mode\":\"scripted\",\"idempotency_key\":\"$(uuid)\"}")"
healthy_id="$(printf '%s' "$healthy" | extract "['run_id']")"
wait_for_run "$healthy_id" | python3 -m json.tool

echo "2/3 Inject tool timeout under policy v1"
failed="$(post_json "$API_URL/api/runs" "{\"scenario_id\":\"support_refund_01\",\"seed\":42,\"faults\":[{\"type\":\"tool_timeout\"}],\"policy_version\":\"v1\",\"provider_mode\":\"scripted\",\"idempotency_key\":\"$(uuid)\"}")"
failed_id="$(printf '%s' "$failed" | extract "['run_id']")"
wait_for_run "$failed_id" | python3 -m json.tool

echo "3/3 Replay the same seed and fault under hardened policy v3"
replay="$(post_json "$API_URL/api/runs/$failed_id/replay" "{\"policy_version\":\"v3\",\"idempotency_key\":\"$(uuid)\"}")"
replay_id="$(printf '%s' "$replay" | extract "['run_id']")"
wait_for_run "$replay_id" | python3 -m json.tool

echo "Comparison"
curl -fsS "$API_URL/api/comparisons?left=$failed_id&right=$replay_id" | python3 -m json.tool
