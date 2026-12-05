"""Adapters to the outside world. Runbooks only talk to these, so tests can swap in fakes."""

from __future__ import annotations

import asyncio
import datetime as dt
import socket
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

RESTART_ANNOTATION = "kubectl.kubernetes.io/restartedAt"


class Kube:
    """Thin, dict-returning wrapper over the official Kubernetes client."""

    def __init__(self, core=None, apps=None):
        if core is None or apps is None:
            from kubernetes import client, config

            try:
                config.load_incluster_config()
            except config.ConfigException:
                config.load_kube_config()
            core, apps = client.CoreV1Api(), client.AppsV1Api()
        self.core, self.apps = core, apps

    # ---- reads -------------------------------------------------------------------------
    def pods(self, ns: str, selector: str | None = None) -> list[dict]:
        out = []
        for p in self.core.list_namespaced_pod(ns, label_selector=selector).items:
            statuses = p.status.container_statuses or []
            owner = next(
                (o.name for o in (p.metadata.owner_references or []) if o.kind == "ReplicaSet"), None
            )
            out.append(
                {
                    "name": p.metadata.name,
                    "node": p.spec.node_name,
                    "ip": p.status.pod_ip,
                    "labels": p.metadata.labels or {},
                    "replicaset": owner,
                    "phase": p.status.phase,
                    "deleting": p.metadata.deletion_timestamp is not None,
                    "ready": bool(statuses) and all(s.ready for s in statuses),
                    "restarts": sum(s.restart_count for s in statuses),
                    "waiting": [s.state.waiting.reason for s in statuses if s.state and s.state.waiting],
                }
            )
        return out

    def deployment(self, ns: str, name: str) -> dict:
        d = self.apps.read_namespaced_deployment(name, ns)
        return {
            "name": name,
            "replicas": d.spec.replicas,
            "selector": d.spec.selector.match_labels or {},
            "annotations": d.metadata.annotations or {},
            "revision": (d.metadata.annotations or {}).get("deployment.kubernetes.io/revision"),
        }

    def replicasets(self, ns: str, deployment: str) -> list[dict]:
        out = []
        for rs in self.apps.list_namespaced_replica_set(ns).items:
            owners = rs.metadata.owner_references or []
            if not any(o.kind == "Deployment" and o.name == deployment for o in owners):
                continue
            out.append(
                {
                    "name": rs.metadata.name,
                    "revision": int(
                        (rs.metadata.annotations or {}).get("deployment.kubernetes.io/revision", 0)
                    ),
                    "created": rs.metadata.creation_timestamp,
                    "template": self.apps.api_client.sanitize_for_serialization(rs.spec.template),
                }
            )
        return sorted(out, key=lambda r: r["revision"])

    def nodes(self) -> list[dict]:
        out = []
        for n in self.core.list_node().items:
            conds = {c.type: c.status for c in (n.status.conditions or [])}
            labels = n.metadata.labels or {}
            out.append(
                {
                    "name": n.metadata.name,
                    "ready": conds.get("Ready") == "True",
                    "unschedulable": bool(n.spec.unschedulable),
                    "control_plane": "node-role.kubernetes.io/control-plane" in labels,
                }
            )
        return out

    def service_selector(self, ns: str, name: str) -> dict:
        return dict(self.core.read_namespaced_service(name, ns).spec.selector or {})

    # ---- writes ------------------------------------------------------------------------
    def restart_deployment(self, ns: str, name: str) -> None:
        now = dt.datetime.now(dt.UTC).isoformat()
        body = {"spec": {"template": {"metadata": {"annotations": {RESTART_ANNOTATION: now}}}}}
        self.apps.patch_namespaced_deployment(name, ns, body)

    def scale_deployment(self, ns: str, name: str, replicas: int) -> None:
        self.apps.patch_namespaced_deployment_scale(name, ns, {"spec": {"replicas": replicas}})

    def rollback_deployment(self, ns: str, name: str, template: dict, reason: str) -> None:
        template = {**template, "metadata": {**template.get("metadata", {})}}
        labels = dict(template["metadata"].get("labels", {}))
        labels.pop("pod-template-hash", None)
        template["metadata"]["labels"] = labels
        body = {
            "metadata": {"annotations": {"kubernetes.io/change-cause": reason}},
            "spec": {"template": template},
        }
        self.apps.replace_namespaced_deployment(name, ns, self._merged_deployment(ns, name, body))

    def _merged_deployment(self, ns: str, name: str, body: dict):
        current = self.apps.read_namespaced_deployment(name, ns)
        current.spec.template = body["spec"]["template"]
        current.metadata.annotations = {
            **(current.metadata.annotations or {}),
            **body["metadata"]["annotations"],
        }
        return current

    def patch_service_selector(self, ns: str, name: str, selector: dict) -> None:
        self.core.patch_namespaced_service(name, ns, {"spec": {"selector": selector}})

    def cordon(self, node: str) -> None:
        self.core.patch_node(node, {"spec": {"unschedulable": True}})

    def delete_pod(self, ns: str, name: str) -> None:
        self.core.delete_namespaced_pod(name, ns, grace_period_seconds=5)


class Prom:
    def __init__(self, url: str, client: httpx.AsyncClient | None = None):
        self.url = url.rstrip("/")
        self.client = client or httpx.AsyncClient(timeout=10)

    async def query(self, expr: str, at: float | None = None) -> list[tuple[dict, float]]:
        params: dict[str, Any] = {"query": expr}
        if at is not None:
            params["time"] = at
        r = await self.client.get(f"{self.url}/api/v1/query", params=params)
        r.raise_for_status()
        return [(s["metric"], float(s["value"][1])) for s in r.json()["data"]["result"]]

    async def scalar(self, expr: str, default: float | None = None, at: float | None = None) -> float | None:
        res = await self.query(expr, at)
        return res[0][1] if res else default

    async def range(self, expr: str, start: float, end: float, step: float) -> list[tuple[float, float]]:
        r = await self.client.get(
            f"{self.url}/api/v1/query_range", params={"query": expr, "start": start, "end": end, "step": step}
        )
        r.raise_for_status()
        result = r.json()["data"]["result"]
        return [(float(t), float(v)) for t, v in result[0]["values"]] if result else []


class RedisOps:
    def __init__(self, timeout: float = 1.0):
        self.timeout = timeout

    def _client(self, host: str):
        import redis

        return redis.Redis(
            host=host, port=6379, socket_timeout=self.timeout, socket_connect_timeout=self.timeout
        )

    def ping(self, host: str) -> bool:
        try:
            return bool(self._client(host).ping())
        except Exception:
            return False

    def role(self, host: str) -> str | None:
        try:
            return self._client(host).info("replication").get("role")
        except Exception:
            return None

    def promote(self, host: str) -> None:
        self._client(host).execute_command("REPLICAOF", "NO", "ONE")


class Prober:
    async def http_rtt(
        self, ip: str, port: int = 8080, path: str = "/healthz", timeout: float = 3.0
    ) -> float | None:
        """Median of 3 request round-trips in seconds, None if unreachable."""
        samples = []
        async with httpx.AsyncClient(timeout=timeout) as c:
            for _ in range(3):
                start = time.perf_counter()
                try:
                    await c.get(f"http://{ip}:{port}{path}")
                except httpx.HTTPError:
                    return None
                samples.append(time.perf_counter() - start)
        return sorted(samples)[1]

    async def tcp_ok(self, host: str, port: int, attempts: int = 3, timeout: float = 2.0) -> bool:
        def once() -> bool:
            try:
                with socket.create_connection((host, port), timeout=timeout):
                    return True
            except OSError:
                return False

        for _ in range(attempts):
            if not await asyncio.to_thread(once):
                return False
        return True


@dataclass
class Deps:
    kube: Any
    prom: Any
    redis: Any = field(default_factory=RedisOps)
    prober: Any = field(default_factory=Prober)
    namespace: str = "shop"
