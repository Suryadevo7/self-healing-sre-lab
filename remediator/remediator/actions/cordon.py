import asyncio

from ..runbook import Action, Check


class CordonBadNode(Action):
    """Cordon a node whose pods are slow while the same services are fast elsewhere, then move them."""

    name = "cordon_node"

    async def check(self, alert: dict) -> Check:
        threshold = self.p.get("slow_rtt_seconds", 0.25)
        pods = []
        for deploy in self.p.get("probe_deployments", []):
            pods += [
                {**p, "deployment": deploy}
                for p in await self.kube(self.deps.kube.pods, self.ns, f"app={deploy}")
                if p["ip"] and p["ready"] and not p["deleting"]
            ]
        rtts = await asyncio.gather(*(self.deps.prober.http_rtt(p["ip"]) for p in pods))
        for p, rtt in zip(pods, rtts, strict=True):
            p["rtt"] = rtt
        slow = [p for p in pods if p["rtt"] is not None and p["rtt"] > threshold]
        if not slow:
            return Check(False, f"all {len(pods)} probed pods answer in < {threshold * 1000:.0f}ms")
        nodes = {p["node"] for p in slow}
        if len(nodes) > 1:
            return Check(False, f"slow pods span {len(nodes)} nodes; not a single bad node")
        node = nodes.pop()
        for deploy in {p["deployment"] for p in slow}:
            healthy_elsewhere = [
                p
                for p in pods
                if p["deployment"] == deploy
                and p["node"] != node
                and p["rtt"] is not None
                and p["rtt"] <= threshold
            ]
            if not healthy_elsewhere:
                return Check(False, f"{deploy} is slow on every node; a service problem, not a node problem")
        all_nodes = await self.kube(self.deps.kube.nodes)
        info = next((n for n in all_nodes if n["name"] == node), None)
        if info is None or info["unschedulable"]:
            return Check(False, f"node {node} is unknown or already cordoned")
        if info["control_plane"] and self.p.get("protect_control_plane", True):
            return Check(False, f"{node} is a control-plane node and protect_control_plane is set")
        spare = [n for n in all_nodes if n["name"] != node and n["ready"] and not n["unschedulable"]]
        if not spare:
            return Check(False, "no other ready, schedulable node to move pods to")
        evidence = {p["name"]: round(p["rtt"] * 1000) for p in pods if p["rtt"] is not None}
        return Check(
            True,
            f"{len(slow)} pod(s) on {node} answer in >{threshold * 1000:.0f}ms while the same "
            f"services are fast on other nodes",
            node,
            {"slow_pods": [p["name"] for p in slow], "rtt_ms": evidence},
        )

    async def execute(self, check: Check) -> str:
        await self.kube(self.deps.kube.cordon, check.target)
        for pod in check.details["slow_pods"]:
            await self.kube(self.deps.kube.delete_pod, self.ns, pod)
        return f"cordoned {check.target} and rescheduled {', '.join(check.details['slow_pods'])}"
