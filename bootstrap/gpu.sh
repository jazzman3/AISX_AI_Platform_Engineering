#!/usr/bin/env bash
set -euo pipefail
: "${NVIDIA_PLUGIN_VERSION:?approved chart version required}"
: "${KUBE_CONTEXT:?explicit context required}"
[[ "$(kubectl config current-context)" == "$KUBE_CONTEXT" ]] || exit 1
helm repo add nvdp https://nvidia.github.io/k8s-device-plugin --force-update
helm repo update
helm upgrade --install nvidia-device-plugin nvdp/nvidia-device-plugin \
  -n gpu-system --create-namespace --version "$NVIDIA_PLUGIN_VERSION" \
  --set-string 'nodeSelector.aisx\.io/pool=gpu' \
  --set 'tolerations[0].key=nvidia.com/gpu' \
  --set 'tolerations[0].operator=Exists' \
  --set 'tolerations[0].effect=NoSchedule' --wait --timeout 10m
kubectl get nodes -l aisx.io/pool=gpu -o custom-columns=NAME:.metadata.name,GPU:.status.allocatable.nvidia\\.com/gpu
