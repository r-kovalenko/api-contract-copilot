output "scan_review_role_arn" {
  description = "Future protected staging variable AWS_SCAN_REVIEW_ROLE_ARN."
  value       = aws_iam_role.scan_review.arn
}

output "github_publish_role_arn" {
  description = "Future staging environment variable AWS_PUBLISH_ROLE_ARN."
  value       = aws_iam_role.github_publish.arn
}

output "ecr_repository_urls" {
  description = "Private repositories for immutable commit-SHA image tags."
  value       = { for name, repository in aws_ecr_repository.app : name => repository.repository_url }
}

output "aws_region" {
  value = var.aws_region
}
