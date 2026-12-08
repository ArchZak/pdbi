variable "limits" { type = map(number) }

variable "auth" {
  type = object({ issuer = string, audience = string, domain = string, origins = list(string), vpc_id = string, subnet_ids = list(string), invite_only = bool })
}

variable "name" { type = string }

variable "image" { type = string }

variable "bucket" { type = string }

variable "bucket_arn" { type = string }

variable "queues" { type = map(string) }

variable "queue_arns" { type = list(string) }

variable "dead" { type = map(string) }
