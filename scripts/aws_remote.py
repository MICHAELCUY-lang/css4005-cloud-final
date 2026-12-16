"""Send project-scoped commands through SSM, without public SSH or stored AWS keys."""

import time

import boto3


def execute(instance_id: str, commands: list[str], prefix: str, region: str, timeout: int = 1200) -> str:
    session = boto3.Session(region_name=region)
    instances = session.client("ec2").describe_instances(InstanceIds=[instance_id])["Reservations"]
    instance = instances[0]["Instances"][0]
    tags = {tag["Key"]: tag["Value"] for tag in instance.get("Tags", [])}
    if tags.get("Project") != prefix:
        raise ValueError("Refusing SSM command: instance is outside this project")
    ssm = session.client("ssm")
    command_id = ssm.send_command(
        InstanceIds=[instance_id],
        DocumentName="AWS-RunShellScript",
        Parameters={"commands": ["set -eu", *commands], "executionTimeout": [str(timeout)]},
        TimeoutSeconds=120,
        Comment=f"{prefix} deployment",
    )["Command"]["CommandId"]
    deadline = time.monotonic() + timeout + 180
    while time.monotonic() < deadline:
        try:
            result = ssm.get_command_invocation(CommandId=command_id, InstanceId=instance_id)
        except ssm.exceptions.InvocationDoesNotExist:
            time.sleep(2)
            continue
        if result["Status"] == "Success":
            return result["StandardOutputContent"]
        if result["Status"] in {"Failed", "Cancelled", "TimedOut"}:
            # Remote scripts must never print secret values, including on failure.
            raise RuntimeError(f"SSM {command_id} {result['Status']}: {result['StandardErrorContent']}")
        time.sleep(3)
    raise TimeoutError(f"SSM command still running: {command_id}")
