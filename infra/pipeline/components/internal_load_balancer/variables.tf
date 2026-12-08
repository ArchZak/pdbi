variable "vpc_id" {
  type = string
}

variable "subnet_ids" {
  type = list(string)
}

variable "security_group_id" {
  type = string
}

variable "origin_header" {
  type      = object({ name = string, value = string })
  sensitive = true
}
