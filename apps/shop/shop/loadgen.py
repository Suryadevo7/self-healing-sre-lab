"""Continuous load: N virtual users repeatedly add an item and check out.

The load generator stands in for the real user population, so it is also where the
SLIs are measured (client side, RUM-style): connection refusals and timeouts that a
server never sees still count against the error budget. See docs/adr/0002.
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import time

import httpx
from prometheus_client import Counter, Histogram, start_http_server

from .common import LATENCY_BUCKETS

log = logging.getLogger("loadgen")
REQUESTS = Counter("loadgen_requests_total", "Client-side requests by journey step", ["step", "code"])
LATENCY = Histogram(
    "loadgen_request_duration_seconds", "Client-observed latency", ["step"], buckets=LATENCY_BUCKETS
)
SKUS = ["sku-mug", "sku-tee", "sku-pager", "sku-sticker"]
# Pre-create every series so error ratios read 0 (not "no data") before the first failure.
for _step in ("add_to_cart", "checkout"):
    for _code in ("200", "400", "404", "500", "502", "503", "504", "transport"):
        REQUESTS.labels(_step, _code)


async def step(client: httpx.AsyncClient, name: str, url: str, payload: dict) -> int | None:
    start = time.perf_counter()
    try:
        r = await client.post(url, json=payload)
        code: str = str(r.status_code)
        return r.status_code
    except httpx.HTTPError:
        code = "transport"
        return None
    finally:
        REQUESTS.labels(name, code).inc()
        LATENCY.labels(name).observe(time.perf_counter() - start)


async def journey(client: httpx.AsyncClient, base: str, user: str, rng: random.Random) -> None:
    # Always attempt checkout, so a broken cart shows up as failed checkouts (as users would see it).
    await step(client, "add_to_cart", f"{base}/api/cart", {"user": user, "sku": rng.choice(SKUS)})
    await step(client, "checkout", f"{base}/api/checkout", {"user": user})


async def user_loop(base: str, user: str, rps_per_user: float, rng: random.Random) -> None:
    async with httpx.AsyncClient(timeout=5.0) as client:
        while True:
            await journey(client, base, user, rng)
            await asyncio.sleep(rng.expovariate(rps_per_user))


async def main() -> None:
    base = os.getenv("TARGET_URL", "http://frontend:8080")
    users = int(os.getenv("USERS", "10"))
    rps = float(os.getenv("RPS", "8"))
    start_http_server(int(os.getenv("METRICS_PORT", "9100")))
    rng = random.Random()
    log.info("loadgen starting", extra={"fields": {"target": base, "users": users, "rps": rps}})
    await asyncio.gather(*(user_loop(base, f"user-{i}", rps / users, rng) for i in range(users)))
