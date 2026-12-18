from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
from cryptography.fernet import Fernet


def _env_bool(name: str, default: bool) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    val = os.environ.get(name)
    if val is None or not val.strip():
        return default
    return int(val.strip())


@dataclass(frozen=True)
class IAMSettings:
    environment: str
    jwt_issuer: str
    jwt_audience: str
    jwt_algorithm: str
    jwt_private_key: str
    jwt_public_key: str
    jwt_key_id: str
    access_token_ttl_seconds: int
    refresh_token_ttl_seconds: int
    absolute_session_ttl_seconds: int
    idle_session_ttl_seconds: int
    min_password_length: int
    max_password_length: int
    argon2_time_cost: int
    argon2_memory_cost: int
    argon2_parallelism: int
    totp_encryption_key: str
    token_hmac_secret: str
    redis_url: str
    cookie_secure: bool
    cookie_samesite: str
    cookie_domain: str | None
    cors_allowed_origins: tuple[str, ...]
    trusted_hosts: tuple[str, ...]
    email_provider: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    email_from: str
    captcha_provider: str
    captcha_secret: str
    otp_ttl_seconds: int
    reset_ttl_seconds: int
    invitation_ttl_seconds: int
    max_login_attempts: int
    lockout_duration_seconds: int
    enforce_https: bool


@lru_cache(maxsize=1)
def _dev_ephemeral_keys() -> tuple[str, str, str, str]:
    """Generate ephemeral RS256 + Fernet + HMAC keys for local dev/test only."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    pub_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    fernet_key = Fernet.generate_key().decode("utf-8")
    hmac_secret = os.urandom(32).hex()
    return priv_pem, pub_pem, fernet_key, hmac_secret


def _load_local_dotenv() -> None:
    if (
        "pytest" in sys.modules
        or os.environ.get("PYTEST_CURRENT_TEST")
        or os.environ.get("P2_ENV", "").strip().lower() == "production"
    ):
        return
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def get_iam_settings() -> IAMSettings:
    _load_local_dotenv()
    env = os.environ.get("P2_ENV", "development").strip().lower()
    is_prod = env == "production"

    priv_key = os.environ.get("P2_JWT_PRIVATE_KEY", "").replace("\\n", "\n").strip()
    pub_key = os.environ.get("P2_JWT_PUBLIC_KEY", "").replace("\\n", "\n").strip()
    totp_key = os.environ.get("P2_TOTP_ENCRYPTION_KEY", "").strip()
    hmac_secret = os.environ.get("P2_TOKEN_HMAC_SECRET", "").strip()

    if is_prod:
        missing = []
        if not priv_key:
            missing.append("P2_JWT_PRIVATE_KEY")
        if not pub_key:
            missing.append("P2_JWT_PUBLIC_KEY")
        if not totp_key:
            missing.append("P2_TOTP_ENCRYPTION_KEY")
        if not hmac_secret:
            missing.append("P2_TOKEN_HMAC_SECRET")
        if missing:
            raise RuntimeError(
                f"Mandatory production security secrets missing: {', '.join(missing)}"
            )
    else:
        dev_priv, dev_pub, dev_fernet, dev_hmac = _dev_ephemeral_keys()
        if not priv_key:
            priv_key = dev_priv
        if not pub_key:
            pub_key = dev_pub
        if not totp_key:
            totp_key = dev_fernet
        if not hmac_secret:
            hmac_secret = dev_hmac

    local_origins = "http://localhost:8080,http://127.0.0.1:8080,http://localhost:3000,http://127.0.0.1:3000"
    cors_raw = os.environ.get("P2_CORS_ORIGINS", "" if is_prod else local_origins)
    cors_origins = tuple(o.strip().rstrip("/") for o in cors_raw.split(",") if o.strip())
    if not cors_origins:
        raise RuntimeError("P2_CORS_ORIGINS must contain explicit origins")
    for origin in cors_origins:
        url = urlsplit(origin)
        if (url.scheme not in ("http", "https") or not url.hostname or "*" in origin
                or url.username is not None or origin != f"{url.scheme}://{url.netloc}"
                or (is_prod and url.scheme != "https")):
            raise RuntimeError("Invalid P2_CORS_ORIGINS entry")

    secure = _env_bool("P2_COOKIE_SECURE", is_prod)
    samesite = os.environ.get("P2_COOKIE_SAMESITE", "lax").strip().lower()
    if samesite not in {"strict", "lax", "none"}:
        raise RuntimeError("Invalid P2_COOKIE_SAMESITE")
    if not secure and (is_prod or samesite == "none"):
        raise RuntimeError("Production and SameSite=None require secure cookies")

    hosts_raw = os.environ.get("P2_TRUSTED_HOSTS", "localhost,127.0.0.1,testserver")
    trusted_hosts = tuple(h.strip() for h in hosts_raw.split(",") if h.strip())

    return IAMSettings(
        environment=env,
        jwt_issuer=os.environ.get("P2_JWT_ISSUER", "https://ofc360-phase2.local"),
        jwt_audience=os.environ.get("P2_JWT_AUDIENCE", "ofc360-phase2-api"),
        jwt_algorithm=os.environ.get("P2_JWT_ALGORITHM", "RS256"),
        jwt_private_key=priv_key,
        jwt_public_key=pub_key,
        jwt_key_id=os.environ.get("P2_JWT_KEY_ID", "p2-key-1"),
        access_token_ttl_seconds=_env_int("P2_ACCESS_TOKEN_TTL", 900),
        refresh_token_ttl_seconds=_env_int("P2_REFRESH_TOKEN_TTL", 30 * 86400),
        absolute_session_ttl_seconds=_env_int("P2_ABSOLUTE_SESSION_TTL", 30 * 86400),
        idle_session_ttl_seconds=_env_int("P2_IDLE_SESSION_TTL", 7 * 86400),
        min_password_length=max(15, _env_int("P2_MIN_PASSWORD_LENGTH", 15)),
        max_password_length=max(64, _env_int("P2_MAX_PASSWORD_LENGTH", 128)),
        argon2_time_cost=_env_int("P2_ARGON2_TIME_COST", 3),
        argon2_memory_cost=_env_int("P2_ARGON2_MEMORY_COST", 65536),
        argon2_parallelism=_env_int("P2_ARGON2_PARALLELISM", 4),
        totp_encryption_key=totp_key,
        token_hmac_secret=hmac_secret,
        redis_url=os.environ.get("P2_REDIS_URL", "redis://localhost:6379/1"),
        cookie_secure=secure,
        cookie_samesite=samesite,
        cookie_domain=os.environ.get("P2_COOKIE_DOMAIN", "").strip() or None,
        cors_allowed_origins=cors_origins,
        trusted_hosts=trusted_hosts,
        email_provider=os.environ.get("P2_EMAIL_PROVIDER", "memory" if not is_prod else "smtp"),
        smtp_host=os.environ.get("P2_SMTP_HOST", ""),
        smtp_port=_env_int("P2_SMTP_PORT", 587),
        smtp_user=os.environ.get("P2_SMTP_USER", ""),
        smtp_password=os.environ.get("P2_SMTP_PASSWORD", ""),
        email_from=os.environ.get("P2_EMAIL_FROM", "no-reply@ofc360.local"),
        captcha_provider=os.environ.get("P2_CAPTCHA_PROVIDER", "none"),
        captcha_secret=os.environ.get("P2_CAPTCHA_SECRET", ""),
        otp_ttl_seconds=_env_int("P2_OTP_TTL", 600),
        reset_ttl_seconds=min(1800, _env_int("P2_RESET_TTL", 1800)),
        invitation_ttl_seconds=_env_int("P2_INVITATION_TTL", 7 * 86400),
        max_login_attempts=_env_int("P2_MAX_LOGIN_ATTEMPTS", 5),
        lockout_duration_seconds=_env_int("P2_LOCKOUT_SECONDS", 900),
        enforce_https=_env_bool("P2_ENFORCE_HTTPS", is_prod),
    )
