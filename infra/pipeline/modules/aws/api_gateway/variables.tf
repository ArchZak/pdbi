variable "name" {
  type = string
}

variable "origins" {
  type = list(string)
}

variable "subnet_ids" {
  type = list(string)
}

variable "link_group_id" {
  type = string
}

variable "listener_arn" {
  type = string
}

variable "client_id" {
  type = string
}

variable "issuer" {
  type = string
}

variable "private_routes" {
  type = map(string)
}

variable "public_routes" {
  type = set(string)
}
