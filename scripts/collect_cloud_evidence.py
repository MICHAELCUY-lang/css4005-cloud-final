"""Collect read-only cloud operational evidence without secrets or signed object URLs."""

import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import boto3


def main():
    config = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    prefix, region = config["prefix"], config["region"]
    cloud = boto3.Session(region_name=region)
    cw = cloud.client("cloudwatch")
    now = datetime.now(UTC)
    alarms = cw.describe_alarms(AlarmNamePrefix=prefix)["MetricAlarms"]
    histories = cw.describe_alarm_history(
        AlarmName=prefix + "-unhealthy", StartDate=now - timedelta(hours=6), MaxRecords=100
    )["AlarmHistoryItems"]
    metrics = cw.list_metrics(Namespace=prefix + "/Database")["Metrics"]
    host_metrics = cw.list_metrics(Namespace=prefix + "/Host", MetricName="mem_used_percent")["Metrics"]
    logs = cloud.client("logs")
    query = logs.start_query(
        logGroupName="/" + prefix + "/app",
        startTime=int((now - timedelta(hours=2)).timestamp()),
        endTime=int(now.timestamp()),
        queryString="fields @timestamp, @message | filter @message like /request_id/ | sort @timestamp desc | limit 3",
    )["queryId"]
    for _ in range(20):
        response = logs.get_query_results(queryId=query)
        if response["status"] != "Running" and response["status"] != "Scheduled":
            break
        time.sleep(1)
    # The request log middleware logs method/path/status/request_id, never authorization headers or signed URLs.
    groups = logs.describe_log_groups(logGroupNamePrefix="/" + prefix)["logGroups"]
    snapshots = cloud.client("ec2").describe_snapshots(
        OwnerIds=["self"], Filters=[{"Name": "tag:Project", "Values": [prefix]}]
    )["Snapshots"]
    result = {
        "checked_at": now.isoformat(),
        "alarms": [
            {k: a[k] for k in ["AlarmName", "StateValue", "StateUpdatedTimestamp", "AlarmActions", "OKActions"]}
            for a in alarms
        ],
        "unhealthy_alarm_history": histories,
        "database_metrics": metrics,
        "host_memory_metrics": host_metrics,
        "request_logs": response,
        "log_groups": [{k: g[k] for k in ["logGroupName", "retentionInDays", "storedBytes"]} for g in groups],
        "snapshots": [
            {k: s[k] for k in ["SnapshotId", "VolumeSize", "State", "StartTime", "Encrypted"]} for s in snapshots
        ],
    }
    Path("evidence/cloud-operations.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    print(
        "Saved operational evidence:",
        len(alarms),
        "alarms;",
        len(snapshots),
        "snapshots; log query",
        response["status"],
    )


if __name__ == "__main__":
    main()
