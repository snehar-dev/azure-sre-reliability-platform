# These outputs map directly to the GitHub Secrets the CI/CD pipeline expects
# (see README.md "Deployment" section and .github/workflows/ci-cd.yml).

output "resource_group_name" {
  description = "Maps to the RESOURCE_GROUP GitHub secret."
  value       = azurerm_resource_group.main.name
}

output "acr_login_server" {
  description = "Maps to the ACR_LOGIN_SERVER GitHub secret."
  value       = azurerm_container_registry.acr.login_server
}

output "acr_name" {
  description = "Maps to the ACR_NAME GitHub secret (used by azure/container-apps-deploy-action in the deploy job)."
  value       = azurerm_container_registry.acr.name
}

output "acr_admin_username" {
  description = "Maps to the ACR_USERNAME GitHub secret."
  value       = azurerm_container_registry.acr.admin_username
}

output "acr_admin_password" {
  description = "Maps to the ACR_PASSWORD GitHub secret."
  value       = azurerm_container_registry.acr.admin_password
  sensitive   = true
}

output "order_service_url" {
  description = "Maps to the ORDER_SERVICE_URL GitHub secret. Used by the CI smoke-test step."
  value       = "https://${azurerm_container_app.order_service.ingress[0].fqdn}"
}

output "inventory_service_url" {
  description = "Maps to the INVENTORY_SERVICE_URL GitHub secret. Used by the CI smoke-test step."
  value       = "https://${azurerm_container_app.inventory_service.ingress[0].fqdn}"
}

output "application_insights_connection_string" {
  description = "Connection string for Application Insights, useful for local debugging against the cloud instance."
  value       = azurerm_application_insights.main.connection_string
  sensitive   = true
}

output "log_analytics_workspace_id" {
  description = "Workspace ID (GUID), useful for local debugging / Azure Monitor Logs SDKs."
  value       = azurerm_log_analytics_workspace.main.workspace_id
}

output "log_analytics_workspace_resource_id" {
  description = "Full ARM resource ID of the Log Analytics workspace. This is what Grafana's Azure Monitor data source needs for the 'resource' field on each panel query (see docs/grafana-setup.md)."
  value       = azurerm_log_analytics_workspace.main.id
}

output "self_healing_logic_app_name" {
  description = "Name of the Logic App that performs automated restarts, for quick lookup in the Azure Portal run history."
  value       = azurerm_logic_app_workflow.self_healing.name
}
