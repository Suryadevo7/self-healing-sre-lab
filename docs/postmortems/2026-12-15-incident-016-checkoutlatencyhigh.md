# Postmortem (draft): CheckoutLatencyHigh: checkout p95 is 694.8ms (target < 400ms)

> Generated from incident #16 by `remediator postmortem`. Everything below the
> "Root cause" heading is for humans to write; facts above it come from the incident record.

| | |
|---|---|
| **Status** | resolved |
| **Opened** | 2026-12-15 22:49:59 UTC |
| **Resolved** | 2026-12-15 22:51:41 UTC |
| **Duration** | 1.7 min |
| **Impact minutes** (1m checkout SLI below target) | 1.8 |
| **Availability error budget used** | 0.00% of the 28-day budget (0 failed checkouts of 2882) |
| **Latency error budget used** | 0.01% of the 28-day budget (121 checkouts slower than 400 ms) |
| **First alert** | CheckoutLatencyHigh at 22:49:59 |
| **Automated actions** | 1 executed, 0 runbook(s) declined by preconditions |

## Summary

CheckoutLatencyHigh opened this incident. The remediator ran `cordon-bad-node` on `k3d-sre-lab-agent-1` 00:26 after the first alert and the SLI recovered (verified).

## Timeline (UTC)

| Time | T+ | Event |
|---|---|---|
| 22:49:59 | 00:00 | incident opened by CheckoutLatencyHigh |
| 22:49:59 | 00:00 | CheckoutLatencyHigh firing: checkout p95 is 694.8ms (target < 400ms) |
| 22:50:10 | 00:10 | cordon-bad-node: precondition passed - 1 pod(s) on k3d-sre-lab-agent-1 answer in >250ms while the same services are fast on other nodes |
| 22:50:10 | 00:11 | cordon-bad-node: human approval requested for k3d-sre-lab-agent-1 |
| 22:50:24 | 00:25 | cordon-bad-node: approved by gameday-oncall |
| 22:50:25 | 00:26 | cordon-bad-node: cordoned k3d-sre-lab-agent-1 and rescheduled cart-57c9665f6d-kchwf |
| 22:51:19 | 01:20 | CheckoutLatencyHigh resolved |
| 22:51:25 | 01:26 | cordon-bad-node: verified, `checkout:slo_healthy:rate1m` healthy 60s after the action |
| 22:51:41 | 01:42 | incident resolved: 1.8 impact minutes, availability budget used 0.00%, latency budget used 0.01% |

## Remediation actions

| # | Runbook | Target | Status | Approved by | Requested | Executed | Verified | Result |
|---|---|---|---|---|---|---|---|---|
| 12 | cordon-bad-node | `k3d-sre-lab-agent-1` | verified | gameday-oncall | 22:50:10 | 22:50:25 | 22:51:25 | cordoned k3d-sre-lab-agent-1 and rescheduled cart-57c9665f6d-kchwf |


## Root cause

_TODO (humans): what failed, and why the system let it fail._

## What went well / what went badly

- _TODO_

## Action items

| Action | Owner | Ticket |
|---|---|---|
| _TODO_ | | |