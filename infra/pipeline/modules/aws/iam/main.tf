resource "aws_iam_role" "this" {
  name = var.name
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = var.principal }
  }] })
}
resource "aws_iam_role_policy" "inline" {
  count  = var.use_inline ? 1 : 0
  role   = aws_iam_role.this.id
  policy = var.policy
}
resource "aws_iam_role_policy_attachment" "managed" {
  for_each   = var.managed_policies
  role       = aws_iam_role.this.name
  policy_arn = each.value
}
