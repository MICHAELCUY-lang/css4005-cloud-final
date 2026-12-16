"""Read actual GitHub Actions runs and save their observed status as evidence."""

import json
from pathlib import Path

from scripts.github_api import session


def main():
    repository = json.loads(Path("build/github-repository.json").read_text())
    base = "https://api.github.com/repos/" + repository["url"].split("github.com/", 1)[1]
    client = session()
    response = client.get(base + "/actions/runs", params={"per_page": 3}, timeout=20)
    response.raise_for_status()
    runs = []
    for run in response.json()["workflow_runs"]:
        jobs = client.get(base + f"/actions/runs/{run['id']}/jobs", timeout=20)
        jobs.raise_for_status()
        runs.append(
            {
                "id": run["id"],
                "url": run["html_url"],
                "sha": run["head_sha"],
                "status": run["status"],
                "conclusion": run["conclusion"],
                "jobs": [
                    {
                        "name": job["name"],
                        "id": job["id"],
                        "started_at": job["started_at"],
                        "completed_at": job["completed_at"],
                        "status": job["status"],
                        "conclusion": job["conclusion"],
                        "failed_steps": [step["name"] for step in job["steps"] if step["conclusion"] == "failure"],
                    }
                    for job in jobs.json()["jobs"]
                ],
            }
        )
    Path("build/ci-status.json").write_text(json.dumps(runs, indent=2), encoding="utf-8")
    print(json.dumps(runs, indent=2))


if __name__ == "__main__":
    main()
