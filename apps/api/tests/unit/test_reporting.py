from __future__ import annotations

import json
from xml.etree import ElementTree as ET

from tracedrill.domain.models import ContractResult, RunOutcome, RunRecord
from tracedrill.domain.reporting import gate_junit_xml, gate_payload, gate_sarif, run_junit_xml, run_sarif
from tracedrill.domain.comparison import compare_runs


def make_run(run_id: str, *, passed: bool, replay_of: str | None = None) -> RunRecord:
    return RunRecord(
        run_id=run_id,
        scenario_id="support_refund_01",
        seed=42,
        faults=[],
        policy_version="v2" if replay_of else "v1",
        provider_mode="scripted",
        idempotency_key=f"key-{run_id}",
        outcome=RunOutcome.COMPLETED if passed else RunOutcome.FAILED,
        status="completed" if passed else "failed",
        duration_ms=100 if passed else 700,
        replay_of_run_id=replay_of,
        contracts=[
            ContractResult(
                name="completion_success",
                passed=passed,
                observed="completed" if passed else "failed",
                threshold="completed",
                explanation="Workflow must complete.",
            )
        ],
    )


def test_run_junit_and_sarif_are_machine_readable():
    run = make_run("run_failed", passed=False)
    root = ET.fromstring(run_junit_xml(run))
    assert root.attrib["failures"] == "1"
    sarif = run_sarif(run)
    assert sarif["version"] == "2.1.0"
    assert sarif["runs"][0]["results"][0]["ruleId"] == "completion_success"
    json.dumps(sarif)


def test_gate_reports_expected_failure_as_warning_and_replay_as_clean():
    baseline = make_run("baseline", passed=True)
    fault = make_run("fault", passed=False)
    replay = make_run("replay", passed=True, replay_of="fault")
    payload = gate_payload(
        baseline=baseline,
        fault=fault,
        replay=replay,
        comparison=compare_runs(fault, replay),
    )
    assert payload["status"] == "passed"
    root = ET.fromstring(gate_junit_xml(payload))
    assert root.attrib["failures"] == "0"
    sarif = gate_sarif(payload)
    results = sarif["runs"][0]["results"]
    assert len(results) == 1
    assert results[0]["level"] == "warning"
