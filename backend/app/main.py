from datetime import datetime, timezone

import httpx
from fastapi import FastAPI, HTTPException, Query

from app.db import init_db, list_incidents, save_incident

PROMETHEUS_URL = "http://localhost:9090"
LOKI_URL = "http://localhost:3100"

CPU_QUERY = '100 - (avg(rate(node_cpu_seconds_total{mode="idle"}[1m])) * 100)'
DEFAULT_CPU_THRESHOLD = 30.0

app = FastAPI(title="AIOps Platform API")
init_db()


def fetch_cpu() -> float:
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


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/metrics/cpu")
def cpu_usage():
    return {"metric": "cpu_percent", "value": fetch_cpu()}


@app.get("/anomalies")
def check_anomaly(threshold: float = Query(DEFAULT_CPU_THRESHOLD, ge=1, le=100)):
    value = fetch_cpu()
    return {
        "metric": "cpu_percent",
        "value": value,
        "threshold": threshold,
        "is_anomaly": value > threshold,
    }


@app.post("/analyze")
def analyze(threshold: float = Query(DEFAULT_CPU_THRESHOLD, ge=1, le=100)):
    value = fetch_cpu()
    if value <= threshold:
        return {"is_anomaly": False, "value": value, "threshold": threshold, "incident": None}

    incident = save_incident("cpu_percent", value, threshold)
    return {"is_anomaly": True, "value": value, "threshold": threshold, "incident": incident}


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