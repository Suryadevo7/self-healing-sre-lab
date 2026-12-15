# Postmortem (draft): CheckoutAvailabilityBudgetBurn: Checkout availability is burning error budget too fast

> Generated from incident #9 by `remediator postmortem`. Everything below the
> "Root cause" heading is for humans to write; facts above it come from the incident record.

| | |
|---|---|
| **Status** | resolved |
| **Opened** | 2026-12-15 19:55:59 UTC |
| **Resolved** | 2026-12-15 20:26:09 UTC |
| **Duration** | 30.2 min |
| **Impact minutes** (1m checkout SLI below target) | 2.8 |
| **Availability error budget used** | 0.60% of the 28-day budget (543 failed checkouts of 15768) |
| **Latency error budget used** | 0.04% of the 28-day budget (339 checkouts slower than 400 ms) |
| **First alert** | CheckoutAvailabilityBudgetBurn at 19:55:59 |
| **Automated actions** | 1 executed, 2 runbook(s) declined by preconditions |

## Summary

CheckoutAvailabilityBudgetBurn opened this incident. The remediator ran `restart-crashlooping-deployment` on `orders` 01:00 after the first alert and the SLI recovered (verified).

## Timeline (UTC)

| Time | T+ | Event |
|---|---|---|
| 19:55:59 | 00:00 | incident opened by CheckoutAvailabilityBudgetBurn |
| 19:55:59 | 00:00 | CheckoutAvailabilityBudgetBurn firing: Checkout availability is burning error budget too fast |
| 19:56:09 | 00:10 | CheckoutLatencyHigh firing: checkout p95 is 3.275s (target < 400ms) |
| 19:56:09 | 00:10 | CheckoutErrorRateHigh firing: 81.16% of checkouts are failing (1m) |
| 19:56:09 | 00:10 | SyntheticCheckoutJourneyFailing firing: k6 checkout journey check pass rate is 0% |
| 19:56:09 | 00:10 | rollback-last-deploy: declined - no rollout in the last 15m was followed by an error spike |
| 19:56:19 | 00:20 | cordon-bad-node: declined - all 4 probed pods answer in < 250ms |
| 19:56:29 | 00:30 | SyntheticProbeFailing firing: Blackbox probe http://orders.shop.svc:8080/readyz is failing |
| 19:56:49 | 00:50 | PodCrashLooping firing: orders-5468f6f75-878k6 (orders) is in CrashLoopBackOff |
| 19:56:59 | 01:00 | restart-crashlooping-deployment: precondition passed - 2/2 orders pods crashlooping, dependencies healthy |
| 19:56:59 | 01:00 | restart-crashlooping-deployment: rollout restart of deployment/orders |
| 19:57:09 | 01:10 | SyntheticProbeFailing resolved |
| 19:57:19 | 01:20 | PodCrashLooping resolved |
| 19:57:59 | 02:00 | CheckoutErrorRateHigh resolved |
| 19:57:59 | 02:00 | CheckoutLatencyHigh resolved |
| 19:58:09 | 02:10 | SyntheticCheckoutJourneyFailing resolved |
| 19:58:19 | 02:20 | restart-crashlooping-deployment: verified, `checkout:slo_healthy:rate1m` healthy 80s after the action |
| 19:58:39 | 02:40 | rollback-last-deploy: declined - no rollout in the last 15m was followed by an error spike (orders: latest rollout was a restart, not a deploy) |
| 20:13:39 | 17:40 | rollback-last-deploy: declined - no rollout in the last 15m was followed by an error spike |
| 20:26:09 | 30:09 | incident resolved: 2.8 impact minutes, availability budget used 0.60%, latency budget used 0.04% |

## Remediation actions

| # | Runbook | Target | Status | Approved by | Requested | Executed | Verified | Result |
|---|---|---|---|---|---|---|---|---|
| 6 | restart-crashlooping-deployment | `orders` | verified | auto (low risk) | 19:56:59 | 19:56:59 | 19:58:19 | rollout restart of deployment/orders |


## Root cause

_TODO (humans): what failed, and why the system let it fail._

## What went well / what went badly

- _TODO_

## Action items

| Action | Owner | Ticket |
|---|---|---|
| _TODO_ | | |