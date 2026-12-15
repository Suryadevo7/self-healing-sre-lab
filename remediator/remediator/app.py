"""HTTP surface: Alertmanager webhook, incident/action APIs, approval callbacks, metrics."""

from __future__ import annotations

import contextlib
import hmac
import json
import os
from contextlib import asynccontextmanager
from urllib.parse import parse_qs

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from .approvals import parse_decision, verify_slack_signature
from .engine import Engine


def create_app(
    engine: Engine,
    *,
    approval_token: str = "",
    slack_signing_secret: str = "",
    telegram_secret: str = "",
    reconcile_interval: float = 0,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if reconcile_interval:
            engine._spawn(engine.reconcile_forever(reconcile_interval))
        yield
        for task in list(engine.tasks):
            task.cancel()

    app = FastAPI(title="remediator", lifespan=lifespan)

    def require_token(authorization: str | None) -> None:
        if approval_token and not hmac.compare_digest(authorization or "", f"Bearer {approval_token}"):
            raise HTTPException(status_code=401, detail="bad approval token")

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.get("/metrics", include_in_schema=False)
    async def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.post("/webhook/alertmanager", status_code=202)
    async def alertmanager(payload: dict, background: BackgroundTasks):
        background.add_task(engine.handle_webhook, payload)
        return {"accepted": len(payload.get("alerts", []))}

    @app.get("/api/runbooks")
    async def runbooks():
        return [
            {
                "name": s.name,
                "triggers": s.triggers,
                "risk": s.risk,
                "dry_run": s.dry_run or engine.global_dry_run,
                "max_actions_per_hour": s.max_actions_per_hour,
                "cooldown_seconds": s.cooldown_seconds,
            }
            for s in engine.specs
        ]

    @app.get("/api/incidents")
    async def incidents():
        return engine.store.list_incidents()

    @app.get("/api/incidents/{incident_id}")
    async def incident(incident_id: int):
        found = engine.store.get_incident(incident_id)
        if found is None:
            raise HTTPException(status_code=404)
        return found

    @app.get("/api/actions")
    async def actions(since: str | None = None, status: str | None = None):
        from .engine import parse_ts

        return engine.store.list_actions(parse_ts(since) if since else None, status)

    @app.get("/api/approvals")
    async def approvals():
        return engine.store.list_actions(status="awaiting_approval")

    @app.post("/api/approvals/{action_id}/{verdict}")
    async def decide(
        action_id: int, verdict: str, request: Request, authorization: str | None = Header(None)
    ):
        require_token(authorization)
        if verdict not in ("approve", "reject"):
            raise HTTPException(status_code=404)
        body = await request.json() if await request.body() else {}
        try:
            return await engine.decide(action_id, verdict == "approve", body.get("approver", "api"))
        except LookupError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/slack/interactions")
    async def slack(
        request: Request, x_slack_request_timestamp: str = Header(""), x_slack_signature: str = Header("")
    ):
        raw = await request.body()
        if not verify_slack_signature(
            slack_signing_secret, x_slack_request_timestamp, raw, x_slack_signature
        ):
            raise HTTPException(status_code=401, detail="bad slack signature")
        payload = json.loads(parse_qs(raw.decode())["payload"][0])
        act = payload["actions"][0]
        user = payload.get("user", {}).get("username", "slack-user")
        try:
            row = await engine.decide(int(act["value"]), act["action_id"] == "approve", f"slack:{user}")
        except LookupError as exc:
            return {"text": str(exc)}
        return {"text": f"Action #{row['id']} {row['status']} by {user}", "replace_original": True}

    @app.post("/telegram/webhook")
    async def telegram(update: dict, x_telegram_bot_api_secret_token: str = Header("")):
        if not telegram_secret or not hmac.compare_digest(x_telegram_bot_api_secret_token, telegram_secret):
            raise HTTPException(status_code=401, detail="bad telegram secret")
        cb = update.get("callback_query")
        decision = parse_decision(cb.get("data", "")) if cb else None
        if not decision:
            return {"ok": True}
        user = cb.get("from", {}).get("username", "telegram-user")
        with contextlib.suppress(LookupError):
            await engine.decide(decision[1], decision[0] == "approve", f"telegram:{user}")
        return {"ok": True}

    return app


def main() -> None:  # pragma: no cover - wiring
    import uvicorn

    from .approvals import LogNotifier, SlackNotifier, TelegramNotifier
    from .deps import Deps, Kube, Prom
    from .logging_setup import setup_logging
    from .runbook import load_specs
    from .store import PgStore

    setup_logging()
    env = os.environ.get
    if env("SLACK_BOT_TOKEN"):
        notifier = SlackNotifier(env("SLACK_BOT_TOKEN"), env("SLACK_CHANNEL", "#sre-approvals"))
    elif env("TELEGRAM_BOT_TOKEN"):
        notifier = TelegramNotifier(env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_CHAT_ID", ""))
    else:
        notifier = LogNotifier()
    engine = Engine(
        load_specs(env("RUNBOOKS_DIR", "/app/runbooks")),
        Deps(
            kube=Kube(),
            prom=Prom(env("PROMETHEUS_URL", "http://kps-prometheus.monitoring:9090")),
            namespace=env("TARGET_NAMESPACE", "shop"),
        ),
        PgStore(env("DATABASE_URL")),
        notifier,
        global_dry_run=env("REMEDIATOR_DRY_RUN", "false").lower() == "true",
        approval_timeout=float(env("APPROVAL_TIMEOUT_SECONDS", "900")),
    )
    app = create_app(
        engine,
        approval_token=env("APPROVAL_API_TOKEN", ""),
        slack_signing_secret=env("SLACK_SIGNING_SECRET", ""),
        telegram_secret=env("TELEGRAM_WEBHOOK_SECRET", ""),
        reconcile_interval=30,
    )
    uvicorn.run(app, host="0.0.0.0", port=int(env("PORT", "8080")), access_log=False)
