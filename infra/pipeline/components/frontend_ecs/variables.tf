variable "name" {
  type = string
}

variable "image" {
  type = string
}

variable "bucket" {
  type = string
}

variable "bucket_arn" {
  type = string
}

variable "queues" {
  type = map(string)
}

variable "queue_arns" {
  type = list(string)
}

variable "limits" {
  type = map(number)
}

variable "table_name" {
  type = string
}

variable "table_arn" {
  type = string
}

variable "security_group_id" {
  type = string
}

variable "subnet_ids" {
  type = list(string)
}

variable "target_group_arn" {
  type = string
}

variable "domain" {
  type = string
}

variable "issuer" {
  type = string
}

variable "client_id" {
  type = string
}

variable "invite_only" { type = bool }
variable "notify_topic_arn" {
  type = string
}
