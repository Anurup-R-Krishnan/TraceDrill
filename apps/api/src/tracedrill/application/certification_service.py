from __future__ import annotations

import uuid

from tracedrill.application.run_service import RunService
from tracedrill.domain.models import (
    CertificationCase,
    CertificationReport,
    CertificationRequest,
    FaultConfig,
    RunCreate,
)
from tracedrill.domain.reporting import violation_count


class CertificationService:
    """Run the complete fault catalog against a vulnerable and hardened policy."""

    def __init__(self, run_service: RunService | None = None) -> None:
        self.run_service = run_service or RunService()

    async def execute(self, request: CertificationRequest) -> CertificationReport:
        baseline = await self._run(seed=request.seed, policy="v1", faults=[])
        baseline_passed = (
            baseline.outcome == "completed" and violation_count(baseline) == 0
        )
        cases: list[CertificationCase] = []

        for fault_type in request.faults:
            fault_run = await self._run(
                seed=request.seed,
                policy=request.fault_policy,
                faults=[FaultConfig(type=fault_type)],
            )
            replay_request = self.run_service.replay_request(
                fault_run,
                request.hardened_policy,
                str(uuid.uuid4()),
            )
            hardened_run = self.run_service.create(replay_request, replay_of=fault_run)
            hardened_run = await self.run_service.execute(hardened_run.run_id)
            comparison = self.run_service.compare(fault_run.run_id, hardened_run.run_id)

            detected = violation_count(fault_run) > 0
            recovered = (
                hardened_run.outcome == "completed"
                and violation_count(hardened_run) == 0
                and hardened_run.recovery_count > 0
            )
            checks = {
                "fault_detected": detected,
                "hardened_policy_recovered": recovered,
                "same_scenario": fault_run.scenario_id == hardened_run.scenario_id,
                "same_seed": fault_run.seed == hardened_run.seed == request.seed,
                "replay_linked": hardened_run.replay_of_run_id == fault_run.run_id,
            }
            cases.append(
                CertificationCase(
                    fault=fault_type,
                    status="passed" if all(checks.values()) else "failed",
                    detected=detected,
                    recovered=recovered,
                    checks=checks,
                    fault_run=fault_run,
                    hardened_run=hardened_run,
                    comparison=comparison,
                )
            )

        detected_count = sum(case.detected for case in cases)
        recovered_count = sum(case.recovered for case in cases)
        case_count = len(cases)
        status = (
            "passed"
            if baseline_passed and case_count > 0 and all(case.status == "passed" for case in cases)
            else "failed"
        )
        duration_deltas = [
            case.comparison.duration_delta_ms
            for case in cases
            if case.comparison.duration_delta_ms is not None
        ]
        return CertificationReport(
            status=status,
            baseline_passed=baseline_passed,
            baseline=baseline,
            fault_policy=request.fault_policy,
            hardened_policy=request.hardened_policy,
            cases=cases,
            totals={
                "faults_tested": case_count,
                "faults_detected": detected_count,
                "faults_recovered": recovered_count,
                "detection_rate": detected_count / case_count if case_count else 0.0,
                "recovery_rate": recovered_count / case_count if case_count else 0.0,
                "average_duration_delta_ms": (
                    sum(duration_deltas) / len(duration_deltas) if duration_deltas else 0.0
                ),
                "total_contract_violations_before": sum(
                    violation_count(case.fault_run) for case in cases
                ),
                "total_contract_violations_after": sum(
                    violation_count(case.hardened_run) for case in cases
                ),
            },
        )

    async def _run(
        self,
        *,
        seed: int,
        policy: str,
        faults: list[FaultConfig],
    ):
        run = self.run_service.create(
            RunCreate(
                scenario_id="support_refund_01",
                seed=seed,
                faults=faults,
                policy_version=policy,
                provider_mode="scripted",
                idempotency_key=str(uuid.uuid4()),
            )
        )
        return await self.run_service.execute(run.run_id)
