#!/usr/bin/env bash
# Deploy or upgrade the whole application with Helm.
# Usage:  ./deploy.sh                          # install / upgrade with values.yaml
#         ./deploy.sh -f experiments/load-high.yaml   # extra helm args are passed through
set -euo pipefail

RELEASE="${RELEASE:-webapp}"
NAMESPACE="${NAMESPACE:-c3c9rd}"            # Neptun code
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CHART_DIR="${SCRIPT_DIR}/helm/webapp"

# 1. Helm installed?
if ! command -v helm >/dev/null 2>&1; then
  echo "ERROR: helm is not installed. Install it first, e.g.: brew install helm" >&2
  exit 1
fi
echo "Using $(helm version --short)"

if command -v kubectl >/dev/null 2>&1; then
  echo "Kubernetes context: $(kubectl config current-context 2>/dev/null || echo 'unknown')"
fi

# 2-4. Install if the release does not exist, upgrade otherwise
if helm status "${RELEASE}" --namespace "${NAMESPACE}" >/dev/null 2>&1; then
  echo ">>> Release '${RELEASE}' exists in namespace '${NAMESPACE}' -> upgrading"
  # --reset-values: start from values.yaml every time, so an earlier
  # --set / -f override (e.g. loadGenerator.replicas=0) does not stick
  helm upgrade "${RELEASE}" "${CHART_DIR}" \
    --namespace "${NAMESPACE}" --reset-values \
    --wait --timeout 5m "$@"
else
  echo ">>> Release '${RELEASE}' not found in namespace '${NAMESPACE}' -> installing"
  helm install "${RELEASE}" "${CHART_DIR}" \
    --namespace "${NAMESPACE}" --create-namespace \
    --wait --timeout 5m "$@"
fi

# 5. Show status
echo
helm status "${RELEASE}" --namespace "${NAMESPACE}"
echo
kubectl get all,hpa,configmap --namespace "${NAMESPACE}" 2>/dev/null || true
