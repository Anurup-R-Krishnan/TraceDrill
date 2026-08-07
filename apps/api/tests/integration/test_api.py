from __future__ import annotations

from fastapi.testclient import TestClient

from tracedrill.main import app


def create_run(client: TestClient, *, fault: str | None, policy: str, key: str) -> dict:
    faults = [{"type": fault}] if fault else []
    response = client.post(
        "/api/runs",
        json={
            "scenario_id": "support_refund_01",
            "seed": 42,
            "faults": faults,
            "policy_version": policy,
            "provider_mode": "scripted",
            "idempotency_key": key,
        },
    )
    assert response.status_code == 202, response.text
    run_id = response.json()["run_id"]
    detail = client.get(f"/api/runs/{run_id}")
    assert detail.status_code == 200
    return detail.json()


def test_healthy_vertical_slice():
    with TestClient(app) as client:
        run = create_run(client, fault=None, policy="v1", key="healthy-test-key")
    assert run["outcome"] == "completed"
    assert all(contract["passed"] for contract in run["contracts"])
    assert {operation["name"] for operation in run["operations"]} == {
        "scripted_model",
        "ticket_knowledge",
        "customer_lookup",
        "refund_policy",
        "notification",
    }
    assert run["trace_id"]


def test_timeout_breaks_then_v2_replay_recovers():
    with TestClient(app) as client:
        failed = create_run(client, fault="tool_timeout", policy="v1", key="timeout-test-key")
        assert failed["outcome"] == "failed"
        assert failed["max_tool_attempts"] == 3
        failed_contracts = {item["name"] for item in failed["contracts"] if not item["passed"]}
        assert {"completion_success", "tool_attempt_limit", "run_latency"} <= failed_contracts

        replay_response = client.post(
            f"/api/runs/{failed['run_id']}/replay",
            json={"policy_version": "v2", "idempotency_key": "timeout-replay-key"},
        )
        assert replay_response.status_code == 202
        replay = client.get(f"/api/runs/{replay_response.json()['run_id']}").json()
        assert replay["outcome"] == "completed"
        assert replay["recovery_count"] == 1
        assert replay["max_tool_attempts"] == 1
        assert all(item["passed"] for item in replay["contracts"])

        comparison = client.get(
            "/api/comparisons",
            params={"left": failed["run_id"], "right": replay["run_id"]},
        )
        assert comparison.status_code == 200
        body = comparison.json()
        assert body["attempt_delta"] == -2
        assert body["violation_delta"] < 0
        assert body["duration_delta_ms"] < 0


def test_all_six_fault_profiles_are_deterministic():
    expected = {
        "tool_timeout": ("failed", "completion_success"),
        "malformed_tool_result": ("failed", "completion_success"),
        "retrieval_corruption": ("completed", "required_evidence"),
        "retry_storm": ("failed", "tool_attempt_limit"),
        "token_budget_breach": ("completed", "token_budget"),
        "downstream_500": ("failed", "completion_success"),
    }
    with TestClient(app) as client:
        for index, (fault, (outcome, expected_violation)) in enumerate(expected.items()):
            run = create_run(
                client,
                fault=fault,
                policy="v1",
                key=f"fault-{index}-{fault}-key",
            )
            violations = {item["name"] for item in run["contracts"] if not item["passed"]}
            assert run["outcome"] == outcome
            assert expected_violation in violations


def test_idempotency_conflict_returns_existing_run():
    with TestClient(app) as client:
        payload = {
            "scenario_id": "support_refund_01",
            "seed": 42,
            "faults": [],
            "policy_version": "v1",
            "provider_mode": "scripted",
            "idempotency_key": "same-idempotency-key",
        }
        first = client.post("/api/runs", json=payload)
        second = client.post("/api/runs", json=payload)
    assert first.status_code == 202
    assert second.status_code == 409
    assert second.json()["detail"]["existing_run_id"] == first.json()["run_id"]


def test_run_exports_json_junit_and_sarif():
    with TestClient(app) as client:
        run = create_run(client, fault="tool_timeout", policy="v1", key="export-test-key")
        json_response = client.get(f"/api/runs/{run['run_id']}/export", params={"format": "json"})
        junit_response = client.get(f"/api/runs/{run['run_id']}/export", params={"format": "junit"})
        sarif_response = client.get(f"/api/runs/{run['run_id']}/export", params={"format": "sarif"})

    assert json_response.status_code == 200
    assert json_response.json()["run"]["run_id"] == run["run_id"]
    assert junit_response.status_code == 200
    assert "testsuite" in junit_response.text
    assert sarif_response.status_code == 200
    assert sarif_response.json()["version"] == "2.1.0"


def test_demo_story_runs_complete_judge_sequence():
    with TestClient(app) as client:
        response = client.post(
            "/api/demo/story",
            json={
                "fault": "tool_timeout",
                "seed": 42,
                "fault_policy": "v1",
                "fixed_policy": "v2",
                "investigate": False,
            },
        )
    assert response.status_code == 200, response.text
    story = response.json()
    assert story["status"] == "passed"
    assert all(story["checks"].values())
    assert story["baseline"]["outcome"] == "completed"
    assert story["fault"]["outcome"] == "failed"
    assert story["replay"]["outcome"] == "completed"
    assert story["replay"]["replay_of_run_id"] == story["fault"]["run_id"]
    assert story["comparison"]["attempt_delta"] == -2


def test_v3_recovers_every_supported_fault():
    faults = [
        "tool_timeout",
        "malformed_tool_result",
        "retrieval_corruption",
        "retry_storm",
        "token_budget_breach",
        "downstream_500",
    ]
    with TestClient(app) as client:
        for index, fault in enumerate(faults):
            run = create_run(
                client,
                fault=fault,
                policy="v3",
                key=f"hardened-{index}-{fault}-key",
            )
            assert run["outcome"] == "completed"
            assert run["recovery_count"] >= 1
            assert all(contract["passed"] for contract in run["contracts"])


def test_full_fault_certification_endpoint_passes():
    with TestClient(app) as client:
        response = client.post(
            "/api/certification",
            json={"seed": 42, "fault_policy": "v1", "hardened_policy": "v3"},
        )
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["status"] == "passed"
    assert report["baseline_passed"] is True
    assert report["totals"]["faults_tested"] == 6
    assert report["totals"]["detection_rate"] == 1.0
    assert report["totals"]["recovery_rate"] == 1.0
    assert report["totals"]["total_contract_violations_after"] == 0
    assert all(case["detected"] and case["recovered"] for case in report["cases"])
