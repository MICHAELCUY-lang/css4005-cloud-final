"""Read a failed workflow's Terraform diagnostics without printing credential-bearing logs."""

import argparse
import io
import zipfile

from scripts.github_api import session


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_id", type=int)
    parser.add_argument("--step", default="terraform -chdir=infra init")
    args = parser.parse_args()
    response = session().get(
        f"https://api.github.com/repos/MICHAELCUY-lang/css4005-cloud-final/actions/runs/{args.run_id}/logs", timeout=30
    )
    response.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        for name in archive.namelist():
            if args.step.lower() in name.lower():
                print(name)
                text = archive.read(name).decode("utf-8").split("##[endgroup]")[-1][-6000:]
                print(text.encode("ascii", "backslashreplace").decode())


if __name__ == "__main__":
    main()
