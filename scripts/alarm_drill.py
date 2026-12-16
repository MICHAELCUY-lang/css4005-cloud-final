"""Exercise a real metric alarm using an extra closed-port target, then remove only that target."""

import json
import time
from datetime import UTC, datetime
from pathlib import Path

import boto3


def main():
    p = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    elb = boto3.client("elbv2", region_name=p["region"])
    cw = boto3.client("cloudwatch", region_name=p["region"])
    group = elb.describe_target_groups(Names=[p["prefix"] + "-app"])["TargetGroups"][0]["TargetGroupArn"]
    tags = elb.describe_tags(ResourceArns=[group])["TagDescriptions"][0]["Tags"]
    if {t["Key"]: t["Value"] for t in tags}.get("Project") != p["prefix"]:
        raise ValueError("Wrong project target group")
    target = {"Id": p["instances"]["agent_a"], "Port": 18080}
    existing = elb.describe_target_health(TargetGroupArn=group)["TargetHealthDescriptions"]
    if any(t["Target"] == target for t in existing):
        raise ValueError("Refusing to change an existing target")
    proof = {
        "started_at": datetime.now(UTC).isoformat(),
        "fault": "Additional project target on closed TCP port 18080",
        "samples": [],
    }
    path = Path("evidence/alarm-drill.json")

    def observe():
        alarms = cw.describe_alarms(AlarmNames=[p["prefix"] + "-unhealthy"])["MetricAlarms"]
        status = alarms[0]["StateValue"]
        health = elb.describe_target_health(TargetGroupArn=group, Targets=[target])["TargetHealthDescriptions"]
        proof["samples"].append(
            {
                "at": datetime.now(UTC).isoformat(),
                "alarm": status,
                "test_target_health": health[0]["TargetHealth"] if health else {},
            }
        )
        path.write_text(json.dumps(proof, indent=2), encoding="utf-8")
        return status

    try:
        elb.register_targets(TargetGroupArn=group, Targets=[target])
        deadline = time.monotonic() + 420
        while time.monotonic() < deadline:
            if observe() == "ALARM":
                proof["firing_observed"] = True
                break
            time.sleep(15)
        else:
            raise TimeoutError("Alarm did not fire within seven minutes")
    finally:
        elb.deregister_targets(TargetGroupArn=group, Targets=[target])
        proof["test_target_removed_at"] = datetime.now(UTC).isoformat()
        path.write_text(json.dumps(proof, indent=2), encoding="utf-8")
    deadline = time.monotonic() + 420
    while time.monotonic() < deadline:
        if observe() == "OK":
            proof["resolved_observed"] = True
            break
        time.sleep(15)
    path.write_text(json.dumps(proof, indent=2), encoding="utf-8")
    print("Alarm firing and resolution observed:", proof.get("firing_observed"), proof.get("resolved_observed"))


if __name__ == "__main__":
    main()
