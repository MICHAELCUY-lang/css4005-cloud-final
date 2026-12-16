"""Verify database privileges, password enforcement, backups and a timed restore on the project primary."""

import json
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path


def sql(statement, database="campus", check=True):
    result = subprocess.run(["runuser", "-u", "postgres", "--", "psql", "-X", "-A", "-t",
        "-v", "ON_ERROR_STOP=1", "-d", database], input=statement, text=True, capture_output=True)
    if check and result.returncode:
        raise RuntimeError("Database verification SQL failed; inspect the database locally")
    return result


def main():
    config = json.loads(Path("/opt/cloud-final/config.json").read_text())
    if config["prefix"] != "ci-bryan-final" or sql("SELECT pg_is_in_recovery()").stdout.strip() != "f":
        raise RuntimeError("Run this check only on the project's current primary")
    result = {"checked_at": datetime.now(timezone.utc).isoformat(), "environment": "AWS Academy",
              "project": config["prefix"], "checks": {}}
    probes = {
        "app_rw_ddl_denied": "BEGIN; SET LOCAL ROLE app_rw; CREATE TABLE public.forbidden_probe(id integer); ROLLBACK;",
        "app_ro_insert_denied": "BEGIN; SET LOCAL ROLE app_ro; INSERT INTO items(title) VALUES('forbidden'); ROLLBACK;",
        "weak_password_denied": "BEGIN; CREATE ROLE password_policy_probe LOGIN PASSWORD 'weak'; ROLLBACK;",
    }
    for name, statement in probes.items():
        response = sql(statement, check=False)
        result["checks"][name] = response.returncode != 0
        if response.returncode == 0:
            raise RuntimeError(f"Required denial was not enforced: {name}")
    result["password_min_length"] = int(sql("SHOW credcheck.password_min_length").stdout.strip())
    result["password_min_special"] = int(sql("SHOW credcheck.password_min_special").stdout.strip())
    result["replication"] = json.loads(sql("SELECT COALESCE(json_agg(row_to_json(t)), '[]'::json) "
        "FROM (SELECT application_name,state,sync_state FROM pg_stat_replication) t").stdout)
    marker = "restore-proof-" + uuid.uuid4().hex
    sql("SET ROLE admin; INSERT INTO public.items(title,description) VALUES('" + marker + "','Cloud restore test');")
    count = int(sql("SELECT count(*) FROM items").stdout.strip())
    dump = subprocess.run(["runuser", "-u", "postgres", "--", "pg_dump", "-Fc", "campus"],
                           capture_output=True, check=True).stdout
    fresh = "campus_restore_" + uuid.uuid4().hex[:10]
    started = time.monotonic()
    sql("CREATE DATABASE " + fresh, database="postgres")
    restore = subprocess.run(["runuser", "-u", "postgres", "--", "pg_restore", "--exit-on-error",
        "--no-owner", "--no-privileges", "-d", fresh], input=dump, capture_output=True)
    if restore.returncode:
        raise RuntimeError("Logical restore failed")
    restored = int(sql("SELECT count(*) FROM items", database=fresh).stdout.strip())
    marker_count = int(sql("SELECT count(*) FROM items WHERE title='" + marker + "'", database=fresh).stdout.strip())
    elapsed = round(time.monotonic() - started, 3)
    result["restore"] = {"database": fresh, "source_rows": count, "restored_rows": restored,
        "marker_found": marker_count == 1, "duration_seconds": elapsed,
        "rto_target_seconds": 1800, "rto_met": elapsed <= 1800}
    if restored != count or marker_count != 1:
        raise RuntimeError("Restored data does not match the source")
    backup = subprocess.run(["python3", "/opt/cloud-final/backup.py", "backup"], capture_output=True, text=True)
    snapshot = subprocess.run(["python3", "/opt/cloud-final/backup.py", "snapshot"], capture_output=True, text=True)
    result["checks"]["logical_backup_uploaded"] = backup.returncode == 0
    result["checks"]["snapshot_created"] = snapshot.returncode == 0
    Path("/opt/cloud-final/database-proof.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    if backup.returncode or snapshot.returncode:
        raise RuntimeError("Backup or snapshot check failed; inspect the corresponding service")


if __name__ == "__main__":
    main()
