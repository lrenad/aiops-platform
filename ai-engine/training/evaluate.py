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
CHART = Path("docs/screenshots/anomaly_comparison.png")
BUFFER_SECONDS = 60
CPU_THRESHOLD = 30.0
TRAIN_PHASE = "normal_1"


def load_labeled():
    metrics = pd.read_csv(DATA / "metrics.csv", index_col="timestamp")
    metrics.index = pd.to_datetime(metrics.index, utc=True)
    phases = json.loads((DATA / "scenarios.json").read_text())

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


def make_features(frame, use_network):
    columns = {"cpu": frame["cpu_percent"]}
    if use_network:
        columns["rx"] = np.log1p(frame["net_rx_bytes_per_s"])
        columns["tx"] = np.log1p(frame["net_tx_bytes_per_s"])
    return pd.DataFrame(columns)


def report(name, y_true, y_pred):
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    precision = precision_score(y_true, y_pred, zero_division=0)
    recall = recall_score(y_true, y_pred, zero_division=0)
    print(f"{name:<28} caught {tp}/{tp + fn} anomalies | false alarms {fp}/{fp + tn} normal rows | precision {precision:.2f} | recall {recall:.2f}")


def main():
    data = load_labeled()
    train = data[(data["phase"] == TRAIN_PHASE)]
    test = data[data["phase"] != TRAIN_PHASE]

    print(f"Training rows (normal only): {len(train)}")
    print(f"Test rows: {len(test)} ({int(test['label'].sum())} anomalies, {int((test['label'] == 0).sum())} normal)\n")

    y_true = test["label"].to_numpy()
    results = {"Threshold (CPU > 30%)": (test["cpu_percent"] > CPU_THRESHOLD).astype(int).to_numpy()}

    for name, use_network in [("Isolation Forest (CPU)", False), ("Isolation Forest (CPU+network)", True)]:
        model = IsolationForest(n_estimators=100, contamination=0.02, random_state=42)
        model.fit(make_features(train, use_network))
        predictions = model.predict(make_features(test, use_network))
        results[name] = (predictions == -1).astype(int)

    for name, predicted in results.items():
        report(name, y_true, predicted)

    CHART.parent.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(len(results), 1, figsize=(10, 8), sharex=True)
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
    fig.suptitle("Orange = real anomaly (known load). Red dots = flagged by the method.")
    fig.tight_layout()
    fig.savefig(CHART, dpi=150)
    print(f"\nChart saved to {CHART}")


if __name__ == "__main__":
    main()