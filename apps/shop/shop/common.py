"""Shared plumbing: JSON logs, Prometheus RED metrics, OpenTelemetry traces, health."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from opentelemetry import trace
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

# Buckets include 0.4s exactly so the latency SLI (share of requests < 400 ms) is exact.
LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0, 2.0, 5.0)

REQUESTS = Counter(
    "http_server_requests_total", "HTTP requests served", ["service", "route", "method", "code"]
)
LATENCY = Histogram(
    "http_server_request_duration_seconds",
    "HTTP request latency",
    ["service", "route", "method"],
    buckets=LATENCY_BUCKETS,
)
UPSTREAM_LATENCY = Histogram(
    "upstream_request_duration_seconds",
    "Latency of calls to upstream services",
    ["service", "upstream", "outcome"],
    buckets=LATENCY_BUCKETS,
)
BUILD_INFO = Gauge("shop_build_info", "Build/version info", ["service", "version"])
LOOP_LAG = Gauge("event_loop_lag_seconds", "Smoothed asyncio event-loop lag", ["service"])


class JsonFormatter(logging.Formatter):
    """One JSON object per line, enriched with the active trace/span id."""

    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        span = trace.get_current_span().get_span_context()
        doc = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created))
            + f".{int(record.msecs):03d}Z",
            "level": record.levelname.lower(),
            "service": self.service,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if span.is_valid:
            doc["trace_id"] = format(span.trace_id, "032x")
            doc["span_id"] = format(span.span_id, "016x")
        extra = getattr(record, "fields", None)
        if isinstance(extra, dict):
            doc.update(extra)
        if record.exc_info:
            doc["exc"] = self.formatException(record.exc_info)
        return json.dumps(doc, default=str)


def setup_logging(service: str) -> logging.Logger:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(service))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(os.getenv("LOG_LEVEL", "INFO"))
    for noisy in ("uvicorn.access", "httpx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return logging.getLogger(service)


def setup_tracing(app: FastAPI, service: str) -> None:
    """Export spans over OTLP/HTTP when OTEL_EXPORTER_OTLP_ENDPOINT is set (Jaeger in the lab)."""
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        return
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": service}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces")))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app, excluded_urls="healthz,readyz,metrics")
    HTTPXClientInstrumentor().instrument()


def instrument(app: FastAPI, service: str, version: str | None = None) -> None:
    """Add RED metrics middleware plus /metrics."""
    BUILD_INFO.labels(service, version or os.getenv("APP_VERSION", "dev")).set(1)

    @app.middleware("http")
    async def red_metrics(request: Request, call_next: Callable[[Request], Awaitable[Response]]):
        start = time.perf_counter()
        code = "500"
        try:
            response = await call_next(request)
            code = str(response.status_code)
            return response
        finally:
            route = request.scope.get("route")
            path = getattr(route, "path", "unmatched")
            if path not in ("/metrics", "/healthz", "/readyz"):
                REQUESTS.labels(service, path, request.method, code).inc()
                LATENCY.labels(service, path, request.method).observe(time.perf_counter() - start)

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


class LoopLagMonitor:
    """Measures event-loop lag (a direct CPU-saturation signal for an async service)."""

    def __init__(self, service: str, interval: float = 0.1, alpha: float = 0.3):
        self.service, self.interval, self.alpha = service, interval, alpha
        self.lag = 0.0
        self._task: asyncio.Task | None = None

    async def _run(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            start = loop.time()
            await asyncio.sleep(self.interval)
            sample = max(0.0, loop.time() - start - self.interval)
            self.lag = self.alpha * sample + (1 - self.alpha) * self.lag
            LOOP_LAG.labels(self.service).set(self.lag)

    def start(self) -> None:
        self._task = asyncio.get_running_loop().create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()


async def timed_call(service: str, upstream: str, coro: Awaitable):
    """Await an upstream call and record its latency/outcome."""
    start = time.perf_counter()
    outcome = "error"
    try:
        result = await coro
        status = getattr(result, "status_code", 200)
        outcome = "ok" if status < 500 else "error"
        return result
    finally:
        UPSTREAM_LATENCY.labels(service, upstream, outcome).observe(time.perf_counter() - start)


class FaultState:
    """Per-process injected faults (lab fallback when the kernel lacks sch_netem)."""

    def __init__(self):
        self.latency_ms = 0.0
        self.until = 0.0

    def active_latency(self, now: float) -> float:
        return self.latency_ms if now < self.until else 0.0


def install_fault_hooks(app: FastAPI) -> FaultState | None:
    """Opt-in (FAULT_INJECTION_ENABLED=true) per-pod latency injection on every response.

    Used by the GameDay runner only on hosts where Chaos Mesh NetworkChaos/HTTPChaos
    cannot inject (no netem / ebtables). State lives in this process, so a replacement
    pod scheduled elsewhere is healthy -- the same semantics as a bad-node fault.
    """
    if os.getenv("FAULT_INJECTION_ENABLED", "false").lower() != "true":
        return None
    faults = FaultState()

    @app.middleware("http")
    async def inject(request: Request, call_next):
        delay = faults.active_latency(time.monotonic())
        response = await call_next(request)
        if delay and request.url.path != "/admin/faults":
            await asyncio.sleep(delay / 1000)
        return response

    @app.post("/admin/faults", include_in_schema=False)
    async def set_faults(body: dict):
        faults.latency_ms = float(body.get("latency_ms", 0))
        faults.until = time.monotonic() + float(body.get("duration_s", 300))
        logging.getLogger("faults").warning("fault injected", extra={"fields": body})
        return {"latency_ms": faults.latency_ms, "duration_s": body.get("duration_s", 300)}

    @app.delete("/admin/faults", include_in_schema=False)
    async def clear_faults():
        faults.latency_ms, faults.until = 0.0, 0.0
        return {"cleared": True}

    return faults
