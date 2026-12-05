from ..runbook import Action, Check


class ScaleOut(Action):
    """Add replicas to a CPU-saturated deployment, bounded by max_replicas."""

    name = "scale_out"

    async def check(self, alert: dict) -> Check:
        deploy = alert.get("labels", {}).get("deployment")
        if not deploy:
            return Check(False, "alert has no deployment label")
        if deploy not in self.p.get("allowed_deployments", [deploy]):
            return Check(False, f"{deploy} is not in allowed_deployments")
        ratio = await self.deps.prom.scalar(
            f'deployment:cpu_usage_over_limit:ratio{{namespace="{self.ns}",deployment="{deploy}"}}'
        )
        threshold = self.p.get("cpu_threshold", 0.85)
        if ratio is None or ratio < threshold:
            return Check(False, f"{deploy} CPU at {ratio} of limit, below {threshold}", deploy)
        current = (await self.kube(self.deps.kube.deployment, self.ns, deploy))["replicas"]
        max_replicas = self.p.get("max_replicas", 6)
        if current >= max_replicas:
            return Check(False, f"{deploy} already at max_replicas={max_replicas}", deploy)
        desired = min(max_replicas, current + self.p.get("step", 2))
        return Check(
            True,
            f"{deploy} CPU at {ratio:.0%} of limit; scale {current} -> {desired}",
            deploy,
            {"from": current, "to": desired, "cpu_ratio": ratio},
        )

    async def execute(self, check: Check) -> str:
        await self.kube(self.deps.kube.scale_deployment, self.ns, check.target, check.details["to"])
        return f"scaled deployment/{check.target} {check.details['from']} -> {check.details['to']}"
