# Grafana Setup

This guide wires up Grafana to the Log Analytics workspace that `terraform/` provisions, then imports the pre-built dashboard at [`grafana-dashboard.json`](./grafana-dashboard.json).

The dashboard's stat panels intentionally run the **same KQL** used by the Azure Monitor alert rules in [`terraform/monitoring.tf`](../terraform/monitoring.tf), so what you see on screen is exactly what the self-healing Logic App reacts to.

## 1. Get a Grafana instance

Either works:

- **Grafana Cloud** (free tier) — sign up at https://grafana.com/auth/sign-up/create-user, no infrastructure to manage.
- **Self-hosted** — run `docker run -d -p 3000:3000 --name grafana grafana/grafana-oss` and open `http://localhost:3000` (default login `admin` / `admin`).

## 2. Create an Azure AD app registration for Grafana

Grafana's Azure Monitor data source authenticates as a service principal. Create one scoped narrowly to read-only access on the Log Analytics workspace:

```bash
az ad sp create-for-rbac \
  --name "grafana-azure-sre-reliability-platform" \
  --role "Log Analytics Reader" \
  --scopes $(terraform -chdir=terraform output -raw log_analytics_workspace_resource_id)
```

This prints `appId` (Client ID), `password` (Client Secret), and `tenant` (Tenant ID). You'll also need your Azure Subscription ID:

```bash
az account show --query id -o tsv
```

Keep these four values handy — treat the Client Secret like any other credential (don't commit it; store it in your password manager or a secrets vault).

## 3. Add the Azure Monitor data source in Grafana

1. In Grafana: **Connections → Data sources → Add data source → Azure Monitor**.
2. Under **Authentication**, choose **App Registration** and enter:
   - Directory (tenant) ID
   - Application (client) ID
   - Client secret
   - Default subscription ID
3. Click **Save & test** — Grafana should confirm it can reach the Azure Monitor API.

## 4. Find your Log Analytics workspace resource ID

The dashboard's panel queries reference a placeholder, `${LOG_ANALYTICS_WORKSPACE_RESOURCE_ID}`, that needs to be replaced with your actual workspace's ARM resource ID. Get it from Terraform:

```bash
terraform -chdir=terraform output -raw log_analytics_workspace_resource_id
```

This returns something like:

```
/subscriptions/<subscription-id>/resourceGroups/azure-sre-reliability-platform-rg/providers/Microsoft.OperationalInsights/workspaces/azure-sre-reliability-platform-logs-ab12cd
```

## 5. Import the dashboard

1. In Grafana: **Dashboards → New → Import**.
2. Upload [`grafana-dashboard.json`](./grafana-dashboard.json) (or paste its contents).
3. When prompted, select the Azure Monitor data source you created in step 3 for the `DS_AZURE_MONITOR` variable.
4. Import, then open the dashboard and edit each panel's query once to replace `${LOG_ANALYTICS_WORKSPACE_RESOURCE_ID}` with the resource ID from step 4 (Grafana doesn't template resource pickers automatically — this is a one-time find-and-replace across the JSON model).

   Faster alternative: before importing, open `grafana-dashboard.json` in a text editor and do a global find-and-replace of `${LOG_ANALYTICS_WORKSPACE_RESOURCE_ID}` with your real resource ID, then import the edited file.

## 6. What you should see

- **Service health at a glance** — error rate %, p95 latency, total requests, and failed requests over the last hour, color-thresholded to match the alert rule defaults (5% error rate, 2000ms p95 latency — see `terraform/variables.tf` if you've customized these).
- **Trends** — request rate by service, error rate over time, p50/p95 latency over time, and cross-service dependency latency (order-service's outbound calls to inventory-service, captured by the OpenCensus instrumentation).
- **Diagnostics** — top failing operations and recent exceptions, for drilling into *why* an alert fired.

If panels show "No data", the most common causes are: the placeholder resource ID wasn't replaced, the service principal's role assignment hasn't propagated yet (can take a few minutes), or there's genuinely no traffic yet — try hitting the services' `/orders` and `/inventory` endpoints a few times first.

## 7. Optional: provisioning as code

For a fully hands-off setup (e.g. spinning up Grafana in CI or via Terraform), Grafana supports [data source provisioning via YAML](https://grafana.com/docs/grafana/latest/administration/provisioning/#data-sources) and [dashboard provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/#dashboards). This project ships the dashboard as a portable JSON file specifically so it can be dropped into a provisioning pipeline later without changes.
