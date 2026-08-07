#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

cp -n .env.example .env || true
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e 'apps/api[dev]'
(cd apps/web && npm install)

echo "Local dependencies installed."
echo "Terminal 1: source .venv/bin/activate && make api-dev"
echo "Terminal 2: make web-dev"
