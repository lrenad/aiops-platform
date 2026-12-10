# AI-Powered Cloud Infrastructure Monitoring & AIOps Platform

A self-hosted monitoring project that collects infrastructure metrics and application logs, ddetects unusual CPU behavior with simple statistics and machine learning, and records incidents in a database exposed through a FastAPI backend.

I built it to learn observability, containers, backend development, and anomaly detection in one project, and to test honestly whether machine learning is worth using over simple methods.

> **Status: in progress.** The monitoring stack, backend API, incident storage, and detector comparison are working. Log-based incident summaries, containerizing the backend, CI/CD, and infrastructure as code are still ahead. See the [Roadmap](#roadmap).

---

## Table of contents

1. [What it does](#what-it-does)
2. [Architecture](#architecture)
3. [Tech stack](#tech-stack)
4. [Project structure](#project-structure)
5. [Getting started](#getting-started)
6. [API reference](#api-reference)
7. [Anomaly detection](#anomaly-detection)
8. [Reproducing the experiments](#reproducing-the-experiments)
9. [Design decisions](#design-decisions)
10. [Lessons learned](#lessons-learned)
11. [Limitations](#limitations)
12. [Security notes](#security-notes)
13. [Roadmap](#roadmap)
14. [Author](#author)

---

## What it does

- **Collects metrics:** CPU, memory, disk, and network usage from the host machine using Node Exporter, stored in Prometheus.
- **Collects logs:** container logs gathered by Grafana Alloy and stored in Loki, searchable with LogQL.
- **Visualizes everything:** Grafana dashboards show metrics and logs side by side.
- **Serves data through an API:** a FastAPI backend fetches the current CPU usage from Prometheus and recent logs from Loki.
- **Detects anomalies:** three detectors (fixed threshold, z-score, Isolation Forest) judge each CPU reading.
- **Stores incidents:** detected anomalies are saved to a SQLite database and listed through the API.
- **Includes a test bench:** scripts that create labeled load scenarios, collect the matching metrics, and compare the detectors with precision and recall.

## Architecture

```
                      +----------------------+
                      |  macOS host          |
                      |  Node Exporter :9100 |
                      +----------+-----------+
                                 | scrape every 15s
                                 v
+-----------------+     +----------------+       +------------------+
| log-generator   |     |  Prometheus    | <---- |  FastAPI backend |
| (sample app)    |     |  (metrics)     |       |  /anomalies      |
+--------+--------+     +-------+--------+       |  /analyze        |
         | logs                 |                |  /incidents      |
         v                      |                |  /logs           |
+-----------------+             |                +----+--------+----+
| Grafana Alloy   |             |                     |        |
| (log collector) |             v                     |        v
+--------+--------+     +----------------+            |  +-----------+
         | push         |    Grafana     |            |  |  SQLite   |
         v              |  dashboards    |            |  | incidents |
+-----------------+     +-------+--------+            |  +-----------+
|      Loki       | <-----------+                     |
|     (logs)      | <---------------------------------+
+-----------------+       queries logs
```

**Metrics vs. logs:** Prometheus stores numbers over time (CPU percent every 15 seconds). Loki stores text lines (`ERROR database connection timeout`). A metric spike tells you *that* something changed, and the logs from the same minutes help explain *why*.

Prometheus, Grafana, Loki, Alloy, and the sample app run in Docker Compose. Node Exporter runs directly on the Mac, and the FastAPI backend runs locally in a Python virtual environment.

## Tech stack

| Area | Tool |
|---|---|
| Metrics | Prometheus, Node Exporter |
| Logs | Grafana Loki, Grafana Alloy |
| Dashboards | Grafana |
| Backend | Python, FastAPI, Uvicorn, httpx |
| Storage | SQLite |
| Machine learning | scikit-learn (Isolation Forest), pandas, NumPy |
| Containers | Docker, Docker Compose |
| Query languages | PromQL, LogQL |

Everything is free and runs locally.

## Project structure

```
aiops-platform/
├── docker-compose.yml            # Prometheus, Grafana, Loki, Alloy, log generator
├── monitoring/
│   ├── prometheus/prometheus.yml # scrape configuration
│   ├── alloy/config.alloy        # Docker log collection pipeline
│   ├── grafana/                  # dashboard exports
│   └── loki/
├── backend/
│   ├── app/
│   │   ├── main.py               # FastAPI routes and detector logic
│   │   └── db.py                 # SQLite incident storage
│   └── requirements.txt
├── ai-engine/
│   ├── data/
│   │   ├── collect_metrics.py    # pulls metrics from Prometheus into CSV
│   │   ├── run_scenario.py       # runs timed load scenarios and records phase times
│   │   ├── scenarios.json        # recorded phases of the heavy-load run
│   │   └── scenarios_mild.json   # recorded phases of the mild-load run
│   ├── training/
│   │   ├── evaluate.py           # heavy-load detector comparison
│   │   ├── evaluate_mild.py      # mild-load detector comparison
│   │   └── train.py              # trains and saves the detectors used by the API
│   └── models/
│       └── baseline.json         # learned normal CPU mean and standard deviation
├── scripts/
│   └── system_monitor.py         # basic psutil monitoring script
├── docs/screenshots/             # comparison charts
└── README.md
```

Metric CSV files, the SQLite database, and the saved Isolation Forest model are not committed. They are regenerated by the scripts below.

## Getting started

### Prerequisites

- macOS (developed on an Apple Silicon MacBook Pro)
- [Homebrew](https://brew.sh)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/)
- Python 3.10 or newer (developed on 3.14)

### 1. Clone the repository

```bash
git clone https://github.com/lrenad/aiops-platform.git
cd aiops-platform
```

### 2. Start Node Exporter on the host

Node Exporter runs on macOS directly so it reports the Mac's real metrics, not those of Docker's hidden Linux VM.

```bash
brew install node_exporter
brew services start node_exporter
```

Check that http://localhost:9100/metrics shows metric text.

### 3. Start the monitoring stack

```bash
docker compose up -d
docker compose ps
```

| Service | URL |
|---|---|
| Grafana | http://localhost:3000 |
| Prometheus | http://localhost:9090 |
| Loki | http://localhost:3100 (API only) |

In Prometheus, **Status → Targets** should show both targets as **UP**. Grafana asks you to change the default `admin` password on first login.

### 4. Connect Grafana to the data sources

1. **Connections → Data sources → Add data source → Prometheus**, URL `http://prometheus:9090`
2. **Connections → Data sources → Add data source → Loki**, URL `http://loki:3100`

### 5. Set up the Python environment

Create the environment with a Python 3.10+ interpreter and check the version after activating it:

```bash
python3 -m venv .venv
source .venv/bin/activate
python --version
pip install psutil -r backend/requirements.txt
```

### 6. Create the detector files

The API needs the saved detectors. They are trained from labeled scenario data, so run the steps in [Reproducing the experiments](#reproducing-the-experiments) once, ending with:

```bash
python ai-engine/training/train.py
```

### 7. Run the API

```bash
cd backend
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs for the interactive API documentation.

## API reference

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Service health check |
| GET | `/metrics/cpu` | Current CPU usage from Prometheus |
| GET | `/logs` | Recent logs from Loki. Optional `service`, `level` (`INFO`, `WARNING`, `ERROR`), and `limit` |
| GET | `/anomalies` | Checks the current CPU value with all three detectors |
| POST | `/analyze` | Same check, and saves an incident when the primary detector flags an anomaly |
| GET | `/incidents` | Lists stored incidents, newest first |

Illustrative response from `GET /anomalies` (values are examples, not a measured result):

```json
{
  "metric": "cpu_percent",
  "value": 16.4,
  "is_anomaly": true,
  "detectors": {
    "z_score_limit": 14.01,
    "fixed_threshold": false,
    "z_score": true,
    "isolation_forest": true
  }
}
```

If Prometheus or Loki is unreachable, the API returns a `502` with a clear message instead of crashing. If Prometheus has no CPU data, it returns a `404`. If the detector files are missing, it returns a `503` explaining how to create them.

## Anomaly detection

Three detectors are compared on CPU usage:

| Detector | How it decides |
|---|---|
| Fixed threshold | CPU above 30% is an anomaly. The number was chosen by hand. |
| Z-score | CPU more than 3 standard deviations above the mean of normal training data. The limit is learned from data. |
| Isolation Forest | An unsupervised scikit-learn model trained on normal data only. Flags readings that are easy to isolate in random decision trees. |

The z-score is the primary detector in the API because it performed best and is easy to explain. The response also shows what the other two said, so they can be compared live.

### Test method

Ground truth comes from controlled load tests. `run_scenario.py` alternates between idle phases (label 0) and phases where the `yes` command loads the CPU (label 1) and records the exact start and end time of each phase. Metrics for that window are pulled from Prometheus, and each row is labeled by the phase it falls in. A buffer at the start of each phase is dropped, because the CPU rate is averaged over one minute and the edges are blurry.

Models are trained on normal rows only and tested on the rest.

### Result 1: heavy load (16 anomalous rows, 32 normal rows)

| Method | Caught anomalies | False alarms | Precision | Recall |
|---|---|---|---|---|
| Threshold (CPU > 30%) | 16/16 | 0/32 | 1.00 | 1.00 |
| Isolation Forest (CPU) | 16/16 | 2/32 | 0.89 | 1.00 |
| Isolation Forest (CPU + network) | 15/16 | 5/32 | 0.75 | 0.94 |

When the anomaly is large, a simple threshold is enough. Adding network traffic as a feature made the model worse, because the load only affected CPU and network has its own natural bursts.

![Heavy load comparison](docs/screenshots/anomaly_comparison.png)

### Result 2: mild load (16 anomalous rows, 29 normal rows)

The load was chosen to stay under the 30% threshold (anomalous rows averaged about 22% CPU against about 8% normal).

| Method | Caught anomalies | False alarms | Precision | Recall |
|---|---|---|---|---|
| Threshold (CPU > 30%) | 0/16 | 0/29 | 0.00 | 0.00 |
| Z-score (> 3 std) | 16/16 | 0/29 | 1.00 | 1.00 |
| Isolation Forest (CPU) | 16/16 | 2/29 | 0.89 | 1.00 |

![Mild load comparison](docs/screenshots/mild_comparison.png)

### How to read these results

- A threshold chosen by guesswork cannot see anomalies smaller than itself. A limit learned from normal data can.
- This does **not** show that machine learning beats simple statistics. With a single feature, Isolation Forest behaves much like the z-score rule. A well-chosen fixed threshold (around 14%) would also have scored perfectly on this data. What helped was learning the baseline from data.
- The tests are small and favorable: one machine, one anomaly type, a clean gap between normal and anomalous CPU, and neighboring rows that are not independent. Treat the numbers as a first look, not proof.
- The saved detectors in `ai-engine/models/` are trained on all normal rows from both runs, so the tables above come from separate train/test runs and are not the saved models' accuracy.

## Reproducing the experiments

Run from the project root with the virtual environment active and the stack running. Avoid using the Mac during the normal phases.

```bash
# Heavy-load scenario (about 26 minutes)
caffeinate -i python ai-engine/data/run_scenario.py
python ai-engine/data/collect_metrics.py scenario
python ai-engine/training/evaluate.py

# Mild-load scenario (about 22 minutes)
caffeinate -i python ai-engine/data/run_scenario.py mild
python ai-engine/data/collect_metrics.py scenario _mild
python ai-engine/training/evaluate_mild.py

# Train the detectors used by the API
python ai-engine/training/train.py
```

`run_scenario.py` refuses to start if the machine is already busy, so mislabeled "normal" phases cannot happen. `collect_metrics.py scenario` reads the window from the scenario file, so metrics and labels always match.

You can also create an error spike in the logs: shorten the last `sleep` in the `log-generator` command in `docker-compose.yml` and run `docker compose up -d`. The errors-per-minute query rises from about 6 to about 10.

```
sum(count_over_time({service="log-generator"} |= "ERROR" [1m]))
```

## Design decisions

- **Alloy instead of Promtail:** Promtail has been replaced by Grafana Alloy as the recommended log collector.
- **Node Exporter on the host:** inside Docker it would report the Docker VM's resources, not the Mac's.
- **SQLite first:** no extra service to run for a first version. PostgreSQL in Docker is a possible later step.
- **Z-score as the primary detector:** it performed best in testing, needs no model file, and its limit can be explained in one sentence.
- **Learn the baseline from labeled scenarios:** controlled tests give ground truth, which lets precision and recall be measured instead of guessed.
- **Ports bound to `127.0.0.1`:** the monitoring tools are not reachable from other devices on the network.

## Lessons learned

- **Check the labels before trusting the metrics.** An early mild-load run showed poor precision. Breaking results down by phase showed that a phase labeled "normal" had CPU as high as the anomaly, so the detectors were mostly right and the labels were wrong. The scenario script now checks that the machine is idle before it starts.
- **Match metrics to labels by timestamp.** An empty training set was caused by scenario times from one day and metrics from another. The collection script now reads its time window from the scenario file.
- **Know which Python the virtual environment uses.** The environment was first built with the old system Python and failed on newer syntax. Check `python --version` after activating.
- **Platform details matter.** On macOS the data volume is `/System/Volumes/Data`, and a naive disk check on `/` reports a misleading number.
- **Feature choice affects results.** Adding network traffic increased false alarms.

## Limitations

- Only CPU is evaluated for anomalies. Memory, disk, and error-rate detection are not implemented.
- The detectors are trained on one machine's normal behavior and will need retraining if conditions change (baseline drift).
- Isolation Forest uses a single feature here, so it cannot show the multi-metric advantages it is designed for.
- Incident summaries do not yet use logs. Incidents store the time, metric, value, and limit only.
- There are no automated tests yet, and the backend is not containerized.
- macOS-specific details (the disk path and the `en0` network interface) need changing on other systems.
- The log generator produces synthetic logs.

## Security notes

- Prometheus, Grafana, and Loki are bound to `127.0.0.1`.
- Alloy mounts the Docker socket to read container logs. That gives it visibility into Docker, which is acceptable on a personal laptop but should not be copied to shared or public servers.
- Change the default Grafana password on first login.
- Secrets, the virtual environment, the database, and metric CSV files are excluded through `.gitignore`.

## Roadmap

- [x] Local environment, Git, Docker, Python
- [x] System monitoring script with `psutil`
- [x] Prometheus, Node Exporter, and Grafana dashboards
- [x] Centralized logging with Loki and Grafana Alloy
- [x] FastAPI backend (health, CPU metrics, logs)
- [x] SQLite incident storage and incident listing
- [x] Labeled load scenarios and detector comparison (threshold, z-score, Isolation Forest)
- [x] Detectors served through `/anomalies` and `/analyze`
- [ ] Incident summaries that combine an anomaly with related logs (rule-based first, optional local LLM later)
- [ ] Anomaly detection on more metrics (memory, network, log error rate)
- [ ] Automated tests for the API
- [ ] Containerize the backend and run everything with Docker Compose
- [ ] CI with GitHub Actions (tests, Docker build, dependency scan)
- [ ] Infrastructure as Code with Terraform against a local emulator, to stay free
- [ ] Architecture diagram and demo video

## Author

Renad Al-Harbi, Computer Science graduate interested in cloud engineering and AI.

[LinkedIn](https://linkedin.com/in/iam-renad-alharbi) · [GitHub](https://github.com/lrenad)
