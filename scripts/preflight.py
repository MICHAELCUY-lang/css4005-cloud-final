"""Check Learner Lab access without revealing credentials or changing cloud resources."""

import json
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError


def main():
    config = Config(connect_timeout=8, read_timeout=8, retries={"max_attempts": 0})
    session = boto3.Session(region_name="us-east-1")
    result = {"region": "us-east-1", "identity_valid": False, "lab_role": False}
    try:
        identity = session.client("sts", config=config).get_caller_identity()
        role = identity["Arn"].split(":")[-1].split("/")
        result.update(identity_valid=True, lab_role=any(r in {"LabRole", "voclabs"} for r in role), role_type=role[0])
        if result["lab_role"]:
            profile = session.client("iam", config=config).get_instance_profile(
                InstanceProfileName="LabInstanceProfile"
            )
            result["instance_profile_ready"] = bool(profile["InstanceProfile"].get("Roles"))
            ec2 = session.client("ec2", config=config)
            result["zones"] = [
                z["ZoneName"]
                for z in ec2.describe_availability_zones()["AvailabilityZones"]
                if z["State"] == "available"
            ]
            instances = ec2.describe_instances(Filters=[{"Name": "tag:Project", "Values": ["ci-bryan-final"]}])
            result["existing_project_instances"] = sum(len(r["Instances"]) for r in instances["Reservations"])
        else:
            result["action_required"] = "Use the AWS Academy LabRole session before applying this project"
    except ClientError as exc:
        result["error"] = exc.response["Error"]["Code"]
        result["action_required"] = "Start Learner Lab and refresh local temporary AWS credentials"
    except BotoCoreError as exc:
        result["error"] = type(exc).__name__
        result["action_required"] = "Check AWS access and the network connection"
    Path("build").mkdir(exist_ok=True)
    Path("build/aws-preflight.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result.get("instance_profile_ready") else 1)


if __name__ == "__main__":
    main()
