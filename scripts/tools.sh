#!/usr/bin/env bash
# Install pinned CLI versions into ./.bin when they are not already on PATH.
set -euo pipefail
cd "$(dirname "$0")/.."
BIN="$PWD/.bin"; mkdir -p "$BIN"
OS=$(uname -s | tr '[:upper:]' '[:lower:]')
ARCH=$(uname -m); [[ $ARCH == x86_64 ]] && ARCH=amd64; [[ $ARCH == aarch64 ]] && ARCH=arm64

K3D_VERSION=v5.8.3
KUBECTL_VERSION=v1.31.4
HELM_VERSION=v3.16.4
PROM_VERSION=2.55.1
SLOTH_VERSION=v0.11.0
KUBECONFORM_VERSION=v0.6.7

have() { command -v "$1" >/dev/null 2>&1; }
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT

have k3d || { curl -sSfL -o "$BIN/k3d" "https://github.com/k3d-io/k3d/releases/download/${K3D_VERSION}/k3d-${OS}-${ARCH}"; chmod +x "$BIN/k3d"; }
have kubectl || { curl -sSfL -o "$BIN/kubectl" "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/${OS}/${ARCH}/kubectl"; chmod +x "$BIN/kubectl"; }
have helm || { curl -sSfL "https://get.helm.sh/helm-${HELM_VERSION}-${OS}-${ARCH}.tar.gz" | tar xz -C "$tmp"; mv "$tmp/${OS}-${ARCH}/helm" "$BIN/"; }
have promtool || {
  curl -sSfL "https://github.com/prometheus/prometheus/releases/download/v${PROM_VERSION}/prometheus-${PROM_VERSION}.${OS}-${ARCH}.tar.gz" | tar xz -C "$tmp"
  mv "$tmp/prometheus-${PROM_VERSION}.${OS}-${ARCH}/promtool" "$BIN/"
}
have sloth || { curl -sSfL -o "$BIN/sloth" "https://github.com/slok/sloth/releases/download/${SLOTH_VERSION}/sloth-${OS}-${ARCH}"; chmod +x "$BIN/sloth"; }
have kubeconform || { curl -sSfL "https://github.com/yannh/kubeconform/releases/download/${KUBECONFORM_VERSION}/kubeconform-${OS}-${ARCH}.tar.gz" | tar xz -C "$BIN" kubeconform; }

echo "tools ready: $(for t in k3d kubectl helm promtool sloth kubeconform; do printf '%s ' "$t"; done)"
