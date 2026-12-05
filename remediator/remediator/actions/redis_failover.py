import asyncio

from ..runbook import Action, Check


class FailoverRedis(Action):
    """Promote the Redis replica and re-point the `redis` Service at it."""

    name = "failover_redis"

    async def check(self, alert: dict) -> Check:
        svc = self.p.get("service", "redis")
        primary, replica = self.p.get("primary", "a"), self.p.get("replica", "b")
        selector = await self.kube(self.deps.kube.service_selector, self.ns, svc)
        if selector.get("redis-instance") != primary:
            return Check(False, f"service/{svc} already points at instance {selector.get('redis-instance')}")
        primary_host = f"redis-{primary}.{self.ns}.svc"
        replica_host = f"redis-{replica}.{self.ns}.svc"
        if await asyncio.to_thread(self.deps.redis.ping, primary_host):
            return Check(False, f"primary {primary_host} answers PING; not failing over a live primary")
        if not await asyncio.to_thread(self.deps.redis.ping, replica_host):
            return Check(False, f"replica {replica_host} is also down; nothing to fail over to")
        role = await asyncio.to_thread(self.deps.redis.role, replica_host)
        if role not in ("slave", "replica", "master"):
            return Check(False, f"replica {replica_host} reports unexpected role {role!r}")
        return Check(
            True,
            f"primary down, replica {replica_host} healthy (role={role})",
            svc,
            {"replica_host": replica_host, "replica": replica, "selector": selector},
        )

    async def execute(self, check: Check) -> str:
        await asyncio.to_thread(self.deps.redis.promote, check.details["replica_host"])
        selector = {**check.details["selector"], "redis-instance": check.details["replica"]}
        await self.kube(self.deps.kube.patch_service_selector, self.ns, check.target, selector)
        return f"promoted {check.details['replica_host']} and pointed service/{check.target} at it"
