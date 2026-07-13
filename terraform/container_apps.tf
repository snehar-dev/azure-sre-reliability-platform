# NOTE on ingress: both apps use external ingress so the CI smoke-test step
# (see .github/workflows/ci-cd.yml) can curl them directly by public FQDN.
# For a production-hardened variant, set inventory-service ingress to
# external_enabled = false and have order-service reach it over the Container
# Apps environment's internal DNS instead.

resource "azurerm_container_app" "inventory_service" {
  name                         = "${var.project_name}-${var.environment}-inventory-service"
  container_app_environment_id = azurerm_container_app_environment.main.id
  resource_group_name          = azurerm_resource_group.main.name
  revision_mode                = "Single"
  tags                         = var.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.container_apps.id]
  }

  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = azurerm_user_assigned_identity.container_apps.id
  }

  ingress {
    external_enabled = true
    target_port      = 5001
    transport        = "http"
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = var.inventory_service_min_replicas
    max_replicas = var.inventory_service_max_replicas

    container {
      name   = "inventory-service"
      image  = "${azurerm_container_registry.acr.login_server}/inventory-service:${var.container_image_tag}"
      cpu    = 0.25
      memory = "0.5Gi"

      env {
        name  = "APPLICATIONINSIGHTS_CONNECTION_STRING"
        value = azurerm_application_insights.main.connection_string
      }

      liveness_probe {
        transport = "HTTP"
        path      = "/health"
        port      = 5001
      }

      readiness_probe {
        transport = "HTTP"
        path      = "/ready"
        port      = 5001
      }
    }
  }

  depends_on = [azurerm_role_assignment.acr_pull]
}

resource "azurerm_container_app" "order_service" {
  name                         = "${var.project_name}-${var.environment}-order-service"
  container_app_environment_id = azurerm_container_app_environment.main.id
  resource_group_name          = azurerm_resource_group.main.name
  revision_mode                = "Single"
  tags                         = var.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.container_apps.id]
  }

  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = azurerm_user_assigned_identity.container_apps.id
  }

  ingress {
    external_enabled = true
    target_port      = 5000
    transport        = "http"
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = var.order_service_min_replicas
    max_replicas = var.order_service_max_replicas

    container {
      name   = "order-service"
      image  = "${azurerm_container_registry.acr.login_server}/order-service:${var.container_image_tag}"
      cpu    = 0.25
      memory = "0.5Gi"

      env {
        name  = "INVENTORY_SERVICE_URL"
        value = "https://${azurerm_container_app.inventory_service.ingress[0].fqdn}"
      }

      env {
        name  = "APPLICATIONINSIGHTS_CONNECTION_STRING"
        value = azurerm_application_insights.main.connection_string
      }

      liveness_probe {
        transport = "HTTP"
        path      = "/health"
        port      = 5000
      }

      readiness_probe {
        transport = "HTTP"
        path      = "/ready"
        port      = 5000
      }
    }
  }

  depends_on = [azurerm_role_assignment.acr_pull, azurerm_container_app.inventory_service]
}
