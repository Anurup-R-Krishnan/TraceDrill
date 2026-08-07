from tracedrill.domain.contracts import ContractEvaluator, Observations
from tracedrill.domain.models import RunOutcome


def test_all_contracts_pass_for_healthy_observations():
    results = ContractEvaluator().evaluate(
        Observations(
            outcome=RunOutcome.COMPLETED,
            duration_ms=100,
            total_tokens=500,
            evidence_score=0.9,
            max_tool_attempts=1,
            unhandled_error_count=0,
        )
    )
    assert all(result.passed for result in results)


def test_expected_contracts_fail_for_timeout_run():
    results = ContractEvaluator().evaluate(
        Observations(
            outcome=RunOutcome.FAILED,
            duration_ms=700,
            total_tokens=250,
            evidence_score=0.9,
            max_tool_attempts=3,
            unhandled_error_count=0,
        )
    )
    failed = {result.name for result in results if not result.passed}
    assert failed == {"completion_success", "tool_attempt_limit", "run_latency"}
