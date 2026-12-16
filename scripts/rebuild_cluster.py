"""Rebuild only the three project Kubernetes nodes after correcting their network ranges."""

import base64
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.aws_remote import execute


def main():
    platform = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    bootstrap = base64.b64encode(Path("infra/bootstrap.py").read_bytes()).decode()

    def reset(name):
        role = "k3s" if name == "server" else "k3s-agent"
        commands = [
            f"test ! -x /usr/local/bin/{role}-uninstall.sh || /usr/local/bin/{role}-uninstall.sh",
            f"echo {bootstrap} | base64 -d > /opt/cloud-final/bootstrap.py",
            "python3 /opt/cloud-final/bootstrap.py",
        ]
        execute(platform["instances"][name], commands, platform["prefix"], platform["region"], timeout=900)
        print(f"{name}: rebuilt with separate pod/service CIDRs", flush=True)

    # Stop existing agents first, rebuild the server, then rejoin fresh agents.
    for name in ("agent_a", "agent_b"):
        execute(platform["instances"][name], ["systemctl stop k3s-agent"], platform["prefix"], platform["region"])
    reset("server")
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(reset, ["agent_a", "agent_b"]))


if __name__ == "__main__":
    main()
