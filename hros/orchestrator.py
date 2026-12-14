from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from hros.models import HREmployee, HRResignation, HRWorkflowInstance

AGENT_TOOL_CLASSIFICATION = {
    "read_headcount": "READ_ONLY",
    "draft_job_description": "DRAFT_ONLY",
    "propose_salary_revision": "APPROVAL_REQUIRED",
    "approve_payroll": "RESTRICTED_HUMAN_ONLY",
    "terminate_employee": "RESTRICTED_HUMAN_ONLY",
}


async def propose_agent_action(
    db: AsyncSession,
    *,
    tenant_id: str,
    agent_role: str,
    tool_name: str,
    payload: dict,
    is_agent_caller: bool,
) -> HRWorkflowInstance:
    action_class = AGENT_TOOL_CLASSIFICATION.get(tool_name, "APPROVAL_REQUIRED")
    if action_class == "RESTRICTED_HUMAN_ONLY" and is_agent_caller:
        raise HTTPException(
            status_code=403,
            detail=f"AI Agent cannot execute or self-approve restricted human action: {tool_name}",
        )

    wf = HRWorkflowInstance(
        tenant_id=tenant_id,
        workflow_type=tool_name,
        agent_role=agent_role,
        action_class=action_class,
        status="executed" if action_class in {"READ_ONLY", "DRAFT_ONLY"} else "pending_approval",
        payload=payload,
    )
    db.add(wf)
    await db.flush()
    return wf


async def query_hr_assistant(
    db: AsyncSession,
    *,
    tenant_id: str,
    question: str,
    caller_role_codes: frozenset[str],
    caller_user_id: str,
) -> dict:
    q = question.lower()
    if "headcount" in q or "team" in q:
        stmt = select(func.count(HREmployee.id)).where(
            HREmployee.tenant_id == tenant_id,
            HREmployee.status == "active",
        )
        if "ORG_OWNER" not in caller_role_codes and "HRBP" not in caller_role_codes:
            # Scope to manager's direct reports if not org-wide admin
            stmt = stmt.where(HREmployee.manager_id == caller_user_id)
        count = (await db.execute(stmt)).scalar_one()
        return {"answer": f"Active headcount in your authorized scope: {count}", "count": count, "source": "hr_employees"}

    if "notice" in q:
        count = (
            await db.execute(
                select(func.count(HRResignation.id)).where(
                    HRResignation.tenant_id == tenant_id,
                    HRResignation.status == "accepted",
                )
            )
        ).scalar_one()
        return {"answer": f"Employees currently serving notice: {count}", "count": count, "source": "hr_resignations"}

    return {"answer": "Scoped HR assistant query processed.", "source": "hros_orchestrator"}
