#!/usr/bin/env bash
# Create the k3d cluster and install the platform: kube-prometheus-stack, Chaos Mesh, Blackbox Exporter.
#
# Optional environment for restricted hosts (all off by default):
#   EXTRA_CA_BUNDLE=/path/ca.crt   trust a TLS-intercepting corporate proxy inside the nodes
#   DOCKERHUB_MIRROR=https://...   pull docker.io images through a mirror (avoids Hub rate limits)
#   K3D_RESTRICT_OOM=1             for nested/microVM hosts that forbid lowering oom_score_adj
#   KPS_EXTRA_ARGS="--set ..."     extra helm args for kube-prometheus-stack (e.g. image overrides)
#   PRELOAD_IMAGES=1               pull images on the host and import them into the nodes
set -euo pipefail
cd "$(dirname "$0")/.."
CLUSTER=${1:-sre-lab}
# shellcheck disable=SC1091
source platform/versions.env

if ! k3d cluster list "$CLUSTER" >/dev/null 2>&1; then
  args=(--config cluster/k3d.yaml)
  [[ -n ${EXTRA_CA_BUNDLE:-} ]] && args+=(--volume "$(realpath "$EXTRA_CA_BUNDLE"):/etc/ssl/certs/ca-certificates.crt@all")
  [[ ${K3D_RESTRICT_OOM:-0} == 1 ]] && args+=(--volume "$PWD/cluster/containerd-restrict-oom.toml.tmpl:/var/lib/rancher/k3s/agent/etc/containerd/config.toml.tmpl@all")
  if [[ -n ${DOCKERHUB_MIRROR:-} ]]; then
    mkdir -p build
    printf 'mirrors:\n  docker.io:\n    endpoint: ["%s"]\n' "$DOCKERHUB_MIRROR" > build/registries.yaml
    args+=(--registry-config build/registries.yaml)
  fi
  echo ">> creating k3d cluster $CLUSTER"
  k3d cluster create "${args[@]}"
fi
kubectl config use-context "k3d-$CLUSTER" >/dev/null

for ns in monitoring chaos-mesh shop sre; do
  kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
done

# Grafana admin credentials never live in git: take them from .env or generate.
if ! kubectl -n monitoring get secret grafana-admin >/dev/null 2>&1; then
  pw=${GRAFANA_ADMIN_PASSWORD:-$(head -c 18 /dev/urandom | base64 | tr -d '/+=')}
  kubectl -n monitoring create secret generic grafana-admin \
    --from-literal=admin-user=admin --from-literal=admin-password="$pw" >/dev/null
  echo ">> grafana admin password stored in secret monitoring/grafana-admin"
fi

helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo add chaos-mesh https://charts.chaos-mesh.org >/dev/null 2>&1 || true
helm repo update >/dev/null

if [[ ${PRELOAD_IMAGES:-0} == 1 ]]; then
  echo ">> preloading images into the nodes"
  scripts/preload-images.sh "$CLUSTER"
fi

echo ">> installing kube-prometheus-stack $KPS_CHART_VERSION"
# shellcheck disable=SC2086
helm upgrade --install kps prometheus-community/kube-prometheus-stack --version "$KPS_CHART_VERSION" \
  -n monitoring -f platform/kube-prometheus-stack.values.yaml --wait --timeout 10m ${KPS_EXTRA_ARGS:-} >/dev/null

echo ">> installing blackbox exporter $BLACKBOX_CHART_VERSION"
helm upgrade --install blackbox prometheus-community/prometheus-blackbox-exporter --version "$BLACKBOX_CHART_VERSION" \
  -n monitoring -f platform/blackbox-exporter.values.yaml --wait --timeout 5m >/dev/null

echo ">> installing chaos-mesh $CHAOS_MESH_CHART_VERSION"
helm upgrade --install chaos-mesh chaos-mesh/chaos-mesh --version "$CHAOS_MESH_CHART_VERSION" \
  -n chaos-mesh -f platform/chaos-mesh.values.yaml --wait --timeout 10m >/dev/null

echo ">> platform ready. Next: make lab"
