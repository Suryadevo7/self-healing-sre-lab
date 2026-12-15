# Postmortem (draft): SyntheticCheckoutJourneyFailing: k6 checkout journey check pass rate is 0%

> Generated from incident #14 by `remediator postmortem`. Everything below the
> "Root cause" heading is for humans to write; facts above it come from the incident record.

| | |
|---|---|
| **Status** | resolved |
| **Opened** | 2026-12-15 21:42:09 UTC |
| **Resolved** | 2026-12-15 22:12:10 UTC |
| **Duration** | 30.0 min |
| **Impact minutes** (1m checkout SLI below target) | 2.5 |
| **Availability error budget used** | 0.60% of the 28-day budget (547 failed checkouts of 15690) |
| **Latency error budget used** | 0.04% of the 28-day budget (355 checkouts slower than 400 ms) |
| **First alert** | SyntheticCheckoutJourneyFailing at 21:42:09 |
| **Automated actions** | 0 executed, 3 runbook(s) declined by preconditions |

## Summary

SyntheticCheckoutJourneyFailing opened this incident. No runbook's preconditions held, so no automated action was taken; the system recovered on its own or when the fault was removed.

## Timeline (UTC)

| Time | T+ | Event |
|---|---|---|
| 21:42:09 | 00:00 | incident opened by SyntheticCheckoutJourneyFailing |
| 21:42:09 | 00:00 | SyntheticCheckoutJourneyFailing firing: k6 checkout journey check pass rate is 0% |
| 21:42:19 | 00:10 | CheckoutLatencyHigh firing: checkout p95 is 3.708s (target < 400ms) |
| 21:42:19 | 00:10 | CheckoutErrorRateHigh firing: 73.41% of checkouts are failing (1m) |
| 21:42:29 | 00:19 | CheckoutAvailabilityBudgetBurn firing: Checkout availability is burning error budget too fast |
| 21:42:29 | 00:20 | SyntheticProbeFailing firing: Blackbox probe http://orders.shop.svc:8080/readyz is failing |
| 21:42:29 | 00:20 | cordon-bad-node: declined - all 4 probed pods answer in < 250ms |
| 21:42:29 | 00:20 | rollback-last-deploy: declined - no rollout in the last 15m was followed by an error spike |
| 21:42:39 | 00:30 | PodCrashLooping firing: orders-f8bc56d5d-4v8g7 (orders) is in CrashLoopBackOff |
| 21:42:39 | 00:30 | PodCrashLooping firing: orders-f8bc56d5d-4g4td (orders) is in CrashLoopBackOff |
| 21:42:51 | 00:42 | restart-crashlooping-deployment: declined - dependency postgres.shop.svc:5432 still unreachable; restart would only add churn |
| 21:42:59 | 00:50 | PodCrashLooping resolved |
| 21:42:59 | 00:50 | PodCrashLooping resolved |
| 21:43:19 | 01:10 | SyntheticProbeFailing resolved |
| 21:44:09 | 02:00 | SyntheticCheckoutJourneyFailing resolved |
| 21:44:09 | 02:00 | CheckoutLatencyHigh resolved |
| 21:44:19 | 02:10 | CheckoutErrorRateHigh resolved |
| 22:12:09 | 29:59 | CheckoutAvailabilityBudgetBurn resolved |
| 22:12:10 | 30:01 | incident resolved: 2.5 impact minutes, availability budget used 0.60%, latency budget used 0.04% |

## Remediation actions

No runbook acted: every candidate runbook's precondition declined (see timeline).

## Root cause

_TODO (humans): what failed, and why the system let it fail._

## What went well / what went badly

- _TODO_

## Action items

| Action | Owner | Ticket |
|---|---|---|
| _TODO_ | | |