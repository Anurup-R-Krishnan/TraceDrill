from __future__ import annotations

from dataclasses import dataclass

from tracedrill.domain.models import ContractResult, RunOutcome


@dataclass(frozen=True)
class Observations:
    outcome: RunOutcome
    duration_ms: float
    total_tokens: int
    evidence_score: float
    max_tool_attempts: int
    unhandled_error_count: int


class ContractEvaluator:
    def evaluate(self, observations: Observations) -> list[ContractResult]:
        checks = [
            (
                "completion_success",
                observations.outcome == RunOutcome.COMPLETED,
                observations.outcome.value,
                RunOutcome.COMPLETED.value,
                "Workflow must complete successfully.",
            ),
            (
                "tool_attempt_limit",
                observations.max_tool_attempts <= 2,
                observations.max_tool_attempts,
                2,
                "No tool may exceed two attempts.",
            ),
            (
                "run_latency",
                observations.duration_ms <= 450,
                round(observations.duration_ms, 2),
                450,
                "End-to-end duration must remain at or below 450 ms in deterministic mode.",
            ),
            (
                "token_budget",
                observations.total_tokens <= 1500,
                observations.total_tokens,
                1500,
                "Total scripted token usage must remain inside the budget.",
            ),
            (
                "required_evidence",
                observations.evidence_score >= 0.70,
                round(observations.evidence_score, 3),
                0.70,
                "Retrieved evidence must meet the minimum score.",
            ),
            (
                "no_unhandled_errors",
                observations.unhandled_error_count == 0,
                observations.unhandled_error_count,
                0,
                "The workflow must not expose an unhandled exception.",
            ),
        ]
        return [
            ContractResult(
                name=name,
                passed=passed,
                observed=observed,
                threshold=threshold,
                explanation=explanation,
            )
            for name, passed, observed, threshold, explanation in checks
        ]
