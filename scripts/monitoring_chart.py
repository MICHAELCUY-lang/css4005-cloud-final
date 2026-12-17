"""Render an operational dashboard from actual CloudWatch datapoints, not generated measurements."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import boto3
import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402


def main():
    p = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    cw = boto3.client("cloudwatch", region_name=p["region"])
    alarm = cw.describe_alarms(AlarmNames=[p["prefix"] + "-unhealthy"])["MetricAlarms"][0]
    lb = next(d for d in alarm["Dimensions"] if d["Name"] == "LoadBalancer")
    now = datetime.now(UTC)

    def series(namespace, metric, dimensions, stat="Average"):
        kwargs = {"ExtendedStatistics": [stat]} if stat == "p95" else {"Statistics": [stat]}
        response = cw.get_metric_statistics(
            Namespace=namespace,
            MetricName=metric,
            Dimensions=dimensions,
            StartTime=now - timedelta(minutes=70),
            EndTime=now,
            Period=60,
            **kwargs,
        )
        return [
            {"at": d["Timestamp"].isoformat(), "value": d["ExtendedStatistics"][stat] if stat == "p95" else d[stat]}
            for d in sorted(response["Datapoints"], key=lambda x: x["Timestamp"])
        ]

    data = {
        "ALB requests / minute": {"ALB": series("AWS/ApplicationELB", "RequestCount", [lb], "Sum")},
        "ALB p95 response time (s)": {"ALB": series("AWS/ApplicationELB", "TargetResponseTime", [lb], "p95")},
        "VM memory used (%)": {
            role: series(p["prefix"] + "/Host", "mem_used_percent", [{"Name": "InstanceId", "Value": instance}])
            for role, instance in p["instances"].items()
        },
        "Replica heartbeat age (s)": {
            "replica": series(
                p["prefix"] + "/Database", "ReplicationLag", [{"Name": "Role", "Value": "replica"}], "Maximum"
            )
        },
    }
    Path("evidence/cloudwatch-series.json").write_text(
        json.dumps({"collected_at": now.isoformat(), "data": data}, indent=2), encoding="utf-8"
    )
    plt.rcParams.update(
        {"font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False}
    )
    fig, axes = plt.subplots(2, 2, figsize=(8, 5.8), layout="constrained")
    for ax, (title, datasets) in zip(axes.flat, data.items(), strict=True):
        for label, values in datasets.items():
            if values:
                ax.plot(
                    [datetime.fromisoformat(v["at"]) for v in values],
                    [v["value"] for v in values],
                    label=label,
                    linewidth=1,
                )
        ax.set_title(title, loc="left", fontsize=10)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M", tz=UTC))
        ax.tick_params(axis="x", labelrotation=30)
        ax.grid(axis="y", alpha=0.2)
        if len(datasets) > 1:
            ax.legend(frameon=False, fontsize=7, ncols=2)
    fig.suptitle("CloudWatch observations during load, maintenance and drills", fontsize=12, fontweight="bold")
    fig.supxlabel("16 December 2026, UTC. Missing datapoints are not filled with zero.", fontsize=9)
    fig.savefig("evidence/figures/cloudwatch-dashboard.png", dpi=200)
    print("Saved real CloudWatch time series and dashboard chart")


if __name__ == "__main__":
    main()
