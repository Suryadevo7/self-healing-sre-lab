"""Alert -> incident -> runbook (precondition, guards, approval) -> action -> verification."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from collections import defaultdict

from prometheus_client import Counter, Histogram

from .actions import ACTIONS
from .guards import check_guards
from .runbook import Check, RunbookSpec
from .store import now

log = logging.getLogger("engine")
ALERTS = Counter(
    "remediation_alerts_received_total", "Alerts received from Alertmanager", ["alertname", "status"]
)
ACTIONS_TOTAL = Counter("remediation_actions_total", "Runbook outcomes", ["runbook", "outcome"])
APPROVAL_WAIT = Histogram(
    "remediation_approval_wait_seconds",
    "Time from approval request to decision",
    buckets=(5, 15, 30, 60, 120, 300, 600, 1800),
)
VERIFY_TIME = Histogram(
    "remediation_verify_seconds",
    "Time from action to verified recovery",
    buckets=(15, 30, 60, 120, 180, 300, 600),
)

IN_FLIGHT = ("awaiting_approval", "approved", "executed")
CHECKOUT = 'loadgen_requests_total{step="checkout"'


def parse_ts(value: str | None) -> dt.datetime | None:
    """Alertmanager timestamps carry nanoseconds; datetime wants at most microseconds."""
    if not value or value.startswith("0001-"):
        return None
    value = value.replace("Z", "+00:00")
    if "." in value:
        head, rest = value.split(".", 1)
        frac, tz = (
            rest[: rest.index("+")] if "+" in rest else rest,
            rest[rest.index("+") :] if "+" in rest else "",
        )
        value = f"{head}.{frac[:6]}{tz}"
    return dt.datetime.fromisoformat(value)


class Engine:
    def __init__(
        self,
        specs: list[RunbookSpec],
        deps,
        store,
        notifier,
        *,
        global_dry_run: bool = False,
        approval_timeout: float = 900,
        verify_poll: float = 10,
        close_after: float = 60,
    ):
        self.specs, self.deps, self.store, self.notifier = specs, deps, store, notifier
        self.global_dry_run = global_dry_run
        self.approval_timeout, self.verify_poll, self.close_after = approval_timeout, verify_poll, close_after
        self.locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.firing: dict[int, set[str]] = defaultdict(set)
        self.last_reason: dict[tuple[int, str], str] = {}
        self.pending: dict[int, tuple[RunbookSpec, object, Check, dict]] = {}
        self.tasks: set[asyncio.Task] = set()

    # ---- plumbing ---------------------------------------------------------------------
    def _spawn(self, coro) -> asyncio.Task:
        task = asyncio.get_running_loop().create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    async def drain(self) -> None:
        """Wait for background work (tests and graceful shutdown)."""
        while self.tasks:
            await asyncio.gather(*list(self.tasks), return_exceptions=True)

    def _event(
        self,
        incident_id: int,
        kind: str,
        message: str,
        data: dict | None = None,
        at: dt.datetime | None = None,
    ) -> None:
        log.info(message, extra={"fields": {"incident": incident_id, "kind": kind, **(data or {})}})
        self.store.add_event(incident_id, kind, message, data or {}, at)

    # ---- entry point --------------------------------------------------------------------
    async def handle_webhook(self, payload: dict) -> None:
        for alert in payload.get("alerts", []):
            await self.handle_alert(alert)

    async def handle_alert(self, alert: dict) -> None:
        labels = alert.get("labels", {})
        name, status = labels.get("alertname", "unknown"), alert.get("status", "firing")
        fingerprint = alert.get("fingerprint") or f"{name}:{sorted(labels.items())}"
        ALERTS.labels(name, status).inc()
        ns = self.deps.namespace
        incident = self.store.get_open_incident(ns)

        if status == "resolved":
            if incident and fingerprint in self.firing[incident["id"]]:
                self.firing[incident["id"]].discard(fingerprint)
                self._event(
                    incident["id"],
                    "alert_resolved",
                    f"{name} resolved",
                    {"labels": labels},
                    parse_ts(alert.get("endsAt")) or now(),
                )
                if not self.firing[incident["id"]]:
                    self._spawn(self._close_when_quiet(incident["id"]))
            return

        started = parse_ts(alert.get("startsAt")) or now()
        if incident is None:
            summary = alert.get("annotations", {}).get("summary", "")
            incident_id = self.store.open_incident(ns, f"{name}: {summary}".strip(": "), started)
            self._event(incident_id, "incident_opened", f"incident opened by {name}", {}, started)
        else:
            incident_id = incident["id"]
        if fingerprint not in self.firing[incident_id]:
            self.firing[incident_id].add(fingerprint)
            self._event(
                incident_id,
                "alert_fired",
                f"{name} firing: {alert.get('annotations', {}).get('summary', '')}",
                {"labels": labels},
                started,
            )
        for spec in self.specs:
            if name in spec.triggers:
                await self.run_runbook(spec, alert, incident_id)

    # ---- runbooks -----------------------------------------------------------------------
    async def run_runbook(self, spec: RunbookSpec, alert: dict, incident_id: int) -> None:
        async with self.locks[spec.name]:
            busy = [
                a
                for a in self.store.list_actions()
                if a["runbook"] == spec.name and a["incident_id"] == incident_id and a["status"] in IN_FLIGHT
            ]
            if busy:
                return
            action = ACTIONS[spec.action](spec, self.deps)
            try:
                check = await action.check(alert)
            except Exception as exc:  # a broken precondition must never turn into an action
                log.exception("precondition crashed")
                check = Check(False, f"precondition error: {exc!r}")
            if not check.ok:
                self._note_once(
                    incident_id, spec.name, "precondition_failed", f"{spec.name}: declined - {check.reason}"
                )
                ACTIONS_TOTAL.labels(spec.name, "declined").inc()
                return
            at = now()
            guard = check_guards(self.store, spec, check.target, at)
            base = {
                "incident_id": incident_id,
                "runbook": spec.name,
                "target": check.target,
                "reason": check.reason,
                "requires_approval": spec.requires_approval,
                "details": _jsonable(check.details),
            }
            if not guard.allowed:
                self._note_once(
                    incident_id, spec.name, "guard_blocked", f"{spec.name}: blocked - {guard.reason}"
                )
                ACTIONS_TOTAL.labels(spec.name, "blocked").inc()
                return
            if self.global_dry_run or spec.dry_run:
                aid = self.store.create_action(**base, status="dry_run", dry_run=True, created_at=at)
                self._event(
                    incident_id,
                    "dry_run",
                    f"{spec.name}: DRY RUN, would act on {check.target} " f"({check.reason})",
                    {"action_id": aid},
                )
                ACTIONS_TOTAL.labels(spec.name, "dry_run").inc()
                return
            self._event(
                incident_id, "precondition_passed", f"{spec.name}: precondition passed - {check.reason}"
            )
            if spec.requires_approval:
                aid = self.store.create_action(**base, status="awaiting_approval", created_at=at)
                self.pending[aid] = (spec, action, check, alert)
                self._event(
                    incident_id,
                    "approval_requested",
                    f"{spec.name}: human approval requested for {check.target}",
                    {"action_id": aid},
                )
                ACTIONS_TOTAL.labels(spec.name, "approval_requested").inc()
                try:
                    await self.notifier.request(self.store.get_action(aid))
                except Exception as exc:
                    log.error("approval notification failed", extra={"fields": {"error": repr(exc)}})
                self._spawn(self._expire(aid))
                return
            aid = self.store.create_action(
                **base, status="approved", approved_by="auto (low risk)", created_at=at
            )
            await self._execute(aid, spec, action, check)

    def _note_once(self, incident_id: int, runbook: str, kind: str, message: str) -> None:
        key = (incident_id, runbook)
        if self.last_reason.get(key) != message:
            self.last_reason[key] = message
            self._event(incident_id, kind, message)

    async def _execute(self, aid: int, spec: RunbookSpec, action, check: Check) -> None:
        incident_id = self.store.get_action(aid)["incident_id"]
        try:
            result = await action.execute(check)
        except Exception as exc:
            log.exception("action failed")
            self.store.update_action(aid, status="failed", result=repr(exc), executed_at=now())
            self._event(incident_id, "action_failed", f"{spec.name}: FAILED - {exc!r}", {"action_id": aid})
            ACTIONS_TOTAL.labels(spec.name, "failed").inc()
            return
        self.store.update_action(aid, status="executed", result=result, executed_at=now())
        self._event(incident_id, "action_executed", f"{spec.name}: {result}", {"action_id": aid})
        ACTIONS_TOTAL.labels(spec.name, "executed").inc()
        self._spawn(self._verify(aid, spec))

    async def decide(self, aid: int, approve: bool, approver: str) -> dict:
        row = self.store.get_action(aid)
        if row is None or row["status"] != "awaiting_approval" or aid not in self.pending:
            raise LookupError(f"action {aid} is not awaiting approval")
        spec, action, _, alert = self.pending.pop(aid)
        decided = now()
        APPROVAL_WAIT.observe((decided - row["created_at"]).total_seconds())
        if not approve:
            self.store.update_action(aid, status="rejected", approved_by=approver, decided_at=decided)
            self._event(row["incident_id"], "approval_rejected", f"{spec.name}: rejected by {approver}")
            ACTIONS_TOTAL.labels(spec.name, "rejected").inc()
            return self.store.get_action(aid)
        self.store.update_action(aid, status="approved", approved_by=approver, decided_at=decided)
        self._event(row["incident_id"], "approval_granted", f"{spec.name}: approved by {approver}")
        # The world may have changed while waiting for a human: re-check before acting.
        check = await action.check(alert)
        if not check.ok:
            self.store.update_action(
                aid, status="aborted", result=f"precondition no longer holds: {check.reason}"
            )
            self._event(
                row["incident_id"], "action_aborted", f"{spec.name}: aborted after approval - {check.reason}"
            )
            ACTIONS_TOTAL.labels(spec.name, "aborted").inc()
            return self.store.get_action(aid)
        await self._execute(aid, spec, action, check)
        return self.store.get_action(aid)

    async def _expire(self, aid: int) -> None:
        await asyncio.sleep(self.approval_timeout)
        row = self.store.get_action(aid)
        if row and row["status"] == "awaiting_approval":
            self.pending.pop(aid, None)
            self.store.update_action(aid, status="expired", decided_at=now())
            self._event(
                row["incident_id"], "approval_expired", f"{row['runbook']}: approval expired, escalate"
            )
            ACTIONS_TOTAL.labels(row["runbook"], "expired").inc()

    async def _verify(self, aid: int, spec: RunbookSpec) -> None:
        v, row = spec.verify, self.store.get_action(aid)
        start = asyncio.get_running_loop().time()
        streak = 0
        while asyncio.get_running_loop().time() - start < v.timeout_seconds:
            try:
                value = await self.deps.prom.scalar(v.query)
            except Exception:
                value = None
            streak = streak + 1 if value is not None and value >= v.threshold else 0
            if streak >= v.consecutive:
                elapsed = asyncio.get_running_loop().time() - start
                VERIFY_TIME.observe(elapsed)
                self.store.update_action(aid, status="verified", verified_at=now())
                self._event(
                    row["incident_id"],
                    "verified",
                    f"{spec.name}: verified, `{v.query}` healthy " f"{elapsed:.0f}s after the action",
                )
                ACTIONS_TOTAL.labels(spec.name, "verified").inc()
                return
            await asyncio.sleep(self.verify_poll)
        self.store.update_action(aid, status="verification_failed")
        self._event(
            row["incident_id"],
            "verification_failed",
            f"{spec.name}: NOT verified within {v.timeout_seconds}s, escalating to a human",
        )
        ACTIONS_TOTAL.labels(spec.name, "verification_failed").inc()

    # ---- incident close-out -------------------------------------------------------------
    async def reconcile_forever(self, interval: float = 30) -> None:
        """Safety net for missed 'resolved' webhooks or a restart (in-memory firing sets are lost)."""
        while True:
            await asyncio.sleep(interval)
            try:
                await self.reconcile()
            except Exception as exc:
                log.error("reconcile failed", extra={"fields": {"error": repr(exc)}})

    async def reconcile(self) -> None:
        incident = self.store.get_open_incident(self.deps.namespace)
        if incident is None:
            return
        firing = await self.deps.prom.query('ALERTS{alertstate="firing",team="shop",severity!="ticket"}')
        quiet_for = (now() - incident["opened_at"]).total_seconds()
        if not firing and quiet_for > self.close_after:
            self.firing[incident["id"]].clear()
            await self._close_when_quiet(incident["id"], wait=False)

    async def _close_when_quiet(self, incident_id: int, wait: bool = True) -> None:
        if wait:
            await asyncio.sleep(self.close_after)
        if self.firing[incident_id]:
            return
        busy = [
            a
            for a in self.store.list_actions()
            if a["incident_id"] == incident_id and a["status"] in IN_FLIGHT
        ]
        if busy:
            if wait:
                self._spawn(self._close_when_quiet(incident_id))
            return
        incident = self.store.get_incident(incident_id)
        if incident is None or incident["status"] != "open":
            return
        resolved = now()
        impact, budget = await self.measure_impact(incident["opened_at"], resolved)
        actions = [
            {"runbook": a["runbook"], "status": a["status"], "target": a["target"]}
            for a in incident["actions"]
        ]
        self.store.close_incident(incident_id, resolved, impact, budget, {"actions": actions})
        self._event(
            incident_id,
            "incident_resolved",
            f"incident resolved: {impact:.1f} impact minutes, availability budget used "
            f"{budget.get('availability', 0):.2%}, latency budget used {budget.get('latency', 0):.2%}",
        )

    async def measure_impact(self, opened: dt.datetime, resolved: dt.datetime) -> tuple[float, dict]:
        """Impact minutes = minutes the 1m SLI missed a target; budget = share of the 28d budget burned."""
        start = opened - dt.timedelta(minutes=5)  # alerts lag the impact
        window = max(60, int((resolved - start).total_seconds()))
        prom, step = self.deps.prom, 15
        try:
            points = await prom.range(
                "checkout:slo_healthy:rate1m", start.timestamp(), resolved.timestamp(), step
            )
            impact = sum(step for _, v in points if v < 1) / 60
            total = await prom.scalar(f"sum(increase({CHECKOUT}}}[{window}s]))", default=0.0)
            bad = await prom.scalar(
                f'sum(increase({CHECKOUT},code=~"5..|transport"}}[{window}s]))', default=0.0
            )
            slow = await prom.scalar(
                f'sum(increase(loadgen_request_duration_seconds_count{{step="checkout"}}[{window}s])) - '
                f'sum(increase(loadgen_request_duration_seconds_bucket{{step="checkout",le="0.4"}}[{window}s]))',
                default=0.0,
            )
        except Exception as exc:
            log.error("impact measurement failed", extra={"fields": {"error": repr(exc)}})
            return 0.0, {}
        period_requests = (total / window) * 28 * 86400 if total else 0
        return round(impact, 2), {
            "availability": round(bad / (0.005 * period_requests), 5) if period_requests else 0.0,
            "latency": round(slow / (0.05 * period_requests), 5) if period_requests else 0.0,
            "bad_requests": round(bad),
            "slow_requests": round(slow),
            "requests": round(total),
            "window_seconds": window,
        }


def _jsonable(d: dict) -> dict:
    return {k: v for k, v in d.items() if k != "template"}
