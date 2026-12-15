# Postmortem (draft): CheckoutErrorRateHigh: 71.85% of checkouts are failing (1m)

> Generated from incident #15 by `remediator postmortem`. Everything below the
> "Root cause" heading is for humans to write; facts above it come from the incident record.

| | |
|---|---|
| **Status** | resolved |
| **Opened** | 2026-12-15 22:14:59 UTC |
| **Resolved** | 2026-12-15 22:47:11 UTC |
| **Duration** | 32.2 min |
| **Impact minutes** (1m checkout SLI below target) | 5.0 |
| **Availability error budget used** | 1.48% of the 28-day budget (1325 failed checkouts of 16471) |
| **Latency error budget used** | 0.09% of the 28-day budget (840 checkouts slower than 400 ms) |
| **First alert** | CheckoutErrorRateHigh at 22:14:59 |
| **Automated actions** | 1 executed, 3 runbook(s) declined by preconditions |

## Summary

CheckoutErrorRateHigh opened this incident. The remediator ran `restart-crashlooping-deployment` on `orders` 03:20 after the first alert and the SLI recovered (verified).

## Timeline (UTC)

| Time | T+ | Event |
|---|---|---|
| 22:14:59 | 00:00 | incident opened by CheckoutErrorRateHigh |
| 22:14:59 | 00:00 | CheckoutErrorRateHigh firing: 71.85% of checkouts are failing (1m) |
| 22:14:59 | 00:00 | CheckoutLatencyHigh firing: checkout p95 is 3.905s (target < 400ms) |
| 22:15:09 | 00:10 | SyntheticCheckoutJourneyFailing firing: k6 checkout journey check pass rate is 0% |
| 22:15:09 | 00:10 | SyntheticProbeFailing firing: Blackbox probe http://orders.shop.svc:8080/readyz is failing |
| 22:15:09 | 00:10 | cordon-bad-node: declined - all 4 probed pods answer in < 250ms |
| 22:15:09 | 00:10 | rollback-last-deploy: declined - no rollout in the last 15m was followed by an error spike |
| 22:15:39 | 00:39 | CheckoutAvailabilityBudgetBurn firing: Checkout availability is burning error budget too fast |
| 22:15:39 | 00:40 | PodCrashLooping firing: orders-f8bc56d5d-4g4td (orders) is in CrashLoopBackOff |
| 22:15:39 | 00:40 | PodCrashLooping firing: orders-f8bc56d5d-4v8g7 (orders) is in CrashLoopBackOff |
| 22:15:51 | 00:52 | restart-crashlooping-deployment: declined - dependency postgres.shop.svc:5432 still unreachable; restart would only add churn |
| 22:16:09 | 01:10 | PodCrashLooping resolved |
| 22:16:19 | 01:20 | PodCrashLooping resolved |
| 22:16:29 | 01:30 | PodCrashLooping firing: orders-f8bc56d5d-4v8g7 (orders) is in CrashLoopBackOff |
| 22:16:39 | 01:40 | PodCrashLooping firing: orders-f8bc56d5d-4g4td (orders) is in CrashLoopBackOff |
| 22:17:39 | 02:40 | PodCrashLooping resolved |
| 22:17:49 | 02:50 | PodCrashLooping resolved |
| 22:18:09 | 03:10 | PodCrashLooping firing: orders-f8bc56d5d-4v8g7 (orders) is in CrashLoopBackOff |
| 22:18:19 | 03:20 | restart-crashlooping-deployment: precondition passed - 2/2 orders pods crashlooping, dependencies healthy |
| 22:18:19 | 03:20 | restart-crashlooping-deployment: rollout restart of deployment/orders |
| 22:18:29 | 03:30 | PodCrashLooping resolved |
| 22:18:39 | 03:40 | SyntheticProbeFailing resolved |
| 22:19:09 | 04:10 | SyntheticCheckoutJourneyFailing resolved |
| 22:19:19 | 04:20 | CheckoutErrorRateHigh resolved |
| 22:19:19 | 04:20 | CheckoutLatencyHigh resolved |
| 22:19:39 | 04:40 | restart-crashlooping-deployment: verified, `checkout:slo_healthy:rate1m` healthy 80s after the action |
| 22:20:49 | 05:50 | rollback-last-deploy: declined - no rollout in the last 15m was followed by an error spike (orders: latest rollout was a restart, not a deploy) |
| 22:33:19 | 18:20 | rollback-last-deploy: declined - no rollout in the last 15m was followed by an error spike |
| 22:47:11 | 32:11 | incident resolved: 5.0 impact minutes, availability budget used 1.48%, latency budget used 0.09% |

## Remediation actions

| # | Runbook | Target | Status | Approved by | Requested | Executed | Verified | Result |
|---|---|---|---|---|---|---|---|---|
| 11 | restart-crashlooping-deployment | `orders` | verified | auto (low risk) | 22:18:19 | 22:18:19 | 22:19:39 | rollout restart of deployment/orders |


## Root cause

_TODO (humans): what failed, and why the system let it fail._

## What went well / what went badly

- _TODO_

## Action items

| Action | Owner | Ticket |
|---|---|---|
| _TODO_ | | |