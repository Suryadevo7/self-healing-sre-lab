#!/usr/bin/env bash
# Deploy the shop, SRE services, SLO rules, dashboards and synthetic checks (idempotent).
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck disable=SC1091
[[ -f .env ]] && set -a && source .env && set +a

rand() { head -c 18 /dev/urandom | base64 | tr -d '/+='; }
ensure_secret() { # ns name key value
  kubectl -n "$1" get secret "$2" >/dev/null 2>&1 && return 0
  kubectl -n "$1" create secret generic "$2" --from-literal="$3=$4" >/dev/null
}
for ns in shop sre monitoring; do
  kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
done
ensure_secret shop shop-db password "${SHOP_DB_PASSWORD:-$(rand)}"
ensure_secret sre incidents-db password "${INCIDENTS_DB_PASSWORD:-$(rand)}"
ensure_secret sre remediator-api token "${APPROVAL_API_TOKEN:-$(rand)}"
# Optional approval integrations: only created when configured in .env.
kubectl -n sre create secret generic remediator-integrations \
  --from-literal=SLACK_BOT_TOKEN="${SLACK_BOT_TOKEN:-}" \
  --from-literal=SLACK_SIGNING_SECRET="${SLACK_SIGNING_SECRET:-}" \
  --from-literal=TELEGRAM_BOT_TOKEN="${TELEGRAM_BOT_TOKEN:-}" \
  --from-literal=TELEGRAM_WEBHOOK_SECRET="${TELEGRAM_WEBHOOK_SECRET:-}" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null

echo ">> applying manifests"
kubectl apply -k deploy >/dev/null
echo ">> waiting for rollouts"
for ns in shop sre monitoring; do
  for d in $(kubectl -n "$ns" get deploy -o name -l '!app.kubernetes.io/managed-by'); do
    kubectl -n "$ns" rollout status "$d" --timeout=300s >/dev/null
  done
done
kubectl -n shop rollout status deploy --timeout=300s >/dev/null
cat <<'MSG'
>> lab is up:
   shop          http://shop.localhost:8080
   grafana       http://grafana.localhost:8080   (dashboard: "Checkout SLO / error budget")
   prometheus    http://prometheus.localhost:8080
   alertmanager  http://alertmanager.localhost:8080
   jaeger        http://jaeger.localhost:8080
   chaos mesh    http://chaos.localhost:8080
   remediator    http://remediator.localhost:8080/api/incidents
MSG
