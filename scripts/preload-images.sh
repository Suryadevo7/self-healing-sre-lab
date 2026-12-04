#!/usr/bin/env bash
# Pull every third-party image the lab needs on the host and import it into all k3d nodes.
# Optional (PRELOAD_IMAGES=1 for `make setup`): avoids registry rate limits and flaky egress
# from inside the nodes, and makes CI faster.
set -euo pipefail
cd "$(dirname "$0")/.."
CLUSTER=${1:-sre-lab}
# shellcheck disable=SC1091
source platform/versions.env

render() {
  helm template kps prometheus-community/kube-prometheus-stack --version "$KPS_CHART_VERSION" \
    -n monitoring -f platform/kube-prometheus-stack.values.yaml --kube-version 1.31.4
  helm template blackbox prometheus-community/prometheus-blackbox-exporter --version "$BLACKBOX_CHART_VERSION" \
    -f platform/blackbox-exporter.values.yaml --kube-version 1.31.4
  helm template chaos-mesh chaos-mesh/chaos-mesh --version "$CHAOS_MESH_CHART_VERSION" -f platform/chaos-mesh.values.yaml --kube-version 1.31.4
  kubectl kustomize deploy
}
mapfile -t images < <(
  {
    render | grep -E '^\s*-?\s*image:' | sed -E 's/.*image:\s*"?([^" ]+)"?.*/\1/'
    # Started by operators at runtime, so absent from the rendered charts:
    cat platform/runtime-images.txt
  } | grep -vE '^(sre-lab|local)/' | grep -v '^#' | sort -u
)

# docker save --platform keeps single-arch content; `k3d image import` silently drops
# multi-arch images pulled into Docker's containerd store.
nodes=$(k3d node list -o json | jq -r ".[] | select(.runtimeLabels[\"k3d.cluster\"]==\"$CLUSTER\" and .role!=\"loadbalancer\") | .name")
plat="linux/$(docker version -f '{{.Server.Arch}}')"
for img in "${images[@]}"; do
  docker image inspect "$img" >/dev/null 2>&1 || docker pull -q --platform "$plat" "$img" >/dev/null || { echo "!! pull failed: $img"; continue; }
  for n in $nodes; do
    docker exec "$n" crictl inspecti "$img" >/dev/null 2>&1 && continue
    docker save --platform "$plat" "$img" | docker exec -i "$n" ctr -n k8s.io images import - >/dev/null
  done
  echo "   loaded $img"
done
