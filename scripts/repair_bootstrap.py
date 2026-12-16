"""Update project provisioning scripts and rerun failed bootstrap after fixing its source."""

import base64
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.aws_remote import execute


def main():
    platform = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    payloads = {
        name: base64.b64encode(Path("infra", name).read_bytes()).decode() for name in ("bootstrap.py", "backup.py")
    }

    def repair(item):
        name, instance_id = item
        commands = [
            "for attempt in $(seq 1 80); do "
            "pgrep -f '^python3 /opt/cloud-final/bootstrap.py$' >/dev/null || break; sleep 3; done",
            "! pgrep -f '^python3 /opt/cloud-final/bootstrap.py$' >/dev/null",
        ]
        commands += [
            f"echo {payload} | base64 -d > /opt/cloud-final/{filename}" for filename, payload in payloads.items()
        ]
        commands += [
            "export DEBIAN_FRONTEND=noninteractive",
            "apt-get update -qq",
            "python3 /opt/cloud-final/bootstrap.py",
            "test -f /opt/cloud-final/bootstrap-ready",
        ]
        try:
            return name, execute(instance_id, commands, platform["prefix"], platform["region"], timeout=1800)
        except Exception as exc:
            return name, f"Repair failed: {type(exc).__name__}: {exc}"

    with ThreadPoolExecutor(max_workers=5) as pool:
        for name, output in pool.map(repair, platform["instances"].items()):
            print(f"{name}: {output or 'BOOTSTRAP_READY'}", flush=True)


if __name__ == "__main__":
    main()
