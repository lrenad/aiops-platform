import json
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
            status TEXT NOT NULL DEFAULT 'open',
            summary TEXT,
            logs TEXT
        )
        """
    )
    # Databases created before summaries existed lack these columns.
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(incidents)")}
    for column in ("summary", "logs"):
        if column not in existing:
            conn.execute(f"ALTER TABLE incidents ADD COLUMN {column} TEXT")
    conn.commit()
    conn.close()


def _to_dict(row) -> dict:
    incident = dict(row)
    incident["logs"] = json.loads(incident["logs"]) if incident["logs"] else None
    return incident


def save_incident(metric: str, value: float, threshold: float, summary: str, logs: dict | None) -> dict:
    created_at = datetime.now(timezone.utc).isoformat()
    conn = _connect()
    cursor = conn.execute(
        "INSERT INTO incidents (created_at, metric, value, threshold, summary, logs) VALUES (?, ?, ?, ?, ?, ?)",
        (created_at, metric, value, threshold, summary, json.dumps(logs) if logs else None),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM incidents WHERE id = ?", (cursor.lastrowid,)).fetchone()
    conn.close()
    return _to_dict(row)


def list_incidents(limit: int = 50) -> list:
    conn = _connect()
    rows = conn.execute(
        "SELECT * FROM incidents ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [_to_dict(row) for row in rows]
