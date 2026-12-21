#!/usr/bin/env bash
set -euo pipefail
: "${ARGO_CD_VERSION:?approved chart version required}"
: "${ROLLOUTS_VERSION:?approved chart version required}"
: "${METRICS_VERSION:?approved chart version required}"
: "${KUBE_CONTEXT:?explicit kube context required}"
[[ "$(kubectl config current-context)" == "$KUBE_CONTEXT" ]] || { echo "context mismatch" >&2; exit 1; }
helm repo add argo https://argoproj.github.io/argo-helm --force-update
helm repo add metrics-server https://kubernetes-sigs.github.io/metrics-server/ --force-update
helm repo update
helm upgrade --install argocd argo/argo-cd -n argocd --create-namespace --version "$ARGO_CD_VERSION" --wait --timeout 10m
helm upgrade --install argo-rollouts argo/argo-rollouts -n argo-rollouts --create-namespace --version "$ROLLOUTS_VERSION" --wait --timeout 10m
helm upgrade --install metrics-server metrics-server/metrics-server -n kube-system --version "$METRICS_VERSION" --wait --timeout 5m
kubectl get crd applications.argoproj.io rollouts.argoproj.io analysistemplates.argoproj.io
kubectl get apiservice v1beta1.metrics.k8s.io
