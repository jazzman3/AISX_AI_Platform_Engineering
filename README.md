# AISX AI Platform Engineering — Cloud-Native AI Infrastructure
v1.0.0 | AISX LLC

Reusable, policy-aware infrastructure and GitOps workload compiler for AISX AI services. Includes Terraform EKS/VPC/ECR/state and optional GPU pool/Pod Identity, Python compiler, Helm chart, Argo CD projects/applications, Argo Rollouts, HPA, per-workload namespace quota/RBAC/network policy, Secrets Manager CSI configuration, GitHub CI and optional image publication. The bundled FastAPI service is a workload-contract demo, not any actual AISX application.

## Local developer start
Python 3.11+; extract and open in VS Code.
    python -m venv .venv
    source .venv/bin/activate
    python -m pip install -e '.[dev]'
    python -m pytest -q
    aisx-platform plan examples/evaliq.json
    aisx-platform compile examples/evaliq.json
    aisx-platform check examples/evaliq.json
    python -m uvicorn aisx_platform.service:app --host 127.0.0.1 --port 8080

PowerShell activation: .\.venv\Scripts\Activate.ps1. If pytest missing, python -m unittest discover -s tests -v. GET /health, /ready, /analysis and /. Set AISX_FAIL_ANALYSIS=true before starting service for a synthetic failure (health and readiness remain true; analysis false).

## Workload onboarding
Examples evaliq.json and inferenceiq.json have deliberately fictional image digests and repository owner. Replace with real registry/image digest and GitHub URL before onboarding. Each spec defines tenant/app, trusted repo/revision, digest-only image, strategy, CPU/memory/GPU, HPA bounds, quota, reader group and optional exact secret ARN/region. Compiler emits gitops/generated/<namespace>/{tenant.yaml,gitops.yaml,values.yaml}. Keep specs and generated files together in Git. Helm chart renders approved objects; no hand-edited arbitrary manifests. Python compiler is guardrail, not admission controller. Git owners are trusted.
The workload contract: Linux UID/GID 10001, non-root, read-only root, port 8080, HTTP /health and /ready return 200 when healthy, /analysis returns {"ok":true/false}. Real AISX apps need adapters for these endpoints and external metrics; remove synthetic fault injection in production image. No direct internet ingress or egress is provisioned. Baseline permits same-namespace traffic, Argo Rollouts analysis controller inbound and DNS. Add reviewed per-service ingress/TLS/egress policies separately. EKS VPC CNI policy feature must be active; Kubernetes policies are not proof of strong tenant isolation. Tenant readers have log access (sanitize logs), no secrets access or writes. One app per namespace; multiple apps in one tenant use separate namespaces. Group mapping to approved federated identity is operator-managed. Use separate clusters/accounts for untrusted tenants.

## Target infrastructure (billable; do not apply without approval)
Review deployment manual and infrastructure examples. Use an approved AWS role, credentials, region, EKS-supported Kubernetes minor, quota/capacity and subnet ranges.
1. In infra/state run terraform init, terraform plan -out state.tfplan -var region=us-east-1 -var bucket_name=UNIQUE_APPROVED_BUCKET; review, then terraform apply state.tfplan. Preserve bootstrap local state securely.
2. Copy infra/eks/backend.hcl.example to backend.hcl (ignore from commit), edit state bucket/key and region. Copy terraform.tfvars.example to terraform.tfvars, configure operator ARN, supported EKS minor, region. Private API by default; use private network connected operator. Optional restricted public CIDR, never 0/0. GPU disabled by default.
3. terraform init -backend-config=backend.hcl; terraform validate; terraform plan -out eks.tfplan; review IAM/network/estimated cost; apply only approved plan. Use separate state keys per env. VPC has three AZs and NATs; AWS charges apply.
4. AWS CLI: aws eks update-kubeconfig --region REGION --name CLUSTER --alias aisx-dev; kubectl get nodes. Explicit KUBE_CONTEXT=aisx-dev. Bootstrap scripts require approved versions. Install standard cluster controllers using bootstrap/install.sh (Argo CD, Rollouts, Metrics Server). Verify CRDs, readiness, API service, VPC CNI policy. No insecure TLS flag.
5. Optional GPU: enable GPU pool and set desired nodes, validate regional quota/AMI/instance support; run bootstrap/gpu.sh with approved NVIDIA plugin chart version; verify allocatable nvidia.com/gpu. HPA scales pods, not nodes; no Cluster Autoscaler/Karpenter included. Size capacity or separately configure cluster autoscaling with least privilege. GPUs disabled by default.
6. Optional secrets: create approved AWS Secrets Manager secret outside Terraform, named aisx/<namespace>/key. Configure exact ARN and optional customer KMS key in secret_access map; apply reviewed Terraform plan for Pod Identity. Run bootstrap/secrets.sh with approved chart versions; verify CSI and ASCP (chart flags may vary by version). Compiler config secret_arn/region mounts /mnt/secrets-store/app-secret read-only, no native Secret sync. Verify file access without printing values; app must reload rotated files.
7. Build/push image to ECR and retrieve manifest digest (or configure protected GitHub image-publish workflow with restricted OIDC role and AWS vars). ECR tag immutable. Review scan/SBOM/signature before approval; action does not enforce scanning or auto deploy.
8. Update spec URL and digest, compile and commit outputs, push protected Git branch. For private repo configure Argo credentials independently. Review Helm lint/template:
    helm lint charts/aisx-workload -f gitops/generated/NAMESPACE/values.yaml
    helm template workload charts/aisx-workload -f gitops/generated/NAMESPACE/values.yaml
    scripts/onboard.sh gitops/generated/NAMESPACE --dry-run
    scripts/onboard.sh gitops/generated/NAMESPACE --apply
Namespace controls are separately installed by platform admin. The Application uses relative generated values within repo and syncs with self-heal, prune disabled, service selector and HPA replica differences ignored. AppProject restricts destination and kinds. AppProject and tenant policy changes require separate admin apply; ordinary image change only needs protected Git update of spec + values.
9. Use kubectl -n NAMESPACE get rollout,svc,hpa,analysisrun and Argo CD app status; port-forward service via authorized operator. Verify correct context and app. No direct public exposure.

## Progressive delivery and rollback
Basic canary: app service selects all matching pods; 25%, 50%, then 100% replica-based approximation; candidate preview Service checked at 25/50% with three HTTP samples and failure limit zero. No service mesh or precise traffic weights. Blue-green: active and preview Service, pre- and post-promotion analysis, automatic promotion on success; post-promotion failure designed to switch active service back. Controller aborts on failed health signal or progress deadline. Initial install isn't a candidate transition; validate baseline independently before testing upgrade. Automatic rollback is controller traffic/replica recovery, not automatic Git revert. After abort review analysis, revert spec and values in Git using approved PR, verify reconciliation. Do not use rollout undo alone under Argo self-heal. Real metric gates should check error rate, p95 latency, model quality and minimum samples; synthetic signal alone is insufficient.
For a nonproduction test, save initial bluegreen active hash, publish a second spec with new release and demo_fail_analysis=true; inspect abort, confirm active hash remains previous (pre-gate failure). For post-promotion failure use controlled test workload that starts failing after promotion and validate scripts/assert_rollback.py --context ... --namespace ... --app ... --stable-hash ... . No real rollback was tested here. No forced auto Git writes.

## Security and operational limits
Keep .env, backend config, tfstate, plans and credentials out of Git; backend.hcl ignored. Use restricted IAM/OIDC, audited branch/environment approvals, locked providers/checksums and image attestations. Review supply-chain component versions; no universal latest version. GitOps project only workload kinds, no cluster resources; admin has broad cluster access, restrict and audit. CNI network policy has platform limitations; verify enforcement and strict isolation before sensitive use. Secret paths exact ARN; role only approved resource; optional KMS key policy must permit use. No secrets stored in Git. HPA CPU metric requires Metrics Server; GPU autoscaling uses CPU only, replace with tested custom metrics for appropriate models. Capacity budgets conservative peak 2*max+2; verify physical capacity, PDB, startup times and quota. No live EKS, Terraform validation, Helm render, kube admission, GPU scheduling, AWS identity or Argo rollback validated locally. No cloud resources created. Verify docs/VERIFICATION.md and manuals before production. 
