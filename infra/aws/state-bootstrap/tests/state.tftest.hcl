mock_provider "aws" {}

variables {
  aws_account_id = "123456789012"
  aws_region     = "us-east-1"
}

run "private_recoverable_state" {
  command = plan
  assert {
    condition = (
      aws_s3_bucket.state.bucket == "copilot-tfstate-123456789012-us-east-1" &&
      !aws_s3_bucket.state.force_destroy &&
      aws_s3_bucket_public_access_block.state.block_public_acls &&
      aws_s3_bucket_public_access_block.state.block_public_policy &&
      aws_s3_bucket_public_access_block.state.ignore_public_acls &&
      aws_s3_bucket_public_access_block.state.restrict_public_buckets &&
      one(aws_s3_bucket_ownership_controls.state.rule).object_ownership == "BucketOwnerEnforced" &&
      one(aws_s3_bucket_versioning.state.versioning_configuration).status == "Enabled" &&
      one(one(aws_s3_bucket_server_side_encryption_configuration.state.rule).apply_server_side_encryption_by_default).sse_algorithm == "AES256"
    )
    error_message = "State must remain private, encrypted, versioned and protected against forced deletion."
  }
  assert {
    condition = jsondecode(aws_s3_bucket_policy.state.policy).Statement == [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource = [
        "arn:aws:s3:::copilot-tfstate-123456789012-us-east-1",
        "arn:aws:s3:::copilot-tfstate-123456789012-us-east-1/*"
      ]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
    error_message = "Bucket policy must deny HTTP on bucket and objects without granting public access."
  }
  assert {
    condition = (
      output.foundation_backend_config.use_lockfile && output.foundation_backend_config.encrypt &&
      output.foundation_backend_config.allowed_account_ids == ["123456789012"] &&
      output.foundation_backend_config.key == "staging/foundation/terraform.tfstate"
    )
    error_message = "Backend must pin the target account/key and enable encryption plus native S3 locking."
  }
}

run "least_privilege_state_access" {
  command = plan
  assert {
    condition = (
      length(jsondecode(aws_iam_policy.foundation_state.policy).Statement) == 3 &&
      jsondecode(aws_iam_policy.foundation_state.policy).Statement[0].Action == ["s3:ListBucket"] &&
      jsondecode(aws_iam_policy.foundation_state.policy).Statement[0].Resource == "arn:aws:s3:::copilot-tfstate-123456789012-us-east-1" &&
      jsondecode(aws_iam_policy.foundation_state.policy).Statement[0].Condition.StringEquals["s3:prefix"] == [
        "staging/foundation/terraform.tfstate", "staging/foundation/terraform.tfstate.tflock"
      ] &&
      jsondecode(aws_iam_policy.foundation_state.policy).Statement[1].Action == ["s3:GetObject", "s3:PutObject"] &&
      jsondecode(aws_iam_policy.foundation_state.policy).Statement[1].Resource == "arn:aws:s3:::copilot-tfstate-123456789012-us-east-1/staging/foundation/terraform.tfstate" &&
      jsondecode(aws_iam_policy.foundation_state.policy).Statement[2].Action == ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"] &&
      jsondecode(aws_iam_policy.foundation_state.policy).Statement[2].Resource == "arn:aws:s3:::copilot-tfstate-123456789012-us-east-1/staging/foundation/terraform.tfstate.tflock"
    )
    error_message = "Only the lock object may be deleted; other state keys and administration must remain inaccessible."
  }
}

run "reject_invalid_account" {
  command = plan
  variables { aws_account_id = "wrong-account" }
  expect_failures = [var.aws_account_id]
}

run "reject_invalid_region" {
  command = plan
  variables { aws_region = "../other" }
  expect_failures = [var.aws_region]
}
