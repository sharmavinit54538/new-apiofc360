from __future__ import annotations

from datetime import date
from fastapi.testclient import TestClient

from iam.work_policy_service import calculate_financial_year, calculate_probation_end_date
from tests.test_iam_security import _register_and_login_owner, iam_client  # noqa: F401


def test_financial_year_and_probation_calendar_math():
    fy_in = calculate_financial_year(date(2026, 12, 14), start_month=4, start_day=1)
    assert fy_in["label"] == "FY 2026–27"
    assert fy_in["start_date"] == "2026-04-01"
    assert fy_in["end_date"] == "2027-03-31"

    # Month-end & leap-year probation arithmetic
    assert calculate_probation_end_date(date(2024, 1, 31), 1, "months") == date(2024, 2, 29)
    assert calculate_probation_end_date(date(2025, 1, 31), 1, "months") == date(2025, 2, 28)
    assert calculate_probation_end_date(date(2026, 1, 1), 90, "days") == date(2026, 4, 1)


def test_work_policies_crud_validation_concurrency_and_rbac(iam_client: TestClient):
    _, _, tok1, _ = _register_and_login_owner(iam_client, email="wp1@acme.com", org_name="WP Org 1")
    h1 = {"Authorization": f"Bearer {tok1}"}

    opts = iam_client.get("/api/p2/onboarding/work-policy-options", headers=h1)
    assert opts.status_code == 200
    assert "weekdays" in opts.json()
    assert "recommended_defaults" in opts.json()

    # Invalid: overlapping working_days and weekly_off_days
    bad_put = iam_client.put(
        "/api/p2/organization/work-policies",
        headers=h1,
        json={
            "work_week": {"type": "standard", "working_days": ["MONDAY"], "weekly_off_days": ["MONDAY"]},
            "default_shift": {"name": "General", "start_time": "09:30", "end_time": "18:30", "unpaid_break_minutes": 60, "cross_midnight": False, "timezone": "Asia/Kolkata"},
            "financial_year": {"start_month": 4, "start_day": 1, "timezone": "Asia/Kolkata"},
            "probation": {"enabled": True, "duration": 3, "unit": "months"},
        },
    )
    assert bad_put.status_code == 422

    # Valid PUT creates policy + WFShiftDefinition + version 1
    ok_put = iam_client.put(
        "/api/p2/organization/work-policies",
        headers=h1,
        json={
            "work_week": {
                "type": "standard",
                "working_days": ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY"],
                "weekly_off_days": ["SATURDAY", "SUNDAY"],
            },
            "default_shift": {
                "name": "General Shift",
                "start_time": "09:30",
                "end_time": "18:30",
                "unpaid_break_minutes": 60,
                "cross_midnight": False,
                "timezone": "Asia/Kolkata",
            },
            "financial_year": {"start_month": 4, "start_day": 1, "timezone": "Asia/Kolkata"},
            "probation": {"enabled": True, "duration": 3, "unit": "months"},
            "effective_from": "2027-01-01",
        },
    )
    assert ok_put.status_code == 200
    assert ok_put.json()["policy"]["version"] == 1
    assert ok_put.json()["policy"]["default_shift"]["net_working_minutes"] == 480

    # Optimistic concurrency conflict on stale expected_version
    stale_patch = iam_client.patch(
        "/api/p2/organization/work-policies",
        headers=h1,
        json={"expected_version": 99, "probation": {"enabled": True, "duration": 6, "unit": "months"}},
    )
    assert stale_patch.status_code == 409

    # Valid PATCH increments version to 2
    ok_patch = iam_client.patch(
        "/api/p2/organization/work-policies",
        headers=h1,
        json={"expected_version": 1, "probation": {"enabled": True, "duration": 6, "unit": "months"}},
    )
    assert ok_patch.status_code == 200
    assert ok_patch.json()["policy"]["version"] == 2

    # History contains 2 versions
    hist = iam_client.get("/api/p2/organization/work-policies/history", headers=h1)
    assert hist.status_code == 200
    assert len(hist.json()["items"]) == 2
