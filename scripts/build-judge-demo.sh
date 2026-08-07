#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE="${1:-local}"
OUTPUT="${TRACEDRILL_DEMO_OUTPUT:-$ROOT/artifacts/judge-demo}"
DATABASE="${TRACEDRILL_DEMO_DATABASE:-$ROOT/.tracedrill/judge-demo.db}"
PYTHON_BIN="${PYTHON:-python3}"

mkdir -p "$(dirname "$DATABASE")" "$OUTPUT"
rm -f "$DATABASE" "$DATABASE-wal" "$DATABASE-shm"

COMMON=(
  -m tracedrill.cli
  --database "$DATABASE"
)

case "$MODE" in
  local)
    export TRACEDRILL_OTEL_EXPORTER=none
    PYTHONPATH="$ROOT/apps/api/src" "$PYTHON_BIN" "${COMMON[@]}" \
      demo-bundle --fault tool_timeout --output "$OUTPUT"
    ;;
  live)
    export TRACEDRILL_OTEL_EXPORTER=otlp
    PYTHONPATH="$ROOT/apps/api/src" "$PYTHON_BIN" "${COMMON[@]}" --otel \
      demo-bundle --fault tool_timeout --investigate --require-signoz --output "$OUTPUT"
    PYTHONPATH="$ROOT/apps/api/src" "$PYTHON_BIN" "$ROOT/scripts/signoz-assets.py" verify \
      > "$OUTPUT/signoz-assets-verification.json"
    ;;
  *)
    echo "Usage: $0 [local|live]" >&2
    exit 2
    ;;
esac

printf '\nJudge evidence bundle: %s\n' "$OUTPUT/index.html"
