"""Run an operational command on one project role through SSM."""

import argparse
import base64
import json
from pathlib import Path

from scripts.aws_remote import execute


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["server", "agent_a", "agent_b", "primary", "replica"])
    parser.add_argument("--command", action="append", default=[])
    parser.add_argument("--script", type=Path)
    parser.add_argument("--upload-only", action="store_true")
    args = parser.parse_args()
    platform = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    commands = args.command
    if args.script:
        payload = base64.b64encode(args.script.read_bytes()).decode()
        destination = f"/opt/cloud-final/{args.script.name}"
        commands += [f"echo {payload} | base64 -d > {destination}", f"chmod 700 {destination}"]
        if not args.upload_only:
            commands += [f"python3 {destination}"]
    if not commands:
        parser.error("Provide a command or script")
    print(execute(platform["instances"][args.role], commands, platform["prefix"], platform["region"]))


if __name__ == "__main__":
    main()
