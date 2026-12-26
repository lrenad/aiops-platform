import json
from pathlib import Path

import app.main as main
from app.summary import LOG_QUERY

DASHBOARD = Path(__file__).parents[2] / "monitoring" / "grafana" / "dashboards" / "aiops-overview.json"


def read_metric(client, name):
    response = client.get("/metrics")
    assert response.status_code == 200
    [line] = [line for line in response.text.splitlines() if line.startswith(f"{name} ")]
    return float(line.split()[1])


def test_limit_and_open_incidents(client, backends):
    assert read_metric(client, "aiops_cpu_limit_percent") == 14.0
    assert read_metric(client, "aiops_open_incidents") == 0
    backends.cpu = 20.0
    client.post("/analyze")
    assert read_metric(client, "aiops_open_incidents") == 1


def test_metrics_work_without_detector_files(client, monkeypatch):
    monkeypatch.setattr(main, "BASELINE", None)
    limit = read_metric(client, "aiops_cpu_limit_percent")
    assert limit != limit  # NaN, so Grafana draws no line


def test_last_check_changes_only_when_a_check_succeeds(client, backends):
    main.LAST_CHECK_GAUGE.set(0)
    backends.samples = 0
    client.post("/analyze")
    assert read_metric(client, "aiops_last_successful_check_timestamp_seconds") == 0
    backends.samples = 4
    client.post("/analyze")
    assert read_metric(client, "aiops_last_successful_check_timestamp_seconds") > 0


def test_dashboard_uses_the_same_queries_as_the_backend(client):
    dashboard = json.loads(DASHBOARD.read_text())
    queries = [target["expr"] for panel in dashboard["panels"] for target in panel["targets"]]
    assert main.CPU_QUERY in queries
    log_selector = LOG_QUERY.split(" |~")[0]
    assert any(log_selector in query for query in queries)
    published = client.get("/metrics").text
    for name in ("aiops_cpu_limit_percent", "aiops_open_incidents", "aiops_last_successful_check_timestamp_seconds"):
        assert any(name in query for query in queries)
        assert name in published
