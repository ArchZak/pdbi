variable "name" { type = string }
variable "topic_arn" { type = string }
variable "alarms" {
  type = map(object({
    namespace  = string
    metric     = string
    dimensions = map(string)
    stat       = string
    comparison = string
    threshold  = number
    periods    = number
    missing    = string
  }))
}
variable "panels" {
  type = list(object({ title = string, stat = string, metrics = list(list(string)) }))
}
