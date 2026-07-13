# Azure SRE Reliability Platform

> A production-inspired observability and self-healing microservices platform on Azure — built to demonstrate AZ-400 DevOps engineering patterns in a fully open-source, free-tier-friendly stack.

[![Build · Scan · Deploy](https://github.com/snehar-dev/azure-sre-reliability-platform/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/snehar-dev/azure-sre-reliability-platform/actions/workflows/ci-cd.yml)

---

## What this project demonstrates

| AZ-400 Domain | Implementation |
|---|---|
| CI/CD pipelines | GitHub Actions: build → Trivy scan → push to ACR → deploy to Container Apps |
| Infrastructure as Code | Terraform: Container Apps, Log Analytics, App Insights, ACR |
| Security & compliance | Trivy image scanning, non-root containers, secrets via GitHub Secrets |
| Monitoring & feedback | Azure Monitor alerts, Application Insights distributed tracing |
| Release strategy | Health-checked deployments with smoke tests post-deploy |
| Self-healing | Azure Logic App triggers container restart on alert threshold breach |

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                   GitHub Actions CI/CD                   │
│  push → test → trivy scan → ACR push → Container Apps  │
└─────────────────────────┬───────────────────────────────┘
                          │
          ┌───────────────▼───────────────┐
          │   Azure Container Apps Env    │
          │                               │
          │  ┌─────────────────────────┐  │
          │  │     order-service       │  │
          │  │     Flask · port 5000   │  │
          │  └──────────┬──────────────┘  │
          │             │ HTTP            │
          │  ┌──────────▼──────────────┐  │
          │  │   inventory-service     │  │
          │  │   Flask · port 5001     │  │
          │  └─────────────────────────┘  │
          └───────────────────────────────┘
                          │
          ┌───────────────▼───────────────┐
          │        Observability          │
          │  Application Insights (APM)   │
          │  Log Analytics (logs)         │
          │  Azure Monitor (alerts)       │
          │  Grafana (dashboards)         │
          └───────────────────────────────┘
                          │
          ┌───────────────▼───────────────┐
          │        Self-Healing           │
          │  Logic App watches alerts     │
          │  → restarts unhealthy app     │
          └───────────────────────────────┘
```

---

## Services

### order-service (port 5000)
Handles order creation with real-time inventory validation.

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | Liveness probe |
| `/ready` | GET | Readiness probe (checks inventory-service) |
| `/orders` | GET | List all orders |
| `/orders` | POST | Create order (validates stock first) |
| `/orders/<id>` | GET | Get single order |
| `/orders/<id>` | DELETE | Cancel order |

### inventory-service (port 5001)
Manages item stock with reserve and restock operations.

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | Liveness probe |
| `/ready` | GET | Readiness probe |
| `/inventory` | GET | List all items |
| `/inventory/<id>` | GET | Get single item |
| `/inventory/<id>/reserve` | POST | Decrement stock |
| `/inventory/<id>/restock` | POST | Add stock (self-heal trigger) |

---

## Local development

```bash
# Clone the repo
git clone https://github.com/snehar-dev/azure-sre-reliability-platform.git
cd azure-sre-reliability-platform

# Start both services
docker compose up --build

# Test order creation
curl -X POST http://localhost:5000/orders \
  -H "Content-Type: application/json" \
  -d '{"item_id": "item-001", "quantity": 2}'

# Check inventory
curl http://localhost:5001/inventory
```

---

## Deployment

The platform runs across two isolated environments — `dev` (auto-deployed from `develop`) and `preprod` (deployed from `main`, gated by a required reviewer) — each with its own Terraform workspace, resource group, and alert thresholds. See [`/docs/deployment.md`](./docs/deployment.md) for the full step-by-step walkthrough, including GitHub Environments/Secrets setup.

Prerequisites:
- Azure CLI installed and logged in
- Terraform >= 1.7
- Docker

```bash
# 1. Provision infrastructure (repeat per environment)
cd terraform
terraform workspace new dev        # or: preprod
terraform init
terraform apply -var-file=environments/dev.tfvars    # or: environments/preprod.tfvars

# 2. Add GitHub Secrets — repository-level (shared) + per-environment (dev/preprod)
# Repository: ACR_LOGIN_SERVER, ACR_USERNAME, ACR_PASSWORD
# Per-environment: ACR_NAME, AZURE_CREDENTIALS, RESOURCE_GROUP,
#                  ORDER_SERVICE_URL, INVENTORY_SERVICE_URL

# 3. Push — the pipeline handles the rest
git push origin develop   # → auto-deploys to dev
git push origin main      # → deploys to preprod after reviewer approval
```

---

## Observability

- **Distributed traces**: Every cross-service call is traced end-to-end in Application Insights via OpenCensus
- **Structured logs**: All services emit structured JSON logs to Log Analytics
- **Alerts**: Azure Monitor fires on error rate > 5% or p95 latency > 2s, evaluated over a 5-minute rolling window (`terraform/monitoring.tf`)
- **Dashboards**: Grafana connected to Azure Monitor via a 13-panel dashboard-as-code JSON model (see [`/docs/grafana-setup.md`](./docs/grafana-setup.md))
- **Self-healing**: A Logic App with a system-assigned managed identity watches for alerts and restarts the affected Container App's current revision via the ARM API (`terraform/self_healing.tf`)
- **Runbooks**: What to do when an alert fires, what self-healing does automatically, and how to escalate if it doesn't recover — see [`/docs/runbooks.md`](./docs/runbooks.md)

### Testing

Both services ship with pytest suites covering health/readiness probes and all business-logic endpoints (order creation against live/unavailable inventory, stock reservation and restocking, error paths). These run automatically in CI (`test` job in `.github/workflows/ci-cd.yml`) before any image is built or scanned. To run them locally:

```bash
cd order-service && pip install -r requirements.txt && pytest
cd inventory-service && pip install -r requirements.txt && pytest
```

---

## Cost

| Resource | Free tier |
|---|---|
| Azure Container Apps | 180,000 vCPU-seconds/month free |
| Application Insights | 5 GB/month free |
| Log Analytics | 5 GB/month free |
| Azure Container Registry | Basic tier ~$5/month (or use free GitHub Packages) |
| GitHub Actions | 2,000 minutes/month free |

**Estimated monthly cost with scale-to-zero: ~$0–5**

---

## Phases

- [x] Phase 1 — Services, Dockerfiles, CI/CD skeleton
- [x] Phase 2 — Terraform IaC (resource group, ACR, Log Analytics, App Insights, Container Apps Environment + both services)
- [x] Phase 3 — Observability wiring (App Insights, Log Analytics) + pytest suites for both services
- [x] Phase 4 — Alerting + self-healing Logic App
- [x] Phase 5 — Grafana dashboards + runbooks

---

## Author

**Sneha R** — Senior SRE & DevOps Engineer  
[LinkedIn](https://www.linkedin.com/in/r-sneha) · [GitHub](https://github.com/snehar-dev)

Built as a public reference architecture while pursuing AZ-400 (Azure DevOps Engineer Expert).
