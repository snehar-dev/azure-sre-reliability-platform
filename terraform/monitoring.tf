# ── Action group: fan-out to the self-healing Logic App + optional email ─────
resource "azurerm_monitor_action_group" "self_healing" {
  name                = "${var.project_name}-${var.environment}-self-healing-ag"
  resource_group_name = azurerm_resource_group.main.name
  short_name          = "sre-heal"
  tags                = var.tags

  logic_app_receiver {
    name                    = "restart-unhealthy-app"
    resource_id             = azurerm_logic_app_workflow.self_healing.id
    callback_url            = azapi_resource_action.logic_app_callback_url.output.value
    use_common_alert_schema = true
  }

  dynamic "email_receiver" {
    for_each = var.alert_notification_emails
    content {
      name                    = "oncall-${index(var.alert_notification_emails, email_receiver.value)}"
      email_address           = email_receiver.value
      use_common_alert_schema = true
    }
  }
}

# ── Error-rate alert: failed requests / total requests > threshold ───────────
resource "azurerm_monitor_scheduled_query_rules_alert_v2" "error_rate" {
  name                = "${var.project_name}-${var.environment}-error-rate-alert"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  tags                = var.tags

  evaluation_frequency = "PT1M"
  window_duration      = var.alert_evaluation_window
  scopes               = [azurerm_application_insights.main.id]
  severity             = 2
  enabled              = true
  auto_mitigation_enabled = true
  description          = "Fires when the failed-request percentage across both services exceeds ${var.alert_error_rate_threshold_percent}% over ${var.alert_evaluation_window}."

  criteria {
    query = <<-KQL
      requests
      | summarize total = count(), failed = countif(success == false)
      | extend errorRatePercent = iif(total == 0, 0.0, (todouble(failed) * 100.0) / todouble(total))
      | project errorRatePercent
    KQL

    time_aggregation_method = "Maximum"
    threshold               = var.alert_error_rate_threshold_percent
    operator                = "GreaterThan"

    failing_periods {
      minimum_failing_periods_to_trigger_alert = 1
      number_of_evaluation_periods             = 1
    }
  }

  action {
    action_groups = [azurerm_monitor_action_group.self_healing.id]
  }
}

# ── Latency alert: p95 request duration > threshold ───────────────────────────
resource "azurerm_monitor_scheduled_query_rules_alert_v2" "latency_p95" {
  name                = "${var.project_name}-${var.environment}-latency-p95-alert"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  tags                = var.tags

  evaluation_frequency    = "PT1M"
  window_duration         = var.alert_evaluation_window
  scopes                  = [azurerm_application_insights.main.id]
  severity                = 2
  enabled                 = true
  auto_mitigation_enabled = true
  description             = "Fires when p95 request duration exceeds ${var.alert_latency_p95_threshold_ms}ms over ${var.alert_evaluation_window}."

  criteria {
    query = <<-KQL
      requests
      | summarize p95DurationMs = percentile(duration, 95)
    KQL

    time_aggregation_method = "Maximum"
    threshold               = var.alert_latency_p95_threshold_ms
    operator                = "GreaterThan"

    failing_periods {
      minimum_failing_periods_to_trigger_alert = 1
      number_of_evaluation_periods             = 1
    }
  }

  action {
    action_groups = [azurerm_monitor_action_group.self_healing.id]
  }
}
