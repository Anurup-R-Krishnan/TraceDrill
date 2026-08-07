from __future__ import annotations

import hashlib
import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from tracedrill.domain.models import CertificationReport
from tracedrill.domain.reporting import SARIF_SCHEMA, write_json, write_text


def certification_junit_xml(report: CertificationReport) -> str:
    total = 1 + len(report.cases) * 2
    failures = int(not report.baseline_passed) + sum(
        int(not case.detected) + int(not case.recovered) for case in report.cases
    )
    suite = ET.Element(
        "testsuite",
        {
            "name": "TraceDrill full fault certification",
            "tests": str(total),
            "failures": str(failures),
            "errors": "0",
        },
    )
    baseline_case = ET.SubElement(
        suite, "testcase", {"classname": "tracedrill.certification", "name": "healthy_baseline"}
    )
    if not report.baseline_passed:
        ET.SubElement(
            baseline_case,
            "failure",
            {"type": "BaselineFailure", "message": "Healthy baseline did not pass all contracts."},
        )
    for case in report.cases:
        detected = ET.SubElement(
            suite,
            "testcase",
            {"classname": f"tracedrill.certification.{case.fault}", "name": "fault_detected"},
        )
        if not case.detected:
            ET.SubElement(
                detected,
                "failure",
                {"type": "DetectionFailure", "message": f"{case.fault} did not violate a contract."},
            )
        recovered = ET.SubElement(
            suite,
            "testcase",
            {"classname": f"tracedrill.certification.{case.fault}", "name": "hardened_policy_recovered"},
        )
        if not case.recovered:
            ET.SubElement(
                recovered,
                "failure",
                {
                    "type": "RecoveryFailure",
                    "message": f"{report.hardened_policy} did not recover {case.fault} cleanly.",
                },
            )
    out = ET.SubElement(suite, "system-out")
    out.text = json.dumps(report.model_dump(mode="json"), sort_keys=True)
    return ET.tostring(suite, encoding="unicode", xml_declaration=True)


def certification_sarif(report: CertificationReport) -> dict[str, Any]:
    rules = [
        {
            "id": "fault_detection",
            "name": "fault_detection",
            "shortDescription": {"text": "Injected fault must violate at least one reliability contract."},
            "defaultConfiguration": {"level": "error"},
        },
        {
            "id": "fault_recovery",
            "name": "fault_recovery",
            "shortDescription": {"text": "Hardened policy must recover with no contract violations."},
            "defaultConfiguration": {"level": "error"},
        },
    ]
    results: list[dict[str, Any]] = []
    for case in report.cases:
        if not case.detected:
            results.append(
                {
                    "ruleId": "fault_detection",
                    "level": "error",
                    "message": {"text": f"Fault {case.fault} was not detected."},
                    "locations": [{"physicalLocation": {"artifactLocation": {"uri": f"tracedrill://certification/{case.fault}"}}}],
                }
            )
        if not case.recovered:
            results.append(
                {
                    "ruleId": "fault_recovery",
                    "level": "error",
                    "message": {"text": f"Policy {report.hardened_policy} did not recover fault {case.fault}."},
                    "locations": [{"physicalLocation": {"artifactLocation": {"uri": f"tracedrill://certification/{case.fault}"}}}],
                }
            )
    return {
        "$schema": SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "TraceDrill Fault Certification",
                        "semanticVersion": "0.6.0",
                        "rules": rules,
                    }
                },
                "results": results,
                "properties": {
                    "status": report.status,
                    "detection_rate": report.totals["detection_rate"],
                    "recovery_rate": report.totals["recovery_rate"],
                },
            }
        ],
    }


def certification_html(report: CertificationReport) -> str:
    rows = "".join(
        f"<tr><td>{html.escape(str(case.fault))}</td>"
        f"<td class={'pass' if case.detected else 'fail'}>{'PASS' if case.detected else 'FAIL'}</td>"
        f"<td>{len([item for item in case.fault_run.contracts if not item.passed])}</td>"
        f"<td class={'pass' if case.recovered else 'fail'}>{'PASS' if case.recovered else 'FAIL'}</td>"
        f"<td>{case.hardened_run.recovery_count}</td>"
        f"<td>{round(case.comparison.duration_delta_ms or 0)} ms</td></tr>"
        for case in report.cases
    )
    detection = float(report.totals["detection_rate"]) * 100
    recovery = float(report.totals["recovery_rate"]) * 100
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>TraceDrill Reliability Certification</title><style>
:root{{--navy:#0b1f3a;--blue:#2563eb;--teal:#0f9d88;--line:#dbe4ef;--muted:#64748b;--bg:#f5f8fc;--danger:#b42318;--success:#137a55}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:#24344c;font-family:Inter,system-ui,sans-serif}}header{{padding:28px 5vw;background:#fff;border-bottom:1px solid var(--line)}}header strong{{font-size:22px;color:var(--navy)}}header span{{display:block;color:var(--muted);margin-top:4px;font-size:12px}}main{{width:min(1120px,92vw);margin:36px auto 70px}}.hero{{padding:38px;border-radius:18px;background:linear-gradient(120deg,#0b1f3a,#173b67);color:#fff}}h1{{font-size:40px;margin:8px 0}}.hero p{{color:#dce8f7;max-width:760px;line-height:1.65}}.cards{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:18px 0}}.card,section{{background:#fff;border:1px solid var(--line);border-radius:14px;padding:20px}}.card span{{display:block;color:var(--muted);text-transform:uppercase;font-size:9px;font-weight:900}}.card strong{{display:block;font-size:25px;color:var(--navy);margin-top:6px}}table{{width:100%;border-collapse:collapse;font-size:12px}}th,td{{padding:13px;text-align:left;border-bottom:1px solid var(--line)}}th{{font-size:9px;text-transform:uppercase;color:var(--muted);background:#f7f9fc}}.pass{{color:var(--success);font-weight:900}}.fail{{color:var(--danger);font-weight:900}}footer{{text-align:center;color:var(--muted);font-size:11px;margin-top:24px}}@media(max-width:760px){{.cards{{grid-template-columns:1fr 1fr}}h1{{font-size:32px}}}}
</style></head><body><header><strong>TraceDrill</strong><span>Full fault-catalog release certification</span></header><main>
<div class="hero"><span>Policy {html.escape(report.fault_policy)} → {html.escape(report.hardened_policy)}</span><h1>{html.escape(report.status.upper())}: {len(report.cases)} deterministic fault drills</h1><p>Every supported fault is injected under the vulnerable policy, verified through reliability contracts, then replayed with the hardened policy using the identical scenario and seed.</p></div>
<div class="cards"><div class="card"><span>Detection rate</span><strong>{detection:.0f}%</strong></div><div class="card"><span>Recovery rate</span><strong>{recovery:.0f}%</strong></div><div class="card"><span>Violations before</span><strong>{report.totals['total_contract_violations_before']}</strong></div><div class="card"><span>Violations after</span><strong>{report.totals['total_contract_violations_after']}</strong></div></div>
<section><h2>Fault certification matrix</h2><table><thead><tr><th>Fault</th><th>Detected</th><th>Violations before</th><th>Recovered</th><th>Recovery actions</th><th>Duration delta</th></tr></thead><tbody>{rows}</tbody></table></section>
<footer>Deterministic application evidence. Live SigNoz evidence is verified separately.</footer></main></body></html>"""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_certification_bundle(report: CertificationReport, output: Path) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "certification.json", report.model_dump(mode="json"))
    write_text(output / "junit.xml", certification_junit_xml(report))
    write_json(output / "results.sarif", certification_sarif(report))
    write_text(output / "index.html", certification_html(report))
    for case in report.cases:
        write_json(
            output / "cases" / f"{case.fault}.json",
            case.model_dump(mode="json"),
        )
    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": report.status,
        "faults_tested": len(report.cases),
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
