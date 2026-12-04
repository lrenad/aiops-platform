import sys
from datetime import datetime, timedelta, timezone

import httpx
import pandas as pd

PROMETHEUS_URL = "http://localhost:9090"
STEP = "15s"
OUTPUT = "ai-engine/data/metrics.csv"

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


def main(hours):
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=hours)

    columns = {name: query_range(query, start, end) for name, query in QUERIES.items()}
    frame = pd.DataFrame(columns).dropna()
    frame.index.name = "timestamp"
    frame.to_csv(OUTPUT)

    print(f"Saved {len(frame)} rows to {OUTPUT}")
    print(frame.describe().round(2))


if __name__ == "__main__":
    hours = float(sys.argv[1]) if len(sys.argv) > 1 else 6
    main(min(hours, 24))