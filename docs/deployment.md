# Deployment Guide

Step-by-step instructions for standing up the Azure SRE Reliability Platform from scratch: provisioning infrastructure with Terraform, wiring up GitHub Actions, and doing a first deploy.

## Environments overview

This project uses two environments, kept isolated from each other in both Terraform state and Azure resources:

| Environment | Branch | Deploy trigger | Replicas | Alert thresholds |
|---|---|---|---|---|
| `dev` | `develop` | Automatic on push | Scale-to-zero (0 min / 2 max) — cheap, forgiving | Looser (5% error rate, 2000ms p95) |
| `preprod` | `main` | Gated by a required reviewer | Always-on (1 min / 3 max) — closer to prod-like behavior | Stricter (3% error rate, 1000ms p95) |

Each environment gets its own Terraform workspace, its own resource group, and its own uniquely-named Azure resources (the `${var.project_name}-${var.environment}-...` naming pattern prevents collisions between the two inside the same subscription). Pushing to `develop` deploys straight to `dev` for fast iteration; pushing to `main` deploys to `preprod` only after a reviewer approves it in GitHub, mirroring how a promotion gate works before anything is exposed more broadly.

There is no separate "production" environment in this project — it's a personal/portfolio deployment with no live production traffic. `preprod` exists to validate changes under stricter, closer-to-production settings before they'd be considered for a real production rollout.

## Prerequisites

- [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) (`az`), logged in: `az login`
- [Terraform](https://developer.hashicorp.com/terraform/install) >= 1.7
- [Docker](https://docs.docker.com/get-docker/) (for local builds/testing; CI builds images too)
- An Azure subscription with permission to create resource groups, Container Registries, Container Apps, Log Analytics, Application Insights, Logic Apps, and role assignments
- A fork or clone of this repository with GitHub Actions enabled, with a `develop` branch created alongside `main`

## 1. One-time setup: dev environment

```bash
cd terraform
terraform workspace new dev
terraform init
terraform plan -var-file=environments/dev.tfvars    # review what will be created
terraform apply -var-file=environments/dev.tfvars   # type "yes" to confirm
```

This creates, in order: a resource group (`azsre-dev-rg`), an Azure Container Registry, a Log Analytics workspace, a workspace-based Application Insights instance, a Container Apps Environment, the `azsre-dev-order-service` and `azsre-dev-inventory-service` Container Apps (scaled to zero replicas until traffic arrives), the Azure Monitor alert rules, the self-healing Logic App, and the action group tying the two together — all suffixed for the `dev` environment.

`terraform apply` takes a few minutes — Container Apps Environments and Log Analytics workspaces are the slowest pieces to come up.

## 2. One-time setup: preprod environment

Repeat the same steps in a separate Terraform workspace with the preprod tfvars file:

```bash
cd terraform
terraform workspace new preprod
terraform plan -var-file=environments/preprod.tfvars
terraform apply -var-file=environments/preprod.tfvars
```

This provisions the same resource types into a separate resource group (`azsre-preprod-rg`) with `azsre-preprod-*` naming, always-on replicas (min 1), and stricter alert thresholds.

Each workspace's state is stored locally and separately under `terraform.tfstate.d/<workspace>/` — no remote backend is required for this project.

## 3. Collect the Terraform outputs

For whichever workspace you just applied:

```bash
terraform output
```

You'll need these values for the next step. To reveal sensitive outputs (ACR password, App Insights connection string):

```bash
terraform output -raw acr_admin_password
terraform output -raw application_insights_connection_string
```

Repeat `terraform workspace select <dev|preprod>` and `terraform output` for the other environment when you're ready to configure its secrets too.

## 4. Configure GitHub Secrets

This project uses [GitHub Environments](https://docs.github.com/actions/deployment/targeting-different-environments/using-environments-for-deployment) so that `dev` and `preprod` can each hold their own values for the same secret names. In your GitHub repo: **Settings → Environments**, create two environments named `dev` and `preprod`. For `preprod`, add a required reviewer under **Deployment protection rules** so deploys pause for manual approval.

**Repository secrets** (shared across both environments — **Settings → Secrets and variables → Actions → New repository secret**):

| Secret | Source |
|---|---|
| `ACR_LOGIN_SERVER` | `terraform output -raw acr_login_server` (either workspace — ACR is shared) |
| `ACR_USERNAME` | `terraform output -raw acr_admin_username` |
| `ACR_PASSWORD` | `terraform output -raw acr_admin_password` |

**Environment secrets** (set once per environment, under each environment's own **Settings → Environments → dev/preprod → Add secret**), using the outputs from that environment's workspace:

| Secret | Source |
|---|---|
| `ACR_NAME` | `terraform output -raw acr_name` |
| `AZURE_CREDENTIALS` | See step 4a below |
| `RESOURCE_GROUP` | `terraform output -raw resource_group_name` |
| `ORDER_SERVICE_URL` | `terraform output -raw order_service_url` |
| `INVENTORY_SERVICE_URL` | `terraform output -raw inventory_service_url` |

See [`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml) for exactly how each is consumed by the `deploy-dev` and `deploy-preprod` jobs.

### 4a. Creating `AZURE_CREDENTIALS`

Each environment's deploy job authenticates with `azure/login@v2` using a service principal. Create one scoped to that environment's resource group:

```bash
az ad sp create-for-rbac \
  --name "azure-sre-reliability-platform-cicd-<dev|preprod>" \
  --role Contributor \
  --scopes /subscriptions/$(az account show --query id -o tsv)/resourceGroups/$(terraform -chdir=terraform output -raw resource_group_name) \
  --sdk-auth
```

Paste the entire JSON output (the whole `{ "clientId": ..., ... }` blob) as the value of that environment's `AZURE_CREDENTIALS` secret. Repeat once per environment (a separate service principal per environment keeps the blast radius of a leaked credential scoped to one resource group).

## 5. Deployment workflow

Once both environments are provisioned and secrets are configured:

- **Push to `develop`** → `deploy-dev` runs automatically. No manual approval required, since dev is meant for fast iteration.
- **Push to `main`** (or merge a PR into it) → `deploy-preprod` waits for a required reviewer to approve the deployment in the **Actions** tab before it runs.

```bash
git push origin develop   # → auto-deploys to dev
git push origin main      # → deploys to preprod after approval
```

The pipeline runs these jobs:

1. **Unit Tests** — `pytest` against both services (matrix job), on every push and PR.
2. **Build & Trivy Scan** — builds each Docker image, scans for CRITICAL/HIGH vulnerabilities (fails the build if any are found and fixable), then pushes to the shared ACR. Runs on pushes to either `develop` or `main`.
3. **Deploy to Container Apps (dev / preprod)** — updates that environment's Container Apps to the new image, then runs a smoke test against `/health` on each service's public URL.

Watch progress under the **Actions** tab of your repository.

## 6. Switching workspaces locally

When running Terraform commands by hand, always confirm which workspace is active first:

```bash
terraform workspace show
terraform workspace select dev       # or: terraform workspace select preprod
terraform plan -var-file=environments/dev.tfvars   # match the tfvars file to the workspace
```

Mismatching a workspace and tfvars file (e.g. `preprod` workspace with `dev.tfvars`) won't fail outright, but will produce a confusing plan — Terraform will try to rename/recreate resources to match whichever tfvars values you passed in. Double-check `terraform workspace show` before every `apply`.

## 7. Verify

```bash
curl https://$(terraform -chdir=terraform output -raw order_service_url | sed 's#https://##')/health
curl https://$(terraform -chdir=terraform output -raw inventory_service_url | sed 's#https://##')/health
```

Both should return `{"status": "healthy", ...}`. Then set up dashboards per [`grafana-setup.md`](./grafana-setup.md) to visualize traffic as it comes in, and review [`runbooks.md`](./runbooks.md) so you know what to expect when an alert fires.

## Tearing down

To avoid ongoing costs (which should be minimal — see the README's cost table — but not zero if you leave traffic running), tear down each workspace separately:

```bash
cd terraform
terraform workspace select dev
terraform destroy -var-file=environments/dev.tfvars

terraform workspace select preprod
terraform destroy -var-file=environments/preprod.tfvars
```

Also remove the `AZURE_CREDENTIALS` service principals created above for each environment, plus any Grafana service principals (`az ad sp delete --id <appId>`), since they aren't cleaned up by `terraform destroy`.
