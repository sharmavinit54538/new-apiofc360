from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from iam.audit import record_audit
from iam.dependencies import AuthenticatedPrincipal, require_owner
from iam.models import Organization, OrganizationFile, OrganizationStatutoryIdentifier
from iam.onboarding_config import (
    COMPANY_SIZE_OPTIONS,
    INDUSTRY_OPTIONS,
    get_country_config,
    get_statutory_schema,
    is_valid_iana_timezone,
    list_iso_countries,
    validate_address,
    validate_statutory_identifiers,
)
from payroll.db import session as db_session

router = APIRouter(prefix="/api/p2/onboarding", tags=["Organization Onboarding"])
DB = Annotated[AsyncSession, Depends(db_session, scope="function")]
Owner = Annotated[AuthenticatedPrincipal, Depends(require_owner())]

MAX_FILE_BYTES = 2 * 1024 * 1024  # 2 MB
LOGO_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}
SEAL_MIME_TYPES = {"image/png", "image/jpeg"}


def _storage_root() -> Path:
    base = Path(os.environ.get("P2_UPLOAD_DIR", "./uploads")).resolve()
    base.mkdir(parents=True, exist_ok=True)
    return base


def _detect_image_mime(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StatutoryPayload(Strict):
    country_code: str = Field(pattern=r"^[A-Z]{2}$")
    entity_type: str = Field(min_length=2, max_length=64)
    jurisdiction_code: str = Field(default="", max_length=32)
    values: dict[str, Any] = Field(default_factory=dict)


class CountryChangePayload(Strict):
    country_code: str = Field(pattern=r"^[A-Z]{2}$")
    timezone: str = Field(default="UTC", max_length=64)
    entity_type: str = Field(default="", max_length=64)


class AddressPayload(Strict):
    line1: str = Field(min_length=1, max_length=200)
    line2: str = Field(default="", max_length=200)
    city: str = Field(min_length=1, max_length=100)
    district: str = Field(default="", max_length=100)
    state: str = Field(default="", max_length=100)
    postal_code: str = Field(default="", max_length=32)
    country_code: str = Field(pattern=r"^[A-Z]{2}$")


@router.get("/countries")
async def onboarding_countries():
    return {"countries": list_iso_countries()}


@router.get("/countries/{country_code}")
async def onboarding_country_detail(country_code: str):
    cfg = get_country_config(country_code)
    if not cfg:
        raise HTTPException(status_code=404, detail="Unknown ISO country code")
    return cfg


@router.get("/options")
async def onboarding_options():
    return {
        "industries": list(INDUSTRY_OPTIONS),
        "company_sizes": list(COMPANY_SIZE_OPTIONS),
    }


@router.get("/statutory-schema")
async def onboarding_statutory_schema(
    country_code: str = Query(..., min_length=2, max_length=2),
    entity_type: str = Query(..., min_length=2, max_length=64),
    jurisdiction_code: str = Query(default="", max_length=32),
):
    try:
        return get_statutory_schema(country_code, entity_type, jurisdiction_code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.post("/statutory/validate")
async def onboarding_statutory_validate(data: StatutoryPayload, p: Owner):
    try:
        normalized, errors = validate_statutory_identifiers(
            country_code=data.country_code,
            entity_type=data.entity_type,
            values=data.values,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    if errors:
        raise HTTPException(status_code=422, detail={"field_errors": errors})
    return {
        "valid": True,
        "verification_status": "FORMAT_VALIDATED",
        "normalized_keys": sorted(normalized.keys()),
    }


@router.put("/statutory")
async def onboarding_statutory_save(data: StatutoryPayload, p: Owner, db: DB):
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    if data.country_code != org.primary_country:
        raise HTTPException(
            status_code=400,
            detail="Statutory country_code must match organization primary_country",
        )
    try:
        normalized, errors = validate_statutory_identifiers(
            country_code=data.country_code,
            entity_type=data.entity_type,
            values=data.values,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    if errors:
        raise HTTPException(status_code=422, detail={"field_errors": errors})

    org.entity_type = data.entity_type
    if org.onboarding_status == "NOT_STARTED":
        org.onboarding_status = "IN_PROGRESS"

    await db.execute(
        delete(OrganizationStatutoryIdentifier).where(
            OrganizationStatutoryIdentifier.tenant_id == p.tenant_id
        )
    )
    for k, v in normalized.items():
        db.add(
            OrganizationStatutoryIdentifier(
                organization_id=org.id,
                tenant_id=p.tenant_id,
                country_code=data.country_code,
                entity_type=data.entity_type,
                jurisdiction_code=data.jurisdiction_code,
                identifier_type=k,
                identifier_value=v,
                verification_status="FORMAT_VALIDATED",
                schema_version="1.0",
                created_by=p.user_id,
                updated_by=p.user_id,
            )
        )
    await record_audit(
        db,
        tenant_id=p.tenant_id,
        actor_id=p.user_id,
        action="organization.statutory.updated",
        target_resource=f"organization:{org.id}",
        result="success",
        changes={"country_code": data.country_code, "entity_type": data.entity_type, "keys": sorted(normalized.keys())},
    )
    return {
        "saved": True,
        "verification_status": "FORMAT_VALIDATED",
        "identifier_count": len(normalized),
    }


@router.post("/country-change")
async def onboarding_country_change(data: CountryChangePayload, p: Owner, db: DB):
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    if org.onboarding_completed:
        raise HTTPException(
            status_code=409,
            detail="Country cannot be changed via onboarding after completion; use organization migration",
        )
    cfg = get_country_config(data.country_code)
    if not cfg:
        raise HTTPException(status_code=400, detail="Unsupported ISO country code")
    if not is_valid_iana_timezone(data.timezone):
        raise HTTPException(status_code=422, detail="Invalid IANA timezone identifier")

    old_country = org.primary_country
    org.primary_country = data.country_code
    org.default_currency = cfg["default_currency"]
    org.timezone = data.timezone

    valid_entity_codes = {et["code"] for et in cfg["entity_types"]}
    if data.entity_type and data.entity_type in valid_entity_codes:
        org.entity_type = data.entity_type
    elif org.entity_type not in valid_entity_codes:
        org.entity_type = ""

    # Invalidate incompatible statutory identifiers atomically
    await db.execute(
        delete(OrganizationStatutoryIdentifier).where(
            OrganizationStatutoryIdentifier.tenant_id == p.tenant_id,
            OrganizationStatutoryIdentifier.country_code != data.country_code,
        )
    )
    if org.onboarding_status == "NOT_STARTED":
        org.onboarding_status = "IN_PROGRESS"

    await record_audit(
        db,
        tenant_id=p.tenant_id,
        actor_id=p.user_id,
        action="organization.country_changed",
        target_resource=f"organization:{org.id}",
        result="success",
        changes={"from_country": old_country, "to_country": data.country_code},
    )
    return {
        "country_code": org.primary_country,
        "default_currency": org.default_currency,
        "entity_type": org.entity_type,
        "country_config": cfg,
    }


@router.put("/address")
async def onboarding_save_address(data: AddressPayload, p: Owner, db: DB):
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    if data.country_code != org.primary_country:
        raise HTTPException(status_code=400, detail="Address country_code must match organization primary_country")
    errors = validate_address(data.country_code, data.model_dump())
    if errors:
        raise HTTPException(status_code=422, detail={"field_errors": errors})

    merged = dict(org.onboarding_data or {})
    merged["registered_address"] = data.model_dump()
    org.onboarding_data = merged
    if org.onboarding_status == "NOT_STARTED":
        org.onboarding_status = "IN_PROGRESS"
    await record_audit(
        db,
        tenant_id=p.tenant_id,
        actor_id=p.user_id,
        action="organization.address.updated",
        target_resource=f"organization:{org.id}",
        result="success",
    )
    return {"saved": True, "registered_address": merged["registered_address"]}


async def _handle_file_upload(
    *,
    file: UploadFile,
    file_kind: str,
    allowed_mimes: set[str],
    is_private: bool,
    p: AuthenticatedPrincipal,
    db: AsyncSession,
) -> dict[str, Any]:
    raw = await file.read()
    if len(raw) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds 2 MB size limit")
    detected_mime = _detect_image_mime(raw)
    if not detected_mime or detected_mime not in allowed_mimes:
        raise HTTPException(status_code=415, detail="Unsupported or spoofed image format")

    ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}[detected_mime]
    storage_key = f"{p.tenant_id}/{file_kind}_{uuid4().hex}{ext}"
    dest = _storage_root() / storage_key
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(raw)

    digest = hashlib.sha256(raw).hexdigest()
    existing = (
        await db.execute(
            select(OrganizationFile).where(
                OrganizationFile.tenant_id == p.tenant_id,
                OrganizationFile.file_kind == file_kind,
            )
        )
    ).scalar_one_or_none()
    if existing:
        old_path = _storage_root() / existing.storage_key
        if old_path.exists():
            old_path.unlink(missing_ok=True)
        existing.original_filename = Path(file.filename or f"{file_kind}{ext}").name[:255]
        existing.content_type = detected_mime
        existing.size_bytes = len(raw)
        existing.storage_key = storage_key
        existing.sha256_digest = digest
        existing.is_private = is_private
        existing.uploaded_by = p.user_id
        rec = existing
    else:
        rec = OrganizationFile(
            organization_id=p.tenant_id,
            tenant_id=p.tenant_id,
            file_kind=file_kind,
            original_filename=Path(file.filename or f"{file_kind}{ext}").name[:255],
            content_type=detected_mime,
            size_bytes=len(raw),
            storage_key=storage_key,
            sha256_digest=digest,
            is_private=is_private,
            uploaded_by=p.user_id,
        )
        db.add(rec)
    await db.flush()
    await record_audit(
        db,
        tenant_id=p.tenant_id,
        actor_id=p.user_id,
        action=f"organization.file.{file_kind}.uploaded",
        target_resource=f"file:{rec.id}",
        result="success",
    )
    return {
        "id": rec.id,
        "file_kind": rec.file_kind,
        "content_type": rec.content_type,
        "size_bytes": rec.size_bytes,
    }


@router.post("/files/logo")
async def upload_logo(p: Owner, db: DB, file: UploadFile = File(...)):
    return await _handle_file_upload(
        file=file, file_kind="company_logo", allowed_mimes=LOGO_MIME_TYPES, is_private=False, p=p, db=db
    )


@router.post("/files/seal")
async def upload_seal(p: Owner, db: DB, file: UploadFile = File(...)):
    return await _handle_file_upload(
        file=file, file_kind="official_seal", allowed_mimes=SEAL_MIME_TYPES, is_private=True, p=p, db=db
    )


@router.delete("/files/{file_kind}")
async def delete_org_file(file_kind: str, p: Owner, db: DB):
    if file_kind not in {"company_logo", "official_seal", "logo", "seal"}:
        raise HTTPException(status_code=400, detail="Invalid file_kind")
    normalized_kind = "company_logo" if file_kind in {"company_logo", "logo"} else "official_seal"
    rec = (
        await db.execute(
            select(OrganizationFile).where(
                OrganizationFile.tenant_id == p.tenant_id,
                OrganizationFile.file_kind == normalized_kind,
            )
        )
    ).scalar_one_or_none()
    if not rec:
        raise HTTPException(status_code=404, detail="File not found")
    path = _storage_root() / rec.storage_key
    if path.exists():
        path.unlink(missing_ok=True)
    await db.delete(rec)
    return {"deleted": True, "file_kind": normalized_kind}


@router.get("/files/{file_id}")
async def download_org_file(file_id: str, p: Owner, db: DB):
    rec = (
        await db.execute(
            select(OrganizationFile).where(
                OrganizationFile.id == file_id,
                OrganizationFile.tenant_id == p.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if not rec:
        raise HTTPException(status_code=404, detail="File not found")
    path = (_storage_root() / rec.storage_key).resolve()
    if not str(path).startswith(str(_storage_root())) or not path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path, media_type=rec.content_type, filename=rec.original_filename)


@router.get("/status")
async def onboarding_status(p: Owner, db: DB):
    org = (await db.execute(select(Organization).where(Organization.id == p.tenant_id))).scalar_one()
    stat_count = len(
        (
            await db.execute(
                select(OrganizationStatutoryIdentifier.id).where(
                    OrganizationStatutoryIdentifier.tenant_id == p.tenant_id
                )
            )
        )
        .scalars()
        .all()
    )
    files = (
        await db.execute(
            select(OrganizationFile.file_kind).where(OrganizationFile.tenant_id == p.tenant_id)
        )
    ).scalars().all()
    ob_data = org.onboarding_data or {}

    steps = {
        "company_information": bool(org.name and org.industry and org.organization_size),
        "regional_configuration": bool(org.primary_country and org.timezone),
        "registered_address": bool(ob_data.get("registered_address")),
        "statutory_registration": stat_count > 0,
        "company_branding": "company_logo" in files,
    }
    completed_count = sum(1 for v in steps.values() if v)
    progress = int((completed_count / len(steps)) * 100)
    return {
        "onboarding_status": "COMPLETED" if org.onboarding_completed else org.onboarding_status,
        "onboarding_completed": org.onboarding_completed,
        "progress_percent": 100 if org.onboarding_completed else progress,
        "steps": steps,
    }
