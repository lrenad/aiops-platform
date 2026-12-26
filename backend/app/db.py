import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

DB_PATH = Path(os.getenv("DB_PATH") or Path(__file__).resolve().parent.parent / "incidents.db")


# Columns added after the first version, so older databases can be upgraded.
ADDED_COLUMNS = {
    "summary": "TEXT",
    "logs": "TEXT",
    "last_seen_at": "TEXT",
    "peak_value": "REAL",
    "detections": "INTEGER NOT NULL DEFAULT 1",
    "resolved_at": "TEXT",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _text(time: datetime) -> str:
    # Fixed width, so times stored as text also sort and compare correctly.
    return time.isoformat(timespec="microseconds")


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = _connect()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS incidents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            metric TEXT NOT NULL,
            value REAL NOT NULL,
            threshold REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
        )
        """
    )
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(incidents)")}
    for column, definition in ADDED_COLUMNS.items():
        if column not in existing:
            conn.execute(f"ALTER TABLE incidents ADD COLUMN {column} {definition}")
    conn.execute("UPDATE incidents SET last_seen_at = created_at WHERE last_seen_at IS NULL")
    conn.execute("UPDATE incidents SET peak_value = value WHERE peak_value IS NULL")
    conn.commit()
    conn.close()


def _to_dict(row) -> dict:
    incident = dict(row)
    incident["logs"] = json.loads(incident["logs"]) if incident["logs"] else None
    return incident


def save_incident(metric: str, value: float, threshold: float, summary: str, logs: dict | None) -> dict:
    now = _text(_now())
    conn = _connect()
    cursor = conn.execute(
        "INSERT INTO incidents (created_at, last_seen_at, metric, value, peak_value, threshold, summary, logs)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (now, now, metric, value, value, threshold, summary, json.dumps(logs) if logs else None),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM incidents WHERE id = ?", (cursor.lastrowid,)).fetchone()
    conn.close()
    return _to_dict(row)


def extend_open_incident(metric: str, value: float) -> dict | None:
    """Add a detection to the open incident for this metric. Returns None if there is none."""
    conn = _connect()
    row = conn.execute(
        "SELECT id FROM incidents WHERE metric = ? AND status = 'open' ORDER BY id DESC LIMIT 1", (metric,)
    ).fetchone()
    if row:
        conn.execute(
            "UPDATE incidents SET last_seen_at = ?, peak_value = MAX(peak_value, ?), detections = detections + 1"
            " WHERE id = ?",
            (_text(_now()), value, row["id"]),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM incidents WHERE id = ?", (row["id"],)).fetchone()
    conn.close()
    return _to_dict(row) if row else None


def resolve_quiet_incidents(metric: str, quiet_minutes: float) -> list:
    """Resolve open incidents with no detection in the last quiet_minutes, and return them."""
    now = _now()
    conn = _connect()
    rows = conn.execute(
        "SELECT id FROM incidents WHERE metric = ? AND status = 'open' AND last_seen_at < ?",
        (metric, _text(now - timedelta(minutes=quiet_minutes))),
    ).fetchall()
    for row in rows:
        conn.execute(
            "UPDATE incidents SET status = 'resolved', resolved_at = ? WHERE id = ?", (_text(now), row["id"])
        )
    conn.commit()
    resolved = [
        _to_dict(conn.execute("SELECT * FROM incidents WHERE id = ?", (row["id"],)).fetchone()) for row in rows
    ]
    conn.close()
    return resolved


def count_open_incidents() -> int:
    conn = _connect()
    count = conn.execute("SELECT COUNT(*) FROM incidents WHERE status = 'open'").fetchone()[0]
    conn.close()
    return count


def list_incidents(limit: int = 50) -> list:
    conn = _connect()
    rows = conn.execute(
        "SELECT * FROM incidents ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [_to_dict(row) for row in rows]
