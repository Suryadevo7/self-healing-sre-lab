import pytest
from conftest import ago, pod

from remediator.actions import ACTIONS
from remediator.runbook import deployment_of_pod, load_specs

CRASH_ALERT = {"labels": {"alertname": "PodCrashLooping", "pod": "orders-5d8f7c9b6d-x2k4p"}}


def make(specs, deps, name):
    spec = specs[name]
    return ACTIONS[spec.action](spec, deps)


def test_all_runbooks_load_and_map_to_actions(specs):
    assert set(specs) == {
        "restart-crashlooping-deployment",
        "scale-out-on-saturation",
        "failover-redis-to-replica",
        "rollback-last-deploy",
        "cordon-bad-node",
    }
    for spec in specs.values():
        assert spec.action in ACTIONS and spec.triggers and spec.max_actions_per_hour >= 1
    risky = {s.name for s in specs.values() if s.requires_approval}
    assert risky == {"failover-redis-to-replica", "rollback-last-deploy", "cordon-bad-node"}


def test_duplicate_runbook_names_rejected(tmp_path):
    for i in range(2):
        (tmp_path / f"{i}.yaml").write_text("name: x\ndescription: d\naction: scale_out\ntriggers: [A]\n")
    with pytest.raises(ValueError):
        load_specs(tmp_path)


def test_deployment_of_pod():
    assert deployment_of_pod("orders-5d8f7c9b6d-x2k4p") == "orders"
    assert deployment_of_pod("redis-a-7fb857d94c-6tf56") == "redis-a"


# ---- restart -------------------------------------------------------------------------------
async def test_restart_declines_without_crashloop(specs, deps):
    deps.kube.pods_by_app["orders"] = [pod("orders-1", restarts=5)]
    check = await make(specs, deps, "restart-crashlooping-deployment").check(CRASH_ALERT)
    assert not check.ok and "crashlooping" in check.reason


async def test_restart_waits_for_dependency(specs, deps):
    deps.kube.pods_by_app["orders"] = [pod("orders-1", restarts=4, waiting=["CrashLoopBackOff"])]
    deps.prober.tcp = False
    check = await make(specs, deps, "restart-crashlooping-deployment").check(CRASH_ALERT)
    assert not check.ok and "postgres.shop.svc:5432" in check.reason


async def test_restart_executes_rollout_restart(specs, deps):
    deps.kube.pods_by_app["orders"] = [
        pod("orders-1", restarts=4, waiting=["CrashLoopBackOff"]),
        pod("orders-2"),
    ]
    action = make(specs, deps, "restart-crashlooping-deployment")
    check = await action.check(CRASH_ALERT)
    assert check.ok and check.target == "orders"
    await action.execute(check)
    assert deps.kube.calls == [("restart", "orders")]


async def test_restart_never_touches_stateful_pods(specs, deps):
    alert = {"labels": {"alertname": "PodCrashLooping", "pod": "postgres-6cf9b548c8-xfltm"}}
    check = await make(specs, deps, "restart-crashlooping-deployment").check(alert)
    assert not check.ok and "never_restart" in check.reason


# ---- scale out -----------------------------------------------------------------------------
SAT = {"labels": {"alertname": "CPUSaturation", "deployment": "frontend"}}


async def test_scale_out_declines_below_threshold(specs, deps):
    deps.prom.values = {"cpu_usage_over_limit": 0.4}
    assert not (await make(specs, deps, "scale-out-on-saturation").check(SAT)).ok


async def test_scale_out_adds_step_bounded_by_max(specs, deps):
    deps.prom.values = {"cpu_usage_over_limit": 0.97}
    deps.kube.deployments["frontend"] = {"replicas": 5}
    action = make(specs, deps, "scale-out-on-saturation")
    check = await action.check(SAT)
    assert check.ok and check.details == {"from": 5, "to": 6, "cpu_ratio": 0.97}
    await action.execute(check)
    assert deps.kube.calls == [("scale", "frontend", 6)]
    assert not (await action.check(SAT)).ok  # now at max_replicas


# ---- redis failover ------------------------------------------------------------------------
REDIS = {"labels": {"alertname": "RedisPrimaryDown"}}


async def test_failover_refuses_while_primary_answers(specs, deps):
    deps.redis.up.add("redis-a.shop.svc")
    check = await make(specs, deps, "failover-redis-to-replica").check(REDIS)
    assert not check.ok and "live primary" in check.reason


async def test_failover_refuses_without_healthy_replica(specs, deps):
    deps.redis.up.clear()
    assert not (await make(specs, deps, "failover-redis-to-replica").check(REDIS)).ok


async def test_failover_promotes_replica_and_repoints_service(specs, deps):
    action = make(specs, deps, "failover-redis-to-replica")
    check = await action.check(REDIS)
    assert check.ok
    await action.execute(check)
    assert deps.redis.promoted == ["redis-b.shop.svc"]
    assert deps.kube.selectors["redis"] == {"app": "redis", "redis-instance": "b"}
    assert not (await action.check(REDIS)).ok  # idempotent: already failed over


# ---- rollback ------------------------------------------------------------------------------
def tmpl(rev, fail_rate="0", restarted=None):
    ann = {"rev": rev}
    if restarted:
        ann["kubectl.kubernetes.io/restartedAt"] = restarted
    return {
        "metadata": {"annotations": ann, "labels": {"app": "payment", "pod-template-hash": rev}},
        "spec": {"containers": [{"name": "payment", "env": [{"name": "FAIL_RATE", "value": fail_rate}]}]},
    }


ERR = {"labels": {"alertname": "CheckoutErrorRateHigh"}}


def spike(at):  # 0.5% before the rollout, 30% after
    return 0.005 if at is not None else 0.30


async def test_rollback_detects_error_spike_after_recent_deploy(specs, deps):
    deps.kube.rs["payment"] = [
        {"name": "p-1", "revision": 1, "created": ago(days=1), "template": tmpl("1")},
        {"name": "p-2", "revision": 2, "created": ago(minutes=3), "template": tmpl("2", "0.3")},
    ]
    deps.prom.values = {'service="payment"': spike}
    action = make(specs, deps, "rollback-last-deploy")
    check = await action.check(ERR)
    assert check.ok and check.target == "payment" and check.details["to_revision"] == 1
    await action.execute(check)
    assert deps.kube.calls == [("rollback", "payment", "1")]


async def test_rollback_ignores_restart_only_rollouts(specs, deps):
    deps.kube.rs["orders"] = [
        {"name": "o-1", "revision": 1, "created": ago(days=1), "template": tmpl("x")},
        {"name": "o-2", "revision": 2, "created": ago(minutes=2), "template": tmpl("x", restarted="now")},
    ]
    deps.prom.values = {'service="orders"': spike}
    check = await make(specs, deps, "rollback-last-deploy").check(ERR)
    assert not check.ok and "restart, not a deploy" in check.reason


async def test_rollback_ignores_old_deploys_and_flat_errors(specs, deps):
    deps.kube.rs["payment"] = [
        {"name": "p-1", "revision": 1, "created": ago(days=2), "template": tmpl("1")},
        {"name": "p-2", "revision": 2, "created": ago(hours=2), "template": tmpl("2")},
    ]
    assert not (await make(specs, deps, "rollback-last-deploy").check(ERR)).ok
    deps.kube.rs["payment"][1]["created"] = ago(minutes=4)
    deps.prom.values = {'service="payment"': 0.2}  # was already failing before the deploy
    assert not (await make(specs, deps, "rollback-last-deploy").check(ERR)).ok


# ---- cordon --------------------------------------------------------------------------------
LAT = {"labels": {"alertname": "CheckoutLatencyHigh"}}


def cluster(deps, slow_ips):
    deps.kube.pods_by_app = {
        "cart": [pod("cart-a", "n1", "10.1.0.1"), pod("cart-b", "n2", "10.1.0.2")],
        "orders": [pod("orders-a", "n1", "10.1.0.3"), pod("orders-b", "n2", "10.1.0.4")],
        "payment": [pod("payment-a", "n2", "10.1.0.5")],
    }
    deps.prober.rtts = dict.fromkeys(slow_ips, 0.61)


async def test_cordon_localises_slowness_to_one_node(specs, deps):
    cluster(deps, ["10.1.0.1"])
    action = make(specs, deps, "cordon-bad-node")
    check = await action.check(LAT)
    assert check.ok and check.target == "n1" and check.details["slow_pods"] == ["cart-a"]
    await action.execute(check)
    assert deps.kube.calls == [("cordon", "n1"), ("delete", "cart-a")]


async def test_cordon_declines_when_slowness_spans_nodes(specs, deps):
    cluster(deps, ["10.1.0.1", "10.1.0.4"])
    check = await make(specs, deps, "cordon-bad-node").check(LAT)
    assert not check.ok and "span 2 nodes" in check.reason


async def test_cordon_declines_when_service_is_slow_everywhere(specs, deps):
    cluster(deps, ["10.1.0.5"])  # the only payment pod
    check = await make(specs, deps, "cordon-bad-node").check(LAT)
    assert not check.ok and "service problem" in check.reason


async def test_cordon_needs_a_spare_node(specs, deps):
    cluster(deps, ["10.1.0.1"])
    deps.kube.node_list[1]["unschedulable"] = True
    check = await make(specs, deps, "cordon-bad-node").check(LAT)
    assert not check.ok and "no other ready" in check.reason


async def test_cordon_declines_when_everything_is_fast(specs, deps):
    cluster(deps, [])
    assert not (await make(specs, deps, "cordon-bad-node").check(LAT)).ok
