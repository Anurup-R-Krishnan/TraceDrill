from __future__ import annotations

import hashlib
import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from tracedrill.domain.models import LiveCertificationReport
from tracedrill.domain.reporting import SARIF_SCHEMA, write_json, write_text


def live_certification_junit_xml(report: LiveCertificationReport) -> str:
    check_count = len(report.checks) + sum(len(case.checks) for case in report.cases)
    failures = sum(not passed for passed in report.checks.values()) + sum(
        not passed for case in report.cases for passed in case.checks.values()
    )
    suite = ET.Element(
        "testsuite",
        {
            "name": "TraceDrill live SigNoz certification",
            "tests": str(check_count),
            "failures": str(failures),
            "errors": "0",
        },
    )
    for name, passed in report.checks.items():
        testcase = ET.SubElement(
            suite,
            "testcase",
            {"classname": "tracedrill.signoz", "name": name},
        )
        if not passed:
            ET.SubElement(
                testcase,
                "failure",
                {"type": "LiveIntegrationFailure", "message": f"Live check failed: {name}"},
            )
    for case in report.cases:
        for name, passed in case.checks.items():
            testcase = ET.SubElement(
                suite,
                "testcase",
                {"classname": f"tracedrill.signoz.{case.fault}", "name": name},
            )
            if not passed:
                ET.SubElement(
                    testcase,
                    "failure",
                    {
                        "type": "TelemetryGroundingFailure",
                        "message": f"{case.fault}: live check failed: {name}",
                    },
                )
    output = ET.SubElement(suite, "system-out")
    output.text = json.dumps(report.model_dump(mode="json"), sort_keys=True)
    return ET.tostring(suite, encoding="unicode", xml_declaration=True)


def live_certification_sarif(report: LiveCertificationReport) -> dict[str, Any]:
    rules = [
        {
            "id": "signoz_live_check",
            "name": "signoz_live_check",
            "shortDescription": {"text": "Required SigNoz integration check must pass."},
            "defaultConfiguration": {"level": "error"},
        },
        {
            "id": "telemetry_grounding",
            "name": "telemetry_grounding",
            "shortDescription": {"text": "Fault and recovery runs must be grounded in matching SigNoz telemetry."},
            "defaultConfiguration": {"level": "error"},
        },
    ]
    results: list[dict[str, Any]] = []
    for name, passed in report.checks.items():
        if passed:
            continue
        results.append(
            {
                "ruleId": "signoz_live_check",
                "level": "error",
                "message": {"text": f"Live SigNoz check failed: {name}"},
                "locations": [
                    {"physicalLocation": {"artifactLocation": {"uri": "tracedrill://signoz/live-certification"}}}
                ],
            }
        )
    for case in report.cases:
        for name, passed in case.checks.items():
            if passed:
                continue
            results.append(
                {
                    "ruleId": "telemetry_grounding",
                    "level": "error",
                    "message": {"text": f"{case.fault}: {name} failed."},
                    "locations": [
                        {
                            "physicalLocation": {
                                "artifactLocation": {
                                    "uri": f"tracedrill://signoz/live-certification/{case.fault}"
                                }
                            }
                        }
                    ],
                }
            )
    return {
        "$schema": SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "TraceDrill Live SigNoz Certification",
                        "semanticVersion": "0.6.0",
                        "rules": rules,
                    }
                },
                "results": results,
                "properties": {
                    "status": report.status,
                    "grounding_rate": report.totals.get("grounding_rate", 0.0),
                    "protocol_version": report.protocol_version,
                    "server_version": report.server_version,
                },
            }
        ],
    }


def live_certification_html(report: LiveCertificationReport) -> str:
    overall_rows = "".join(
        f"<tr><td>{html.escape(name.replace('_', ' ').title())}</td>"
        f"<td class={'pass' if passed else 'fail'}>{'PASS' if passed else 'FAIL'}</td></tr>"
        for name, passed in report.checks.items()
    )
    case_rows = "".join(
        f"<tr><td>{html.escape(str(case.fault))}</td>"
        f"<td class={'pass' if case.checks.get('fault_trace_verified') else 'fail'}>"
        f"{'PASS' if case.checks.get('fault_trace_verified') else 'FAIL'}</td>"
        f"<td class={'pass' if case.checks.get('fault_logs_verified') else 'fail'}>"
        f"{'PASS' if case.checks.get('fault_logs_verified') else 'FAIL'}</td>"
        f"<td class={'pass' if case.checks.get('fault_incident_grounded') else 'fail'}>"
        f"{'PASS' if case.checks.get('fault_incident_grounded') else 'FAIL'}</td>"
        f"<td class={'pass' if case.checks.get('hardened_trace_verified') else 'fail'}>"
        f"{'PASS' if case.checks.get('hardened_trace_verified') else 'FAIL'}</td>"
        f"<td class={'pass' if case.checks.get('hardened_logs_verified') else 'fail'}>"
        f"{'PASS' if case.checks.get('hardened_logs_verified') else 'FAIL'}</td></tr>"
        for case in report.cases
    )
    grounding_rate = float(report.totals.get("grounding_rate", 0.0)) * 100
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>TraceDrill Live SigNoz Certification</title><style>
:root{{--navy:#0b1f3a;--blue:#1d4ed8;--teal:#0f9d88;--line:#dbe4ef;--muted:#64748b;--bg:#f4f7fb;--danger:#b42318;--success:#137a55}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:#24344c;font-family:Inter,system-ui,sans-serif}}header{{padding:26px 5vw;background:#fff;border-bottom:1px solid var(--line)}}header strong{{font-size:22px;color:var(--navy)}}header span{{display:block;color:var(--muted);margin-top:4px;font-size:12px}}main{{width:min(1160px,92vw);margin:34px auto 70px}}.hero{{padding:38px;border-radius:18px;background:linear-gradient(120deg,#0b1f3a,#164e63);color:#fff}}h1{{font-size:38px;margin:8px 0}}.hero p{{color:#dce8f7;max-width:780px;line-height:1.65}}.cards{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:18px 0}}.card,section{{background:#fff;border:1px solid var(--line);border-radius:14px;padding:20px}}.card span{{display:block;color:var(--muted);text-transform:uppercase;font-size:9px;font-weight:900}}.card strong{{display:block;font-size:24px;color:var(--navy);margin-top:6px}}section{{margin-top:16px}}table{{width:100%;border-collapse:collapse;font-size:12px}}th,td{{padding:13px;text-align:left;border-bottom:1px solid var(--line)}}th{{font-size:9px;text-transform:uppercase;color:var(--muted);background:#f7f9fc}}.pass{{color:var(--success);font-weight:900}}.fail{{color:var(--danger);font-weight:900}}.note{{color:var(--muted);font-size:12px;line-height:1.6}}footer{{text-align:center;color:var(--muted);font-size:11px;margin-top:24px}}@media(max-width:760px){{.cards{{grid-template-columns:1fr 1fr}}h1{{font-size:30px}}}}
</style></head><body><header><strong>TraceDrill</strong><span>Live OpenTelemetry and SigNoz release evidence</span></header><main>
<div class="hero"><span>MCP {html.escape(report.protocol_version or 'unverified')} · SigNoz MCP {html.escape(report.server_version or 'unverified')}</span><h1>{html.escape(report.status.upper())}: live observability certification</h1><p>This dossier proves that the deterministic reliability suite is not only correct locally: each fault and recovery run must appear in the connected SigNoz instance with matching trace and log evidence, safe metric labels, required dashboards, and required alerts.</p></div>
<div class="cards"><div class="card"><span>Grounding rate</span><strong>{grounding_rate:.0f}%</strong></div><div class="card"><span>Faults grounded</span><strong>{report.totals.get('faults_grounded', 0)}/{report.totals.get('faults_tested', 0)}</strong></div><div class="card"><span>Metrics found</span><strong>{report.totals.get('metrics_present', 0)}</strong></div><div class="card"><span>Assets found</span><strong>{report.totals.get('dashboards_present', 0) + report.totals.get('alerts_present', 0)}</strong></div></div>
<section><h2>Release checks</h2><table><thead><tr><th>Check</th><th>Status</th></tr></thead><tbody>{overall_rows}</tbody></table></section>
<section><h2>Per-fault telemetry grounding</h2><table><thead><tr><th>Fault</th><th>Fault trace</th><th>Fault logs</th><th>Root cause</th><th>Recovery trace</th><th>Recovery logs</th></tr></thead><tbody>{case_rows}</tbody></table></section>
<section><h2>Evidence boundary</h2><p class="note">A PASS requires evidence returned by the live SigNoz MCP server. Local SQLite outcomes cannot satisfy trace or log checks. Metrics intentionally exclude run IDs and are verified separately for presence and forbidden high-cardinality labels.</p></section>
<footer>Live evidence is reported only when it matches the selected run.</footer></main></body></html>"""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_live_certification_bundle(report: LiveCertificationReport, output: Path) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "live-certification.json", report.model_dump(mode="json"))
    write_text(output / "junit.xml", live_certification_junit_xml(report))
    write_json(output / "results.sarif", live_certification_sarif(report))
    write_text(output / "index.html", live_certification_html(report))
    for case in report.cases:
        write_json(output / "cases" / f"{case.fault}.json", case.model_dump(mode="json"))
    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": report.status,
        "protocol_version": report.protocol_version,
        "server_version": report.server_version,
        "checks": report.checks,
        "files": {},
    }
    for path in sorted(output.rglob("*")):
        if path.is_file() and path.name != "manifest.json":
            manifest["files"][str(path.relative_to(output))] = {
                "sha256": _sha256(path),
                "bytes": path.stat().st_size,
            }
    write_json(output / "manifest.json", manifest)
    return manifest
