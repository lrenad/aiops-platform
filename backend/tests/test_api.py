import httpx
import pytest

import app.db as db
import app.main as main

CPU_ENDPOINTS = [("GET", "/metrics/cpu"), ("GET", "/anomalies"), ("POST", "/analyze")]


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_cpu_is_rounded(client, backends):
    backends.cpu = 12.3456
    assert client.get("/metrics/cpu").json() == {"metric": "cpu_percent", "value": 12.35}


def test_anomalies_reports_without_saving(client, backends):
    backends.cpu = 20.0
    body = client.get("/anomalies").json()
    assert body["is_anomaly"] is True
    assert body["decided_by"] == "z_score"
    assert body["limit"] == 14.0
    assert body["detectors"]["rolling_limit"] == 13.0
    assert client.get("/incidents").json() == {"incidents": []}


def test_missing_history_still_gives_a_decision(client, backends):
    backends.cpu, backends.history = 20.0, []
    body = client.get("/anomalies").json()
    assert body["is_anomaly"] is True
    assert body["detectors"]["rolling"] is None


def test_analyze_saves_incident_for_anomaly(client, backends):
    backends.cpu = 20.0
    incident = client.post("/analyze").json()["incident"]
    assert (incident["value"], incident["threshold"], incident["status"]) == (20.0, 14.0, "open")
    assert client.get("/incidents").json()["incidents"] == [incident]


def test_analyze_saves_nothing_when_normal(client):
    body = client.post("/analyze").json()
    assert body["is_anomaly"] is False
    assert body["incident"] is None
    assert client.get("/incidents").json() == {"incidents": []}


def test_incidents_newest_first_with_limit(client):
    for value in (20.0, 21.0, 22.0):
        db.save_incident("cpu_percent", value, 14.0, "text", None)
    incidents = client.get("/incidents", params={"limit": 2}).json()["incidents"]
    assert [incident["value"] for incident in incidents] == [22.0, 21.0]


@pytest.mark.parametrize("method, path", CPU_ENDPOINTS)
def test_prometheus_unreachable_returns_502(client, backends, method, path):
    backends.failure = httpx.ConnectError("refused")
    response = client.request(method, path)
    assert response.status_code == 502
    assert "Prometheus" in response.json()["detail"]


@pytest.mark.parametrize("method, path", CPU_ENDPOINTS)
@pytest.mark.parametrize("samples", [None, 2])
def test_too_few_samples_returns_503(client, backends, method, path, samples):
    backends.samples = samples
    assert client.request(method, path).status_code == 503


@pytest.mark.parametrize("method, path", CPU_ENDPOINTS)
def test_no_cpu_data_returns_404(client, backends, method, path):
    backends.cpu = None
    assert client.request(method, path).status_code == 404


def test_missing_detector_files_return_503(client, monkeypatch):
    monkeypatch.setattr(main, "FOREST", None)
    response = client.get("/anomalies")
    assert response.status_code == 503
    assert "train.py" in response.json()["detail"]


def test_logs_are_merged_newest_first_and_limited(client, backends):
    backends.log_streams = [
        {"values": [["1000000000", "first"], ["3000000000", "third"]]},
        {"values": [["2000000000", "second"]]},
    ]
    body = client.get("/logs", params={"limit": 2}).json()
    assert [line["message"] for line in body["logs"]] == ["third", "second"]
    assert body["logs"][0]["time"] == "1970-01-01T00:00:03+00:00"


def test_logs_filters_reach_loki(client, backends):
    client.get("/logs", params={"service": "loki", "level": "ERROR", "limit": 5})
    assert backends.loki_params == {"query": '{service="loki"} |= "ERROR"', "limit": 5}


def test_loki_error_returns_502(client, backends):
    backends.status = 500
    response = client.get("/logs")
    assert response.status_code == 502
    assert "Loki" in response.json()["detail"]


@pytest.mark.parametrize("path", [
    '/logs?service=x"} or {a="b',  # must not be able to alter the LogQL query
    "/logs?level=DEBUG",
    "/logs?limit=0",
    "/logs?limit=201",
    "/incidents?limit=0",
    "/incidents?limit=201",
])
def test_invalid_input_returns_422(client, path):
    assert client.get(path).status_code == 422
