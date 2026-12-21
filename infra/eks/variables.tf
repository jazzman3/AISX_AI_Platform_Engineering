variable "region" {
  type = string
}
variable "cluster_name" {
  type = string
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,39}$", var.cluster_name))
    error_message = "Use lowercase cluster name."
  }
}
variable "cluster_version" {
  type        = string
  description = "Select an EKS supported Kubernetes minor in your region."
}
variable "operator_role_arn" {
  type        = string
  description = "Existing IAM role with trusted operator federation."
}
variable "public_api_cidrs" {
  type    = list(string)
  default = []
  validation {
    condition     = alltrue([for cidr in var.public_api_cidrs : can(cidrhost(cidr, 0)) && !contains(["0.0.0.0/0", "::/0"], cidr)])
    error_message = "Do not use unrestricted public EKS access."
  }
}
variable "cpu_instance_types" {
  type    = list(string)
  default = ["m6i.xlarge"]
}
variable "gpu_enabled" {
  type    = bool
  default = false
}
variable "gpu_instance_types" {
  type    = list(string)
  default = ["g5.xlarge"]
}
variable "gpu_desired" {
  type    = number
  default = 0
  validation {
    condition     = var.gpu_desired >= 0 && var.gpu_desired <= 12 && floor(var.gpu_desired) == var.gpu_desired
    error_message = "GPU desired capacity must be integer 0-12."
  }
}
variable "secret_access" {
  description = "Map namespace to exact existing AWS secret ARN and optional CMK ARN; never secret values."
  type = map(object({
    secret_arn = string
    kms_arn    = optional(string)
  }))
  default = {}
  validation {
    condition = alltrue([for ns, s in var.secret_access : can(regex("^aisx-[a-z0-9-]+$", ns)) && can(regex("^arn:aws:secretsmanager:[a-z0-9-]+:[0-9]{12}:secret:aisx/${ns}/[A-Za-z0-9_+=.@-]+-[A-Za-z0-9]{6}$", s.secret_arn))])
    error_message = "Use exact namespace-scoped secret ARN."
  }
}
