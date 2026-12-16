"""Authenticated GitHub API session using the existing Git credential helper."""

import os
import shutil
import subprocess

import requests


def session():
    binary = shutil.which("git")
    if not binary:
        raise RuntimeError("Git is required")
    result = subprocess.run(  # noqa: S603 - credential helper with fixed arguments
        [binary, "credential", "fill"],
        input="protocol=https\nhost=github.com\n\n",
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"},
    )
    credentials = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    if not credentials.get("password"):
        raise RuntimeError("Sign in to GitHub with Git Credential Manager")
    client = requests.Session()
    client.headers.update(
        {
            "Authorization": f"Bearer {credentials['password']}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
    )
    return client
