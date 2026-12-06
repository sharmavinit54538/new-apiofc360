from __future__ import annotations

import base64
import io
import time
import pyotp
import qrcode
from cryptography.fernet import Fernet
from iam.config import get_iam_settings
from iam.tokens import generate_opaque_token, hmac_digest


def _fernet() -> Fernet:
    key = get_iam_settings().totp_encryption_key
    return Fernet(key.encode("utf-8") if isinstance(key, str) else key)


def generate_totp_secret() -> str:
    return pyotp.random_base32()


def encrypt_totp_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode("utf-8")).decode("utf-8")


def decrypt_totp_secret(encrypted_secret: str) -> str:
    return _fernet().decrypt(encrypted_secret.encode("utf-8")).decode("utf-8")


def build_provisioning_uri(secret: str, email: str, issuer: str = "OFC360 Phase 2") -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=issuer)


def build_qr_data_uri(provisioning_uri: str) -> str:
    img = qrcode.make(provisioning_uri)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def verify_totp_code(
    encrypted_secret: str,
    code: str,
    last_used_step: int | None = None,
) -> tuple[bool, int | None]:
    """Verify TOTP code with replay protection. Returns (valid, current_step)."""
    secret = decrypt_totp_secret(encrypted_secret)
    totp = pyotp.TOTP(secret)
    if not totp.verify(code, valid_window=1):
        return False, None
    current_step = int(time.time() // 30)
    if last_used_step is not None and current_step <= last_used_step:
        return False, None
    return True, current_step


def generate_recovery_codes(count: int = 8) -> tuple[list[str], list[str]]:
    """Return (plaintext_codes_to_show_once, hashed_codes_to_store)."""
    plain = [generate_opaque_token(6).upper() for _ in range(count)]
    hashed = [hmac_digest(c) for c in plain]
    return plain, hashed
