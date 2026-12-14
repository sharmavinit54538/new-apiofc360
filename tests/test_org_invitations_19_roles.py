from __future__ import annotations

from fastapi.testclient import TestClient

from iam.email import get_memory_email_transport
from iam.invitation_policy import HUMAN_INVITABLE_ROLES
from tests.test_iam_security import _register_and_login_owner, iam_client  # noqa: F401


def test_all_19_human_roles_invitation_schemas_and_forbidden_roles(iam_client: TestClient):
    _, _, tok1, _ = _register_and_login_owner(iam_client, email="hr19@acme.com", org_name="Acme 19")
    h1 = {"Authorization": f"Bearer {tok1}"}

    roles_res = iam_client.get("/api/p2/organization/roles/human", headers=h1)
    assert roles_res.status_code == 200
    assert len(roles_res.json()["roles"]) == 19

    for role_code in HUMAN_INVITABLE_ROLES:
        sc = iam_client.get(f"/api/p2/organization/roles/{role_code}/invitation-schema", headers=h1)
        assert sc.status_code == 200
        assert sc.json()["role_code"] == role_code

    # ORG_OWNER, SUPER_ADMIN, and AI_AGENT must be rejected
    for bad_role in ("ORG_OWNER", "SUPER_ADMIN", "AGENT_PAYROLL"):
        r = iam_client.post(
            "/api/p2/organization/invitations",
            headers=h1,
            json={"role_code": bad_role, "first_name": "Bad", "work_email": f"{bad_role.lower()}@acme.com"},
        )
        assert r.status_code == 403


def test_invitation_lifecycle_hierarchy_and_cross_tenant_isolation(iam_client: TestClient):
    _, owner1, tok1, _ = _register_and_login_owner(iam_client, email="o1_inv@acme.com", org_name="Org Inv 1")
    _, owner2, tok2, _ = _register_and_login_owner(iam_client, email="o2_inv@acme.com", org_name="Org Inv 2")
    h1 = {"Authorization": f"Bearer {tok1}"}
    h2 = {"Authorization": f"Bearer {tok2}"}

    dept1 = iam_client.post("/api/p2/hros/departments", headers=h1, json={"code": "ENG", "name": "Engineering"}).json()["id"]

    # Cross-tenant department rejected
    cross_dept = iam_client.post(
        "/api/p2/organization/invitations",
        headers=h2,
        json={
            "role_code": "EMPLOYEE",
            "first_name": "Cross",
            "work_email": "cross@org2.com",
            "department_id": dept1,
            "designation": "Engineer",
            "joining_date": "2026-12-21",
            "employment_type": "FULL_TIME",
        },
    )
    assert cross_dept.status_code == 404

    # Invite EMPLOYEE in Org 1
    inv = iam_client.post(
        "/api/p2/organization/invitations",
        headers=h1,
        json={
            "role_code": "EMPLOYEE",
            "first_name": "Alice",
            "last_name": "Smith",
            "work_email": "alice@acme.com",
            "department_id": dept1,
            "designation": "Software Engineer",
            "joining_date": "2026-12-21",
            "employment_type": "FULL_TIME",
            "salary": "45000.00",
            "currency": "USD",
            "salary_frequency": "MONTHLY",
            "reporting_manager_id": owner1,
        },
    )
    assert inv.status_code == 201
    raw_token = get_memory_email_transport().outbox[-1].body.split("token=")[-1].splitlines()[0].strip()

    # Preview & Accept
    prev = iam_client.post("/api/p2/auth/invitations/preview", json={"token": raw_token})
    assert prev.status_code == 200
    assert prev.json()["role_code"] == "EMPLOYEE"

    acc = iam_client.post(
        "/api/p2/auth/invitations/accept",
        json={"token": raw_token, "password": "Alice-Strong-Password-2026!"},
    )
    assert acc.status_code == 201
    alice_id = acc.json()["user_id"]

    # Self-reporting rejected
    self_mgr = iam_client.patch(
        f"/api/p2/organization/users/{alice_id}/reporting-manager",
        headers=h1,
        json={"reporting_manager_id": alice_id},
    )
    assert self_mgr.status_code == 422

    # Hierarchy & statistics
    hier = iam_client.get("/api/p2/organization/users/hierarchy", headers=h1)
    assert hier.status_code == 200
    assert len(hier.json()["internal_workforce"]) == 2

    stats = iam_client.get("/api/p2/organization/users/statistics", headers=h1)
    assert stats.status_code == 200
    assert stats.json()["active_users"] == 2
