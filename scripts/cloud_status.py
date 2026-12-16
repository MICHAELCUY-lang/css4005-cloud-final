"""Read project instance and load-balancer status without fetching secret values."""

import json
from datetime import UTC, datetime
from pathlib import Path

import boto3


def main():
    session = boto3.Session(region_name="us-east-1")
    prefix = json.loads(Path("config/project.json").read_text())["resource_prefix"]
    ec2 = session.client("ec2")
    reservations = ec2.describe_instances(
        Filters=[
            {"Name": "tag:Project", "Values": [prefix]},
            {"Name": "instance-state-name", "Values": ["pending", "running", "stopping", "stopped"]},
        ]
    )["Reservations"]
    online = {
        i["InstanceId"]: i["PingStatus"]
        for i in session.client("ssm").describe_instance_information()["InstanceInformationList"]
    }
    result = {"checked_at": datetime.now(UTC).isoformat(), "prefix": prefix, "instances": []}
    for reservation in reservations:
        for instance in reservation["Instances"]:
            tags = {t["Key"]: t["Value"] for t in instance.get("Tags", [])}
            result["instances"].append(
                {
                    "id": instance["InstanceId"],
                    "name": tags.get("Name"),
                    "role": tags.get("Role"),
                    "state": instance["State"]["Name"],
                    "private_ip": instance.get("PrivateIpAddress"),
                    "public_ip": instance.get("PublicIpAddress"),
                    "zone": instance["Placement"]["AvailabilityZone"],
                    "ssm": online.get(instance["InstanceId"], "Pending"),
                }
            )
    result["load_balancers"] = [
        {"name": lb["LoadBalancerName"], "state": lb["State"]["Code"], "dns": lb["DNSName"]}
        for lb in session.client("elbv2").describe_load_balancers()["LoadBalancers"]
        if lb["LoadBalancerName"] == f"{prefix}-alb"
    ]
    Path("build/cloud-status.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
