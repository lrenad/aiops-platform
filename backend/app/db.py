import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(os.getenv("DB_PATH") or Path(__file__).resolve().parent.parent / "incidents.db")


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
    conn.commit()
    conn.close()


def save_incident(metric: str, value: float, threshold: float) -> dict:
    created_at = datetime.now(timezone.utc).isoformat()
    conn = _connect()
    cursor = conn.execute(
        "INSERT INTO incidents (created_at, metric, value, threshold) VALUES (?, ?, ?, ?)",
        (created_at, metric, value, threshold),
    )
    conn.commit()
    incident_id = cursor.lastrowid
    conn.close()
    return {
        "id": incident_id,
        "created_at": created_at,
        "metric": metric,
        "value": value,
        "threshold": threshold,
        "status": "open",
    }


def list_incidents(limit: int = 50) -> list:
    conn = _connect()
    rows = conn.execute(
        "SELECT * FROM incidents ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]