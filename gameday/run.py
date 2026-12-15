"""GameDay runner: inject each experiment, watch alert -> remediation -> SLO recovery, record MTTD/MTTR."""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import yaml

from .core import Timeline, evaluate, results_table

ROOT = Path(__file__).resolve().parents[1]
NS = "shop"
CHAOS_KINDS = "podchaos,networkchaos,stresschaos,dnschaos,httpchaos"
KILL_STRESS = (
    "import os\nfor p in os.listdir('/proc'):\n  try:\n    c=open(f'/proc/{p}/cmdline','rb').read()\n"
    "    if b'while True' in c and p.isdigit(): os.kill(int(p),9)\n  except Exception: pass"
)


def log(msg: str) -> None:
    print(f"[{dt.datetime.now(dt.UTC):%H:%M:%S}] {msg}", flush=True)


class Lab:
    def __init__(self, ingress: str):
        self.http = httpx.Client(base_url=ingress, timeout=15)
        self.token = self._secret("sre", "remediator-api", "token")
        self.injected_at = 0.0

    # ---- kubectl ------------------------------------------------------------------------
    def kubectl(self, *args: str, stdin: str | None = None, check: bool = True) -> str:
        p = subprocess.run(["kubectl", *args], input=stdin, capture_output=True, text=True, timeout=180)
        if check and p.returncode != 0:
            raise RuntimeError(f"kubectl {' '.join(args)}: {p.stderr.strip()}")
        return p.stdout

    def _secret(self, ns: str, name: str, key: str) -> str:
        raw = self.kubectl("-n", ns, "get", "secret", name, "-o", f"jsonpath={{.data.{key}}}")
        return base64.b64decode(raw).decode()

    def pods(self, app: str) -> list[dict]:
        items = json.loads(self.kubectl("-n", NS, "get", "pods", "-l", f"app={app}", "-o", "json"))["items"]
        return [
            {"name": p["metadata"]["name"], "node": p["spec"].get("nodeName")}
            for p in items
            if p["status"].get("phase") == "Running" and not p["metadata"].get("deletionTimestamp")
        ]

    def pod_exec(self, pod: str, code: str) -> None:
        self.kubectl("-n", NS, "exec", pod, "--", "python", "-c", code, check=False)

    # ---- HTTP -----------------------------------------------------------------------------
    def prom(self, expr: str) -> list[tuple[dict, float]]:
        r = self.http.get("/api/v1/query", params={"query": expr}, headers={"Host": "prometheus.localhost"})
        r.raise_for_status()
        return [(s["metric"], float(s["value"][1])) for s in r.json()["data"]["result"]]

    def remediator(self, method: str, path: str, **kw):
        headers = {"Host": "remediator.localhost", "Authorization": f"Bearer {self.token}"}
        r = self.http.request(method, path, headers=headers, **kw)
        r.raise_for_status()
        return r.json()

    def healthy(self) -> float | None:
        res = self.prom("checkout:slo_healthy:rate1m")
        return res[0][1] if res else None

    def firing(self) -> set[str]:
        # Slow-burn tickets (6h/3d windows) outlive experiments by hours; they are not a steady-state signal.
        return {
            m["alertname"] for m, _ in self.prom('ALERTS{alertstate="firing",team="shop",severity!="ticket"}')
        }

    # ---- baseline -------------------------------------------------------------------------
    def reset(self) -> None:
        self.purge_chaos()
        for p in self.pods("cart"):
            self.pod_exec(
                p["name"],
                "import urllib.request as u; u.urlopen(u.Request("
                "'http://localhost:8080/admin/faults', method='DELETE'), timeout=3)",
            )
        for p in self.pods("frontend"):
            self.pod_exec(p["name"], KILL_STRESS)
        for node in self.kubectl("get", "nodes", "-o", "name").split():
            self.kubectl("uncordon", node.split("/")[1], check=False)
        self.kubectl("apply", "-k", str(ROOT / "deploy"))
        if "role:master" in self.kubectl(
            "-n",
            NS,
            "exec",
            "deploy/redis-b",
            "-c",
            "redis",
            "--",
            "redis-cli",
            "info",
            "replication",
            check=False,
        ):
            self.kubectl(
                "-n",
                NS,
                "exec",
                "deploy/redis-b",
                "-c",
                "redis",
                "--",
                "redis-cli",
                "REPLICAOF",
                "redis-a",
                "6379",
                check=False,
            )
        for d in self.kubectl("-n", NS, "get", "deploy", "-o", "name").split():
            self.kubectl("-n", NS, "rollout", "status", d, "--timeout=300s", check=False)

    def wait_steady(self, seconds: int, timeout: int = 900) -> None:
        log(f"waiting for {seconds}s of healthy SLO, no firing alerts and no open incident")
        start, since = time.time(), None
        while time.time() - start < timeout:
            ok = (
                self.healthy() == 1
                and not self.firing()
                and not any(i["status"] == "open" for i in self.remediator("GET", "/api/incidents"))
            )
            since = (since or time.time()) if ok else None
            if since and time.time() - since >= seconds:
                return
            time.sleep(5)
        raise TimeoutError("lab did not reach steady state")

    # ---- faults ---------------------------------------------------------------------------
    def target_node(self, app: str) -> str:
        pods = self.pods(app)
        nodes = {p["node"] for p in pods}
        if len(nodes) < 2:
            raise RuntimeError(f"{app} pods are all on one node; the bad-node scenario needs two")
        return sorted(pods, key=lambda p: p["name"])[0]["node"]

    def apply_chaos(self, file: str, node: str | None, timeout: int) -> tuple[str, bool]:
        text = (ROOT / file).read_text().replace("${TARGET_NODE}", node or "")
        doc = yaml.safe_load(text)
        kind, name = doc["kind"].lower(), doc["metadata"]["name"]
        self.kubectl("apply", "-f", "-", stdin=text)
        deadline = time.time() + timeout
        while time.time() < deadline:
            conds = json.loads(self.kubectl("-n", NS, "get", kind, name, "-o", "json"))["status"].get(
                "conditions", []
            )
            if any(c["type"] == "AllInjected" and c["status"] == "True" for c in conds):
                return f"{kind}/{name}", True
            time.sleep(2)
        return f"{kind}/{name}", False

    def purge_chaos(self, timeout: float = 20) -> None:
        """Delete every chaos object and make sure nothing is left behind.

        A chaos object whose injection failed (e.g. netem missing) cannot recover either, so its
        finalizer never clears. Chaos Mesh merges all NetworkChaos on a pod into one
        PodNetworkChaos, so such a leftover breaks the *next* fault on that pod as well.
        """
        self.kubectl("-n", NS, "delete", CHAOS_KINDS, "--all", "--wait=false", check=False)

        def left() -> list[str]:
            return self.kubectl("-n", NS, "get", CHAOS_KINDS, "-o", "name", check=False).split()

        deadline = time.time() + timeout
        while time.time() < deadline and left():
            time.sleep(2)
        for obj in left():
            log(f"{obj} is stuck on its finalizer (recovery failed); removing it by force")
            self.kubectl(
                "-n", NS, "patch", obj, "--type=merge", "-p", '{"metadata":{"finalizers":null}}', check=False
            )
        for obj in self.kubectl("-n", NS, "get", "podnetworkchaos", "-o", "name", check=False).split():
            # an empty spec makes chaos-daemon remove whatever tc/iptables rules it still holds
            empty = '{"spec":{"tcs":null,"iptables":null,"ipsets":null}}'
            self.kubectl("-n", NS, "patch", obj, "--type=merge", "-p", empty, check=False)
        time.sleep(5)
        self.kubectl("-n", NS, "delete", "podnetworkchaos", "--all", "--wait=false", check=False)

    def inject(self, exp: dict, cfg: dict) -> str:
        """Apply the fault; self.injected_at is when the fault that actually took effect was applied
        (a failed native Chaos Mesh attempt and its cleanup do not count toward MTTD/MTTR)."""
        self.injected_at = time.time()
        if "patch" in exp:
            p = exp["patch"]
            self.kubectl(
                "-n",
                NS,
                "patch",
                "deployment",
                p["deployment"],
                "--type",
                "strategic",
                "--patch-file",
                str(ROOT / p["file"]),
            )
            return "deploy patch (kubectl)"
        node = self.target_node(exp["target_node_of"]) if exp.get("target_node_of") else None
        obj, injected = self.apply_chaos(exp["file"], node, cfg["inject_timeout_seconds"])
        if injected:
            return f"chaos mesh {obj.split('/')[0]}" + (f" on {node}" if node else "")
        fb = exp.get("fallback")
        self.purge_chaos()
        if not fb:
            raise RuntimeError(f"{obj} was not injected and no fallback is defined")
        log(f"{obj} could not inject on this host; using fallback {fb['type']}")
        self.injected_at = time.time()
        if fb["type"] == "chaos":
            obj, ok = self.apply_chaos(fb["file"], node, cfg["inject_timeout_seconds"])
            if not ok:
                raise RuntimeError(f"fallback {obj} was not injected either")
            return f"fallback: chaos mesh {obj.split('/')[0]}"
        if fb["type"] == "pod-fault-latency":
            body = json.dumps({"latency_ms": fb["latency_ms"], "duration_s": exp["fault_seconds"]})
            for p in self.pods(fb["app"]):
                if p["node"] == node:
                    self.pod_exec(
                        p["name"],
                        f"import urllib.request as u; u.urlopen(u.Request("
                        f"'http://localhost:8080/admin/faults', data=b'{body}', method='POST', "
                        f"headers={{'Content-Type': 'application/json'}}), timeout=3)",
                    )
            return f"fallback: in-pod +{fb['latency_ms']}ms on {node}"
        if fb["type"] == "exec-cpu-stress":
            burn = (
                f"for i in $(seq {fb['workers']}); do setsid nohup timeout {exp['fault_seconds']} "
                "python -c 'while True: pass' >/dev/null 2>&1 & done"
            )
            for p in self.pods(fb["app"]):
                self.kubectl("-n", NS, "exec", p["name"], "--", "sh", "-c", burn, check=False)
            return f"fallback: {fb['workers']} busy loops per {fb['app']} container"
        raise ValueError(fb["type"])

    def remove_fault(self, exp: dict) -> None:
        self.purge_chaos()
        if exp.get("fallback", {}).get("type") == "pod-fault-latency":
            for p in self.pods("cart"):
                self.pod_exec(
                    p["name"],
                    "import urllib.request as u; u.urlopen(u.Request("
                    "'http://localhost:8080/admin/faults', method='DELETE'), timeout=3)",
                )
        if exp.get("fallback", {}).get("type") == "exec-cpu-stress":
            for p in self.pods("frontend"):
                self.pod_exec(p["name"], KILL_STRESS)
        if "patch" in exp:
            env = self.kubectl(
                "-n",
                NS,
                "get",
                "deploy",
                exp["patch"]["deployment"],
                "-o",
                "jsonpath={.spec.template.spec.containers[0].env}",
            )
            if '"0.3"' in env:  # nobody rolled back: the "human" reverts it now
                self.kubectl("apply", "-k", str(ROOT / "deploy" / "shop"))


def run_experiment(lab: Lab, exp: dict, cfg: dict) -> dict:
    name, max_minutes = exp["name"], exp.get("max_minutes", cfg["max_minutes"])
    log(f"=== {name}: resetting baseline")
    lab.reset()
    lab.wait_steady(cfg["steady_seconds"], cfg.get("steady_timeout_seconds", 900))
    variant = lab.inject(exp, cfg)
    t0 = lab.injected_at
    started = dt.datetime.fromtimestamp(t0, dt.UTC)
    log(f"{name}: fault injected ({variant}) at T0={started:%H:%M:%S}")
    tl = Timeline()
    fault_s = exp["fault_seconds"]
    approved: set[int] = set()
    hard_stop = max(max_minutes * 60, fault_s + 60) + 60
    while True:
        t = time.time() - t0
        try:
            for a in lab.firing():
                if a not in tl.alerts:
                    log(f"{name}: alert {a} firing at T+{t:.0f}s")
                tl.saw_alert(a, t)
            tl.record_health(t, lab.healthy())
            for a in lab.remediator("GET", "/api/approvals"):
                created = dt.datetime.fromisoformat(a["created_at"])
                if (
                    a["id"] not in approved
                    and (dt.datetime.now(dt.UTC) - created).total_seconds() >= cfg["approve_after_seconds"]
                ):
                    lab.remediator(
                        "POST", f"/api/approvals/{a['id']}/approve", json={"approver": "gameday-oncall"}
                    )
                    approved.add(a["id"])
                    log(f"{name}: approved action #{a['id']} ({a['runbook']} on {a['target']}) at T+{t:.0f}s")
        except (httpx.HTTPError, RuntimeError) as exc:
            log(f"{name}: poll error {exc!r}")
        if fault_s and tl.fault_removed_at is None and t >= fault_s:
            lab.remove_fault(exp)
            tl.fault_removed_at = t
            log(f"{name}: fault removed at T+{t:.0f}s")
        recovered = tl.recovered_at() is not None or (tl.impact_start is None and t > 120)
        settled = t >= (fault_s + 30 if fault_s else 120)
        # Negative controls (no alert expected) watch for 5 minutes in case a slow alert still fires.
        quiet_enough = bool(tl.alerts) or (not exp["expect_alerts"] and t >= 300)
        if (recovered and settled and quiet_enough) or t > hard_stop:
            break
        time.sleep(5)
    if tl.fault_removed_at is None:
        lab.remove_fault(exp)
    # An action that is still "executed" is mid-verification: give the remediator time to finish
    # (runbook verify timeouts are up to 10 min) so the record holds its final status.
    settle_deadline = time.time() + 600
    actions = lab.remediator("GET", "/api/actions", params={"since": started.isoformat()})
    while any(a["status"] == "executed" for a in actions) and time.time() < settle_deadline:
        time.sleep(5)
        actions = lab.remediator("GET", "/api/actions", params={"since": started.isoformat()})
    for a in actions:
        executed = a.get("executed_at")
        tl.actions.append(
            {
                "runbook": a["runbook"],
                "target": a["target"],
                "status": a["status"],
                "approved_by": a["approved_by"],
                "executed_at_s": (dt.datetime.fromisoformat(executed).timestamp() - t0) if executed else None,
            }
        )
    result = evaluate(name, variant, exp["expect_alerts"], exp["expect_runbook"], max_minutes, tl).to_dict()
    result["started_at"] = started.isoformat()
    log(f"{name}: {'PASS' if result['passed'] else 'FAIL'} {result['checks']}")
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--experiment", default="all", help="all, a name, or comma-separated names")
    ap.add_argument("--max-minutes", type=float, default=None, help="N: SLO must recover within N minutes")
    ap.add_argument("--plan", default=str(ROOT / "chaos" / "gameday.yaml"))
    args = ap.parse_args(argv)
    plan = yaml.safe_load(Path(args.plan).read_text())
    cfg = plan["defaults"]
    if args.max_minutes:
        cfg["max_minutes"] = args.max_minutes
    wanted = set(args.experiment.split(","))
    selected = [e for e in plan["experiments"] if "all" in wanted or e["name"] in wanted]
    if not selected:
        sys.exit(f"unknown experiment {args.experiment}")
    lab = Lab(os.getenv("LAB_INGRESS", "http://127.0.0.1:8080"))
    out = ROOT / "gameday" / "results"
    latest_path = out / "latest.json"
    latest = json.loads(latest_path.read_text()) if latest_path.exists() else {}
    results = []
    for exp in selected:
        try:
            res = run_experiment(lab, exp, cfg)
        except Exception as exc:  # record, keep going with the next experiment
            log(f"{exp['name']}: ERROR {exc!r}")
            res = {"name": exp["name"], "error": repr(exc), "passed": False}
        results.append(res)
        latest[exp["name"]] = res
        latest_path.write_text(json.dumps(latest, indent=2, default=str) + "\n")
    lab.reset()
    ok = [r for r in results if "error" not in r]
    if ok:
        print(results_table(ok))
    failed = [r["name"] for r in results if not r["passed"]]
    log(
        f"GameDay done: {len(results) - len(failed)}/{len(results)} passed"
        + (f"; failed: {failed}" if failed else "")
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
