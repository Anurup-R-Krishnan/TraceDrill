#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Check:
    name: str
    status: str
    message: str
    path: str | None = None


def add(checks: list[Check], name: str, ok: bool, message: str, path: Path | None = None, *, warning: bool = False) -> None:
    status = "pass" if ok else ("warn" if warning else "fail")
    checks.append(Check(name=name, status=status, message=message, path=str(path.relative_to(ROOT)) if path else None))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scan_secrets(checks: list[Check]) -> None:
    patterns = {
        "private key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
        "OpenAI-style key": re.compile(r"\bsk-[A-Za-z0-9_-]{24,}\b"),
        "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
        "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "SigNoz key assignment": re.compile(
            r"(?im)^TRACEDRILL_SIGNOZ_API_KEY\s*=\s*(?!your-|replace-|example|$)[^#\s]{16,}$"
        ),
    }
    excluded_names = {"package-lock.json", "tracedrill.db", ".env.example"}
    excluded_parts = {".git", "node_modules", "dist", ".venv", "__pycache__", "artifacts", "release"}
    hits: list[str] = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.name in excluded_names or excluded_parts.intersection(path.parts):
            continue
        if path.suffix.lower() in {".zip", ".png", ".jpg", ".jpeg", ".gif", ".db", ".lock"}:
            continue
        try:
            text = path.read_text(errors="ignore")
        except OSError:
            continue
        for label, pattern in patterns.items():
            if pattern.search(text):
                hits.append(f"{path.relative_to(ROOT)} ({label})")
    add(
        checks,
        "secret_scan",
        not hits,
        "No high-confidence committed secrets found." if not hits else "Potential secrets: " + ", ".join(hits[:8]),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a TraceDrill hackathon submission package.")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts" / "submission-doctor.json")
    parser.add_argument("--allow-incomplete", action="store_true", help="Write the report but return zero even when blockers remain.")
    args = parser.parse_args()

    checks: list[Check] = []
    required = [
        "README.md",
        "LICENSE",
        ".env.example",
        "casting.yaml",
        "apps/api/pyproject.toml",
        "apps/web/package-lock.json",
        "docs/demo-script.md",
        "configs/signoz/assets-manifest.yaml",
        "docs/submission.md",
        "demo/recording-shot-list.md",
    ]
    for relative in required:
        path = ROOT / relative
        add(checks, f"required:{relative}", path.exists() and path.stat().st_size > 0, "Present and non-empty." if path.exists() and path.stat().st_size > 0 else "Missing or empty.", path)

    lock = ROOT / "casting.yaml.lock"
    add(
        checks,
        "foundry_lockfile",
        lock.exists() and lock.stat().st_size > 0,
        "Generated Foundry lockfile is present." if lock.exists() and lock.stat().st_size > 0 else "Run foundryctl forge/cast and commit the generated casting.yaml.lock.",
        lock,
    )

    dashboard_files = sorted((ROOT / "configs" / "dashboards").glob("*.json"))
    alert_files = sorted((ROOT / "configs" / "alerts").glob("*.json"))
    add(
        checks,
        "verified_dashboards",
        len(dashboard_files) >= 1,
        f"Found {len(dashboard_files)} dashboard export(s)." if dashboard_files else "No verified SigNoz dashboard JSON exports found.",
        ROOT / "configs" / "dashboards",
    )
    add(
        checks,
        "verified_alerts",
        len(alert_files) >= 1,
        f"Found {len(alert_files)} alert export(s)." if alert_files else "No verified SigNoz alert JSON exports found.",
        ROOT / "configs" / "alerts",
    )


    export_manifest = ROOT / "configs" / "signoz" / "live-export-manifest.json"
    export_ok = False
    if export_manifest.exists():
        try:
            export_data = json.loads(export_manifest.read_text())
            export_ok = export_data.get("status") == "complete" and not export_data.get("unresolved")
            if export_ok:
                for item in export_data.get("written", []):
                    candidate = ROOT / item.get("path", "")
                    if not candidate.exists() or sha256(candidate) != item.get("sha256"):
                        export_ok = False
                        break
        except (OSError, json.JSONDecodeError, TypeError):
            export_ok = False
    add(
        checks,
        "signoz_asset_export_manifest",
        export_ok,
        "Live SigNoz assets were exported with matching checksums." if export_ok else "Run `make signoz-export` after reviewing all required dashboards and alerts.",
        export_manifest,
    )

    live_manifest = ROOT / "artifacts" / "live-signoz-certification" / "manifest.json"
    live_data = {}
    live_integrity_ok = False
    if live_manifest.exists():
        try:
            live_data = json.loads(live_manifest.read_text())
            live_integrity_ok = live_data.get("status") == "passed" and all(
                live_data.get("checks", {}).values()
            )
            for relative, metadata in live_data.get("files", {}).items():
                candidate = live_manifest.parent / relative
                if not candidate.exists() or sha256(candidate) != metadata.get("sha256"):
                    live_integrity_ok = False
                    break
        except (OSError, json.JSONDecodeError, TypeError):
            live_integrity_ok = False
    add(
        checks,
        "live_signoz_certification",
        live_integrity_ok,
        "Live SigNoz certification passed and every dossier checksum matches." if live_integrity_ok else "Run `make live-certification` with OTLP and MCP connected; local certification alone is insufficient.",
        live_manifest,
    )

    judge_manifest = ROOT / "artifacts" / "judge-demo" / "manifest.json"
    judge_data = {}
    if judge_manifest.exists():
        try:
            judge_data = json.loads(judge_manifest.read_text())
        except (OSError, json.JSONDecodeError):
            judge_data = {}
    local_story_ok = judge_data.get("checks", {}).get("local_gate_passed") is True
    signoz_story_ok = judge_data.get("checks", {}).get("signoz_trace_and_logs_verified") is True
    add(
        checks,
        "judge_demo_bundle",
        local_story_ok,
        "Judge evidence bundle contains a passing deterministic story." if local_story_ok else "Run `make judge-demo-local` or `make judge-demo-live`.",
        judge_manifest,
    )
    add(
        checks,
        "judge_demo_signoz_evidence",
        signoz_story_ok,
        "Judge bundle contains matching SigNoz trace and log evidence." if signoz_story_ok else "Run `make judge-demo-live` after OTLP, MCP, dashboard and alert setup.",
        judge_manifest,
    )

    integrity_ok = False
    if judge_data.get("files") and judge_manifest.parent.exists():
        integrity_ok = True
        for relative, metadata in judge_data["files"].items():
            candidate = judge_manifest.parent / relative
            if not candidate.exists() or sha256(candidate) != metadata.get("sha256"):
                integrity_ok = False
                break
    add(
        checks,
        "judge_demo_integrity",
        integrity_ok,
        "Judge bundle checksums match its manifest." if integrity_ok else "Judge bundle is missing or its checksums do not match.",
        judge_manifest,
    )

    certification = ROOT / "artifacts" / "certification" / "certification.json"
    if certification.exists():
        try:
            certification_data = json.loads(certification.read_text())
            certification_ok = (
                certification_data.get("status") == "passed"
                and certification_data.get("totals", {}).get("detection_rate") == 1.0
                and certification_data.get("totals", {}).get("recovery_rate") == 1.0
                and certification_data.get("totals", {}).get("total_contract_violations_after") == 0
            )
        except (OSError, json.JSONDecodeError):
            certification_ok = False
        add(
            checks,
            "full_fault_certification",
            certification_ok,
            "All supported faults were detected and recovered by the hardened policy." if certification_ok else "Certification report exists but failed or is invalid.",
            certification,
        )
    else:
        add(checks, "full_fault_certification", False, "Run `make certification` to generate the six-fault release scorecard.", certification)

    evidence = ROOT / "artifacts" / "tracedrill-gate" / "gate.json"
    if evidence.exists():
        try:
            gate = json.loads(evidence.read_text())
            gate_ok = gate.get("status") == "passed"
        except (OSError, json.JSONDecodeError):
            gate_ok = False
        add(checks, "reliability_gate", gate_ok, "Deterministic baseline → fault → replay gate passed." if gate_ok else "Gate report exists but is invalid or failed.", evidence)
    else:
        add(checks, "reliability_gate", False, "Run `make reliability-gate` to generate CI/demo evidence.", evidence)

    readme = (ROOT / "README.md").read_text(errors="ignore") if (ROOT / "README.md").exists() else ""
    add(checks, "no_unmeasured_claims", "99.9%" not in readme and "production-ready" not in readme.lower(), "No obvious exaggerated production claims found." if ("99.9%" not in readme and "production-ready" not in readme.lower()) else "Review README for unsupported performance or production claims.", warning=True)

    screenshot_files = [
        path for path in (ROOT / "docs" / "screenshots").glob("*") if path.is_file()
    ] if (ROOT / "docs" / "screenshots").exists() else []
    add(
        checks,
        "screenshots",
        len(screenshot_files) >= 3,
        f"Found {len(screenshot_files)} screenshot(s)." if screenshot_files else "Capture product, SigNoz trace and dashboard/alert screenshots before submission.",
        ROOT / "docs" / "screenshots",
        warning=True,
    )
    video_files = [
        path for path in (ROOT / "demo" / "recordings").glob("*") if path.is_file()
    ] if (ROOT / "demo" / "recordings").exists() else []
    add(
        checks,
        "demo_video",
        bool(video_files),
        f"Found {len(video_files)} demo recording(s)." if video_files else "Record the final three-minute demo after live SigNoz verification.",
        ROOT / "demo" / "recordings",
        warning=True,
    )

    scan_secrets(checks)

    report = {
        "schema_version": "1.0",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "root": str(ROOT),
        "status": "ready" if all(item.status != "fail" for item in checks) else "blocked",
        "summary": {
            "pass": sum(item.status == "pass" for item in checks),
            "warn": sum(item.status == "warn" for item in checks),
            "fail": sum(item.status == "fail" for item in checks),
        },
        "checks": [asdict(item) for item in checks],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "ready" or args.allow_incomplete else 2


if __name__ == "__main__":
    raise SystemExit(main())
