import json
import logging
import random

import fakeredis
import httpx
import pytest
from fastapi.testclient import TestClient
from shop import cart, frontend, orders, payment
from shop.common import JsonFormatter


class MemRepo:
    def __init__(self, fail=False):
        self.rows, self.fail = {}, fail

    async def ping(self):
        if self.fail:
            raise ConnectionError("db down")

    async def insert(self, order_id, user, items, total):
        await self.ping()
        self.rows[order_id] = {"id": order_id, "user": user, "total": total}

    async def get(self, order_id):
        return self.rows.get(order_id)

    async def close(self):
        pass


def test_payment_approves_without_faults():
    with TestClient(payment.create_app(fail_rate=0, latency_ms=0)) as c:
        r = c.post("/pay", json={"order_id": "o1", "amount": 10})
        assert r.status_code == 200 and r.json()["status"] == "approved"


def test_payment_fail_rate_is_respected():
    with TestClient(payment.create_app(fail_rate=0.5, latency_ms=0, rng=random.Random(7))) as c:
        codes = [c.post("/pay", json={"order_id": "o", "amount": 1}).status_code for _ in range(400)]
    share = codes.count(500) / len(codes)
    assert 0.4 < share < 0.6


def test_cart_roundtrip_with_fake_redis():
    r = fakeredis.aioredis.FakeRedis()
    with TestClient(cart.create_app(redis_client=r)) as c:
        assert c.post("/cart/u1/items", json={"sku": "a", "qty": 2, "price": 3.0}).status_code == 200
        body = c.get("/cart/u1").json()
        assert body["total"] == 6.0 and body["items"][0]["sku"] == "a"
        c.delete("/cart/u1")
        assert c.get("/cart/u1").json()["items"] == []


def test_cart_returns_503_when_redis_is_down():
    r = fakeredis.aioredis.FakeRedis(server=fakeredis.FakeServer())
    r.connection_pool.connection_kwargs["server"].connected = False
    with TestClient(cart.create_app(redis_client=r)) as c:
        assert c.get("/cart/u1").status_code == 503
        assert c.get("/readyz").status_code == 503


def test_orders_create_and_get():
    with TestClient(orders.create_app(repo=MemRepo())) as c:
        r = c.post("/orders", json={"user": "u", "items": [{"sku": "a"}], "total": 3})
        assert r.status_code == 201
        assert c.get(f"/orders/{r.json()['order_id']}").json()["user"] == "u"


def test_orders_liveness_fails_when_db_unreachable():
    with TestClient(orders.create_app(repo=MemRepo(fail=True))) as c:
        assert c.get("/healthz").status_code == 503
        assert c.post("/orders", json={"user": "u", "items": [], "total": 0}).status_code == 503


def make_upstreams(payment_status=200):
    carts: dict[str, list] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("http://cart"):
            user = request.url.path.split("/")[2]
            if request.method == "POST":
                carts.setdefault(user, []).append(json.loads(request.content))
                return httpx.Response(200, json={"ok": True})
            if request.method == "DELETE":
                carts.pop(user, None)
                return httpx.Response(200, json={"ok": True})
            items = carts.get(user, [])
            return httpx.Response(
                200, json={"items": items, "total": sum(i["price"] * i["qty"] for i in items)}
            )
        if url.startswith("http://orders"):
            return httpx.Response(201, json={"order_id": "o-1"})
        if url.startswith("http://payment"):
            return httpx.Response(payment_status, json={"payment_id": "p-1"})
        return httpx.Response(404)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_checkout_happy_path():
    with TestClient(frontend.create_app(client=make_upstreams())) as c:
        assert c.post("/api/cart", json={"user": "u", "sku": "sku-mug"}).status_code == 200
        r = c.post("/api/checkout", json={"user": "u"})
        assert r.status_code == 200
        assert r.json() == {"order_id": "o-1", "payment_id": "p-1", "total": 12.0}


def test_checkout_maps_upstream_failure_to_502():
    with TestClient(frontend.create_app(client=make_upstreams(payment_status=500))) as c:
        c.post("/api/cart", json={"user": "u", "sku": "sku-mug"})
        r = c.post("/api/checkout", json={"user": "u"})
        assert r.status_code == 502 and r.json()["upstream"] == "payment"


def test_empty_cart_checkout_is_client_error():
    with TestClient(frontend.create_app(client=make_upstreams())) as c:
        assert c.post("/api/checkout", json={"user": "nobody"}).status_code == 400


def test_frontend_readiness_sheds_when_loop_lag_high():
    app = frontend.create_app(client=make_upstreams(), lag_threshold=-1.0)
    with TestClient(app) as c:
        assert c.get("/readyz").status_code == 503


def test_metrics_exposed_with_slo_bucket():
    with TestClient(frontend.create_app(client=make_upstreams())) as c:
        c.get("/api/products")
        text = c.get("/metrics").text
    assert 'http_server_request_duration_seconds_bucket{le="0.4"' in text
    assert "http_server_requests_total" in text


def test_json_log_line_is_valid_json():
    rec = logging.LogRecord("x", logging.INFO, __file__, 1, "hello %s", ("w",), None)
    rec.fields = {"order_id": "o1"}
    doc = json.loads(JsonFormatter("svc").format(rec))
    assert doc["msg"] == "hello w" and doc["service"] == "svc" and doc["order_id"] == "o1"


@pytest.mark.parametrize("sku", ["nope"])
def test_unknown_sku_rejected(sku):
    with TestClient(frontend.create_app(client=make_upstreams())) as c:
        assert c.post("/api/cart", json={"user": "u", "sku": sku}).status_code == 404


async def test_loadgen_counts_transport_errors_as_failures():
    from shop import loadgen

    def boom(request):
        raise httpx.ConnectError("refused")

    async with httpx.AsyncClient(transport=httpx.MockTransport(boom)) as client:
        before = loadgen.REQUESTS.labels("checkout", "transport")._value.get()
        await loadgen.journey(client, "http://x", "u", random.Random(1))
        assert loadgen.REQUESTS.labels("checkout", "transport")._value.get() == before + 1


async def test_orders_startup_retries_then_exits():
    calls = []

    async def failing(dsn):
        calls.append(dsn)
        raise OSError("refused")

    with pytest.raises(SystemExit):
        await orders.connect_with_retry("dsn", wait_seconds=1.5, connect=failing)
    assert len(calls) >= 2


async def test_orders_startup_succeeds_after_transient_failure():
    attempts = {"n": 0}

    async def flaky(dsn):
        attempts["n"] += 1
        if attempts["n"] < 2:
            raise OSError("not yet")
        return MemRepo()

    repo = await orders.connect_with_retry("dsn", wait_seconds=5, connect=flaky)
    assert isinstance(repo, MemRepo)


def test_fault_hook_disabled_by_default(monkeypatch):
    monkeypatch.delenv("FAULT_INJECTION_ENABLED", raising=False)
    with TestClient(cart.create_app(redis_client=fakeredis.aioredis.FakeRedis())) as c:
        assert c.post("/admin/faults", json={"latency_ms": 300}).status_code in (404, 405)


def test_fault_hook_adds_latency_when_enabled(monkeypatch):
    import time

    monkeypatch.setenv("FAULT_INJECTION_ENABLED", "true")
    with TestClient(cart.create_app(redis_client=fakeredis.aioredis.FakeRedis())) as c:
        c.post("/admin/faults", json={"latency_ms": 150, "duration_s": 30})
        t = time.perf_counter()
        c.get("/healthz")
        assert time.perf_counter() - t >= 0.15
        c.delete("/admin/faults")
        t = time.perf_counter()
        c.get("/healthz")
        assert time.perf_counter() - t < 0.1


def test_cart_drops_pooled_connections_after_readonly_error():
    """After a failover/failback our pooled connections may point at a demoted replica."""
    from unittest.mock import AsyncMock, MagicMock

    from redis.exceptions import ReadOnlyError

    r = MagicMock()
    r.hset = AsyncMock(side_effect=ReadOnlyError("You can't write against a read only replica."))
    r.connection_pool.disconnect = AsyncMock()
    r.aclose = AsyncMock()
    with TestClient(cart.create_app(redis_client=r)) as c:
        assert c.post("/cart/u1/items", json={"sku": "a"}).status_code == 503
    r.connection_pool.disconnect.assert_awaited_once()
