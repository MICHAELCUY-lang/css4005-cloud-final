"""Record final application recovery and disposable-project cleanup without secret values."""

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import boto3

from scripts.http_checks import app_client


def main():
    platform = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    cloud = boto3.Session(region_name=platform["region"])
    ec2 = cloud.client("ec2")
    prefix = "ci-bryan-rebuild"
    tag = [{"Name": "tag:Project", "Values": [prefix]}]
    client = app_client(platform)
    result = {"checked_at": datetime.now(UTC).isoformat(), "tls_certificate_validated": True}
    for path in ["/healthz", "/readyz", "/info"]:
        response = client.get(platform["url"] + path, timeout=20)
        response.raise_for_status()
        result[path.strip("/")] = response.json()
    main_vms = ec2.describe_instances(
        Filters=[
            {"Name": "tag:Project", "Values": [platform["prefix"]]},
            {"Name": "instance-state-name", "Values": ["running", "stopped", "pending", "stopping"]},
        ]
    )["Reservations"]
    result["instances"] = [
        {"id": i["InstanceId"], "state": i["State"]["Name"]} for r in main_vms for i in r["Instances"]
    ]
    Path("evidence/final-readiness.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    leftovers = {
        "checked_at": datetime.now(UTC).isoformat(),
        "prefix": prefix,
        "vpcs": [r["VpcId"] for r in ec2.describe_vpcs(Filters=tag)["Vpcs"]],
        "volumes": [r["VolumeId"] for r in ec2.describe_volumes(Filters=tag)["Volumes"]],
        "snapshots": [r["SnapshotId"] for r in ec2.describe_snapshots(OwnerIds=["self"], Filters=tag)["Snapshots"]],
        "elastic_ips": [r["AllocationId"] for r in ec2.describe_addresses(Filters=tag)["Addresses"]],
        "active_nats": [
            r["NatGatewayId"] for r in ec2.describe_nat_gateways(Filter=tag)["NatGateways"] if r["State"] != "deleted"
        ],
        "load_balancers": [
            r["LoadBalancerName"]
            for r in cloud.client("elbv2").describe_load_balancers()["LoadBalancers"]
            if r["LoadBalancerName"].startswith(prefix)
        ],
        "buckets": [
            r["Name"] for r in cloud.client("s3").list_buckets()["Buckets"] if r["Name"].startswith(prefix + "-")
        ],
    }
    Path("evidence/rebuild-cleanup-verification.json").write_text(json.dumps(leftovers, indent=2), encoding="utf-8")
    proof = json.loads(Path("evidence/rebuild.json").read_text())
    disposable_ids = set(re.findall(r"i-[0-9a-f]{17}", Path("build/rebuild-proof/apply.log").read_text()))
    for previous in proof.get("cloudtrail_termination_events", []):
        disposable_ids.update(i["instanceId"] for i in previous["instances"])
    events = {}
    for page in (
        cloud.client("cloudtrail")
        .get_paginator("lookup_events")
        .paginate(
            LookupAttributes=[{"AttributeKey": "EventName", "AttributeValue": "TerminateInstances"}],
            StartTime=datetime.now(UTC) - timedelta(days=2),
        )
    ):
        for row in page["Events"]:
            event = json.loads(row["CloudTrailEvent"])
            actor = event.get("userIdentity", {}).get("arn", "")
            instances = [
                i
                for i in event.get("requestParameters", {}).get("instancesSet", {}).get("items", [])
                if i.get("instanceId") in disposable_ids
            ]
            if ":assumed-role/vocareum/" in actor and instances:
                key = (event["eventTime"], actor, str(instances))
                events[key] = {
                    "event_time": event["eventTime"],
                    "actor": actor,
                    "instances": instances,
                }
    proof.update(
        status="blocked_by_lab_automation",
        clean_rebuild_passed=False,
        reason=(
            "Vocareum terminated disposable instances during apply, including when original VMs were stopped. "
            "Exact lab policy unverified."
        ),
        cloudtrail_termination_events=list(events.values()),
        cleanup_evidence="rebuild-cleanup.json; rebuild-cleanup-verification.json",
        main_recovered_evidence="final-readiness.json; cloud-configuration.json",
    )
    Path("evidence/rebuild.json").write_text(json.dumps(proof, indent=2), encoding="utf-8")
    print(
        "Application ready:",
        result["readyz"],
        "Main running:",
        sum(i["state"] == "running" for i in result["instances"]),
    )
    print("Disposable leftovers:", {k: len(v) for k, v in leftovers.items() if isinstance(v, list)})


if __name__ == "__main__":
    main()
