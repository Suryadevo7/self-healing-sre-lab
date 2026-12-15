# Postmortem (draft): CheckoutLatencyHigh: checkout p95 is 685.7ms (target < 400ms)

> Generated from incident #8 by `remediator postmortem`. Everything below the
> "Root cause" heading is for humans to write; facts above it come from the incident record.

| | |
|---|---|
| **Status** | resolved |
| **Opened** | 2026-12-15 19:48:29 UTC |
| **Resolved** | 2026-12-15 19:50:08 UTC |
| **Duration** | 1.7 min |
| **Impact minutes** (1m checkout SLI below target) | 1.8 |
| **Availability error budget used** | 0.00% of the 28-day budget (0 failed checkouts of 2792) |
| **Latency error budget used** | 0.01% of the 28-day budget (117 checkouts slower than 400 ms) |
| **First alert** | CheckoutLatencyHigh at 19:48:29 |
| **Automated actions** | 1 executed, 0 runbook(s) declined by preconditions |

## Summary

CheckoutLatencyHigh opened this incident. The remediator ran `cordon-bad-node` on `k3d-sre-lab-agent-0` 00:26 after the first alert and the SLI recovered (verified).

## Timeline (UTC)

| Time | T+ | Event |
|---|---|---|
| 19:48:29 | 00:00 | incident opened by CheckoutLatencyHigh |
| 19:48:29 | 00:00 | CheckoutLatencyHigh firing: checkout p95 is 685.7ms (target < 400ms) |
| 19:48:40 | 00:11 | cordon-bad-node: precondition passed - 1 pod(s) on k3d-sre-lab-agent-0 answer in >250ms while the same services are fast on other nodes |
| 19:48:40 | 00:11 | cordon-bad-node: human approval requested for k3d-sre-lab-agent-0 |
| 19:48:55 | 00:25 | cordon-bad-node: approved by gameday-oncall |
| 19:48:56 | 00:26 | cordon-bad-node: cordoned k3d-sre-lab-agent-0 and rescheduled cart-57c9665f6d-5xtc8 |
| 19:49:56 | 01:26 | cordon-bad-node: verified, `checkout:slo_healthy:rate1m` healthy 60s after the action |
| 19:50:08 | 01:39 | incident resolved: 1.8 impact minutes, availability budget used 0.00%, latency budget used 0.01% |

## Remediation actions

| # | Runbook | Target | Status | Approved by | Requested | Executed | Verified | Result |
|---|---|---|---|---|---|---|---|---|
| 5 | cordon-bad-node | `k3d-sre-lab-agent-0` | verified | gameday-oncall | 19:48:40 | 19:48:56 | 19:49:56 | cordoned k3d-sre-lab-agent-0 and rescheduled cart-57c9665f6d-5xtc8 |


## Root cause

_TODO (humans): what failed, and why the system let it fail._

## What went well / what went badly

- _TODO_

## Action items

| Action | Owner | Ticket |
|---|---|---|
| _TODO_ | | |