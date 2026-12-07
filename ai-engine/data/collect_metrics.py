import json
import sys
from datetime import datetime, timedelta, timezone

import httpx
import pandas as pd

PROMETHEUS_URL = "http://localhost:9090"
STEP = "15s"
OUTPUT = "ai-engine/data/metrics.csv"
SCENARIOS = "ai-engine/data/scenarios.json"

QUERIES = {
    "cpu_percent": '100 - (avg(rate(node_cpu_seconds_total{mode="idle"}[1m])) * 100)',
    "net_rx_bytes_per_s": 'sum(rate(node_network_receive_bytes_total{device="en0"}[1m]))',
    "net_tx_bytes_per_s": 'sum(rate(node_network_transmit_bytes_total{device="en0"}[1m]))',
}


def query_range(query, start, end):
    response = httpx.get(
        f"{PROMETHEUS_URL}/api/v1/query_range",
        params={
            "query": query,
            "start": start.timestamp(),
            "end": end.timestamp(),
            "step": STEP,
        },
        timeout=30,
    )
    response.raise_for_status()
    result = response.json()["data"]["result"]
    if not result:
        return pd.Series(dtype=float)
    return pd.Series(
        {pd.to_datetime(ts, unit="s", utc=True): float(value) for ts, value in result[0]["values"]}
    )


def collect(start, end, output=OUTPUT):
    print(f"Collecting {start.isoformat()} -> {end.isoformat()}")
    columns = {name: query_range(query, start, end) for name, query in QUERIES.items()}
    frame = pd.DataFrame(columns).dropna()
    frame.index.name = "timestamp"
    frame.to_csv(output)

    print(f"Saved {len(frame)} rows to {output}")
    print(frame.describe().round(2))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "scenario":
        suffix = sys.argv[2] if len(sys.argv) > 2 else ""
        scenario_file = f"ai-engine/data/scenarios{suffix}.json"
        output_file = f"ai-engine/data/metrics{suffix}.csv"
        with open(scenario_file) as file:
            phases = json.load(file)
        start = pd.Timestamp(phases[0]["start"]) - pd.Timedelta(minutes=2)
        end = pd.Timestamp(phases[-1]["end"]) + pd.Timedelta(minutes=2)
        collect(start.to_pydatetime(), end.to_pydatetime(), output_file)
    else:
        hours = float(sys.argv[1]) if len(sys.argv) > 1 else 6
        now = datetime.now(timezone.utc)
        collect(now - timedelta(hours=min(hours, 24)), now,)