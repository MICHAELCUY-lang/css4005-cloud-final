"""Guarded database drill actions; old data directories are preserved during rejoin."""

import argparse
import json
import os
import pwd
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import boto3


def sql(statement):
    response = subprocess.run(["runuser", "-u", "postgres", "--", "psql", "-XAt", "-v", "ON_ERROR_STOP=1",
                               "-d", "campus"], input=statement, capture_output=True, text=True, check=True)
    return response.stdout.strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["status", "stop", "promote", "rejoin"])
    parser.add_argument("--upstream", choices=["10.42.20.10", "10.42.21.10"])
    args = parser.parse_args()
    config = json.loads(Path("/opt/cloud-final/config.json").read_text())
    if config["prefix"] != "ci-bryan-final" or config["role"] not in {"primary", "replica"}:
        raise RuntimeError("This action is limited to the project's database VMs")
    if args.action == "status":
        print(json.dumps({"recovery": sql("SELECT pg_is_in_recovery()"),
            "rows": int(sql("SELECT count(*) FROM items")),
            "markers": sql("SELECT string_agg(title,',') FROM items WHERE title LIKE 'restore-proof-%'"),
            "streaming_replicas": int(sql("SELECT count(*) FROM pg_stat_replication WHERE state='streaming'"))}))
    elif args.action == "stop":
        subprocess.run(["pg_ctlcluster", "14", "main", "stop", "--mode", "fast"], check=True)
        print("Fenced PostgreSQL on " + config["role"])
    elif args.action == "promote":
        if sql("SELECT pg_is_in_recovery()") != "t":
            raise RuntimeError("Promotion requires a standby")
        subprocess.run(["pg_ctlcluster", "14", "main", "promote"], check=True)
        print("Promoted " + config["role"])
    else:
        if not args.upstream:
            parser.error("rejoin needs an explicit project upstream IP")
        subprocess.run(["pg_ctlcluster", "14", "main", "stop", "--mode", "fast"], capture_output=True)
        directory = Path("/data/postgresql")
        if directory.resolve() != directory or not (directory / "PG_VERSION").exists():
            raise RuntimeError("Unexpected data path; refusing to move it")
        preserved = directory.with_name("postgresql-before-drill-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S"))
        directory.rename(preserved)
        directory.mkdir(mode=0o700)
        owner = pwd.getpwnam("postgres")
        os.chown(directory, owner.pw_uid, owner.pw_gid)
        password = boto3.client("ssm", region_name=config["region"]).get_parameter(
            Name="/" + config["prefix"] + "/replication", WithDecryption=True)["Parameter"]["Value"]
        passfile = Path("/var/lib/postgresql/.pgpass")
        passfile.write_text(args.upstream + ":5432:replication:replication:" + password + "\n")
        passfile.chmod(0o600)
        os.chown(passfile, owner.pw_uid, owner.pw_gid)
        response = subprocess.run(["runuser", "-u", "postgres", "--", "pg_basebackup", "-h", args.upstream,
            "-U", "replication", "-D", str(directory), "-R", "-X", "stream"],
            env={**os.environ, "PGPASSFILE": str(passfile), "PGSSLMODE": "require"}, capture_output=True)
        if response.returncode:
            raise RuntimeError("Rejoin failed; the old database is preserved at " + str(preserved))
        subprocess.run(["pg_ctlcluster", "14", "main", "start"], check=True)
        print("Rejoined as standby; previous data preserved at " + str(preserved))


if __name__ == "__main__":
    main()
