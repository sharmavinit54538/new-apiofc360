from __future__ import annotations

from typing import Any
from iam.catalog import PREDEFINED_ROLES

HUMAN_INVITABLE_ROLES: dict[str, dict[str, Any]] = {
    r["code"]: r
    for r in PREDEFINED_ROLES
    if not r["is_ai_agent"] and r["code"] != "ORG_OWNER"
}

ALLOWED_EXPIRY_HOURS: tuple[int, ...] = (24, 72, 168, 720)
ALLOWED_RESOURCE_SCOPES: tuple[str, ...] = (
    "DEFAULT_ROLE_SCOPE",
    "ASSIGNED_DEPARTMENTS",
    "ASSIGNED_LOCATIONS",
    "ASSIGNED_BUSINESS_UNITS",
    "ASSIGNED_RECORDS_ONLY",
)
ALLOWED_MARITAL_STATUSES: tuple[str, ...] = ("SINGLE", "MARRIED", "OTHER", "NOT_DISCLOSED")
ALLOWED_BLOOD_GROUPS: tuple[str, ...] = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-", "UNKNOWN")
ALLOWED_SALARY_FREQUENCIES: tuple[str, ...] = ("MONTHLY", "ANNUAL", "HOURLY", "DAILY", "CONTRACT_BASED")

# Role-specific required fields (beyond common: role_code, first_name, work_email)
ROLE_REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    "AI_ADMIN": ("designation",),
    "COMPLIANCE_OFFICER": ("designation",),
    "HRBP": ("resource_scope",),
    "ETHICS_OFFICER": ("resource_scope",),
    "LEGAL_ADMIN": ("designation",),
    "COMPENSATION_ADMIN": ("resource_scope",),
    "FINANCE_CONTROLLER": ("resource_scope",),
    "TAX_AUDITOR": ("resource_scope", "access_end_at"),
    "IT_ADMIN": ("resource_scope",),
    "WORKPLACE_ADMIN": ("resource_scope",),
    "EXECUTIVE": ("designation",),
    "DEPARTMENT_HEAD": ("department_id", "designation"),
    "MANAGER": ("designation", "resource_scope"),
    "INTERVIEWER": ("resource_scope",),
    "EMPLOYEE": ("department_id", "designation", "joining_date", "employment_type"),
    "CANDIDATE": ("resource_scope",),
    "CONTRACTOR": ("contract_start_date", "contract_end_date", "internal_sponsor"),
    "VENDOR": ("vendor_organization", "resource_scope"),
    "ALUMNI": ("former_employee_ref",),
}


def get_role_invitation_schema(role_code: str) -> dict[str, Any]:
    code = role_code.strip().upper()
    role_def = HUMAN_INVITABLE_ROLES.get(code)
    if not role_def:
        raise ValueError(f"Role '{role_code}' is not eligible for human organization invitation")

    req_extra = set(ROLE_REQUIRED_FIELDS.get(code, ()))
    is_external = role_def["category"] == "external"

    fields = [
        {"name": "first_name", "type": "string", "required": True, "visible": True},
        {"name": "last_name", "type": "string", "required": False, "visible": True},
        {"name": "work_email", "type": "email", "required": True, "visible": True},
        {"name": "phone", "type": "string", "required": False, "visible": True},
        {"name": "designation", "type": "string", "required": "designation" in req_extra, "visible": not is_external},
        {
            "name": "department_id",
            "type": "uuid",
            "required": "department_id" in req_extra,
            "visible": not is_external,
            "options_source": "/api/v1/organization-owner/dashboard/workforce/department-distribution",
        },
        {"name": "joining_date", "type": "date", "required": "joining_date" in req_extra, "visible": code == "EMPLOYEE"},
        {"name": "employment_type", "type": "string", "required": "employment_type" in req_extra, "visible": code == "EMPLOYEE"},
        {"name": "salary", "type": "decimal", "required": False, "visible": code == "EMPLOYEE", "sensitive": True},
        {"name": "reporting_manager_id", "type": "uuid", "required": False, "visible": not is_external, "options_source": "/api/p2/organization/users/reporting-managers"},
        {"name": "resource_scope", "type": "enum", "required": "resource_scope" in req_extra, "visible": True},
        {"name": "access_end_at", "type": "datetime", "required": "access_end_at" in req_extra, "visible": code in {"TAX_AUDITOR", "CONTRACTOR", "INTERVIEWER"}},
        {"name": "contract_start_date", "type": "date", "required": "contract_start_date" in req_extra, "visible": code == "CONTRACTOR"},
        {"name": "contract_end_date", "type": "date", "required": "contract_end_date" in req_extra, "visible": code == "CONTRACTOR"},
        {"name": "internal_sponsor", "type": "string", "required": "internal_sponsor" in req_extra, "visible": code == "CONTRACTOR"},
        {"name": "vendor_organization", "type": "string", "required": "vendor_organization" in req_extra, "visible": code == "VENDOR"},
        {"name": "former_employee_ref", "type": "string", "required": "former_employee_ref" in req_extra, "visible": code == "ALUMNI"},
    ]
    return {
        "role_code": code,
        "role_name": role_def["name"],
        "identity_type": "HUMAN",
        "role_category": role_def["category"].upper(),
        "schema_version": 1,
        "fields": fields,
        "allowed_resource_scopes": list(ALLOWED_RESOURCE_SCOPES),
        "allowed_expiry_hours": list(ALLOWED_EXPIRY_HOURS),
    }


def validate_invitation_payload(role_code: str, payload: dict[str, Any]) -> dict[str, str]:
    code = role_code.strip().upper()
    if code not in HUMAN_INVITABLE_ROLES:
        return {"role_code": f"Role '{role_code}' cannot be invited via human invitation"}

    errors: dict[str, str] = {}
    if not str(payload.get("first_name", "")).strip():
        errors["first_name"] = "First name is required"
    if not str(payload.get("work_email", "")).strip():
        errors["work_email"] = "Work email is required"

    for req_field in ROLE_REQUIRED_FIELDS.get(code, ()):
        val = payload.get(req_field)
        if val is None or (isinstance(val, str) and not val.strip()):
            errors[req_field] = f"{req_field} is required for role {code}"

    scope = payload.get("resource_scope")
    if scope and scope not in ALLOWED_RESOURCE_SCOPES:
        errors["resource_scope"] = "Unsupported resource_scope"

    exp = payload.get("invitation_expiry_hours")
    if exp is not None and exp not in ALLOWED_EXPIRY_HOURS:
        errors["invitation_expiry_hours"] = f"Expiry must be one of {ALLOWED_EXPIRY_HOURS}"

    return errors
