# Postmortem (draft): SyntheticCheckoutJourneyFailing: k6 checkout journey check pass rate is 0%

> Generated from incident #17 by `remediator postmortem`. Everything below the
> "Root cause" heading is for humans to write; facts above it come from the incident record.

| | |
|---|---|
| **Status** | resolved |
| **Opened** | 2026-12-15 22:58:09 UTC |
| **Resolved** | 2026-12-15 23:33:11 UTC |
| **Duration** | 35.0 min |
| **Impact minutes** (1m checkout SLI below target) | 6.8 |
| **Availability error budget used** | 2.17% of the 28-day budget (1935 failed checkouts of 17665) |
| **Latency error budget used** | 0.14% of the 28-day budget (1222 checkouts slower than 400 ms) |
| **First alert** | SyntheticCheckoutJourneyFailing at 22:58:09 |
| **Automated actions** | 1 executed, 3 runbook(s) declined by preconditions |

## Summary

SyntheticCheckoutJourneyFailing opened this incident. The remediator ran `restart-crashlooping-deployment` on `orders` 06:00 after the first alert and the SLI recovered (verified).

## Timeline (UTC)

| Time | T+ | Event |
|---|---|---|
| 22:58:09 | 00:00 | incident opened by SyntheticCheckoutJourneyFailing |
| 22:58:09 | 00:00 | SyntheticCheckoutJourneyFailing firing: k6 checkout journey check pass rate is 0% |
| 22:58:39 | 00:30 | CheckoutLatencyHigh firing: checkout p95 is 3.578s (target < 400ms) |
| 22:58:39 | 00:30 | CheckoutErrorRateHigh firing: 74.91% of checkouts are failing (1m) |
| 22:58:49 | 00:40 | cordon-bad-node: declined - all 4 probed pods answer in < 250ms |
| 22:58:49 | 00:40 | rollback-last-deploy: declined - no rollout in the last 15m was followed by an error spike |
| 22:58:59 | 00:50 | SyntheticProbeFailing firing: Blackbox probe http://orders.shop.svc:8080/readyz is failing |
| 22:58:59 | 00:50 | PodCrashLooping firing: orders-646768dd76-vpwwh (orders) is in CrashLoopBackOff |
| 22:58:59 | 00:50 | PodCrashLooping firing: orders-646768dd76-f89p4 (orders) is in CrashLoopBackOff |
| 22:59:09 | 00:59 | CheckoutAvailabilityBudgetBurn firing: Checkout availability is burning error budget too fast |
| 22:59:11 | 01:02 | restart-crashlooping-deployment: declined - dependency postgres.shop.svc:5432 still unreachable; restart would only add churn |
| 22:59:11 | 01:02 | restart-crashlooping-deployment: declined - no orders pod is crashlooping with >= 2 restarts |
| 22:59:19 | 01:10 | PodCrashLooping resolved |
| 22:59:49 | 01:40 | PodCrashLooping firing: orders-646768dd76-vpwwh (orders) is in CrashLoopBackOff |
| 23:00:01 | 01:52 | restart-crashlooping-deployment: declined - dependency postgres.shop.svc:5432 still unreachable; restart would only add churn |
| 23:04:09 | 06:00 | SyntheticProbeFailing resolved |
| 23:04:09 | 06:00 | SyntheticCheckoutJourneyFailing resolved |
| 23:04:09 | 06:00 | PodCrashLooping resolved |
| 23:04:09 | 06:00 | restart-crashlooping-deployment: precondition passed - 1/2 orders pods crashlooping, dependencies healthy |
| 23:04:09 | 06:00 | restart-crashlooping-deployment: rollout restart of deployment/orders |
| 23:04:19 | 06:10 | PodCrashLooping resolved |
| 23:04:19 | 06:10 | rollback-last-deploy: declined - no rollout in the last 15m was followed by an error spike (orders: latest rollout was a restart, not a deploy) |
| 23:04:59 | 06:50 | CheckoutLatencyHigh resolved |
| 23:04:59 | 06:50 | CheckoutErrorRateHigh resolved |
| 23:05:09 | 07:00 | restart-crashlooping-deployment: verified, `checkout:slo_healthy:rate1m` healthy 60s after the action |
| 23:19:19 | 21:10 | rollback-last-deploy: declined - no rollout in the last 15m was followed by an error spike |
| 23:32:49 | 34:39 | CheckoutAvailabilityBudgetBurn resolved |
| 23:33:11 | 35:02 | incident resolved: 6.8 impact minutes, availability budget used 2.17%, latency budget used 0.14% |

## Remediation actions

| # | Runbook | Target | Status | Approved by | Requested | Executed | Verified | Result |
|---|---|---|---|---|---|---|---|---|
| 13 | restart-crashlooping-deployment | `orders` | verified | auto (low risk) | 23:04:09 | 23:04:09 | 23:05:09 | rollout restart of deployment/orders |


## Root cause

_TODO (humans): what failed, and why the system let it fail._

## What went well / what went badly

- _TODO_

## Action items

| Action | Owner | Ticket |
|---|---|---|
| _TODO_ | | |