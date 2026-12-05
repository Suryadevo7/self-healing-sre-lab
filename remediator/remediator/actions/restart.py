from ..runbook import Action, Check, deployment_of_pod


class RestartCrashlooping(Action):
    """Rollout-restart a deployment stuck in CrashLoopBackOff once its dependency is healthy again.

    Restarting while the dependency is still down only adds churn, so the precondition
    probes it first. A fresh rollout skips kubelet's exponential back-off (up to 5 min).
    """

    name = "restart_deployment"

    async def check(self, alert: dict) -> Check:
        labels = alert.get("labels", {})
        pod = labels.get("pod")
        if not pod:
            return Check(False, "alert has no pod label")
        deploy = deployment_of_pod(pod)
        if deploy in self.p.get("never_restart", []):
            return Check(False, f"{deploy} is on the never_restart list")
        pods = await self.kube(self.deps.kube.pods, self.ns, f"app={deploy}")
        looping = [
            p
            for p in pods
            if "CrashLoopBackOff" in p["waiting"] and p["restarts"] >= self.p.get("min_restarts", 2)
        ]
        if not looping:
            return Check(
                False, f"no {deploy} pod is crashlooping with >= {self.p.get('min_restarts', 2)} restarts"
            )
        dep = self.p.get("dependencies", {}).get(deploy)
        if dep:
            host, port = dep.rsplit(":", 1)
            if not await self.deps.prober.tcp_ok(host, int(port)):
                return Check(
                    False, f"dependency {dep} still unreachable; restart would only add churn", deploy
                )
        return Check(
            True,
            f"{len(looping)}/{len(pods)} {deploy} pods crashlooping, dependencies healthy",
            deploy,
            {"looping": [p["name"] for p in looping]},
        )

    async def execute(self, check: Check) -> str:
        await self.kube(self.deps.kube.restart_deployment, self.ns, check.target)
        return f"rollout restart of deployment/{check.target}"
