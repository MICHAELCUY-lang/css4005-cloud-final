"""Build an isolated copy from empty Terraform state; keep its sensitive state under ignored build/."""

# Fixed executable paths and argv below; Terraform plans are checked before mutation.
# ruff: noqa: S603

import base64
import json
import os
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import boto3

from scripts.aws_remote import execute
from scripts.release import remote_deployment
from scripts.render_deploy import render


def main():
    root = Path.cwd().resolve()
    target = root / "build" / "rebuild-proof"
    target.relative_to(root / "build")
    state = target / "infra/terraform.tfstate"
    if state.exists():
        contents = json.loads(state.read_text())
        if any(r.get("mode") == "managed" and r.get("instances") for r in contents.get("resources", [])):
            raise RuntimeError("Rebuild state is not empty; clean it up before another measured run")
    target.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        root / "infra",
        target / "infra",
        ignore=shutil.ignore_patterns(".terraform", "*.tfstate*", "*.tfplan", "*.tfvars*", "__pycache__", "crash.log"),
        dirs_exist_ok=True,
    )
    (target / "config").mkdir(exist_ok=True)
    project = json.loads((root / "config/project.json").read_text())
    project["resource_prefix"] = "ci-bryan-rebuild"
    project["vpc_cidr"] = "10.43.0.0/16"
    (target / "config/project.json").write_text(json.dumps(project, indent=2))
    (target / "scripts").mkdir(exist_ok=True)
    for name in ["__init__.py", "manage_bucket.py"]:
        shutil.copyfile(root / "scripts" / name, target / "scripts" / name)
    # Junction only the existing project interpreter, not credentials or Terraform state.
    if not (target / ".venv").exists():
        quote = lambda value: "'" + str(value).replace("'", "''") + "'"  # noqa: E731
        junction = "New-Item -ItemType Junction -Path " + quote(target / ".venv") + " -Target " + quote(root / ".venv")
        encoded = base64.b64encode(junction.encode("utf-16-le")).decode()
        subprocess.run(
            [shutil.which("powershell"), "-NoProfile", "-EncodedCommand", encoded], check=True, capture_output=True
        )
    binary = str(root / ".tools/terraform/terraform.exe")
    proof = {
        "started_at": datetime.now(UTC).isoformat(),
        "prefix": project["resource_prefix"],
        "isolated_vpc": project["vpc_cidr"],
        "empty_initial_state": True,
        "scope": "Separate full infrastructure build using the same source, changed prefix/CIDR, same Academy account",
    }
    path = root / os.environ.get("CLOUD_REBUILD_PROOF_FILE", "evidence/rebuild.json")
    path.resolve().relative_to(root / "evidence")

    def tf(*args):
        with (target / (args[0] + ".log")).open("w", encoding="utf-8") as log:
            subprocess.run(
                [binary, "-chdir=" + str(target / "infra"), *args], check=True, stdout=log, stderr=subprocess.STDOUT
            )  # noqa: S603

    timer = time.monotonic()
    tf("init", "-input=false", "-no-color", "-plugin-dir=" + str(root / "infra/.terraform/providers"))
    tf("plan", "-input=false", "-no-color", "-out=rebuild.tfplan")
    raw = subprocess.run(
        [binary, "-chdir=" + str(target / "infra"), "show", "-json", "rebuild.tfplan"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout  # noqa: S603
    changes = json.loads(raw)["resource_changes"]
    actions = [r["change"]["actions"] for r in changes]
    if any(a not in [["create"], ["read"], ["no-op"]] for a in actions):
        raise RuntimeError("A fresh-state plan must not update or destroy any resource")
    proof["planned_creates"] = sum(a == ["create"] for a in actions)
    path.write_text(json.dumps(proof, indent=2))
    tf("apply", "-input=false", "-no-color", "rebuild.tfplan")
    proof["terraform_apply_seconds"] = round(time.monotonic() - timer, 3)
    raw = subprocess.run(
        [binary, "-chdir=" + str(target / "infra"), "output", "-json", "platform"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout  # noqa: S603
    platform = json.loads(raw)
    (target / "platform.json").write_text(json.dumps(platform, indent=2))
    path.write_text(json.dumps(proof, indent=2))
    ssm = boto3.client("ssm", region_name=platform["region"])
    ids = list(platform["instances"].values())
    deadline = time.monotonic() + 420
    while time.monotonic() < deadline:
        rows = ssm.describe_instance_information(Filters=[{"Key": "InstanceIds", "Values": ids}])[
            "InstanceInformationList"
        ]
        if len(rows) == 5 and all(r["PingStatus"] == "Online" for r in rows):
            break
        time.sleep(5)
    else:
        raise TimeoutError("Not all rebuild VMs reached SSM")

    def wait(role):
        execute(
            platform["instances"][role],
            ["cloud-init status --wait >/dev/null 2>&1", "test -f /opt/cloud-final/bootstrap-ready"],
            platform["prefix"],
            platform["region"],
        )
        return role

    with ThreadPoolExecutor(max_workers=5) as pool:
        proof["bootstrap_ready_roles"] = list(pool.map(wait, platform["instances"]))
    original = json.loads((root / "build/platform.json").read_text(encoding="utf-8-sig"))
    image_sha = os.environ["CLOUD_REBUILD_IMAGE_SHA"]
    manifest = render(
        project,
        image=original["registry"] + ":" + image_sha,
        owner="MICHAEL BRYAN MANDEY (S26078853)",
        bucket=platform["files_bucket"],
        db_host=platform["primary_ip"],
        provider="aws",
    )
    code = remote_deployment(manifest, platform["prefix"], platform["region"])
    payload = base64.b64encode(code.encode()).decode()
    execute(
        platform["server_id"],
        [
            f"echo {payload} | base64 -d > /opt/cloud-final/rebuild-deploy.py",
            "python3 /opt/cloud-final/rebuild-deploy.py",
        ],
        platform["prefix"],
        platform["region"],
    )
    proof["app_rollout_succeeded"] = True
    proof["apply_and_app_ready_seconds"] = round(time.monotonic() - timer, 3)
    proof["image_sha"] = image_sha
    proof["completed_at"] = datetime.now(UTC).isoformat()
    proof["cleanup_pending"] = True
    path.write_text(json.dumps(proof, indent=2))
    print("Rebuild app rollout succeeded in", proof["apply_and_app_ready_seconds"], "seconds; cleanup next.")


if __name__ == "__main__":
    main()
