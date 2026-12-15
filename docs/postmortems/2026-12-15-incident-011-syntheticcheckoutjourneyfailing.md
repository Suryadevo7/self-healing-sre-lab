# Postmortem (draft): SyntheticCheckoutJourneyFailing: k6 checkout journey check pass rate is 0%

> Generated from incident #11 by `remediator postmortem`. Everything below the
> "Root cause" heading is for humans to write; facts above it come from the incident record.

| | |
|---|---|
| **Status** | resolved |
| **Opened** | 2026-12-15 20:36:09 UTC |
| **Resolved** | 2026-12-15 21:07:09 UTC |
| **Duration** | 31.0 min |
| **Impact minutes** (1m checkout SLI below target) | 3.8 |
| **Availability error budget used** | 0.71% of the 28-day budget (617 failed checkouts of 15535) |
| **Latency error budget used** | 0.06% of the 28-day budget (552 checkouts slower than 400 ms) |
| **First alert** | SyntheticCheckoutJourneyFailing at 20:36:09 |
| **Automated actions** | 0 executed, 2 runbook(s) declined by preconditions |

## Summary

SyntheticCheckoutJourneyFailing opened this incident. No runbook's preconditions held, so no automated action was taken; the system recovered on its own or when the fault was removed.

## Timeline (UTC)

| Time | T+ | Event |
|---|---|---|
| 20:36:09 | 00:00 | incident opened by SyntheticCheckoutJourneyFailing |
| 20:36:09 | 00:00 | SyntheticCheckoutJourneyFailing firing: k6 checkout journey check pass rate is 0% |
| 20:36:29 | 00:20 | CheckoutErrorRateHigh firing: 68.98% of checkouts are failing (1m) |
| 20:36:39 | 00:30 | CheckoutLatencyHigh firing: checkout p95 is 1.927s (target < 400ms) |
| 20:36:39 | 00:30 | rollback-last-deploy: declined - no rollout in the last 15m was followed by an error spike |
| 20:36:49 | 00:40 | cordon-bad-node: declined - all 6 probed pods answer in < 250ms |
| 20:37:39 | 01:29 | CheckoutAvailabilityBudgetBurn firing: Checkout availability is burning error budget too fast |
| 20:39:09 | 03:00 | SyntheticCheckoutJourneyFailing resolved |
| 20:39:39 | 03:30 | CheckoutErrorRateHigh resolved |
| 20:39:39 | 03:30 | CheckoutLatencyHigh resolved |
| 21:06:49 | 30:39 | CheckoutAvailabilityBudgetBurn resolved |
| 21:07:09 | 31:00 | incident resolved: 3.8 impact minutes, availability budget used 0.71%, latency budget used 0.06% |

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