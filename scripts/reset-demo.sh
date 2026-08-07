#!/usr/bin/env bash
set -euo pipefail
curl -fsS -H 'Content-Type: application/json' -X POST "${TRACEDRILL_API_URL:-http://localhost:8001}/api/demo/reset"
echo
