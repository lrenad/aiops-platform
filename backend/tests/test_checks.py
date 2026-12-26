"""Grouping anomalies into incidents, and the automatic check loop."""
import logging
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest

import app.db as db
import app.main as main


@pytest.fixture
def clock(monkeypatch):
    """Controls the database's idea of the current time."""
    class Clock:
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)

        def advance(self, minutes):
            self.now += timedelta(minutes=minutes)

    clock = Clock()
    monkeypatch.setattr(db, "_now", lambda: clock.now)
    return clock


def incidents(client):
    return client.get("/incidents").json()["incidents"]


def test_one_spike_is_one_incident(client, backends, clock):
    for backends.cpu in (20.0, 35.0, 25.0):
        client.post("/analyze")
        clock.advance(1)
    [incident] = incidents(client)
    assert (incident["value"], incident["peak_value"], incident["detections"]) == (20.0, 35.0, 3)
    assert incident["created_at"] < incident["last_seen_at"]
    assert incident["status"] == "open"


def test_short_dip_does_not_split_an_incident(client, backends, clock):
    for backends.cpu in (20.0, 7.0, 20.0):
        client.post("/analyze")
        clock.advance(2)
    [incident] = incidents(client)
    assert (incident["detections"], incident["status"]) == (2, "open")


def test_incident_resolves_after_quiet_time(client, backends, clock):
    backends.cpu = 20.0
    client.post("/analyze")
    backends.cpu = 7.0
    clock.advance(5)
    client.post("/analyze")
    assert incidents(client)[0]["status"] == "open"  # exactly 5 minutes is not over yet
    clock.advance(1)
    client.post("/analyze")
    [incident] = incidents(client)
    assert incident["status"] == "resolved"
    assert incident["resolved_at"] > incident["last_seen_at"]


def test_anomaly_after_a_gap_opens_a_new_incident(client, backends, clock):
    """For example after the laptop slept with an incident open."""
    backends.cpu = 20.0
    client.post("/analyze")
    clock.advance(60)
    client.post("/analyze")
    assert [incident["status"] for incident in incidents(client)] == ["open", "resolved"]


def test_unreliable_reading_does_not_resolve_an_incident(client, backends, clock):
    backends.cpu = 20.0
    client.post("/analyze")
    clock.advance(60)
    backends.samples = 0
    assert client.post("/analyze").status_code == 503
    assert incidents(client)[0]["status"] == "open"


def test_logs_are_read_only_when_an_incident_opens(client, backends):
    backends.cpu = 20.0
    client.post("/analyze")
    backends.loki_params = None
    client.post("/analyze")
    assert backends.loki_params is None


def wait_for(condition):
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def test_checks_run_automatically(client, backends, monkeypatch):
    monkeypatch.setattr(main, "CHECK_INTERVAL_SECONDS", 0.01)
    backends.cpu = 20.0
    with client:
        wait_for(lambda: incidents(client) and incidents(client)[0]["detections"] >= 3)
    assert len(incidents(client)) == 1


@pytest.mark.parametrize("failure", [httpx.ConnectError("refused"), RuntimeError("unexpected")])
def test_checks_recover_and_log_a_lasting_problem_once(client, backends, monkeypatch, caplog, failure):
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    monkeypatch.setattr(main, "CHECK_INTERVAL_SECONDS", 0.01)
    backends.cpu, backends.failure = 20.0, failure
    with client:
        time.sleep(0.2)
        backends.failure = None
        wait_for(lambda: incidents(client))
        wait_for(lambda: "working again" in caplog.text)
    assert caplog.text.count("Automatic check failed") == 1


def test_automatic_checks_can_be_turned_off(client, backends, monkeypatch):
    monkeypatch.setattr(main, "CHECK_INTERVAL_SECONDS", 0)
    backends.cpu = 20.0
    with client:
        time.sleep(0.1)
    assert incidents(client) == []
