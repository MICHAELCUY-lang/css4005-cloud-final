"""Inspect EC2/SSM health and memory-related console messages for the project control node."""

import json
from pathlib import Path

import boto3
from botocore.config import Config

platform = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
options = Config(connect_timeout=5, read_timeout=15, retries={"max_attempts": 0})
session = boto3.Session(region_name=platform["region"])
ec2 = session.client("ec2", config=options)
server = platform["server_id"]
result = {
    "instance_status": ec2.describe_instance_status(InstanceIds=[server], IncludeAllInstances=True)["InstanceStatuses"]
}
ssm = session.client("ssm", config=options)
info = ssm.describe_instance_information(Filters=[{"Key": "InstanceIds", "Values": [server]}])[
    "InstanceInformationList"
]
result["ssm"] = [{"status": row["PingStatus"], "last_ping": str(row["LastPingDateTime"])} for row in info]
commands = ssm.list_commands(InstanceId=server, MaxResults=10)["Commands"]
result["commands"] = [
    {
        "id": row["CommandId"],
        "status": row["Status"],
        "comment": row.get("Comment"),
        "requested": str(row["RequestedDateTime"]),
    }
    for row in commands
]
console = ec2.get_console_output(InstanceId=server, Latest=True).get("Output", "")
result["memory_events"] = [
    line for line in console.splitlines() if "out of memory" in line.lower() or "killed process" in line.lower()
][-8:]
Path("build/control-health.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
print(json.dumps(result, indent=2, default=str))
