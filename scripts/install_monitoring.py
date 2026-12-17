"""Install private Prometheus/Grafana dashboards through SSM."""

import argparse
import base64
import json
from pathlib import Path

from scripts.aws_remote import execute
from scripts.variant import load_variant


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server-id", required=True)
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()
    project = load_variant("config/project.json")
    prefix = project["resource_prefix"]
    dashboard = json.loads(Path("deploy/local/grafana/dashboards/campus-app.json").read_text())
    configmap = {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {"name": "campus-dashboard", "namespace": "monitoring", "labels": {"grafana_dashboard": "1"}},
        "data": {"campus-app.json": json.dumps(dashboard)},
    }
    encoded_dashboard = base64.b64encode(json.dumps(configmap).encode()).decode()
    code = f"""import base64, io, json, os, subprocess, tarfile, urllib.request, boto3
from pathlib import Path
import yaml
subprocess.run(['curl','--fail','--location','--retry','3','--output','/opt/cloud-final/helm.tar.gz',
    'https://get.helm.sh/helm-v3.19.0-linux-amd64.tar.gz'],check=True,capture_output=True)
with tarfile.open('/opt/cloud-final/helm.tar.gz', mode='r:gz') as archive:
    Path('/usr/local/bin/helm').write_bytes(archive.extractfile('linux-amd64/helm').read())
os.chmod('/usr/local/bin/helm', 0o755)
password = boto3.client('ssm', region_name={args.region!r}).get_parameter(
    Name='/{prefix}/grafana', WithDecryption=True)['Parameter']['Value']
values = {{'grafana': {{'adminPassword': password, 'service': {{'type': 'ClusterIP'}},
    'nodeSelector': {{'node-role.kubernetes.io/control-plane':'true'}},
    'livenessProbe': {{'httpGet':{{'path':'/api/health','port':3000}},'initialDelaySeconds':240,
                      'timeoutSeconds':10,'periodSeconds':20,'failureThreshold':10}},
    'readinessProbe': {{'httpGet':{{'path':'/api/health','port':3000}},'timeoutSeconds':5}},
    'resources': {{'requests': {{'memory': '256Mi','cpu':'100m'}}, 'limits': {{'memory': '768Mi','cpu':'1000m'}}}}}},
 'prometheus': {{'prometheusSpec': {{'retention':'6h',
    'resources': {{'requests': {{'memory':'256Mi'}}, 'limits': {{'memory':'768Mi'}}}},
    'additionalScrapeConfigs': [{{'job_name':'campus-app', 'kubernetes_sd_configs':[{{'role':'pod'}}],
      'relabel_configs': [
        {{'source_labels':['__meta_kubernetes_pod_annotation_prometheus_io_scrape'], 'action':'keep','regex':'true'}},
        {{'source_labels':['__address__','__meta_kubernetes_pod_annotation_prometheus_io_port'],
          'action':'replace','regex':'([^:]+)(?::[0-9]+)?;([0-9]+)','replacement':'$1:$2','target_label':'__address__'}}
      ]}}]}}}},
 'alertmanager': {{'enabled':False}}}}
path = Path('/opt/cloud-final/monitoring-values.yaml')
path.write_text(yaml.safe_dump(values)); path.chmod(0o600)
environment = {{**os.environ, 'KUBECONFIG':'/etc/rancher/k3s/k3s.yaml'}}
try:
    subprocess.run(['helm','repo','add','prometheus-community','https://prometheus-community.github.io/helm-charts'],
                   check=True, env=environment)
    subprocess.run(['helm','repo','update'],check=True,env=environment)
    subprocess.run(['helm','upgrade','--install','monitoring','prometheus-community/kube-prometheus-stack',
        '--version','96.4.0',
        '--namespace','monitoring','--create-namespace','-f',str(path),'--wait','--timeout','12m'],check=True,env=environment)
    subprocess.run(['k3s','kubectl','apply','-f','-'],input=base64.b64decode({encoded_dashboard!r}).decode(),
                   text=True,check=True)
finally:
    path.unlink(missing_ok=True)
"""
    encoded = base64.b64encode(code.encode()).decode()
    print(
        execute(
            args.server_id,
            [f"echo {encoded} | base64 -d > /opt/cloud-final/monitoring.py", "python3 /opt/cloud-final/monitoring.py"],
            prefix,
            args.region,
        )
    )


if __name__ == "__main__":
    main()
