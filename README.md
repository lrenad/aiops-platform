# AIOps Monitoring Platform
 
A monitoring project that collects metrics and logs from my machine and shows them on dashboards. Machine learning to detect unusual behavior is planned next.
  
## What it does now
 
- Collects CPU, memory, disk, and network metrics with Prometheus and Node Exporter
- Collects Docker container logs with Grafana Alloy and Loki
- Shows metrics and logs in Grafana dashboards
- Includes a sample app that produces INFO, WARNING, and ERROR logs for testing
-  
## Tools
 
Docker, Docker Compose, Prometheus, Grafana, Loki, Grafana Alloy, Python
 
## Run it
 
You need Homebrew and Docker Desktop on a Mac.
 
```bash
git clone https://github.com/lrenad/aiops-platform.git
cd aiops-platform
 
brew install node_exporter
brew services start node_exporter
 
docker compose up -d
```
 
Then open:
 
- Grafana: http://localhost:3000
- Prometheus: http://localhost:9090
In Grafana, add two data sources:
 
- Prometheus: `http://prometheus:9090`
- Loki: `http://loki:3100`
## Try it
 
Create CPU load and watch the dashboard rise:
 
```bash
yes > /dev/null
```
 
Stop it with `Ctrl+C`.
 
## Notes
 
- Built and tested on a MacBook (Apple Silicon). The disk path and network name in the queries are macOS-specific.
- Everything runs locally and is only reachable from this machine.
## Roadmap
 
- [x] Prometheus and Grafana dashboards
- [x] Log collection with Loki and Alloy
- [x] FastAPI backend
- [ ] Anomaly detection with Isolation Forest
- [ ] Incident summaries from metrics and logs
- [ ] CI with GitHub Actions
 
