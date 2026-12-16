#!/usr/bin/env bash
# Installs metrics-server (needed by `kubectl top` and the HPA).
# On Docker Desktop the kubelet uses a self-signed cert, so --kubelet-insecure-tls is added.
set -euo pipefail
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
if ! kubectl -n kube-system get deploy metrics-server -o jsonpath='{.spec.template.spec.containers[0].args}' | grep -q kubelet-insecure-tls; then
  kubectl -n kube-system patch deployment metrics-server --type=json \
    -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
fi
kubectl -n kube-system rollout status deployment/metrics-server --timeout=180s
echo "Waiting ~30s for the first metrics..."; sleep 30
kubectl top nodes
