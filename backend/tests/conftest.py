"""Shared fixtures. No test needs Prometheus, Loki, or the trained model file."""
import tempfile
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import app.db as db

# app.main creates the database on import, so point it away from the real one first.
_import_dir = tempfile.TemporaryDirectory()
db.DB_PATH = Path(_import_dir.name) / "import.db"

import app.main as main  # noqa: E402
import app.notify as notify  # noqa: E402

QUIET_HISTORY = [7.0] * 121


class FakeForest:
    """Stands in for the trained Isolation Forest: flags CPU above 13%."""

    def predict(self, frame):
        return [-1 if value > 13 else 1 for value in frame["cpu_percent"]]


class FakeBackends:
    """Answers the API's Prometheus and Loki requests with values set by the test."""

    def __init__(self):
        self.cpu = 7.0
        self.history = QUIET_HISTORY
        self.samples = 4
        self.log_streams = []
        self.failure = None
        self.status = 200
        self.loki_failure = None
        self.loki_params = None
        self.slack_posts = []
        self.slack_failure = None
        self.slack_status = 200

    def get(self, url, params, timeout):
        if self.failure:
            raise self.failure
        if url.startswith(main.LOKI_URL):
            if self.loki_failure:
                raise self.loki_failure
            self.loki_params = params
            result = self.log_streams
        elif url.endswith("/query_range"):
            result = [{"values": [[0, str(value)] for value in self.history]}] if self.history else []
        else:
            value = self.samples if params["query"] == main.COVERAGE_QUERY else self.cpu
            result = [] if value is None else [{"value": [0, str(value)]}]
        return httpx.Response(self.status, json={"data": {"result": result}}, request=httpx.Request("GET", url))


    def post(self, url, json, timeout):
        self.slack_posts.append((url, json))
        if self.slack_failure:
            raise self.slack_failure
        return httpx.Response(self.slack_status, request=httpx.Request("POST", url))


@pytest.fixture
def backends(monkeypatch):
    fake = FakeBackends()
    monkeypatch.setattr(main.httpx, "get", fake.get)
    # Tests must never post to a real channel, even if the variable is set.
    monkeypatch.setattr(main.httpx, "post", fake.post)
    monkeypatch.setattr(notify, "SLACK_WEBHOOK_URL", "")
    return fake


@pytest.fixture
def client(monkeypatch, tmp_path, backends):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(main, "BASELINE", {"cpu_mean": 8.0, "cpu_std": 2.0})  # z-score limit 14.0
    monkeypatch.setattr(main, "FOREST", FakeForest())
    db.init_db()
    return TestClient(main.app)
