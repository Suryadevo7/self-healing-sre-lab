"""Cart service backed by Redis (primary behind the `redis` Service; replica for failover)."""

from __future__ import annotations

import json
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from prometheus_client import Counter
from pydantic import BaseModel, Field
from redis import asyncio as aioredis
from redis.exceptions import ReadOnlyError, RedisError

from .common import install_fault_hooks, instrument, setup_tracing

log = logging.getLogger("cart")
REDIS_ERRORS = Counter("cart_redis_errors_total", "Failed Redis operations", ["op"])
CART_TTL_SECONDS = 3600


class Item(BaseModel):
    sku: str
    qty: int = Field(default=1, ge=1, le=100)
    price: float = Field(default=1.0, ge=0)


def create_app(redis_client=None) -> FastAPI:
    state: dict = {"redis": redis_client}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if state["redis"] is None:
            state["redis"] = aioredis.from_url(
                os.getenv("REDIS_URL", "redis://redis:6379/0"),
                socket_timeout=1.0,
                socket_connect_timeout=1.0,
                health_check_interval=5,
            )
        yield
        await state["redis"].aclose()

    app = FastAPI(title="cart", lifespan=lifespan)
    install_fault_hooks(app)
    instrument(app, "cart")
    setup_tracing(app, "cart")

    async def guarded(op: str, coro):
        try:
            return await coro
        except (RedisError, OSError) as exc:
            REDIS_ERRORS.labels(op).inc()
            if isinstance(exc, ReadOnlyError):
                # Our pooled connections still point at a node that was demoted after a failover or
                # failback; drop them so the next request reconnects through the `redis` Service.
                await state["redis"].connection_pool.disconnect()
            log.error("redis operation failed", extra={"fields": {"op": op, "error": str(exc)}})
            raise HTTPException(status_code=503, detail="cart store unavailable") from exc

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.get("/readyz")
    async def readyz():
        await guarded("ping", state["redis"].ping())
        return {"ok": True}

    @app.get("/cart/{user}")
    async def get_cart(user: str):
        raw = await guarded("hgetall", state["redis"].hgetall(f"cart:{user}"))
        items = [json.loads(v) for v in raw.values()]
        return {"user": user, "items": items, "total": round(sum(i["qty"] * i["price"] for i in items), 2)}

    @app.post("/cart/{user}/items")
    async def add_item(user: str, item: Item):
        key = f"cart:{user}"
        await guarded("hset", state["redis"].hset(key, item.sku, item.model_dump_json()))
        await guarded("expire", state["redis"].expire(key, CART_TTL_SECONDS))
        return {"ok": True}

    @app.delete("/cart/{user}")
    async def clear(user: str):
        await guarded("delete", state["redis"].delete(f"cart:{user}"))
        return {"ok": True}

    return app
