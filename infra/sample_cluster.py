"""Sample real HPA and pod placement while external load is applied."""

import argparse
import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path


def get(resource):
    response = subprocess.run(["k3s", "kubectl", "-n", "ci-bryan-final", "get", resource,
        "-o", "json", "--request-timeout=10s"], capture_output=True, text=True)
    return json.loads(response.stdout) if response.returncode == 0 else {}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=420)
    args = parser.parse_args()
    samples = []
    deadline = time.monotonic() + args.duration
    while time.monotonic() < deadline:
        hpa = get("hpa/campus-app").get("status", {})
        pods = get("pods").get("items", [])
        samples.append({"timestamp": datetime.now(timezone.utc).isoformat(),
            "current_replicas": hpa.get("currentReplicas"), "desired_replicas": hpa.get("desiredReplicas"),
            "metrics": hpa.get("currentMetrics", []),
            "nodes": sorted({p["spec"].get("nodeName", "pending") for p in pods}),
            "ready_pods": sum(any(c.get("type") == "Ready" and c.get("status") == "True"
                                  for c in p.get("status", {}).get("conditions", [])) for p in pods)})
        time.sleep(10)
    Path("/opt/cloud-final/hpa-samples.json").write_text(json.dumps(samples, indent=2))
    print(json.dumps(samples))


if __name__ == "__main__":
    main()
