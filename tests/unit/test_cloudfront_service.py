"""Unit tests for CloudFront signed cookie generation."""

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import Settings
from app.services.cloudfront_service import CloudFrontService


def test_real_rsa_signed_cookies_generation():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    cfg = Settings(
        aws_mock_mode=False,
        cloudfront_domain="d999999test.cloudfront.net",
        cloudfront_key_pair_id="KTESTKEYPAIR123",
        cloudfront_private_key_pem=pem,
    )
    cf = CloudFrontService(cfg)
    cookies = cf.generate_signed_cookies("vid_abc123", ttl_seconds=600)

    assert "CloudFront-Policy" in cookies
    assert "CloudFront-Signature" in cookies
    assert cookies["CloudFront-Key-Pair-Id"] == "KTESTKEYPAIR123"
    assert cookies["CloudFront-Signature"] != "mock-signature"
