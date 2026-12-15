# GameDay results

Measured by `make gameday` on a local k3d cluster (1 server + 2 agents). Every number below
comes from `gameday/results/latest.json`; regenerate this file with `make report`.

- **MTTD**: fault injection → first `team=shop` alert *firing* in Prometheus (rules evaluate
  every 10s with `for:` of 10-45s; the runner polls every 5s).
- **MTTR**: fault injection → the 1-minute client-side checkout SLI meets **both** SLO targets
  again (error ratio ≤ 0.5 % and p95 < 400 ms) for two consecutive polls. Includes up to ~60s
  of lag from the 1-minute window.
- **Time to action**: fault injection → the expected runbook's action executed (risky runbooks
  include a simulated on-call approval 10s after the request).
- **Pass**: expected alert fired → expected runbook acted (or, for `none`, nothing was
  touched) → SLO recovered within N = 10 minutes.
## Summary

- Experiments passed: **7/7**
- Median MTTD: **37s** (range 15s – 1m 02s)
- Median MTTR across experiments with SLO impact: **2m 14s**
- Experiments with an automated fix: 5; verified by the remediator: 5

## Per experiment

| Experiment | Fault variant | First alert | MTTD | Runbook (expected → outcome) | Time to action | MTTR (SLO restored) | Fault removed at | Pass |
|---|---|---|---|---|---|---|---|---|
| pod-kill | chaos mesh podchaos | — | — | none → no action | — | 57s | — | ✅ |
| cart-latency-300ms | fallback: in-pod +300ms on k3d-sre-lab-agent-1 | CheckoutLatencyHigh | 51s | cordon-bad-node → cordon-bad-node: verified | 1m 17s | 2m 07s | 6m 02s | ✅ |
| packet-loss-orders-postgres | fallback: chaos mesh networkchaos | SyntheticCheckoutJourneyFailing | 22s | restart-crashlooping-deployment → restart-crashlooping-deployment: verified | 6m 20s | 7m 08s | 5m 03s | ✅ |
| cpu-stress-frontend | fallback: 2 busy loops per frontend container | CPUSaturation | 1m 02s | scale-out-on-saturation → scale-out-on-saturation: verified, scale-out-on-saturation: verified | 1m 08s | no SLO impact | 6m 04s | ✅ |
| dns-failure-payment | chaos mesh dnschaos | SyntheticCheckoutJourneyFailing | 32s | none → no action | — | 3m 58s | 3m 03s | ✅ |
| redis-primary-down | chaos mesh podchaos | RedisPrimaryDown | 42s | failover-redis-to-replica → failover-redis-to-replica: verified | 1m 02s | 2m 03s | 6m 03s | ✅ |
| bad-deploy-payment | deploy patch (kubectl) | SyntheticCheckoutJourneyFailing | 15s | rollback-last-deploy → rollback-last-deploy: verified | 1m 15s | 2m 21s | 6m 01s | ✅ |

### pod-kill

- Started: 2026-12-15T19:40:17.266366+00:00
- Fault: chaos mesh podchaos
- Alerts: none
- Remediator actions: none
- Checks: no_alert=True, remediation_as_expected=True, slo_recovered_within_n=True

### cart-latency-300ms

- Started: 2026-12-15T22:49:09.048446+00:00
- Fault: fallback: in-pod +300ms on k3d-sre-lab-agent-1
- Alerts: CheckoutLatencyHigh (T+51s)
- Remediator actions: cordon-bad-node on `k3d-sre-lab-agent-1` → verified (approved by gameday-oncall)
- Checks: alert_fired=True, remediation_as_expected=True, slo_recovered_within_n=True

### packet-loss-orders-postgres

- Started: 2026-12-15T22:57:49.343132+00:00
- Fault: fallback: chaos mesh networkchaos
- Alerts: SyntheticCheckoutJourneyFailing (T+22s), CheckoutErrorRateHigh (T+52s), CheckoutLatencyHigh (T+52s), PodCrashLooping (T+1m 12s), SyntheticProbeFailing (T+1m 12s), CheckoutAvailabilityBudgetBurn (T+1m 22s)
- Remediator actions: restart-crashlooping-deployment on `orders` → verified (approved by auto (low risk))
- Checks: alert_fired=True, remediation_as_expected=True, slo_recovered_within_n=True

### cpu-stress-frontend

- Started: 2026-12-15T23:34:51.364239+00:00
- Fault: fallback: 2 busy loops per frontend container
- Alerts: CPUSaturation (T+1m 02s)
- Remediator actions: scale-out-on-saturation on `frontend` → verified (approved by auto (low risk)); scale-out-on-saturation on `frontend` → verified (approved by auto (low risk))
- Checks: alert_fired=True, remediation_as_expected=True, slo_recovered_within_n=True

### dns-failure-payment

- Started: 2026-12-15T20:35:39.837555+00:00
- Fault: chaos mesh dnschaos
- Alerts: SyntheticCheckoutJourneyFailing (T+32s), CheckoutErrorRateHigh (T+52s), CheckoutLatencyHigh (T+1m 02s), CheckoutAvailabilityBudgetBurn (T+2m 03s)
- Remediator actions: none
- Checks: alert_fired=True, remediation_as_expected=True, slo_recovered_within_n=True

### redis-primary-down

- Started: 2026-12-15T21:08:11.332192+00:00
- Fault: chaos mesh podchaos
- Alerts: RedisPrimaryDown (T+42s), CheckoutErrorRateHigh (T+52s), CheckoutLatencyHigh (T+52s), SyntheticCheckoutJourneyFailing (T+1m 02s), SyntheticProbeFailing (T+1m 13s)
- Remediator actions: failover-redis-to-replica on `redis` → verified (approved by gameday-oncall)
- Checks: alert_fired=True, remediation_as_expected=True, slo_recovered_within_n=True

### bad-deploy-payment

- Started: 2026-12-15T21:16:55.680839+00:00
- Fault: deploy patch (kubectl)
- Alerts: SyntheticCheckoutJourneyFailing (T+15s), CheckoutErrorRateHigh (T+55s), CheckoutAvailabilityBudgetBurn (T+1m 05s)
- Remediator actions: rollback-last-deploy on `payment` → verified (approved by gameday-oncall)
- Checks: alert_fired=True, remediation_as_expected=True, slo_recovered_within_n=True

## Postmortem drafts

- [2026-12-15-incident-008-checkoutlatencyhigh.md](docs/postmortems/2026-12-15-incident-008-checkoutlatencyhigh.md)
- [2026-12-15-incident-009-checkoutavailabilitybudgetburn.md](docs/postmortems/2026-12-15-incident-009-checkoutavailabilitybudgetburn.md)
- [2026-12-15-incident-010-cpusaturation.md](docs/postmortems/2026-12-15-incident-010-cpusaturation.md)
- [2026-12-15-incident-011-syntheticcheckoutjourneyfailing.md](docs/postmortems/2026-12-15-incident-011-syntheticcheckoutjourneyfailing.md)
- [2026-12-15-incident-012-redisprimarydown.md](docs/postmortems/2026-12-15-incident-012-redisprimarydown.md)
- [2026-12-15-incident-013-syntheticcheckoutjourneyfailing.md](docs/postmortems/2026-12-15-incident-013-syntheticcheckoutjourneyfailing.md)
- [2026-12-15-incident-014-syntheticcheckoutjourneyfailing.md](docs/postmortems/2026-12-15-incident-014-syntheticcheckoutjourneyfailing.md)
- [2026-12-15-incident-015-checkouterrorratehigh.md](docs/postmortems/2026-12-15-incident-015-checkouterrorratehigh.md)
- [2026-12-15-incident-016-checkoutlatencyhigh.md](docs/postmortems/2026-12-15-incident-016-checkoutlatencyhigh.md)
- [2026-12-15-incident-017-syntheticcheckoutjourneyfailing.md](docs/postmortems/2026-12-15-incident-017-syntheticcheckoutjourneyfailing.md)
- [2026-12-15-incident-018-cpusaturation.md](docs/postmortems/2026-12-15-incident-018-cpusaturation.md)
