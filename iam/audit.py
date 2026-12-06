from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession
from iam.models import AuditLog, SecurityEvent

SENSITIVE_KEYS = frozenset({
    "password",
    "password_hash",
    "otp",
    "otp_hash",
    "refresh_token",
    "access_token",
    "api_key",
    "secret",
    "mfa_secret",
    "encrypted_secret",
    "recovery_code",
})


def redact_dict(data: dict | None) -> dict:
    if not data:
        return {}
    out: dict = {}
    for k, v in data.items():
        if k.lower() in SENSITIVE_KEYS:
            out[k] = "[REDACTED]"
        elif isinstance(v, dict):
            out[k] = redact_dict(v)
        else:
            out[k] = v
    return out


async def record_audit(
    db: AsyncSession,
    *,
    tenant_id: str | None,
    actor_id: str | None,
    action: str,
    target_resource: str,
    result: str,
    correlation_id: str = "",
    ip_address: str = "",
    user_agent: str = "",
    changes: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_id=actor_id,
            action=action,
            target_resource=target_resource,
            result=result,
            correlation_id=correlation_id,
            ip_address=ip_address,
            user_agent=user_agent[:512],
            changes=redact_dict(changes),
        )
    )


async def record_security_event(
    db: AsyncSession,
    *,
    tenant_id: str | None,
    actor_id: str | None,
    event_type: str,
    severity: str = "info",
    ip_address: str = "",
    user_agent: str = "",
    details: dict | None = None,
) -> None:
    db.add(
        SecurityEvent(
            tenant_id=tenant_id,
            actor_id=actor_id,
            event_type=event_type,
            severity=severity,
            ip_address=ip_address,
            user_agent=user_agent[:512],
            details=redact_dict(details),
        )
    )
