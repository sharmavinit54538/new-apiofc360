from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from payroll.db import session as db_session
from iam.dependencies import AuthenticatedPrincipal, get_current_principal
from hros.models import (
    HRApplication,
    HRDepartment,
    HRDesignation,
    HREmployee,
    HREthicsCase,
    HRFinalSettlement,
    HROfferLetter,
    HROnboardingCase,
    HRRequisition,
    HRResignation,
)
from hros.orchestrator import propose_agent_action, query_hr_assistant

router = APIRouter(prefix="/api/p2/hros", tags=["Autonomous AI HR Operating System"])
DB = Annotated[AsyncSession, Depends(db_session, scope="function")]
Actor = Annotated[AuthenticatedPrincipal, Depends(get_current_principal)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DeptCreate(Strict):
    code: str
    name: str


class RequisitionCreate(Strict):
    title: str
    department_id: str | None = None
    headcount: int = Field(default=1, ge=1)


class ApplicationCreate(Strict):
    requisition_id: str
    candidate_email: EmailStr
    candidate_name: str


class OfferCreate(Strict):
    application_id: str
    salary_amount: float = Field(gt=0)
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")


class EthicsCaseCreate(Strict):
    reporter_employee_id: str
    implicated_user_id: str | None = None
    category: str = "grievance"
    summary: str


class ResignationCreate(Strict):
    employee_id: str
    last_working_date: date


class AgentActionRequest(Strict):
    agent_role: str
    tool_name: str
    payload: dict = Field(default_factory=dict)


class AssistantQueryRequest(Strict):
    question: str


@router.post("/departments", status_code=201)
async def create_department(data: DeptCreate, p: Actor, db: DB):
    d = HRDepartment(tenant_id=p.tenant_id, **data.model_dump())
    db.add(d)
    await db.flush()
    return {"id": d.id, "code": d.code, "name": d.name}


@router.post("/requisitions", status_code=201)
async def create_requisition(data: RequisitionCreate, p: Actor, db: DB):
    req = HRRequisition(tenant_id=p.tenant_id, **data.model_dump())
    db.add(req)
    await db.flush()
    return {"id": req.id, "status": req.status}


@router.post("/requisitions/{req_id}/approve")
async def approve_requisition(req_id: str, p: Actor, db: DB):
    req = (await db.execute(select(HRRequisition).where(HRRequisition.id == req_id, HRRequisition.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not req:
        raise HTTPException(status_code=404, detail="Requisition not found")
    req.status = "approved"
    req.approved_by = p.user_id
    return {"id": req.id, "status": req.status}


@router.post("/applications", status_code=201)
async def submit_application(data: ApplicationCreate, p: Actor, db: DB):
    req = (await db.execute(select(HRRequisition).where(HRRequisition.id == data.requisition_id, HRRequisition.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not req or req.status != "approved":
        raise HTTPException(status_code=400, detail="Requisition not approved")
    app_rec = HRApplication(tenant_id=p.tenant_id, **data.model_dump())
    db.add(app_rec)
    await db.flush()
    return {"id": app_rec.id, "stage": app_rec.stage}


@router.post("/offers", status_code=201)
async def create_offer(data: OfferCreate, p: Actor, db: DB):
    offer = HROfferLetter(tenant_id=p.tenant_id, status="approved", **data.model_dump())
    db.add(offer)
    await db.flush()
    return {"id": offer.id, "status": offer.status}


@router.post("/offers/{offer_id}/accept")
async def accept_offer(offer_id: str, p: Actor, db: DB):
    offer = (await db.execute(select(HROfferLetter).where(HROfferLetter.id == offer_id, HROfferLetter.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not offer:
        raise HTTPException(status_code=404, detail="Offer not found")

    # Idempotent replay protection: if already accepted, return existing onboarding case
    existing_onb = (await db.execute(select(HROnboardingCase).where(HROnboardingCase.tenant_id == p.tenant_id, HROnboardingCase.offer_id == offer.id))).scalar_one_or_none()
    if existing_onb:
        return {"offer_status": offer.status, "onboarding_case_id": existing_onb.id, "employee_id": existing_onb.employee_id}

    app_rec = (await db.execute(select(HRApplication).where(HRApplication.id == offer.application_id))).scalar_one()
    offer.status = "accepted"
    offer.accepted_at = datetime.now(timezone.utc)
    app_rec.stage = "hired"

    emp = HREmployee(
        tenant_id=p.tenant_id,
        employee_code=f"EMP-{offer.id[:8].upper()}",
        full_name=app_rec.candidate_name,
        email=app_rec.candidate_email,
        hire_date=date.today(),
    )
    db.add(emp)
    await db.flush()

    onb = HROnboardingCase(
        tenant_id=p.tenant_id,
        offer_id=offer.id,
        employee_id=emp.id,
        tasks=["document_collection", "it_provisioning", "payroll_profile_setup"],
    )
    db.add(onb)
    await db.flush()
    return {"offer_status": offer.status, "onboarding_case_id": onb.id, "employee_id": emp.id}


@router.post("/ethics/cases", status_code=201)
async def create_ethics_case(data: EthicsCaseCreate, p: Actor, db: DB):
    c = HREthicsCase(tenant_id=p.tenant_id, **data.model_dump())
    db.add(c)
    await db.flush()
    return {"id": c.id, "status": c.status}


@router.get("/ethics/cases/{case_id}")
async def get_ethics_case(case_id: str, p: Actor, db: DB):
    c = (await db.execute(select(HREthicsCase).where(HREthicsCase.id == case_id, HREthicsCase.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="Case not found")
    # Implicated manager/user must NEVER gain access even through reporting hierarchy
    if c.implicated_user_id and c.implicated_user_id == p.user_id:
        raise HTTPException(status_code=403, detail="Access denied: implicated party cannot view ethics case")
    return {"id": c.id, "category": c.category, "status": c.status, "summary": c.summary}


@router.post("/resignations", status_code=201)
async def submit_resignation(data: ResignationCreate, p: Actor, db: DB):
    r = HRResignation(tenant_id=p.tenant_id, **data.model_dump())
    db.add(r)
    await db.flush()
    return {"id": r.id, "status": r.status}


@router.post("/resignations/{resig_id}/complete-exit")
async def complete_exit(resig_id: str, p: Actor, db: DB):
    r = (await db.execute(select(HRResignation).where(HRResignation.id == resig_id, HRResignation.tenant_id == p.tenant_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(status_code=404, detail="Resignation not found")

    # Idempotent replay protection
    existing_fnf = (await db.execute(select(HRFinalSettlement).where(HRFinalSettlement.tenant_id == p.tenant_id, HRFinalSettlement.resignation_id == r.id))).scalar_one_or_none()
    if existing_fnf:
        return {"resignation_status": r.status, "settlement_id": existing_fnf.id}

    emp = (await db.execute(select(HREmployee).where(HREmployee.id == r.employee_id))).scalar_one()
    emp.status = "alumni"
    emp.exit_date = r.last_working_date
    r.status = "completed"

    fnf = HRFinalSettlement(tenant_id=p.tenant_id, resignation_id=r.id, employee_id=emp.id, net_payable=0)
    db.add(fnf)
    await db.flush()
    return {"resignation_status": r.status, "settlement_id": fnf.id, "employee_status": emp.status}


@router.post("/orchestrator/propose", status_code=201)
async def orchestrator_propose(data: AgentActionRequest, p: Actor, db: DB):
    wf = await propose_agent_action(
        db,
        tenant_id=p.tenant_id,
        agent_role=data.agent_role,
        tool_name=data.tool_name,
        payload=data.payload,
        is_agent_caller=(p.principal_type == "service_account"),
    )
    return {"id": wf.id, "action_class": wf.action_class, "status": wf.status}


@router.post("/assistant/query")
async def assistant_query(data: AssistantQueryRequest, p: Actor, db: DB):
    return await query_hr_assistant(
        db,
        tenant_id=p.tenant_id,
        question=data.question,
        caller_role_codes=p.role_codes,
        caller_user_id=p.user_id,
    )
