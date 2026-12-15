"""Render RESULTS.md from gameday/results/latest.json (measured numbers only)."""

from __future__ import annotations

import json
import statistics
from pathlib import Path

from .core import fmt_seconds, results_table

ROOT = Path(__file__).resolve().parents[1]
INTRO = """# GameDay results

Measured by `make gameday` on a local k3d cluster (1 server + 2 agents). Every number below
comes from `gameday/results/latest.json`; regenerate this file with `make report`.

- **MTTD**: fault injection → first `team=shop` alert *firing* in Prometheus (rules evaluate
  every 10s with `for:` of 10-45s; the runner polls every 5s).
- **MTTR**: fault injection → the 1-minute client-side checkout SLI meets **both** SLO targets
  again (error ratio ≤ 0.5 % and p95 < 400 ms) for two consecutive polls. Includes up to ~60s
  of lag from the 1-minute window.
- **Time to action**: fault injection → the expected runbook's action executed (risky runbooks
  include a simulated on-call approval 10s after the request).
- **Pass**: expected alert fired → expected runbook acted (or, for `none`, nothing was
  touched) → SLO recovered within N = 10 minutes.
"""


def render(latest: dict, postmortems: list[str]) -> str:
    order = [e for e in latest.values() if "error" not in e]
    errored = [e for e in latest.values() if "error" in e]
    mttd = [r["mttd_s"] for r in order if r["mttd_s"] is not None]
    mttr = [r["mttr_s"] for r in order if r["impact_start_s"] is not None and r["mttr_s"] is not None]
    auto = [r for r in order if r["expect_runbook"] != "none"]
    passed = sum(1 for r in order if r["passed"])
    lines = [
        *INTRO.splitlines(),
        "## Summary",
        "",
        f"- Experiments passed: **{passed}/{len(order)}**"
        + (f" ({len(errored)} errored)" if errored else ""),
        f"- Median MTTD: **{fmt_seconds(statistics.median(mttd)) if mttd else '—'}**"
        f" (range {fmt_seconds(min(mttd)) if mttd else '—'} – {fmt_seconds(max(mttd)) if mttd else '—'})",
        "- Median MTTR across experiments with SLO impact: "
        f"**{fmt_seconds(statistics.median(mttr)) if mttr else '—'}**",
        f"- Experiments with an automated fix: {len(auto)}; verified by the remediator: "
        f"{sum(1 for r in auto if any(a['status'] == 'verified' for a in r['actions']))}",
        "",
        "## Per experiment",
        "",
        results_table(order),
        "",
    ]
    for r in order:
        alerts = ", ".join(
            f"{k} (T+{fmt_seconds(v)})" for k, v in sorted(r["alerts"].items(), key=lambda kv: kv[1])
        )
        acts = (
            "; ".join(
                f"{a['runbook']} on `{a['target']}` → {a['status']}"
                + (f" (approved by {a['approved_by']})" if a.get("approved_by") else "")
                for a in r["actions"]
            )
            or "none"
        )
        lines += [
            f"### {r['name']}",
            "",
            f"- Started: {r['started_at']}",
            f"- Fault: {r['variant']}",
            f"- Alerts: {alerts or 'none'}",
            f"- Remediator actions: {acts}",
            f"- Checks: {', '.join(f'{k}={v}' for k, v in r['checks'].items())}",
            "",
        ]
    for e in errored:
        lines += [f"### {e['name']} (errored)", "", f"- {e['error']}", ""]
    if postmortems:
        lines += ["## Postmortem drafts", ""] + [f"- [{p}](docs/postmortems/{p})" for p in postmortems] + [""]
    return "\n".join(lines)


def main() -> None:
    latest = json.loads((ROOT / "gameday" / "results" / "latest.json").read_text())
    pms = sorted(p.name for p in (ROOT / "docs" / "postmortems").glob("2*.md"))
    (ROOT / "RESULTS.md").write_text(render(latest, pms))
    print("wrote RESULTS.md")


if __name__ == "__main__":
    main()
