"""The remediator's RBAC must land in the namespace it acts on and cover what the Kube adapter calls."""

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
NEEDED = {  # (apiGroup, resource) -> verbs used by remediator/deps.py
    ("", "pods"): {"list", "delete"},
    ("", "services"): {"get", "patch"},
    ("apps", "deployments"): {"get", "patch", "update"},
    ("apps", "deployments/scale"): {"patch"},
    ("apps", "replicasets"): {"list"},
}


@pytest.mark.skipif(not shutil.which("kubectl"), reason="kubectl not installed")
def test_remediator_role_is_in_shop_namespace_and_sufficient():
    out = subprocess.run(
        ["kubectl", "kustomize", str(ROOT / "deploy")], capture_output=True, text=True, check=True
    )
    docs = [d for d in yaml.safe_load_all(out.stdout) if d]
    roles = [d for d in docs if d["kind"] == "Role" and d["metadata"]["name"] == "remediator"]
    assert [r["metadata"]["namespace"] for r in roles] == ["shop"]
    granted = {
        (g, res): set(rule["verbs"])
        for rule in roles[0]["rules"]
        for g in rule["apiGroups"]
        for res in rule["resources"]
    }
    for key, verbs in NEEDED.items():
        assert verbs <= granted.get(key, set()), key
    binding = next(d for d in docs if d["kind"] == "RoleBinding" and d["metadata"]["name"] == "remediator")
    assert binding["metadata"]["namespace"] == "shop"
    assert binding["subjects"] == [{"kind": "ServiceAccount", "name": "remediator", "namespace": "sre"}]
    nodes = next(
        d for d in docs if d["kind"] == "ClusterRole" and d["metadata"]["name"] == "sre-remediator-nodes"
    )
    assert {"list", "patch"} <= set(nodes["rules"][0]["verbs"])
