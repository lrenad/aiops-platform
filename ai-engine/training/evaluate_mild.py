import json
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import confusion_matrix, precision_score, recall_score

matplotlib.use("Agg")
import matplotlib.pyplot as plt

DATA = Path("ai-engine/data")
CHART = Path("docs/screenshots/mild_comparison.png")
BUFFER_SECONDS = 60
CPU_THRESHOLD = 30.0
Z_LIMIT = 3.0


def load_labeled(metrics_file, scenario_file):
    metrics = pd.read_csv(DATA / metrics_file, index_col="timestamp")
    metrics.index = pd.to_datetime(metrics.index, utc=True)
    phases = json.loads((DATA / scenario_file).read_text())

    metrics["label"] = np.nan
    metrics["phase"] = ""
    for phase in phases:
        start = pd.Timestamp(phase["start"]) + pd.Timedelta(seconds=BUFFER_SECONDS)
        end = pd.Timestamp(phase["end"])
        mask = (metrics.index >= start) & (metrics.index < end)
        metrics.loc[mask, "label"] = phase["label"]
        metrics.loc[mask, "phase"] = phase["name"]

    labeled = metrics.dropna(subset=["label"]).copy()
    labeled["label"] = labeled["label"].astype(int)
    return labeled


def report(name, y_true, y_pred):
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    precision = precision_score(y_true, y_pred, zero_division=0)
    recall = recall_score(y_true, y_pred, zero_division=0)
    print(f"{name:<26} caught {tp}/{tp + fn} anomalies | false alarms {fp}/{fp + tn} normal rows | precision {precision:.2f} | recall {recall:.2f}")


def main():
    base = load_labeled("metrics.csv", "scenarios.json")
    train = base[base["phase"] == "normal_1"]
    test = load_labeled("metrics_mild.csv", "scenarios_mild.json")

    if train.empty or test.empty:
        raise SystemExit("Empty training or test data. Check that each CSV matches its scenarios file.")

    mean = train["cpu_percent"].mean()
    std = train["cpu_percent"].std()
    print(f"Training rows: {len(train)} | normal CPU mean {mean:.2f}%, std {std:.2f}")
    print(f"Test rows: {len(test)} ({int(test['label'].sum())} anomalies, {int((test['label'] == 0).sum())} normal)")
    print(f"Test CPU during mild load: avg {test[test['label'] == 1]['cpu_percent'].mean():.1f}%, max {test['cpu_percent'].max():.1f}%\n")

    y_true = test["label"].to_numpy()
    results = {"Threshold (CPU > 30%)": (test["cpu_percent"] > CPU_THRESHOLD).astype(int).to_numpy()}

    z_scores = (test["cpu_percent"] - mean) / std
    results["Z-score (> 3 std)"] = (z_scores > Z_LIMIT).astype(int).to_numpy()

    model = IsolationForest(n_estimators=100, contamination=0.02, random_state=42)
    model.fit(train[["cpu_percent"]])
    results["Isolation Forest (CPU)"] = (model.predict(test[["cpu_percent"]]) == -1).astype(int)

    for name, predicted in results.items():
        report(name, y_true, predicted)

    CHART.parent.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(len(results), 1, figsize=(10, 7), sharex=True)
    for axis, (name, predicted) in zip(axes, results.items()):
        axis.plot(test.index, test["cpu_percent"], color="gray", linewidth=1)
        axis.fill_between(
            test.index, 0, test["cpu_percent"].max(),
            where=(test["label"].to_numpy() == 1), color="orange", alpha=0.25,
        )
        flagged = predicted == 1
        axis.scatter(test.index[flagged], test["cpu_percent"][flagged], color="red", s=14)
        axis.set_title(name, fontsize=10)
        axis.set_ylabel("CPU %")
    fig.suptitle("Mild load test. Orange = real anomaly. Red dots = flagged by the method.")
    fig.tight_layout()
    fig.savefig(CHART, dpi=150)
    print(f"\nChart saved to {CHART}")


if __name__ == "__main__":
    main()