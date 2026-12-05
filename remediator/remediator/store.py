"""Incident/action records. PgStore in the cluster, MemoryStore in tests -- same interface."""

from __future__ import annotations

import datetime as dt
import itertools
import json
import threading
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
  id SERIAL PRIMARY KEY,
  namespace TEXT NOT NULL,
  title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',
  opened_at TIMESTAMPTZ NOT NULL,
  resolved_at TIMESTAMPTZ,
  impact_minutes DOUBLE PRECISION,
  error_budget_used JSONB,
  summary JSONB
);
CREATE TABLE IF NOT EXISTS incident_events (
  id SERIAL PRIMARY KEY,
  incident_id INT NOT NULL REFERENCES incidents(id),
  at TIMESTAMPTZ NOT NULL,
  kind TEXT NOT NULL,
  message TEXT NOT NULL,
  data JSONB
);
CREATE TABLE IF NOT EXISTS actions (
  id SERIAL PRIMARY KEY,
  incident_id INT REFERENCES incidents(id),
  runbook TEXT NOT NULL,
  target TEXT,
  status TEXT NOT NULL,
  reason TEXT,
  dry_run BOOLEAN NOT NULL DEFAULT false,
  requires_approval BOOLEAN NOT NULL DEFAULT false,
  approved_by TEXT,
  created_at TIMESTAMPTZ NOT NULL,
  decided_at TIMESTAMPTZ,
  executed_at TIMESTAMPTZ,
  verified_at TIMESTAMPTZ,
  result TEXT,
  details JSONB
);
CREATE INDEX IF NOT EXISTS actions_runbook_created ON actions (runbook, created_at);
"""

ACTION_FIELDS = (
    "id incident_id runbook target status reason dry_run requires_approval approved_by created_at "
    "decided_at executed_at verified_at result details"
).split()
INCIDENT_FIELDS = (
    "id namespace title status opened_at resolved_at impact_minutes error_budget_used summary".split()
)
EVENT_FIELDS = "id incident_id at kind message data".split()


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class MemoryStore:
    def __init__(self):
        self.incidents: dict[int, dict] = {}
        self.events: list[dict] = []
        self.actions: dict[int, dict] = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    def open_incident(self, namespace: str, title: str, at: dt.datetime) -> int:
        with self._lock:
            i = next(self._ids)
            self.incidents[i] = dict(
                zip(INCIDENT_FIELDS, [i, namespace, title, "open", at, None, None, None, None], strict=True)
            )
            return i

    def get_open_incident(self, namespace: str) -> dict | None:
        return next(
            (i for i in self.incidents.values() if i["namespace"] == namespace and i["status"] == "open"),
            None,
        )

    def add_event(
        self,
        incident_id: int,
        kind: str,
        message: str,
        data: dict | None = None,
        at: dt.datetime | None = None,
    ) -> None:
        with self._lock:
            self.events.append(
                {
                    "id": next(self._ids),
                    "incident_id": incident_id,
                    "at": at or now(),
                    "kind": kind,
                    "message": message,
                    "data": data or {},
                }
            )

    def close_incident(
        self,
        incident_id: int,
        resolved_at: dt.datetime,
        impact_minutes: float,
        error_budget_used: dict,
        summary: dict,
    ) -> None:
        self.incidents[incident_id].update(
            status="resolved",
            resolved_at=resolved_at,
            impact_minutes=impact_minutes,
            error_budget_used=error_budget_used,
            summary=summary,
        )

    def create_action(self, **fields: Any) -> int:
        with self._lock:
            i = next(self._ids)
            row = dict.fromkeys(ACTION_FIELDS)
            row.update(fields, id=i, created_at=fields.get("created_at") or now())
            row["details"] = row["details"] or {}
            self.actions[i] = row
            return i

    def update_action(self, action_id: int, **fields: Any) -> None:
        self.actions[action_id].update(fields)

    def get_action(self, action_id: int) -> dict | None:
        return self.actions.get(action_id)

    def list_actions(self, since: dt.datetime | None = None, status: str | None = None) -> list[dict]:
        return [
            a
            for a in self.actions.values()
            if (since is None or a["created_at"] >= since) and (status is None or a["status"] == status)
        ]

    def count_actions(self, runbook: str, since: dt.datetime, statuses: tuple[str, ...]) -> int:
        return sum(
            1
            for a in self.actions.values()
            if a["runbook"] == runbook and a["created_at"] >= since and a["status"] in statuses
        )

    def last_action(self, runbook: str, target: str, statuses: tuple[str, ...]) -> dict | None:
        rows = [
            a
            for a in self.actions.values()
            if a["runbook"] == runbook and a["target"] == target and a["status"] in statuses
        ]
        return max(rows, key=lambda a: a["created_at"]) if rows else None

    def list_incidents(self) -> list[dict]:
        return sorted(self.incidents.values(), key=lambda i: i["id"], reverse=True)

    def get_incident(self, incident_id: int) -> dict | None:
        inc = self.incidents.get(incident_id)
        if inc is None:
            return None
        return {
            **inc,
            "events": sorted(
                [e for e in self.events if e["incident_id"] == incident_id], key=lambda e: e["at"]
            ),
            "actions": sorted(
                [a for a in self.actions.values() if a["incident_id"] == incident_id],
                key=lambda a: a["created_at"],
            ),
        }


class PgStore:
    """PostgreSQL-backed store (one connection guarded by a lock: low write volume)."""

    def __init__(self, dsn: str):
        import psycopg
        from psycopg.rows import dict_row

        self.conn = psycopg.connect(dsn, autocommit=True, row_factory=dict_row)
        self._lock = threading.Lock()
        with self._lock:
            self.conn.execute(SCHEMA)

    def _q(self, sql: str, params: tuple = (), one: bool = False, fetch: bool = True):
        with self._lock:
            cur = self.conn.execute(sql, params)
            if not fetch:
                return None
            return cur.fetchone() if one else cur.fetchall()

    @staticmethod
    def _j(v):
        from psycopg.types.json import Jsonb

        return Jsonb(v) if v is not None else None

    def open_incident(self, namespace, title, at):
        return self._q(
            "INSERT INTO incidents (namespace, title, opened_at) VALUES (%s,%s,%s) RETURNING id",
            (namespace, title, at),
            one=True,
        )["id"]

    def get_open_incident(self, namespace):
        return self._q(
            "SELECT * FROM incidents WHERE namespace=%s AND status='open' ORDER BY id DESC LIMIT 1",
            (namespace,),
            one=True,
        )

    def add_event(self, incident_id, kind, message, data=None, at=None):
        self._q(
            "INSERT INTO incident_events (incident_id, at, kind, message, data) VALUES (%s,%s,%s,%s,%s)",
            (incident_id, at or now(), kind, message, self._j(data or {})),
            fetch=False,
        )

    def close_incident(self, incident_id, resolved_at, impact_minutes, error_budget_used, summary):
        self._q(
            "UPDATE incidents SET status='resolved', resolved_at=%s, impact_minutes=%s, "
            "error_budget_used=%s, summary=%s WHERE id=%s",
            (resolved_at, impact_minutes, self._j(error_budget_used), self._j(summary), incident_id),
            fetch=False,
        )

    def create_action(self, **f):
        f = {**f, "created_at": f.get("created_at") or now()}
        f["details"] = self._j(json.loads(json.dumps(f.get("details") or {}, default=str)))
        cols = list(f)
        sql = f"INSERT INTO actions ({','.join(cols)}) VALUES ({','.join(['%s'] * len(cols))}) RETURNING id"
        return self._q(sql, tuple(f[c] for c in cols), one=True)["id"]

    def update_action(self, action_id, **f):
        if "details" in f:
            f["details"] = self._j(json.loads(json.dumps(f["details"], default=str)))
        sets = ",".join(f"{k}=%s" for k in f)
        self._q(f"UPDATE actions SET {sets} WHERE id=%s", (*f.values(), action_id), fetch=False)

    def get_action(self, action_id):
        return self._q("SELECT * FROM actions WHERE id=%s", (action_id,), one=True)

    def list_actions(self, since=None, status=None):
        return self._q(
            "SELECT * FROM actions WHERE (%s::timestamptz IS NULL OR created_at >= %s) "
            "AND (%s::text IS NULL OR status = %s) ORDER BY id",
            (since, since, status, status),
        )

    def count_actions(self, runbook, since, statuses):
        return self._q(
            "SELECT count(*) AS n FROM actions WHERE runbook=%s AND created_at >= %s AND status = ANY(%s)",
            (runbook, since, list(statuses)),
            one=True,
        )["n"]

    def last_action(self, runbook, target, statuses):
        return self._q(
            "SELECT * FROM actions WHERE runbook=%s AND target=%s AND status = ANY(%s) "
            "ORDER BY created_at DESC LIMIT 1",
            (runbook, target, list(statuses)),
            one=True,
        )

    def list_incidents(self):
        return self._q("SELECT * FROM incidents ORDER BY id DESC")

    def get_incident(self, incident_id):
        inc = self._q("SELECT * FROM incidents WHERE id=%s", (incident_id,), one=True)
        if inc is None:
            return None
        inc["events"] = self._q(
            "SELECT * FROM incident_events WHERE incident_id=%s ORDER BY at, id", (incident_id,)
        )
        inc["actions"] = self._q(
            "SELECT * FROM actions WHERE incident_id=%s ORDER BY created_at, id", (incident_id,)
        )
        return inc
