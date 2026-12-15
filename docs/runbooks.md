# Runbooks

Every alert that has an automated runbook links here. The YAML spec under
[`remediator/runbooks/`](../remediator/runbooks) is the source of truth for what
the remediator does automatically. This page covers what a human does when
automation is in dry-run, has hit a guard rail, or failed to verify.

General rule: check `http://remediator.localhost:8080/api/incidents` and `/api/approvals`
first. Approve or reject a pending action with `POST /api/approvals/{id}/approve|reject` (bearer token in secret `sre/remediator-api`) or in Slack/Telegram.

## checkout-slo-burn

`CheckoutAvailabilityBudgetBurn` / `CheckoutLatencyBudgetBurn` (Sloth multi-window, multi-burn-rate).

- **Page** (`severity=page`): 13.44x burn over 5m and 1h, or 5.6x over 30m and 6h. Act now; at 13.44x
  the 28-day budget is gone in about 2 days.
- **Ticket** (`severity=ticket`): slow burn (2.8x or 0.933x). This alert is *not* routed to the remediator;
  open an issue.

Steps: open the *Checkout SLO / error budget* dashboard, then find the cause alert that is firing at the same
time (sections below). A burn alert on its own with no cause alert usually means a dependency nobody
models. Check `orders`/`payment` logs in Grafana/Jaeger by trace id.

## checkouterrorratehigh

`checkout:error_ratio:rate1m > 5%` for 1m. Automated: **rollback-last-deploy** (risk high, needs
approval). It runs only if a Deployment in `shop` rolled out within the last 15 minutes.

Manual: `kubectl -n shop rollout history deploy/<name>` then `kubectl -n shop rollout undo deploy/<name>`.

## checkoutlatencyhigh

p95 of the checkout journey is over 400ms. Automated: **cordon-bad-node**, but only when the slow pods
sit on one node and the same Deployment is fast on other nodes. Otherwise, look for saturation (next
section) or a slow dependency in Jaeger.

## podcrashlooping

Automated: **restart-crashlooping-deployment** (rollout restart, at most 3 per hour, 180s cooldown). If it loops again
after a restart, the cause is outside the pod: check the dependency it waits on (orders → postgres).
Do not keep restarting it.

## cpusaturation

Container CPU usage is over 85% of its limit. Automated: **scale-out-on-saturation** (+2 replicas, max 6, at most 2 per hour).
Afterwards, file a ticket to right-size requests/limits or add an HPA.

## redisprimarydown

Automated: **failover-redis-to-replica** (risk high, needs approval). Runs `REPLICAOF NO ONE` on `redis-b`
and switches Service `redis` to `redis-instance: b`. Afterwards, rebuild `redis-a` as a replica of `b`.
Until then the cart has no redundancy.

## syntheticprobefailing

The Blackbox HTTP probe of an endpoint is failing. Is the ingress (Traefik) up? `kubectl -n shop get pods`.

## syntheticcheckoutjourneyfailing

The k6 CronJob checkout journey failed. Compare it with the loadgen SLI: if only k6 fails, the problem is
probably the k6 job or its Prometheus remote-write.
