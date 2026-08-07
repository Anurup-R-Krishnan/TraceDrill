from __future__ import annotations

import hashlib
import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from tracedrill.domain.models import DemoStory, RunRecord
from tracedrill.domain.reporting import (
    gate_junit_xml,
    gate_payload,
    gate_sarif,
    run_payload,
    write_json,
    write_text,
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _violations(run: RunRecord) -> list[str]:
    return [item.name for item in run.contracts if not item.passed]


def signoz_evidence_verified(story: DemoStory) -> bool:
    incident = story.incident
    if incident is None or incident.status != "completed" or not incident.probable_root_cause:
        return False
    signals = set(incident.verified_signals)
    return "trace" in signals and "logs" in signals


def _run_card(label: str, run: RunRecord) -> str:
    outcome = html.escape(str(run.outcome or run.status))
    violations = _violations(run)
    violation_text = ", ".join(violations) if violations else "None"
    trace = (
        f'<a href="{html.escape(run.signoz_trace_url)}">Open SigNoz trace</a>'
        if run.signoz_trace_url
        else "Trace link unavailable"
    )
    return f"""
    <article class="run-card">
      <div class="run-label">{html.escape(label)}</div>
      <h3>{html.escape(run.run_id)}</h3>
      <div class="pill pill-{outcome}">{outcome}</div>
      <dl>
        <div><dt>Policy</dt><dd>{html.escape(run.policy_version)}</dd></div>
        <div><dt>Duration</dt><dd>{round(run.duration_ms or 0)} ms</dd></div>
        <div><dt>Attempts</dt><dd>{run.max_tool_attempts}</dd></div>
        <div><dt>Violations</dt><dd>{html.escape(violation_text)}</dd></div>
      </dl>
      <p>{html.escape(run.summary)}</p>
      <small>{trace}</small>
    </article>
    """


def demo_html(story: DemoStory, manifest: dict[str, Any]) -> str:
    local_pass = story.status == "passed"
    signoz_pass = signoz_evidence_verified(story)
    incident = story.incident
    incident_html = ""
    if incident:
        evidence_rows = "".join(
            f"<tr><td>{html.escape(item.signal)}</td><td>{'Verified' if item.verified else 'Unverified'}</td>"
            f"<td>{html.escape(item.result_summary)}</td></tr>"
            for item in incident.evidence
        )
        incident_html = f"""
        <section>
          <div class="section-title"><span>04</span><h2>SigNoz MCP investigation</h2></div>
          <div class="evidence-status {'verified' if signoz_pass else 'pending'}">
            <strong>{html.escape(incident.status)}</strong>
            <p>{html.escape(incident.summary)}</p>
          </div>
          <table><thead><tr><th>Signal</th><th>Status</th><th>Returned evidence</th></tr></thead>
          <tbody>{evidence_rows or '<tr><td colspan="3">No evidence returned.</td></tr>'}</tbody></table>
        </section>
        """

    comparison = story.comparison
    generated = html.escape(str(manifest["generated_at"]))
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>TraceDrill Judge Evidence</title>
<style>
:root{{--navy:#0b1f3a;--blue:#2563eb;--teal:#0f9d88;--line:#dbe4ef;--muted:#64748b;--bg:#f5f8fc;--danger:#b42318;--success:#137a55}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:#24344c;font-family:Inter,ui-sans-serif,system-ui,-apple-system,sans-serif}}
header{{background:#fff;border-bottom:1px solid var(--line);padding:24px 5vw;display:flex;justify-content:space-between;gap:24px;align-items:center}}
header strong{{font-size:22px;color:var(--navy)}} header span{{display:block;color:var(--muted);font-size:12px;margin-top:4px}}
main{{width:min(1180px,92vw);margin:36px auto 70px}} .hero{{background:linear-gradient(120deg,#0b1f3a,#173b67);color:#fff;border-radius:18px;padding:40px;margin-bottom:24px}}
.hero h1{{font-size:42px;line-height:1.08;margin:8px 0 14px}} .hero p{{max-width:780px;color:#dce8f7;line-height:1.7}}
.badges{{display:flex;gap:9px;flex-wrap:wrap;margin-top:24px}} .badge{{padding:7px 11px;border-radius:999px;background:rgba(255,255,255,.12);font-size:11px;font-weight:800}}
section{{background:#fff;border:1px solid var(--line);border-radius:16px;padding:26px;margin-top:18px}} .section-title{{display:flex;align-items:center;gap:10px;margin-bottom:18px}}
.section-title span{{display:grid;place-items:center;width:28px;height:28px;border-radius:50%;background:#eaf1ff;color:var(--blue);font-weight:900;font-size:11px}} .section-title h2{{font-size:18px;color:var(--navy);margin:0}}
.status-grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}} .status-card{{border:1px solid var(--line);border-radius:12px;padding:17px}} .status-card span{{font-size:10px;text-transform:uppercase;color:var(--muted);font-weight:900}} .status-card strong{{display:block;margin-top:7px;font-size:18px;color:var(--navy)}}
.runs{{display:grid;grid-template-columns:repeat(3,1fr);gap:13px}} .run-card{{position:relative;border:1px solid var(--line);border-radius:12px;padding:18px}} .run-label{{color:var(--blue);font-size:10px;text-transform:uppercase;font-weight:900}} .run-card h3{{font-family:monospace;font-size:12px;margin:8px 0 12px}}
.pill{{display:inline-flex;padding:5px 9px;border-radius:999px;font-size:10px;text-transform:uppercase;font-weight:900}} .pill-completed{{background:#e7f7f0;color:var(--success)}} .pill-failed{{background:#ffedef;color:var(--danger)}}
dl{{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:15px 0}} dl div{{border:1px solid #edf1f6;border-radius:8px;padding:9px}} dt{{font-size:9px;text-transform:uppercase;color:var(--muted);font-weight:900}} dd{{margin:3px 0 0;font-size:11px;font-weight:800}} .run-card p{{font-size:12px;line-height:1.55;color:var(--muted)}}
.comparison{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}} .comparison div{{border:1px solid var(--line);border-radius:10px;padding:14px}} .comparison span{{display:block;font-size:9px;text-transform:uppercase;color:var(--muted);font-weight:900}} .comparison strong{{display:block;font-size:21px;color:var(--navy);margin-top:5px}}
.evidence-status{{border-left:4px solid #c37b00;padding:13px 16px;background:#fff9ed;margin-bottom:14px}} .evidence-status.verified{{border-color:var(--success);background:#edf9f4}} .evidence-status p{{margin:5px 0 0;color:var(--muted);line-height:1.55}}
table{{width:100%;border-collapse:collapse;font-size:11px}} th,td{{text-align:left;border-bottom:1px solid var(--line);padding:11px;vertical-align:top}} th{{background:#f7f9fc;color:var(--muted);text-transform:uppercase;font-size:9px}}
footer{{text-align:center;color:var(--muted);font-size:11px;margin-top:24px}} a{{color:var(--blue);font-weight:800;text-decoration:none}}
@media(max-width:850px){{.runs,.status-grid,.comparison{{grid-template-columns:1fr}} .hero h1{{font-size:34px}}}}
</style>
</head>
<body>
<header><div><strong>TraceDrill</strong><span>Deterministic AI-agent reliability evidence</span></div><div>Generated {generated}</div></header>
<main>
<section class="hero"><span>Agents of SigNoz · AI & Agent Observability</span><h1>Break the agent on purpose.<br>Prove the fix with telemetry.</h1><p>This evidence bundle captures the exact healthy baseline, controlled failure and fixed replay used in the judge demonstration. Local results are deterministic; SigNoz claims are separately marked as verified or pending.</p><div class="badges"><div class="badge">Seed {story.baseline.seed}</div><div class="badge">Fault {html.escape(str(story.fault.faults[0].type))}</div><div class="badge">Gate {'passed' if local_pass else 'failed'}</div><div class="badge">SigNoz {'verified' if signoz_pass else 'pending'}</div></div></section>
<section><div class="section-title"><span>01</span><h2>Evidence status</h2></div><div class="status-grid"><div class="status-card"><span>Deterministic gate</span><strong>{'Passed' if local_pass else 'Failed'}</strong></div><div class="status-card"><span>SigNoz trace + logs</span><strong>{'Verified' if signoz_pass else 'Not yet verified'}</strong></div><div class="status-card"><span>Submission state</span><strong>{html.escape(manifest['status'])}</strong></div></div></section>
<section><div class="section-title"><span>02</span><h2>Baseline → fault → replay</h2></div><div class="runs">{_run_card('Healthy baseline',story.baseline)}{_run_card('Injected failure',story.fault)}{_run_card('Fixed replay',story.replay)}</div></section>
<section><div class="section-title"><span>03</span><h2>Measured comparison</h2></div><div class="comparison"><div><span>Duration delta</span><strong>{round(comparison.duration_delta_ms or 0)} ms</strong></div><div><span>Attempt delta</span><strong>{comparison.attempt_delta:+d}</strong></div><div><span>Violation delta</span><strong>{comparison.violation_delta:+d}</strong></div><div><span>Recovery delta</span><strong>{comparison.recovery_delta:+d}</strong></div></div></section>
{incident_html}
<footer>Live SigNoz verification requires matching trace and log evidence for the failed run.</footer>
</main></body></html>"""


def write_demo_bundle(story: DemoStory, output: Path) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    gate = gate_payload(
        baseline=story.baseline,
        fault=story.fault,
        replay=story.replay,
        comparison=story.comparison,
    )
    write_json(output / "story.json", story.model_dump(mode="json"))
    write_json(output / "gate.json", gate)
    write_text(output / "junit.xml", gate_junit_xml(gate))
    write_json(output / "results.sarif", gate_sarif(gate))
    write_json(output / "comparison.json", story.comparison.model_dump(mode="json"))
    write_json(output / "runs" / "baseline.json", run_payload(story.baseline))
    write_json(output / "runs" / "fault.json", run_payload(story.fault))
    write_json(output / "runs" / "replay.json", run_payload(story.replay))
    if story.incident:
        write_json(output / "incident.json", story.incident.model_dump(mode="json"))

    signoz_verified = signoz_evidence_verified(story)
    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": (
            "verified"
            if story.status == "passed" and signoz_verified
            else "local_gate_passed_signoz_pending"
            if story.status == "passed"
            else "failed"
        ),
        "checks": {
            "local_gate_passed": story.status == "passed",
            "signoz_trace_and_logs_verified": signoz_verified,
            "incident_requested": story.incident is not None,
        },
        "run_ids": {
            "baseline": story.baseline.run_id,
            "fault": story.fault.run_id,
            "replay": story.replay.run_id,
        },
        "files": {},
    }
    write_text(output / "index.html", demo_html(story, manifest))
    for path in sorted(output.rglob("*")):
        if path.is_file() and path.name != "manifest.json":
            manifest["files"][str(path.relative_to(output))] = {
                "sha256": _sha256(path),
                "bytes": path.stat().st_size,
            }
    write_json(output / "manifest.json", manifest)
    return manifest
