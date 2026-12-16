"""Collect bootstrap diagnostics from project VMs through SSM."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.aws_remote import execute


def main():
    platform = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    commands = [
        "cloud-init status --long || true",
        "test ! -f /opt/cloud-final/bootstrap-ready || echo BOOTSTRAP_READY",
        "systemctl is-active k3s k3s-agent postgresql || true",
        "tail -n 18 /var/log/cloud-init-output.log",
    ]

    def inspect(item):
        name, instance_id = item
        try:
            output = execute(instance_id, commands, platform["prefix"], platform["region"], timeout=120)
        except Exception as exc:
            output = f"Inspection failed: {type(exc).__name__}: {exc}"
        return name, output

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = dict(pool.map(inspect, platform["instances"].items()))
    Path("build/bootstrap-status.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    for name, output in results.items():
        print(f"{name}:\n{output}\n")


if __name__ == "__main__":
    main()
