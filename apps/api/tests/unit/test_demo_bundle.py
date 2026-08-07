from __future__ import annotations

import json

import pytest

from tracedrill.application.demo_service import DemoStoryService
from tracedrill.domain.demo_bundle import signoz_evidence_verified, write_demo_bundle
from tracedrill.domain.models import DemoStoryRequest


@pytest.mark.asyncio
async def test_demo_bundle_is_local_only_without_mcp(tmp_path):
    story = await DemoStoryService().execute(DemoStoryRequest(investigate=False))
    manifest = write_demo_bundle(story, tmp_path / "judge-demo")

    assert story.status == "passed"
    assert not signoz_evidence_verified(story)
    assert manifest["status"] == "local_gate_passed_signoz_pending"
    assert manifest["checks"]["local_gate_passed"] is True
    assert manifest["checks"]["signoz_trace_and_logs_verified"] is False
    assert (tmp_path / "judge-demo" / "index.html").exists()
    assert (tmp_path / "judge-demo" / "gate.json").exists()
    assert json.loads((tmp_path / "judge-demo" / "manifest.json").read_text())["files"]
