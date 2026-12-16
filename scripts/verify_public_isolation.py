"""Use a temporary no-ingress VM in the public tier to verify blocked DB access, then remove it."""

import base64
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import boto3

from scripts.aws_remote import execute


def main():
    p = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    ec2 = boto3.client("ec2", region_name=p["region"])
    ssm = boto3.client("ssm", region_name=p["region"])
    source = ec2.describe_instances(InstanceIds=[p["server_id"]])["Reservations"][0]["Instances"][0]
    if {t["Key"]: t["Value"] for t in source["Tags"]}.get("Project") != p["prefix"]:
        raise ValueError("Wrong project")
    subnet = ec2.describe_subnets(
        Filters=[{"Name": "vpc-id", "Values": [source["VpcId"]]}, {"Name": "cidr-block", "Values": ["10.42.0.0/24"]}]
    )["Subnets"][0]
    group = ec2.create_security_group(
        GroupName=p["prefix"] + "-public-probe",
        VpcId=source["VpcId"],
        Description="Temporary assignment test; no inbound access",
        TagSpecifications=[{"ResourceType": "security-group", "Tags": [{"Key": "Project", "Value": p["prefix"]}]}],
    )["GroupId"]
    instance_id = None
    try:
        instance_id = ec2.run_instances(
            ImageId=source["ImageId"],
            InstanceType="t3.micro",
            MinCount=1,
            MaxCount=1,
            IamInstanceProfile={"Name": "LabInstanceProfile"},
            MetadataOptions={"HttpTokens": "required"},
            NetworkInterfaces=[
                {
                    "DeviceIndex": 0,
                    "SubnetId": subnet["SubnetId"],
                    "AssociatePublicIpAddress": True,
                    "Groups": [group],
                    "DeleteOnTermination": True,
                }
            ],
            TagSpecifications=[
                {
                    "ResourceType": "instance",
                    "Tags": [
                        {"Key": "Project", "Value": p["prefix"]},
                        {"Key": "Name", "Value": p["prefix"] + "-public-probe"},
                    ],
                }
            ],
        )["Instances"][0]["InstanceId"]
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            status = ssm.describe_instance_information(Filters=[{"Key": "InstanceIds", "Values": [instance_id]}])[
                "InstanceInformationList"
            ]
            if status and status[0]["PingStatus"] == "Online":
                break
            time.sleep(5)
        else:
            raise TimeoutError("Temporary probe did not reach SSM")
        code = """import socket,json
r={}
for host in ["10.42.20.10","10.42.21.10"]:
    s=socket.socket(); s.settimeout(4)
    r[host]=s.connect_ex((host,5432)); s.close()
print(json.dumps(r))
"""
        payload = base64.b64encode(code.encode()).decode()
        response = execute(
            instance_id,
            [f"echo {payload} | base64 -d > /tmp/public-probe.py", "python3 /tmp/public-probe.py"],
            p["prefix"],
            p["region"],
        )
        result = {
            "checked_at": datetime.now(UTC).isoformat(),
            "source_tier": "public 10.42.0.0/24",
            "no_probe_ingress": True,
            "tcp_5432_results": json.loads(response),
            "temporary_instance": instance_id,
        }
        result["db_access_blocked"] = all(v != 0 for v in result["tcp_5432_results"].values())
        Path("evidence/public-db-isolation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        if not result["db_access_blocked"]:
            raise RuntimeError("Database port reachable from public tier")
    finally:
        if instance_id:
            ec2.terminate_instances(InstanceIds=[instance_id])
            ec2.get_waiter("instance_terminated").wait(InstanceIds=[instance_id])
        ec2.delete_security_group(GroupId=group)
    proof = json.loads(Path("evidence/public-db-isolation.json").read_text())
    proof["temporary_resources_removed"] = True
    Path("evidence/public-db-isolation.json").write_text(json.dumps(proof, indent=2), encoding="utf-8")
    print("Public-tier database access blocked; temporary VM and security group removed.")


if __name__ == "__main__":
    main()
