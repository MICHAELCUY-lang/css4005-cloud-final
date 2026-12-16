"""Verify the running application through its HTTPS ALB, trusting only its exported lab certificate."""

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import boto3
import requests


def app_client(platform):
    session = boto3.Session(region_name=platform["region"])
    lb = next(
        lb
        for lb in session.client("elbv2").describe_load_balancers()["LoadBalancers"]
        if lb["LoadBalancerName"] == platform["prefix"] + "-alb"
    )
    listener = next(
        listener
        for listener in session.client("elbv2").describe_listeners(LoadBalancerArn=lb["LoadBalancerArn"])["Listeners"]
        if listener["Port"] == 443
    )
    certificate = session.client("acm").get_certificate(CertificateArn=listener["Certificates"][0]["CertificateArn"])[
        "Certificate"
    ]
    ca = Path("build/lab-ca.pem")
    ca.write_text(certificate, encoding="utf-8")
    client = requests.Session()
    client.verify = str(ca.resolve())
    return client


def main():
    platform = json.loads(Path("build/platform.json").read_text(encoding="utf-8-sig"))
    client = app_client(platform)
    url = platform["url"]
    result = {
        "checked_at": datetime.now(UTC).isoformat(),
        "environment": "AWS Academy through HTTPS ALB",
        "tls_certificate_validated": True,
        "project": platform["prefix"],
    }
    for path in ("/healthz", "/readyz", "/info"):
        response = client.get(url + path, timeout=15)
        response.raise_for_status()
        result[path] = response.json()
    response = client.post(
        url + "/api/items",
        json={
            "title": "CSS4005 demo book",
            "description": "Synthetic library record for the final project demonstration",
        },
        timeout=15,
    )
    response.raise_for_status()
    item_id = response.json()["id"]
    result["created_item_id"] = item_id
    upload = client.post(
        url + f"/api/items/{item_id}/attachment",
        files={"file": ("library-proof.txt", b"CSS4005 attachment proof", "text/plain")},
        timeout=15,
    )
    upload.raise_for_status()
    redirect = client.get(url + f"/api/items/{item_id}/attachment", allow_redirects=False, timeout=15)
    if redirect.status_code != 307:
        raise RuntimeError("Attachment endpoint did not redirect to a signed object URL")
    signed = redirect.headers["location"]
    parsed = urlsplit(signed)
    if parsed.scheme != "https" or not parsed.hostname.endswith(".amazonaws.com"):
        raise RuntimeError("Unexpected storage redirect destination")
    immediate = requests.get(signed, timeout=15)
    immediate.raise_for_status()
    if immediate.content != b"CSS4005 attachment proof":
        raise RuntimeError("Attachment bytes do not match")
    query = parse_qs(parsed.query)
    expires = (
        int(query["X-Amz-Expires"][0]) if "X-Amz-Expires" in query else int(query["Expires"][0]) - int(time.time())
    )
    result["attachment"] = {
        "redirect_status": 307,
        "immediate_status": immediate.status_code,
        "expires_seconds": expires,
    }
    # Never save the signed URL: its query is a temporary access credential.
    expiry_wait = result["attachment"]["expires_seconds"] + 3
    print(f"HTTPS, readiness, CRUD and S3 download passed; checking expiry after {expiry_wait} seconds.", flush=True)
    time.sleep(expiry_wait)
    expired = requests.get(signed, timeout=15)
    result["attachment"]["expired_status"] = expired.status_code
    result["attachment"]["expiry_enforced"] = expired.status_code == 403
    if expired.status_code != 403:
        raise RuntimeError("The signed URL remained accessible after expiry")
    Path("evidence/http-checks.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
