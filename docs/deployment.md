# Deploying PDBI

The first deployment is an operator action. Pull requests run the locked Pixi suite, Terraform formatting and validation, and mocked dev/prod plans without AWS credentials. Routine releases use GitHub OIDC and the image digest for the tested commit. Dev and prod use separate VPCs, roles, state keys, and dashboards in us-east-1.

## Bootstrap once per AWS account

Use an authenticated operator profile, Terraform 1.10 or later (CI uses 1.16.2), the AWS CLI, jq, Python 3, and Docker Buildx. Run from the repository root. Bootstrap owns the versioned encrypted state bucket, immutable ECR repository, GitHub OIDC connection, and environment release roles. If this account already has the GitHub OIDC provider, set `TF_VAR_existing_oidc_provider_arn` to its ARN first.

```sh
terraform -chdir=infra/bootstrap init
terraform -chdir=infra/bootstrap apply
```

Move the initial bootstrap state to its own key immediately. On another machine with an existing bootstrap, recreate this ignored backend file with the known bucket name and run init to load the remote state.

```sh
bucket=$(terraform -chdir=infra/bootstrap output -raw state_bucket)
cat > infra/bootstrap/backend_override.tf <<EOF_BACKEND
terraform {
  backend "s3" {
    bucket       = "$bucket"
    key          = "bootstrap/terraform.tfstate"
    region       = "us-east-1"
    use_lockfile = true
  }
}
EOF_BACKEND
terraform -chdir=infra/bootstrap init -migrate-state
terraform -chdir=infra/bootstrap output release_roles
```

Create GitHub environments named `dev` and `prod` in ArchZak/pdbi. Restrict deployments in **both** environments to the `main` branch before assigning the roles. The AWS trust policies match the repository’s immutable OIDC subject and the environment name. Set the environment variable `PDBI_RELEASE_ROLE` in each environment to its corresponding bootstrap output. Use GitHub environment variables, not AWS access keys. Make the Check workflow a required branch check if main is protected.

## First deployment

Use a clean checkout of the reviewed main commit. Set the destination in `ops/alert-email.local` (one address on one line, ignored by Git), or export `ALERT_EMAIL`. The local checkout has the requested recipient configured. The script shows the Terraform plan and asks before applying it. The new VPC uses two private subnets and one NAT gateway for outbound internet access. The NAT gateway is shared across the two zones to limit cost; that zone is a dependency for outbound traffic. NAT, ALB, ECS, and monitoring incur charges while deployed.

```sh
ops/release.sh dev provision
```

This builds the linux/amd64 image, deploys by digest, waits for ECS and the three Lambdas, verifies their image URIs, and checks public login configuration and the unauthenticated API response. Only then does it write a dev release record in SSM. Confirm the SNS subscription from the AWS email. Each environment sends its own confirmation. Smoke checks exercise service availability and auth enforcement; the full signed-in query demo is a separate acceptance test.

Set the repository Actions variable `PDBI_AUTO_DEV=true` **after** the first successful dev deployment to enable automatic releases from main. Until then pushes only run checks. Leave it unset when tearing an environment down. A checkout with an existing stack at a different Terraform state address requires a state migration before provisioning.

## Repeat releases and production promotion

- A green push to main builds an immutable commit-tagged image, or reuses the same tag on a retry. The workflow deploys the digest and updates the dev release record after smoke checks.
- For the **first** production installation, check out the dev-verified commit and run `ops/release.sh prod provision` as the operator. This creates production resources after displaying their plan and uses the dev image digest. For subsequent promotions run **Actions → Release → Run workflow**, select main and `prod`. A mismatch between the checked-out commit and the recorded dev commit stops promotion. Production never rebuilds the image.
- Routine dev CI can create PDBI dev SNS topics and JWT-protected routes on the existing dev HTTP API. It can also manage the dev dashboard and metric alarms, and update the ECS and Lambda application environments. Set the bootstrap `dev_query_api_id` input to grant route creation on that API. IAM policies, Cognito and DynamoDB protection settings, networking, deletions, and unsupported resource types require a reviewed operator `provision` plan. Production releases remain image-only. That plan refreshes AWS state; the CI path uses the locked environment state and validates the workload versions in AWS after rollout.
- If a deployment fails, inspect the Actions log and rerun after correction. A failed dev rollout leaves the last verified release record in place. To release a rollback, revert the change on main, let dev verify it, then promote that release.

## Monitoring

Open CloudWatch in us-east-1 and choose the dashboard `pdbi-dev` or `pdbi-prod`. It shows HTTP API errors and p95 latency, ALB healthy target count, ECS CPU and memory, worker errors and p95 duration, queue age, visible dead letters, and Bedrock errors/throttles. The native Bedrock panel covers the account and region shared by both environments.

| Alarm | Trigger | First place to look |
| --- | --- | --- |
| Frontend unavailable | Zero healthy targets or missing health data for three consecutive minutes | ECS service events and ALB target health |
| API server errors | At least one HTTP 5xx in each of three consecutive minutes | ECS web logs and target health |
| Stuck work | Oldest waiting ingestion or export message exceeds 15 minutes for three consecutive minutes | Worker errors and concurrency |
| Dead letters | A visible dead-letter message in a one-minute sample | Dead-letter Lambda logs and affected query state |

SNS sends alarm and recovery notifications to the confirmed email address. After deployment, check the subscription status in SNS. Record a delivery check using a test notification from the environment's topic when the recipient is ready.

The environment URL is the HTTPS CloudFront distribution. It caches the three public JavaScript and CSS assets for five minutes. Login configuration and authenticated API traffic go through to API Gateway with caching disabled. Cognito redirects users to the distribution. The load balancer requires the private origin header set by CloudFront.

## Dev tester access

Dev uses an invite-only Cognito pool. Give access by creating or selecting each
approved user and adding them to the `pdbi-dev-testers` group. Users who sign in
before receiving membership must sign out and sign back in for a fresh token.
The CloudFront sign-in screen is public. The backend checks group membership
before serving account, history, wizard, or query routes.

The ECS task definition retains old revisions for rollback. The release role does not deregister them.
