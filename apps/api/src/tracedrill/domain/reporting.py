from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from tracedrill.domain.models import Comparison, RunRecord

SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"


def violation_count(run: RunRecord) -> int:
    return sum(not item.passed for item in run.contracts)


def run_payload(run: RunRecord) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "run": run.model_dump(mode="json"),
        "summary": {
            "passed": run.outcome == "completed" and violation_count(run) == 0,
            "violation_count": violation_count(run),
            "failed_contracts": [item.name for item in run.contracts if not item.passed],
        },
    }


def gate_payload(
    *,
    baseline: RunRecord,
    fault: RunRecord,
    replay: RunRecord,
    comparison: Comparison,
) -> dict[str, Any]:
    checks = {
        "baseline_passed": baseline.outcome == "completed" and violation_count(baseline) == 0,
        "fault_detected": fault.outcome == "failed" and violation_count(fault) > 0,
        "replay_recovered": replay.outcome == "completed" and violation_count(replay) == 0,
        "same_scenario": baseline.scenario_id == fault.scenario_id == replay.scenario_id,
        "same_seed": baseline.seed == fault.seed == replay.seed,
        "replay_linked": replay.replay_of_run_id == fault.run_id,
    }
    return {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "passed" if all(checks.values()) else "failed",
        "checks": checks,
        "baseline": run_payload(baseline),
        "fault": run_payload(fault),
        "replay": run_payload(replay),
        "comparison": comparison.model_dump(mode="json"),
    }


def run_junit_xml(run: RunRecord) -> str:
    suite = ET.Element(
        "testsuite",
        {
            "name": f"TraceDrill run {run.run_id}",
            "tests": str(len(run.contracts)),
            "failures": str(violation_count(run)),
            "errors": "0",
            "time": f"{(run.duration_ms or 0) / 1000:.6f}",
        },
    )
    for contract in run.contracts:
        case = ET.SubElement(
            suite,
            "testcase",
            {
                "classname": f"tracedrill.{run.scenario_id}",
                "name": contract.name,
                "time": "0",
            },
        )
        if not contract.passed:
            failure = ET.SubElement(
                case,
                "failure",
                {
                    "type": "ReliabilityContractViolation",
                    "message": contract.explanation,
                },
            )
            failure.text = json.dumps(
                {"observed": contract.observed, "threshold": contract.threshold},
                default=str,
                sort_keys=True,
            )
    system_out = ET.SubElement(suite, "system-out")
    system_out.text = json.dumps(run_payload(run), default=str, sort_keys=True)
    return ET.tostring(suite, encoding="unicode", xml_declaration=True)


def gate_junit_xml(payload: dict[str, Any]) -> str:
    checks = payload["checks"]
    failed = sum(not value for value in checks.values())
    suite = ET.Element(
        "testsuite",
        {
            "name": "TraceDrill reliability gate",
            "tests": str(len(checks)),
            "failures": str(failed),
            "errors": "0",
        },
    )
    messages = {
        "baseline_passed": "Healthy baseline must complete with zero contract violations.",
        "fault_detected": "Injected fault must fail and trigger at least one reliability contract.",
        "replay_recovered": "Fixed replay must complete with zero contract violations.",
        "same_scenario": "Baseline, fault and replay must use the same scenario.",
        "same_seed": "Baseline, fault and replay must use the same deterministic seed.",
        "replay_linked": "Replay must link back to the failed run.",
    }
    for name, passed in checks.items():
        case = ET.SubElement(suite, "testcase", {"classname": "tracedrill.gate", "name": name})
        if not passed:
            failure = ET.SubElement(
                case,
                "failure",
                {"type": "ReliabilityGateFailure", "message": messages[name]},
            )
            failure.text = messages[name]
    system_out = ET.SubElement(suite, "system-out")
    system_out.text = json.dumps(payload, default=str, sort_keys=True)
    return ET.tostring(suite, encoding="unicode", xml_declaration=True)


def _sarif_rule(contract_name: str) -> dict[str, Any]:
    return {
        "id": contract_name,
        "name": contract_name,
        "shortDescription": {"text": f"TraceDrill contract: {contract_name}"},
        "helpUri": "https://github.com/SigNoz/signoz",
        "defaultConfiguration": {"level": "error"},
    }


def run_sarif(run: RunRecord, *, expected_fault: bool = False) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    for contract in run.contracts:
        if contract.passed:
            continue
        results.append(
            {
                "ruleId": contract.name,
                "level": "warning" if expected_fault else "error",
                "message": {
                    "text": (
                        f"{contract.explanation} Observed={contract.observed!r}; "
                        f"threshold={contract.threshold!r}."
                    )
                },
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": f"tracedrill://runs/{run.run_id}"}
                        }
                    }
                ],
                "properties": {
                    "run_id": run.run_id,
                    "scenario_id": run.scenario_id,
                    "trace_id": run.trace_id,
                    "policy_version": run.policy_version,
                    "expected_fault": expected_fault,
                },
            }
        )
    return {
        "$schema": SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "TraceDrill",
                        "semanticVersion": "0.6.0",
                        "informationUri": "https://www.wemakedevs.org/hackathons/signoz",
                        "rules": [_sarif_rule(item.name) for item in run.contracts],
                    }
                },
                "results": results,
            }
        ],
    }


def gate_sarif(payload: dict[str, Any]) -> dict[str, Any]:
    fault = RunRecord.model_validate(payload["fault"]["run"])
    replay = RunRecord.model_validate(payload["replay"]["run"])
    fault_report = run_sarif(fault, expected_fault=True)
    replay_report = run_sarif(replay, expected_fault=False)
    rules = fault_report["runs"][0]["tool"]["driver"]["rules"]
    existing = {item["id"] for item in rules}
    for rule in replay_report["runs"][0]["tool"]["driver"]["rules"]:
        if rule["id"] not in existing:
            rules.append(rule)
    return {
        "$schema": SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "TraceDrill Reliability Gate",
                        "semanticVersion": "0.6.0",
                        "informationUri": "https://www.wemakedevs.org/hackathons/signoz",
                        "rules": rules,
                    }
                },
                "results": (
                    fault_report["runs"][0]["results"]
                    + replay_report["runs"][0]["results"]
                ),
                "properties": {"gate_status": payload["status"], "checks": payload["checks"]},
            }
        ],
    }


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str, sort_keys=True) + "\n")


def write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if value.endswith("\n") else value + "\n")
