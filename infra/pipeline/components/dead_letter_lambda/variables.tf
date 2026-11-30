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
