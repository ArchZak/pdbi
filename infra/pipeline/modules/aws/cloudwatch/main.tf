resource "aws_cloudwatch_metric_alarm" "app" {
  for_each            = var.alarms
  alarm_name          = "${var.name}-alarm-${each.key}"
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  dimensions          = each.value.dimensions
  statistic           = each.value.stat
  period              = 60
  evaluation_periods  = each.value.periods
  threshold           = each.value.threshold
  comparison_operator = each.value.comparison
  treat_missing_data  = each.value.missing
  alarm_actions       = [var.topic_arn]
  ok_actions          = [var.topic_arn]
}

resource "aws_cloudwatch_dashboard" "app" {
  dashboard_name = var.name
  dashboard_body = jsonencode({ widgets = [for i, panel in var.panels : {
    type       = "metric", x = i % 2 * 12, y = floor(i / 2) * 6, width = 12, height = 6
    properties = merge(panel, { region = data.aws_region.current.region, period = 60, view = "timeSeries" })
  }] })
}
