#!/usr/bin/env bash
# Render postmortem drafts from the incident DB (via the remediator API) and RESULTS.md.
set -euo pipefail
cd "$(dirname "$0")/.."
PYTHON=${PYTHON:-python3}
INGRESS=${LAB_INGRESS:-http://127.0.0.1:8080}
PYTHONPATH=remediator "$PYTHON" -m remediator postmortem --api "$INGRESS" --host-header remediator.localhost \
  --out docs/postmortems
"$PYTHON" -m gameday.report
