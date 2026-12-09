locals {
  work            = ["${var.name}-ingest", "${var.name}-csv"]
  dead            = [for queue in local.work : "${queue}-dead"]
  functions       = concat(local.work, ["${var.name}-query-api"])
  wizard_outcomes = ["drafted", "clarified", "rejected", "limited", "invalid", "unavailable"]
  alarms = merge({
    frontend = {
      namespace = "AWS/ApplicationELB", metric = "HealthyHostCount", dimensions = var.health_dimensions
      stat      = "Maximum", comparison = "LessThanThreshold", threshold = 1, periods = 3, missing = "breaching"
    }
    api = {
      namespace = "AWS/ApiGateway", metric = "5xx", dimensions = { ApiId = var.api_id }
      stat      = "Sum", comparison = "GreaterThanOrEqualToThreshold", threshold = 1, periods = 3, missing = "notBreaching"
    }
    wizard = {
      namespace = "PDBI", metric = "WizardRequests", dimensions = { Environment = var.name, Outcome = "unavailable" }
      stat      = "Sum", comparison = "GreaterThanOrEqualToThreshold", threshold = 1, periods = 3, missing = "notBreaching"
    }
    }, { for q in local.work : "${q}-age" => {
      namespace = "AWS/SQS", metric = "ApproximateAgeOfOldestMessage", dimensions = { QueueName = q }
      stat      = "Maximum", comparison = "GreaterThanThreshold", threshold = 900, periods = 3, missing = "notBreaching"
      } }, { for q in local.dead : q => {
      namespace = "AWS/SQS", metric = "ApproximateNumberOfMessagesVisible", dimensions = { QueueName = q }
      stat      = "Maximum", comparison = "GreaterThanThreshold", threshold = 0, periods = 1, missing = "notBreaching"
  } })

  panels = [
    { title = "HTTP API errors", stat = "Sum", metrics = [for m in ["4xx", "5xx"] : ["AWS/ApiGateway", m, "ApiId", var.api_id]] },
    { title = "HTTP API latency (ms)", stat = "p95", metrics = [["AWS/ApiGateway", "Latency", "ApiId", var.api_id]] },
    { title = "Healthy frontend targets", stat = "Maximum", metrics = [["AWS/ApplicationELB", "HealthyHostCount", "LoadBalancer", var.health_dimensions.LoadBalancer, "TargetGroup", var.health_dimensions.TargetGroup]] },
    { title = "ECS utilization (%)", stat = "Average", metrics = [for m in ["CPUUtilization", "MemoryUtilization"] : ["AWS/ECS", m, "ClusterName", "${var.name}-web", "ServiceName", "${var.name}-web"]] },
    { title = "Lambda errors", stat = "Sum", metrics = [for f in local.functions : ["AWS/Lambda", "Errors", "FunctionName", f]] },
    { title = "Lambda duration (ms)", stat = "p95", metrics = [for f in local.functions : ["AWS/Lambda", "Duration", "FunctionName", f]] },
    { title = "Age of oldest queued job (s)", stat = "Maximum", metrics = [for q in local.work : ["AWS/SQS", "ApproximateAgeOfOldestMessage", "QueueName", q]] },
    { title = "Visible dead letters", stat = "Maximum", metrics = [for q in local.dead : ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", q]] },
    { title = "Bedrock errors and throttles (account, region)", stat = "Sum", metrics = [for m in ["InvocationServerErrors", "InvocationClientErrors", "InvocationThrottles"] : ["AWS/Bedrock", m]] },
    { title = "Runs and exports", stat = "Sum", metrics = [for m in ["RunsSubmitted", "RunsCompleted", "ExportsCompleted"] : ["PDBI", m, "Environment", var.name]] },
    { title = "Run duration (s, p90)", stat = "p90", metrics = [["PDBI", "RunDuration", "Environment", var.name]] },
    { title = "Pages fetched by source", stat = "Sum", metrics = [for s in ["uniprot", "pdb"] : ["PDBI", "PagesFetched", "Environment", var.name, "Source", s]] },
    { title = "Rows fetched by source", stat = "Sum", metrics = [for s in ["uniprot", "pdb"] : ["PDBI", "RowsFetched", "Environment", var.name, "Source", s]] },
    { title = "Wizard requests by outcome", stat = "Sum", metrics = [for o in local.wizard_outcomes : ["PDBI", "WizardRequests", "Environment", var.name, "Outcome", o]] },
    { title = "Wizard latency (ms, p95)", stat = "p95", metrics = [["PDBI", "WizardLatency", "Environment", var.name]] }
  ]
}

module "notifications" {
  source = "../../modules/aws/sns"
  name   = "${var.name}-alerts"
  email  = var.email
}
module "cloudwatch" {
  source    = "../../modules/aws/cloudwatch"
  name      = var.name
  topic_arn = module.notifications.topic_arn
  alarms    = local.alarms
  panels    = local.panels
}
