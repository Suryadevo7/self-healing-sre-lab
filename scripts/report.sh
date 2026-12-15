#!/usr/bin/env bash
# Render postmortem drafts from the incident DB (via the remediator API) and RESULTS.md.
set -euo pipefail
cd "$(dirname "$0")/.."
PYTHON=${PYTHON:-python3}
INGRESS=${LAB_INGRESS:-http://127.0.0.1:8080}
# Default scope: incidents of the GameDay recorded in gameday/results/latest.json (SINCE=... to override).
SINCE=${SINCE:-$("$PYTHON" -c 'import json; print(min(r["started_at"] for r in json.load(open("gameday/results/latest.json")).values() if "started_at" in r))' 2>/dev/null || true)}
PYTHONPATH=remediator "$PYTHON" -m remediator postmortem --api "$INGRESS" --host-header remediator.localhost \
  --out docs/postmortems ${SINCE:+--since "$SINCE"}
"$PYTHON" -m gameday.report
