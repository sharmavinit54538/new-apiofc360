from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from iam.config import get_iam_settings

COMMON_COMPROMISED_PASSWORDS = frozenset({
    "password1234567",
    "123456789012345",
    "qwertyuiop12345",
    "admin1234567890",
    "letmein12345678",
    "welcome12345678",
    "ofc360password1",
    "changeme1234567",
    "correcthorsebatterystaple",
})


def _hasher() -> PasswordHasher:
    s = get_iam_settings()
    return PasswordHasher(
        time_cost=s.argon2_time_cost,
        memory_cost=s.argon2_memory_cost,
        parallelism=s.argon2_parallelism,
        hash_len=32,
        salt_len=16,
    )


def validate_password_policy(password: str, min_length: int | None = None) -> None:
    s = get_iam_settings()
    effective_min = max(s.min_password_length, min_length or s.min_password_length)
    if len(password) < effective_min:
        raise ValueError(f"Password must be at least {effective_min} characters long")
    if len(password) > s.max_password_length:
        raise ValueError(f"Password must not exceed {s.max_password_length} characters")
    if password.strip().lower() in COMMON_COMPROMISED_PASSWORDS:
        raise ValueError("Password is too common or compromised")


def hash_password(password: str) -> str:
    return _hasher().hash(password)


def verify_password(password: str, password_hash: str) -> tuple[bool, bool]:
    """Verify password against Argon2id hash. Returns (is_valid, needs_rehash)."""
    ph = _hasher()
    try:
        ph.verify(password_hash, password)
        return True, ph.check_needs_rehash(password_hash)
    except (VerifyMismatchError, InvalidHashError):
        return False, False
