"""Validate the instructor's variant before producing deployment configuration."""

import ipaddress
import json
import re
from pathlib import Path

FIELDS = {
    "theme",
    "resource_prefix",
    "vpc_cidr",
    "traffic_pattern",
    "rpo",
    "rto",
    "monthly_budget_usd",
    "db_engine",
    "clickhouse_required",
    "cluster",
    "hpa_cpu_target",
    "password_min_length",
    "password_require_symbol",
    "alert_cpu_pct",
    "alert_5xx_per_min",
    "backup_retention_days",
}
CHOICES = {
    "traffic_pattern": {"steady", "spiky", "scheduled-peaks"},
    "rpo": {"15 min", "1 h", "4 h"},
    "rto": {"30 min", "1 h", "4 h"},
    "monthly_budget_usd": {15, 25, 40},
    "db_engine": {"postgresql", "mysql"},
    "clickhouse_required": {"yes", "no"},
    "cluster": {"k3s-on-autoscaled-vms", "k3s-fixed-3-nodes", "managed-k8s-if-credits"},
    "hpa_cpu_target": {50, 60, 70},
    "password_require_symbol": {"yes", "no"},
    "alert_cpu_pct": {60, 70, 80},
    "alert_5xx_per_min": {5, 10, 20},
    "backup_retention_days": {7, 14, 30},
}


def validate(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Variant must be a JSON object")
    missing = FIELDS - data.keys()
    extra = data.keys() - FIELDS
    if missing or extra:
        raise ValueError(f"Variant fields: missing={sorted(missing)}, unknown={sorted(extra)}")
    for field, choices in CHOICES.items():
        value = data[field]
        if not isinstance(value, str | int) or isinstance(value, bool) or value not in choices:
            raise ValueError(f"Invalid {field}: expected one of {sorted(choices)}")
    if not isinstance(data["theme"], str) or not data["theme"].strip():
        raise ValueError("theme must be supplied by the instructor")
    prefix = data["resource_prefix"]
    if not isinstance(prefix, str) or not re.fullmatch(r"[a-z][a-z0-9-]{1,30}[a-z0-9]", prefix):
        raise ValueError("resource_prefix must be 3-32 lowercase letters, digits or hyphens")
    try:
        network = ipaddress.ip_network(data["vpc_cidr"], strict=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("vpc_cidr must be a canonical private IPv4 /16") from exc
    private_ranges = [ipaddress.ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
    if network.version != 4 or network.prefixlen != 16 or not any(network.subnet_of(n) for n in private_ranges):
        raise ValueError("vpc_cidr must be a private RFC1918 IPv4 /16")
    length = data["password_min_length"]
    if type(length) is not int or not 12 <= length <= 16:
        raise ValueError("password_min_length must be an integer between 12 and 16")
    return dict(data)


def load_variant(path: str | Path) -> dict:
    return validate(json.loads(Path(path).read_text(encoding="utf-8-sig")))
