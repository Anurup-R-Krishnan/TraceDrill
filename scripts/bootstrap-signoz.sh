#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

command -v docker >/dev/null || { echo "Docker Engine is required." >&2; exit 1; }
docker compose version >/dev/null || { echo "Docker Compose v2 is required." >&2; exit 1; }

if ! command -v foundryctl >/dev/null; then
  echo "Installing foundryctl with the current official installer..."
  curl -fsSL https://signoz.io/foundry.sh | bash
  export PATH="$HOME/.local/bin:$PATH"
fi

command -v foundryctl >/dev/null || {
  echo "foundryctl is still not on PATH. Reopen the shell or add its install directory to PATH." >&2
  exit 1
}

echo "Validating host prerequisites..."
foundryctl gauge -f casting.yaml

echo "Rendering Foundry deployment and generating casting.yaml.lock..."
foundryctl forge -f casting.yaml

test -s casting.yaml.lock || {
  echo "Foundry did not generate casting.yaml.lock. Stop and inspect the forge output." >&2
  exit 1
}

echo "Starting SigNoz and the MCP service..."
foundryctl cast -f casting.yaml

"$ROOT/scripts/verify-foundry.sh"

echo
echo "Foundry setup complete. Commit casting.yaml and casting.yaml.lock together."
echo "Next: create a SigNoz service account/API key and place it in .env as TRACEDRILL_SIGNOZ_API_KEY."
