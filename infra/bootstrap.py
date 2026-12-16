"""EC2 provisioning; credentials are fetched with LabInstanceProfile at runtime."""

import base64
import ipaddress
import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

import boto3

ROOT = Path("/opt/cloud-final")


def run(*args, input=None, env=None):
    result = subprocess.run(args, input=input, text=True, capture_output=True, env=env, check=False)
    if result.returncode:
        # Do not echo SQL or subprocess output: it may contain a secret.
        raise RuntimeError(f"Command failed: {args[0]} (exit {result.returncode})")
    return result.stdout.strip()


def write(path, content, mode=0o600):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(mode)


def download(url, path):
    run("curl", "--fail", "--location", "--retry", "3", "--max-time", "180", "--output", str(path), url)


def parameter(config, key):
    client = boto3.client("ssm", region_name=config["region"])
    for attempt in range(30):
        try:
            return client.get_parameter(Name=f"/{config['prefix']}/{key}", WithDecryption=True)["Parameter"]["Value"]
        except client.exceptions.ParameterNotFound:
            if attempt == 29:
                raise
            time.sleep(10)


def cloudwatch(config):
    download(
        "https://amazoncloudwatch-agent.s3.amazonaws.com/ubuntu/amd64/latest/amazon-cloudwatch-agent.deb",
        ROOT / "cloudwatch.deb",
    )
    run("dpkg", "-i", str(ROOT / "cloudwatch.deb"))
    is_db = config["role"] in {"primary", "replica"}
    log_path = "/var/log/postgresql/postgresql-*.log" if is_db else "/var/log/containers/*.log"
    agent_config = {
        "agent": {"metrics_collection_interval": 60},
        "metrics": {
            "namespace": f"{config['prefix']}/Host",
            "append_dimensions": {"InstanceId": "${aws:InstanceId}"},
            "metrics_collected": {"mem": {"measurement": ["mem_used_percent"]},
                                  "disk": {"measurement": ["used_percent"], "resources": ["/"]}},
        },
        "logs": {"logs_collected": {"files": {"collect_list": [{
            "file_path": log_path, "log_group_name": f"/{config['prefix']}/{'db' if is_db else 'app'}",
            "log_stream_name": "{instance_id}", "retention_in_days": 7,
        }]}}},
    }
    write(ROOT / "cloudwatch.json", json.dumps(agent_config))
    run("/opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl", "-a", "fetch-config", "-m", "ec2",
        "-c", f"file:{ROOT}/cloudwatch.json", "-s")


def cluster(config):
    run("apt-get", "install", "-y", "python3-yaml")
    import yaml

    write("/etc/rancher/k3s/token", parameter(config, "k3s_token"))
    settings = {
        "token-file": "/etc/rancher/k3s/token",
        "node-label": [f"topology.kubernetes.io/zone={config['zone']}"],
        "kubelet-arg": ["image-credential-provider-bin-dir=/opt/cloud-final/bin",
                        "image-credential-provider-config=/opt/cloud-final/ecr-provider.yaml"],
    }
    if config["role"] == "agent":
        settings["server"] = f"https://{config['server_ip']}:6443"
    else:
        settings.update(cluster_network(config["project"]["vpc_cidr"]))
        settings["secrets-encryption"] = True
        settings["write-kubeconfig-mode"] = "0600"
    write("/etc/rancher/k3s/config.yaml", yaml.safe_dump(settings))
    registry = "*.dkr.ecr.*.amazonaws.com"
    write(ROOT / "ecr-provider.yaml", yaml.safe_dump({
        "apiVersion": "kubelet.config.k8s.io/v1", "kind": "CredentialProviderConfig",
        "providers": [{"name": "ecr-provider", "matchImages": [registry],
                       "defaultCacheDuration": "6h", "apiVersion": "credentialprovider.kubelet.k8s.io/v1"}],
    }))
    provider = '''#!/usr/bin/python3
import base64, json, sys, boto3
request = json.load(sys.stdin)
registry = request['image'].split('/')[0]
region = registry.split('.')[3]
token = boto3.client('ecr', region_name=region).get_authorization_token()['authorizationData'][0]['authorizationToken']
username, password = base64.b64decode(token).decode().split(':', 1)
json.dump({'apiVersion': 'credentialprovider.kubelet.k8s.io/v1', 'kind': 'CredentialProviderResponse',
           'cacheKeyType': 'Registry', 'cacheDuration': '6h',
           'auth': {registry: {'username': username, 'password': password}}}, sys.stdout)
'''
    write(ROOT / "bin/ecr-provider", provider, 0o700)
    download("https://get.k3s.io", ROOT / "install-k3s.sh")
    run("sh", str(ROOT / "install-k3s.sh"), env={**os.environ, "INSTALL_K3S_VERSION": "v1.37.3+k3s1",
        "INSTALL_K3S_EXEC": config["role"]})


def cluster_network(vpc_cidr):
    ranges = {"cluster-cidr": "10.244.0.0/16", "service-cidr": "10.96.0.0/12"}
    vpc = ipaddress.ip_network(vpc_cidr)
    if any(vpc.overlaps(ipaddress.ip_network(cidr)) for cidr in ranges.values()):
        raise ValueError("Kubernetes pod/service networks must not overlap the VPC")
    return {**ranges, "cluster-dns": "10.96.0.10"}


def sql_literal(value):
    return "'" + value.replace("'", "''") + "'"


def psql(statement, database="postgres"):
    return run("runuser", "-u", "postgres", "--", "psql", "-X", "-v", "ON_ERROR_STOP=1", "-d", database,
               input=statement)


def database(config):
    run("apt-get", "install", "-y", "postgresql", "postgresql-contrib", "postgresql-server-dev-14",
        "build-essential", "libkrb5-dev", "libssl-dev", "git")
    run("systemctl", "stop", "postgresql")
    if not Path("/data/postgresql").exists():
        devices = json.loads(run("lsblk", "-J", "-o", "NAME,TYPE,MOUNTPOINTS,FSTYPE"))["blockdevices"]
        disks = [d for d in devices if d["type"] == "disk" and not d.get("children")
                 and not any(d.get("mountpoints") or [])]
        if len(disks) != 1:
            raise RuntimeError("Expected exactly one unmounted database data disk")
        disk = "/dev/" + disks[0]["name"]
        if not disks[0].get("fstype"):
            run("mkfs.ext4", "-F", disk)
        Path("/data").mkdir(exist_ok=True)
        uuid = run("blkid", "-s", "UUID", "-o", "value", disk)
        with Path("/etc/fstab").open("a") as f:
            f.write(f"\nUUID={uuid} /data ext4 defaults,nofail 0 2\n")
        run("mount", "/data")
        run("chown", "postgres:postgres", "/data")
        Path("/data").chmod(0o750)
        shutil.copytree("/var/lib/postgresql/14/main", "/data/postgresql")
        run("chown", "-R", "postgres:postgres", "/data/postgresql")
        Path("/data/postgresql").chmod(0o700)
    if not (ROOT / "credcheck/credcheck.so").exists():
        if not (ROOT / "credcheck/.git").exists():
            run("git", "clone", "--depth", "1", "https://github.com/HexaCluster/credcheck.git", str(ROOT / "credcheck"))
        run("git", "-C", str(ROOT / "credcheck"), "fetch", "--depth", "1", "origin",
            "5f295679efea1c2b392667f2ee44adaf3b1acb40")
        run("git", "-C", str(ROOT / "credcheck"), "checkout", "--detach", "FETCH_HEAD")
        run("make", "-C", str(ROOT / "credcheck"))
        run("make", "-C", str(ROOT / "credcheck"), "install")
    project = config["project"]
    db_config = f"""data_directory = '/data/postgresql'
listen_addresses = '*'
password_encryption = 'scram-sha-256'
shared_preload_libraries = 'credcheck'
credcheck.password_min_length = {project['password_min_length']}
credcheck.password_min_special = {1 if project['password_require_symbol'] == 'yes' else 0}
credcheck.password_min_upper = 1
credcheck.password_min_lower = 1
credcheck.password_min_digit = 1
wal_level = replica
max_wal_senders = 5
wal_keep_size = '256MB'
max_connections = 100
log_connections = on
log_disconnections = on
"""
    write("/etc/postgresql/14/main/conf.d/cloud-final.conf", db_config, 0o644)
    hba = "local all postgres peer\nlocal all all peer\n"
    for cidr in config["app_cidrs"]:
        hba += f"hostssl campus admin,app_rw,app_ro {cidr} scram-sha-256\n"
    for cidr in config["db_cidrs"]:
        hba += f"hostssl replication replication {cidr} scram-sha-256\n"
        hba += f"hostssl campus app_ro {cidr} scram-sha-256\n"
    write("/etc/postgresql/14/main/pg_hba.conf", hba, 0o640)
    run("chown", "postgres:postgres", "/etc/postgresql/14/main/pg_hba.conf")
    if config["role"] == "primary":
        run("systemctl", "start", "postgresql")
        if not (ROOT / "database-ready").exists():
            statements = []
            for role in ("admin", "app_rw", "app_ro", "replication"):
                password = parameter(config, role)
                options = "REPLICATION" if role == "replication" else ""
                statements.append(f"CREATE ROLE {role} LOGIN {options} PASSWORD {sql_literal(password)};")
            psql("\n".join(statements))
            psql("CREATE DATABASE campus OWNER admin;")
            psql("""REVOKE ALL ON DATABASE campus FROM PUBLIC;
GRANT CONNECT ON DATABASE campus TO admin, app_rw, app_ro;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO admin;
GRANT USAGE ON SCHEMA public TO app_rw, app_ro;
SET ROLE admin;
CREATE TABLE public.items (
 id SERIAL PRIMARY KEY, title VARCHAR(200) NOT NULL, description TEXT NOT NULL DEFAULT '',
 created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 attachment_key VARCHAR(300), attachment_name VARCHAR(200), attachment_type VARCHAR(100)
);
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_rw;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_rw;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO app_ro;
ALTER DEFAULT PRIVILEGES FOR ROLE admin IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_rw;
ALTER DEFAULT PRIVILEGES FOR ROLE admin IN SCHEMA public GRANT SELECT ON TABLES TO app_ro;
ALTER DEFAULT PRIVILEGES FOR ROLE admin IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO app_rw;
""", "campus")
            write(ROOT / "database-ready", "initialized\n")
    else:
        if not Path("/data/postgresql/standby.signal").exists() and not (ROOT / "replica-ready").exists():
            # This path was initialized from the empty default cluster, never from user data.
            shutil.rmtree("/data/postgresql")
            password = parameter(config, "replication")
            for attempt in range(60):
                try:
                    run("runuser", "-u", "postgres", "--", "pg_basebackup", "-h", config["primary_ip"],
                        "-U", "replication", "-D", "/data/postgresql", "-R", "-X", "stream",
                        env={**os.environ, "PGPASSWORD": password, "PGSSLMODE": "require"})
                    break
                except RuntimeError:
                    if attempt == 59:
                        raise
                    if Path("/data/postgresql").exists():
                        shutil.rmtree("/data/postgresql")
                    time.sleep(10)
            # libpq reads replication credentials from a postgres-only password file.
            pgpass = f"{config['primary_ip']}:5432:replication:replication:{password}\n"
            write("/var/lib/postgresql/.pgpass", pgpass)
            run("chown", "postgres:postgres", "/var/lib/postgresql/.pgpass")
            write(ROOT / "replica-ready", "initialized\n")
        run("systemctl", "start", "postgresql")
    run("systemctl", "enable", "postgresql")
    for name, action, schedule in (("backup", "backup", "*:0/10"),
                                   ("snapshot", "snapshot", "hourly"),
                                   ("db-metrics", "metrics", "*:0/1")):
        write(f"/etc/systemd/system/cloud-final-{name}.service", f"""[Unit]
Description=Cloud Final {action}
After=postgresql.service network-online.target
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /opt/cloud-final/backup.py {action}
UMask=0077
""", 0o644)
        write(f"/etc/systemd/system/cloud-final-{name}.timer", f"""[Unit]
Description=Schedule Cloud Final {action}
[Timer]
OnCalendar={schedule}
Persistent=true
[Install]
WantedBy=timers.target
""", 0o644)
    run("systemctl", "daemon-reload")
    for name in ("backup", "snapshot", "db-metrics"):
        run("systemctl", "enable", "--now", f"cloud-final-{name}.timer")


def main():
    config = json.loads((ROOT / "config.json").read_text())
    if config["role"] in {"server", "agent"}:
        cluster(config)
    else:
        database(config)
    cloudwatch(config)
    write(ROOT / "bootstrap-ready", "ready\n")


if __name__ == "__main__":
    main()
