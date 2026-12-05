import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from remediator.deps import Deps  # noqa: E402
from remediator.runbook import load_specs  # noqa: E402

RUNBOOK_DIR = Path(__file__).resolve().parents[1] / "runbooks"


def pod(name, node="n1", ip=None, ready=True, restarts=0, waiting=(), app=None):
    return {
        "name": name,
        "node": node,
        "ip": ip or f"10.0.0.{abs(hash(name)) % 250}",
        "labels": {"app": app or ""},
        "replicaset": None,
        "phase": "Running",
        "deleting": False,
        "ready": ready,
        "restarts": restarts,
        "waiting": list(waiting),
    }


class FakeKube:
    """In-memory stand-in for the Kubernetes API (records every write)."""

    def __init__(self):
        self.pods_by_app: dict[str, list[dict]] = {}
        self.deployments: dict[str, dict] = {}
        self.rs: dict[str, list[dict]] = {}
        self.node_list = [
            {"name": "n1", "ready": True, "unschedulable": False, "control_plane": False},
            {"name": "n2", "ready": True, "unschedulable": False, "control_plane": False},
        ]
        self.selectors = {"redis": {"app": "redis", "redis-instance": "a"}}
        self.calls: list[tuple] = []

    def pods(self, ns, selector=None):
        app = selector.split("=", 1)[1] if selector else None
        return [p for a, ps in self.pods_by_app.items() if app in (None, a) for p in ps]

    def deployment(self, ns, name):
        return self.deployments[name]

    def replicasets(self, ns, name):
        return self.rs.get(name, [])

    def nodes(self):
        return self.node_list

    def service_selector(self, ns, name):
        return dict(self.selectors[name])

    def restart_deployment(self, ns, name):
        self.calls.append(("restart", name))

    def scale_deployment(self, ns, name, replicas):
        self.calls.append(("scale", name, replicas))
        self.deployments[name]["replicas"] = replicas

    def rollback_deployment(self, ns, name, template, reason):
        self.calls.append(("rollback", name, template["metadata"]["annotations"].get("rev")))

    def patch_service_selector(self, ns, name, selector):
        self.calls.append(("selector", name, selector))
        self.selectors[name] = selector

    def cordon(self, node):
        self.calls.append(("cordon", node))

    def delete_pod(self, ns, name):
        self.calls.append(("delete", name))


class FakeProm:
    def __init__(self, values=None, default=None):
        self.values = values or {}
        self.default = default
        self.queries: list[str] = []

    async def scalar(self, expr, default=None, at=None):
        self.queries.append(expr)
        for needle, value in self.values.items():
            if needle in expr:
                return value(at) if callable(value) else value
        return default if self.default is None else self.default

    async def query(self, expr, at=None):
        v = await self.scalar(expr, at=at)
        return [] if v is None else [({}, v)]

    async def range(self, expr, start, end, step):
        n = int((end - start) // step)
        v = self.values.get("range", 1.0)
        return [(start + i * step, v(i) if callable(v) else v) for i in range(n)]


class FakeRedis:
    def __init__(self, up=("redis-b.shop.svc",), roles=None):
        self.up = set(up)
        self.roles = roles or {"redis-b.shop.svc": "slave"}
        self.promoted: list[str] = []

    def ping(self, host):
        return host in self.up

    def role(self, host):
        return self.roles.get(host)

    def promote(self, host):
        self.promoted.append(host)


class FakeProber:
    def __init__(self, rtts=None, tcp=True):
        self.rtts, self.tcp = rtts or {}, tcp

    async def http_rtt(self, ip, port=8080, path="/healthz", timeout=3.0):
        return self.rtts.get(ip, 0.01)

    async def tcp_ok(self, host, port, attempts=3, timeout=2.0):
        return self.tcp


@pytest.fixture
def specs():
    return {s.name: s for s in load_specs(RUNBOOK_DIR)}


@pytest.fixture
def deps():
    return Deps(kube=FakeKube(), prom=FakeProm(), redis=FakeRedis(), prober=FakeProber(), namespace="shop")


def ago(**kw):
    return dt.datetime.now(dt.UTC) - dt.timedelta(**kw)
