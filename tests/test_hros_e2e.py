from __future__ import annotations

from fastapi.testclient import TestClient
from tests.test_iam_security import iam_client, _register_and_login_owner  # noqa: F401


def test_offer_to_onboarding_idempotent_replay(iam_client: TestClient):
    _, _, token, _ = _register_and_login_owner(iam_client, email="hros@acme.com", org_name="HROS Corp")
    headers = {"Authorization": f"Bearer {token}"}

    req = iam_client.post("/api/p2/hros/requisitions", headers=headers, json={"title": "Backend Engineer", "headcount": 1})
    assert req.status_code == 201
    req_id = req.json()["id"]
    assert iam_client.post(f"/api/p2/hros/requisitions/{req_id}/approve", headers=headers).status_code == 200

    app_res = iam_client.post(
        "/api/p2/hros/applications",
        headers=headers,
        json={"requisition_id": req_id, "candidate_email": "cand@example.com", "candidate_name": "Jane Doe"},
    )
    assert app_res.status_code == 201

    offer = iam_client.post(
        "/api/p2/hros/offers",
        headers=headers,
        json={"application_id": app_res.json()["id"], "salary_amount": 120000, "currency": "USD"},
    )
    assert offer.status_code == 201
    offer_id = offer.json()["id"]

    acc1 = iam_client.post(f"/api/p2/hros/offers/{offer_id}/accept", headers=headers)
    assert acc1.status_code == 200
    acc2 = iam_client.post(f"/api/p2/hros/offers/{offer_id}/accept", headers=headers)
    assert acc2.status_code == 200
    assert acc1.json()["onboarding_case_id"] == acc2.json()["onboarding_case_id"]
    assert acc1.json()["employee_id"] == acc2.json()["employee_id"]


def test_ethics_case_denies_implicated_user(iam_client: TestClient):
    _, owner_id, token, _ = _register_and_login_owner(iam_client, email="eth@acme.com", org_name="Ethics Corp")
    headers = {"Authorization": f"Bearer {token}"}

    c = iam_client.post(
        "/api/p2/hros/ethics/cases",
        headers=headers,
        json={"reporter_employee_id": "emp-1", "implicated_user_id": owner_id, "summary": "Confidential complaint"},
    )
    assert c.status_code == 201
    case_id = c.json()["id"]

    # Implicated user must be denied even if ORG_OWNER
    r = iam_client.get(f"/api/p2/hros/ethics/cases/{case_id}", headers=headers)
    assert r.status_code == 403


def test_resignation_to_alumni_and_ai_authority(iam_client: TestClient):
    _, _, token, _ = _register_and_login_owner(iam_client, email="exit@acme.com", org_name="Exit Corp")
    headers = {"Authorization": f"Bearer {token}"}

    # Create employee via offer acceptance
    req = iam_client.post("/api/p2/hros/requisitions", headers=headers, json={"title": "Analyst"})
    req_id = req.json()["id"]
    iam_client.post(f"/api/p2/hros/requisitions/{req_id}/approve", headers=headers)
    app_res = iam_client.post("/api/p2/hros/applications", headers=headers, json={"requisition_id": req_id, "candidate_email": "a@b.com", "candidate_name": "Alex"})
    offer = iam_client.post("/api/p2/hros/offers", headers=headers, json={"application_id": app_res.json()["id"], "salary_amount": 80000})
    emp_id = iam_client.post(f"/api/p2/hros/offers/{offer.json()['id']}/accept", headers=headers).json()["employee_id"]

    # Resignation & idempotent exit completion
    resig = iam_client.post("/api/p2/hros/resignations", headers=headers, json={"employee_id": emp_id, "last_working_date": "2026-12-31"})
    assert resig.status_code == 201
    resig_id = resig.json()["id"]

    ex1 = iam_client.post(f"/api/p2/hros/resignations/{resig_id}/complete-exit", headers=headers)
    assert ex1.status_code == 200
    assert ex1.json()["employee_status"] == "alumni"
    ex2 = iam_client.post(f"/api/p2/hros/resignations/{resig_id}/complete-exit", headers=headers)
    assert ex2.status_code == 200
    assert ex1.json()["settlement_id"] == ex2.json()["settlement_id"]

    # AI Agent cannot self-approve restricted human action
    sa = iam_client.post("/api/p2/service-accounts", headers=headers, json={"name": "pay-agent", "role_code": "AGENT_PAYROLL", "allowed_scopes": ["payroll:calculate"]})
    sa_tok = iam_client.post("/api/p2/service-accounts/token", json={"client_id": sa.json()["client_id"], "client_secret": sa.json()["client_secret"]}).json()["access_token"]
    deny = iam_client.post(
        "/api/p2/hros/orchestrator/propose",
        headers={"Authorization": f"Bearer {sa_tok}"},
        json={"agent_role": "AGENT_PAYROLL", "tool_name": "approve_payroll", "payload": {}},
    )
    assert deny.status_code == 403

    # Grounded HR Assistant query
    asst = iam_client.post("/api/p2/hros/assistant/query", headers=headers, json={"question": "What is our active headcount?"})
    assert asst.status_code == 200
    assert asst.json()["source"] == "hr_employees"
