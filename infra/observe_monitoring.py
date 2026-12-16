"""Read health and metric series from private monitoring services without credentials in output."""

import json
import subprocess
import urllib.parse
import urllib.request
from datetime import datetime, timezone


def service(name):
    return subprocess.run(["k3s", "kubectl", "-n", "monitoring", "get", "svc", name,
        "-o", "jsonpath={.spec.clusterIP}"], capture_output=True, text=True, check=True).stdout


def read(url):
    with urllib.request.urlopen(url, timeout=20) as response:
        return json.load(response)


prom = "http://" + service("monitoring-kube-prometheus-prometheus") + ":9090"
grafana = "http://" + service("monitoring-grafana")
queries = {"app_scrape": 'up{job="campus-app"}', "app_rate": 'sum(rate(http_requests_total[5m]))',
           "app_p95": 'histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket[5m])) by (le))',
           "pods_ready": 'sum(kube_pod_status_ready{namespace="ci-bryan-final",condition="true"})',
           "node_memory": '100*(1-node_memory_MemAvailable_bytes/node_memory_MemTotal_bytes)'}
result = {"checked_at": datetime.now(timezone.utc).isoformat(), "grafana_health": read(grafana + "/api/health"),
          "queries": {key: read(prom + "/api/v1/query?" + urllib.parse.urlencode({"query": value}))
                      for key, value in queries.items()}}
print(json.dumps(result, indent=2))
