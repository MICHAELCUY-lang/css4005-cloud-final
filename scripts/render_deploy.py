"""Render Kubernetes objects from the selected project configuration."""

import argparse
import json
import re
from pathlib import Path

from scripts.variant import load_variant


def render(variant: dict, *, image: str, owner: str, bucket: str, db_host: str, provider: str) -> dict:
    if not re.fullmatch(r"[a-zA-Z0-9./_:-]+:[0-9a-f]{40}", image):
        raise ValueError("Image must use an immutable 40-character git SHA tag")
    if provider not in {"aws", "gcp"}:
        raise ValueError("provider must be aws or gcp")
    if not owner.strip() or not bucket.strip() or not re.fullmatch(r"[a-zA-Z0-9.-]+", db_host):
        raise ValueError("owner, bucket and DB hostname are required")
    name = variant["resource_prefix"]
    labels = {"app.kubernetes.io/name": "campus-app", "app.kubernetes.io/instance": name}

    def obj(kind: str, object_name: str, api: str = "v1", **body) -> dict:
        return {"apiVersion": api, "kind": kind, "metadata": {"name": object_name, "namespace": name}, **body}

    engine, port = ("postgresql+psycopg", 5432) if variant["db_engine"] == "postgresql" else ("mysql+pymysql", 3306)
    env = {
        "APP_NAME": variant["theme"],
        "APP_OWNER": owner,
        "APP_VERSION": image.rsplit(":", 1)[1],
        "GIT_SHA": image.rsplit(":", 1)[1],
        "DB_URL": f"{engine}://app_rw:${{DB_PASSWORD}}@{db_host}:{port}/campus",
        "DB_PASSWORD_FILE": "/run/app-secrets/db-password",
        "SECRET_KEY_FILE": "/run/app-secrets/secret-key",
        "AUTO_CREATE_SCHEMA": "false",
        "STORAGE_BACKEND": "s3" if provider == "aws" else "gcs",
        "BUCKET": bucket,
        "PASSWORD_MIN_LENGTH": str(variant["password_min_length"]),
        "PASSWORD_REQUIRE_SYMBOL": variant["password_require_symbol"],
        "LOG_LEVEL": "INFO",
        "LOG_FORMAT": "json",
    }
    secret_items = [{"key": key, "path": key} for key in ("db-password", "secret-key")]
    if variant["clickhouse_required"] == "yes":
        env["CLICKHOUSE_URL_FILE"] = "/run/app-secrets/clickhouse-url"
        secret_items.append({"key": "clickhouse-url", "path": "clickhouse-url"})
    namespace = {
        "apiVersion": "v1",
        "kind": "Namespace",
        "metadata": {
            "name": name,
            "labels": {
                "pod-security.kubernetes.io/enforce": "restricted",
                "pod-security.kubernetes.io/enforce-version": "latest",
            },
        },
    }
    deployment = obj(
        "Deployment",
        "campus-app",
        "apps/v1",
        spec={
            "replicas": 2,
            "revisionHistoryLimit": 5,
            "strategy": {"type": "RollingUpdate", "rollingUpdate": {"maxSurge": 1, "maxUnavailable": 0}},
            "selector": {"matchLabels": labels},
            "template": {
                "metadata": {
                    "labels": labels,
                    "annotations": {
                        "prometheus.io/scrape": "true",
                        "prometheus.io/port": "8000",
                        "prometheus.io/path": "/metrics",
                    },
                },
                "spec": {
                    "automountServiceAccountToken": False,
                    "serviceAccountName": "campus-app",
                    "terminationGracePeriodSeconds": 30,
                    "tolerations": [
                        {"key": key, "operator": "Exists", "effect": "NoExecute", "tolerationSeconds": 60}
                        for key in ["node.kubernetes.io/not-ready", "node.kubernetes.io/unreachable"]
                    ],
                    "securityContext": {
                        "runAsNonRoot": True,
                        "runAsUser": 10001,
                        "runAsGroup": 10001,
                        "fsGroup": 10001,
                        "seccompProfile": {"type": "RuntimeDefault"},
                    },
                    "topologySpreadConstraints": [
                        {
                            "maxSkew": 1,
                            "topologyKey": "topology.kubernetes.io/zone",
                            "whenUnsatisfiable": "DoNotSchedule",
                            "nodeTaintsPolicy": "Honor",
                            "matchLabelKeys": ["pod-template-hash"],
                            "labelSelector": {"matchLabels": labels},
                        }
                    ],
                    "affinity": {
                        "podAntiAffinity": {
                            "preferredDuringSchedulingIgnoredDuringExecution": [
                                {
                                    "weight": 100,
                                    "podAffinityTerm": {
                                        "topologyKey": "topology.kubernetes.io/zone",
                                        "matchLabelKeys": ["pod-template-hash"],
                                        "labelSelector": {"matchLabels": labels},
                                    },
                                }
                            ]
                        }
                    },
                    "initContainers": [
                        {
                            "name": "prepare-secrets",
                            "image": image,
                            "command": [
                                "python",
                                "-c",
                                "from pathlib import Path; import os; "
                                "[(Path('/run/app-secrets', p.name).write_bytes(p.read_bytes()), "
                                "os.chmod(Path('/run/app-secrets', p.name), 0o400)) "
                                "for p in Path('/run/secret-source').iterdir() if not p.name.startswith('.')]",
                            ],
                            "securityContext": {
                                "allowPrivilegeEscalation": False,
                                "readOnlyRootFilesystem": True,
                                "capabilities": {"drop": ["ALL"]},
                            },
                            "resources": {
                                "requests": {"cpu": "10m", "memory": "32Mi"},
                                "limits": {"cpu": "100m", "memory": "64Mi"},
                            },
                            "volumeMounts": [
                                {"name": "secret-source", "mountPath": "/run/secret-source", "readOnly": True},
                                {"name": "app-secrets", "mountPath": "/run/app-secrets"},
                            ],
                        }
                    ],
                    "containers": [
                        {
                            "name": "app",
                            "image": image,
                            "imagePullPolicy": "Always",
                            "lifecycle": {
                                "preStop": {"exec": {"command": ["python", "-c", "import time; time.sleep(10)"]}}
                            },
                            "ports": [{"name": "http", "containerPort": 8000}],
                            "envFrom": [{"configMapRef": {"name": "campus-config"}}],
                            "resources": {
                                "requests": {"cpu": "100m", "memory": "128Mi"},
                                "limits": {"cpu": "500m", "memory": "512Mi"},
                            },
                            "securityContext": {
                                "allowPrivilegeEscalation": False,
                                "readOnlyRootFilesystem": True,
                                "capabilities": {"drop": ["ALL"]},
                            },
                            "startupProbe": {
                                "httpGet": {"path": "/healthz", "port": "http"},
                                "failureThreshold": 30,
                                "periodSeconds": 5,
                            },
                            "livenessProbe": {
                                "httpGet": {"path": "/healthz", "port": "http"},
                                "periodSeconds": 10,
                                "timeoutSeconds": 3,
                            },
                            "readinessProbe": {
                                "httpGet": {"path": "/readyz", "port": "http"},
                                "periodSeconds": 5,
                                "timeoutSeconds": 3,
                            },
                            "volumeMounts": [
                                {"name": "app-secrets", "mountPath": "/run/app-secrets", "readOnly": True},
                                {"name": "tmp", "mountPath": "/tmp"},  # noqa: S108 - private pod volume
                            ],
                        }
                    ],
                    "volumes": [
                        {
                            "name": "secret-source",
                            "secret": {"secretName": "campus-secrets", "defaultMode": 288, "items": secret_items},
                        },
                        {"name": "app-secrets", "emptyDir": {"medium": "Memory", "sizeLimit": "1Mi"}},
                        {"name": "tmp", "emptyDir": {"sizeLimit": "64Mi"}},
                    ],
                },
            },
        },
    )
    return {
        "apiVersion": "v1",
        "kind": "List",
        "items": [
            {
                "apiVersion": "helm.cattle.io/v1",
                "kind": "HelmChartConfig",
                "metadata": {"name": "traefik", "namespace": "kube-system"},
                "spec": {
                    "valuesContent": json.dumps(
                        {
                            "deployment": {"replicas": 2},
                            "updateStrategy": {
                                "type": "RollingUpdate",
                                "rollingUpdate": {"maxSurge": 0, "maxUnavailable": 1},
                            },
                            "affinity": {
                                "podAntiAffinity": {
                                    "requiredDuringSchedulingIgnoredDuringExecution": [
                                        {
                                            "topologyKey": "topology.kubernetes.io/zone",
                                            "labelSelector": {"matchLabels": {"app.kubernetes.io/name": "traefik"}},
                                        }
                                    ]
                                }
                            },
                            "topologySpreadConstraints": [
                                {
                                    "maxSkew": 1,
                                    "topologyKey": "topology.kubernetes.io/zone",
                                    "whenUnsatisfiable": "ScheduleAnyway",
                                    "labelSelector": {"matchLabels": {"app.kubernetes.io/name": "traefik"}},
                                }
                            ],
                        }
                    )
                },
            },
            namespace,
            obj("ServiceAccount", "campus-app", automountServiceAccountToken=False),
            obj("ConfigMap", "campus-config", data=env),
            deployment,
            obj(
                "Service",
                "campus-app",
                spec={
                    "selector": labels,
                    "ports": [{"name": "http", "port": 80, "targetPort": "http"}],
                    "type": "ClusterIP",
                },
            ),
            obj(
                "Ingress",
                "campus-app",
                "networking.k8s.io/v1",
                spec={
                    "ingressClassName": "traefik",
                    "rules": [
                        {
                            "http": {
                                "paths": [
                                    {
                                        "path": "/",
                                        "pathType": "Prefix",
                                        "backend": {"service": {"name": "campus-app", "port": {"number": 80}}},
                                    }
                                ]
                            }
                        }
                    ],
                },
            ),
            obj(
                "HorizontalPodAutoscaler",
                "campus-app",
                "autoscaling/v2",
                spec={
                    "scaleTargetRef": {"apiVersion": "apps/v1", "kind": "Deployment", "name": "campus-app"},
                    "minReplicas": 2,
                    "maxReplicas": 6,
                    "metrics": [
                        {
                            "type": "Resource",
                            "resource": {
                                "name": "cpu",
                                "target": {"type": "Utilization", "averageUtilization": variant["hpa_cpu_target"]},
                            },
                        }
                    ],
                    "behavior": {"scaleDown": {"stabilizationWindowSeconds": 180}},
                },
            ),
            obj(
                "PodDisruptionBudget",
                "campus-app",
                "policy/v1",
                spec={"minAvailable": 1, "selector": {"matchLabels": labels}},
            ),
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", default="config/project.json")
    parser.add_argument("--provider", choices=["aws", "gcp"], required=True)
    for name in ("image", "owner", "bucket", "db-host"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--output", default="build/kubernetes.json")
    args = parser.parse_args()
    try:
        variant = load_variant(args.variant)
        if variant["cluster"] == "managed-k8s-if-credits":
            raise ValueError("Managed Kubernetes requires a provider-specific ingress and identity overlay first")
        result = render(
            variant,
            image=args.image,
            owner=args.owner,
            bucket=args.bucket,
            db_host=args.db_host,
            provider=args.provider,
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Rendered {path}; cloud LB, identity, registry access and secret delivery must be configured before apply.")


if __name__ == "__main__":
    main()
