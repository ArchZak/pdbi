variable "name" {
  type = string
}

variable "role_arn" {
  type = string
}

variable "image_uri" {
  type = string
}

variable "memory_mb" {
  type = number
}

variable "timeout_seconds" {
  type = number
}

variable "storage_mb" {
  type = number
}

variable "command" {
  type = list(string)
}

variable "environment" {
  type = map(string)
}

variable "allow_recursion" {
  type = bool
}

variable "event_sources" {
  type = map(string)
}

variable "architectures" {
  type = list(string)
}
