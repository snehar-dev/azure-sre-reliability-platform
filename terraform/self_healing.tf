# ── Self-healing Logic App ─────────────────────────────────────────────────────
# Flow: Azure Monitor alert (error-rate or latency) --> Action Group -->
# this Logic App --> reads the unhealthy Container App's latest revision -->
# restarts that revision via the Container Apps ARM API, authenticated with
# the workflow's own system-assigned managed identity (no secrets stored).

resource "azurerm_logic_app_workflow" "self_healing" {
  name                = "${var.project_name}-${var.environment}-self-healing-logicapp"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  tags                = var.tags

  identity {
    type = "SystemAssigned"
  }
}

# Grant the Logic App's identity permission to restart revisions on both
# Container Apps (Contributor is broader than strictly required; scope is
# narrowed to the two app resources rather than the whole resource group).
resource "azurerm_role_assignment" "logic_app_can_restart_order_service" {
  scope                = azurerm_container_app.order_service.id
  role_definition_name = "Contributor"
  principal_id         = azurerm_logic_app_workflow.self_healing.identity[0].principal_id
}

resource "azurerm_role_assignment" "logic_app_can_restart_inventory_service" {
  scope                = azurerm_container_app.inventory_service.id
  role_definition_name = "Contributor"
  principal_id         = azurerm_logic_app_workflow.self_healing.identity[0].principal_id
}

# Trigger: HTTP request matching Azure Monitor's "common alert schema".
resource "azurerm_logic_app_trigger_custom" "when_alert_fires" {
  name         = "When_an_Azure_Monitor_alert_is_received"
  logic_app_id = azurerm_logic_app_workflow.self_healing.id

  body = jsonencode({
    type = "Request"
    kind = "Http"
    inputs = {
      method = "POST"
      schema = {
        type = "object"
        properties = {
          data = {
            type = "object"
            properties = {
              essentials = {
                type = "object"
                properties = {
                  alertTargetIDs = { type = "array" }
                  severity       = { type = "string" }
                  monitorCondition = { type = "string" }
                }
              }
            }
          }
        }
      }
    }
  })
}

# Step 1: pull the affected resource ID out of the alert payload.
resource "azurerm_logic_app_action_custom" "extract_target_resource_id" {
  name         = "Extract_target_resource_id"
  logic_app_id = azurerm_logic_app_workflow.self_healing.id

  body = jsonencode({
    type = "Compose"
    inputs = "@first(triggerBody()?['data']?['essentials']?['alertTargetIDs'])"
    runAfter = {}
  })

  depends_on = [azurerm_logic_app_trigger_custom.when_alert_fires]
}

# Step 2: look up the current revision name for that Container App.
resource "azurerm_logic_app_action_custom" "get_container_app" {
  name         = "Get_current_revision_name"
  logic_app_id = azurerm_logic_app_workflow.self_healing.id

  body = jsonencode({
    type = "Http"
    inputs = {
      method       = "GET"
      uri          = "https://management.azure.com/@{outputs('Extract_target_resource_id')}?api-version=2023-05-01"
      authentication = {
        type = "ManagedServiceIdentity"
      }
    }
    runAfter = {
      Extract_target_resource_id = ["Succeeded"]
    }
  })

  depends_on = [azurerm_logic_app_action_custom.extract_target_resource_id]
}

# Step 3: restart that revision.
resource "azurerm_logic_app_action_custom" "restart_revision" {
  name         = "Restart_unhealthy_revision"
  logic_app_id = azurerm_logic_app_workflow.self_healing.id

  body = jsonencode({
    type = "Http"
    inputs = {
      method = "POST"
      uri    = "https://management.azure.com/@{outputs('Extract_target_resource_id')}/revisions/@{body('Get_current_revision_name')?['properties']?['latestRevisionName']}/restart?api-version=2023-05-01"
      authentication = {
        type = "ManagedServiceIdentity"
      }
    }
    runAfter = {
      Get_current_revision_name = ["Succeeded"]
    }
  })

  depends_on = [azurerm_logic_app_action_custom.get_container_app]
}

# Step 4: respond 200 so Azure Monitor records a successful action.
resource "azurerm_logic_app_action_custom" "respond_ok" {
  name         = "Respond_with_200"
  logic_app_id = azurerm_logic_app_workflow.self_healing.id

  body = jsonencode({
    type = "Response"
    kind = "Http"
    inputs = {
      statusCode = 200
      body = {
        message = "Self-healing restart triggered."
      }
    }
    runAfter = {
      Restart_unhealthy_revision = ["Succeeded"]
    }
  })

  depends_on = [azurerm_logic_app_action_custom.restart_revision]
}

# Terraform's azurerm provider can create the HTTP trigger but doesn't expose
# its callback URL as an attribute, so azapi is used to call the ARM
# `listCallbackUrl` action and read the URL back for the action group.
data "azapi_resource" "self_healing_trigger" {
  type      = "Microsoft.Logic/workflows/triggers@2019-05-01"
  parent_id = azurerm_logic_app_workflow.self_healing.id
  name      = "When_an_Azure_Monitor_alert_is_received"

  depends_on = [azurerm_logic_app_trigger_custom.when_alert_fires]
}

resource "azapi_resource_action" "logic_app_callback_url" {
  type        = "Microsoft.Logic/workflows/triggers@2019-05-01"
  resource_id = data.azapi_resource.self_healing_trigger.id
  action      = "listCallbackUrl"
  method      = "POST"
  response_export_values = ["value"]
}
