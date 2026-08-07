#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

API = "http://localhost:8001"


def fetch(path: str):
    with urllib.request.urlopen(API + path, timeout=5) as response:
        return json.load(response)


try:
    runs = fetch("/api/runs?limit=100")
except urllib.error.URLError as exc:
    raise SystemExit(f"TraceDrill API is not reachable at {API}: {exc.reason}") from exc
if not runs:
    raise SystemExit("No runs found. Execute scripts/run-drill.sh first.")

required_operations = {"scripted_model", "ticket_knowledge", "customer_lookup"}
failures: list[str] = []
for run in runs:
    if not run.get("trace_id"):
        failures.append(f"{run['run_id']}: missing trace_id")
    operations = {item["name"] for item in run.get("operations", [])}
    if not required_operations <= operations:
        failures.append(f"{run['run_id']}: missing operations {required_operations - operations}")
    if len(run.get("contracts", [])) != 6:
        failures.append(f"{run['run_id']}: expected six contracts")

print(json.dumps({"runs_checked": len(runs), "failures": failures}, indent=2))
sys.exit(1 if failures else 0)
