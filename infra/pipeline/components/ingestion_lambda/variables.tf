variable "name" {
  type = string
}

variable "image_uri" {
  type = string
}

variable "bucket" {
  type = string
}

variable "bucket_arn" {
  type = string
}

variable "queue_arn" {
  type = string
}

variable "queue_url" {
  type = string
}

variable "notify" {
  description = "Run notification topic and browser URL. Null when the browser stack is disabled."
  type        = object({ topic_arn = string, app_url = string })
  default     = null
}