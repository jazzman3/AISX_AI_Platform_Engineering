#!/usr/bin/env bash
# Explicit operator-only bootstrap; ongoing workload changes flow through Git.
set -euo pipefail
: "${KUBE_CONTEXT:?set explicit kube context}"
[[ "$(kubectl config current-context)" == "$KUBE_CONTEXT" ]] || { echo "context mismatch" >&2; exit 1; }
dir="${1:?generated namespace directory required}"
mode="${2:---dry-run}"
[[ -f "$dir/tenant.yaml" && -f "$dir/gitops.yaml" ]] || exit 1
case "$mode" in
  --dry-run) kubectl apply --dry-run=client -f "$dir/tenant.yaml" -f "$dir/gitops.yaml";;
  --apply) kubectl apply -f "$dir/tenant.yaml"; kubectl apply -f "$dir/gitops.yaml";;
  *) echo "use --dry-run or --apply" >&2; exit 1;;
esac
