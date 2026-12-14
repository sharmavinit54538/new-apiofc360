from __future__ import annotations

from fastapi.testclient import TestClient

from tests.test_iam_security import _register_and_login_owner, iam_client  # noqa: F401


def test_owner_dashboard_summary_rbac_isolation_preferences_and_export(iam_client: TestClient):
    _, _, tok1, _ = _register_and_login_owner(iam_client, email="dash1@acme.com", org_name="Dash Org 1")
    _, _, tok2, _ = _register_and_login_owner(iam_client, email="dash2@acme.com", org_name="Dash Org 2")
    h1 = {"Authorization": f"Bearer {tok1}"}
    h2 = {"Authorization": f"Bearer {tok2}"}

    # Create a department in Org 1 only
    d = iam_client.post("/api/p2/hros/departments", headers=h1, json={"code": "ENG", "name": "Engineering"})
    assert d.status_code == 201

    # Org 1 summary sees 1 department; Org 2 sees 0
    s1 = iam_client.get("/api/v1/organization-owner/dashboard/summary", headers=h1)
    assert s1.status_code == 200
    assert s1.json()["workforce"]["status"] == "AVAILABLE"
    assert s1.json()["workforce"]["data"]["departments"] == 1
    assert s1.json()["finance"]["status"] == "NOT_CONFIGURED"

    s2 = iam_client.get("/api/v1/organization-owner/dashboard/summary", headers=h2)
    assert s2.status_code == 200
    assert s2.json()["workforce"]["status"] == "NO_DATA"
    assert s2.json()["workforce"]["data"]["departments"] == 0

    # Non-owner (EMPLOYEE) is rejected with 403
    emp = iam_client.post(
        "/api/p2/users",
        headers=h1,
        json={"email": "emp@acme.com", "full_name": "Emp One", "password": "Employee-Strong-Password-2026!", "role_codes": ["EMPLOYEE"]},
    )
    assert emp.status_code == 201
    emp_login = iam_client.post("/api/p2/auth/login", json={"email": "emp@acme.com", "password": "Employee-Strong-Password-2026!"})
    assert emp_login.status_code == 200
    emp_tok = emp_login.json()["access_token"]
    assert iam_client.get("/api/v1/organization-owner/dashboard/summary", headers={"Authorization": f"Bearer {emp_tok}"}).status_code == 403

    # Preferences save & reset
    put_pref = iam_client.put(
        "/api/v1/organization-owner/dashboard/preferences",
        headers=h1,
        json={"visible_widgets": ["workforce", "security"], "default_date_range": "90d", "layout": {}},
    )
    assert put_pref.status_code == 200
    assert put_pref.json()["default_date_range"] == "90d"
    assert iam_client.post("/api/v1/organization-owner/dashboard/preferences/reset", headers=h1).status_code == 200

    # CSV export
    exp = iam_client.post("/api/v1/organization-owner/dashboard/exports", headers=h1)
    assert exp.status_code == 200
    assert "text/csv" in exp.headers["content-type"]
    assert "workforce" in exp.text
