"""Apply the persisted Grafana startup and capacity settings to an in-progress install."""

import json
import subprocess

patch = {"spec": {"template": {"spec": {
    "nodeSelector": {"node-role.kubernetes.io/control-plane": "true"},
    "containers": [{"name": "grafana", "resources": {
        "requests": {"memory": "256Mi", "cpu": "100m"}, "limits": {"memory": "768Mi", "cpu": "1000m"}},
        "livenessProbe": {"httpGet": {"path": "/api/health", "port": 3000}, "initialDelaySeconds": 240,
            "timeoutSeconds": 10, "periodSeconds": 20, "failureThreshold": 10},
        "readinessProbe": {"httpGet": {"path": "/api/health", "port": 3000}, "timeoutSeconds": 5}}],
}}}}
subprocess.run(["k3s", "kubectl", "-n", "monitoring", "patch", "deployment", "monitoring-grafana",
                "--type=strategic", "--patch", json.dumps(patch)], check=True)
