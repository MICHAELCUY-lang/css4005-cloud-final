"""Explicit us-east-1 on-demand baseline with no assumed Free Tier discounts."""

import json
from datetime import UTC, datetime
from pathlib import Path


def main():
    hours = 730
    lines = [
        ("EC2 t3.medium control plane", 1 * 0.0416 * hours),
        ("EC2 two t3.small agents", 2 * 0.0208 * hours),
        ("EC2 two t3.micro database VMs", 2 * 0.0104 * hours),
        ("NAT gateway hours", 0.045 * hours),
        ("Application Load Balancer hours", 0.0225 * hours),
        ("Three public IPv4 addresses, assumed minimum", 3 * 0.005 * hours),
        ("92 GiB gp3 disks", 92 * 0.08),
    ]
    result = {
        "prepared_at": datetime.now(UTC).isoformat(),
        "region": "us-east-1",
        "monthly_hours": hours,
        "currency": "USD",
        "discount_assumption": "No Free Tier or Academy credit discount applied to resource prices",
        "lines": [{"item": item, "monthly_usd": round(value, 3)} for item, value in lines],
        "base_monthly_usd": round(sum(value for _, value in lines), 3),
        "illustrative_one_lcu_monthly_usd": round(0.008 * hours, 3),
        "excluded": [
            "NAT/data transfer bytes",
            "S3 and ECR",
            "CloudWatch",
            "snapshots",
            "T3 CPU surplus credits",
            "tax",
        ],
        "project_budget_usd": 15,
        "budget_result": "A continuously running deployment exceeds USD 15/month. Use short lab sessions and teardown.",
        "lab_credit_observation": {
            "used_usd": 30.1,
            "total_usd": 50,
            "remaining_usd": 19.9,
            "source": "AWS Academy Learner Lab page, observed 16 December 2026 during this session",
            "scope": "Cumulative account credit usage; cannot attribute the whole amount to this project",
        },
        "sources": [
            "https://docs.aws.amazon.com/prescriptive-guidance/latest/optimize-costs-microsoft-workloads/right-size-selection.html",
            "https://aws.amazon.com/vpc/pricing/",
            "https://aws.amazon.com/elasticloadbalancing/pricing/",
            "https://docs.aws.amazon.com/prescriptive-guidance/latest/optimize-costs-microsoft-workloads/ebs-migrate-gp2-gp3.html",
        ],
        "method": "Reconstructed published-rate estimate, not an exported AWS Pricing Calculator quote",
    }
    Path("evidence/cost-estimate.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("730-hour baseline:", result["base_monthly_usd"], "USD plus variable charges")


if __name__ == "__main__":
    main()
