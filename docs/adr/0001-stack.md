# ADR-0001: Local-first stack on k3d with off-the-shelf operators

- Status: accepted

## Context
The lab must run for free on one laptop, be reproducible from code, and use the same tools real SRE teams run.

## Decision
- **k3d** (k3s in Docker), 1 server + 2 agents. Several nodes are required so that "cordon bad node"
  makes sense.
- **kube-prometheus-stack** (Prometheus, Alertmanager, Grafana, kube-state-metrics) installed with Helm and
  pinned versions (`platform/versions.env`).
- **Sloth** for SLOs as code. It generates plain Prometheus rules that are committed and checked in CI.
  Pyrra needs a running controller; Sloth output works with `promtool test rules` with no cluster.
- **Chaos Mesh** for faults (CRDs in Git, no SaaS).
- **Blackbox Exporter** + **k6** CronJob for synthetic checks; Jaeger all-in-one for traces.
- The remediator is a small **FastAPI** service, not a workflow engine. It has one alert intake, one
  state machine and no extra platform to run.

## Consequences
- Total footprint is about 6 GB RAM. The cluster comes up in about 5 minutes once images are cached.
- Some Chaos Mesh fault types depend on kernel features (see ADR-0005).
