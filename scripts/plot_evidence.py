"""Plot measured load and HPA samples for the report, preserving the raw inputs."""

import csv
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def main():
    data = list(csv.DictReader(Path("evidence/load-test.csv").open(encoding="utf-8")))
    groups = defaultdict(list)
    start = datetime.fromisoformat(data[0]["timestamp"]).timestamp()
    for row in data:
        second = int((datetime.fromisoformat(row["timestamp"]).timestamp() - start) // 10) * 10
        groups[second].append(row)
    points = []
    for second, rows in sorted(groups.items()):
        values = sorted(float(r["latency_ms"]) for r in rows)
        points.append(
            (
                second,
                len(rows) / 10,
                values[int(0.95 * (len(values) - 1))],
                sum(not 200 <= int(r["status"]) < 400 for r in rows),
            )
        )
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "savefig.facecolor": "white",
        }
    )
    fig, axes = plt.subplots(3, 1, figsize=(9, 6.4), sharex=True, layout="constrained")
    axes[0].plot([p[0] for p in points], [p[1] for p in points], color="#126E82", marker=".")
    axes[0].set_ylabel("Requests / second")
    axes[1].plot([p[0] for p in points], [p[2] for p in points], color="#173B5E", marker=".")
    axes[1].set_ylabel("p95 latency (ms)")
    axes[2].bar([p[0] for p in points], [p[3] for p in points], width=7, color="#A64535")
    axes[2].set_ylabel("Failed requests")
    axes[2].set_xlabel("Seconds since first completed request (10-second buckets)")
    fig.suptitle("Measured HTTPS load, 17,478 requests, 1 failure", fontsize=14, fontweight="bold")
    output = Path("evidence/figures")
    output.mkdir(exist_ok=True)
    fig.savefig(output / "load-test.png", dpi=170)
    plt.close(fig)
    hpa = json.loads(Path("evidence/hpa-samples.json").read_text())
    origin = datetime.fromisoformat(hpa[0]["timestamp"]).timestamp()
    x = [(datetime.fromisoformat(r["timestamp"]).timestamp() - origin) / 60 for r in hpa]
    fig, ax = plt.subplots(figsize=(9, 3.7), layout="constrained")
    ax.step(x, [r["ready_pods"] for r in hpa], where="post", label="Ready pods", color="#126E82", linewidth=2)
    ax.step(x, [r["desired_replicas"] for r in hpa], where="post", label="HPA desired", color="#B47B2B", linestyle="--")
    ax.set(
        ylim=(0, 7),
        yticks=range(0, 7),
        ylabel="Replicas",
        xlabel="Minutes since 20:23:20 UTC, 16 December 2026",
        title="HPA increased replicas from 2 to 6, then returned to 2",
    )
    ax.legend(frameon=False, ncols=2, loc="lower center")
    fig.savefig(output / "hpa-scaling.png", dpi=170)
    plt.close(fig)
    print("Saved two charts from measured CSV/JSON inputs")


if __name__ == "__main__":
    main()
