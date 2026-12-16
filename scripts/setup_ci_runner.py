"""Register a project-scoped self-hosted runner without putting its registration token in SSM commands."""

import base64
import json
from pathlib import Path

import boto3

from scripts.aws_remote import execute
from scripts.github_api import session


def main():
    platform = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    repository = json.loads(Path("build/github-repository.json").read_text())
    url = repository["url"]
    base = "https://api.github.com/repos/" + url.split("github.com/", 1)[1]
    client = session()
    release = client.get("https://api.github.com/repos/actions/runner/releases/latest", timeout=20)
    release.raise_for_status()
    asset = next(a for a in release.json()["assets"] if a["name"].startswith("actions-runner-linux-x64-"))
    download = asset["browser_download_url"]
    if not download.startswith("https://github.com/actions/runner/releases/download/"):
        raise ValueError("Runner download must come from the official GitHub Actions release")
    response = client.post(base + "/actions/runners/registration-token", timeout=20)
    response.raise_for_status()
    ssm = boto3.client("ssm", region_name=platform["region"])
    parameter = f"/{platform['prefix']}/github_runner_registration"
    ssm.put_parameter(Name=parameter, Value=response.json()["token"], Type="SecureString", Overwrite=True)
    code = f"""import os, subprocess, boto3
from pathlib import Path
def run(*args, **kwargs):
    p = subprocess.run(args, capture_output=True, text=True, **kwargs)
    if p.returncode: raise RuntimeError('Runner setup command failed: '+args[0])
run('apt-get','update','-qq')
run('apt-get','install','-y','docker.io','python3-venv','libicu70',env={{**os.environ,'DEBIAN_FRONTEND':'noninteractive'}})
run('systemctl','enable','--now','docker')
if subprocess.run(['id','cloudrunner'],capture_output=True).returncode:
    run('useradd','--system','--create-home','--home-dir','/opt/actions-runner','--shell','/bin/bash','cloudrunner')
run('usermod','-aG','docker','cloudrunner')
run('curl','--fail','--location','--retry','3','--output','/opt/cloud-final/runner.tar.gz',{download!r})
run('tar','--no-same-owner','-xzf','/opt/cloud-final/runner.tar.gz','-C','/opt/actions-runner')
run('chown','-R','cloudrunner:cloudrunner','/opt/actions-runner')
token=boto3.client('ssm',region_name={platform["region"]!r}).get_parameter(
    Name={parameter!r},WithDecryption=True)['Parameter']['Value']
run('runuser','-u','cloudrunner','--','/opt/actions-runner/config.sh','--url',{url!r},'--token',token,
    '--unattended','--replace','--name',{platform["prefix"]!r},'--labels','cloud-final','--work','_work',cwd='/opt/actions-runner')
run('/opt/actions-runner/svc.sh','install','cloudrunner',cwd='/opt/actions-runner')
run('/opt/actions-runner/svc.sh','start',cwd='/opt/actions-runner')
print('Runner service registered and started; registration token was not logged.')
"""
    encoded = base64.b64encode(code.encode()).decode()
    try:
        print(
            execute(
                platform["instances"]["agent_a"],
                [
                    f"echo {encoded} | base64 -d > /opt/cloud-final/setup-runner.py",
                    "python3 /opt/cloud-final/setup-runner.py",
                ],
                platform["prefix"],
                platform["region"],
                timeout=1800,
            )
        )
    finally:
        ssm.delete_parameter(Name=parameter)
    variables = {
        "CLOUD_SERVER_ID": platform["server_id"],
        "CLOUD_REGISTRY": platform["registry"],
        "CLOUD_BUCKET": platform["files_bucket"],
        "CLOUD_DB_HOST": platform["primary_ip"],
        "CLOUD_APP_OWNER": "MICHAEL BRYAN MANDEY (S26078853)",
        "CLOUD_DEPLOY_ENABLED": "true",
    }
    for name, value in variables.items():
        result = client.post(base + "/actions/variables", json={"name": name, "value": value}, timeout=20)
        if result.status_code == 409:
            result = client.patch(base + "/actions/variables/" + name, json={"name": name, "value": value}, timeout=20)
        result.raise_for_status()
    runners = client.get(base + "/actions/runners", timeout=20)
    runners.raise_for_status()
    print(json.dumps([{"name": r["name"], "status": r["status"]} for r in runners.json()["runners"]]))


if __name__ == "__main__":
    main()
