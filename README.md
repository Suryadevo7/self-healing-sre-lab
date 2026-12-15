# self-healing-sre-lab

[![ci](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)

A reliability lab that runs for free on your laptop. An e-commerce checkout runs on k3d, its SLO is
defined as code, Chaos Mesh breaks it, and a remediation service fixes it from Alertmanager webhooks
using runbooks as code. Each fault is then measured (MTTD, MTTR, error budget used) and gets a
postmortem draft.

## The problem

Most incidents follow a known pattern: a bad deploy, a crash-looping pod after a dependency blip, a saturated
service, a dead cache primary. The on-call engineer still gets paged at 3am to run the same `kubectl` command.
Two things go wrong:

1. **Alerting on causes instead of user pain.** CPU alerts fire with no customer impact, and real outages
   (DNS, ingress) never show up in server-side metrics.
2. **Automation without guard rails.** A restart loop or a rollback of the wrong service makes the
   incident worse.

This lab shows the alternative end to end: alert on **error-budget burn of a client-side SLI**, attach a
**cause alert** that maps to a **runbook as code**, and let automation act only behind preconditions, rate
limits, dry-run, and human approval for risky actions. It then **verifies** the fix against the SLO
instead of assuming it worked.

## The loop

```mermaid
flowchart LR
    subgraph shop[k3d: shop namespace]
      LG[loadgen<br/>client-side SLI] --> FE[frontend] --> CART[cart] --> R[(Redis a/b)]
      FE --> ORD[orders] --> PG[(PostgreSQL)]
      FE --> PAY[payment mock]
    end
    CM[Chaos Mesh<br/>GameDay runner] -. fault .-> shop
    shop -- metrics --> P[Prometheus<br/>Sloth SLO rules +<br/>cause alerts]
    BB[Blackbox + k6<br/>synthetics] --> P
    P -- firing --> AM[Alertmanager]
    AM -- webhook --> RM[remediator]
    RM --> RB{runbook<br/>precondition?}
    RB -- no --> LOG[record + escalate]
    RB -- yes --> G{guards:<br/>max/hour, cooldown,<br/>dry-run}
    G --> APP{risk high?}
    APP -- yes --> H[Slack / Telegram<br/>approve button] --> ACT
    APP -- no --> ACT[act via k8s API]
    ACT --> V{verify:<br/>SLO healthy?}
    V -- yes --> INC[(incident DB)] --> PM[postmortem draft<br/>docs/postmortems]
    V -- no --> LOG
    ACT -. fixes .-> shop
```

## Quickstart

Needs Docker, about 8 GB RAM, `make` and Python 3.12. Pinned CLIs are installed into `./.bin`.

```bash
git clone https://github.com/<you>/self-healing-sre-lab && cd self-healing-sre-lab
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
make setup lab          # k3d cluster + Prometheus stack + Chaos Mesh + Blackbox, then the shop and the remediator
make gameday            # 7 chaos experiments, one at a time (~2 h, waits for burn alerts to clear); EXPERIMENT=<name>
make report             # postmortem drafts + RESULTS.md
```

Then open <http://grafana.localhost:8080> (dashboard *Checkout SLO / error budget*),
<http://remediator.localhost:8080/api/incidents>, <http://jaeger.localhost:8080>. Run `make down` to delete everything.

Other targets: `make test` (pytest + `promtool test rules` + freshness check of generated rules),
`make lint` (ruff, yamllint, shellcheck, promtool, kubeconform, gitleaks).

## What's inside

| Area | Path | Notes |
|---|---|---|
| Target system | `apps/shop`, `deploy/shop` | FastAPI frontend / cart (Redis primary + replica) / orders (PostgreSQL) / payment mock; Prometheus RED metrics, OTel traces to Jaeger, JSON logs with trace ids; continuous load generator |
| SLOs as code | `slo/sloth/checkout.yaml` → `slo/generated` | 99.5 % checkout availability and p95 < 400 ms over 28 days; Sloth multi-window, multi-burn-rate alerts |
| Cause alerts | `slo/rules/cause-alerts.yaml` | error rate, latency, crash loop, CPU saturation, Redis primary down, synthetics; `promtool` unit tests in `slo/tests` |
| Dashboards | `deploy/observability/dashboards` | error budget remaining, burn rate, SLI vs. objective |
| Synthetics | `deploy/observability/probes.yaml`, `k6-cronjob.yaml` | Blackbox HTTP probes + k6 checkout journey every minute (remote-write to Prometheus) |
| Chaos | `chaos/experiments`, `chaos/gameday.yaml` | pod kill, 300 ms cart latency, packet loss orders→postgres, CPU stress, DNS failure, Redis down, bad deploy |
| Remediator | `remediator/` | Alertmanager webhook → runbook YAML + Python action; precondition, max actions per hour, cooldown, dry-run, Slack/Telegram approval, verification, reconciler |
| Incidents | `remediator/remediator/store.py`, `postmortem.py` | PostgreSQL records → Markdown postmortem drafts (timeline, impact minutes, error budget used, actions) |
| GameDay e2e | `gameday/` | asserts *alert fired → remediation ran → SLO recovered within N minutes*, records MTTD/MTTR |

### Runbooks

| Runbook | Trigger | Precondition | Risk | Limits |
|---|---|---|---|---|
| restart-crashlooping-deployment | PodCrashLooping | ≥ 2 restarts and the dependency it crashed on (postgres / redis) is reachable again; never stateful pods | low | 3/h, 180 s cooldown |
| scale-out-on-saturation | CPUSaturation | CPU > 85 % of limit, allow-listed Deployment, replicas < 6 (adds 2) | low | 2/h, 180 s cooldown |
| failover-redis-to-replica | RedisPrimaryDown | Service still on the primary, primary fails PING, replica answers | **high** (approval) | 1/h, 600 s cooldown |
| rollback-last-deploy | CheckoutErrorRateHigh, availability burn | a rollout in the last 15 min and errors ≥ 5 % | **high** (approval) | 2/h |
| cordon-bad-node | CheckoutLatencyHigh | slow pods all on one node, same Deployment fast elsewhere | **high** (approval) | 1/h |

## Measured results

<!-- results:start -->
**7/7 experiments passed** · median MTTD **37s** · median MTTR (SLO restored) **2m 14s**

| Experiment | Fault | First alert | MTTD | Remediation | MTTR | Pass |
|---|---|---|---|---|---|---|
| pod-kill | chaos mesh podchaos | — | — | none (self-healed) | 57s | ✅ |
| cart-latency-300ms | fallback: in-pod +300ms on k3d-sre-lab-agent-1 | CheckoutLatencyHigh | 51s | cordon-bad-node (verified) | 2m 07s | ✅ |
| packet-loss-orders-postgres | fallback: chaos mesh networkchaos | SyntheticCheckoutJourneyFailing | 22s | restart-crashlooping-deployment (verified) | 7m 08s | ✅ |
| cpu-stress-frontend | fallback: 2 busy loops per frontend container | CPUSaturation | 1m 02s | scale-out-on-saturation (verified), scale-out-on-saturation (verified) | no SLO impact | ✅ |
| dns-failure-payment | chaos mesh dnschaos | SyntheticCheckoutJourneyFailing | 32s | none (self-healed) | 3m 58s | ✅ |
| redis-primary-down | chaos mesh podchaos | RedisPrimaryDown | 42s | failover-redis-to-replica (verified) | 2m 03s | ✅ |
| bad-deploy-payment | deploy patch (kubectl) | SyntheticCheckoutJourneyFailing | 15s | rollback-last-deploy (verified) | 2m 21s | ✅ |
<!-- results:end -->

Full detail per experiment, with fault mode, alert timeline and actions: [RESULTS.md](RESULTS.md).
Postmortem drafts: [docs/postmortems](docs/postmortems).

## Trade-offs

- **Client-side SLI.** Availability and latency are measured from the load generator, so DNS, ingress and
  dead-pod failures count. Any non-2xx checkout is an error: a GameDay showed that excluding 4xx hid a
  total outage (cart writing to a demoted Redis replica, every checkout returning `400 cart is empty`).
  The downside: the SLI only covers traffic the generator sends
  ([ADR-0002](docs/adr/0002-slo-client-side-sli.md)).
- **Not every fault should page.** `pod-kill` is a negative control. Kubernetes replaces the pods within
  the alerts' `for:` window, so the test passes only if nobody is paged and no runbook acts. The brief
  SLI dip still costs error budget.
- **Per-request balancing over keep-alive.** kube-proxy balances TCP connections, not requests. With a
  keep-alive pool, a pod with +300 ms latency got almost no traffic because both frontends happened to
  be pinned to the healthy pod. The frontend now opens a connection per downstream call
  (`DOWNSTREAM_KEEPALIVE=0`): about 1 ms of extra handshake buys even load and immediate DNS changes.
- **Burn alerts page, cause alerts act.** The 28-day multi-burn-rate alerts are slow by design: the 13.44x
  page needs a 6.7 % error ratio over the whole last hour, which takes about 4 minutes of total outage. Remediation keys off 1-minute cause
  alerts, which react faster but are noisier. Their actions are protected by preconditions.
- **Restarts only help after the dependency is back.** `restart-crashlooping-deployment` declines while
  postgres is unreachable, so it never adds churn during an outage. With a short (150 s) partition,
  Kubernetes' own CrashLoopBackOff retry beat the runbook. The GameDay uses 300 s, where the backoff has
  grown long and a restart right after postgres returns saves real minutes.
- **Human in the loop for data-path changes.** Rollback, Redis failover and cordon need a click. In the
  GameDay that click is simulated 10s after the request, and it counts toward MTTR
  ([ADR-0003](docs/adr/0003-remediation-guard-rails.md)).
- **Redis failover without Sentinel.** The remediator promotes the replica and switches the Service selector
  itself. This is simple and visible, but the old primary has to be rebuilt by hand, and writes made between
  the last replication and the failover are lost.
- **Deliberate anti-pattern.** The `orders` liveness probe checks PostgreSQL so that packet loss produces a
  real crash loop ([ADR-0004](docs/adr/0004-liveness-probe-db-coupling.md)).
- **Kernel-dependent chaos.** `NetworkChaos` delay/loss, `HTTPChaos` and `StressChaos` need netem/ebtables/
  cgroup access. The runner falls back to an iptables partition, an opt-in in-pod latency hook and `kubectl
  exec` busy loops when injection fails, and records which mode ran
  ([ADR-0005](docs/adr/0005-chaos-fallbacks.md)).
- **Single-binary platform choices.** Sloth over Pyrra (no controller, rules testable offline), FastAPI over a
  workflow engine ([ADR-0001](docs/adr/0001-stack.md)).

### Running in restricted environments

`scripts/setup.sh` has opt-in flags for corporate proxies and sandboxed Docker: `EXTRA_CA_BUNDLE=<pem>`
(trust a TLS-inspecting proxy in nodes and image builds), `DOCKERHUB_MIRROR=<host>`, `PRELOAD_IMAGES=1`
(pull on the host and import into nodes), `K3D_RESTRICT_OOM=1` (rootless/nested containerd) and
`KPS_EXTRA_ARGS` (extra Helm flags for kube-prometheus-stack).

## Security

No secrets in Git. Passwords are generated into Kubernetes Secrets at `make lab` time, or read from a
local `.env` (see `.env.example`). `pre-commit` runs gitleaks, ruff, yamllint and shellcheck, and CI runs
gitleaks over the full history. Approvals check Slack request signatures, a Telegram secret header, or a
bearer token.

## License

[MIT](LICENSE)
