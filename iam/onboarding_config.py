from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from zoneinfo import available_timezones
import pycountry

INDUSTRY_OPTIONS: tuple[str, ...] = (
    "Technology / SaaS",
    "Financial Services & FinTech",
    "Healthcare & Life Sciences",
    "Manufacturing & Industrial",
    "Retail & E-Commerce",
    "Professional Services & Consulting",
    "Education & EdTech",
    "Logistics & Supply Chain",
    "Media & Entertainment",
    "Energy & Utilities",
    "Real Estate & Construction",
    "Non-Profit & Government",
)

COMPANY_SIZE_OPTIONS: tuple[str, ...] = (
    "1–10 employees",
    "11–25 employees",
    "26–100 employees",
    "101–500 employees",
    "501–1,000 employees",
    "1,001–5,000 employees",
    "5,000+ employees",
)

_ALL_IANA_TIMEZONES = available_timezones()


@dataclass(frozen=True)
class StatutoryFieldDef:
    key: str
    label: str
    short_label: str
    input_type: str  # text | boolean
    required: bool
    max_length: int = 64
    min_length: int = 1
    validation_rule: str = ""
    pattern: str = ""
    help_text: str = ""
    display_order: int = 1
    required_when: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "key": self.key,
            "label": self.label,
            "short_label": self.short_label,
            "input_type": self.input_type,
            "required": self.required,
            "min_length": self.min_length,
            "max_length": self.max_length,
            "validation_rule": self.validation_rule,
            "help_text": self.help_text,
            "display_order": self.display_order,
        }
        if self.required_when:
            d["required_when"] = self.required_when
        return d


# Verified country configurations (separate from the full ISO 3166-1 alpha-2 directory)
VERIFIED_COUNTRY_CONFIGS: dict[str, dict[str, Any]] = {
    "IN": {
        "default_currency": "INR",
        "timezones": ("Asia/Kolkata",),
        "postal_label": "PIN Code",
        "postal_pattern": r"^\d{6}$",
        "state_label": "State / Union Territory",
        "state_required": True,
        "official_seal_applicable": True,
        "entity_types": (
            {"code": "private_limited", "label": "Private Limited Company"},
            {"code": "llp", "label": "Limited Liability Partnership (LLP)"},
            {"code": "sole_proprietorship", "label": "Sole Proprietorship"},
            {"code": "public_limited", "label": "Public Limited Company"},
        ),
        "schemas": {
            "private_limited": (
                StatutoryFieldDef(
                    key="cin",
                    label="Corporate Identification Number",
                    short_label="CIN",
                    input_type="text",
                    required=True,
                    min_length=21,
                    max_length=21,
                    validation_rule="IN_CIN",
                    pattern=r"^[LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}$",
                    help_text="21-character MCA Corporate Identification Number",
                    display_order=1,
                ),
                StatutoryFieldDef(
                    key="pan",
                    label="Permanent Account Number",
                    short_label="PAN",
                    input_type="text",
                    required=True,
                    min_length=10,
                    max_length=10,
                    validation_rule="IN_PAN",
                    pattern=r"^[A-Z]{5}\d{4}[A-Z]$",
                    help_text="10-character Income Tax PAN",
                    display_order=2,
                ),
                StatutoryFieldDef(
                    key="gst_registered",
                    label="GST Registered",
                    short_label="GST",
                    input_type="boolean",
                    required=True,
                    display_order=3,
                ),
                StatutoryFieldDef(
                    key="gstin",
                    label="GST Registration Number",
                    short_label="GSTIN",
                    input_type="text",
                    required=False,
                    min_length=15,
                    max_length=15,
                    validation_rule="IN_GSTIN",
                    pattern=r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$",
                    required_when={"field": "gst_registered", "equals": True},
                    help_text="15-character GSTIN",
                    display_order=4,
                ),
                StatutoryFieldDef(
                    key="tan",
                    label="Tax Deduction Account Number",
                    short_label="TAN",
                    input_type="text",
                    required=False,
                    min_length=10,
                    max_length=10,
                    validation_rule="IN_TAN",
                    pattern=r"^[A-Z]{4}\d{5}[A-Z]$",
                    help_text="10-character TAN for TDS compliance",
                    display_order=5,
                ),
            ),
            "llp": (
                StatutoryFieldDef(
                    key="llpin",
                    label="LLP Identification Number",
                    short_label="LLPIN",
                    input_type="text",
                    required=True,
                    min_length=7,
                    max_length=8,
                    validation_rule="IN_LLPIN",
                    pattern=r"^[A-Z]{3}-?\d{4}$",
                    help_text="MCA LLPIN (e.g. AAA-1234)",
                    display_order=1,
                ),
                StatutoryFieldDef(
                    key="pan",
                    label="Permanent Account Number",
                    short_label="PAN",
                    input_type="text",
                    required=True,
                    min_length=10,
                    max_length=10,
                    validation_rule="IN_PAN",
                    pattern=r"^[A-Z]{5}\d{4}[A-Z]$",
                    display_order=2,
                ),
                StatutoryFieldDef(
                    key="gst_registered",
                    label="GST Registered",
                    short_label="GST",
                    input_type="boolean",
                    required=True,
                    display_order=3,
                ),
                StatutoryFieldDef(
                    key="gstin",
                    label="GST Registration Number",
                    short_label="GSTIN",
                    input_type="text",
                    required=False,
                    min_length=15,
                    max_length=15,
                    validation_rule="IN_GSTIN",
                    pattern=r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$",
                    required_when={"field": "gst_registered", "equals": True},
                    display_order=4,
                ),
            ),
            "sole_proprietorship": (
                StatutoryFieldDef(
                    key="pan",
                    label="Proprietor PAN",
                    short_label="PAN",
                    input_type="text",
                    required=True,
                    min_length=10,
                    max_length=10,
                    validation_rule="IN_PAN",
                    pattern=r"^[A-Z]{5}\d{4}[A-Z]$",
                    display_order=1,
                ),
                StatutoryFieldDef(
                    key="gst_registered",
                    label="GST Registered",
                    short_label="GST",
                    input_type="boolean",
                    required=True,
                    display_order=2,
                ),
                StatutoryFieldDef(
                    key="gstin",
                    label="GST Registration Number",
                    short_label="GSTIN",
                    input_type="text",
                    required=False,
                    min_length=15,
                    max_length=15,
                    validation_rule="IN_GSTIN",
                    pattern=r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$",
                    required_when={"field": "gst_registered", "equals": True},
                    display_order=3,
                ),
            ),
            "public_limited": (
                StatutoryFieldDef(
                    key="cin",
                    label="Corporate Identification Number",
                    short_label="CIN",
                    input_type="text",
                    required=True,
                    min_length=21,
                    max_length=21,
                    validation_rule="IN_CIN",
                    pattern=r"^[LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}$",
                    display_order=1,
                ),
                StatutoryFieldDef(
                    key="pan",
                    label="Permanent Account Number",
                    short_label="PAN",
                    input_type="text",
                    required=True,
                    min_length=10,
                    max_length=10,
                    validation_rule="IN_PAN",
                    pattern=r"^[A-Z]{5}\d{4}[A-Z]$",
                    display_order=2,
                ),
                StatutoryFieldDef(
                    key="tan",
                    label="Tax Deduction Account Number",
                    short_label="TAN",
                    input_type="text",
                    required=True,
                    min_length=10,
                    max_length=10,
                    validation_rule="IN_TAN",
                    pattern=r"^[A-Z]{4}\d{5}[A-Z]$",
                    display_order=3,
                ),
            ),
        },
    },
    "US": {
        "default_currency": "USD",
        "timezones": (
            "America/New_York",
            "America/Chicago",
            "America/Denver",
            "America/Los_Angeles",
            "America/Anchorage",
            "Pacific/Honolulu",
        ),
        "postal_label": "ZIP Code",
        "postal_pattern": r"^\d{5}(-\d{4})?$",
        "state_label": "State",
        "state_required": True,
        "official_seal_applicable": False,
        "entity_types": (
            {"code": "corporation", "label": "Corporation (C-Corp / S-Corp)"},
            {"code": "llc", "label": "Limited Liability Company (LLC)"},
            {"code": "sole_proprietorship", "label": "Sole Proprietorship"},
        ),
        "schemas": {
            "corporation": (
                StatutoryFieldDef(
                    key="ein",
                    label="Employer Identification Number",
                    short_label="EIN",
                    input_type="text",
                    required=True,
                    min_length=9,
                    max_length=10,
                    validation_rule="US_EIN",
                    pattern=r"^\d{2}-?\d{7}$",
                    help_text="IRS 9-digit EIN (XX-XXXXXXX)",
                    display_order=1,
                ),
                StatutoryFieldDef(
                    key="state_reg_id",
                    label="State Registration ID",
                    short_label="State Reg",
                    input_type="text",
                    required=False,
                    max_length=32,
                    display_order=2,
                ),
            ),
            "llc": (
                StatutoryFieldDef(
                    key="ein",
                    label="Employer Identification Number",
                    short_label="EIN",
                    input_type="text",
                    required=True,
                    min_length=9,
                    max_length=10,
                    validation_rule="US_EIN",
                    pattern=r"^\d{2}-?\d{7}$",
                    display_order=1,
                ),
            ),
            "sole_proprietorship": (
                StatutoryFieldDef(
                    key="ein",
                    label="Employer Identification Number (if applicable)",
                    short_label="EIN",
                    input_type="text",
                    required=False,
                    min_length=9,
                    max_length=10,
                    validation_rule="US_EIN",
                    pattern=r"^\d{2}-?\d{7}$",
                    display_order=1,
                ),
            ),
        },
    },
    "GB": {
        "default_currency": "GBP",
        "timezones": ("Europe/London",),
        "postal_label": "Postcode",
        "postal_pattern": r"^[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}$",
        "state_label": "County / Region",
        "state_required": False,
        "official_seal_applicable": False,
        "entity_types": (
            {"code": "private_limited", "label": "Private Limited Company (Ltd)"},
            {"code": "llp", "label": "Limited Liability Partnership (LLP)"},
        ),
        "schemas": {
            "private_limited": (
                StatutoryFieldDef(
                    key="crn",
                    label="Companies House Registration Number",
                    short_label="CRN",
                    input_type="text",
                    required=True,
                    min_length=8,
                    max_length=8,
                    validation_rule="GB_CRN",
                    pattern=r"^([A-Z]{2}\d{6}|\d{8})$",
                    display_order=1,
                ),
                StatutoryFieldDef(
                    key="utr",
                    label="Unique Taxpayer Reference",
                    short_label="UTR",
                    input_type="text",
                    required=False,
                    min_length=10,
                    max_length=10,
                    validation_rule="GB_UTR",
                    pattern=r"^\d{10}$",
                    display_order=2,
                ),
                StatutoryFieldDef(
                    key="vat_registered",
                    label="VAT Registered",
                    short_label="VAT",
                    input_type="boolean",
                    required=True,
                    display_order=3,
                ),
                StatutoryFieldDef(
                    key="vat_number",
                    label="VAT Registration Number",
                    short_label="VAT No.",
                    input_type="text",
                    required=False,
                    min_length=9,
                    max_length=12,
                    validation_rule="GB_VAT",
                    pattern=r"^(GB)?\d{9}(\d{3})?$",
                    required_when={"field": "vat_registered", "equals": True},
                    display_order=4,
                ),
            ),
            "llp": (
                StatutoryFieldDef(
                    key="crn",
                    label="Companies House LLP Number",
                    short_label="CRN",
                    input_type="text",
                    required=True,
                    min_length=8,
                    max_length=8,
                    validation_rule="GB_CRN",
                    pattern=r"^OC\d{6}$",
                    display_order=1,
                ),
            ),
        },
    },
    "AE": {
        "default_currency": "AED",
        "timezones": ("Asia/Dubai",),
        "postal_label": "P.O. Box",
        "postal_pattern": r"^.{2,16}$",
        "state_label": "Emirate",
        "state_required": True,
        "official_seal_applicable": True,
        "entity_types": (
            {"code": "llc", "label": "Limited Liability Company (LLC)"},
            {"code": "free_zone", "label": "Free Zone Establishment / Company"},
        ),
        "schemas": {
            "llc": (
                StatutoryFieldDef(
                    key="trade_license",
                    label="Trade License Number",
                    short_label="License",
                    input_type="text",
                    required=True,
                    max_length=32,
                    display_order=1,
                ),
                StatutoryFieldDef(
                    key="trn",
                    label="Tax Registration Number",
                    short_label="TRN",
                    input_type="text",
                    required=False,
                    min_length=15,
                    max_length=15,
                    pattern=r"^\d{15}$",
                    display_order=2,
                ),
            ),
            "free_zone": (
                StatutoryFieldDef(
                    key="trade_license",
                    label="Free Zone License Number",
                    short_label="License",
                    input_type="text",
                    required=True,
                    max_length=32,
                    display_order=1,
                ),
            ),
        },
    },
    "SG": {
        "default_currency": "SGD",
        "timezones": ("Asia/Singapore",),
        "postal_label": "Postal Code",
        "postal_pattern": r"^\d{6}$",
        "state_label": "Region",
        "state_required": False,
        "official_seal_applicable": False,
        "entity_types": (
            {"code": "private_limited", "label": "Private Limited Company (Pte. Ltd.)"},
            {"code": "llp", "label": "Limited Liability Partnership (LLP)"},
        ),
        "schemas": {
            "private_limited": (
                StatutoryFieldDef(
                    key="uen",
                    label="Unique Entity Number",
                    short_label="UEN",
                    input_type="text",
                    required=True,
                    min_length=9,
                    max_length=10,
                    validation_rule="SG_UEN",
                    pattern=r"^[0-9]{8,9}[A-Z]$",
                    display_order=1,
                ),
            ),
            "llp": (
                StatutoryFieldDef(
                    key="uen",
                    label="Unique Entity Number",
                    short_label="UEN",
                    input_type="text",
                    required=True,
                    min_length=9,
                    max_length=10,
                    validation_rule="SG_UEN",
                    pattern=r"^T\d{2}LL\d{4}[A-Z]$",
                    display_order=1,
                ),
            ),
        },
    },
}


def list_iso_countries() -> list[dict[str, Any]]:
    items = []
    for c in pycountry.countries:
        code = c.alpha_2
        cfg = VERIFIED_COUNTRY_CONFIGS.get(code)
        items.append(
            {
                "country_code": code,
                "country_name": c.name,
                "configuration_status": "verified" if cfg else "unsupported",
                "default_currency": cfg["default_currency"] if cfg else "USD",
            }
        )
    return sorted(items, key=lambda x: x["country_name"])


def get_country_config(country_code: str) -> dict[str, Any] | None:
    code = country_code.strip().upper()
    c = pycountry.countries.get(alpha_2=code)
    if not c:
        return None
    cfg = VERIFIED_COUNTRY_CONFIGS.get(code)
    if not cfg:
        return {
            "country_code": code,
            "country_name": c.name,
            "configuration_status": "unsupported",
            "default_currency": "USD",
            "timezones": ["UTC"],
            "entity_types": [
                {"code": "private_limited", "label": "Private Limited / Corporation"},
                {"code": "llp", "label": "Partnership / LLP"},
                {"code": "sole_proprietorship", "label": "Sole Proprietorship"},
            ],
            "address_config": {
                "postal_label": "Postal Code",
                "postal_pattern": "",
                "state_label": "State / Province / Region",
                "state_required": False,
            },
            "official_seal_applicable": False,
        }
    return {
        "country_code": code,
        "country_name": c.name,
        "configuration_status": "verified",
        "default_currency": cfg["default_currency"],
        "timezones": list(cfg["timezones"]),
        "entity_types": list(cfg["entity_types"]),
        "address_config": {
            "postal_label": cfg["postal_label"],
            "postal_pattern": cfg["postal_pattern"],
            "state_label": cfg["state_label"],
            "state_required": cfg["state_required"],
        },
        "official_seal_applicable": cfg["official_seal_applicable"],
    }


def get_statutory_schema(
    country_code: str,
    entity_type: str,
    jurisdiction_code: str = "",
) -> dict[str, Any]:
    code = country_code.strip().upper()
    c = pycountry.countries.get(alpha_2=code)
    if not c:
        raise ValueError(f"Unsupported ISO country code: {country_code}")
    cfg = VERIFIED_COUNTRY_CONFIGS.get(code)
    if not cfg:
        return {
            "country_code": code,
            "country_name": c.name,
            "entity_type": entity_type,
            "jurisdiction_code": jurisdiction_code,
            "schema_version": "1.0",
            "configuration_status": "unsupported",
            "fields": [],
        }
    schemas = cfg["schemas"]
    if entity_type not in schemas:
        raise ValueError(f"Unsupported entity_type '{entity_type}' for country '{code}'")
    fields = [f.to_dict() for f in schemas[entity_type]]
    return {
        "country_code": code,
        "country_name": c.name,
        "entity_type": entity_type,
        "jurisdiction_code": jurisdiction_code,
        "schema_version": "1.0",
        "configuration_status": "verified",
        "fields": fields,
    }


def is_valid_iana_timezone(tz: str) -> bool:
    return tz.strip() in _ALL_IANA_TIMEZONES


def validate_statutory_identifiers(
    *,
    country_code: str,
    entity_type: str,
    values: dict[str, Any],
) -> tuple[dict[str, str], dict[str, str]]:
    """
    Validate statutory identifiers against country + entity_type schema.
    Returns (normalized_values, field_errors).
    """
    schema = get_statutory_schema(country_code, entity_type)
    if schema["configuration_status"] != "verified":
        return {}, {}

    cfg = VERIFIED_COUNTRY_CONFIGS[country_code.strip().upper()]
    field_defs: tuple[StatutoryFieldDef, ...] = cfg["schemas"][entity_type]
    by_key = {f.key: f for f in field_defs}
    errors: dict[str, str] = {}
    normalized: dict[str, str] = {}

    for k in values:
        if k not in by_key:
            errors[k] = f"Field '{k}' is not applicable for {country_code}/{entity_type}"

    for f in field_defs:
        raw = values.get(f.key)
        is_cond_required = False
        if f.required_when:
            dep_field = f.required_when["field"]
            dep_expected = f.required_when["equals"]
            if values.get(dep_field) == dep_expected:
                is_cond_required = True

        must_provide = f.required or is_cond_required
        if f.input_type == "boolean":
            if raw is None and must_provide:
                errors[f.key] = f"{f.label} is required"
            elif raw is not None:
                normalized[f.key] = "true" if bool(raw) else "false"
            continue

        val = str(raw).strip().upper() if raw is not None else ""
        if not val:
            if must_provide:
                errors[f.key] = f"{f.label} is required"
            continue

        if len(val) < f.min_length or len(val) > f.max_length:
            errors[f.key] = f"{f.label} must be between {f.min_length} and {f.max_length} characters"
            continue
        if f.pattern and not re.match(f.pattern, val):
            errors[f.key] = f"Invalid {f.short_label} format"
            continue
        normalized[f.key] = val

    return normalized, errors


def validate_address(country_code: str, address: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    line1 = str(address.get("line1", "")).strip()
    city = str(address.get("city", "")).strip()
    postal = str(address.get("postal_code", "")).strip().upper()
    state = str(address.get("state", "")).strip()

    if not line1:
        errors["line1"] = "Address line 1 is required"
    if not city:
        errors["city"] = "City is required"

    cfg = VERIFIED_COUNTRY_CONFIGS.get(country_code.strip().upper())
    if cfg:
        if cfg["state_required"] and not state:
            errors["state"] = f"{cfg['state_label']} is required"
        if cfg["postal_pattern"] and postal and not re.match(cfg["postal_pattern"], postal):
            errors["postal_code"] = f"Invalid {cfg['postal_label']} format"
    return errors
