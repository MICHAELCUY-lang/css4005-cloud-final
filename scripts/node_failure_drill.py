"""Stop only project zone-B workload VMs, observe recovery, then restore both VMs."""

import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import boto3

from scripts.aws_remote import execute


def main():
    p = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    ec2 = boto3.client("ec2", region_name=p["region"])
    cw = boto3.client("cloudwatch", region_name=p["region"])
    ids = [p["instances"]["agent_b"], p["instances"]["replica"]]
    reservations = ec2.describe_instances(InstanceIds=ids)["Reservations"]
    for reservation in reservations:
        for instance in reservation["Instances"]:
            tags = {t["Key"]: t["Value"] for t in instance.get("Tags", [])}
            if tags.get("Project") != p["prefix"] or instance["Placement"]["AvailabilityZone"] != "us-east-1b":
                raise ValueError("Refusing to stop a VM outside the project's zone B")
    result = {
        "started_at": datetime.now(UTC).isoformat(),
        "stopped_roles": ["agent_b", "replica"],
        "scope": "Simulated outage of workload VMs in zone B, not a physical AWS AZ outage",
        "samples": [],
    }
    output = Path("evidence/zone-b-drill.json")
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    watcher = subprocess.Popen(  # noqa: S603 - fixed argv; endpoint comes from this project's Terraform output
        [
            sys.executable,
            "-m",
            "scripts.load_test",
            p["url"] + "/readyz",
            "--duration",
            "540",
            "--workers",
            "4",
            "--rps",
            "5",
            "--ca-cert",
            "build/lab-ca.pem",
            "--output",
            "evidence/zone-b-availability.csv",
        ]
    )
    try:
        ec2.stop_instances(InstanceIds=ids)
        start = time.monotonic()
        while time.monotonic() - start < 390:
            compact = (
                'import json,sys; a=json.load(sys.stdin); print(json.dumps({"items":['
                '{"metadata":{"name":p["metadata"]["name"],'
                '"deletionTimestamp":p["metadata"].get("deletionTimestamp")},'
                '"spec":{"nodeName":p["spec"].get("nodeName")},'
                '"status":{"conditions":p.get("status",{}).get("conditions",[])}} for p in a["items"]]}))'
            )
            pods = execute(
                p["server_id"],
                ["k3s kubectl -n ci-bryan-final get pods -o json | python3 -c '" + compact + "'"],
                p["prefix"],
                p["region"],
            )
            pods = json.loads(pods)["items"]
            alarms = cw.describe_alarms(AlarmNames=[p["prefix"] + "-unhealthy"])["MetricAlarms"]
            result["samples"].append(
                {
                    "at": datetime.now(UTC).isoformat(),
                    "elapsed_seconds": round(time.monotonic() - start, 1),
                    "alarm": alarms[0]["StateValue"],
                    "pods": [
                        {
                            "name": pod["metadata"]["name"],
                            "node": pod["spec"].get("nodeName"),
                            "deleting": bool(pod["metadata"].get("deletionTimestamp")),
                            "ready": any(
                                c["type"] == "Ready" and c["status"] == "True"
                                for c in pod.get("status", {}).get("conditions", [])
                            ),
                        }
                        for pod in pods
                    ],
                }
            )
            output.write_text(json.dumps(result, indent=2), encoding="utf-8")
            time.sleep(25)
    finally:
        ec2.get_waiter("instance_stopped").wait(InstanceIds=ids, WaiterConfig={"Delay": 5, "MaxAttempts": 40})
        ec2.start_instances(InstanceIds=ids)
        result["restart_requested_at"] = datetime.now(UTC).isoformat()
        output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    ec2.get_waiter("instance_running").wait(InstanceIds=ids)
    execute(
        p["server_id"],
        [
            "k3s kubectl wait --for=condition=Ready node/ip-10-42-11-10 --timeout=180s",
            "k3s kubectl -n ci-bryan-final rollout status deployment/campus-app --timeout=180s",
        ],
        p["prefix"],
        p["region"],
    )
    result["completed_at"] = datetime.now(UTC).isoformat()
    result["vms_running"] = True
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    watcher.wait()
    print("Zone-B workload VM drill completed; both VMs restarted.")


if __name__ == "__main__":
    main()
