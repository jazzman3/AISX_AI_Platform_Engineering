data "aws_availability_zones" "available" { state = "available" }
locals {
  tags = { Project = "AISX-Platform", Environment = var.cluster_name, ManagedBy = "Terraform" }
  azs  = slice(data.aws_availability_zones.available.names, 0, 3)
}
module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "5.21.0"
  name    = var.cluster_name
  cidr    = "10.80.0.0/16"
  azs     = local.azs
  private_subnets = [
    "10.80.0.0/20", "10.80.16.0/20", "10.80.32.0/20"
  ]
  public_subnets = [
    "10.80.48.0/24", "10.80.49.0/24", "10.80.50.0/24"
  ]
  enable_nat_gateway     = true
  single_nat_gateway     = false
  one_nat_gateway_per_az = true
  enable_dns_hostnames   = true
  public_subnet_tags     = { "kubernetes.io/role/elb" = "1" }
  private_subnet_tags    = { "kubernetes.io/role/internal-elb" = "1" }
  tags                   = local.tags
}
module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "20.34.0"
  cluster_name                    = var.cluster_name
  cluster_version                 = var.cluster_version
  cluster_endpoint_private_access = true
  cluster_endpoint_public_access  = length(var.public_api_cidrs) > 0
  cluster_endpoint_public_access_cidrs = var.public_api_cidrs
  enable_cluster_creator_admin_permissions = false
  cluster_enabled_log_types = ["api", "audit", "authenticator", "controllerManager", "scheduler"]
  cloudwatch_log_group_retention_in_days = 30
  vpc_id     = module.vpc.vpc_id
  subnet_ids = module.vpc.private_subnets
  authentication_mode = "API"
  access_entries = {
    operator = {
      principal_arn = var.operator_role_arn
      policy_associations = {
        admin = {
          policy_arn = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"
          access_scope = { type = "cluster" }
        }
      }
    }
  }
  cluster_addons = {
    vpc-cni                = { before_compute = true, configuration_values = jsonencode({ enableNetworkPolicy = "true" }) }
    coredns                = {}
    kube-proxy             = {}
    eks-pod-identity-agent = {}
  }
  eks_managed_node_groups = merge({
    cpu = {
      ami_type       = "AL2023_x86_64_STANDARD"
      instance_types = var.cpu_instance_types
      min_size       = 2
      max_size       = 12
      desired_size   = 3
      labels         = { "aisx.io/pool" = "cpu" }
      metadata_options = {
        http_endpoint               = "enabled"
        http_tokens                 = "required"
        http_put_response_hop_limit = 1
      }
    }
    }, var.gpu_enabled ? {
    gpu = {
      ami_type       = "AL2023_x86_64_NVIDIA"
      instance_types = var.gpu_instance_types
      min_size       = 0
      max_size       = 12
      desired_size   = var.gpu_desired
      labels         = { "aisx.io/pool" = "gpu" }
      taints         = { gpu = { key = "nvidia.com/gpu", value = "true", effect = "NO_SCHEDULE" } }
      metadata_options = {
        http_endpoint               = "enabled"
        http_tokens                 = "required"
        http_put_response_hop_limit = 1
      }
    }
  } : {})
  tags = local.tags
}
resource "aws_ecr_repository" "workload" {
  name                 = "${var.cluster_name}/workload"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration { scan_on_push = true }
  encryption_configuration { encryption_type = "AES256" }
  tags = local.tags
}
resource "aws_iam_role" "secret" {
  for_each = var.secret_access
  name = "${substr(var.cluster_name, 0, 20)}-${substr(each.key, 0, 25)}-${substr(sha256(each.key), 0, 10)}"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = { Service = "pods.eks.amazonaws.com" }
      Action = ["sts:AssumeRole", "sts:TagSession"]
      Condition = { StringEquals = { "aws:RequestTag/kubernetes-namespace" = each.key, "aws:RequestTag/kubernetes-service-account" = "workload" } }
    }]
  })
  tags = local.tags
}
resource "aws_iam_role_policy" "secret" {
  for_each = var.secret_access
  role = aws_iam_role.secret[each.key].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([{
      Effect = "Allow"
      Action = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"]
      Resource = each.value.secret_arn
    }], each.value.kms_arn == null ? [] : [{
      Effect = "Allow"
      Action = ["kms:Decrypt"]
      Resource = each.value.kms_arn
      Condition = { StringEquals = { "kms:ViaService" = "secretsmanager.${var.region}.amazonaws.com" } }
    }])
  })
}
resource "aws_eks_pod_identity_association" "secret" {
  for_each = var.secret_access
  cluster_name    = module.eks.cluster_name
  namespace       = each.key
  service_account = "workload"
  role_arn        = aws_iam_role.secret[each.key].arn
  depends_on      = [aws_iam_role_policy.secret]
}
