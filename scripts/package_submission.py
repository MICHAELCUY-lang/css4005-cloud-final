"""Package only reviewed source, report and sanitized evidence; never include cloud state or credentials."""

import hashlib
import json
import zipfile
from pathlib import Path


def main():
    root = Path.cwd().resolve()
    target = root / "output/CSS4005-MICHAEL-BRYAN-MANDEY-S26078853.zip"
    directories = ["app", "config", "deploy", "docs", "evidence", "infra", "scripts", "tests", ".github"]
    extensions = {
        ".py",
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".tf",
        ".tftpl",
        ".hcl",
        ".md",
        ".txt",
        ".csv",
        ".png",
        ".jpg",
        ".jpeg",
    }
    forbidden_parts = {".git", ".terraform", ".venv", "__pycache__", "raw", "secrets"}
    # infra/modules/secrets contains Terraform code, not runtime secret values.
    files = []
    for directory in directories:
        for file in (root / directory).rglob("*"):
            relative = file.relative_to(root)
            parts = set(relative.parts)
            forbidden = forbidden_parts - (
                {"secrets"} if relative.parts[:3] == ("infra", "modules", "secrets") else set()
            )
            if not file.is_file() or parts & forbidden or file.suffix not in extensions:
                continue
            if (
                any(token in file.name for token in ["tfstate", "tfvars", "tfplan"])
                and file.name != "terraform.tfvars.example"
            ):
                continue
            files.append(file)
    for name in [
        "README.md",
        "REPORT.md",
        "Dockerfile",
        ".dockerignore",
        ".gitignore",
        ".gitattributes",
        ".gitleaksignore",
        ".env.example",
        "pyproject.toml",
        "requirements.txt",
        "requirements-dev.txt",
        "requirements-report.txt",
        "compose.yaml",
        "Makefile",
        "LICENSE",
    ]:
        if (root / name).is_file():
            files.append(root / name)
    report = root / "output/pdf/REPORT.pdf"
    if not report.exists():
        raise RuntimeError("Export and inspect the report before packaging")
    files.append(report)
    records = []
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(set(files)):
            name = "REPORT.pdf" if file == report else file.relative_to(root).as_posix()
            archive.write(file, name)
            records.append({"file": name, "sha256": hashlib.sha256(file.read_bytes()).hexdigest()})
        archive.writestr("MANIFEST.json", json.dumps(records, indent=2))
    print("Submission archive:", target.name, "files:", len(records), "bytes:", target.stat().st_size)


if __name__ == "__main__":
    main()
