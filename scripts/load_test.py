"""Measure request failures and latency during load, rollout and failure drills."""

import argparse
import csv
import json
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--rps", type=float, default=20)
    parser.add_argument("--ca-cert")
    parser.add_argument("--output", default="build/load-test.csv")
    args = parser.parse_args()
    if urllib.parse.urlsplit(args.url).scheme not in {"http", "https"}:
        parser.error("Use an HTTP or HTTPS endpoint")
    if min(args.duration, args.workers, args.rps) <= 0:
        parser.error("duration, workers and rps must be positive")
    context = ssl.create_default_context(cafile=args.ca_cert)
    samples = []
    lock = threading.Lock()
    deadline = time.monotonic() + args.duration

    def worker():
        while time.monotonic() < deadline:
            start = time.monotonic()
            try:
                with urllib.request.urlopen(args.url, timeout=5, context=context) as response:  # noqa: S310
                    response.read()
                    status = response.status
            except urllib.error.HTTPError as error:
                status = error.code
            except (OSError, TimeoutError, urllib.error.URLError):
                status = 0
            sample = {
                "timestamp": datetime.now(UTC).isoformat(),
                "status": status,
                "latency_ms": round((time.monotonic() - start) * 1000, 3),
            }
            with lock:
                samples.append(sample)
            time.sleep(max(0, args.workers / args.rps - (time.monotonic() - start)))

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(lambda _: worker(), range(args.workers)))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["timestamp", "status", "latency_ms"])
        writer.writeheader()
        writer.writerows(samples)
    failures = sum(not 200 <= sample["status"] < 400 for sample in samples)
    latencies = sorted(sample["latency_ms"] for sample in samples)
    summary = {
        "requests": len(samples),
        "failures": failures,
        "p95_ms": latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))] if latencies else None,
        "samples": str(output),
    }
    output.with_suffix(".json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    raise SystemExit(1 if failures else 0)


if __name__ == "__main__":
    main()
