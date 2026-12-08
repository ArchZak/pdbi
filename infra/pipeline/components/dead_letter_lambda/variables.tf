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

variable "dead" {
  type = map(string)
}

variable "notify" {
  type = object({ topic_arn = string, app_url = string })
}