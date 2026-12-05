"""Guard rails evaluated before any action runs."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from .runbook import RunbookSpec

# Statuses that count as "the remediator did (or will) touch the system".
COUNTED = ("executed", "awaiting_approval", "approved", "verified", "verification_failed", "failed")


@dataclass
class GuardResult:
    allowed: bool
    reason: str


def check_guards(store, spec: RunbookSpec, target: str, at: dt.datetime) -> GuardResult:
    done = store.count_actions(spec.name, at - dt.timedelta(hours=1), COUNTED)
    if done >= spec.max_actions_per_hour:
        return GuardResult(
            False, f"rate limited: {done}/{spec.max_actions_per_hour} actions in the last hour"
        )
    last = store.last_action(spec.name, target, COUNTED)
    if last is not None:
        age = (at - last["created_at"]).total_seconds()
        if age < spec.cooldown_seconds:
            return GuardResult(
                False, f"cooldown: last action on {target} {age:.0f}s ago (< {spec.cooldown_seconds}s)"
            )
    return GuardResult(True, "within limits")
