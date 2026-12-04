# PLAN — self-healing-sre-lab

Goal: a reliability lab that runs free on a laptop (k3d) where SLO burn and cause
alerts drive an automated, guard-railed remediation service, chaos experiments
prove it works, and every incident leaves a postmortem draft behind.

Rule for every phase: **run tests + linters, fix failures, make one small
conventional commit** before moving on.

## Phase 0 — Repo hygiene
- PLAN.md, MIT LICENSE, `.gitignore`, `.env.example` (no real secrets ever).
- `.pre-commit-config.yaml`: gitleaks, ruff, yamllint, shellcheck, end-of-file fixers.
- Makefile skeleton: `setup lab gameday report test lint down`.
- Exit: `make lint` passes, `gitleaks detect` clean.

## Phase 1 — Target system (e-commerce demo)
- One Python image, four services: `frontend`, `cart` (+ Redis primary/replica),
  `orders` (+ PostgreSQL), `payment` (mock with injectable failure rate), plus a
  continuous `loadgen`.
- Prometheus metrics (RED histograms, buckets incl. 0.4s), OpenTelemetry traces
  to Jaeger, JSON structured logs with trace ids.
- Kustomize manifests, k3d cluster config (1 server + 2 agents).
- Exit: unit tests for services pass; checkout works on k3d under load.

## Phase 2 — Observability platform
- kube-prometheus-stack (Prometheus, Alertmanager, Grafana, kube-state-metrics),
  Blackbox Exporter probes, Jaeger, k6 checkout journey CronJob (every minute,
  remote-written into Prometheus).
- Exit: all targets `up`, k6 metrics visible.

## Phase 3 — SLOs as code
- Sloth specs: checkout availability 99.5 % and latency (p95 < 400 ms ⇒ 95 % of
  requests under 400 ms) over 28 days → generated multi-window multi-burn-rate rules.
- Cause alerts (error-rate, latency, crashloop, CPU saturation, Redis down,
  synthetic failures) with `promtool test rules` unit tests.
- Grafana error-budget dashboard as code.
- Exit: `promtool check/test rules` pass; CI checks generated rules are fresh.

## Phase 4 — Chaos experiments + GameDay runner
- Chaos Mesh via Helm; experiments in repo: pod-kill, 300 ms cart latency,
  packet loss orders→postgres, CPU stress, DNS failure, Redis down (+ bad deploy).
- `gameday/` runner applies them one at a time, measures MTTD/MTTR.

## Phase 5 — Auto-remediation service
- Python FastAPI service receiving Alertmanager webhooks.
- Runbooks-as-code (YAML + Python actions): restart crashlooping deployment,
  scale out on saturation, fail over to Redis replica, roll back last deploy if
  errors spiked after it, cordon bad node.
- Guard rails per runbook: precondition check, max actions/hour, cooldown,
  dry-run, human approval (Slack / Telegram buttons, or local API) for risky ones,
  post-action verification loop.
- Exit: unit tests with a mocked Kubernetes API.

## Phase 6 — Incident records + postmortems
- Incidents/events/actions in PostgreSQL; renderer produces Markdown postmortem
  drafts (timeline, impact minutes, error budget used, actions) in `docs/postmortems/`.

## Phase 7 — GameDay e2e + measurements
- Run all experiments on k3d; assert alert fired → remediation ran → SLO
  recovered within N minutes. Record MTTD/MTTR in RESULTS.md.

## Phase 8 — Docs, CI, publish
- README (problem, Mermaid loop, ≤5-command quickstart, results table, trade-offs),
  ADRs, GitHub Actions (lint + unit + promtool; e2e on demand).
- Verify from a clean clone, `gh repo create`, description + topics.
