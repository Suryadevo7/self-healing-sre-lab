import datetime as dt

from ..deps import RESTART_ANNOTATION
from ..runbook import Action, Check


def _comparable(template: dict) -> dict:
    """Template minus fields that change without a real deploy (restarts, hash label)."""
    meta = dict(template.get("metadata") or {})
    annotations = {k: v for k, v in (meta.get("annotations") or {}).items() if k != RESTART_ANNOTATION}
    labels = {k: v for k, v in (meta.get("labels") or {}).items() if k != "pod-template-hash"}
    return {**template, "metadata": {"annotations": annotations, "labels": labels}}


class RollbackLastDeploy(Action):
    """Roll back a deployment whose error rate spiked right after its latest rollout."""

    name = "rollback_deployment"

    def _ratio(self, deploy: str, window: int) -> str:
        sel = f'service="{deploy}"'
        return (
            f'(sum(rate(http_server_requests_total{{{sel},code=~"5.."}}[{window}s])) or vector(0))'
            f" / sum(rate(http_server_requests_total{{{sel}}}[{window}s]))"
        )

    async def check(self, alert: dict) -> Check:
        now = dt.datetime.now(dt.UTC)
        recent = dt.timedelta(minutes=self.p.get("recent_minutes", 15))
        min_ratio = self.p.get("min_error_ratio", 0.05)
        candidates, notes = [], []
        for deploy in self.p.get("deployments", []):
            rss = await self.kube(self.deps.kube.replicasets, self.ns, deploy)
            if len(rss) < 2:
                continue
            cur, prev = rss[-1], rss[-2]
            age = now - cur["created"]
            if age > recent:
                continue
            if _comparable(cur["template"]) == _comparable(prev["template"]):
                notes.append(f"{deploy}: latest rollout was a restart, not a deploy")
                continue
            window = int(max(60, min(age.total_seconds(), 300)))
            after = await self.deps.prom.scalar(self._ratio(deploy, window), default=0.0)
            before = await self.deps.prom.scalar(
                self._ratio(deploy, 300), default=0.0, at=cur["created"].timestamp() - 30
            )
            notes.append(f"{deploy}: errors {before:.1%} before rev {cur['revision']}, {after:.1%} after")
            if after >= min_ratio and after >= 3 * before + 0.01:
                candidates.append((after, deploy, cur, prev, before))
        if not candidates:
            return Check(
                False,
                "no rollout in the last "
                f"{recent.seconds // 60}m was followed by an error spike"
                + (f" ({'; '.join(notes)})" if notes else ""),
            )
        after, deploy, cur, prev, before = max(candidates, key=lambda c: c[0])
        return Check(
            True,
            f"{deploy} errors rose {before:.1%} -> {after:.1%} after revision {cur['revision']}",
            deploy,
            {
                "from_revision": cur["revision"],
                "to_revision": prev["revision"],
                "template": prev["template"],
                "error_ratio_after": after,
                "error_ratio_before": before,
            },
        )

    async def execute(self, check: Check) -> str:
        reason = (
            f"rollback to revision {check.details['to_revision']} by remediator (error spike after deploy)"
        )
        await self.kube(
            self.deps.kube.rollback_deployment, self.ns, check.target, check.details["template"], reason
        )
        return (
            f"rolled back deployment/{check.target} revision {check.details['from_revision']} -> "
            f"{check.details['to_revision']}"
        )
