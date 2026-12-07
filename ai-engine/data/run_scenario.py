import json
import subprocess
import time
import sys
from datetime import datetime, timezone

OUTPUT = "ai-engine/data/scenarios.json"

PHASES = [
    {"name": "normal_1", "label": 0, "seconds": 600, "load_procs": 0},
    {"name": "load_4", "label": 1, "seconds": 180, "load_procs": 4},
    {"name": "normal_2", "label": 0, "seconds": 300, "load_procs": 0},
    {"name": "load_8", "label": 1, "seconds": 180, "load_procs": 8},
    {"name": "normal_3", "label": 0, "seconds": 300, "load_procs": 0},
]

MILD_PHASES = [
    {"name": "normal_a", "label": 0, "seconds": 240, "load_procs": 0},
    {"name": "mild_1", "label": 1, "seconds": 180, "load_procs": 1},
    {"name": "normal_b", "label": 0, "seconds": 180, "load_procs": 0},
    {"name": "mild_2", "label": 1, "seconds": 180, "load_procs": 2},
    {"name": "normal_c", "label": 0, "seconds": 180, "load_procs": 0},
]

if len(sys.argv) > 1 and sys.argv[1] == "mild":
    PHASES = MILD_PHASES
    OUTPUT = "ai-engine/data/scenarios_mild.json"


def start_load(count):
    return [subprocess.Popen(["yes"], stdout=subprocess.DEVNULL) for _ in range(count)]


def stop_load(procs):
    for proc in procs:
        proc.terminate()
    for proc in procs:
        proc.wait()


def now():
    return datetime.now(timezone.utc).isoformat()


def main():
    results = []
    for phase in PHASES:
        print(f"Starting {phase['name']} ({phase['seconds']}s, {phase['load_procs']} load processes)")
        procs = start_load(phase["load_procs"])
        start = now()
        try:
            time.sleep(phase["seconds"])
        finally:
            stop_load(procs)
        end = now()

        results.append({"name": phase["name"], "label": phase["label"], "start": start, "end": end})
        with open(OUTPUT, "w") as file:
            json.dump(results, file, indent=2)

    print(f"Done. Phase times saved to {OUTPUT}")


if __name__ == "__main__":
    main()