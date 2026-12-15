"""Frontend/BFF: the checkout journey the SLOs are written against."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from .common import LoopLagMonitor, instrument, setup_tracing, timed_call

log = logging.getLogger("frontend")

PRODUCTS = [
    {"sku": "sku-mug", "name": "SRE mug", "price": 12.0},
    {"sku": "sku-tee", "name": "Error budget t-shirt", "price": 25.0},
    {"sku": "sku-pager", "name": "Retro pager", "price": 99.0},
    {"sku": "sku-sticker", "name": "'It is always DNS' sticker", "price": 3.5},
]
PRICES = {p["sku"]: p["price"] for p in PRODUCTS}


class AddToCart(BaseModel):
    user: str
    sku: str
    qty: int = Field(default=1, ge=1, le=10)


class Checkout(BaseModel):
    user: str


class UpstreamError(Exception):
    def __init__(self, upstream: str, detail: str):
        super().__init__(f"{upstream}: {detail}")
        self.upstream, self.detail = upstream, detail


def create_app(client: httpx.AsyncClient | None = None, lag_threshold: float | None = None) -> FastAPI:
    urls = {
        "cart": os.getenv("CART_URL", "http://cart:8080"),
        "orders": os.getenv("ORDERS_URL", "http://orders:8080"),
        "payment": os.getenv("PAYMENT_URL", "http://payment:8080"),
    }
    lag_threshold = float(os.getenv("READY_MAX_LOOP_LAG", "0.25")) if lag_threshold is None else lag_threshold
    monitor = LoopLagMonitor("frontend")
    state: dict = {"client": client}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if state["client"] is None:
            # kube-proxy balances per *connection*: a keep-alive pool pins this pod to one backend
            # pod, so a slow pod hurts only the clients that happen to hold a connection to it (seen
            # in GameDay). The lab default of 0 kept-alive connections balances every request, and
            # re-resolves DNS each time. Raise DOWNSTREAM_KEEPALIVE to trade that for fewer handshakes.
            state["client"] = httpx.AsyncClient(
                timeout=httpx.Timeout(2.0, connect=1.0),
                limits=httpx.Limits(
                    max_connections=100,
                    max_keepalive_connections=int(os.getenv("DOWNSTREAM_KEEPALIVE", "0")),
                    keepalive_expiry=5.0,
                ),
            )
        monitor.start()
        yield
        await monitor.stop()
        await state["client"].aclose()

    app = FastAPI(title="frontend", lifespan=lifespan)
    instrument(app, "frontend")
    setup_tracing(app, "frontend")

    async def call(upstream: str, method: str, path: str, **kw) -> dict:
        try:
            resp = await timed_call(
                "frontend", upstream, state["client"].request(method, urls[upstream] + path, **kw)
            )
        except httpx.HTTPError as exc:
            raise UpstreamError(upstream, type(exc).__name__) from exc
        if resp.status_code >= 500:
            raise UpstreamError(upstream, f"HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise HTTPException(status_code=resp.status_code, detail=f"{upstream} rejected request")
        return resp.json()

    @app.exception_handler(UpstreamError)
    async def upstream_failed(_, exc: UpstreamError):
        log.error("upstream failure", extra={"fields": {"upstream": exc.upstream, "error": exc.detail}})
        return JSONResponse(status_code=502, content={"error": "upstream failure", "upstream": exc.upstream})

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.get("/readyz")
    async def readyz():
        # Saturated (CPU-starved) instances take themselves out of rotation.
        if monitor.lag > lag_threshold:
            return JSONResponse(status_code=503, content={"ok": False, "loop_lag": monitor.lag})
        return {"ok": True, "loop_lag": monitor.lag}

    @app.get("/", response_class=HTMLResponse)
    async def index():
        rows = "".join(f"<li>{p['name']} — ${p['price']}</li>" for p in PRODUCTS)
        return f"<html><body><h1>SRE Shop</h1><ul>{rows}</ul></body></html>"

    @app.get("/api/products")
    async def products():
        return PRODUCTS

    @app.post("/api/cart")
    async def add_to_cart(req: AddToCart):
        if req.sku not in PRICES:
            raise HTTPException(status_code=404, detail="unknown sku")
        item = {"sku": req.sku, "qty": req.qty, "price": PRICES[req.sku]}
        await call("cart", "POST", f"/cart/{req.user}/items", json=item)
        return {"ok": True}

    @app.post("/api/checkout")
    async def checkout(req: Checkout):
        cart = await call("cart", "GET", f"/cart/{req.user}")
        if not cart["items"]:
            raise HTTPException(status_code=400, detail="cart is empty")
        order = await call(
            "orders",
            "POST",
            "/orders",
            json={"user": req.user, "items": cart["items"], "total": cart["total"]},
        )
        payment = await call(
            "payment", "POST", "/pay", json={"order_id": order["order_id"], "amount": cart["total"]}
        )
        await call("cart", "DELETE", f"/cart/{req.user}")
        log.info(
            "checkout complete", extra={"fields": {"order_id": order["order_id"], "total": cart["total"]}}
        )
        return {"order_id": order["order_id"], "payment_id": payment["payment_id"], "total": cart["total"]}

    return app
