from __future__ import annotations

import uuid

from tracedrill.application.investigation_service import InvestigationService
from tracedrill.application.run_service import RunService
from tracedrill.domain.models import DemoStory, DemoStoryRequest, FaultConfig, RunCreate
from tracedrill.domain.reporting import gate_payload


class DemoStoryService:
    """Execute the complete judge-facing baseline → fault → replay story."""

    def __init__(
        self,
        run_service: RunService | None = None,
        investigation_service: InvestigationService | None = None,
    ) -> None:
        self.run_service = run_service or RunService()
        self.investigation_service = investigation_service or InvestigationService(
            self.run_service.repository
        )

    async def execute(self, request: DemoStoryRequest) -> DemoStory:
        baseline = await self._run(
            seed=request.seed,
            policy="v1",
            faults=[],
        )
        fault = await self._run(
            seed=request.seed,
            policy=request.fault_policy,
            faults=[FaultConfig(type=request.fault)],
        )

        replay_request = self.run_service.replay_request(
            fault,
            request.fixed_policy,
            str(uuid.uuid4()),
        )
        replay = self.run_service.create(replay_request, replay_of=fault)
        replay = await self.run_service.execute(replay.run_id)
        comparison = self.run_service.compare(fault.run_id, replay.run_id)
        gate = gate_payload(
            baseline=baseline,
            fault=fault,
            replay=replay,
            comparison=comparison,
        )

        incident = None
        if request.investigate:
            incident = await self.investigation_service.investigate(fault)

        return DemoStory(
            status=gate["status"],
            checks=gate["checks"],
            baseline=baseline,
            fault=fault,
            replay=replay,
            comparison=comparison,
            incident=incident,
        )

    async def _run(
        self,
        *,
        seed: int,
        policy: str,
        faults: list[FaultConfig],
    ):
        request = RunCreate(
            scenario_id="support_refund_01",
            seed=seed,
            faults=faults,
            policy_version=policy,
            provider_mode="scripted",
            idempotency_key=str(uuid.uuid4()),
        )
        run = self.run_service.create(request)
        return await self.run_service.execute(run.run_id)
