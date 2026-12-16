"""Logical backups, disk snapshots and DB metrics, executed by systemd timers."""

import argparse
import json
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3


def query(sql):
    result = subprocess.run(["runuser", "-u", "postgres", "--", "psql", "-X", "-A", "-t", "-d", "campus", "-c", sql],
                            capture_output=True, text=True, check=True)
    return result.stdout.strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["backup", "snapshot", "metrics"])
    args = parser.parse_args()
    config = json.loads(Path("/opt/cloud-final/config.json").read_text())
    session = boto3.Session(region_name=config["region"])
    replica = query("SELECT pg_is_in_recovery()") == "t"
    if args.action == "backup":
        if replica:
            return
        with tempfile.TemporaryDirectory(prefix="cloud-final-backup-") as folder:
            path = Path(folder) / "campus.dump"
            result = subprocess.run(["runuser", "-u", "postgres", "--", "pg_dump", "-Fc", "campus"],
                                    capture_output=True, check=True)
            path.write_bytes(result.stdout)
            key = f"logical/{datetime.now(timezone.utc):%Y/%m/%d/%H%M%S}.dump"
            session.client("s3").upload_file(str(path), config["backup_bucket"], key,
                                             ExtraArgs={"ServerSideEncryption": "AES256"})
            print(f"Uploaded logical backup: {key}")
    elif args.action == "snapshot":
        if replica:
            return
        ec2 = session.client("ec2")
        reservations = ec2.describe_instances(Filters=[{"Name": "private-ip-address", "Values": [config["node_ip"]]},
                                                       {"Name": "tag:Project", "Values": [config["prefix"]]}])["Reservations"]
        instances = [i for r in reservations for i in r["Instances"] if i["State"]["Name"] == "running"]
        if len(instances) != 1:
            raise RuntimeError("Could not uniquely identify the project's DB instance")
        volume = next(m["Ebs"]["VolumeId"] for m in instances[0]["BlockDeviceMappings"] if m["DeviceName"] == "/dev/sdf")
        ec2.create_snapshot(VolumeId=volume, Description=f"{config['prefix']} scheduled DB snapshot",
            TagSpecifications=[{"ResourceType": "snapshot", "Tags": [
                {"Key": "Project", "Value": config["prefix"]}, {"Key": "ManagedBy", "Value": "CloudFinalBackup"}]}])
        cutoff = datetime.now(timezone.utc) - timedelta(days=config["project"]["backup_retention_days"])
        snapshots = ec2.describe_snapshots(OwnerIds=["self"], Filters=[
            {"Name": "tag:Project", "Values": [config["prefix"]]},
            {"Name": "tag:ManagedBy", "Values": ["CloudFinalBackup"]}])["Snapshots"]
        for snapshot in snapshots:
            if snapshot["StartTime"] < cutoff:
                ec2.delete_snapshot(SnapshotId=snapshot["SnapshotId"])
        print("Created encrypted DB snapshot and applied project-scoped retention")
    else:
        connections = int(query("SELECT count(*) FROM pg_stat_activity"))
        if not replica:
            query("CREATE TABLE IF NOT EXISTS public.replication_heartbeat(id integer PRIMARY KEY, ts timestamptz)")
            query("INSERT INTO public.replication_heartbeat VALUES (1, now()) ON CONFLICT(id) DO UPDATE SET ts=now()")
            lag = 0.0
        else:
            lag = float(query("SELECT COALESCE(EXTRACT(epoch FROM now()-max(ts)),0) FROM public.replication_heartbeat"))
        disk = shutil.disk_usage("/data")
        session.client("cloudwatch").put_metric_data(Namespace=f"{config['prefix']}/Database", MetricData=[
            {"MetricName": name, "Value": value, "Unit": unit,
             "Dimensions": [{"Name": "Role", "Value": config["role"]}]}
            for name, value, unit in [("Connections", connections, "Count"), ("ReplicationLag", lag, "Seconds"),
                                      ("DiskUsedPercent", disk.used / disk.total * 100, "Percent")]])


if __name__ == "__main__":
    main()
