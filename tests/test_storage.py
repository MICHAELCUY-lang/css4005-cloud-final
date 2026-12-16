from unittest.mock import Mock

from app.storage import S3Storage


def test_s3_download_link_expires_after_sixty_seconds():
    storage = object.__new__(S3Storage)
    storage.bucket = "test-private-bucket"
    storage.client = Mock()
    storage.client.generate_presigned_url.return_value = "https://example.test/signed"
    result = storage.signed_url("items/1/attachment", "attachment")
    assert result == "https://example.test/signed"
    storage.client.generate_presigned_url.assert_called_once_with(
        "get_object",
        Params={
            "Bucket": "test-private-bucket",
            "Key": "items/1/attachment",
            "ResponseContentDisposition": "attachment",
        },
        ExpiresIn=60,
    )
