#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

fail=0
for command in docker foundryctl curl; do
  if ! command -v "$command" >/dev/null; then
    echo "MISSING: $command"
    fail=1
  fi
done

if [[ $fail -ne 0 ]]; then exit 1; fi

docker compose version
foundryctl --version || true

test -s casting.yaml && echo "OK: casting.yaml"
test -s casting.yaml.lock && echo "OK: casting.yaml.lock" || {
  echo "MISSING: casting.yaml.lock (run foundryctl forge -f casting.yaml)"
  fail=1
}

curl -fsS http://localhost:8080/api/v1/health >/dev/null 2>&1 \
  && echo "OK: SigNoz API/UI on :8080" \
  || { echo "NOT READY: SigNoz on :8080"; fail=1; }

curl -fsS http://localhost:8000/livez >/dev/null 2>&1 \
  && echo "OK: SigNoz MCP on :8000" \
  || { echo "NOT READY: SigNoz MCP on :8000"; fail=1; }

for port in 4317 4318; do
  if command -v ss >/dev/null && ss -ltn | grep -q ":${port} "; then
    echo "OK: OTLP port ${port} listening"
  else
    echo "CHECK: OTLP port ${port} was not confirmed with ss"
  fi
done

exit "$fail"
