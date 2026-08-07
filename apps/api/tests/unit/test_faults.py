from tracedrill.domain.faults import FaultPlan
from tracedrill.domain.models import FaultConfig, FaultType


def test_default_target_is_applied():
    plan = FaultPlan.from_configs([FaultConfig(type=FaultType.TOOL_TIMEOUT)])
    assert plan.active(FaultType.TOOL_TIMEOUT, "customer_lookup")
    assert plan.primary_type() == "tool_timeout"


def test_duplicate_faults_are_rejected():
    try:
        FaultPlan.from_configs(
            [
                FaultConfig(type=FaultType.DOWNSTREAM_500),
                FaultConfig(type=FaultType.DOWNSTREAM_500),
            ]
        )
    except ValueError as exc:
        assert "duplicate" in str(exc)
    else:
        raise AssertionError("expected duplicate fault rejection")
