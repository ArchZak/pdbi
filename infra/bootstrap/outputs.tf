output "state_bucket" { value = aws_s3_bucket.state.id }
output "repository" { value = aws_ecr_repository.app.repository_url }
output "release_roles" { value = { for env, role in aws_iam_role.release : env => role.arn } }
