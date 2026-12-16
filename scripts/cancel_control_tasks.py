"""Cancel only outstanding SSM commands issued by this project to its control node before maintenance."""

import json
from pathlib import Path

import boto3

platform = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
client = boto3.client("ssm", region_name=platform["region"])
commands = client.list_commands(InstanceId=platform["server_id"], MaxResults=30)["Commands"]
for command in commands:
    if command.get("Comment") == platform["prefix"] + " deployment" and command["Status"] in {"Pending", "InProgress"}:
        client.cancel_command(CommandId=command["CommandId"], InstanceIds=[platform["server_id"]])
        print("Cancelled project control-node task:", command["CommandId"])
