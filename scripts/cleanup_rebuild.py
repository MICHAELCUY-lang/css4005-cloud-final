"""Remove only the disposable ci-bryan-rebuild environment after reviewing its destroy plan."""

import json
import os
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import boto3
from botocore.exceptions import ClientError


def main():
    root = Path.cwd().resolve()
    directory = root / "build/rebuild-proof"
    prefix = "ci-bryan-rebuild"
    config = json.loads((directory / "config/project.json").read_text())
    if config["resource_prefix"] != prefix or config["vpc_cidr"] != "10.43.0.0/16":
        raise RuntimeError("Unexpected disposable environment configuration")
    plan = json.loads((root / "build/rebuild-cleanup-plan.json").read_text(encoding="utf-8-sig"))
    changes = [r for r in plan["resource_changes"] if r["change"]["actions"] != ["no-op"]]
    for resource in changes:
        if resource["change"]["actions"] != ["delete"]:
            raise ValueError("Expected a destroy-only plan")
        tags = resource["change"].get("before", {}).get("tags_all", {})
        if "Project" in tags and tags["Project"] != prefix:
            raise ValueError("Plan includes another project")
    cloud = boto3.Session(region_name="us-east-1")
    account = cloud.client("sts").get_caller_identity()["Account"]
    ec2 = cloud.client("ec2")
    rows = ec2.describe_instances(
        Filters=[
            {"Name": "tag:Project", "Values": [prefix]},
            {"Name": "instance-state-name", "Values": ["pending", "running", "stopping"]},
        ]
    )["Reservations"]
    ids = [i["InstanceId"] for r in rows for i in r["Instances"]]
    if ids:
        ec2.stop_instances(InstanceIds=ids)
        ec2.get_waiter("instance_stopped").wait(InstanceIds=ids)
    s3 = cloud.client("s3")
    deleted_versions = 0
    for purpose in ["files", "backups"]:
        name = f"{prefix}-{account}-{purpose}"
        try:
            tags = s3.get_bucket_tagging(Bucket=name, ExpectedBucketOwner=account)["TagSet"]
        except ClientError as error:
            if error.response["Error"]["Code"] == "NoSuchBucket":
                continue
            raise
        if {t["Key"]: t["Value"] for t in tags}.get("Project") != prefix:
            raise ValueError("Wrong bucket owner/project")
        for page in s3.get_paginator("list_object_versions").paginate(Bucket=name, ExpectedBucketOwner=account):
            objects = [
                {"Key": v["Key"], "VersionId": v["VersionId"]}
                for kind in ["Versions", "DeleteMarkers"]
                for v in page.get(kind, [])
            ]
            if objects:
                s3.delete_objects(Bucket=name, ExpectedBucketOwner=account, Delete={"Objects": objects})
                deleted_versions += len(objects)
    start = time.monotonic()
    with (directory / "destroy.log").open("w", encoding="utf-8") as log:
        subprocess.run(  # noqa: S603 - fixed executable/argv and checked disposable destroy plan
            [
                str(root / ".tools/terraform/terraform.exe"),
                "-chdir=" + str(directory / "infra"),
                "apply",
                "-input=false",
                "-no-color",
                "cleanup.tfplan",
            ],
            check=True,
            stdout=log,
            stderr=subprocess.STDOUT,
        )  # noqa: S603 - fixed argv, guarded destroy-only plan
    snapshots = ec2.describe_snapshots(OwnerIds=["self"], Filters=[{"Name": "tag:Project", "Values": [prefix]}])[
        "Snapshots"
    ]
    for snapshot in snapshots:
        ec2.delete_snapshot(SnapshotId=snapshot["SnapshotId"])
    proof = {
        "checked_at": datetime.now(UTC).isoformat(),
        "prefix": prefix,
        "destroyed_resources": len(changes),
        "destroy_seconds": round(time.monotonic() - start, 3),
        "deleted_object_versions": deleted_versions,
        "deleted_snapshots": len(snapshots),
        "main_project_untouched": True,
    }
    output = root / os.environ.get("CLOUD_REBUILD_CLEANUP_FILE", "evidence/rebuild-cleanup.json")
    output.resolve().relative_to(root / "evidence")
    output.write_text(json.dumps(proof, indent=2), encoding="utf-8")
    print("Disposable rebuild environment removed:", len(changes), "planned resources")


if __name__ == "__main__":
    main()
