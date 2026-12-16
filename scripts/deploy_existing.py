"""Deploy a previously scanned, immutable ECR release after a cluster rebuild."""

import argparse
import base64
import json
import re
from pathlib import Path

import boto3

from scripts.aws_remote import execute
from scripts.release import remote_deployment
from scripts.render_deploy import render
from scripts.variant import load_variant


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", args.sha):
        parser.error("Provide the complete git SHA of an existing ECR release")
    platform = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    project = load_variant("config/project.json")
    if project["resource_prefix"] != platform["prefix"]:
        raise ValueError("Terraform output does not belong to the selected project")
    ecr = boto3.client("ecr", region_name=platform["region"])
    repository = platform["registry"].split("/", 1)[1]
    details = ecr.describe_images(repositoryName=repository, imageIds=[{"imageTag": args.sha}])["imageDetails"][0]
    manifest = render(
        project,
        image=f"{platform['registry']}:{args.sha}",
        owner="MICHAEL BRYAN MANDEY (S26078853)",
        bucket=platform["files_bucket"],
        db_host=platform["primary_ip"],
        provider="aws",
    )
    code = remote_deployment(manifest, project["resource_prefix"], platform["region"])
    payload = base64.b64encode(code.encode()).decode()
    result = execute(
        platform["server_id"],
        [f"echo {payload} | base64 -d > /opt/cloud-final/release.py", "python3 /opt/cloud-final/release.py"],
        project["resource_prefix"],
        platform["region"],
    )
    print(result)
    print("Deployed existing immutable digest:", details["imageDigest"])


if __name__ == "__main__":
    main()
