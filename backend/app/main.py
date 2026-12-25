import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException, Query

from app.db import init_db, list_incidents, save_incident
from app.summary import LOG_QUERY, MAX_LOG_LINES, WINDOW_MINUTES, analyze_logs, write_summary

PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://localhost:9090")
LOKI_URL = os.getenv("LOKI_URL", "http://localhost:3100")

CPU_QUERY = '100 - (avg(rate(node_cpu_seconds_total{mode="idle"}[1m])) * 100)'
COVERAGE_QUERY = 'count_over_time(up{job="mac-node"}[1m])'
DEFAULT_CPU_THRESHOLD = 30.0

MODEL_DIR = Path(os.getenv("MODEL_DIR") or Path(__file__).resolve().parents[2] / "ai-engine" / "models")
Z_LIMIT = 3.0
HISTORY_MINUTES = 30
MIN_HISTORY_POINTS = 40
MIN_SPREAD = 2.0
MIN_SAMPLES = 3

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="AIOps Platform API")
init_db()


def load_detectors():
    try:
        baseline = json.loads((MODEL_DIR / "baseline.json").read_text())
        forest = joblib.load(MODEL_DIR / "isolation_forest.joblib")
        return baseline, forest
    except FileNotFoundError:
        return None, None


BASELINE, FOREST = load_detectors()


def check_coverage():
    try:
        response = httpx.get(
            f"{PROMETHEUS_URL}/api/v1/query",
            params={"query": COVERAGE_QUERY},
            timeout=5,
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise HTTPException(status_code=502, detail=f"Prometheus error: {error}")

    result = response.json()["data"]["result"]
    samples = int(float(result[0]["value"][1])) if result else 0
    if samples < MIN_SAMPLES:
        raise HTTPException(
            status_code=503,
            detail=f"Only {samples} samples in the last minute. The machine may have been asleep, so the CPU reading is not reliable.",
        )


def fetch_cpu() -> float:
    check_coverage()
    try:
        response = httpx.get(
            f"{PROMETHEUS_URL}/api/v1/query",
            params={"query": CPU_QUERY},
            timeout=5,
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise HTTPException(status_code=502, detail=f"Prometheus error: {error}")

    result = response.json()["data"]["result"]
    if not result:
        raise HTTPException(
            status_code=404,
            detail="Prometheus returned no CPU data. Check that Node Exporter is running and the mac-node target is UP.",
        )
    return round(float(result[0]["value"][1]), 2)


def fetch_cpu_history() -> list:
    end = datetime.now(timezone.utc)
    start = end - timedelta(minutes=HISTORY_MINUTES)
    try:
        response = httpx.get(
            f"{PROMETHEUS_URL}/api/v1/query_range",
            params={
                "query": CPU_QUERY,
                "start": start.timestamp(),
                "end": end.timestamp(),
                "step": "15s",
            },
            timeout=10,
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise HTTPException(status_code=502, detail=f"Prometheus error: {error}")

    result = response.json()["data"]["result"]
    if not result:
        return []
    return [float(value) for _, value in result[0]["values"]]


def detect(value: float, history: list) -> dict:
    if BASELINE is None or FOREST is None:
        raise HTTPException(
            status_code=503,
            detail="Detector files not found. Run ai-engine/training/train.py first.",
        )
    z_limit = BASELINE["cpu_mean"] + Z_LIMIT * BASELINE["cpu_std"]
    forest_flag = FOREST.predict(pd.DataFrame({"cpu_percent": [value]}))[0] == -1
    verdicts = {
        "z_score_limit": round(z_limit, 2),
        "fixed_threshold": value > DEFAULT_CPU_THRESHOLD,
        "z_score": value > z_limit,
        "isolation_forest": bool(forest_flag),
        "rolling_limit": None,
        "rolling": None,
    }

    if len(history) >= MIN_HISTORY_POINTS:
        series = pd.Series(history)
        median = float(series.median())
        spread = max(float((series - median).abs().median() * 1.4826), MIN_SPREAD)
        rolling_limit = median + Z_LIMIT * spread
        verdicts["rolling_limit"] = round(rolling_limit, 2)
        verdicts["rolling"] = bool(value > rolling_limit)
    return verdicts


def decide(verdicts: dict):
    # The rolling verdict is informational: recent spikes raise its limit and hide
    # later anomalies (see ai-engine/training/evaluate_rolling.py).
    return verdicts["z_score"], verdicts["z_score_limit"], "z_score"


def fetch_incident_logs() -> dict | None:
    """Log evidence for an incident, or None if Loki fails, so the incident is still saved."""
    now = time.time_ns()
    try:
        response = httpx.get(
            f"{LOKI_URL}/loki/api/v1/query_range",
            params={
                "query": LOG_QUERY,
                "start": now - 2 * WINDOW_MINUTES * 60 * 10**9,
                "end": now,
                "limit": MAX_LOG_LINES,
            },
            timeout=10,
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        logger.warning("Could not fetch logs for the incident: %s", error)
        return None

    entries = [
        (int(timestamp), stream["stream"].get("service", "unknown"), line)
        for stream in response.json()["data"]["result"]
        for timestamp, line in stream["values"]
    ]
    return analyze_logs(entries, now)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/metrics/cpu")
def cpu_usage():
    return {"metric": "cpu_percent", "value": fetch_cpu()}


@app.get("/anomalies")
def check_anomaly():
    value = fetch_cpu()
    verdicts = detect(value, fetch_cpu_history())
    is_anomaly, limit, method = decide(verdicts)
    return {
        "metric": "cpu_percent",
        "value": value,
        "is_anomaly": is_anomaly,
        "decided_by": method,
        "limit": limit,
        "detectors": verdicts,
    }


@app.post("/analyze")
def analyze():
    value = fetch_cpu()
    verdicts = detect(value, fetch_cpu_history())
    is_anomaly, limit, method = decide(verdicts)
    if not is_anomaly:
        return {"is_anomaly": False, "value": value, "decided_by": method, "detectors": verdicts, "incident": None}

    logs = fetch_incident_logs()
    incident = save_incident("cpu_percent", value, limit, write_summary(value, limit, logs), logs)
    return {"is_anomaly": True, "value": value, "decided_by": method, "detectors": verdicts, "incident": incident}


@app.get("/incidents")
def incidents(limit: int = Query(50, ge=1, le=200)):
    return {"incidents": list_incidents(limit)}


@app.get("/logs")
def get_logs(
    service: str = Query("log-generator", pattern="^[a-zA-Z0-9_-]+$"),
    level: str | None = Query(None, pattern="^(INFO|WARNING|ERROR)$"),
    limit: int = Query(20, ge=1, le=200),
):
    query = f'{{service="{service}"}}'
    if level:
        query += f' |= "{level}"'

    try:
        response = httpx.get(
            f"{LOKI_URL}/loki/api/v1/query_range",
            params={"query": query, "limit": limit},
            timeout=5,
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise HTTPException(status_code=502, detail=f"Loki error: {error}")

    lines = []
    for stream in response.json()["data"]["result"]:
        for timestamp_ns, line in stream["values"]:
            time = datetime.fromtimestamp(int(timestamp_ns) / 1e9, tz=timezone.utc)
            lines.append({"time": time.isoformat(), "message": line})

    lines.sort(key=lambda item: item["time"], reverse=True)
    return {"service": service, "count": len(lines), "logs": lines[:limit]}