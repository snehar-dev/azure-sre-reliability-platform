# Runbooks

What to do when an alert fires. Each section maps to one of the two Azure Monitor alert rules defined in [`terraform/monitoring.tf`](../terraform/monitoring.tf) and mirrors the panels on the Grafana dashboard (see [`grafana-setup.md`](./grafana-setup.md)).

Both alerts feed the same action group, which does two things in parallel: triggers the self-healing Logic App (see [`terraform/self_healing.tf`](../terraform/self_healing.tf)) and, if you configured `alert_notification_emails` in `terraform.tfvars`, emails you.

## Alert: High error rate

**Fires when:** more than `alert_error_rate_threshold_percent` (default 5%) of requests to either service failed, evaluated over `alert_evaluation_window` (default `PT5M`, a 5-minute rolling window). The underlying KQL runs against the `requests` table in Application Insights, so this counts server-side 5xx responses (and Flask exceptions that surface as failed requests), not client errors like 4xx.

**What self-healing does automatically:**

1. The Logic App's HTTP trigger receives the alert payload in Azure Monitor's common alert schema.
2. It extracts the affected resource's ARM ID from `data.essentials.alertTargetIDs[0]` — this is scoped per-Container-App, so the Logic App only acts on whichever service (order-service or inventory-service) actually breached the threshold.
3. It calls the ARM API (`GET .../containerApps/<name>?api-version=2023-05-01`) using its system-assigned managed identity to look up `properties.latestRevisionName`.
4. It calls the ARM API again to restart that revision (`POST .../revisions/<revision>/restart`).

This is a blunt instrument — a full revision restart, not a rolling one — chosen because both services are already configured to scale to zero (`order_service_min_replicas` / `inventory_service_min_replicas` default to 0), so a brief restart of a low-traffic dev/demo service is an acceptable trade-off for automatic recovery. It's a reasonable first response to transient failures (a bad dependency call, a memory leak, a stuck connection pool) but won't help if the error is caused by a bad deployment or an external dependency that's actually down.

**How to verify it worked:**

- In the Azure Portal, go to the Logic App resource (name from `terraform output -raw self_healing_logic_app_name`) → **Run history**. You should see a run starting within a minute or two of the alert firing. Click into it to see each of the four actions (`Extract_target_resource_id`, `Get_container_app`, `Restart_revision`, `Respond_ok`) and confirm the run **Succeeded**.
- On the Grafana dashboard, watch the "error rate over time" panel — it should trend back down within the next evaluation window or two after the restart.
- `curl` the affected service's `/health` endpoint directly to confirm it's responding.

**If the error rate doesn't recover after self-healing runs:**

- Check the Logic App run history for a **Failed** run — the most common cause is the managed identity's role assignment not having propagated yet (can take a few minutes after first `terraform apply`), which shows up as a 403 on the `Get_container_app` or `Restart_revision` action.
- Check recent deployments: `az containerapp revision list --name <order-service|inventory-service> --resource-group <rg>` — if the most recent revision is new, the problem is likely in the code just shipped, not something a restart can fix. Consider rolling back by activating the previous healthy revision (`az containerapp revision activate` / `deactivate`), or reverting the commit and letting CI redeploy.
- Check the dependency direction: order-service calls inventory-service's `/inventory/<item>` endpoint synchronously on every order creation. If inventory-service itself is unhealthy, order-service's error rate will rise too even though inventory-service is the real root cause — check inventory-service's own dashboard panels and alert history first.
- Check Application Insights' **Failures** blade (or the dashboard's "recent exceptions" panel) for the actual exception messages/stack traces driving the failures.

## Alert: High p95 latency

**Fires when:** p95 request latency exceeds `alert_latency_p95_threshold_ms` (default 2000ms), evaluated over the same 5-minute rolling window, again per-service.

**What self-healing does automatically:** identical restart flow as above. A restart can help if latency is climbing due to resource exhaustion within a specific replica (memory pressure, a slow leak, an accumulating connection pool) since a fresh replica starts with a clean slate.

**How to verify it worked:** same steps as above — Logic App run history, then watch the "p50/p95 latency over time" panel on the Grafana dashboard for the affected service.

**If latency doesn't recover after self-healing runs:**

- Check whether the service is scaling. Both services default to `max_replicas = 2` (`terraform/variables.tf`); if traffic has grown beyond what 2 replicas can handle, a restart won't help — you'll need to raise `order_service_max_replicas` / `inventory_service_max_replicas` in `terraform.tfvars` and re-apply.
- Check the "cross-service dependency latency" panel — if inventory-service's response time to order-service's calls has grown, the bottleneck may be inventory-service, not order-service, even though order-service's alert fired first (since it's the one blocking on the slow call).
- Check for cold starts: because both services scale to zero when idle, the very first request after a period of no traffic will include container startup time in its latency. If your traffic pattern is bursty, consider raising `*_min_replicas` from 0 to 1 for the affected service to keep at least one warm replica running (at the cost of a small always-on compute bill — see the README's cost table).
- Check Application Insights' **Performance** blade for the specific slow operations driving the p95 up, rather than assuming it's evenly distributed across all endpoints.

## General escalation

If neither alert's self-healing response resolves the issue within a couple of evaluation windows (roughly 10-15 minutes), treat it as needing human investigation rather than letting the Logic App keep restarting the same revision on a loop:

- Pull the full picture from Grafana (all three dashboard rows: service health, trends, diagnostics) rather than reacting to a single panel in isolation.
- Check `az monitor activity-log list --resource-group <rg> --offset 1h` for any control-plane changes (deployments, scaling events, role assignment changes) around the time the alert started.
- If the root cause turns out to be a bad deploy, the fastest recovery path is usually reverting the offending commit on `main` and letting the existing CI/CD pipeline redeploy the last-known-good image, rather than manually patching Container Apps out-of-band (which the next CI run would otherwise overwrite anyway).
