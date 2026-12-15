import dataclasses
import datetime as dt
import hashlib
import hmac
import json
import time
from unittest.mock import MagicMock

import pytest
from conftest import pod
from fastapi.testclient import TestClient

from remediator.app import create_app
from remediator.approvals import SlackNotifier, TelegramNotifier, parse_decision, verify_slack_signature
from remediator.deps import RESTART_ANNOTATION, Kube
from remediator.engine import Engine, parse_ts
from remediator.store import MemoryStore


class Recorder:
    def __init__(self):
        self.requests = []

    async def request(self, action):
        self.requests.append(action)


def alert(name, status="firing", **labels):
    return {
        "status": status,
        "fingerprint": f"{name}-{sorted(labels.items())}",
        "labels": {"alertname": name, "team": "shop", **labels},
        "annotations": {"summary": f"{name} summary"},
        # relative to now: impact/budget maths depends on the incident's real duration
        "startsAt": (dt.datetime.now(dt.UTC) - dt.timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%S.%f123Z"),
        "endsAt": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


@pytest.fixture
def engine(specs, deps):
    deps.prom.values = {"slo_healthy": 1.0, "cpu_usage_over_limit": 0.97}
    deps.kube.deployments["frontend"] = {"replicas": 2}
    return Engine(
        list(specs.values()),
        deps,
        MemoryStore(),
        Recorder(),
        verify_poll=0.01,
        close_after=0.01,
        approval_timeout=0.5,
    )


def statuses(engine):
    return [(a["runbook"], a["status"]) for a in engine.store.list_actions()]


async def test_low_risk_runbook_executes_and_verifies(engine, deps):
    await engine.handle_alert(alert("CPUSaturation", deployment="frontend"))
    await engine.drain()
    assert deps.kube.calls == [("scale", "frontend", 4)]
    assert statuses(engine) == [("scale-out-on-saturation", "verified")]
    kinds = [e["kind"] for e in engine.store.events]
    assert kinds == ["incident_opened", "alert_fired", "precondition_passed", "action_executed", "verified"]


async def test_high_risk_runbook_waits_for_human_approval(engine, deps):
    await engine.handle_alert(alert("RedisPrimaryDown"))
    assert statuses(engine) == [("failover-redis-to-replica", "awaiting_approval")]
    assert deps.redis.promoted == [] and len(engine.notifier.requests) == 1
    aid = engine.store.list_actions()[0]["id"]
    row = await engine.decide(aid, True, "alice")
    await engine.drain()
    assert row["approved_by"] == "alice" and deps.redis.promoted == ["redis-b.shop.svc"]
    assert statuses(engine) == [("failover-redis-to-replica", "verified")]


async def test_rejection_means_no_action(engine, deps):
    await engine.handle_alert(alert("RedisPrimaryDown"))
    aid = engine.store.list_actions()[0]["id"]
    await engine.decide(aid, False, "bob")
    assert deps.redis.promoted == [] and statuses(engine) == [("failover-redis-to-replica", "rejected")]
    with pytest.raises(LookupError):
        await engine.decide(aid, True, "bob")


async def test_precondition_rechecked_after_approval(engine, deps):
    await engine.handle_alert(alert("RedisPrimaryDown"))
    deps.redis.up.add("redis-a.shop.svc")  # primary came back while waiting for a human
    await engine.decide(engine.store.list_actions()[0]["id"], True, "alice")
    assert deps.redis.promoted == [] and statuses(engine) == [("failover-redis-to-replica", "aborted")]


async def test_max_actions_per_hour(engine, deps, specs):
    deps.kube.deployments["frontend"] = {"replicas": 1}
    spec = specs["scale-out-on-saturation"]
    spec.cooldown_seconds = 0  # isolate the hourly cap
    for _ in range(4):
        await engine.handle_alert(alert("CPUSaturation", deployment="frontend"))
        await engine.drain()
    assert len(deps.kube.calls) == spec.max_actions_per_hour == 2
    assert any("rate limited" in e["message"] for e in engine.store.events)


async def test_cooldown_blocks_repeat_on_same_target(engine, deps):
    for _ in range(2):
        await engine.handle_alert(alert("CPUSaturation", deployment="frontend"))
        await engine.drain()
    assert len(deps.kube.calls) == 1
    assert any("cooldown" in e["message"] for e in engine.store.events)


async def test_global_dry_run_never_touches_cluster(engine, deps):
    engine.global_dry_run = True
    await engine.handle_alert(alert("CPUSaturation", deployment="frontend"))
    await engine.handle_alert(alert("RedisPrimaryDown"))
    await engine.drain()
    assert deps.kube.calls == [] and deps.redis.promoted == []
    assert {s for _, s in statuses(engine)} == {"dry_run"}


async def test_per_runbook_dry_run(engine, deps, specs):
    specs["scale-out-on-saturation"].dry_run = True
    await engine.handle_alert(alert("CPUSaturation", deployment="frontend"))
    assert deps.kube.calls == [] and statuses(engine) == [("scale-out-on-saturation", "dry_run")]


async def test_declined_preconditions_are_recorded_once(engine, deps):
    for _ in range(3):
        await engine.handle_alert(alert("CheckoutErrorRateHigh"))
    declined = [e for e in engine.store.events if e["kind"] == "precondition_failed"]
    assert len(declined) == 1 and "rollback-last-deploy" in declined[0]["message"]
    assert engine.store.list_actions() == []


async def test_failed_verification_escalates(engine, deps, specs):
    deps.prom.values["slo_healthy"] = 0.0
    specs["scale-out-on-saturation"].verify = dataclasses.replace(
        specs["scale-out-on-saturation"].verify, timeout_seconds=0.05
    )
    await engine.handle_alert(alert("CPUSaturation", deployment="frontend"))
    await engine.drain()
    assert statuses(engine) == [("scale-out-on-saturation", "verification_failed")]


async def test_incident_closes_with_impact_and_budget(engine, deps):
    deps.prom.values = {
        "range": lambda i: 0.0 if i < 8 else 1.0,
        'code=~"5..|transport"': 300.0,
        'le="0.4"': 0.0,
        "increase(loadgen_requests_total": 3000.0,
        "slo_healthy": 1.0,
        "cpu_usage_over_limit": 0.97,
    }
    await engine.handle_alert(alert("CPUSaturation", deployment="frontend"))
    await engine.drain()
    await engine.handle_alert(alert("CPUSaturation", status="resolved", deployment="frontend"))
    await engine.drain()
    inc = engine.store.list_incidents()[0]
    assert inc["status"] == "resolved" and inc["impact_minutes"] == 2.0  # 8 points x 15s
    assert inc["error_budget_used"]["bad_requests"] == 300
    assert 0 < inc["error_budget_used"]["availability"] < 1


def test_parse_alertmanager_timestamps():
    assert parse_ts("2026-12-05T10:00:00.123456789Z") == dt.datetime(
        2026, 12, 5, 10, 0, 0, 123456, tzinfo=dt.UTC
    )
    assert parse_ts("0001-01-01T00:00:00Z") is None


# ---- approvals -----------------------------------------------------------------------------
def sign(secret, ts, body):
    return "v0=" + hmac.new(secret.encode(), f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()


def test_slack_signature_verification():
    ts, body = str(int(time.time())), b"payload=%7B%7D"
    assert verify_slack_signature("s3cr3t", ts, body, sign("s3cr3t", ts, body))
    assert not verify_slack_signature("s3cr3t", ts, body, sign("other", ts, body))
    old = str(int(time.time()) - 3600)
    assert not verify_slack_signature("s3cr3t", old, body, sign("s3cr3t", old, body))


def test_slack_and_telegram_payloads_have_buttons():
    action = {"id": 7, "runbook": "cordon-bad-node", "target": "n1", "reason": "slow"}
    blocks = SlackNotifier("t", "#c").payload(action)["blocks"][1]["elements"]
    assert [b["action_id"] for b in blocks] == ["approve", "reject"] and blocks[0]["value"] == "7"
    kb = TelegramNotifier("t", "1").payload(action)["reply_markup"]["inline_keyboard"][0]
    assert [b["callback_data"] for b in kb] == ["approve:7", "reject:7"]
    assert parse_decision("approve:7") == ("approve", 7) and parse_decision("nope") is None


# ---- HTTP API ------------------------------------------------------------------------------
def test_api_webhook_and_token_protected_approvals(engine, deps):
    app = create_app(engine, approval_token="tok", slack_signing_secret="s3cr3t", telegram_secret="tg")
    with TestClient(app) as c:
        r = c.post("/webhook/alertmanager", json={"alerts": [alert("RedisPrimaryDown")]})
        assert r.status_code == 202
        pending = c.get("/api/approvals").json()
        assert len(pending) == 1
        aid = pending[0]["id"]
        assert c.post(f"/api/approvals/{aid}/approve", json={}).status_code == 401
        r = c.post(
            f"/api/approvals/{aid}/approve",
            json={"approver": "gameday"},
            headers={"Authorization": "Bearer tok"},
        )
        assert r.status_code == 200 and r.json()["approved_by"] == "gameday"
        assert (
            c.post(f"/api/approvals/{aid}/approve", headers={"Authorization": "Bearer tok"}).status_code
            == 409
        )
        assert c.get("/api/runbooks").status_code == 200
        assert "remediation_actions_total" in c.get("/metrics").text


def test_api_slack_and_telegram_callbacks(engine, deps):
    app = create_app(engine, slack_signing_secret="s3cr3t", telegram_secret="tg")
    with TestClient(app) as c:
        c.post("/webhook/alertmanager", json={"alerts": [alert("RedisPrimaryDown")]})
        aid = c.get("/api/approvals").json()[0]["id"]
        payload = {"actions": [{"action_id": "reject", "value": str(aid)}], "user": {"username": "carol"}}
        body = ("payload=" + json.dumps(payload)).encode()
        ts = str(int(time.time()))
        assert (
            c.post(
                "/slack/interactions",
                content=body,
                headers={"X-Slack-Request-Timestamp": ts, "X-Slack-Signature": "v0=bad"},
            ).status_code
            == 401
        )
        r = c.post(
            "/slack/interactions",
            content=body,
            headers={
                "X-Slack-Request-Timestamp": ts,
                "X-Slack-Signature": sign("s3cr3t", ts, body),
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        assert r.status_code == 200 and "rejected" in r.json()["text"]
        assert (
            c.post("/telegram/webhook", json={}, headers={"X-Telegram-Bot-Api-Secret-Token": "x"}).status_code
            == 401
        )


# ---- the real Kube adapter against a mocked Kubernetes client -------------------------------
def test_kube_adapter_issues_expected_api_calls():
    core, apps = MagicMock(), MagicMock()
    kube = Kube(core=core, apps=apps)
    kube.restart_deployment("shop", "orders")
    name, ns, body = apps.patch_namespaced_deployment.call_args.args
    assert (name, ns) == ("orders", "shop")
    assert RESTART_ANNOTATION in body["spec"]["template"]["metadata"]["annotations"]
    kube.scale_deployment("shop", "frontend", 4)
    apps.patch_namespaced_deployment_scale.assert_called_with("frontend", "shop", {"spec": {"replicas": 4}})
    kube.cordon("n1")
    core.patch_node.assert_called_with("n1", {"spec": {"unschedulable": True}})
    kube.patch_service_selector("shop", "redis", {"redis-instance": "b"})
    core.patch_namespaced_service.assert_called_with(
        "redis", "shop", {"spec": {"selector": {"redis-instance": "b"}}}
    )
    kube.rollback_deployment(
        "shop", "payment", {"metadata": {"labels": {"app": "p", "pod-template-hash": "h"}}}, "rollback"
    )
    replaced = apps.replace_namespaced_deployment.call_args.args[2]
    assert replaced.spec.template["metadata"]["labels"] == {"app": "p"}


def test_kube_adapter_summarises_pods():
    core = MagicMock()
    status = MagicMock(ready=False, restart_count=4)
    status.state.waiting.reason = "CrashLoopBackOff"
    p = MagicMock()
    p.metadata.name, p.metadata.labels, p.metadata.deletion_timestamp = "orders-1", {"app": "orders"}, None
    p.metadata.owner_references = [MagicMock(kind="ReplicaSet")]
    p.spec.node_name, p.status.pod_ip, p.status.phase = "n1", "10.0.0.9", "Running"
    p.status.container_statuses = [status]
    core.list_namespaced_pod.return_value.items = [p]
    [summary] = Kube(core=core, apps=MagicMock()).pods("shop", "app=orders")
    assert summary["waiting"] == ["CrashLoopBackOff"] and summary["restarts"] == 4 and not summary["ready"]
    assert pod("x")["ready"]


async def test_unanswered_approval_expires(engine, deps):
    await engine.handle_alert(alert("RedisPrimaryDown"))
    await engine.drain()
    assert statuses(engine) == [("failover-redis-to-replica", "expired")] and deps.redis.promoted == []


async def test_reconcile_closes_orphaned_incident(engine, deps):
    iid = engine.store.open_incident("shop", "orphan", parse_ts("2026-12-05T09:00:00Z"))
    deps.prom.values["ALERTS"] = None  # nothing firing
    await engine.reconcile()
    assert engine.store.get_incident(iid)["status"] == "resolved"


async def test_reconcile_keeps_incident_open_while_alerts_fire(engine, deps):
    iid = engine.store.open_incident("shop", "busy", parse_ts("2026-12-05T09:00:00Z"))
    deps.prom.values["ALERTS"] = 1.0
    await engine.reconcile()
    assert engine.store.get_incident(iid)["status"] == "open"
