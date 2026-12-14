from __future__ import annotations

from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class StrictSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterRequest(StrictSchema):
    email: EmailStr
    password: str = Field(min_length=15, max_length=128)
    first_name: str = Field(default="", max_length=100)
    last_name: str = Field(default="", max_length=100)
    full_name: str = Field(default="", max_length=200)
    phone: str = Field(default="", max_length=32)
    organization_name: str = Field(min_length=2, max_length=200)
    industry: str = Field(default="", max_length=100)
    organization_size: str = Field(default="", max_length=50)
    primary_country: str = Field(default="US", pattern=r"^[A-Z]{2}$")
    default_currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    timezone: str = Field(default="UTC", max_length=64)
    website: str = Field(default="", max_length=255)
    accepted_terms: bool = True
    accepted_privacy: bool = True


class VerifyEmailRequest(StrictSchema):
    email: EmailStr
    otp: str = Field(min_length=6, max_length=12)


class ResendOTPRequest(StrictSchema):
    email: EmailStr


class LoginRequest(StrictSchema):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    tenant_id: str | None = None
    totp_code: str | None = None
    recovery_code: str | None = None
    remember_device: bool = False


class RefreshRequest(StrictSchema):
    refresh_token: str | None = None


class ForgotPasswordRequest(StrictSchema):
    email: EmailStr


class VerifyResetOTPRequest(StrictSchema):
    email: EmailStr
    token: str = Field(min_length=6, max_length=128)


class ResetPasswordRequest(StrictSchema):
    email: EmailStr
    token: str = Field(min_length=6, max_length=128)
    new_password: str = Field(min_length=15, max_length=128)


class ChangePasswordRequest(StrictSchema):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=15, max_length=128)


class MFAVerifyRequest(StrictSchema):
    code: str = Field(min_length=6, max_length=16)


class MFADisableRequest(StrictSchema):
    password: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=6, max_length=16)


class OrganizationUpdateRequest(StrictSchema):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    primary_country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    default_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")


class SecurityPolicyUpdateRequest(StrictSchema):
    min_password_length: int | None = Field(default=None, ge=15, le=128)
    require_mfa_for_all: bool | None = None
    max_concurrent_sessions: int | None = Field(default=None, ge=1, le=50)
    session_idle_timeout_minutes: int | None = Field(default=None, ge=5, le=43200)
    session_absolute_timeout_minutes: int | None = Field(default=None, ge=15, le=129600)
    invitation_expiry_hours: int | None = Field(default=None, ge=1, le=720)
    max_failed_login_attempts: int | None = Field(default=None, ge=3, le=20)
    lockout_duration_minutes: int | None = Field(default=None, ge=1, le=1440)
    ip_allowlist: list[str] | None = None
    audit_retention_days: int | None = Field(default=None, ge=30, le=3650)
    api_key_max_expiry_days: int | None = Field(default=None, ge=1, le=365)


class TransferOwnershipRequest(StrictSchema):
    new_owner_user_id: str
    password: str = Field(min_length=1, max_length=128)
    totp_code: str = Field(min_length=6, max_length=16)


class UserCreateRequest(StrictSchema):
    email: EmailStr
    first_name: str = Field(default="", max_length=100)
    last_name: str = Field(default="", max_length=100)
    full_name: str = Field(default="", max_length=200)
    password: str = Field(min_length=15, max_length=128)
    role_codes: list[str] = Field(min_length=1)
    department: str = Field(default="", max_length=100)
    reporting_manager_id: str | None = None


class UserUpdateRequest(StrictSchema):
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    department: str | None = Field(default=None, max_length=100)
    reporting_manager_id: str | None = None


class InvitationCreateRequest(StrictSchema):
    email: EmailStr
    first_name: str = Field(default="", max_length=100)
    last_name: str = Field(default="", max_length=100)
    role_code: str = Field(min_length=2, max_length=64)
    department: str = Field(default="", max_length=100)
    reporting_manager_id: str | None = None
    access_scopes: list[dict[str, str]] = Field(default_factory=list)
    expires_in_hours: int | None = Field(default=None, ge=1, le=720)


class InvitationAcceptRequest(StrictSchema):
    token: str = Field(min_length=10, max_length=256)
    first_name: str = Field(default="", max_length=100)
    last_name: str = Field(default="", max_length=100)
    full_name: str = Field(default="", max_length=200)
    password: str = Field(min_length=15, max_length=128)


class OnboardingUpdateRequest(StrictSchema):
    onboarding_data: dict[str, Any] = Field(default_factory=dict)
    organization_name: str | None = Field(default=None, min_length=2, max_length=200)
    industry: str | None = Field(default=None, max_length=100)
    organization_size: str | None = Field(default=None, max_length=50)
    timezone: str | None = Field(default=None, max_length=64)
    website: str | None = Field(default=None, max_length=255)


class RoleCreateRequest(StrictSchema):
    code: str = Field(min_length=2, max_length=64, pattern=r"^[A-Z0-9_]+$")
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=500)
    permission_codes: list[str] = Field(default_factory=list)


class RoleUpdateRequest(StrictSchema):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)


class RolePermissionsUpdateRequest(StrictSchema):
    permission_codes: list[str]


class AssignRoleRequest(StrictSchema):
    role_id: str
    expires_at: datetime | None = None


class AccessScopeItem(StrictSchema):
    scope_type: str
    scope_value: str


class AccessScopesUpdateRequest(StrictSchema):
    scopes: list[AccessScopeItem]


class ServiceAccountCreateRequest(StrictSchema):
    name: str = Field(min_length=2, max_length=120)
    role_code: str = Field(min_length=2, max_length=64)
    requires_human_approval: bool = True
    allowed_scopes: list[str] = Field(default_factory=list)
    expiry_days: int = Field(default=90, ge=1, le=365)


class ServiceAccountUpdateRequest(StrictSchema):
    status: str | None = Field(default=None, pattern=r"^(active|suspended|revoked)$")
    requires_human_approval: bool | None = None
    allowed_scopes: list[str] | None = None


class ServiceAccountTokenRequest(StrictSchema):
    client_id: str
    client_secret: str


class APIKeyCreateRequest(StrictSchema):
    name: str = Field(min_length=2, max_length=120)
    scopes: list[str] = Field(min_length=1)
    ip_allowlist: list[str] = Field(default_factory=list)
    expiry_days: int = Field(default=90, ge=1, le=365)
