# ADR-0004: Keep the `orders` liveness probe coupled to PostgreSQL (deliberate anti-pattern)

- Status: accepted, for the lab only

## Context
A liveness probe that checks a dependency is a known anti-pattern. A database outage turns into a
CrashLoopBackOff of every client, and the restarts add load on top of the outage.

## Decision
`orders` keeps the dependency check in its liveness probe and exits if the DB is unreachable at startup.
The packet-loss experiment therefore produces a real `PodCrashLooping`, and the restart runbook shows
both what it can fix (stuck connections) and where it stops (guard rails, max 3 per hour).

## Consequences
- Do not copy this into production: use readiness for dependencies, and liveness only for "this process is
  wedged".
