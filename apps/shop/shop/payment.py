"""Payment mock. FAIL_RATE / LATENCY_MS let a 'bad deploy' be simulated with a config change."""

from __future__ import annotations

import asyncio
import logging
import os
import random
import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .common import instrument, setup_tracing

log = logging.getLogger("payment")


class PaymentRequest(BaseModel):
    order_id: str
    amount: float = Field(ge=0)


def create_app(fail_rate: float | None = None, latency_ms: float | None = None, rng=None) -> FastAPI:
    fail_rate = float(os.getenv("FAIL_RATE", "0")) if fail_rate is None else fail_rate
    latency_ms = float(os.getenv("LATENCY_MS", "15")) if latency_ms is None else latency_ms
    rng = rng or random.Random()
    app = FastAPI(title="payment")
    instrument(app, "payment")
    setup_tracing(app, "payment")

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.get("/readyz")
    async def readyz():
        return {"ok": True}

    @app.post("/pay")
    async def pay(req: PaymentRequest):
        await asyncio.sleep(latency_ms / 1000 * rng.uniform(0.5, 1.5))
        if rng.random() < fail_rate:
            log.warning("payment declined by injected fault", extra={"fields": {"order_id": req.order_id}})
            raise HTTPException(status_code=500, detail="payment processor error")
        return {"payment_id": str(uuid.uuid4()), "order_id": req.order_id, "status": "approved"}

    return app
