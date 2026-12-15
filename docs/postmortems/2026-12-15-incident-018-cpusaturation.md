# Postmortem (draft): CPUSaturation: frontend uses 461.8% of its CPU limit

> Generated from incident #18 by `remediator postmortem`. Everything below the
> "Root cause" heading is for humans to write; facts above it come from the incident record.

| | |
|---|---|
| **Status** | resolved |
| **Opened** | 2026-12-15 23:35:49 UTC |
| **Resolved** | 2026-12-15 23:41:42 UTC |
| **Duration** | 5.9 min |
| **Impact minutes** (1m checkout SLI below target) | 0.0 |
| **Availability error budget used** | 0.00% of the 28-day budget (0 failed checkouts of 4869) |
| **Latency error budget used** | 0.00% of the 28-day budget (0 checkouts slower than 400 ms) |
| **First alert** | CPUSaturation at 23:35:49 |
| **Automated actions** | 2 executed, 0 runbook(s) declined by preconditions |

## Summary

CPUSaturation opened this incident. The remediator ran `scale-out-on-saturation` on `frontend` 05:10 after the first alert and the SLI recovered (verified).

## Timeline (UTC)

| Time | T+ | Event |
|---|---|---|
| 23:35:49 | 00:00 | incident opened by CPUSaturation |
| 23:35:49 | 00:00 | CPUSaturation firing: frontend uses 461.8% of its CPU limit |
| 23:35:59 | 00:10 | scale-out-on-saturation: precondition passed - frontend CPU at 569% of limit; scale 2 -> 4 |
| 23:35:59 | 00:10 | scale-out-on-saturation: scaled deployment/frontend 2 -> 4 |
| 23:36:09 | 00:20 | scale-out-on-saturation: verified, `checkout:slo_healthy:rate1m` healthy 10s after the action |
| 23:38:29 | 02:40 | scale-out-on-saturation: blocked - cooldown: last action on frontend 150s ago (< 180s) |
| 23:40:59 | 05:10 | scale-out-on-saturation: precondition passed - frontend CPU at 283% of limit; scale 4 -> 6 |
| 23:40:59 | 05:10 | scale-out-on-saturation: scaled deployment/frontend 4 -> 6 |
| 23:41:09 | 05:20 | scale-out-on-saturation: verified, `checkout:slo_healthy:rate1m` healthy 10s after the action |
| 23:41:42 | 05:52 | incident resolved: 0.0 impact minutes, availability budget used 0.00%, latency budget used 0.00% |

## Remediation actions

| # | Runbook | Target | Status | Approved by | Requested | Executed | Verified | Result |
|---|---|---|---|---|---|---|---|---|
| 14 | scale-out-on-saturation | `frontend` | verified | auto (low risk) | 23:35:59 | 23:35:59 | 23:36:09 | scaled deployment/frontend 2 -> 4 |
| 15 | scale-out-on-saturation | `frontend` | verified | auto (low risk) | 23:40:59 | 23:40:59 | 23:41:09 | scaled deployment/frontend 4 -> 6 |


## Root cause

_TODO (humans): what failed, and why the system let it fail._

## What went well / what went badly

- _TODO_

## Action items

| Action | Owner | Ticket |
|---|---|---|
| _TODO_ | | |