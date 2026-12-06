from __future__ import annotations

from datetime import date
import pytest
from fastapi.testclient import TestClient

from tests.test_iam_security import iam_client, _register_and_login_owner  # noqa: F401
from workforce.time_calc import materialize_shift_interval


def test_dst_spring_forward_and_ordinary_night():
    # Ordinary night: 22:00 - 06:00 = 8 hours (480 min)
    ordinary = materialize_shift_interval(
        work_date=date(2026, 3, 6),
        start_hhmm="22:00",
        end_hhmm="06:00",
        tz_name="America/New_York",
        crosses_midnight=True,
    )
    assert ordinary.elapsed_minutes == 480
    assert ordinary.dst_resolution == "standard"

    # Spring-forward night (2026-03-07 22:00 -> 2026-03-08 06:00): 7 hours (420 min)
    spring = materialize_shift_interval(
        work_date=date(2026, 3, 7),
        start_hhmm="22:00",
        end_hhmm="06:00",
        tz_name="America/New_York",
        crosses_midnight=True,
    )
    assert spring.elapsed_minutes == 420
    assert spring.dst_resolution == "spring_forward"


def test_vertical_workforce_to_payroll_e2e(iam_client: TestClient):
    org_id, _, token, _ = _register_and_login_owner(iam_client, email="wf@acme.com", org_name="WF Corp")
    headers = {"Authorization": f"Bearer {token}"}
    emp_id = "emp-001"

    # 1. Calendar & Shift Definition
    cal = iam_client.post(
        "/api/p2/workforce/calendars",
        headers=headers,
        json={"code": "US-NY", "name": "US New York", "country_code": "US", "timezone": "America/New_York"},
    )
    assert cal.status_code == 201

    sdef = iam_client.post(
        "/api/p2/workforce/shifts",
        headers=headers,
        json={
            "code": "DAY-9-5",
            "name": "Day Shift",
            "timezone": "America/New_York",
            "start_time_local": "09:00",
            "end_time_local": "17:00",
            "effective_from": "2026-01-01",
        },
    )
    assert sdef.status_code == 201
    shift_id = sdef.json()["id"]

    # 2. Shift Assignment + Overlap Rejection
    sa = iam_client.post(
        "/api/p2/workforce/shifts/assignments",
        headers=headers,
        json={"employee_id": emp_id, "shift_definition_id": shift_id, "work_date": "2026-03-02"},
    )
    assert sa.status_code == 201
    assert sa.json()["net_scheduled_minutes"] == 480

    dup_sa = iam_client.post(
        "/api/p2/workforce/shifts/assignments",
        headers=headers,
        json={"employee_id": emp_id, "shift_definition_id": shift_id, "work_date": "2026-03-02"},
    )
    assert dup_sa.status_code == 409

    # 3. Roster Create & Publish
    ros = iam_client.post(
        "/api/p2/workforce/rosters",
        headers=headers,
        json={"name": "March W1", "start_date": "2026-03-01", "end_date": "2026-03-07"},
    )
    assert ros.status_code == 201
    pub = iam_client.post(f"/api/p2/workforce/rosters/{ros.json()['id']}/publish", headers=headers)
    assert pub.status_code == 200
    assert pub.json()["assignments_count"] == 1

    # 4. Leave Credit, Request & Approve (2 hours = 120 min)
    lt = iam_client.post("/api/p2/workforce/leave/types", headers=headers, json={"code": "AL", "name": "Annual Leave"})
    assert lt.status_code == 201
    lt_id = lt.json()["id"]

    cred = iam_client.post(
        "/api/p2/workforce/leave/credits",
        headers={**headers, "Idempotency-Key": "cred-1"},
        json={"employee_id": emp_id, "leave_type_id": lt_id, "minutes": 480},
    )
    assert cred.status_code == 200

    lreq = iam_client.post(
        "/api/p2/workforce/leave/requests",
        headers=headers,
        json={
            "employee_id": emp_id,
            "leave_type_id": lt_id,
            "start_date": "2026-03-03",
            "end_date": "2026-03-03",
            "requested_minutes": 120,
        },
    )
    assert lreq.status_code == 201
    lapp = iam_client.post(f"/api/p2/workforce/leave/requests/{lreq.json()['id']}/approve", headers=headers)
    assert lapp.status_code == 200

    # 5. Attendance Check-In & Check-Out (8 hours = 480 min)
    p1 = iam_client.post(
        "/api/p2/workforce/attendance/punches",
        headers={**headers, "Idempotency-Key": "punch-in-1"},
        json={"employee_id": emp_id, "punch_type": "check_in", "observed_at": "2026-03-02T09:00:00Z"},
    )
    assert p1.status_code == 201
    p2 = iam_client.post(
        "/api/p2/workforce/attendance/punches",
        headers={**headers, "Idempotency-Key": "punch-out-1"},
        json={"employee_id": emp_id, "punch_type": "check_out", "observed_at": "2026-03-02T17:00:00Z"},
    )
    assert p2.status_code == 201

    # 6. Timesheet: 5h Project A + 3h Project B = 8h allocated (never 16h to payroll)
    ts = iam_client.post(
        "/api/p2/workforce/timesheets",
        headers=headers,
        json={"employee_id": emp_id, "period_start": "2026-03-01", "period_end": "2026-03-07"},
    )
    assert ts.status_code == 201
    ts_id = ts.json()["id"]

    iam_client.post(
        f"/api/p2/workforce/timesheets/{ts_id}/entries",
        headers=headers,
        json={"work_date": "2026-03-02", "project_code": "PROJ-A", "allocated_minutes": 300},
    )
    iam_client.post(
        f"/api/p2/workforce/timesheets/{ts_id}/entries",
        headers=headers,
        json={"work_date": "2026-03-02", "project_code": "PROJ-B", "allocated_minutes": 180},
    )
    assert iam_client.post(f"/api/p2/workforce/timesheets/{ts_id}/submit", headers=headers).status_code == 200
    assert iam_client.post(f"/api/p2/workforce/timesheets/{ts_id}/approve", headers=headers).status_code == 200

    # 7. Finalize Payroll Snapshot (idempotent) + Late Adjustment
    snap = iam_client.post(
        "/api/p2/workforce/payroll-snapshots/finalize",
        headers={**headers, "Idempotency-Key": "snap-march-w1"},
        json={
            "employee_id": emp_id,
            "legal_entity_id": "le-us-01",
            "period_start": "2026-03-01",
            "period_end": "2026-03-07",
        },
    )
    assert snap.status_code == 201
    payload = snap.json()["payload"]
    assert payload["actual_worked_minutes"] == 480
    assert payload["paid_leave_minutes"] == 120
    assert payload["approved_timesheet_allocated_minutes"] == 480
    assert payload["payable_minutes"] == 600  # 480 worked + 120 paid leave (timesheet not double-counted)

    adj = iam_client.post(
        "/api/p2/workforce/payroll-adjustments",
        headers=headers,
        json={
            "original_snapshot_id": snap.json()["id"],
            "employee_id": emp_id,
            "delta_payload": {"overtime_minutes": 60},
            "reason": "Late overtime approval",
        },
    )
    assert adj.status_code == 201
