"""Exercise the built image with a real PostgreSQL container and a DML-only app role."""

import json
import os
import secrets
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from urllib.parse import quote

import requests


def main():
    docker = shutil.which("docker")
    if not docker:
        raise RuntimeError("Docker is required")
    suffix = uuid.uuid4().hex[:8]
    network, database, application = (f"cloud-final-check-{suffix}-{name}" for name in ("net", "db", "app"))
    password = secrets.token_urlsafe(32) + "9aA!"
    environment = {
        **os.environ,
        "POSTGRES_PASSWORD": password,
        "SECRET_KEY": secrets.token_urlsafe(48),
        "DB_URL": f"postgresql+psycopg://app_rw:{quote(password, safe='')}@{database}:5432/campus",
        "AUTO_CREATE_SCHEMA": "false",
        "STORAGE_BACKEND": "local",
        "BUCKET": "/app/data/uploads",
    }

    def run(*arguments, **options):
        return subprocess.run(  # noqa: S603 - generated argv, no shell
            [docker, *arguments],
            env=environment,
            text=True,
            capture_output=True,
            **options,
        )

    created = []
    try:
        run("network", "create", network, check=True)
        created.append(network)
        run(
            "run",
            "-d",
            "--rm",
            "--name",
            database,
            "--network",
            network,
            "--env",
            "POSTGRES_PASSWORD",
            "--env",
            "POSTGRES_DB=campus",
            "postgres:14",
            check=True,
        )
        created.append(database)
        for attempt in range(90):
            if run("exec", database, "pg_isready", "-U", "postgres", "-d", "campus").returncode == 0:
                break
            if attempt == 89:
                raise TimeoutError("Local PostgreSQL did not become ready")
            time.sleep(1)
        sql = f"""CREATE ROLE app_rw LOGIN PASSWORD '{password}';
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
CREATE TABLE items (id SERIAL PRIMARY KEY, title VARCHAR(200) NOT NULL,
 description TEXT NOT NULL DEFAULT '', created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 attachment_key VARCHAR(300), attachment_name VARCHAR(200), attachment_type VARCHAR(100));
GRANT USAGE ON SCHEMA public TO app_rw;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE items TO app_rw;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_rw;
"""
        run(
            "exec",
            "-i",
            database,
            "psql",
            "-U",
            "postgres",
            "-d",
            "campus",
            "-v",
            "ON_ERROR_STOP=1",
            input=sql,
            check=True,
        )
        run(
            "run",
            "-d",
            "--rm",
            "--name",
            application,
            "--network",
            network,
            "--publish",
            "127.0.0.1::8000",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--tmpfs",
            "/tmp:rw,nosuid,noexec,size=64m",  # noqa: S108
            "--tmpfs",
            "/app/data/uploads:rw,nosuid,noexec,size=16m,uid=10001,gid=10001,mode=0700",
            "--env",
            "SECRET_KEY",
            "--env",
            "DB_URL",
            "--env",
            "AUTO_CREATE_SCHEMA",
            "--env",
            "STORAGE_BACKEND",
            "--env",
            "BUCKET",
            "campus-app:local-check",
            check=True,
        )
        created.append(application)
        port = run("port", application, "8000", check=True).stdout.strip().rsplit(":", 1)[1]
        url = f"http://127.0.0.1:{port}"
        for attempt in range(60):
            try:
                if requests.get(url + "/readyz", timeout=2).status_code == 200:
                    break
            except requests.RequestException:
                pass
            if attempt == 59:
                raise TimeoutError("Read-only application container did not become ready")
            time.sleep(1)
        response = requests.post(url + "/api/items", json={"title": "Local smoke test"}, timeout=5)
        response.raise_for_status()
        item_id = response.json()["id"]
        upload = requests.post(
            url + f"/api/items/{item_id}/attachment",
            files={"file": ("proof.txt", b"local runtime proof", "text/plain")},
            timeout=5,
        )
        upload.raise_for_status()
        download = requests.get(url + f"/api/items/{item_id}/attachment", timeout=5)
        if download.content != b"local runtime proof":
            raise RuntimeError("Attachment round trip failed")
        ddl = run(
            "exec",
            database,
            "psql",
            "-U",
            "app_rw",
            "-d",
            "campus",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            "CREATE TABLE forbidden(id integer)",
        )
        if ddl.returncode == 0 or "permission denied" not in ddl.stderr:
            raise RuntimeError("DML-only role did not reject CREATE TABLE")
        weak = requests.post(url + "/api/admin/check-password", json={"password": "short"}, timeout=5).json()
        if weak["ok"]:
            raise RuntimeError("Weak password was accepted")
        result = {
            "environment": "local Docker, not AWS",
            "database": "PostgreSQL 14",
            "ready": True,
            "crud_create": response.status_code == 201,
            "attachment_roundtrip": True,
            "app_rw_ddl_denied": True,
            "weak_password_rejected": True,
            "non_root_uid": run("exec", application, "id", "-u", check=True).stdout.strip(),
            "read_only_root": True,
        }
        Path("build").mkdir(exist_ok=True)
        Path("build/local-smoke.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result, indent=2))
    finally:
        for name in reversed(created):
            if name == network:
                run("network", "rm", name)
            else:
                run("rm", "-f", name)


if __name__ == "__main__":
    main()
