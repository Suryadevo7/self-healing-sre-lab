"""Orders service backed by PostgreSQL.

Deliberate, realistic flaw (see docs/adr/0004): liveness checks the database, so a
flaky network to Postgres turns into container restarts and CrashLoopBackOff that
outlives the network fault. That is what the restart runbook exists to clean up.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import uuid
from contextlib import asynccontextmanager
from typing import Protocol

from fastapi import FastAPI, HTTPException
from prometheus_client import Counter
from pydantic import BaseModel

from .common import instrument, setup_tracing

log = logging.getLogger("orders")
DB_ERRORS = Counter("orders_db_errors_total", "Failed database operations", ["op"])
SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
  id UUID PRIMARY KEY,
  user_id TEXT NOT NULL,
  items JSONB NOT NULL,
  total NUMERIC(12,2) NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
)"""


class Repo(Protocol):
    async def ping(self) -> None: ...
    async def insert(self, order_id: str, user: str, items: list, total: float) -> None: ...
    async def get(self, order_id: str) -> dict | None: ...
    async def close(self) -> None: ...


class PgRepo:
    def __init__(self, pool):
        self.pool = pool

    @classmethod
    async def connect(cls, dsn: str, timeout: float = 3.0) -> PgRepo:
        import asyncpg

        pool = await asyncpg.create_pool(dsn, min_size=1, max_size=10, timeout=timeout, command_timeout=2.0)
        async with pool.acquire() as conn:
            await conn.execute(SCHEMA)
        return cls(pool)

    async def ping(self) -> None:
        async with self.pool.acquire(timeout=1.0) as conn:
            await conn.fetchval("SELECT 1", timeout=1.0)

    async def insert(self, order_id, user, items, total) -> None:
        async with self.pool.acquire(timeout=2.0) as conn:
            await conn.execute(
                "INSERT INTO orders (id, user_id, items, total) VALUES ($1, $2, $3::jsonb, $4)",
                uuid.UUID(order_id),
                user,
                json.dumps(items),
                total,
            )

    async def get(self, order_id) -> dict | None:
        async with self.pool.acquire(timeout=2.0) as conn:
            row = await conn.fetchrow(
                "SELECT id, user_id, total FROM orders WHERE id = $1", uuid.UUID(order_id)
            )
        return (
            None
            if row is None
            else {"id": str(row["id"]), "user": row["user_id"], "total": float(row["total"])}
        )

    async def close(self) -> None:
        await self.pool.close()


async def connect_with_retry(dsn: str, wait_seconds: float | None = None, connect=None) -> Repo:
    """Retry briefly (covers normal start-up ordering), then exit so kubelet restarts us with backoff."""
    wait_seconds = float(os.getenv("STARTUP_DB_WAIT_SECONDS", "10")) if wait_seconds is None else wait_seconds
    connect = connect or PgRepo.connect
    loop = asyncio.get_running_loop()
    deadline = loop.time() + wait_seconds
    while True:
        try:
            return await connect(dsn)
        except Exception as exc:
            if loop.time() >= deadline:
                log.error("cannot reach database at startup, exiting", extra={"fields": {"error": repr(exc)}})
                sys.exit(1)
            await asyncio.sleep(1)


class NewOrder(BaseModel):
    user: str
    items: list[dict]
    total: float


def create_app(repo: Repo | None = None) -> FastAPI:
    state: dict = {"repo": repo}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if state["repo"] is None:
            state["repo"] = await connect_with_retry(os.environ["DATABASE_URL"])
        yield
        await state["repo"].close()

    app = FastAPI(title="orders", lifespan=lifespan)
    instrument(app, "orders")
    setup_tracing(app, "orders")

    async def guarded(op: str, coro):
        try:
            return await coro
        except Exception as exc:
            DB_ERRORS.labels(op).inc()
            log.error("database operation failed", extra={"fields": {"op": op, "error": repr(exc)}})
            raise HTTPException(status_code=503, detail="order store unavailable") from exc

    @app.get("/healthz")
    async def healthz():
        await guarded("ping", state["repo"].ping())
        return {"ok": True}

    @app.get("/readyz")
    async def readyz():
        await guarded("ping", state["repo"].ping())
        return {"ok": True}

    @app.post("/orders", status_code=201)
    async def create(order: NewOrder):
        order_id = str(uuid.uuid4())
        await guarded("insert", state["repo"].insert(order_id, order.user, order.items, order.total))
        return {"order_id": order_id}

    @app.get("/orders/{order_id}")
    async def get(order_id: str):
        found = await guarded("get", state["repo"].get(order_id))
        if not found:
            raise HTTPException(status_code=404, detail="not found")
        return found

    return app
