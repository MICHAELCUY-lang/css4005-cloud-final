"""Back up stale Helm metadata from the interrupted first install before reinstalling its owned resources."""

import json
import os
import subprocess
from pathlib import Path

environment = {**os.environ, "KUBECONFIG": "/etc/rancher/k3s/k3s.yaml"}
releases = json.loads(subprocess.run(["helm", "list", "-n", "monitoring", "--all", "-o", "json"],
                                    capture_output=True, text=True, env=environment, check=True).stdout)
release = next((r for r in releases if r["name"] == "monitoring"), None)
if release and release["status"] == "pending-install" and release["revision"] == "1":
    active = subprocess.run(["pgrep", "-f", "^helm (install|upgrade).*monitoring"], capture_output=True)
    if active.returncode == 0:
        raise RuntimeError("An actual Helm install is still running; refusing metadata recovery")
    name = "sh.helm.release.v1.monitoring.v1"
    backup = subprocess.run(["k3s", "kubectl", "-n", "monitoring", "get", "secret", name, "-o", "json"],
                             capture_output=True, check=True).stdout
    path = Path("/opt/cloud-final/helm-release-before-recovery.json")
    path.write_bytes(backup)
    path.chmod(0o600)
    subprocess.run(["k3s", "kubectl", "-n", "monitoring", "delete", "secret", name], check=True)
    print("Backed up and removed only stale first-install Helm metadata; runtime workloads were preserved.")
else:
    print("No stale initial-install metadata requires recovery.")
