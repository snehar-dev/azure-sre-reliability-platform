provider "azurerm" {
  features {
    resource_group {
      prevent_deletion_if_contains_resources = false
    }
  }
}

# azapi is used for the one operation azurerm doesn't expose natively:
# reading the callback URL of the Logic App's HTTP trigger so it can be
# wired into the Azure Monitor action group.
provider "azapi" {}
