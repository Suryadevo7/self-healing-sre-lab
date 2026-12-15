# ADR-0003: Guard rails for automated remediation

- Status: accepted

## Context
Automation that "fixes" things can make an incident worse: restart loops, rollbacks of the wrong service,
or failovers that lose data.

## Decision
Each runbook is YAML plus one Python action. The engine applies these steps in order:
1. **Precondition check**: the action proves it is relevant. Examples: a rollout happened in the last 15
   minutes; slow pods are on one node *and* the same deployment is fast elsewhere; the replica is
   reachable and in sync.
2. **Rate guards**: `max_actions_per_hour` and `cooldown_seconds` per runbook, stored in PostgreSQL so
   they survive restarts.
3. **Dry-run** (`REMEDIATOR_DRY_RUN=true`): everything is logged and recorded, nothing is changed.
4. **Human approval** for `risk: high` (rollback, Redis failover, cordon) through Slack buttons (signed
   requests), a Telegram inline keyboard (secret header), or the token-protected local API.
5. **Verification**: after acting, poll a PromQL query (`checkout:slo_healthy:rate1m`) until it holds or
   the runbook times out. A failure is recorded and escalated.
6. A **reconciler** closes incidents whose alerts stopped firing, in case a resolve webhook was lost.

## Consequences
- In the GameDay the approval comes from the runner after 10s, which simulates an on-call click. That
  delay is part of the measured MTTR.
- Low-risk actions (restart, scale-out) run without a human. They are idempotent and bounded.
