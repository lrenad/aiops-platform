import logging

import httpx
import pytest

import app.db as db
import app.main as main
import app.notify as notify

URL = "https://hooks.slack.test/services/SECRET"


@pytest.fixture
def slack(client, backends, monkeypatch):
    monkeypatch.setattr(notify, "SLACK_WEBHOOK_URL", URL)
    return backends


def texts(slack):
    return [message["text"] for _, message in slack.slack_posts]


def test_one_message_when_opened_and_one_when_resolved(client, slack, monkeypatch):
    for slack.cpu in (20.0, 35.0):
        client.post("/analyze")
    assert len(slack.slack_posts) == 1
    slack.cpu = 7.0
    monkeypatch.setattr(main, "QUIET_MINUTES", 0)
    client.post("/analyze")
    client.post("/analyze")
    opened, resolved = texts(slack)
    assert slack.slack_posts[0][0] == URL
    assert "*Incident 1 opened*\nCPU was 20.0%" in opened
    assert "*Incident 1 resolved*\nPeak CPU 35.0%, detections 2, lasted less than a minute." in resolved


def test_nothing_is_sent_without_a_webhook(client, backends):
    backends.cpu = 20.0
    client.post("/analyze")
    assert backends.slack_posts == []


@pytest.mark.parametrize("failure, status, logged", [
    (httpx.ConnectError(f"cannot reach {URL}"), 200, "ConnectError"),
    (httpx.InvalidURL(f"bad {URL}"), 200, "InvalidURL"),
    (None, 404, "HTTP 404"),
])
def test_slack_failure_keeps_the_incident_and_hides_the_url(client, slack, caplog, failure, status, logged):
    caplog.set_level(logging.DEBUG)
    slack.cpu, slack.slack_failure, slack.slack_status = 20.0, failure, status
    assert client.post("/analyze").json()["incident"]["id"] == 1
    assert len(db.list_incidents()) == 1
    assert logged in caplog.text
    assert "SECRET" not in caplog.text


def test_log_text_cannot_use_slack_markup():
    message = notify.opened_message({"id": 1, "summary": "ERROR <!channel> a & b"})
    assert "ERROR &lt;!channel&gt; a &amp; b" in message


def test_resolved_message_gives_duration():
    message = notify.resolved_message({
        "id": 4, "peak_value": 41.18, "detections": 7,
        "created_at": "2026-01-01T12:00:00.000000+00:00", "last_seen_at": "2026-01-01T12:07:10.000000+00:00"})
    assert "Peak CPU 41.2%, detections 7, lasted about 7 min." in message
