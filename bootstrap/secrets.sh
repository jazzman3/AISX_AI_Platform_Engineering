#!/usr/bin/env bash
set -euo pipefail
: "${CSI_VERSION:?approved chart version required}"
: "${ASCP_VERSION:?approved chart version required}"
: "${KUBE_CONTEXT:?explicit context required}"
[[ "$(kubectl config current-context)" == "$KUBE_CONTEXT" ]] || exit 1
helm repo add secrets-store-csi-driver https://kubernetes-sigs.github.io/secrets-store-csi-driver/charts --force-update
helm repo add aws-secrets-manager https://aws.github.io/secrets-store-csi-driver-provider-aws --force-update
helm repo update
helm upgrade --install secrets-store-csi-driver secrets-store-csi-driver/secrets-store-csi-driver \
  -n kube-system --version "$CSI_VERSION" --set syncSecret.enabled=false \
  --set enableSecretRotation=true --wait --timeout 10m
helm upgrade --install secrets-provider-aws aws-secrets-manager/secrets-store-csi-driver-provider-aws \
  -n kube-system --version "$ASCP_VERSION" --set secrets-store-csi-driver.install=false \
  --wait --timeout 10m
kubectl get crd secretproviderclasses.secrets-store.csi.x-k8s.io
