# ADR-0005: Fallbacks for chaos faults that need kernel features

- Status: accepted

## Context
Chaos Mesh `NetworkChaos` delay/loss needs the `sch_netem` qdisc. `HTTPChaos` needs ebtables/iptables
features. `StressChaos` needs the container's cgroup to be reachable from the daemon. Inside Docker-in-
Docker or minimal VM kernels (like the one used to measure this repo), these fail with errors such as
`Specified qdisc kind is unknown`.

## Decision
The GameDay runner applies the native Chaos Mesh manifest first. If the chaos object reports an injection
failure within `inject_timeout_seconds`, it deletes it and uses a fallback that produces the same symptom:

| Experiment | Native | Fallback |
|---|---|---|
| 300ms latency on cart | `NetworkChaos` delay | per-pod `/admin/faults` latency hook (`FAULT_INJECTION_ENABLED`) on the pods of one node |
| packet loss orders→postgres | `NetworkChaos` loss | `NetworkChaos` partition (iptables only) |
| CPU stress | `StressChaos` | `kubectl exec` busy loops in the frontend pods |

`PodChaos` and `DNSChaos` work everywhere. RESULTS.md records which mode each run used.

A chaos object whose injection failed cannot recover either, so it hangs on its finalizer. Chaos
Mesh merges all NetworkChaos on a pod into one PodNetworkChaos, so such a leftover also blocks the *next*
fault on that pod (seen in GameDay: the partition fallback failed behind a stuck `loss`). The runner's
`purge_chaos()` waits 20s, then removes the finalizer and empties leftover PodNetworkChaos specs.

## Consequences
- On a normal Linux host (e.g. GitHub Actions runners) the native path runs.
- The latency hook is off by default: `/admin/faults` exists only when `FAULT_INJECTION_ENABLED=true` (set on `cart` only).
