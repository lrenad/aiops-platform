# AI-Powered Cloud Infrastructure Monitoring & AIOps Platform

[![Tests](https://github.com/lrenad/aiops-platform/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/lrenad/aiops-platform/actions/workflows/tests.yml)

A self-hosted monitoring project that collects infrastructure metrics and application logs, detects unusual CPU behavior with simple statistics and machine learning, and records incidents in a database exposed through a FastAPI backend.

I built it to learn observability, containers, backend development, and anomaly detection in one project, and to test honestly whether machine learning is worth using over simple methods.

> **Status: in progress.** The monitoring stack, backend API, incident storage, detector comparison, log-based incident summaries, automated tests, and containerized setup are working. Detection on more metrics and infrastructure as code are still ahead. See the [Roadmap](#roadmap).

---

![AIOps Overview dashboard](docs/screenshots/dashboard.png)

*The Grafana dashboard during a test: CPU load and a failing service were started on purpose, the backend opened an incident, and it resolved after the load ended. The test used shorter check and quiet times than the defaults.*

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
- **Visualizes everything:** a Grafana dashboard, loaded automatically from this repository, shows CPU against the anomaly limit, incidents, and log errors.
- **Serves data through an API:** a FastAPI backend fetches the current CPU usage from Prometheus and recent logs from Loki.
- **Detects anomalies:** four detectors (z-score, rolling limit, Isolation Forest, fixed threshold) judge each CPU reading. The z-score decides, and the response shows what the others said.
- **Checks automatically:** the backend checks the CPU every minute, without anyone calling the API.
- **Groups incidents:** repeated anomalies during one spike become one incident in a SQLite database, which is resolved after 5 quiet minutes.
- **Explains incidents with logs:** each incident gets a short summary of the errors and warnings logged around it, compared with the minutes before.
- **Notifies on Slack (optional):** one message when an incident opens and one when it resolves.
- **Guards against bad readings:** if the machine was asleep and Prometheus has too few recent samples, the API says so instead of judging an unreliable value.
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

Prometheus, Grafana, Loki, Alloy, the sample app, and the FastAPI backend run in Docker Compose. Node Exporter runs directly on the Mac.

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
| Testing and CI | pytest, GitHub Actions |
| Query languages | PromQL, LogQL |

Everything is free and runs locally.

## Project structure

```
aiops-platform/
├── .github/workflows/tests.yml   # runs the tests on GitHub Actions
├── .env.example                  # template for the Slack webhook setting
├── docker-compose.yml            # backend, Prometheus, Grafana, Loki, Alloy, log generator
├── monitoring/
│   ├── prometheus/prometheus.yml # scrape configuration
│   ├── alloy/config.alloy        # Docker log collection pipeline
│   └── grafana/
│       ├── datasources/          # Prometheus and Loki connections
│       └── dashboards/           # AIOps Overview dashboard
├── backend/
│   ├── app/
│   │   ├── main.py               # FastAPI routes and detector logic
│   │   ├── notify.py             # Slack notifications
│   │   ├── summary.py            # rule-based incident summaries from logs
│   │   └── db.py                 # SQLite incident storage
│   ├── Dockerfile                # backend container image
│   ├── tests/                    # pytest suite for the API and detectors
│   ├── pytest.ini
│   ├── requirements.txt
│   └── requirements-dev.txt      # adds pytest
├── ai-engine/
│   ├── data/
│   │   ├── collect_metrics.py    # pulls metrics from Prometheus into CSV
│   │   ├── run_scenario.py       # runs timed load scenarios and records phase times
│   │   ├── scenarios.json        # recorded phases of the heavy-load run
│   │   ├── scenarios_mild.json   # recorded phases of the mild-load run
│   │   └── scenarios_mild_run1.json # earlier mild run with a mislabeled phase
│   ├── training/
│   │   ├── evaluate.py           # heavy-load detector comparison
│   │   ├── evaluate_mild.py      # mild-load detector comparison
│   │   ├── evaluate_rolling.py   # rolling detector on both runs, plus a simulated long load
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

### 3. Start the platform

```bash
docker compose up -d
docker compose ps
```

| Service | URL |
|---|---|
| API | http://localhost:8000/docs |
| Grafana | http://localhost:3000 |
| Prometheus | http://localhost:9090 |
| Loki | http://localhost:3100 (API only) |

In Prometheus, **Status → Targets** should show all three targets as **UP**. Grafana asks you to change the default `admin` password on first login.

### 4. Open the dashboard

Open http://localhost:3000/d/aiops-overview. The data sources and the **AIOps Overview** dashboard are loaded from [`monitoring/grafana`](monitoring/grafana), so there is nothing to set up by hand.

The anomaly limit appears only after the detectors are trained in step 6. To change the dashboard permanently, export it from Grafana and replace `aiops-overview.json`, because changes made in the browser cannot be saved over the version in the repository.

If you are upgrading an existing copy, run `docker compose up -d --build` and then `docker compose restart prometheus` to load the new configuration.

### 5. Set up the Python environment

The API itself runs in Docker. The environment is needed for the experiments, the tests, and local development.

Create the environment with a Python 3.10+ interpreter and check the version after activating it:

```bash
python3 -m venv .venv
source .venv/bin/activate
python --version
pip install psutil matplotlib -r backend/requirements.txt
```

`matplotlib` is needed by the training and evaluation scripts, and `psutil` by `scripts/system_monitor.py`. The API itself needs neither.

### 6. Create the detector files

`/anomalies` and `/analyze` need two files in `ai-engine/models/`: `baseline.json` (committed) and `isolation_forest.joblib` (not committed, so a fresh clone does not have it). Training needs labeled data from both load scenarios, so run all the steps in [Reproducing the experiments](#reproducing-the-experiments) once, which takes about 45 minutes. The last step creates the files:

```bash
python ai-engine/training/train.py
```

You can skip this for now if you only want the other endpoints. The API loads the files at startup, so restart it after training:

```bash
docker compose restart backend
```

The saved model only loads reliably with the scikit-learn version that trained it, so that version is pinned in `backend/requirements.txt`. If you change it, reinstall the requirements, train again, and run `docker compose up -d --build backend`.

### 7. Use the API

Open http://127.0.0.1:8000/docs for the interactive API documentation, or try it from a terminal:

```bash
curl http://127.0.0.1:8000/anomalies
curl -X POST http://127.0.0.1:8000/analyze
curl "http://127.0.0.1:8000/logs?level=ERROR&limit=5"
```

### Slack notifications (optional)

1. In Slack, [create an app with an incoming webhook](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks) for the channel you want, and copy the webhook URL.
2. Copy the template and paste the URL into `.env`:

   ```bash
   cp .env.example .env
   ```

3. Restart the backend and send a test message:

   ```bash
   docker compose up -d backend
   docker compose exec backend python -m app.notify
   ```

You get one message when an incident opens, with its summary, and one when it resolves, with the peak and duration. Treat the webhook URL like a password: anyone who has it can post to the channel. If it leaks, revoke it in Slack.

### Developing the backend

After changing the code, rebuild the container with `docker compose up -d --build backend`. For automatic reloading, run the API outside Docker instead:

```bash
docker compose stop backend
cd backend
uvicorn app.main:app --reload
```

| Variable | Default outside Docker |
|---|---|
| `PROMETHEUS_URL` | `http://localhost:9090` |
| `LOKI_URL` | `http://localhost:3100` |
| `MODEL_DIR` | `ai-engine/models` |
| `DB_PATH` | `backend/incidents.db` |
| `CHECK_INTERVAL_SECONDS` | `60` (`0` turns automatic checks off) |
| `QUIET_MINUTES` | `5` |
| `SLACK_WEBHOOK_URL` | empty (notifications off) |

The container keeps incidents in its own Docker volume, so they are separate from the local `incidents.db`.

### Running the tests

```bash
pip install -r backend/requirements-dev.txt
cd backend
python -m pytest
```

The tests replace Prometheus, Loki, the trained model, and the database with test versions, so they need neither the monitoring stack nor the detector files. GitHub Actions runs them on Python 3.10 and 3.14 for every push to `main` and every pull request. It also builds the Docker image and checks that the container becomes healthy.

### Stopping

```bash
docker compose down
brew services stop node_exporter
```

Incidents, Grafana settings, and Loki logs are kept in named volumes. Prometheus has no named volume, so `docker compose down` loses its metric history. Collect scenario metrics into CSV before running it, or use `docker compose stop` instead.

## API reference

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Service health check |
| GET | `/metrics` | The anomaly limit, open incidents, and time of the last check, in Prometheus format |
| GET | `/metrics/cpu` | Current CPU usage from Prometheus (average over the last minute) |
| GET | `/logs` | Recent logs from Loki. Optional `service` (default `log-generator`), `level` (`INFO`, `WARNING`, `ERROR`), and `limit` (1-200, default 20) |
| GET | `/anomalies` | Checks the current CPU value with all four detectors |
| POST | `/analyze` | Runs the automatic check right now: opens or extends an incident if there is an anomaly |
| GET | `/incidents` | Lists stored incidents, newest first. Optional `limit` (1-200, default 50) |

Illustrative response from `GET /anomalies` (values are examples, not a measured result):

```json
{
  "metric": "cpu_percent",
  "value": 16.4,
  "is_anomaly": true,
  "decided_by": "z_score",
  "limit": 14.01,
  "detectors": {
    "z_score_limit": 14.01,
    "fixed_threshold": false,
    "z_score": true,
    "isolation_forest": true,
    "rolling_limit": 13.4,
    "rolling": true
  }
}
```

`rolling` and `rolling_limit` are `null` when there are fewer than 40 recent history points (about 10 minutes).

### Automatic checks and incidents

The backend runs the same check as `POST /analyze` every 60 seconds:

- **Anomaly, no open incident:** a new incident is opened with a log summary.
- **Anomaly, incident already open:** that incident is extended. `detections` goes up, and `last_seen_at` and `peak_value` are updated.
- **No anomaly for 5 minutes:** the incident is marked `resolved`.
- **Reading unavailable or unreliable:** nothing is changed, and the problem is logged once until it clears.

CPU usage is averaged over one minute, so an incident ends a little after the load does.

### Incident summaries

When a check opens an incident, it reads the application logs from Loki and applies simple rules:

1. Count errors and warnings in the last 5 minutes.
2. Compare the errors with the 5 minutes before that. A change is reported only if the count at least doubled or halved, and by 5 or more.
3. Group messages that differ only in their numbers, and keep the top 3, errors first.

Illustrative incident:

```json
{
  "id": 1,
  "created_at": "2026-01-01T12:00:00+00:00",
  "metric": "cpu_percent",
  "value": 28.76,
  "threshold": 14.01,
  "status": "open",
  "last_seen_at": "2026-01-01T12:03:00+00:00",
  "peak_value": 41.2,
  "detections": 4,
  "resolved_at": null,
  "summary": "CPU was 28.8%, above the limit of 14.0%. Application logs from the last 5 minutes: errors 12, warnings 0. Errors were up from 0 in the 5 minutes before that. Main message: \"ERROR database connection timeout\" from shop (count 12).",
  "logs": {
    "window_minutes": 5,
    "errors": 12,
    "warnings": 0,
    "errors_before": 0,
    "top_messages": [
      {"service": "shop", "level": "ERROR", "count": 12, "example": "ERROR database connection timeout"}
    ]
  }
}
```

The logs show what happened at the same time, which is a lead to investigate and not proof of the cause. If Loki is down, the incident is still saved and the summary says that logs were unavailable. Logs from the monitoring tools and the backend itself are left out.

### Errors

Errors come back with a clear message:

| Status | Meaning |
|---|---|
| `404` | Prometheus has no CPU data. Check that Node Exporter is running. |
| `502` | Prometheus or Loki is unreachable or returned an error. |
| `503` | Fewer than 3 scrapes in the last minute (the machine was probably asleep, or the stack just started), or the detector files are missing. |

## Anomaly detection

The API runs four detectors on CPU usage:

| Detector | How it decides |
|---|---|
| Rolling limit | CPU above the median of the last 30 minutes plus 3 times the spread (scaled median absolute deviation, at least 2 points). Adapts to recent behavior. |
| Fixed threshold | CPU above 30% is an anomaly. The number was chosen by hand. |
| Z-score | CPU more than 3 standard deviations above the mean of normal training data. The limit is learned from data. |
| Isolation Forest | An unsupervised scikit-learn model trained on normal data only. Flags readings that are easy to isolate in random decision trees. |

The z-score makes the decision, because it performed best in the tests below and is easy to explain. The response shows what every detector said, so they can be compared live.

The rolling limit used to make the decision. It was demoted after [Result 3](#result-3-the-rolling-limit) showed that it misses anomalies.

### Test method

Ground truth comes from controlled load tests. `run_scenario.py` alternates between idle phases (label 0) and phases where the `yes` command loads the CPU (label 1) and records the exact start and end time of each phase. Metrics for that window are pulled from Prometheus, and each row is labeled by the phase it falls in. A buffer at the start of each phase is dropped, because the CPU rate is averaged over one minute and the edges are blurry.

Both comparisons train on the first normal phase of the heavy-load run only. The heavy-load test uses the remaining phases of that run, and the mild-load test uses the whole mild run.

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

### Result 3: the rolling limit

The rolling limit needs at least 40 recent readings, so it was tested with the z-score as a fallback, which is how the API first used it.

| Method | Heavy: caught | Mild: caught | False alarms (both runs) |
|---|---|---|---|
| Z-score (> 3 std) | 16/16 | 16/16 | 0/61 |
| Rolling limit, z-score fallback | 16/16 | 8/16 | 0/61 |

All 8 mild catches came from the fallback. The rolling limit itself judged only the second mild load and caught 0 of 8. The first load was still in its history and had pushed the limit to about 30%, above the second load's 27%.

This test is hard on the rolling limit, because the recording gave it 10 to 18 minutes of history instead of 30. It should do better after a long quiet period, but it is unreliable soon after a spike. It also gets used to sustained load: in a simulation (not measured data), it began missing a constant load after about 10 minutes at 22% CPU and 15 minutes at 50% or 90%.

### How to read these results

- A threshold chosen by guesswork cannot see anomalies smaller than itself. A limit learned from normal data can.
- This does **not** show that machine learning beats simple statistics. With a single feature, Isolation Forest behaves much like the z-score rule. A well-chosen fixed threshold (around 14%) would also have scored perfectly on this data. What helped was learning the baseline from data.
- The tests are small and favorable: one machine, one anomaly type, a clean gap between normal and anomalous CPU, and neighboring rows that are not independent. Treat the numbers as a first look, not proof.
- The saved detectors in `ai-engine/models/` are trained on all normal rows from both runs, so the tables above come from separate train/test runs and are not the saved models' accuracy.

## Reproducing the experiments

Run from the project root with the virtual environment active and the stack running. Avoid using the Mac while a scenario runs, and check that CPU usage is low before starting. The script does not check this for you, and a busy "normal" phase means wrong labels.

These commands overwrite the committed scenario files, charts, and `baseline.json`, and your numbers will differ from the tables above.

```bash
# Heavy-load scenario (about 26 minutes)
caffeinate -i python ai-engine/data/run_scenario.py
python ai-engine/data/collect_metrics.py scenario
python ai-engine/training/evaluate.py

# Mild-load scenario (about 16 minutes)
caffeinate -i python ai-engine/data/run_scenario.py mild
python ai-engine/data/collect_metrics.py scenario _mild
python ai-engine/training/evaluate_mild.py

# Rolling detector on both runs (a few seconds)
python ai-engine/training/evaluate_rolling.py

# Train the detectors used by the API
python ai-engine/training/train.py
```

`collect_metrics.py scenario` reads the window from the scenario file, so metrics and labels always match.

You can also create an error spike in the logs: change the last `sleep` in the `log-generator` command in `docker-compose.yml` and run `docker compose up -d`. With `sleep 5` the errors-per-minute query shows about 6, and with the committed `sleep 1` it rises to about 10.

```
sum(count_over_time({service="log-generator"} |= "ERROR" [1m]))
```

## Design decisions

- **Alloy instead of Promtail:** Promtail has been replaced by Grafana Alloy as the recommended log collector.
- **Node Exporter on the host:** inside Docker it would report the Docker VM's resources, not the Mac's.
- **SQLite first:** no extra service to run for a first version. PostgreSQL in Docker is a possible later step.
- **Z-score decides, rolling limit is informational:** the adaptive limit was expected to be better, but testing showed that recent spikes hide later anomalies. The trade-off is that the z-score baseline can go stale and needs occasional retraining.
- **Median instead of mean for the rolling limit:** one brief spike in a full 30-minute history moves it much less than an average. Result 3 shows the limits of this.
- **Learn the baseline from labeled scenarios:** controlled tests give ground truth, which lets precision and recall be measured instead of guessed.
- **Checks inside the API process:** a background task needs no extra service. A separate worker would be the next step if the backend had to run as several processes.
- **Dashboard as code:** the dashboard and its data sources live in the repository, so every copy of the project shows the same thing.
- **Monitor the monitor:** the dashboard shows when the last check succeeded, because a broken detector looks the same as a quiet system.
- **One incident per spike:** a new incident every minute would bury the useful information.
- **Rules before an LLM for summaries:** rules are free, predictable, and testable, and they cannot invent a cause. A local LLM could later rewrite the same evidence.
- **Save the incident even if logs or Slack fail:** the anomaly matters more than its explanation or its notification.
- **Ports bound to `127.0.0.1`:** the monitoring tools are not reachable from other devices on the network.

## Lessons learned

- **Check the labels before trusting the metrics.** An early mild-load run showed poor precision. Breaking results down by phase showed that a phase labeled "normal" had CPU as high as the anomaly, so the detectors were mostly right and the labels were wrong. The run was repeated on an idle machine, and the first one is kept as `scenarios_mild_run1.json`.
- **Match metrics to labels by timestamp.** An empty training set was caused by scenario times from one day and metrics from another. The collection script now reads its time window from the scenario file.
- **Know which Python the virtual environment uses.** The environment was first built with the old system Python and failed on newer syntax. Check `python --version` after activating.
- **Platform details matter.** On macOS the data volume is `/System/Volumes/Data`, and a naive disk check on `/` reports a misleading number.
- **Test a new method before letting it decide.** The rolling detector looked like an upgrade and was put in charge of the API first. Measuring it showed that it missed half of the mild anomalies.
- **Feature choice affects results.** Adding network traffic increased false alarms.

## Limitations

- Only CPU is evaluated for anomalies. Memory, disk, and error-rate detection are not implemented.
- The z-score and Isolation Forest are trained on one machine's normal behavior and will need retraining if conditions change (baseline drift).
- The rolling limit misses anomalies that follow a recent spike and gets used to sustained load, so it does not decide.
- `run_scenario.py` does not check that the machine is idle before it starts.
- Isolation Forest uses a single feature here, so it cannot show the multi-metric advantages it is designed for.
- The summary describes the moment an incident opened. Logs that arrive later are not added.
- Checks run inside the API process, so the backend must run as a single process, and nothing is checked while it is down.
- Incident summaries match the words `ERROR` and `WARNING` in log lines. They show what happened at the same time as an anomaly, not its cause. Alloy looks for new containers about once a minute, so logs from a container that has just started may be missing.
- A Slack message that fails to send is logged but not retried.
- The incident list on the dashboard comes from the backend logs, so incidents that opened outside the selected time range are not shown there. `/incidents` lists them all.
- The automated tests cover the API and detector logic with simulated Prometheus and Loki responses. The data scripts are untested, and nothing tests the full running stack.
- macOS-specific details (the disk path and the `en0` network interface) need changing on other systems.
- The log generator produces synthetic logs.

## Security notes

- The API, Prometheus, Grafana, and Loki are bound to `127.0.0.1`. The API has no authentication, so do not expose it.
- The backend container runs as a non-root user and mounts the model folder read-only.
- Alloy mounts the Docker socket to read container logs. That gives it visibility into Docker, which is acceptable on a personal laptop but should not be copied to shared or public servers.
- Change the default Grafana password on first login.
- The Slack webhook URL is read from `.env`, which Git ignores, and is never written to the logs. Log text is escaped before it is sent, so a log line cannot trigger `@channel`.
- Incident summaries sent to Slack contain log messages, so do not turn this on if your logs hold sensitive data.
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
- [x] Rolling detector and sleep guard in the API
- [x] Evaluate the rolling detector on the labeled scenarios
- [ ] Idle check in the scenario script
- [x] Rule-based incident summaries that combine an anomaly with related logs
- [x] Automatic checks, with repeated anomalies grouped into one incident
- [x] Grafana dashboard loaded from the repository
- [x] Slack notifications when an incident opens and resolves
- [ ] Optional: summaries written by a local LLM from the same evidence
- [ ] Anomaly detection on more metrics (memory, network, log error rate)
- [x] Automated tests for the API
- [x] Containerize the backend and run everything with Docker Compose
- [x] CI with GitHub Actions (tests)
- [x] Docker build in CI
- [ ] Dependency scan in CI
- [ ] Infrastructure as Code with Terraform against a local emulator, to stay free
- [ ] Architecture diagram and demo video

## Author

Renad Al-Harbi, Computer Science graduate interested in cloud engineering and AI.

[LinkedIn](https://linkedin.com/in/iam-renad-alharbi) · [GitHub](https://github.com/lrenad)
