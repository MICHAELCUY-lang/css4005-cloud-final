"""Prove actual cross-zone pod recovery, restore VMs, then restore balanced placement."""

import argparse
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import boto3

from scripts.aws_remote import execute


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outage-seconds", type=int, default=390)
    parser.add_argument("--watch-seconds", type=int, default=540)
    args = parser.parse_args()
    if args.outage_seconds < 150 or args.watch_seconds < args.outage_seconds + 120:
        parser.error("Allow at least 150 seconds outage and 120 seconds recovery recording")
    p = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    namespace = p["prefix"]
    ec2 = boto3.client("ec2", region_name=p["region"])
    ids = [p["instances"][role] for role in ["agent_b", "replica"]]
    for reservation in ec2.describe_instances(InstanceIds=ids)["Reservations"]:
        for vm in reservation["Instances"]:
            tags = {t["Key"]: t["Value"] for t in vm.get("Tags", [])}
            if tags.get("Project") != namespace or vm["Placement"]["AvailabilityZone"] != "us-east-1b":
                raise ValueError("Drill accepts only the project's zone-B VMs")

    def command(*commands):
        return execute(p["server_id"], list(commands), namespace, p["region"])

    def observe():
        # Only public pod metadata/status is returned; no environment or Secret content.
        compact = (
            "import json,sys;d=json.load(sys.stdin);print(json.dumps(["
            "{'name':p['metadata']['name'],'uid':p['metadata']['uid'],"
            "'node':p['spec'].get('nodeName'),'deleting':bool(p['metadata'].get('deletionTimestamp')),"
            "'ready':any(c['type']=='Ready' and c['status']=='True' "
            "for c in p.get('status',{}).get('conditions',[]))} for p in d['items']]))"
        )
        return json.loads(command(f'k3s kubectl -n {namespace} get pods -o json | python3 -c "{compact}"'))

    before = [pod for pod in observe() if pod["ready"] and not pod["deleting"]]
    if (
        len(before) != 2
        or not any(pod["node"] == "ip-10-42-11-10" for pod in before)
        or not any(pod["node"].startswith("ip-10-42-10-") for pod in before)
    ):
        raise RuntimeError("Require two ready replicas including a real zone-B application pod")
    result = {
        "started_at": datetime.now(UTC).isoformat(),
        "prefix": namespace,
        "scope": "All project workload VMs in zone B stopped; physical AWS zone services remain available",
        "before": before,
        "stopped_ids": ids,
        "samples": [],
    }
    target = Path("evidence/zone-reschedule-drill.json")

    def save():
        target.write_text(json.dumps(result, indent=2), encoding="utf-8")

    save()
    watcher = subprocess.Popen(  # noqa: S603 - fixed test executable and project endpoint
        [
            sys.executable,
            "-m",
            "scripts.load_test",
            p["url"] + "/readyz",
            "--duration",
            str(args.watch_seconds),
            "--workers",
            "4",
            "--rps",
            "5",
            "--ca-cert",
            "build/lab-ca.pem",
            "--output",
            "evidence/zone-reschedule-availability.csv",
        ]
    )
    start = time.monotonic()
    try:
        ec2.stop_instances(InstanceIds=ids)
        result["stop_requested_at"] = datetime.now(UTC).isoformat()
        while time.monotonic() - start < args.outage_seconds:
            pods = observe()
            elapsed = round(time.monotonic() - start, 3)
            result["samples"].append({"at": datetime.now(UTC).isoformat(), "elapsed_seconds": elapsed, "pods": pods})
            ready = [pod for pod in pods if pod["ready"] and not pod["deleting"]]
            replacements = [pod for pod in ready if pod["uid"] not in {old["uid"] for old in before}]
            if len(ready) >= 2 and replacements and all(pod["node"].startswith("ip-10-42-10-") for pod in ready):
                result.setdefault("rescheduled_ready_seconds", elapsed)
                result.setdefault("rescheduled_pods", ready)
            save()
            time.sleep(20)
    finally:
        ec2.get_waiter("instance_stopped").wait(InstanceIds=ids)
        ec2.start_instances(InstanceIds=ids)
        result["restart_requested_at"] = datetime.now(UTC).isoformat()
        save()
    ec2.get_waiter("instance_running").wait(InstanceIds=ids)
    command(
        "k3s kubectl wait --for=condition=Ready node/ip-10-42-11-10 --timeout=240s",
        f"k3s kubectl -n {namespace} rollout restart deployment/campus-app",
        f"k3s kubectl -n {namespace} rollout status deployment/campus-app --timeout=240s",
    )
    result["after_recovery"] = [pod for pod in observe() if pod["ready"] and not pod["deleting"]]
    result["balanced_after_recovery"] = len({pod["node"] == "ip-10-42-11-10" for pod in result["after_recovery"]}) == 2
    result["completed_at"] = datetime.now(UTC).isoformat()
    result["passed"] = bool(result.get("rescheduled_ready_seconds")) and result["balanced_after_recovery"]
    save()
    watcher.wait(timeout=300)
    print("Cross-zone rescheduling proven:", result["passed"], "seconds:", result.get("rescheduled_ready_seconds"))


if __name__ == "__main__":
    main()
