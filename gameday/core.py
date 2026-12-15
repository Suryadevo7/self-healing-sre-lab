"""Pure GameDay logic: timelines, MTTD/MTTR and assertions (unit-tested, no I/O)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class Timeline:
    """Everything observed during one experiment, in seconds since fault injection (t=0)."""

    alerts: dict[str, float] = field(default_factory=dict)  # alertname -> first seen firing
    health: list[tuple[float, float]] = field(default_factory=list)  # (t, checkout:slo_healthy:rate1m)
    actions: list[dict] = field(default_factory=list)
    approvals: list[dict] = field(default_factory=list)
    fault_removed_at: float | None = None

    def saw_alert(self, name: str, t: float) -> None:
        self.alerts.setdefault(name, t)

    def record_health(self, t: float, value: float | None) -> None:
        if value is not None:
            self.health.append((t, value))

    @property
    def impact_start(self) -> float | None:
        return next((t for t, v in self.health if v < 1), None)

    def recovered_at(self, consecutive: int = 2) -> float | None:
        """First t after impact began from which the SLI stayed healthy for `consecutive` samples."""
        start = self.impact_start
        if start is None:
            return None
        streak, first = 0, None
        for t, v in self.health:
            if t < start:
                continue
            if v >= 1:
                streak += 1
                first = t if streak == 1 else first
                if streak >= consecutive:
                    return first
            else:
                streak, first = 0, None
        return None


@dataclass
class Result:
    name: str
    variant: str
    expect_runbook: str
    max_minutes: float
    mttd_s: float | None
    first_alert: str | None
    expected_alert_s: float | None
    impact_start_s: float | None
    mttr_s: float | None
    time_to_action_s: float | None
    fault_removed_s: float | None
    actions: list[dict]
    alerts: dict[str, float]
    checks: dict[str, bool]

    @property
    def passed(self) -> bool:
        return all(self.checks.values())

    def to_dict(self) -> dict:
        return {**asdict(self), "passed": self.passed}


def evaluate(
    name: str, variant: str, expect_alerts: list[str], expect_runbook: str, max_minutes: float, tl: Timeline
) -> Result:
    first = min(tl.alerts.items(), key=lambda kv: kv[1]) if tl.alerts else (None, None)
    expected_seen = [tl.alerts[a] for a in expect_alerts if a in tl.alerts]
    executed = [a for a in tl.actions if a.get("executed_at_s") is not None]
    mine = [a for a in executed if a["runbook"] == expect_runbook]
    recovered = tl.recovered_at()
    deadline = max_minutes * 60
    if expect_runbook == "none":
        remediation_ok = not executed  # nothing should have been touched
    else:
        remediation_ok = any(a["status"] in ("verified", "executed") for a in mine)
    impacted = tl.impact_start is not None
    # An empty expect_alerts is a negative control: the fault is one the platform should absorb
    # (e.g. Kubernetes replacing killed pods) and nobody should be paged for it.
    alert_check = ("alert_fired", bool(expected_seen)) if expect_alerts else ("no_alert", not tl.alerts)
    checks = {
        alert_check[0]: alert_check[1],
        "remediation_as_expected": remediation_ok,
        # No SLO impact at all also counts as "recovered within N minutes".
        "slo_recovered_within_n": (not impacted) or (recovered is not None and recovered <= deadline),
    }
    return Result(
        name=name,
        variant=variant,
        expect_runbook=expect_runbook,
        max_minutes=max_minutes,
        mttd_s=first[1],
        first_alert=first[0],
        expected_alert_s=min(expected_seen) if expected_seen else None,
        impact_start_s=tl.impact_start,
        mttr_s=recovered if impacted else 0.0,
        time_to_action_s=min((a["executed_at_s"] for a in mine), default=None),
        fault_removed_s=tl.fault_removed_at,
        actions=tl.actions,
        alerts=tl.alerts,
        checks=checks,
    )


def fmt_seconds(v: float | None) -> str:
    if v is None:
        return "—"
    v = int(round(v))
    return f"{v // 60}m {v % 60:02d}s" if v >= 60 else f"{v}s"


def results_table(results: list[dict]) -> str:
    rows = [
        "| Experiment | Fault variant | First alert | MTTD | Runbook (expected → outcome) | Time to action "
        "| MTTR (SLO restored) | Fault removed at | Pass |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        acts = [a for a in r["actions"] if a.get("executed_at_s") is not None]
        outcome = ", ".join(f"{a['runbook']}: {a['status']}" for a in acts) or "no action"
        rows.append(
            f"| {r['name']} | {r['variant']} | {r['first_alert'] or '—'} | {fmt_seconds(r['mttd_s'])} "
            f"| {r['expect_runbook']} → {outcome} | {fmt_seconds(r['time_to_action_s'])} "
            f"| {fmt_seconds(r['mttr_s']) if r['impact_start_s'] is not None else 'no SLO impact'} "
            f"| {fmt_seconds(r['fault_removed_s'])} | {'✅' if r['passed'] else '❌'} |"
        )
    return "\n".join(rows)
