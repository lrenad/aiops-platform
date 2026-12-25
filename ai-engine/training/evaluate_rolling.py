"""Evaluate the rolling detector on both labeled scenarios, plus a simulated long load.

Rolling settings must match backend/app/main.py. Run from the project root.
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from evaluate_mild import CPU_THRESHOLD, DATA, Z_LIMIT, load_labeled, report

HISTORY = pd.Timedelta(minutes=30)
MIN_HISTORY_POINTS = 40
MIN_SPREAD = 2.0


def rolling_limit(history):
    """Limit from recent CPU values, or None when there is too little history."""
    if len(history) < MIN_HISTORY_POINTS:
        return None
    median = history.median()
    spread = max((history - median).abs().median() * 1.4826, MIN_SPREAD)
    return median + Z_LIMIT * spread


def rolling_limits(cpu, times):
    """Limit at each time, using only values up to and including that time, like the API."""
    limits = [rolling_limit(cpu[(cpu.index >= t - HISTORY) & (cpu.index <= t)]) for t in times]
    return pd.Series(limits, index=times, dtype=float)


def load_cpu(metrics_file):
    cpu = pd.read_csv(DATA / metrics_file, index_col="timestamp")["cpu_percent"]
    cpu.index = pd.to_datetime(cpu.index, utc=True)
    return cpu


def evaluate(title, metrics_file, test, train):
    mean, std = train["cpu_percent"].mean(), train["cpu_percent"].std()
    value = test["cpu_percent"]
    y_true = test["label"].to_numpy()
    limits = rolling_limits(load_cpu(metrics_file), test.index)
    ready = limits.notna()

    z_score = value > mean + Z_LIMIT * std
    rolling = value > limits
    combined = rolling.where(ready, z_score).astype(bool)
    forest = IsolationForest(n_estimators=100, contamination=0.02, random_state=42)
    forest.fit(train[["cpu_percent"]])

    print(f"\n=== {title}: {int(y_true.sum())} anomalous rows, {int((y_true == 0).sum())} normal rows ===")
    report("Threshold (CPU > 30%)", y_true, (value > CPU_THRESHOLD).astype(int))
    report("Z-score (> 3 std)", y_true, z_score.astype(int))
    report("Isolation Forest (CPU)", y_true, (forest.predict(test[["cpu_percent"]]) == -1).astype(int))
    report("Rolling, z-score fallback", y_true, combined.astype(int))
    print(f"Rolling had enough history for {int(ready.sum())} of {len(test)} rows. On those rows only:")
    report("  Rolling", y_true[ready], rolling[ready].astype(int))
    report("  Z-score", y_true[ready], z_score[ready].astype(int))

    detail = pd.DataFrame({"phase": test["phase"], "cpu": value, "limit": limits, "flagged": combined, "rolling_used": ready})
    print(detail.groupby("phase", sort=False).agg(
        rows=("cpu", "size"), cpu_mean=("cpu", "mean"), limit_min=("limit", "min"),
        limit_max=("limit", "max"), flagged=("flagged", "sum"), rolling_used=("rolling_used", "sum"),
    ).round(1).to_string())


def simulate_long_load(train, load_cpu_percent, minutes=60, runs=200):
    """Simulated, not measured: 30 normal minutes, then constant extra load. Returns minutes until missed."""
    rng = np.random.default_rng(42)
    normal = train["cpu_percent"].to_numpy()
    extra = load_cpu_percent - normal.mean()
    points = minutes * 4
    missed_after = []
    for _ in range(runs):
        series = pd.Series(np.concatenate([
            rng.choice(normal, 120), rng.choice(normal, points) + extra,
        ]))
        for step in range(points):
            now = 120 + step
            if series[now] <= rolling_limit(series[now - 120:now + 1]):
                missed_after.append(step / 4)
                break
        else:
            missed_after.append(np.inf)
    return np.array(missed_after)


def main():
    heavy = load_labeled("metrics.csv", "scenarios.json")
    mild = load_labeled("metrics_mild.csv", "scenarios_mild.json")
    train = heavy[heavy["phase"] == "normal_1"]
    evaluate("Heavy load", "metrics.csv", heavy[heavy["phase"] != "normal_1"], train)
    evaluate("Mild load", "metrics_mild.csv", mild, train)

    print("\n=== Simulated one-hour load (not measured data) ===")
    for level in (22, 50, 90):
        times = simulate_long_load(train, level, runs=50)
        print(f"Load at {level}% CPU: first missed reading after {np.median(times):.1f} minutes (median of {len(times)} runs)")


if __name__ == "__main__":
    main()
