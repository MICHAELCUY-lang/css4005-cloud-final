"""Record the verified public Pricing Calculator table when native browser downloads are unavailable."""

import csv
import json
from pathlib import Path


def main():
    url = "https://calculator.aws/#/estimate?id=7cda3b8b308b694be85f02be332f33e29b80e76e"
    rows = [
        ("Amazon EC2", 30.37, "One t3.medium control plane, Linux, 730 hours"),
        ("Amazon EC2", 30.37, "Two t3.small agents, Linux, 730 hours"),
        ("Amazon EC2", 15.18, "Two t3.micro database VMs, Linux, 730 hours"),
        ("Amazon EBS", 7.36, "92 GB aggregate gp3 capacity; seven physical volumes; snapshots excluded"),
        ("Amazon VPC", 43.80, "One zonal NAT plus three public IPv4; Regional NAT form placeholders are undeployed"),
        ("Elastic Load Balancing", 22.27, "One ALB with illustrative 1 GB/hour processed, one LCU assumption"),
    ]
    with Path("evidence/aws-calculator-table.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["Service", "Monthly USD", "Assumptions", "Region", "Source"])
        for service, cost, note in rows:
            writer.writerow([service, f"{cost:.2f}", note, "us-east-1", url])
        writer.writerow(["TOTAL", "149.35", "Excludes other variable charges and tax", "us-east-1", url])
    evidence = {
        "observed_date": "2026-12-17",
        "source": url,
        "monthly_usd": 149.35,
        "upfront_usd": 0,
        "annual_usd": 1792.20,
        "includes_illustrative_one_lcu": True,
        "method": "Saved public Calculator quote and UI table transcribed to local CSV; native download API timed out",
        "storage_model": "92 GB aggregate capacity, equivalent base gp3 storage price to seven deployed volumes",
        "vpc_form_caveat": "Regional NAT fields were required by form validation; they are labelled as undeployed. "
        "Verified VPC subtotal 43.80 USD equals one zonal NAT and three IPv4 addresses.",
        "rows": [{"service": service, "monthly_usd": cost, "assumptions": note} for service, cost, note in rows],
    }
    if round(sum(cost for _, cost, _ in rows), 2) != evidence["monthly_usd"]:
        raise ValueError("Calculator line items do not reconcile")
    Path("evidence/aws-calculator.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print("Recorded verified Calculator table and share link; total reconciles to USD 149.35")


if __name__ == "__main__":
    main()
