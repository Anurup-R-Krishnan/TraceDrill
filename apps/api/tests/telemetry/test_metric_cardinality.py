from pathlib import Path


API_ROOT = Path(__file__).resolve().parents[2]


def test_metric_definitions_do_not_use_run_or_trace_ids_as_labels():
    source = (API_ROOT / "src/tracedrill/application/run_service.py").read_text()
    metrics_source = (API_ROOT / "src/tracedrill/observability/metrics.py").read_text()
    combined = source + metrics_source
    forbidden_label_fragments = [
        '"run_id":',
        '"trace_id":',
        '"customer_id":',
        '"ticket_id":',
        '"prompt":',
    ]
    for fragment in forbidden_label_fragments:
        assert fragment not in combined
