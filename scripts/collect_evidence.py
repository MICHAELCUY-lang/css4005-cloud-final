"""Collect non-secret AWS configuration and database authorization evidence."""

import json
from datetime import UTC, datetime
from pathlib import Path

import boto3

from scripts.aws_remote import execute


def main():
    platform = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    prefix, region = platform["prefix"], platform["region"]
    evidence = {"checked_at": datetime.now(UTC).isoformat(), "project": prefix, "region": region}
    s3 = boto3.client("s3", region_name=region)
    evidence["buckets"] = {}
    for name in (platform["files_bucket"], platform["backup_bucket"]):
        evidence["buckets"][name] = {
            "versioning": s3.get_bucket_versioning(Bucket=name).get("Status"),
            "public_access": s3.get_public_access_block(Bucket=name)["PublicAccessBlockConfiguration"],
            "encryption": s3.get_bucket_encryption(Bucket=name)["ServerSideEncryptionConfiguration"],
            "lifecycle": s3.get_bucket_lifecycle_configuration(Bucket=name)["Rules"],
        }
    evidence["cluster"] = execute(
        platform["server_id"],
        [
            "k3s kubectl get nodes -L topology.kubernetes.io/zone",
            f"k3s kubectl -n {prefix} get pods -o wide || true",
            f"k3s kubectl -n {prefix} get hpa || true",
        ],
        prefix,
        region,
    )
    evidence["primary"] = execute(
        platform["primary_id"],
        [
            "test -f /opt/cloud-final/bootstrap-ready && echo BOOTSTRAP_READY",
            "runuser -u postgres -- psql -X -d campus "
            "-c 'SELECT application_name,state,sync_state FROM pg_stat_replication'",
            "runuser -u postgres -- psql -X -d campus -c 'SHOW credcheck.password_min_length'",
            "runuser -u postgres -- psql -X -d campus -c 'SHOW credcheck.password_min_special'",
            "systemctl list-timers 'cloud-final-*' --no-pager",
        ],
        prefix,
        region,
    )
    evidence["replica"] = execute(
        platform["replica_id"],
        [
            "test -f /opt/cloud-final/bootstrap-ready && echo BOOTSTRAP_READY",
            "runuser -u postgres -- psql -X -d campus -c 'SELECT pg_is_in_recovery()'",
        ],
        prefix,
        region,
    )
    Path("evidence").mkdir(exist_ok=True)
    Path("evidence/cloud-configuration.json").write_text(json.dumps(evidence, indent=2, default=str), encoding="utf-8")
    print(evidence["cluster"])
    print(evidence["primary"])
    print(evidence["replica"])
    print("Bucket versioning, encryption, lifecycle and public-access evidence saved.")


if __name__ == "__main__":
    main()
