variable "name" {
  type = string
}

variable "origin_domain" {
  type        = string
  description = "API Gateway hostname without scheme."
}

variable "origin_header" {
  type      = object({ name = string, value = string })
  sensitive = true
}

variable "cached_paths" {
  type = list(string)
}