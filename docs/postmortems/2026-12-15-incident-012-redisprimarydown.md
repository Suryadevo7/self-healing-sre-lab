# Postmortem (draft): RedisPrimaryDown: Redis primary (redis-a) is down and cart is failing

> Generated from incident #12 by `remediator postmortem`. Everything below the
> "Root cause" heading is for humans to write; facts above it come from the incident record.

| | |
|---|---|
| **Status** | resolved |
| **Opened** | 2026-12-15 21:08:49 UTC |
| **Resolved** | 2026-12-15 21:10:40 UTC |
| **Duration** | 1.8 min |
| **Impact minutes** (1m checkout SLI below target) | 1.8 |
| **Availability error budget used** | 0.30% of the 28-day budget (247 failed checkouts of 2771) |
| **Latency error budget used** | 0.02% of the 28-day budget (192 checkouts slower than 400 ms) |
| **First alert** | RedisPrimaryDown at 21:08:49 |
| **Automated actions** | 1 executed, 2 runbook(s) declined by preconditions |

## Summary

RedisPrimaryDown opened this incident. The remediator ran `failover-redis-to-replica` on `redis` 00:24 after the first alert and the SLI recovered (verified).

## Timeline (UTC)

| Time | T+ | Event |
|---|---|---|
| 21:08:49 | 00:00 | incident opened by RedisPrimaryDown |
| 21:08:49 | 00:00 | RedisPrimaryDown firing: Redis primary (redis-a) is down and cart is failing |
| 21:08:59 | 00:10 | CheckoutLatencyHigh firing: checkout p95 is 1.901s (target < 400ms) |
| 21:08:59 | 00:10 | CheckoutErrorRateHigh firing: 68.57% of checkouts are failing (1m) |
| 21:08:59 | 00:10 | failover-redis-to-replica: precondition passed - primary down, replica redis-b.shop.svc healthy (role=slave) |
| 21:08:59 | 00:10 | failover-redis-to-replica: human approval requested for redis |
| 21:09:09 | 00:20 | SyntheticCheckoutJourneyFailing firing: k6 checkout journey check pass rate is 0% |
| 21:09:09 | 00:20 | cordon-bad-node: declined - all 4 probed pods answer in < 250ms |
| 21:09:09 | 00:20 | rollback-last-deploy: declined - no rollout in the last 15m was followed by an error spike |
| 21:09:13 | 00:24 | failover-redis-to-replica: approved by gameday-oncall |
| 21:09:13 | 00:24 | failover-redis-to-replica: promoted redis-b.shop.svc and pointed service/redis at it |
| 21:09:19 | 00:30 | SyntheticProbeFailing firing: Blackbox probe http://cart.shop.svc:8080/readyz is failing |
| 21:09:29 | 00:40 | SyntheticProbeFailing resolved |
| 21:10:09 | 01:20 | SyntheticCheckoutJourneyFailing resolved |
| 21:10:09 | 01:20 | RedisPrimaryDown resolved |
| 21:10:19 | 01:30 | CheckoutErrorRateHigh resolved |
| 21:10:19 | 01:30 | CheckoutLatencyHigh resolved |
| 21:10:23 | 01:34 | failover-redis-to-replica: verified, `checkout:slo_healthy:rate1m` healthy 70s after the action |
| 21:10:40 | 01:50 | incident resolved: 1.8 impact minutes, availability budget used 0.30%, latency budget used 0.02% |

## Remediation actions

| # | Runbook | Target | Status | Approved by | Requested | Executed | Verified | Result |
|---|---|---|---|---|---|---|---|---|
| 9 | failover-redis-to-replica | `redis` | verified | gameday-oncall | 21:08:59 | 21:09:13 | 21:10:23 | promoted redis-b.shop.svc and pointed service/redis at it |


## Root cause

_TODO (humans): what failed, and why the system let it fail._

## What went well / what went badly

- _TODO_

## Action items

| Action | Owner | Ticket |
|---|---|---|
| _TODO_ | | |