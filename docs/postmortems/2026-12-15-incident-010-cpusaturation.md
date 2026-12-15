# Postmortem (draft): CPUSaturation: frontend uses 555% of its CPU limit

> Generated from incident #10 by `remediator postmortem`. Everything below the
> "Root cause" heading is for humans to write; facts above it come from the incident record.

| | |
|---|---|
| **Status** | resolved |
| **Opened** | 2026-12-15 20:28:49 UTC |
| **Resolved** | 2026-12-15 20:34:39 UTC |
| **Duration** | 5.8 min |
| **Impact minutes** (1m checkout SLI below target) | 0.0 |
| **Availability error budget used** | 0.00% of the 28-day budget (0 failed checkouts of 4745) |
| **Latency error budget used** | 0.00% of the 28-day budget (1 checkouts slower than 400 ms) |
| **First alert** | CPUSaturation at 20:28:49 |
| **Automated actions** | 2 executed, 0 runbook(s) declined by preconditions |

## Summary

CPUSaturation opened this incident. The remediator ran `scale-out-on-saturation` on `frontend` 05:10 after the first alert and the SLI recovered (verified).

## Timeline (UTC)

| Time | T+ | Event |
|---|---|---|
| 20:28:49 | 00:00 | incident opened by CPUSaturation |
| 20:28:49 | 00:00 | CPUSaturation firing: frontend uses 555% of its CPU limit |
| 20:28:59 | 00:10 | scale-out-on-saturation: precondition passed - frontend CPU at 486% of limit; scale 2 -> 4 |
| 20:28:59 | 00:10 | scale-out-on-saturation: scaled deployment/frontend 2 -> 4 |
| 20:29:09 | 00:20 | scale-out-on-saturation: verified, `checkout:slo_healthy:rate1m` healthy 10s after the action |
| 20:31:29 | 02:40 | scale-out-on-saturation: blocked - cooldown: last action on frontend 150s ago (< 180s) |
| 20:33:59 | 05:10 | scale-out-on-saturation: precondition passed - frontend CPU at 126% of limit; scale 2 -> 4 |
| 20:33:59 | 05:10 | scale-out-on-saturation: scaled deployment/frontend 2 -> 4 |
| 20:34:09 | 05:20 | scale-out-on-saturation: verified, `checkout:slo_healthy:rate1m` healthy 10s after the action |
| 20:34:19 | 05:30 | CPUSaturation resolved |
| 20:34:39 | 05:50 | incident resolved: 0.0 impact minutes, availability budget used 0.00%, latency budget used 0.00% |

## Remediation actions

| # | Runbook | Target | Status | Approved by | Requested | Executed | Verified | Result |
|---|---|---|---|---|---|---|---|---|
| 7 | scale-out-on-saturation | `frontend` | verified | auto (low risk) | 20:28:59 | 20:28:59 | 20:29:09 | scaled deployment/frontend 2 -> 4 |
| 8 | scale-out-on-saturation | `frontend` | verified | auto (low risk) | 20:33:59 | 20:33:59 | 20:34:09 | scaled deployment/frontend 2 -> 4 |


## Root cause

_TODO (humans): what failed, and why the system let it fail._

## What went well / what went badly

- _TODO_

## Action items

| Action | Owner | Ticket |
|---|---|---|
| _TODO_ | | |