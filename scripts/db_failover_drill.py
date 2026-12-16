"""Measure a fenced failover, then rebuild both replicas and restore the original endpoint."""

import base64
import json
import ssl
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from scripts.aws_remote import execute


def main():
    p = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    if not p["url"].startswith("https://ci-bryan-final-alb-") or not p["url"].endswith(".us-east-1.elb.amazonaws.com"):
        raise ValueError("The drill requires this project's HTTPS ALB endpoint")
    context = ssl.create_default_context(cafile="build/lab-ca.pem")
    proof = {"started_at": datetime.now(UTC).isoformat(), "events": []}

    def command(role, commands):
        result = execute(p["instances"][role], commands, p["prefix"], p["region"])
        proof["events"].append({"at": datetime.now(UTC).isoformat(), "role": role, "output": result.strip()})
        Path("evidence/db-failover.json").write_text(json.dumps(proof, indent=2), encoding="utf-8")
        return result

    def action(role, action):
        return command(role, ["python3 /opt/cloud-final/db_drill_action.py " + action])

    def endpoint(host):
        code = """import json,subprocess
ns='ci-bryan-final'
c=json.loads(subprocess.run(['k3s','kubectl','-n',ns,'get','cm','campus-config','-o','json'],capture_output=True,text=True,check=True).stdout)
c['data']['DB_URL']=c['data']['DB_URL'].replace('10.42.20.10',HOST).replace('10.42.21.10',HOST)
subprocess.run(['k3s','kubectl','-n',ns,'apply','-f','-'],input=json.dumps(c),text=True,check=True)
subprocess.run(['k3s','kubectl','-n',ns,'rollout','restart','deployment/campus-app'],check=True)
subprocess.run(['k3s','kubectl','-n',ns,'rollout','status','deployment/campus-app','--timeout=300s'],check=True)
""".replace("HOST", repr(host))
        payload = base64.b64encode(code.encode()).decode()
        command(
            "server",
            [
                f"echo {payload} | base64 -d > /opt/cloud-final/drill-endpoint.py",
                "python3 /opt/cloud-final/drill-endpoint.py",
            ],
        )

    def ready():
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(p["url"] + "/readyz", context=context, timeout=5) as response:  # noqa: S310
                    if response.status == 200:
                        return
            except OSError:
                pass
            time.sleep(2)
        raise TimeoutError("Public readiness did not recover")

    before = json.loads(action("primary", "status"))
    standby = json.loads(action("replica", "status"))
    if before["recovery"] != "f" or standby["recovery"] != "t" or before["rows"] != standby["rows"]:
        raise RuntimeError("The database pair must be healthy and caught up before the drill")
    started = time.monotonic()
    action("primary", "stop")
    action("replica", "promote")
    endpoint(p["replica_ip"])
    ready()
    promoted = json.loads(action("replica", "status"))
    proof["failover_rto_seconds"] = round(time.monotonic() - started, 3)
    proof["before"] = before
    proof["promoted"] = promoted
    proof["observed_lost_rows"] = before["rows"] - promoted["rows"]
    proof["restore_marker_preserved"] = before["markers"] == promoted["markers"]
    proof["rpo_scope"] = (
        "Caught-up controlled drill. Zero observed rows lost does not guarantee zero-loss asynchronous failover."
    )
    Path("evidence/db-failover.json").write_text(json.dumps(proof, indent=2), encoding="utf-8")
    action("primary", "rejoin --upstream " + p["replica_ip"])
    # Rejoin completes its base backup before PostgreSQL starts. Require streaming before failback.
    for _ in range(30):
        if json.loads(action("replica", "status"))["streaming_replicas"] == 1:
            break
        time.sleep(2)
    else:
        raise RuntimeError("The original primary did not rejoin; keep the promoted endpoint active")
    action("replica", "stop")
    action("primary", "promote")
    endpoint(p["primary_ip"])
    ready()
    action("replica", "rejoin --upstream " + p["primary_ip"])
    proof["final_primary"] = json.loads(action("primary", "status"))
    proof["final_replica"] = json.loads(action("replica", "status"))
    proof["completed_at"] = datetime.now(UTC).isoformat()
    proof["original_endpoint_restored"] = True
    Path("evidence/db-failover.json").write_text(json.dumps(proof, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                k: proof[k]
                for k in [
                    "failover_rto_seconds",
                    "observed_lost_rows",
                    "restore_marker_preserved",
                    "original_endpoint_restored",
                ]
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
