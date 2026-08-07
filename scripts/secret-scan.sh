#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

patterns='(sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|SIGNOZ-API-KEY:[[:space:]]*[A-Za-z0-9_-]{12,}|BEGIN (RSA|OPENSSH|EC) PRIVATE KEY)'
if grep -RInE --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=.venv --exclude='*.lock' "$patterns" .; then
  echo "Potential secret found." >&2
  exit 1
fi
echo "No obvious committed secrets found."
