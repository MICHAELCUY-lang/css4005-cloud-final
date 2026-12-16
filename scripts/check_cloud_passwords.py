"""CI check of the real generated passwords; never print their values."""

import os

import boto3

from app.security import check_password
from scripts.variant import load_variant


def main():
    project = load_variant("config/project.json")
    region = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
    ssm = boto3.client("ssm", region_name=region)
    symbol_required = {"yes": True, "no": False}[project["password_require_symbol"]]
    for role in ("admin", "app_rw", "app_ro", "replication"):
        value = ssm.get_parameter(Name=f"/{project['resource_prefix']}/{role}", WithDecryption=True)["Parameter"][
            "Value"
        ]
        if not check_password(value, project["password_min_length"], symbol_required)["ok"]:
            raise RuntimeError(f"Generated password for {role} fails the configured policy")
    print("All four generated DB passwords satisfy the configured policy; values were not logged.")


if __name__ == "__main__":
    main()
