from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from tracedrill.domain.models import FaultConfig, FaultType


DEFAULT_TARGETS: dict[FaultType, str] = {
    FaultType.TOOL_TIMEOUT: "customer_lookup",
    FaultType.MALFORMED_TOOL_RESULT: "refund_policy",
    FaultType.RETRIEVAL_CORRUPTION: "ticket_knowledge",
    FaultType.RETRY_STORM: "customer_lookup",
    FaultType.TOKEN_BUDGET_BREACH: "scripted_model",
    FaultType.DOWNSTREAM_500: "notification",
}


@dataclass(frozen=True)
class FaultPlan:
    by_type: dict[FaultType, FaultConfig]

    @classmethod
    def from_configs(cls, configs: list[FaultConfig]) -> "FaultPlan":
        seen: dict[FaultType, FaultConfig] = {}
        for config in configs:
            target = config.target or DEFAULT_TARGETS[config.type]
            if config.type in seen:
                raise ValueError(f"duplicate fault type: {config.type}")
            seen[config.type] = config.model_copy(update={"target": target})
        return cls(seen)

    def active(self, fault_type: FaultType, target: str | None = None) -> bool:
        config = self.by_type.get(fault_type)
        if not config:
            return False
        return target is None or config.target == target

    def parameter(self, fault_type: FaultType, key: str, default: Any) -> Any:
        config = self.by_type.get(fault_type)
        if not config:
            return default
        return config.parameters.get(key, default)

    def primary_type(self) -> str:
        return next(iter(self.by_type)).value if self.by_type else "none"
