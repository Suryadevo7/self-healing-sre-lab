# Postmortem (draft): SyntheticCheckoutJourneyFailing: k6 checkout journey check pass rate is 40%

> Generated from incident #13 by `remediator postmortem`. Everything below the
> "Root cause" heading is for humans to write; facts above it come from the incident record.

| | |
|---|---|
| **Status** | resolved |
| **Opened** | 2026-12-15 21:17:09 UTC |
| **Resolved** | 2026-12-15 21:38:40 UTC |
| **Duration** | 21.5 min |
| **Impact minutes** (1m checkout SLI below target) | 3.0 |
| **Availability error budget used** | 0.19% of the 28-day budget (176 failed checkouts of 12341) |
| **Latency error budget used** | 0.00% of the 28-day budget (0 checkouts slower than 400 ms) |
| **First alert** | SyntheticCheckoutJourneyFailing at 21:17:09 |
| **Automated actions** | 1 executed, 1 runbook(s) declined by preconditions |

## Summary

SyntheticCheckoutJourneyFailing opened this incident. The remediator ran `rollback-last-deploy` on `payment` 01:01 after the first alert and the SLI recovered (verified).

## Timeline (UTC)

| Time | T+ | Event |
|---|---|---|
| 21:17:09 | 00:00 | incident opened by SyntheticCheckoutJourneyFailing |
| 21:17:09 | 00:00 | SyntheticCheckoutJourneyFailing firing: k6 checkout journey check pass rate is 40% |
| 21:17:49 | 00:40 | CheckoutErrorRateHigh firing: 28.16% of checkouts are failing (1m) |
| 21:17:59 | 00:49 | CheckoutAvailabilityBudgetBurn firing: Checkout availability is burning error budget too fast |
| 21:17:59 | 00:50 | rollback-last-deploy: precondition passed - payment errors rose 0.0% -> 32.4% after revision 10 |
| 21:17:59 | 00:50 | rollback-last-deploy: human approval requested for payment |
| 21:18:10 | 01:01 | rollback-last-deploy: approved by gameday-oncall |
| 21:18:11 | 01:01 | rollback-last-deploy: rolled back deployment/payment revision 10 -> 9 |
| 21:19:09 | 02:00 | SyntheticCheckoutJourneyFailing resolved |
| 21:19:09 | 02:00 | CheckoutErrorRateHigh resolved |
| 21:19:31 | 02:21 | rollback-last-deploy: verified, `checkout:slo_healthy:rate1m` healthy 80s after the action |
| 21:20:39 | 03:30 | rollback-last-deploy: declined - no rollout in the last 15m was followed by an error spike |
| 21:38:19 | 21:09 | CheckoutAvailabilityBudgetBurn resolved |
| 21:38:40 | 21:31 | incident resolved: 3.0 impact minutes, availability budget used 0.19%, latency budget used 0.00% |

## Remediation actions

| # | Runbook | Target | Status | Approved by | Requested | Executed | Verified | Result |
|---|---|---|---|---|---|---|---|---|
| 10 | rollback-last-deploy | `payment` | verified | gameday-oncall | 21:17:59 | 21:18:11 | 21:19:31 | rolled back deployment/payment revision 10 -> 9 |


## Root cause

_TODO (humans): what failed, and why the system let it fail._

## What went well / what went badly

- _TODO_

## Action items

| Action | Owner | Ticket |
|---|---|---|
| _TODO_ | | |