#!/usr/bin/env bash
# Generate SLO rules (Sloth) and bundle rules, dashboards and runbooks into Kubernetes objects.
#   scripts/rules.sh          regenerate
#   scripts/rules.sh --check  fail if committed generated files are stale (used in CI)
set -euo pipefail
cd "$(dirname "$0")/.."
out_dir=slo/generated
crd=deploy/observability/generated/prometheus-rules.yaml
dash_dir=deploy/observability/dashboards
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT

for spec in slo/sloth/*.yaml; do
  sloth generate -i "$spec" -o "$tmp/$(basename "$spec" .yaml).rules.yaml" --default-slo-period=28d 2>/dev/null
done
python3 scripts/bundle_rules.py "$tmp" slo/rules "$tmp/prometheus-rules.yaml"

if [[ ${1:-} == --check ]]; then
  stale=0
  for f in "$tmp"/*.rules.yaml; do
    diff -q "$f" "$out_dir/$(basename "$f")" >/dev/null || { echo "stale: $out_dir/$(basename "$f")"; stale=1; }
  done
  diff -q "$tmp/prometheus-rules.yaml" "$crd" >/dev/null || { echo "stale: $crd"; stale=1; }
  if [[ -d $dash_dir ]]; then
    python3 scripts/bundle_dashboards.py "$dash_dir" "$tmp/dashboards.yaml"
    diff -q "$tmp/dashboards.yaml" deploy/observability/generated/dashboards.yaml >/dev/null \
      || { echo "stale: dashboards"; stale=1; }
  fi
  python3 scripts/bundle_runbooks.py remediator/runbooks "$tmp/runbooks.yaml"
  diff -q "$tmp/runbooks.yaml" deploy/sre/generated/runbooks-configmap.yaml >/dev/null \
    || { echo "stale: runbooks configmap"; stale=1; }
  [[ $stale == 0 ]] && echo "generated rules, dashboards and runbooks are up to date"
  exit "$stale"
fi
cp "$tmp"/*.rules.yaml "$out_dir/"
cp "$tmp/prometheus-rules.yaml" "$crd"
[[ -d $dash_dir ]] && python3 scripts/bundle_dashboards.py "$dash_dir" deploy/observability/generated/dashboards.yaml
mkdir -p deploy/sre/generated
python3 scripts/bundle_runbooks.py remediator/runbooks deploy/sre/generated/runbooks-configmap.yaml
echo "rules regenerated: $(ls "$out_dir") + $crd"
