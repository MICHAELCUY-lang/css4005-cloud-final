"""Remove one application pod and measure replacement readiness without exposing pod secrets."""

import json
import subprocess
import time
from datetime import datetime, timezone


def pods():
    raw = subprocess.run(["k3s", "kubectl", "-n", "ci-bryan-final", "get", "pods", "-o", "json"],
                         check=True, capture_output=True, text=True)
    return [{"name": p["metadata"]["name"], "uid": p["metadata"]["uid"], "node": p["spec"].get("nodeName"),
             "deleting": bool(p["metadata"].get("deletionTimestamp")),
             "ready": any(c["type"] == "Ready" and c["status"] == "True"
                          for c in p.get("status", {}).get("conditions", []))} for p in json.loads(raw.stdout)["items"]]


before = [p for p in pods() if p["ready"] and not p["deleting"]]
if len(before) < 2:
    raise RuntimeError("Two ready pods are required before the drill")
target = before[0]
started = time.monotonic()
timestamp = datetime.now(timezone.utc).isoformat()
subprocess.run(["k3s", "kubectl", "-n", "ci-bryan-final", "delete", "pod", target["name"], "--wait=false"],
               check=True, capture_output=True)
while time.monotonic() - started < 120:
    after = [p for p in pods() if p["ready"] and not p["deleting"]]
    if len(after) >= 2 and any(p["uid"] not in {q["uid"] for q in before} for p in after):
        print(json.dumps({"started_at": timestamp, "removed_pod": target, "before": before, "after": after,
                          "replacement_ready_seconds": round(time.monotonic() - started, 3)}, indent=2))
        break
    time.sleep(2)
else:
    raise TimeoutError("Pod replacement did not become ready")
