"""Validate a complete clean copy within lab capacity while preserving the main primary and all buckets."""

# Fixed project-scoped executable argv; every Terraform plan is checked before apply.
# ruff: noqa: S603

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import boto3

from scripts.aws_remote import execute
from scripts.http_checks import app_client


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute-maintenance", action="store_true")
    if not parser.parse_args().execute_maintenance:
        parser.error("Live VM teardown requires explicit approval before --execute-maintenance can be used")
    root = Path.cwd().resolve()
    original = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    if original["prefix"] != "ci-bryan-final":
        raise ValueError("Unexpected original environment")
    cloud = boto3.Session(region_name=original["region"])
    ec2 = cloud.client("ec2")
    tf = str(root / ".tools/terraform/terraform.exe")
    record = {
        "started_at": datetime.now(UTC).isoformat(),
        "original_primary": original["primary_id"],
        "preserved_buckets": [original["files_bucket"], original["backup_bucket"]],
        "phases": [],
    }
    evidence = Path("evidence/clean-rebuild-cycle.json")

    def save(phase, **details):
        record["phases"].append({"phase": phase, "at": datetime.now(UTC).isoformat(), **details})
        evidence.write_text(json.dumps(record, indent=2), encoding="utf-8")
        print(phase, flush=True)

    def run(args, log, timeout=1800, env=None):
        with Path("build", log).open("w", encoding="utf-8") as stream:
            subprocess.run(
                args, check=True, stdout=stream, stderr=subprocess.STDOUT, timeout=timeout, env=env or os.environ.copy()
            )

    def plan_json(directory, name):
        result = subprocess.run(
            [tf, "-chdir=" + directory, "show", "-json", name], capture_output=True, text=True, check=True
        )
        return json.loads(result.stdout)

    allowed = {f'module.compute.aws_instance.role["{role}"]' for role in ["server", "agent_a", "agent_b", "replica"]}
    plan = plan_json("infra", "../build/maintenance-four-vms.tfplan")
    deletes = [r for r in plan["resource_changes"] if r["change"]["actions"] != ["no-op"]]
    for change in deletes:
        address = change["address"]
        if change["change"]["actions"] != ["delete"] or not (
            address in allowed
            or address.startswith("module.compute.aws_lb_target_group_attachment.node[")
            or address.startswith("module.monitoring.aws_cloudwatch_metric_alarm.cpu[")
            or address == "module.monitoring.aws_cloudwatch_dashboard.platform"
        ):
            raise ValueError("Maintenance plan exceeds the four replaceable VMs and dependent monitoring/targets")
        if change["change"]["before"].get("id") == original["primary_id"]:
            raise ValueError("Primary database must be preserved")
    ready = json.loads(Path("evidence/zone-reschedule-drill.json").read_text())
    if not ready.get("completed_at") or not ready.get("passed"):
        raise RuntimeError("Finish and verify zone drill before starting maintenance")
    checksum_sql = (
        "runuser -u postgres -- psql -X -At -d campus -c "
        "'SELECT count(*),md5(string_agg(row_to_json(t)::text,chr(10) ORDER BY id)) FROM items t'"
    )
    before = execute(
        original["primary_id"],
        ["systemctl start cloud-final-backup.service", "systemctl start cloud-final-snapshot.service", checksum_sql],
        original["prefix"],
        original["region"],
    )
    record["original_data_checksum"] = before.strip()
    Path("build/platform-before-clean-cycle.json").write_text(json.dumps(original, indent=2))

    def cleanup(label):
        folder = "build/rebuild-proof/infra"
        run([tf, "-chdir=" + folder, "plan", "-destroy", "-out=cleanup.tfplan", "-no-color"], label + "-plan.log")
        data = plan_json(folder, "cleanup.tfplan")
        Path("build/rebuild-cleanup-plan.json").write_text(json.dumps(data))
        env = {**os.environ, "CLOUD_REBUILD_CLEANUP_FILE": f"evidence/clean-rebuild-{label}.json"}
        run([sys.executable, "-m", "scripts.cleanup_rebuild"], label + ".log", env=env)
        save(label)

    def build(label):
        env = {
            **os.environ,
            "CLOUD_REBUILD_IMAGE_SHA": "372ebbf4bddefbeb7ee936af21a80d040058967d",
            "CLOUD_REBUILD_PROOF_FILE": f"evidence/clean-rebuild-{label}.json",
        }
        run([sys.executable, "-m", "scripts.rebuild_proof"], label + ".log", env=env)
        platform = json.loads(Path("build/rebuild-proof/platform.json").read_text())
        client = app_client(platform)
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            response = client.get(platform["url"] + "/readyz", timeout=15)
            if response.status_code == 200:
                break
            time.sleep(5)
        response.raise_for_status()
        replication = execute(
            platform["primary_id"],
            ["runuser -u postgres -- psql -X -At -c 'SELECT state FROM pg_stat_replication'"],
            platform["prefix"],
            platform["region"],
        )
        if "streaming" not in replication:
            raise RuntimeError("Fresh copy replica is not streaming")
        save(
            label + "-verified",
            https_ready=response.json(),
            replication=replication.strip(),
            five_vm_ids=list(platform["instances"].values()),
        )

    try:
        save("maintenance-plan-reviewed", delete_count=len(deletes))
        run(
            [tf, "-chdir=infra", "apply", "-input=false", "-no-color", "../build/maintenance-four-vms.tfplan"],
            "maintenance-four-vms-apply.log",
        )
        save("four-replaceable-vms-removed-primary-retained")
        build("initial")
        cycle = time.monotonic()
        cleanup("destroy-working-copy")
        build("recreated")
        record["working_destroy_to_working_apply_seconds"] = round(time.monotonic() - cycle, 3)
        record["clean_cycle_passed"] = True
        save("clean-destroy-apply-cycle-passed")
    except Exception as error:
        record["clean_cycle_passed"] = False
        record["failure_type"] = type(error).__name__
        save("clean-cycle-incomplete-restoring-main")
    finally:
        try:
            cleanup("final-copy-cleanup")
        except Exception as error:
            save("copy-cleanup-needs-followup", error_type=type(error).__name__)
            # Free only disposable VM capacity even if network cleanup needs a retry.
            rows = ec2.describe_instances(
                Filters=[
                    {"Name": "tag:Project", "Values": ["ci-bryan-rebuild"]},
                    {"Name": "instance-state-name", "Values": ["pending", "running", "stopped", "stopping"]},
                ]
            )["Reservations"]
            ids = [vm["InstanceId"] for row in rows for vm in row["Instances"]]
            if set(ids) & set(original["instances"].values()):
                raise RuntimeError("Disposable instance guard failed") from error
            if ids:
                ec2.terminate_instances(InstanceIds=ids)
                ec2.get_waiter("instance_terminated").wait(InstanceIds=ids)
        run([tf, "-chdir=infra", "plan", "-out=../build/restore-main.tfplan", "-no-color"], "restore-main-plan.log")
        restored = plan_json("infra", "../build/restore-main.tfplan")
        for change in restored["resource_changes"]:
            actions = change["change"]["actions"]
            if "delete" in actions or (
                change["address"] == 'module.compute.aws_instance.role["primary"]' and actions != ["no-op"]
            ):
                raise RuntimeError("Restoration plan must not delete resources or alter the retained primary")
        run(
            [tf, "-chdir=infra", "apply", "-input=false", "-no-color", "../build/restore-main.tfplan"],
            "restore-main-apply.log",
        )
        raw = subprocess.run(
            [tf, "-chdir=infra", "output", "-json", "platform"], check=True, capture_output=True, text=True
        ).stdout
        Path("build/platform.json").write_text(raw, encoding="utf-8")
        current = json.loads(raw)
        save("main-vms-recreated")
        ssm = cloud.client("ssm")
        deadline = time.monotonic() + 420
        ids = list(current["instances"].values())
        while time.monotonic() < deadline:
            rows = ssm.describe_instance_information(Filters=[{"Key": "InstanceIds", "Values": ids}])[
                "InstanceInformationList"
            ]
            if len(rows) == 5 and all(row["PingStatus"] == "Online" for row in rows):
                break
            time.sleep(5)

        def wait(role):
            execute(
                current["instances"][role],
                ["cloud-init status --wait >/dev/null 2>&1", "test -f /opt/cloud-final/bootstrap-ready"],
                current["prefix"],
                current["region"],
            )

        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(wait, current["instances"]))
        run(
            [sys.executable, "-m", "scripts.deploy_existing", "--sha", "372ebbf4bddefbeb7ee936af21a80d040058967d"],
            "restore-main-deploy.log",
        )
        after = execute(current["primary_id"], [checksum_sql], current["prefix"], current["region"])
        record["restored_data_checksum"] = after.strip()
        record["primary_and_rows_preserved"] = current["primary_id"] == original["primary_id"] and before == after
        save("main-application-restored", primary_and_rows_preserved=record["primary_and_rows_preserved"])
        run([sys.executable, "-m", "scripts.setup_ci_runner"], "restore-main-runner.log")
        save("project-runner-restored")
        run(
            [sys.executable, "-m", "scripts.install_monitoring", "--server-id", current["server_id"]],
            "restore-main-monitoring.log",
        )
        run([sys.executable, "-m", "scripts.collect_evidence"], "restore-main-verification.log")
        save("main-monitoring-and-replication-verified")
    record["completed_at"] = datetime.now(UTC).isoformat()
    save("completed")


if __name__ == "__main__":
    main()
