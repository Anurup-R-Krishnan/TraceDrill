from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="tracedrill",
        description="Run deterministic AI-agent reliability drills locally or in CI.",
    )
    root.add_argument(
        "--database",
        type=Path,
        default=Path(".tracedrill/cli.db"),
        help="SQLite database used for CLI runs.",
    )
    root.add_argument(
        "--otel",
        action="store_true",
        help="Export telemetry to the configured OTLP endpoint. Disabled by default for CI portability.",
    )
    sub = root.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Execute one deterministic drill and export reports.")
    run.add_argument("--fault", default="none")
    run.add_argument("--policy", choices=["v1", "v2", "v3"], default="v1")
    run.add_argument("--seed", type=int, default=42)
    run.add_argument("--output", type=Path, default=Path("artifacts/tracedrill-run"))
    run.add_argument("--expect", choices=["pass", "fail", "any"], default="any")

    gate = sub.add_parser(
        "gate",
        help="Run healthy baseline, injected fault and fixed replay as a CI reliability gate.",
    )
    gate.add_argument("--fault", default="tool_timeout")
    gate.add_argument("--seed", type=int, default=42)
    gate.add_argument("--fault-policy", choices=["v1", "v2", "v3"], default="v1")
    gate.add_argument("--fixed-policy", choices=["v1", "v2", "v3"], default="v3")
    gate.add_argument("--output", type=Path, default=Path("artifacts/tracedrill-gate"))

    demo = sub.add_parser(
        "demo-bundle",
        help="Run the complete judge story and write a self-contained evidence bundle.",
    )
    demo.add_argument("--fault", default="tool_timeout")
    demo.add_argument("--seed", type=int, default=42)
    demo.add_argument("--fault-policy", choices=["v1", "v2", "v3"], default="v1")
    demo.add_argument("--fixed-policy", choices=["v1", "v2", "v3"], default="v3")
    demo.add_argument("--investigate", action="store_true", help="Query SigNoz MCP after the fault run.")
    demo.add_argument(
        "--require-signoz",
        action="store_true",
        help="Fail unless matching SigNoz trace and log evidence verify the incident.",
    )
    demo.add_argument("--output", type=Path, default=Path("artifacts/judge-demo"))

    certify = sub.add_parser(
        "certify",
        help="Run all supported fault profiles and generate a release-readiness scorecard.",
    )
    certify.add_argument("--seed", type=int, default=42)
    certify.add_argument("--fault-policy", choices=["v1", "v2", "v3"], default="v1")
    certify.add_argument("--hardened-policy", choices=["v1", "v2", "v3"], default="v3")
    certify.add_argument("--output", type=Path, default=Path("artifacts/certification"))

    live = sub.add_parser(
        "certify-signoz",
        help="Run every fault with OTLP enabled and prove the results through the connected SigNoz MCP server.",
    )
    live.add_argument("--seed", type=int, default=42)
    live.add_argument("--fault-policy", choices=["v1", "v2", "v3"], default="v1")
    live.add_argument("--hardened-policy", choices=["v1", "v2", "v3"], default="v3")
    live.add_argument("--ingestion-wait", type=float, default=5.0)
    live.add_argument("--require-alert-history", action="store_true")
    live.add_argument("--output", type=Path, default=Path("artifacts/live-signoz-certification"))
    return root


def configure_environment(args: argparse.Namespace) -> None:
    db = args.database.expanduser().resolve()
    db.parent.mkdir(parents=True, exist_ok=True)
    os.environ["TRACEDRILL_DATABASE_URL"] = f"sqlite:///{db}"
    os.environ["TRACEDRILL_OTEL_EXPORTER"] = "otlp" if args.otel else "none"
    os.environ.setdefault("TRACEDRILL_ENVIRONMENT", "ci" if not args.otel else "development")


async def execute_run(*, fault: str, policy: str, seed: int, replay_of: Any = None):
    from tracedrill.application.run_service import RunService
    from tracedrill.domain.models import FaultConfig, FaultType, RunCreate

    service = RunService()
    faults = [] if fault == "none" else [FaultConfig(type=FaultType(fault))]
    request = RunCreate(
        scenario_id="support_refund_01",
        seed=seed,
        faults=faults,
        policy_version=policy,
        provider_mode="scripted",
        idempotency_key=str(uuid.uuid4()),
    )
    run = service.create(request, replay_of=replay_of)
    return service, await service.execute(run.run_id)


def flush_telemetry() -> None:
    from tracedrill.observability.setup import force_flush_observability

    force_flush_observability()


async def run_command(args: argparse.Namespace) -> int:
    from tracedrill.domain.reporting import run_junit_xml, run_payload, run_sarif, write_json, write_text

    _, run = await execute_run(fault=args.fault, policy=args.policy, seed=args.seed)
    output = args.output.resolve()
    write_json(output / "run.json", run_payload(run))
    write_text(output / "junit.xml", run_junit_xml(run))
    write_json(output / "results.sarif", run_sarif(run))

    flush_telemetry()
    violations = sum(not item.passed for item in run.contracts)
    passed = run.outcome == "completed" and violations == 0
    print(
        json.dumps(
            {
                "run_id": run.run_id,
                "outcome": run.outcome,
                "violations": violations,
                "trace_id": run.trace_id,
                "reports": str(output),
            },
            indent=2,
            default=str,
        )
    )
    if args.expect == "pass":
        return 0 if passed else 1
    if args.expect == "fail":
        return 0 if not passed else 1
    return 0


async def gate_command(args: argparse.Namespace) -> int:
    from tracedrill.domain.reporting import (
        gate_junit_xml,
        gate_payload,
        gate_sarif,
        run_payload,
        write_json,
        write_text,
    )

    service, baseline = await execute_run(fault="none", policy="v1", seed=args.seed)
    service, fault = await execute_run(
        fault=args.fault,
        policy=args.fault_policy,
        seed=args.seed,
    )
    replay_request = service.replay_request(fault, args.fixed_policy, str(uuid.uuid4()))
    replay = service.create(replay_request, replay_of=fault)
    replay = await service.execute(replay.run_id)
    comparison = service.compare(fault.run_id, replay.run_id)
    payload = gate_payload(
        baseline=baseline,
        fault=fault,
        replay=replay,
        comparison=comparison,
    )

    output = args.output.resolve()
    write_json(output / "gate.json", payload)
    write_text(output / "junit.xml", gate_junit_xml(payload))
    write_json(output / "results.sarif", gate_sarif(payload))
    write_json(output / "runs" / "baseline.json", run_payload(baseline))
    write_json(output / "runs" / "fault.json", run_payload(fault))
    write_json(output / "runs" / "replay.json", run_payload(replay))

    flush_telemetry()
    print(
        json.dumps(
            {
                "status": payload["status"],
                "checks": payload["checks"],
                "baseline_run_id": baseline.run_id,
                "fault_run_id": fault.run_id,
                "replay_run_id": replay.run_id,
                "reports": str(output),
            },
            indent=2,
        )
    )
    return 0 if payload["status"] == "passed" else 1


async def demo_bundle_command(args: argparse.Namespace) -> int:
    from tracedrill.application.demo_service import DemoStoryService
    from tracedrill.domain.demo_bundle import signoz_evidence_verified, write_demo_bundle
    from tracedrill.domain.models import DemoStoryRequest, FaultType

    story = await DemoStoryService().execute(
        DemoStoryRequest(
            fault=FaultType(args.fault),
            seed=args.seed,
            fault_policy=args.fault_policy,
            fixed_policy=args.fixed_policy,
            investigate=args.investigate,
        )
    )
    output = args.output.resolve()
    manifest = write_demo_bundle(story, output)
    verified = signoz_evidence_verified(story)
    flush_telemetry()
    print(
        json.dumps(
            {
                "status": manifest["status"],
                "checks": manifest["checks"],
                "fault_run_id": story.fault.run_id,
                "trace_id": story.fault.trace_id,
                "bundle": str(output),
                "report": str(output / "index.html"),
            },
            indent=2,
        )
    )
    if story.status != "passed":
        return 1
    if args.require_signoz and not verified:
        return 3
    return 0


async def certification_command(args: argparse.Namespace) -> int:
    from tracedrill.application.certification_service import CertificationService
    from tracedrill.domain.certification_reporting import write_certification_bundle
    from tracedrill.domain.models import CertificationRequest

    report = await CertificationService().execute(
        CertificationRequest(
            seed=args.seed,
            fault_policy=args.fault_policy,
            hardened_policy=args.hardened_policy,
        )
    )
    output = args.output.resolve()
    manifest = write_certification_bundle(report, output)
    flush_telemetry()
    print(
        json.dumps(
            {
                "status": report.status,
                "faults_tested": report.totals["faults_tested"],
                "detection_rate": report.totals["detection_rate"],
                "recovery_rate": report.totals["recovery_rate"],
                "bundle": str(output),
                "report": str(output / "index.html"),
                "manifest_status": manifest["status"],
            },
            indent=2,
        )
    )
    return 0 if report.status == "passed" else 1




async def live_certification_command(args: argparse.Namespace) -> int:
    from tracedrill.application.live_certification_service import LiveCertificationService
    from tracedrill.domain.live_certification_reporting import write_live_certification_bundle
    from tracedrill.domain.models import LiveCertificationRequest

    if not args.otel:
        print(
            "ERROR: certify-signoz requires --otel so the runs are exported to the configured OTLP endpoint.",
            file=sys.stderr,
        )
        return 2
    report = await LiveCertificationService().execute(
        LiveCertificationRequest(
            seed=args.seed,
            fault_policy=args.fault_policy,
            hardened_policy=args.hardened_policy,
            require_alert_history=args.require_alert_history,
            ingestion_wait_seconds=args.ingestion_wait,
        )
    )
    flush_telemetry()
    output = args.output.resolve()
    manifest = write_live_certification_bundle(report, output)
    print(
        json.dumps(
            {
                "status": report.status,
                "grounding_rate": report.totals.get("grounding_rate"),
                "protocol_version": report.protocol_version,
                "server_version": report.server_version,
                "bundle": str(output),
                "report": str(output / "index.html"),
                "manifest_status": manifest["status"],
                "checks": report.checks,
            },
            indent=2,
        )
    )
    return 0 if report.status == "passed" else 4

async def main_async(args: argparse.Namespace) -> int:
    if args.command == "run":
        return await run_command(args)
    if args.command == "gate":
        return await gate_command(args)
    if args.command == "demo-bundle":
        return await demo_bundle_command(args)
    if args.command == "certify":
        return await certification_command(args)
    if args.command == "certify-signoz":
        return await live_certification_command(args)
    raise ValueError(args.command)


def main() -> int:
    args = parser().parse_args()
    configure_environment(args)
    from tracedrill.observability.setup import configure_observability

    configure_observability()
    try:
        return asyncio.run(main_async(args))
    except (OSError, ValueError) as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
