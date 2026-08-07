from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class RunOutcome(StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"


class FaultType(StrEnum):
    TOOL_TIMEOUT = "tool_timeout"
    MALFORMED_TOOL_RESULT = "malformed_tool_result"
    RETRIEVAL_CORRUPTION = "retrieval_corruption"
    RETRY_STORM = "retry_storm"
    TOKEN_BUDGET_BREACH = "token_budget_breach"
    DOWNSTREAM_500 = "downstream_500"


class FaultConfig(BaseModel):
    type: FaultType
    target: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


class RunCreate(BaseModel):
    scenario_id: str = "support_refund_01"
    seed: int = 42
    faults: list[FaultConfig] = Field(default_factory=list, max_length=3)
    policy_version: str = "v1"
    provider_mode: str = "scripted"
    idempotency_key: str = Field(min_length=8, max_length=128)

    @field_validator("policy_version")
    @classmethod
    def validate_policy(cls, value: str) -> str:
        if value not in {"v1", "v2", "v3"}:
            raise ValueError("policy_version must be v1, v2 or v3")
        return value

    @field_validator("provider_mode")
    @classmethod
    def validate_provider(cls, value: str) -> str:
        if value != "scripted":
            raise ValueError("only the deterministic scripted provider is enabled in the MVP")
        return value


class ReplayCreate(BaseModel):
    policy_version: str = "v3"
    idempotency_key: str = Field(min_length=8, max_length=128)


class OperationResult(BaseModel):
    name: str
    result: str
    attempts: int = 1
    duration_ms: float = 0.0
    error_type: str | None = None
    recovered: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class ContractResult(BaseModel):
    name: str
    passed: bool
    observed: float | int | str | bool
    threshold: float | int | str | bool
    explanation: str


class RunRecord(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    run_id: str
    scenario_id: str
    seed: int
    faults: list[FaultConfig]
    policy_version: str
    provider_mode: str
    idempotency_key: str
    status: RunStatus = RunStatus.QUEUED
    outcome: RunOutcome | None = None
    created_at: datetime = Field(default_factory=utc_now)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: float | None = None
    trace_id: str | None = None
    baseline_run_id: str | None = None
    replay_of_run_id: str | None = None
    operations: list[OperationResult] = Field(default_factory=list)
    contracts: list[ContractResult] = Field(default_factory=list)
    total_tokens: int = 0
    evidence_score: float = 0.0
    max_tool_attempts: int = 0
    unhandled_error_count: int = 0
    recovery_count: int = 0
    summary: str = ""
    signoz_trace_url: str | None = None
    error: str | None = None


class RunAccepted(BaseModel):
    run_id: str
    status: RunStatus
    created_at: datetime


class Scenario(BaseModel):
    id: str
    name: str
    description: str
    supported_faults: list[FaultType]
    policies: list[str]


class Comparison(BaseModel):
    left_run_id: str
    right_run_id: str
    duration_delta_ms: float | None
    token_delta: int
    attempt_delta: int
    violation_delta: int
    outcome_changed: bool
    recovery_delta: int
    contract_changes: list[dict[str, Any]]


class EvidenceItem(BaseModel):
    signal: str
    query: str
    result_summary: str
    verified: bool = False
    matched_identifiers: list[str] = Field(default_factory=list)
    web_url: str | None = None
    raw: dict[str, Any] | list[Any] | str | None = None


class IncidentReport(BaseModel):
    run_id: str
    status: str
    probable_root_cause: str | None = None
    summary: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    verified_signals: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)


class DemoStoryRequest(BaseModel):
    fault: FaultType = FaultType.TOOL_TIMEOUT
    seed: int = 42
    fault_policy: str = "v1"
    fixed_policy: str = "v3"
    investigate: bool = False

    @field_validator("fault_policy", "fixed_policy")
    @classmethod
    def validate_story_policy(cls, value: str) -> str:
        if value not in {"v1", "v2", "v3"}:
            raise ValueError("policy must be v1, v2 or v3")
        return value


class DemoStory(BaseModel):
    status: str
    checks: dict[str, bool]
    baseline: RunRecord
    fault: RunRecord
    replay: RunRecord
    comparison: Comparison
    incident: IncidentReport | None = None
    generated_at: datetime = Field(default_factory=utc_now)


class CertificationRequest(BaseModel):
    seed: int = 42
    fault_policy: str = "v1"
    hardened_policy: str = "v3"
    faults: list[FaultType] = Field(default_factory=lambda: list(FaultType), min_length=1)

    @field_validator("fault_policy", "hardened_policy")
    @classmethod
    def validate_certification_policy(cls, value: str) -> str:
        if value not in {"v1", "v2", "v3"}:
            raise ValueError("policy must be v1, v2 or v3")
        return value


class CertificationCase(BaseModel):
    fault: FaultType
    status: str
    detected: bool
    recovered: bool
    checks: dict[str, bool]
    fault_run: RunRecord
    hardened_run: RunRecord
    comparison: Comparison


class CertificationReport(BaseModel):
    status: str
    baseline_passed: bool
    baseline: RunRecord
    fault_policy: str
    hardened_policy: str
    cases: list[CertificationCase]
    totals: dict[str, float | int]
    generated_at: datetime = Field(default_factory=utc_now)

class LiveCertificationRequest(BaseModel):
    seed: int = 42
    fault_policy: str = "v1"
    hardened_policy: str = "v3"
    faults: list[FaultType] = Field(default_factory=lambda: list(FaultType), min_length=1)
    require_alert_history: bool = False
    ingestion_wait_seconds: float = Field(default=5.0, ge=0.0, le=60.0)

    @field_validator("fault_policy", "hardened_policy")
    @classmethod
    def validate_live_policy(cls, value: str) -> str:
        if value not in {"v1", "v2", "v3"}:
            raise ValueError("policy must be v1, v2 or v3")
        return value


class LiveSignalCheck(BaseModel):
    signal: str
    passed: bool
    summary: str
    matched_identifiers: list[str] = Field(default_factory=list)
    query: str | None = None
    web_url: str | None = None


class LiveCertificationCase(BaseModel):
    fault: FaultType
    status: str
    fault_run_id: str
    hardened_run_id: str
    fault_trace_id: str | None = None
    hardened_trace_id: str | None = None
    checks: dict[str, bool]
    signals: list[LiveSignalCheck] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class LiveCertificationReport(BaseModel):
    status: str
    local_certification_status: str
    protocol_version: str | None = None
    server_version: str | None = None
    checks: dict[str, bool]
    metric_checks: dict[str, Any] = Field(default_factory=dict)
    asset_checks: dict[str, Any] = Field(default_factory=dict)
    cases: list[LiveCertificationCase]
    totals: dict[str, float | int]
    limitations: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=utc_now)
