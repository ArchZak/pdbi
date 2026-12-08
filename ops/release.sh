#!/usr/bin/env bash
# Run from a clean checkout of the commit being released.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
environment=${1:?choose dev or prod}
mode=${2:-release}
case "$environment:$mode" in dev:release|prod:release|dev:provision|prod:provision) ;; *) exit 2 ;; esac
export AWS_DEFAULT_REGION=us-east-1 AWS_REGION=us-east-1 TF_IN_AUTOMATION=true
account=$(aws sts get-caller-identity --query Account --output text)
repository="$account.dkr.ecr.us-east-1.amazonaws.com/pdbi"
commit=$(git rev-parse HEAD)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
if [[ -n "$(git status --porcelain --untracked-files=normal)" ]]; then
  echo "Commit local changes before releasing an image." >&2
  exit 1
fi

if [[ $mode == provision ]]; then
  if [[ -z ${ALERT_EMAIL:-} && -f ops/alert-email.local ]]; then ALERT_EMAIL=$(cat ops/alert-email.local); fi
  : "${ALERT_EMAIL:?Set ALERT_EMAIL to the SNS subscription address}"
  export TF_VAR_alert_email="$ALERT_EMAIL"
else
  TF_VAR_alert_email=$(aws ssm get-parameter --name "/pdbi/$environment/alert-email" --query Parameter.Value --output text)
  export TF_VAR_alert_email
fi

if [[ $environment == dev ]]; then
  if ! digest=$(aws ecr describe-images --repository-name pdbi --image-ids "imageTag=$commit" \
      --query 'imageDetails[0].imageDigest' --output text 2>"$tmp/ecr-error"); then
    if ! grep -q 'ImageNotFoundException' "$tmp/ecr-error"; then cat "$tmp/ecr-error" >&2; exit 1; fi
    aws ecr get-login-password | docker login --username AWS --password-stdin "${repository%/*}"
    docker buildx build --platform linux/amd64 --provenance=false --sbom=false \
      -f backend/Dockerfile -t "$repository:$commit" --push .
    digest=$(aws ecr describe-images --repository-name pdbi --image-ids "imageTag=$commit" \
      --query 'imageDetails[0].imageDigest' --output text)
  fi
else
  receipt=$(aws ssm get-parameter --name /pdbi/dev/verified-release --query Parameter.Value --output text)
  if [[ $(jq -r .commit <<<"$receipt") != "$commit" ]]; then
    echo "Check out the current dev-verified commit before promoting." >&2
    exit 1
  fi
  digest=$(jq -er .digest <<<"$receipt")
fi
[[ $digest =~ ^sha256:[a-f0-9]{64}$ ]]
export TF_VAR_image_uri="$repository@$digest" TF_VAR_environment="$environment"
tf=(terraform -chdir=infra/environment)
"${tf[@]}" init -input=false -lockfile=readonly -reconfigure \
  -backend-config="bucket=pdbi-tfstate-$account-us-east-1" -backend-config="key=$environment/terraform.tfstate"
if [[ $mode == provision ]]; then
  "${tf[@]}" plan -lock-timeout=5m -out="$tmp/plan"
  read -r -p "Apply the displayed $environment infrastructure plan? [yes/no] " confirmation
  [[ $confirmation == yes ]]
else
  # The plan check allows supported dev infrastructure and keeps production image-only.
  "${tf[@]}" plan -refresh=false -lock-timeout=5m -out="$tmp/plan"
  "${tf[@]}" show -json "$tmp/plan" | python3 ops/check_release_plan.py --environment "$environment"
fi
"${tf[@]}" apply -input=false -lock-timeout=5m "$tmp/plan"
url=$("${tf[@]}" output -raw url)
aws ecs wait services-stable --cluster "pdbi-$environment-web" --services "pdbi-$environment-web"
task=$(aws ecs describe-services --cluster "pdbi-$environment-web" --services "pdbi-$environment-web" \
  --query 'services[0].taskDefinition' --output text)
actual=$(aws ecs describe-task-definition --task-definition "$task" --query "taskDefinition.containerDefinitions[?name=='web'].image | [0]" --output text)
[[ $actual == "$TF_VAR_image_uri" ]]
for suffix in ingest csv query-api; do
  fn="pdbi-$environment-$suffix"
  aws lambda wait function-updated-v2 --function-name "$fn"
  actual=$(aws lambda get-function --function-name "$fn" --query Code.ResolvedImageUri --output text)
  [[ $actual == "$TF_VAR_image_uri" ]]
done
curl -fsS --retry 8 --retry-all-errors "$url/session-config" | jq -e '.mode=="cognito" and (.client_id|length>0)' >/dev/null
[[ $(curl -sS -o /dev/null -w '%{http_code}' "$url/api/account") == 401 ]]
if [[ $mode == provision ]]; then
  aws ssm put-parameter --name "/pdbi/$environment/alert-email" --type String --overwrite --value "$TF_VAR_alert_email" >/dev/null
fi
if [[ $environment == dev ]]; then
  receipt=$(jq -nc --arg commit "$commit" --arg digest "$digest" '{commit:$commit,digest:$digest}')
  aws ssm put-parameter --name /pdbi/dev/verified-release --type String --overwrite --value "$receipt" >/dev/null
fi
echo "Verified $environment at $url ($digest)"
