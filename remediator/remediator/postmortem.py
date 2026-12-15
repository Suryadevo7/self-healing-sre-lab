"""Render incident records (PostgreSQL) as Markdown postmortem drafts."""

from __future__ import annotations

import argparse
import datetime as dt
import re
from pathlib import Path

from jinja2 import Environment

TEMPLATE = (Path(__file__).parent / "templates" / "postmortem.md.j2").read_text()


def _ts(v) -> dt.datetime | None:
    if v is None or isinstance(v, dt.datetime):
        return v
    return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))


def _normalise(inc: dict) -> dict:
    inc = dict(inc)
    for k in ("opened_at", "resolved_at"):
        inc[k] = _ts(inc.get(k))
    inc["events"] = [{**e, "at": _ts(e["at"])} for e in inc.get("events", [])]
    inc["actions"] = [
        {**a, **{k: _ts(a.get(k)) for k in ("created_at", "executed_at", "verified_at")}}
        for a in inc.get("actions", [])
    ]
    return inc


def render(incident: dict) -> str:
    inc = _normalise(incident)
    start = inc["opened_at"]
    budget = inc.get("error_budget_used") or {}

    def offset(t):
        secs = int((t - start).total_seconds())
        sign = "-" if secs < 0 else ""
        return f"{sign}{abs(secs) // 60:02d}:{abs(secs) % 60:02d}"

    executed = [a for a in inc["actions"] if a.get("executed_at")]
    declined = len({e["message"].split(":")[0] for e in inc["events"] if e["kind"] == "precondition_failed"})
    alerts = [e for e in inc["events"] if e["kind"] == "alert_fired"]
    first_alert = alerts[0]["message"].split(" firing")[0] if alerts else "an alert"
    duration = "-"
    if inc["resolved_at"]:
        duration = f"{(inc['resolved_at'] - start).total_seconds() / 60:.1f} min"
    if executed:
        a = executed[-1]
        outcome = (
            "and the SLI recovered (verified)" if a["status"] == "verified" else f"(status: {a['status']})"
        )
        summary = (
            f"{first_alert} opened this incident. The remediator ran `{a['runbook']}` on `{a['target']}` "
            f"{offset(a['executed_at'])} after the first alert {outcome}."
        )
    else:
        summary = (
            f"{first_alert} opened this incident. No runbook's preconditions held, so no automated action "
            "was taken; the system recovered on its own or when the fault was removed."
        )
    env = Environment(autoescape=False, trim_blocks=False)
    return env.from_string(TEMPLATE).render(
        inc=inc,
        budget=budget,
        duration=duration,
        summary=summary,
        executed=executed,
        declined=declined,
        first_alert=first_alert,
        fmt=lambda t: t.strftime("%Y-%m-%d %H:%M:%S UTC"),
        clock=lambda t: t.strftime("%H:%M:%S"),
        offset=offset,
        pct=lambda v: f"{(v or 0):.2%}",
    )


def filename(incident: dict) -> str:
    opened = _ts(incident["opened_at"])
    slug = re.sub(r"[^a-z0-9]+", "-", incident["title"].split(":")[0].lower()).strip("-")
    return f"{opened:%Y-%m-%d}-incident-{incident['id']:03d}-{slug}.md"


def write_all(incidents: list[dict], out: Path, only_resolved: bool = True) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for inc in incidents:
        if only_resolved and inc["status"] != "resolved":
            continue
        path = out / filename(inc)
        path.write_text(render(inc))
        written.append(path)
    return written


def select_since(incidents: list[dict], since: str | None) -> list[dict]:
    if not since:
        return incidents
    cutoff = dt.datetime.fromisoformat(since)
    return [i for i in incidents if dt.datetime.fromisoformat(str(i["opened_at"])) >= cutoff]


def cli(argv: list[str]) -> None:
    ap = argparse.ArgumentParser(prog="remediator postmortem")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--dsn", help="read incidents straight from PostgreSQL")
    src.add_argument("--api", help="read incidents from the remediator API, e.g. http://127.0.0.1:8080")
    ap.add_argument("--host-header", default=None, help="Host header when going through an ingress")
    ap.add_argument("--out", default="docs/postmortems")
    ap.add_argument("--since", default=None, help="only incidents opened at/after this ISO-8601 time")
    args = ap.parse_args(argv)
    if args.dsn:
        from .store import PgStore

        store = PgStore(args.dsn)
        incidents = [store.get_incident(i["id"]) for i in store.list_incidents()]
    else:
        import httpx

        headers = {"Host": args.host_header} if args.host_header else {}
        with httpx.Client(base_url=args.api, headers=headers, timeout=30) as c:
            incidents = [c.get(f"/api/incidents/{i['id']}").json() for i in c.get("/api/incidents").json()]
    incidents = select_since(incidents, args.since)
    for path in write_all(incidents, Path(args.out)):
        print(f"wrote {path}")
