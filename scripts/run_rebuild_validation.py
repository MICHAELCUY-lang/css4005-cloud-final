"""Pause original VMs, validate an isolated clean build, terminate disposable VMs, and resume originals."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import boto3


def main():
    platform = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    ec2 = boto3.client("ec2", region_name=platform["region"])
    originals = list(platform["instances"].values())
    for reservation in ec2.describe_instances(InstanceIds=originals)["Reservations"]:
        for instance in reservation["Instances"]:
            tags = {t["Key"]: t["Value"] for t in instance.get("Tags", [])}
            if tags.get("Project") != "ci-bryan-final" or instance["State"]["Name"] != "running":
                raise RuntimeError("All five original project VMs must be running before this validation")
    evidence = {
        "started_at": datetime.now(UTC).isoformat(),
        "original_vm_ids": originals,
        "reason": "Avoid simultaneous original and disposable VM capacity in Academy",
    }
    path = Path("evidence/rebuild-maintenance.json")
    path.write_text(json.dumps(evidence, indent=2))
    code = 1
    try:
        ec2.stop_instances(InstanceIds=originals)
        ec2.get_waiter("instance_stopped").wait(InstanceIds=originals)
        evidence["originals_stopped_at"] = datetime.now(UTC).isoformat()
        path.write_text(json.dumps(evidence, indent=2))
        result = subprocess.run([sys.executable, "-m", "scripts.rebuild_proof"], env=os.environ.copy())  # noqa: S603
        code = result.returncode
    finally:
        # Only disposable, prefix-tagged instances can be terminated here. The original disks remain intact.
        rows = ec2.describe_instances(
            Filters=[
                {"Name": "tag:Project", "Values": ["ci-bryan-rebuild"]},
                {"Name": "instance-state-name", "Values": ["pending", "running", "stopping", "stopped"]},
            ]
        )["Reservations"]
        disposable = [i["InstanceId"] for r in rows for i in r["Instances"]]
        if set(disposable) & set(originals):
            raise RuntimeError("Disposable and original instance sets overlap; refusing termination")
        if disposable:
            ec2.terminate_instances(InstanceIds=disposable)
            ec2.get_waiter("instance_terminated").wait(InstanceIds=disposable)
        ec2.start_instances(InstanceIds=originals)
        ec2.get_waiter("instance_running").wait(InstanceIds=originals)
        evidence["originals_restart_requested_at"] = datetime.now(UTC).isoformat()
        evidence["terminated_disposable_vm_ids"] = disposable
        evidence["rebuild_exit_code"] = code
        path.write_text(json.dumps(evidence, indent=2))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
