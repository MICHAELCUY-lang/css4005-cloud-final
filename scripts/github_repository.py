"""Check GitHub sign-in and create the assignment repository from the official template."""

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

import requests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    git = shutil.which("git")
    if not git:
        raise RuntimeError("Git is required")
    environment = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    credentials = subprocess.run(  # noqa: S603 - fixed Git credential helper, no shell
        [git, "credential", "fill"],
        input="protocol=https\nhost=github.com\n\n",
        capture_output=True,
        text=True,
        env=environment,
        timeout=30,
        check=False,
    )
    fields = dict(line.split("=", 1) for line in credentials.stdout.splitlines() if "=" in line)
    if not fields.get("password"):
        print("GitHub sign-in required; no saved Git credential was available.")
        raise SystemExit(1)
    session = requests.Session()
    session.headers.update(
        {
            "Authorization": f"Bearer {fields['password']}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
    )
    user = session.get("https://api.github.com/user", timeout=20)
    if user.status_code != 200:
        print(f"GitHub authentication needs refresh (HTTP {user.status_code}).")
        raise SystemExit(1)
    login = user.json()["login"]
    print(f"GitHub signed in: {login}")
    if not args.publish:
        return
    repository_name = "css4005-cloud-final"
    url = f"https://api.github.com/repos/{login}/{repository_name}"
    existing = session.get(url, timeout=20)
    if existing.status_code == 404:
        response = session.post(
            "https://api.github.com/repos/weeebdev-edu/css4005-final-project/generate",
            json={
                "owner": login,
                "name": repository_name,
                "private": False,
                "description": "CSS4005 final project: Campus Library on AWS Academy, Terraform, k3s and PostgreSQL",
            },
            timeout=30,
        )
        response.raise_for_status()
        repository = response.json()
    else:
        existing.raise_for_status()
        repository = existing.json()
        if repository["private"]:
            raise RuntimeError("Existing repository is private; refusing to change its visibility automatically")
        print("Existing public repository found; remote history must be inspected before any push.")
    Path("build/github-repository.json").write_text(
        json.dumps(
            {
                "url": repository["html_url"],
                "clone_url": repository["clone_url"],
                "default_branch": repository["default_branch"],
                "owner": login,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(repository["html_url"])


if __name__ == "__main__":
    main()
