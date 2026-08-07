from __future__ import annotations

from tracedrill.domain.models import Comparison, RunRecord


def compare_runs(left: RunRecord, right: RunRecord) -> Comparison:
    left_contracts = {item.name: item for item in left.contracts}
    right_contracts = {item.name: item for item in right.contracts}
    names = sorted(set(left_contracts) | set(right_contracts))
    changes: list[dict[str, object]] = []
    for name in names:
        before = left_contracts.get(name)
        after = right_contracts.get(name)
        changes.append(
            {
                "contract": name,
                "left_passed": before.passed if before else None,
                "right_passed": after.passed if after else None,
                "left_observed": before.observed if before else None,
                "right_observed": after.observed if after else None,
            }
        )

    duration_delta = None
    if left.duration_ms is not None and right.duration_ms is not None:
        duration_delta = round(right.duration_ms - left.duration_ms, 2)

    return Comparison(
        left_run_id=left.run_id,
        right_run_id=right.run_id,
        duration_delta_ms=duration_delta,
        token_delta=right.total_tokens - left.total_tokens,
        attempt_delta=right.max_tool_attempts - left.max_tool_attempts,
        violation_delta=sum(not item.passed for item in right.contracts)
        - sum(not item.passed for item in left.contracts),
        outcome_changed=left.outcome != right.outcome,
        recovery_delta=right.recovery_count - left.recovery_count,
        contract_changes=changes,
    )
