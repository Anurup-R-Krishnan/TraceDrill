from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone

from opentelemetry.trace import Status, StatusCode

from tracedrill.agent.support_agent import SupportAgent
from tracedrill.domain.comparison import compare_runs
from tracedrill.domain.contracts import ContractEvaluator, Observations
from tracedrill.domain.faults import FaultPlan
from tracedrill.domain.models import (
    Comparison,
    RunAccepted,
    RunCreate,
    RunOutcome,
    RunRecord,
    RunStatus,
)
from tracedrill.infrastructure.repositories import RunRepository
from tracedrill.observability.logging import get_logger, log_event
from tracedrill.observability.metrics import get_instruments
from tracedrill.observability.spans import current_trace_id, operation_span
from tracedrill.settings import get_settings

logger = get_logger(__name__)


class RunService:
    def __init__(self, repository: RunRepository | None = None) -> None:
        self.repository = repository or RunRepository()
        self.agent = SupportAgent()
        self.contracts = ContractEvaluator()

    def create(self, request: RunCreate, *, replay_of: RunRecord | None = None) -> RunRecord:
        run_id = f"run_{uuid.uuid4().hex[:16]}"
        run = RunRecord(
            run_id=run_id,
            scenario_id=request.scenario_id,
            seed=request.seed,
            faults=request.faults,
            policy_version=request.policy_version,
            provider_mode=request.provider_mode,
            idempotency_key=request.idempotency_key,
            baseline_run_id=(replay_of.baseline_run_id or replay_of.run_id) if replay_of else None,
            replay_of_run_id=replay_of.run_id if replay_of else None,
        )
        return self.repository.create(run)

    async def execute(self, run_id: str) -> RunRecord:
        run = self.require(run_id)
        run.status = RunStatus.RUNNING
        run.started_at = datetime.now(timezone.utc)
        self.repository.save(run)
        started = time.perf_counter()
        metrics = get_instruments()
        fault_plan = FaultPlan.from_configs(run.faults)

        attributes = {
            "gen_ai.operation.name": "invoke_workflow",
            "gen_ai.workflow.name": "support_ticket_resolution",
            "tracedrill.run.id": run.run_id,
            "tracedrill.scenario.id": run.scenario_id,
            "tracedrill.policy.version": run.policy_version,
            "tracedrill.fault.type": fault_plan.primary_type(),
            "tracedrill.fault.enabled": bool(run.faults),
            "tracedrill.replay.id": run.replay_of_run_id or "none",
        }

        try:
            with operation_span("invoke_workflow support_ticket_resolution", attributes=attributes) as workflow_span:
                run.trace_id = current_trace_id()
                execution = await self.agent.execute(
                    run_id=run.run_id,
                    scenario_id=run.scenario_id,
                    seed=run.seed,
                    policy_version=run.policy_version,
                    faults=fault_plan,
                )
                run.duration_ms = (time.perf_counter() - started) * 1000
                observations = Observations(
                    outcome=execution.outcome,
                    duration_ms=run.duration_ms,
                    total_tokens=execution.total_tokens,
                    evidence_score=execution.evidence_score,
                    max_tool_attempts=execution.max_tool_attempts,
                    unhandled_error_count=execution.unhandled_error_count,
                )
                with operation_span(
                    "evaluate_contracts",
                    attributes={
                        "tracedrill.run.id": run.run_id,
                        "tracedrill.contract.count": 6,
                    },
                ) as contract_span:
                    results = self.contracts.evaluate(observations)
                    violations = [result for result in results if not result.passed]
                    contract_span.set_attribute("tracedrill.contract.violated_count", len(violations))
                    for result in violations:
                        contract_span.add_event(
                            "tracedrill.contract.violation",
                            {
                                "tracedrill.contract.name": result.name,
                                "tracedrill.contract.violated": True,
                            },
                        )
                        metrics.contract_violations.add(
                            1,
                            {
                                "contract_name": result.name,
                                "scenario": run.scenario_id,
                                "fault_type": fault_plan.primary_type(),
                            },
                        )

                run.operations = execution.operations
                run.contracts = results
                run.total_tokens = execution.total_tokens
                run.evidence_score = execution.evidence_score
                run.max_tool_attempts = execution.max_tool_attempts
                run.unhandled_error_count = execution.unhandled_error_count
                run.recovery_count = execution.recovery_count
                run.outcome = execution.outcome
                run.summary = execution.summary
                run.status = RunStatus.COMPLETED if execution.outcome == RunOutcome.COMPLETED else RunStatus.FAILED
                run.completed_at = datetime.now(timezone.utc)
                run.signoz_trace_url = self._trace_url(run.trace_id)

                workflow_span.set_attribute("tracedrill.outcome", execution.outcome.value)
                workflow_span.set_attribute("tracedrill.contract.violated_count", len(violations))
                workflow_span.set_attribute("tracedrill.run.duration_ms", run.duration_ms)
                if execution.outcome == RunOutcome.FAILED:
                    workflow_span.set_status(Status(StatusCode.ERROR, "workflow outcome failed"))

            metrics.run_duration.record(
                run.duration_ms / 1000,
                {
                    "scenario": run.scenario_id,
                    "outcome": run.outcome.value,
                    "policy_version": run.policy_version,
                },
            )
            metrics.run_count.add(
                1,
                {
                    "scenario": run.scenario_id,
                    "outcome": run.outcome.value,
                    "fault_type": fault_plan.primary_type(),
                },
            )
            metrics.evidence_score.record(
                run.evidence_score,
                {
                    "scenario": run.scenario_id,
                    "result_bucket": "high" if run.evidence_score >= 0.70 else "low",
                },
            )
            log_event(
                logger,
                logging.INFO if run.outcome == RunOutcome.COMPLETED else logging.ERROR,
                "run_completed",
                run.summary,
                run_id=run.run_id,
                scenario_id=run.scenario_id,
                policy_version=run.policy_version,
                fault_type=fault_plan.primary_type(),
                outcome=run.outcome.value,
                contract_violations=sum(not result.passed for result in run.contracts),
                trace_id=run.trace_id,
            )
        except Exception as exc:
            run.status = RunStatus.FAILED
            run.outcome = RunOutcome.FAILED
            run.error = f"{type(exc).__name__}: {str(exc)[:180]}"
            run.summary = "Run orchestration failed before producing a normal agent result."
            run.completed_at = datetime.now(timezone.utc)
            run.duration_ms = (time.perf_counter() - started) * 1000
            log_event(
                logger,
                logging.ERROR,
                "run_orchestration_failed",
                run.summary,
                run_id=run.run_id,
                error_type=type(exc).__name__,
            )
        self.repository.save(run)
        return run

    def replay_request(self, original: RunRecord, policy_version: str, idempotency_key: str) -> RunCreate:
        return RunCreate(
            scenario_id=original.scenario_id,
            seed=original.seed,
            faults=original.faults,
            policy_version=policy_version,
            provider_mode=original.provider_mode,
            idempotency_key=idempotency_key,
        )

    def compare(self, left_run_id: str, right_run_id: str) -> Comparison:
        return compare_runs(self.require(left_run_id), self.require(right_run_id))

    def require(self, run_id: str) -> RunRecord:
        run = self.repository.get(run_id)
        if not run:
            raise KeyError(run_id)
        return run

    def list(self, limit: int = 50) -> list[RunRecord]:
        return self.repository.list(limit)

    @staticmethod
    def accepted(run: RunRecord) -> RunAccepted:
        return RunAccepted(run_id=run.run_id, status=run.status, created_at=run.created_at)

    @staticmethod
    def _trace_url(trace_id: str | None) -> str | None:
        if not trace_id:
            return None
        base = get_settings().signoz_url.rstrip("/")
        return f"{base}/trace/{trace_id}"
