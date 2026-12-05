"""Runbooks-as-code: a YAML spec (triggers, guard rails, verification) bound to a Python action."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class Check:
    ok: bool
    reason: str
    target: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class Verify:
    query: str = "checkout:slo_healthy:rate1m"
    threshold: float = 1.0  # healthy when value >= threshold
    timeout_seconds: int = 600
    consecutive: int = 2


@dataclass
class RunbookSpec:
    name: str
    description: str
    action: str
    triggers: list[str]
    risk: str = "low"  # low: automatic, high: human approval
    max_actions_per_hour: int = 3
    cooldown_seconds: int = 120
    dry_run: bool = False
    params: dict[str, Any] = field(default_factory=dict)
    verify: Verify = field(default_factory=Verify)

    @property
    def requires_approval(self) -> bool:
        return self.risk == "high"

    @classmethod
    def from_dict(cls, d: dict) -> RunbookSpec:
        d = dict(d)
        d["verify"] = Verify(**d.get("verify", {}))
        return cls(**d)


def load_specs(directory: str | Path) -> list[RunbookSpec]:
    specs = [
        RunbookSpec.from_dict(yaml.safe_load(p.read_text())) for p in sorted(Path(directory).glob("*.yaml"))
    ]
    names = [s.name for s in specs]
    if len(names) != len(set(names)):
        raise ValueError(f"duplicate runbook names: {names}")
    return specs


class Action:
    """Base class for runbook actions. Subclasses implement check() and execute()."""

    name: str = ""

    def __init__(self, spec: RunbookSpec, deps):
        self.spec, self.deps, self.p = spec, deps, spec.params

    @property
    def ns(self) -> str:
        return self.deps.namespace

    async def kube(self, fn, *args):
        """Kubernetes client calls are blocking; keep them off the event loop."""
        return await asyncio.to_thread(fn, *args)

    async def check(self, alert: dict) -> Check:  # pragma: no cover - abstract
        raise NotImplementedError

    async def execute(self, check: Check) -> str:  # pragma: no cover - abstract
        raise NotImplementedError


def deployment_of_pod(pod_name: str) -> str:
    """orders-5d8f7c9b6d-x2k4p -> orders (Deployment-owned pods only)."""
    parts = pod_name.rsplit("-", 2)
    return parts[0] if len(parts) == 3 else pod_name
