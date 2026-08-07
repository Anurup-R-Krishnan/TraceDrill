from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass

from opentelemetry.trace import Status, StatusCode
from pydantic import ValidationError

from tracedrill.agent.providers.scripted import ScriptedProvider
from tracedrill.agent.tools.customer import cached_customer_lookup, customer_lookup
from tracedrill.agent.tools.notification import queue_notification_fallback, send_notification
from tracedrill.agent.tools.refund_policy import (
    evaluate_refund_policy,
    manual_review_refund_fallback,
)
from tracedrill.agent.tools.retrieval import retrieve_ticket_knowledge, trusted_policy_fallback
from tracedrill.domain.faults import FaultPlan
from tracedrill.domain.models import OperationResult, RunOutcome
from tracedrill.observability.logging import get_logger, log_event
from tracedrill.observability.metrics import get_instruments
from tracedrill.observability.spans import operation_span

logger = get_logger(__name__)


@dataclass(frozen=True)
class AgentPolicy:
    version: str
    max_attempts: int
    tool_timeout_seconds: float
    customer_fallback: bool
    retrieval_fallback: bool = False
    refund_fallback: bool = False
    notification_fallback: bool = False
    token_budget_limit: int | None = None


POLICIES: dict[str, AgentPolicy] = {
    "v1": AgentPolicy(version="v1", max_attempts=3, tool_timeout_seconds=0.20, customer_fallback=False),
    "v2": AgentPolicy(version="v2", max_attempts=1, tool_timeout_seconds=0.20, customer_fallback=True),
    "v3": AgentPolicy(
        version="v3",
        max_attempts=1,
        tool_timeout_seconds=0.20,
        customer_fallback=True,
        retrieval_fallback=True,
        refund_fallback=True,
        notification_fallback=True,
        token_budget_limit=1500,
    ),
}


@dataclass
class AgentExecution:
    outcome: RunOutcome
    operations: list[OperationResult]
    total_tokens: int
    evidence_score: float
    max_tool_attempts: int
    unhandled_error_count: int
    recovery_count: int
    summary: str


class ControlledOperationError(RuntimeError):
    def __init__(self, operation: OperationResult, cause: Exception) -> None:
        super().__init__(str(cause))
        self.operation = operation
        self.cause = cause


class SupportAgent:
    def __init__(self, provider: ScriptedProvider | None = None) -> None:
        self.provider = provider or ScriptedProvider()

    async def execute(
        self,
        *,
        run_id: str,
        scenario_id: str,
        seed: int,
        policy_version: str,
        faults: FaultPlan,
    ) -> AgentExecution:
        policy = POLICIES[policy_version]
        operations: list[OperationResult] = []
        total_tokens = 0
        evidence_score = 0.0
        recovery_count = 0
        max_tool_attempts = 0
        unhandled_error_count = 0
        outcome = RunOutcome.FAILED
        summary = "Workflow failed before completion."

        attrs = {
            "gen_ai.operation.name": "invoke_agent",
            "gen_ai.agent.name": "support-agent",
            "gen_ai.agent.version": "0.3.0",
            "tracedrill.run.id": run_id,
            "tracedrill.scenario.id": scenario_id,
            "tracedrill.policy.version": policy_version,
            "tracedrill.seed": seed,
            "tracedrill.fault.type": faults.primary_type(),
            "tracedrill.fault.enabled": bool(faults.by_type),
        }

        with operation_span("invoke_agent support-agent", attributes=attrs) as agent_span:
            try:
                model_started = time.perf_counter()
                model_result = await self.provider.decide(
                    "Synthetic ticket: customer reports a duplicate charge.",
                    faults,
                    token_budget_limit=policy.token_budget_limit,
                )
                total_tokens = model_result.input_tokens + model_result.output_tokens
                operations.append(
                    OperationResult(
                        name="scripted_model",
                        result="recovered" if model_result.budget_guard_triggered else "success",
                        duration_ms=(time.perf_counter() - model_started) * 1000,
                        recovered=model_result.budget_guard_triggered,
                        details={
                            "capture": "disabled",
                            "token_total": total_tokens,
                            "recovery": "token_budget_guard" if model_result.budget_guard_triggered else None,
                        },
                    )
                )
                recovery_count += int(model_result.budget_guard_triggered)

                retrieval_started = time.perf_counter()
                retrieval = await retrieve_ticket_knowledge(faults)
                retrieval_recovered = False
                if retrieval.evidence_score < 0.70 and policy.retrieval_fallback:
                    with operation_span(
                        "recovery_action pinned_policy_fallback",
                        attributes={
                            "tracedrill.run.id": run_id,
                            "tracedrill.recovery.type": "pinned_policy_fallback",
                            "tracedrill.recovery.successful": True,
                        },
                    ):
                        retrieval = trusted_policy_fallback()
                    retrieval_recovered = True
                    recovery_count += 1
                evidence_score = retrieval.evidence_score
                operations.append(
                    OperationResult(
                        name="ticket_knowledge",
                        result="recovered" if retrieval_recovered else ("success" if evidence_score >= 0.70 else "low_evidence"),
                        duration_ms=(time.perf_counter() - retrieval_started) * 1000,
                        recovered=retrieval_recovered,
                        details={
                            "score": evidence_score,
                            "bucket": retrieval.result_bucket,
                            "policy_reference": retrieval.policy_reference,
                            "recovery": "pinned_policy_fallback" if retrieval_recovered else None,
                        },
                    )
                )

                customer_result, customer_operation = await self._execute_customer(
                    run_id=run_id, faults=faults, policy=policy
                )
                operations.append(customer_operation)
                max_tool_attempts = max(max_tool_attempts, customer_operation.attempts)
                recovery_count += int(customer_operation.recovered)

                policy_operation = await self._execute_refund_policy(
                    run_id=run_id, faults=faults, policy=policy
                )
                operations.append(policy_operation)
                max_tool_attempts = max(max_tool_attempts, policy_operation.attempts)
                recovery_count += int(policy_operation.recovered)

                notification_operation = await self._execute_notification(
                    run_id=run_id, faults=faults, policy=policy
                )
                operations.append(notification_operation)
                max_tool_attempts = max(max_tool_attempts, notification_operation.attempts)
                recovery_count += int(notification_operation.recovered)

                outcome = RunOutcome.COMPLETED
                summary = (
                    f"Refund workflow completed for synthetic customer {customer_result.customer_id}; "
                    f"customer source={customer_result.source}."
                )
                agent_span.set_attribute("tracedrill.outcome", outcome.value)
            except ControlledOperationError as controlled:
                exc = controlled.cause
                operations.append(controlled.operation)
                max_tool_attempts = max(max_tool_attempts, controlled.operation.attempts)
                agent_span.record_exception(exc)
                agent_span.set_attribute("error.type", type(exc).__name__)
                agent_span.set_attribute("tracedrill.outcome", RunOutcome.FAILED.value)
                agent_span.set_status(Status(StatusCode.ERROR, str(exc)[:180]))
                summary = f"Workflow failed at a controlled boundary: {type(exc).__name__}."
                log_event(
                    logger,
                    logging.ERROR,
                    "agent_workflow_failed",
                    summary,
                    run_id=run_id,
                    scenario_id=scenario_id,
                    fault_type=faults.primary_type(),
                    error_type=type(exc).__name__,
                )
            except Exception as exc:  # defensive boundary; tracked separately by a contract
                unhandled_error_count += 1
                agent_span.record_exception(exc)
                agent_span.set_status(Status(StatusCode.ERROR, "unhandled workflow error"))
                summary = "Workflow failed with an unexpected internal error."
                log_event(
                    logger,
                    logging.ERROR,
                    "agent_unhandled_error",
                    summary,
                    run_id=run_id,
                    error_type=type(exc).__name__,
                )

        return AgentExecution(
            outcome=outcome,
            operations=operations,
            total_tokens=total_tokens,
            evidence_score=evidence_score,
            max_tool_attempts=max_tool_attempts,
            unhandled_error_count=unhandled_error_count,
            recovery_count=recovery_count,
            summary=summary,
        )

    async def _execute_customer(
        self, *, run_id: str, faults: FaultPlan, policy: AgentPolicy
    ) -> tuple[object, OperationResult]:
        metrics = get_instruments()
        total_started = time.perf_counter()
        last_error: Exception | None = None

        for attempt in range(1, policy.max_attempts + 1):
            attempt_started = time.perf_counter()
            result_label = "success"
            try:
                with operation_span(
                    "execute_tool customer_lookup",
                    attributes={
                        "gen_ai.operation.name": "execute_tool",
                        "gen_ai.tool.name": "customer_lookup",
                        "gen_ai.tool.call.id": f"{run_id}-customer-{attempt}",
                        "tracedrill.run.id": run_id,
                        "tracedrill.tool.attempt": attempt,
                        "tracedrill.policy.version": policy.version,
                        "tracedrill.fault.type": faults.primary_type(),
                    },
                ):
                    result = await asyncio.wait_for(
                        customer_lookup(faults, attempt), timeout=policy.tool_timeout_seconds
                    )
                duration = time.perf_counter() - attempt_started
                metrics.tool_attempts.add(
                    1,
                    {"tool_name": "customer_lookup", "result": "success", "fault_type": faults.primary_type()},
                )
                metrics.tool_duration.record(duration, {"tool_name": "customer_lookup", "result": "success"})
                return result, OperationResult(
                    name="customer_lookup",
                    result="success",
                    attempts=attempt,
                    duration_ms=(time.perf_counter() - total_started) * 1000,
                )
            except (asyncio.TimeoutError, ConnectionError) as exc:
                last_error = TimeoutError("customer_lookup exceeded configured timeout") if isinstance(exc, asyncio.TimeoutError) else exc
                result_label = "timeout" if isinstance(exc, asyncio.TimeoutError) else "error"
                duration = time.perf_counter() - attempt_started
                metrics.tool_attempts.add(
                    1,
                    {"tool_name": "customer_lookup", "result": result_label, "fault_type": faults.primary_type()},
                )
                metrics.tool_duration.record(duration, {"tool_name": "customer_lookup", "result": result_label})
                log_event(
                    logger,
                    logging.WARNING,
                    "tool_attempt_failed",
                    "customer_lookup attempt failed; retry policy will decide the next action",
                    run_id=run_id,
                    tool_name="customer_lookup",
                    attempt=attempt,
                    max_attempts=policy.max_attempts,
                    fault_type=faults.primary_type(),
                    error_type=type(last_error).__name__,
                )

        if policy.customer_fallback:
            with operation_span(
                "recovery_action cached_customer_lookup",
                attributes={
                    "tracedrill.run.id": run_id,
                    "tracedrill.recovery.type": "cached_customer_lookup",
                    "tracedrill.recovery.successful": True,
                },
            ):
                result = cached_customer_lookup()
            metrics.recovery_count.add(1, {"recovery_type": "cached_customer_lookup", "result": "success"})
            return result, OperationResult(
                name="customer_lookup",
                result="recovered",
                attempts=policy.max_attempts,
                duration_ms=(time.perf_counter() - total_started) * 1000,
                error_type=type(last_error).__name__ if last_error else None,
                recovered=True,
                details={"recovery": "cached_customer_lookup"},
            )

        operation = OperationResult(
            name="customer_lookup",
            result="failed",
            attempts=policy.max_attempts,
            duration_ms=(time.perf_counter() - total_started) * 1000,
            error_type=type(last_error).__name__ if last_error else "UnknownError",
        )
        cause = last_error or RuntimeError("customer lookup failed without an error")
        raise ControlledOperationError(operation, cause)

    async def _execute_refund_policy(
        self, *, run_id: str, faults: FaultPlan, policy: AgentPolicy
    ) -> OperationResult:
        metrics = get_instruments()
        started = time.perf_counter()
        try:
            with operation_span(
                "execute_tool refund_policy",
                attributes={
                    "gen_ai.operation.name": "execute_tool",
                    "gen_ai.tool.name": "refund_policy",
                    "gen_ai.tool.call.id": f"{run_id}-policy-1",
                    "tracedrill.run.id": run_id,
                    "tracedrill.tool.attempt": 1,
                    "tracedrill.fault.type": faults.primary_type(),
                },
            ):
                result = await evaluate_refund_policy(faults)
            duration = time.perf_counter() - started
            metrics.tool_attempts.add(1, {"tool_name": "refund_policy", "result": "success", "fault_type": faults.primary_type()})
            metrics.tool_duration.record(duration, {"tool_name": "refund_policy", "result": "success"})
            return OperationResult(
                name="refund_policy",
                result="approved" if result.approved else "declined",
                duration_ms=duration * 1000,
                details={"reason_code": result.reason_code},
            )
        except ValidationError as exc:
            duration = time.perf_counter() - started
            metrics.tool_attempts.add(1, {"tool_name": "refund_policy", "result": "schema_error", "fault_type": faults.primary_type()})
            metrics.tool_duration.record(duration, {"tool_name": "refund_policy", "result": "schema_error"})
            if policy.refund_fallback:
                with operation_span(
                    "recovery_action manual_review_refund",
                    attributes={
                        "tracedrill.run.id": run_id,
                        "tracedrill.recovery.type": "manual_review_refund",
                        "tracedrill.recovery.successful": True,
                    },
                ):
                    fallback = manual_review_refund_fallback()
                metrics.recovery_count.add(1, {"recovery_type": "manual_review_refund", "result": "success"})
                return OperationResult(
                    name="refund_policy",
                    result="recovered",
                    attempts=1,
                    duration_ms=duration * 1000,
                    error_type="ValidationError",
                    recovered=True,
                    details={
                        "recovery": "manual_review_refund",
                        "reason_code": fallback.reason_code,
                    },
                )
            raise ControlledOperationError(
                OperationResult(
                    name="refund_policy",
                    result="failed",
                    attempts=1,
                    duration_ms=duration * 1000,
                    error_type="ValidationError",
                ),
                exc,
            ) from exc

    async def _execute_notification(
        self, *, run_id: str, faults: FaultPlan, policy: AgentPolicy
    ) -> OperationResult:
        metrics = get_instruments()
        started = time.perf_counter()
        try:
            with operation_span(
                "execute_tool notification",
                attributes={
                    "gen_ai.operation.name": "execute_tool",
                    "gen_ai.tool.name": "notification",
                    "gen_ai.tool.call.id": f"{run_id}-notification-1",
                    "tracedrill.run.id": run_id,
                    "tracedrill.tool.attempt": 1,
                    "tracedrill.fault.type": faults.primary_type(),
                },
            ):
                result = await send_notification(faults)
            duration = time.perf_counter() - started
            metrics.tool_attempts.add(1, {"tool_name": "notification", "result": "success", "fault_type": faults.primary_type()})
            metrics.tool_duration.record(duration, {"tool_name": "notification", "result": "success"})
            return OperationResult(
                name="notification",
                result=result["status"],
                duration_ms=duration * 1000,
            )
        except RuntimeError as exc:
            duration = time.perf_counter() - started
            metrics.tool_attempts.add(1, {"tool_name": "notification", "result": "error", "fault_type": faults.primary_type()})
            metrics.tool_duration.record(duration, {"tool_name": "notification", "result": "error"})
            if policy.notification_fallback:
                with operation_span(
                    "recovery_action notification_outbox",
                    attributes={
                        "tracedrill.run.id": run_id,
                        "tracedrill.recovery.type": "notification_outbox",
                        "tracedrill.recovery.successful": True,
                    },
                ):
                    fallback = queue_notification_fallback()
                metrics.recovery_count.add(1, {"recovery_type": "notification_outbox", "result": "success"})
                return OperationResult(
                    name="notification",
                    result=fallback["status"],
                    attempts=1,
                    duration_ms=duration * 1000,
                    error_type="RuntimeError",
                    recovered=True,
                    details={"recovery": "notification_outbox", "channel": fallback["channel"]},
                )
            raise ControlledOperationError(
                OperationResult(
                    name="notification",
                    result="failed",
                    attempts=1,
                    duration_ms=duration * 1000,
                    error_type="RuntimeError",
                ),
                exc,
            ) from exc
