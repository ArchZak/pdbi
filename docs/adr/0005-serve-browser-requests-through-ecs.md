# Put the browser API behind a single authenticated gateway

Route browser requests through API Gateway, a VPC link, and an internal load balancer to ECS. Cognito authenticates researchers and the gateway checks access scopes. ECS checks individual run ownership. The asynchronous pipeline continues to use SQS and Lambda.

Use shared DynamoDB transactions for per-owner quotas because gateway throttling is shared and each ECS task sees only part of the traffic. Reserve one of three slots per rolling minute atomically with the submission receipt and history entry. Remove from history hides the list entry while keeping the result and receipt. Account/history reads, changes and query polling use independent allowances.
