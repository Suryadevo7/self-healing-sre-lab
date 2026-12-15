from gameday.core import Timeline, evaluate, fmt_seconds, results_table


def timeline(health, alerts=None, actions=None):
    tl = Timeline()
    for t, v in health:
        tl.record_health(t, v)
    for name, t in (alerts or {}).items():
        tl.saw_alert(name, t)
    tl.actions = actions or []
    return tl


def test_recovery_needs_consecutive_healthy_samples_after_impact():
    tl = timeline([(0, 1), (5, 1), (10, 0), (15, 0), (20, 1), (25, 0), (30, 1), (35, 1), (40, 1)])
    assert tl.impact_start == 10 and tl.recovered_at() == 30


def test_first_seen_alert_time_is_kept():
    tl = timeline([], alerts={"A": 40})
    tl.saw_alert("A", 90)
    assert tl.alerts == {"A": 40}


def test_pass_when_alert_fired_runbook_acted_and_slo_recovered():
    tl = timeline(
        [(0, 1), (30, 0), (200, 1), (205, 1)],
        alerts={"RedisPrimaryDown": 45, "CheckoutErrorRateHigh": 50},
        actions=[{"runbook": "failover-redis-to-replica", "status": "verified", "executed_at_s": 70}],
    )
    r = evaluate("redis", "chaos mesh", ["RedisPrimaryDown"], "failover-redis-to-replica", 10, tl)
    assert r.passed and r.mttd_s == 45 and r.mttr_s == 200 and r.time_to_action_s == 70


def test_fail_when_slo_not_recovered_in_n_minutes():
    tl = timeline(
        [(0, 1), (30, 0), (700, 1), (705, 1)],
        alerts={"X": 40},
        actions=[{"runbook": "rb", "status": "verified", "executed_at_s": 60}],
    )
    r = evaluate("x", "v", ["X"], "rb", 10, tl)
    assert not r.checks["slo_recovered_within_n"] and not r.passed


def test_expect_none_fails_if_remediator_touched_something():
    tl = timeline(
        [(0, 1)],
        alerts={"CheckoutErrorRateHigh": 30},
        actions=[{"runbook": "rollback-last-deploy", "status": "executed", "executed_at_s": 50}],
    )
    r = evaluate("dns", "v", ["CheckoutErrorRateHigh"], "none", 10, tl)
    assert not r.checks["remediation_as_expected"]


def test_no_alert_means_fail():
    r = evaluate("x", "v", ["A"], "none", 10, timeline([(0, 1), (5, 0), (10, 1), (15, 1)]))
    assert not r.checks["alert_fired"]


def test_table_and_formatting():
    tl = timeline(
        [(0, 1), (30, 0), (95, 1), (100, 1)],
        alerts={"A": 42},
        actions=[{"runbook": "rb", "status": "verified", "executed_at_s": 61}],
    )
    row = results_table([evaluate("exp", "chaos mesh", ["A"], "rb", 10, tl).to_dict()])
    assert "| exp | chaos mesh | A | 42s | rb → rb: verified | 1m 01s | 1m 35s |" in row and "✅" in row
    assert fmt_seconds(None) == "—"


def test_update_readme_replaces_only_marked_section():
    from gameday.report import END, START, update_readme

    text = f"intro\n{START}\nold\n{END}\noutro\n"
    out = update_readme(text, "| new |")
    assert out == f"intro\n{START}\n| new |\n{END}\noutro\n"
    assert update_readme("no markers", "x") == "no markers"


def test_negative_control_passes_only_without_alerts():
    from gameday.core import Timeline, evaluate

    tl = Timeline()
    tl.record_health(10, False)
    tl.record_health(60, True)
    tl.record_health(65, True)
    r = evaluate("pod-kill", "x", [], "none", 10, tl)
    assert r.checks["no_alert"] and r.passed
    tl.saw_alert("CheckoutErrorRateHigh", 40)
    assert not evaluate("pod-kill", "x", [], "none", 10, tl).passed
