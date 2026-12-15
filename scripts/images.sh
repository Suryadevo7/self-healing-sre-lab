#!/usr/bin/env bash
# Build the lab's own images and import them into every k3d node (no registry needed).
set -euo pipefail
cd "$(dirname "$0")/.."
CLUSTER=${1:-sre-lab}
images=()
build_args=()
[[ -n ${EXTRA_CA_BUNDLE:-} ]] && build_args+=(--secret "id=pip_ca,src=$EXTRA_CA_BUNDLE")
docker build -q "${build_args[@]}" -t sre-lab/shop:1.0.0 apps/shop >/dev/null && images+=(sre-lab/shop:1.0.0)
if [[ -f remediator/Dockerfile ]]; then
  docker build -q "${build_args[@]}" -t sre-lab/remediator:1.0.0 -f remediator/Dockerfile . >/dev/null && images+=(sre-lab/remediator:1.0.0)
fi
echo ">> importing ${images[*]} into k3d-$CLUSTER"
k3d image import -c "$CLUSTER" "${images[@]}" >/dev/null
# Same tag, new content: roll whatever already runs these images.
if kubectl get ns sre >/dev/null 2>&1; then
  kubectl -n sre rollout restart deploy/remediator >/dev/null 2>&1 || true
  kubectl -n shop rollout restart deploy >/dev/null 2>&1 || true
fi
