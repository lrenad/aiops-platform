import json
from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import IsolationForest

from evaluate_mild import load_labeled

MODEL_DIR = Path("ai-engine/models")
Z_LIMIT = 3.0


def main():
    first = load_labeled("metrics.csv", "scenarios.json")
    second = load_labeled("metrics_mild.csv", "scenarios_mild.json")
    normal = pd.concat([first[first["label"] == 0], second[second["label"] == 0]])
    cpu = normal[["cpu_percent"]]

    mean = float(cpu["cpu_percent"].mean())
    std = float(cpu["cpu_percent"].std())
    stats = {"cpu_mean": round(mean, 4), "cpu_std": round(std, 4), "rows": len(cpu)}

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    (MODEL_DIR / "baseline.json").write_text(json.dumps(stats, indent=2))

    model = IsolationForest(n_estimators=100, contamination=0.02, random_state=42)
    model.fit(cpu)
    joblib.dump(model, MODEL_DIR / "isolation_forest.joblib")

    print(f"Trained on {len(cpu)} normal rows")
    print(f"CPU mean {mean:.2f}%, std {std:.2f}, z-score limit {mean + Z_LIMIT * std:.2f}%")


if __name__ == "__main__":
    main()