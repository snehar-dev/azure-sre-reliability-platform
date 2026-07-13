variable "project_name" {
  description = "Short name used as a prefix for all resources."
  type        = string
  default     = "azsre"
}

variable "environment" {
  description = "Deployment environment (dev or preprod). Embedded into resource names to keep environments isolated within the same subscription."
  type        = string
  default     = "dev"
}

variable "location" {
  description = "Azure region for all resources."
  type        = string
  default     = "eastus"
}

variable "resource_group_name" {
  description = "Name of the resource group to create. Set per-environment (see terraform/environments/*.tfvars) so dev and preprod don't collide."
  type        = string
  default     = "azsre-dev-rg"
}

variable "container_image_tag" {
  description = "Image tag pushed by CI to deploy (defaults to 'latest')."
  type        = string
  default     = "latest"
}

variable "order_service_min_replicas" {
  type    = number
  default = 0 # scale-to-zero to stay in free tier when idle
}

variable "order_service_max_replicas" {
  type    = number
  default = 2
}

variable "inventory_service_min_replicas" {
  type    = number
  default = 0
}

variable "inventory_service_max_replicas" {
  type    = number
  default = 2
}

variable "alert_error_rate_threshold_percent" {
  description = "Failed-request percentage that triggers the error-rate alert."
  type        = number
  default     = 5
}

variable "alert_latency_p95_threshold_ms" {
  description = "p95 request duration (ms) that triggers the latency alert."
  type        = number
  default     = 2000
}

variable "alert_evaluation_window" {
  description = "Look-back window for log-based alert queries (ISO 8601 duration)."
  type        = string
  default     = "PT5M"
}

variable "alert_notification_emails" {
  description = "Email addresses that receive alert notifications in addition to the self-healing Logic App."
  type        = list(string)
  default     = []
}

variable "tags" {
  description = "Common tags applied to all resources."
  type        = map(string)
  default = {
    project   = "azure-sre-reliability-platform"
    managedBy = "terraform"
  }
}
