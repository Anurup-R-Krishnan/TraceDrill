from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("TRACEDRILL_OTEL_EXPORTER", "none")
os.environ.setdefault("TRACEDRILL_DATABASE_URL", "sqlite:////tmp/tracedrill-pytest.db")
os.environ.setdefault("TRACEDRILL_MCP_URL", "http://127.0.0.1:9/mcp")
os.environ.setdefault("TRACEDRILL_MCP_EVIDENCE_POLL_ATTEMPTS", "1")
os.environ.setdefault("TRACEDRILL_MCP_EVIDENCE_POLL_DELAY_SECONDS", "0")


@pytest.fixture(autouse=True)
def clean_database():
    for suffix in ("", "-wal", "-shm"):
        path = Path("/tmp/tracedrill-pytest.db" + suffix)
        if path.exists():
            path.unlink()
    from tracedrill.api.dependencies import run_service

    run_service.repository.reset()
    yield
