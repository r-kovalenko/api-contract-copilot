variable "aws_account_id" {
  description = "Explicit target AWS commercial account; provider rejects other accounts."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id))
    error_message = "Supply the 12-digit target account ID."
  }
}

variable "aws_region" {
  description = "Owner-selected AWS commercial region; no implicit deployment region."
  type        = string
  validation {
    condition     = can(regex("^(us|eu|ap|sa|ca|me|af|il|mx)-[a-z]+-[0-9]+$", var.aws_region))
    error_message = "Supply a commercial AWS region such as us-east-1."
  }
}

variable "monthly_budget_usd" {
  description = "Owner-selected account-wide monthly alert threshold, not a spending cap."
  type        = number
  validation {
    condition     = var.monthly_budget_usd > 0 && var.monthly_budget_usd <= 1000
    error_message = "Choose a positive learning budget no greater than 1000 USD."
  }
}

variable "budget_email" {
  description = "Budget recipient; kept in ignored local inputs and sensitive state."
  type        = string
  sensitive   = true
  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.budget_email))
    error_message = "Supply a valid budget notification email."
  }
}

variable "existing_github_oidc_provider_arn" {
  description = "Reuse an account-owned GitHub OIDC provider; null creates one owned by this stack."
  type        = string
  default     = null
  validation {
    condition = var.existing_github_oidc_provider_arn == null ? true : (
      var.existing_github_oidc_provider_arn == "arn:aws:iam::${var.aws_account_id}:oidc-provider/token.actions.githubusercontent.com"
    )
    error_message = "Existing provider must be GitHub's OIDC provider in the selected account."
  }
}
