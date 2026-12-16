"""Manage project bucket lifecycle using the subset of S3 APIs allowed by Learner Lab."""

import argparse
import re

import boto3
from botocore.exceptions import ClientError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["ensure", "delete-empty"])
    parser.add_argument("bucket")
    parser.add_argument("prefix")
    parser.add_argument("region")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}[a-z0-9]", args.prefix):
        parser.error("Invalid project prefix")
    session = boto3.Session(region_name=args.region)
    account = session.client("sts").get_caller_identity()["Account"]
    if args.bucket not in {f"{args.prefix}-{account}-files", f"{args.prefix}-{account}-backups"}:
        parser.error("Bucket is outside the named project and current AWS account")
    s3 = session.client("s3")
    if args.action == "ensure":
        try:
            s3.head_bucket(Bucket=args.bucket, ExpectedBucketOwner=account)
        except ClientError as exc:
            if exc.response["Error"]["Code"] not in {"404", "NoSuchBucket", "NotFound"}:
                raise
            options = (
                {} if args.region == "us-east-1" else {"CreateBucketConfiguration": {"LocationConstraint": args.region}}
            )
            s3.create_bucket(Bucket=args.bucket, **options)
        s3.put_bucket_tagging(
            Bucket=args.bucket,
            ExpectedBucketOwner=account,
            Tagging={
                "TagSet": [
                    {"Key": "Project", "Value": args.prefix},
                    {"Key": "Course", "Value": "CSS4005"},
                    {"Key": "ManagedBy", "Value": "Terraform"},
                ]
            },
        )
        print(f"Project bucket ready: {args.bucket}")
    else:
        tags = s3.get_bucket_tagging(Bucket=args.bucket, ExpectedBucketOwner=account)["TagSet"]
        if {t["Key"]: t["Value"] for t in tags}.get("Project") != args.prefix:
            raise ValueError("Refusing deletion: bucket project tag does not match")
        # S3 itself refuses this operation if any object version remains.
        s3.delete_bucket(Bucket=args.bucket, ExpectedBucketOwner=account)
        print(f"Deleted empty project bucket: {args.bucket}")


if __name__ == "__main__":
    main()
