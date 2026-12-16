"""Build/push a SHA-tagged ECR image, then deploy through the private server's SSM agent."""

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import tempfile

import boto3

from scripts.aws_remote import execute
from scripts.render_deploy import render
from scripts.variant import load_variant


def docker(arguments: list[str], **options):
    binary = shutil.which("docker")
    if not binary:
        raise RuntimeError("Docker is required to build and push the image")
    return subprocess.run([binary, *arguments], check=True, **options)  # noqa: S603 - argv, no shell


def remote_deployment(manifest: dict, prefix: str, region: str) -> str:
    payload = base64.b64encode(json.dumps(manifest).encode()).decode()
    return f"""import base64, json, subprocess, boto3
ssm = boto3.client('ssm', region_name={region!r})
manifest = json.loads(base64.b64decode({payload!r}))
namespace = next(item for item in manifest['items'] if item['kind']=='Namespace')
subprocess.run(['k3s','kubectl','apply','-f','-'], input=json.dumps(namespace), text=True, check=True)
secret = {{'apiVersion':'v1','kind':'Secret','metadata':{{'name':'campus-secrets','namespace':{prefix!r}}},
          'type':'Opaque','data':{{}}}}
for key, parameter in [('db-password','app_rw'),('secret-key','secret_key')]:
    value = ssm.get_parameter(Name='/{prefix}/'+parameter, WithDecryption=True)['Parameter']['Value']
    secret['data'][key] = base64.b64encode(value.encode()).decode()
subprocess.run(['k3s','kubectl','apply','-f','-'], input=json.dumps(secret), text=True, check=True, capture_output=True)
subprocess.run(['k3s','kubectl','apply','-f','-'], input=json.dumps(manifest), text=True, check=True)
subprocess.run(['k3s','kubectl','-n',{prefix!r},'rollout','status','deployment/campus-app','--timeout=300s'],check=True)
subprocess.run(['k3s','kubectl','-n',{prefix!r},'get','pods','-o','wide'],check=True)
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/project.json")
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--server-id", required=True)
    parser.add_argument("--registry", required=True)
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--db-host", required=True)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--sha", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", args.sha):
        parser.error("--sha must be the full git commit SHA")
    if not re.fullmatch(r"\d{12}\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com/[a-z0-9/_-]+", args.registry):
        parser.error("--registry must be an AWS ECR repository URL")
    variant = load_variant(args.config)
    image = f"{args.registry}:{args.sha}"
    manifests = render(variant, image=image, owner=args.owner, bucket=args.bucket, db_host=args.db_host, provider="aws")
    ecr = boto3.client("ecr", region_name=args.region)
    auth = ecr.get_authorization_token()["authorizationData"][0]
    username, password = base64.b64decode(auth["authorizationToken"]).decode().split(":", 1)
    host = args.registry.split("/", 1)[0]
    with tempfile.TemporaryDirectory(prefix="cloud-final-docker-") as credentials_dir:
        environment = {**os.environ, "DOCKER_CONFIG": credentials_dir}
        docker(
            ["login", "--username", username, "--password-stdin", host],
            input=password,
            text=True,
            capture_output=True,
            env=environment,
        )
        docker(["build", "--tag", image, "."], env=environment)
        docker(
            [
                "run",
                "--rm",
                "-v",
                "cloud-final-trivy-cache:/root/.cache/trivy",
                "-v",
                "/var/run/docker.sock:/var/run/docker.sock",
                "public.ecr.aws/aquasecurity/trivy:0.61.1",
                "image",
                "--exit-code",
                "1",
                "--severity",
                "CRITICAL",
                "--no-progress",
                image,
            ],
            env=environment,
        )
        docker(["push", image], env=environment)
    code = remote_deployment(manifests, variant["resource_prefix"], args.region)
    encoded = base64.b64encode(code.encode()).decode()
    commands = [f"echo {encoded} | base64 -d > /opt/cloud-final/release.py", "python3 /opt/cloud-final/release.py"]
    print(execute(args.server_id, commands, variant["resource_prefix"], args.region))


if __name__ == "__main__":
    main()
