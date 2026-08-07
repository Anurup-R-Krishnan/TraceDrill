#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

: "${TRACEDRILL_SIGNOZ_API_KEY:?Set TRACEDRILL_SIGNOZ_API_KEY in .env before live finalization.}"

./scripts/verify-foundry.sh

if [[ ! -x .venv/bin/python ]]; then
  ./scripts/setup-local.sh
fi

PYTHON="${PYTHON:-$ROOT/.venv/bin/python}"
export PYTHONPATH="$ROOT/apps/api/src"
export TRACEDRILL_OTEL_EXPORTER=otlp

"$PYTHON" scripts/signoz-assets.py inspect --output .tracedrill/signoz-capabilities.json
"$PYTHON" scripts/signoz-assets.py snapshot || true
"$PYTHON" scripts/signoz-assets.py guide --output artifacts/signoz-asset-creation.md
"$PYTHON" -m tracedrill.cli --otel --database .tracedrill/live-seed.db gate \
  --fault tool_timeout \
  --output artifacts/live-seed
sleep 6

if ! "$PYTHON" scripts/signoz-assets.py verify --output artifacts/signoz-verification.json; then
  cat >&2 <<'EOF'

SigNoz telemetry or required assets are incomplete.
Open artifacts/signoz-asset-creation.md, create/review the dashboards and alerts through your connected MCP client, then rerun this script.
EOF
  exit 2
fi

"$PYTHON" scripts/signoz-assets.py export
"$PYTHON" -m tracedrill.cli --database .tracedrill/certification.db certify --output artifacts/certification
"$PYTHON" -m tracedrill.cli --otel --database .tracedrill/live-certification.db certify-signoz \
  --require-alert-history \
  --output artifacts/live-signoz-certification
./scripts/build-judge-demo.sh live
"$PYTHON" scripts/evidence-manifest.py --allow-missing
"$PYTHON" scripts/submission-doctor.py
"$PYTHON" scripts/release-package.py

echo
echo "TraceDrill strict release completed. See release/release-manifest.json."
