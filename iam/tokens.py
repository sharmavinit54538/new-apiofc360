from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import jwt
from iam.config import get_iam_settings


def hmac_digest(raw_value: str) -> str:
    s = get_iam_settings()
    return hmac.new(
        s.token_hmac_secret.encode("utf-8"),
        raw_value.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def generate_opaque_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def generate_otp(digits: int = 6) -> str:
    upper = 10**digits
    return str(secrets.randbelow(upper)).zfill(digits)


def create_access_token(
    *,
    subject: str,
    tenant_id: str,
    session_id: str,
    auth_version: int,
    token_type: str = "access",
    ttl_seconds: int | None = None,
    extra_claims: dict | None = None,
) -> str:
    s = get_iam_settings()
    now = datetime.now(timezone.utc)
    ttl = ttl_seconds if ttl_seconds is not None else s.access_token_ttl_seconds
    payload = {
        "sub": subject,
        "tenant_id": tenant_id,
        "sid": session_id,
        "jti": str(uuid4()),
        "iss": s.jwt_issuer,
        "aud": s.jwt_audience,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl)).timestamp()),
        "token_type": token_type,
        "auth_version": auth_version,
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(
        payload,
        s.jwt_private_key,
        algorithm=s.jwt_algorithm,
        headers={"kid": s.jwt_key_id},
    )


def decode_access_token(token: str, expected_type: str = "access") -> dict:
    s = get_iam_settings()
    claims = jwt.decode(
        token,
        s.jwt_public_key,
        algorithms=[s.jwt_algorithm],
        issuer=s.jwt_issuer,
        audience=s.jwt_audience,
        options={"require": ["exp", "iat", "nbf", "iss", "aud", "sub", "tenant_id", "sid", "jti", "token_type"]},
    )
    if claims.get("token_type") != expected_type:
        raise jwt.InvalidTokenError("invalid token_type")
    return claims
