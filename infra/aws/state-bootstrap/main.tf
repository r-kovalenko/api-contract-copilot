variable "aws_account_id" {
  type        = string
  description = "Explicit target commercial AWS account."
  validation {
    condition     = can(regex("^[0-9]{12}$", var.aws_account_id))
    error_message = "Supply a 12-digit AWS account ID."
  }
}

variable "aws_region" {
  type        = string
  description = "Owner-selected commercial AWS region."
  validation {
    condition     = can(regex("^(us|eu|ap|sa|ca|me|af|il|mx)-[a-z]+-[0-9]+$", var.aws_region))
    error_message = "Supply a commercial AWS region."
  }
}

locals {
  bucket_name = "copilot-tfstate-${var.aws_account_id}-${var.aws_region}"
  bucket_arn  = "arn:aws:s3:::${local.bucket_name}"
  state_key   = "staging/foundation/terraform.tfstate"
}

# This bootstrap keeps its own state local, independent of the bucket it manages.
resource "aws_s3_bucket" "state" {
  bucket        = local.bucket_name
  force_destroy = false
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_policy" "state" {
  bucket = aws_s3_bucket.state.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [local.bucket_arn, "${local.bucket_arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

# Attach separately to an approved infrastructure operator, never the image publisher.
# This policy grants state access only; it grants no permission to manage infrastructure.
resource "aws_iam_policy" "foundation_state" {
  name = "api-contract-copilot-staging-foundation-state"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ListFoundationState"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = local.bucket_arn
        Condition = { StringEquals = { "s3:prefix" = [
          local.state_key, "${local.state_key}.tflock"
        ] } }
      },
      {
        Sid      = "ReadWriteFoundationState"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${local.bucket_arn}/${local.state_key}"
      },
      {
        Sid      = "ManageFoundationLock"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
        Resource = "${local.bucket_arn}/${local.state_key}.tflock"
      }
    ]
  })
}

output "bucket_name" {
  value = aws_s3_bucket.state.bucket
}

output "foundation_state_policy_arn" {
  value       = aws_iam_policy.foundation_state.arn
  description = "Unattached state-only policy for a separately approved infrastructure operator."
}

output "foundation_backend_config" {
  value = {
    bucket              = local.bucket_name
    key                 = local.state_key
    region              = var.aws_region
    allowed_account_ids = [var.aws_account_id]
    encrypt             = true
    use_lockfile        = true
  }
  description = "Nonsecret S3 backend settings. Use only the default Terraform workspace."
}
