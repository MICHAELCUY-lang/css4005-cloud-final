import json

import pytest

from scripts.render_deploy import render
from scripts.variant import load_variant, validate


@pytest.fixture
def variant():
    return load_variant("config/project.json")


@pytest.mark.parametrize(
    "field,value",
    [
        ("vpc_cidr", "8.8.0.0/16"),
        ("vpc_cidr", "10.42.1.0/16"),
        ("vpc_cidr", "::/16"),
        ("db_engine", "sqlite"),
        ("hpa_cpu_target", 90),
        ("password_min_length", True),
        ("monthly_budget_usd", True),
        ("theme", None),
        ("resource_prefix", "Bad_Name"),
    ],
)
def test_reject_invalid_variant(variant, field, value):
    variant[field] = value
    with pytest.raises(ValueError):
        validate(variant)


def test_incomplete_variant_is_not_a_deployment_default():
    with pytest.raises(ValueError):
        load_variant("config/variant.example.json")


def test_manifest_applies_configuration_and_keeps_database_outside_cluster(variant):
    manifests = render(
        variant,
        image="registry.example/campus:" + "a" * 40,
        owner="Test Student",
        bucket="test-files",
        db_host="db.internal",
        provider="aws",
    )
    by_kind = {item["kind"]: item for item in manifests["items"]}
    config = by_kind["ConfigMap"]["data"]
    assert config["DB_URL"] == "postgresql+psycopg://app_rw:${DB_PASSWORD}@db.internal:5432/campus"
    assert config["AUTO_CREATE_SCHEMA"] == "false"
    assert config["PASSWORD_MIN_LENGTH"] == "14"
    assert "Secret" not in by_kind
    assert "StatefulSet" not in by_kind
    pod = by_kind["Deployment"]["spec"]["template"]["spec"]
    assert pod["securityContext"]["runAsNonRoot"] is True
    assert "0o400" in pod["initContainers"][0]["command"][2]
    hpa = by_kind["HorizontalPodAutoscaler"]["spec"]
    assert hpa["metrics"][0]["resource"]["target"]["averageUtilization"] == variant["hpa_cpu_target"]
    assert json.loads(json.dumps(manifests))["kind"] == "List"


def test_mutable_image_tag_rejected(variant):
    with pytest.raises(ValueError, match="immutable"):
        render(
            variant,
            image="registry.example/campus:latest",
            owner="Test Student",
            bucket="test-files",
            db_host="db.internal",
            provider="aws",
        )
