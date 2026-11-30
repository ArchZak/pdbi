variable "name" {
  type = string
}

variable "principal" {
  type = string
}

variable "use_inline" {
  type = bool
}

variable "policy" {
  type = string
}

variable "managed_policies" {
  type = set(string)
}
