import sqlite3
import time

import httpx
import pytest

import app.db as db
import app.summary as summary

NOW = 10**18
MINUTE = 60 * 10**9


def lines(count, text, minutes_ago, service="shop"):
    return [(NOW - minutes_ago * MINUTE, service, text)] * count


def test_counts_only_the_recent_window():
    logs = summary.analyze_logs(
        lines(3, "ERROR timeout", 1) + lines(2, "WARNING slow", 4) + lines(7, "ERROR timeout", 6), NOW)
    assert (logs["errors"], logs["warnings"], logs["errors_before"]) == (3, 2, 7)


def test_errors_rank_first_and_numbers_are_grouped():
    logs = summary.analyze_logs(
        lines(9, "WARNING slow", 1) + lines(1, "ERROR failed after 10ms", 2) + lines(1, "ERROR failed after 25ms", 1), NOW)
    assert logs["top_messages"][0] == {
        "service": "shop", "level": "ERROR", "count": 2, "example": "ERROR failed after 25ms"}
    assert logs["top_messages"][1]["count"] == 9


def test_no_comparison_when_the_log_result_is_full(monkeypatch):
    monkeypatch.setattr(summary, "MAX_LOG_LINES", 3)
    assert summary.analyze_logs(lines(3, "ERROR timeout", 1), NOW)["errors_before"] is None


@pytest.mark.parametrize("errors, before, expected", [
    (20, 5, "up from 5"),
    (5, 0, "up from 0"),
    (4, 0, "similar"),  # too small a change to report
    (15, 10, "similar"),
    (5, 20, "down from 20"),
    (0, 0, "similar"),
    (9, None, "too many"),
])
def test_describe_change(errors, before, expected):
    assert summary.describe_change(errors, before).startswith(expected)


def test_summary_text():
    logs = summary.analyze_logs(lines(12, "ERROR database connection timeout", 1), NOW)
    assert summary.write_summary(28.76, 14.01, logs) == (
        "CPU was 28.8%, above the limit of 14.0%. Application logs from the last 5 minutes: errors 12, warnings 0."
        " Errors were up from 0 in the 5 minutes before that."
        ' Main message: "ERROR database connection timeout" from shop (count 12).')


def test_summary_without_any_log_lines():
    text = summary.write_summary(20, 14, summary.analyze_logs([], NOW))
    assert "errors 0, warnings 0" in text
    assert "Main message" not in text


def test_analyze_stores_summary_from_loki(client, backends):
    backends.cpu = 20.0
    recent = str(time.time_ns())
    backends.log_streams = [{"stream": {"service": "shop"}, "values": [[recent, "ERROR timeout"]] * 6}]
    incident = client.post("/analyze").json()["incident"]
    assert incident["logs"]["errors"] == 6
    assert "ERROR timeout" in incident["summary"]
    assert client.get("/incidents").json()["incidents"] == [incident]
    assert int(backends.loki_params["end"]) - int(backends.loki_params["start"]) == 10 * MINUTE


@pytest.mark.parametrize("failure", [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")])
def test_incident_is_saved_when_loki_is_down(client, backends, failure):
    backends.cpu, backends.loki_failure = 20.0, failure
    response = client.post("/analyze")
    assert response.status_code == 200
    incident = response.json()["incident"]
    assert incident["logs"] is None
    assert "Logs were unavailable" in incident["summary"]
    assert len(client.get("/incidents").json()["incidents"]) == 1


def test_loki_is_not_queried_when_cpu_is_normal(client, backends):
    client.post("/analyze")
    assert backends.loki_params is None


def test_old_database_is_upgraded_without_losing_incidents(monkeypatch, tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE incidents (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,"
                 " metric TEXT NOT NULL, value REAL NOT NULL, threshold REAL NOT NULL, status TEXT NOT NULL DEFAULT 'open')")
    conn.execute("INSERT INTO incidents (created_at, metric, value, threshold) VALUES ('t', 'cpu_percent', 20, 14)")
    conn.commit()
    conn.close()
    monkeypatch.setattr(db, "DB_PATH", path)
    db.init_db()
    db.init_db()  # upgrading twice must be harmless
    db.save_incident("cpu_percent", 30, 14, "text", {"errors": 1})
    new, old = db.list_incidents()
    assert (new["summary"], new["logs"]) == ("text", {"errors": 1})
    assert (old["value"], old["summary"], old["logs"]) == (20, None, None)
    assert (old["last_seen_at"], old["peak_value"], old["detections"]) == ("t", 20, 1)
