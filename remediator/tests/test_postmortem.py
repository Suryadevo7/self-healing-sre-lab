import datetime as dt

from remediator.postmortem import filename, render, write_all
from remediator.store import MemoryStore

T0 = dt.datetime(2026, 12, 5, 10, 0, tzinfo=dt.UTC)


def incident():
    s = MemoryStore()
    iid = s.open_incident("shop", "RedisPrimaryDown: Redis primary (redis-a) is down", T0)
    s.add_event(iid, "alert_fired", "RedisPrimaryDown firing: redis-a down", at=T0)
    s.add_event(
        iid,
        "approval_requested",
        "failover-redis-to-replica: human approval requested",
        at=T0 + dt.timedelta(seconds=5),
    )
    s.add_event(
        iid,
        "precondition_failed",
        "rollback-last-deploy: declined - no rollout | in window",
        at=T0 + dt.timedelta(seconds=6),
    )
    aid = s.create_action(
        incident_id=iid,
        runbook="failover-redis-to-replica",
        target="redis",
        status="verified",
        reason="primary down",
        requires_approval=True,
        approved_by="gameday-oncall",
        created_at=T0 + dt.timedelta(seconds=5),
    )
    s.update_action(
        aid,
        executed_at=T0 + dt.timedelta(seconds=17),
        verified_at=T0 + dt.timedelta(seconds=80),
        result="promoted redis-b",
    )
    s.close_incident(
        iid,
        T0 + dt.timedelta(minutes=4),
        2.25,
        {"availability": 0.0123, "latency": 0.0, "bad_requests": 140, "slow_requests": 0, "requests": 1500},
        {},
    )
    return s.get_incident(iid)


def test_postmortem_has_required_sections_and_numbers():
    md = render(incident())
    for needle in (
        "# Postmortem (draft): RedisPrimaryDown",
        "| **Impact minutes**",
        "| 2.2",
        "1.23% of the 28-day",
        "140 failed checkouts",
        "## Timeline (UTC)",
        "| 10:00:05 | 00:05 |",
        "## Remediation actions",
        "gameday-oncall",
        "promoted redis-b",
        "## Root cause",
        "## Action items",
        "ran `failover-redis-to-replica` on `redis` 00:17 after",
        "1 runbook(s) declined",
    ):
        assert needle in md, needle
    assert "no rollout \\| in window" in md  # pipes escaped inside tables


def test_postmortem_without_actions_explains_why():
    inc = incident()
    inc["actions"] = []
    assert "No runbook acted" in render(inc)


def test_write_all_skips_open_incidents(tmp_path):
    inc = incident()
    still_open = {**inc, "id": 2, "status": "open"}
    paths = write_all([inc, still_open], tmp_path)
    assert [p.name for p in paths] == [filename(inc)] == ["2026-12-05-incident-001-redisprimarydown.md"]


def test_render_accepts_api_json_timestamps():
    inc = incident()
    inc = {
        **inc,
        "opened_at": inc["opened_at"].isoformat(),
        "resolved_at": inc["resolved_at"].isoformat(),
        "events": [{**e, "at": e["at"].isoformat()} for e in inc["events"]],
    }
    assert "Duration** | 4.0 min" in render(inc)


def test_select_since_keeps_incidents_opened_at_or_after_cutoff():
    from remediator.postmortem import select_since

    incs = [
        {"id": 1, "opened_at": "2026-12-15T18:00:00+00:00"},
        {"id": 2, "opened_at": "2026-12-15T19:40:00+00:00"},
    ]
    assert [i["id"] for i in select_since(incs, "2026-12-15T19:39:00+00:00")] == [2]
    assert select_since(incs, None) == incs
