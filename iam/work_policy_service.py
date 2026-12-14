from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from iam.onboarding_config import is_valid_iana_timezone
from iam.work_policy_models import OrganizationWorkPolicy
from workforce.models import WFShiftDefinition

WEEKDAYS: tuple[str, ...] = (
    "MONDAY",
    "TUESDAY",
    "WEDNESDAY",
    "THURSDAY",
    "FRIDAY",
    "SATURDAY",
    "SUNDAY",
)
WEEKDAY_SET = frozenset(WEEKDAYS)

WORK_WEEK_PRESETS: tuple[dict[str, Any], ...] = (
    {
        "code": "5_day_mon_fri",
        "label": "Monday – Friday (5 days)",
        "type": "standard",
        "working_days": ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY"],
        "weekly_off_days": ["SATURDAY", "SUNDAY"],
    },
    {
        "code": "6_day_mon_sat",
        "label": "Monday – Saturday (6 days)",
        "type": "standard",
        "working_days": ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY"],
        "weekly_off_days": ["SUNDAY"],
    },
    {
        "code": "5_day_sun_thu",
        "label": "Sunday – Thursday (5 days)",
        "type": "standard",
        "working_days": ["SUNDAY", "MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY"],
        "weekly_off_days": ["FRIDAY", "SATURDAY"],
    },
    {
        "code": "alternate_saturdays",
        "label": "Alternate Saturdays",
        "type": "alternate_saturdays",
        "working_days": ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY"],
        "weekly_off_days": ["SATURDAY", "SUNDAY"],
        "alternate_saturday_rules": ["1st_3rd", "2nd_4th"],
    },
)

SHIFT_PRESETS: tuple[dict[str, Any], ...] = (
    {"code": "09_00_18_00", "name": "General Shift (09:00–18:00)", "start_time": "09:00", "end_time": "18:00", "unpaid_break_minutes": 60, "cross_midnight": False},
    {"code": "09_30_18_30", "name": "Standard Shift (09:30–18:30)", "start_time": "09:30", "end_time": "18:30", "unpaid_break_minutes": 60, "cross_midnight": False},
    {"code": "10_00_19_00", "name": "Late Morning Shift (10:00–19:00)", "start_time": "10:00", "end_time": "19:00", "unpaid_break_minutes": 60, "cross_midnight": False},
    {"code": "08_00_17_00", "name": "Early Shift (08:00–17:00)", "start_time": "08:00", "end_time": "17:00", "unpaid_break_minutes": 60, "cross_midnight": False},
    {"code": "NIGHT_22_07", "name": "Night Shift (22:00–07:00)", "start_time": "22:00", "end_time": "07:00", "unpaid_break_minutes": 60, "cross_midnight": True},
)

FINANCIAL_YEAR_OPTIONS: tuple[dict[str, Any], ...] = (
    {"code": "apr_mar", "label": "April – March", "start_month": 4, "start_day": 1},
    {"code": "jan_dec", "label": "January – December", "start_month": 1, "start_day": 1},
    {"code": "jul_jun", "label": "July – June", "start_month": 7, "start_day": 1},
    {"code": "oct_sep", "label": "October – September", "start_month": 10, "start_day": 1},
)

PROBATION_OPTIONS: tuple[dict[str, Any], ...] = (
    {"code": "none", "label": "No Probation", "enabled": False, "duration": 0, "unit": "months"},
    {"code": "1_month", "label": "1 Month", "enabled": True, "duration": 1, "unit": "months"},
    {"code": "2_months", "label": "2 Months", "enabled": True, "duration": 2, "unit": "months"},
    {"code": "3_months", "label": "3 Months", "enabled": True, "duration": 3, "unit": "months"},
    {"code": "6_months", "label": "6 Months", "enabled": True, "duration": 6, "unit": "months"},
    {"code": "12_months", "label": "12 Months", "enabled": True, "duration": 12, "unit": "months"},
)

_COUNTRY_RECOMMENDED_DEFAULTS: dict[str, dict[str, Any]] = {
    "IN": {"work_week": "5_day_mon_fri", "fy_start_month": 4, "fy_start_day": 1, "timezone": "Asia/Kolkata", "probation_months": 3},
    "US": {"work_week": "5_day_mon_fri", "fy_start_month": 1, "fy_start_day": 1, "timezone": "America/New_York", "probation_months": 3},
    "GB": {"work_week": "5_day_mon_fri", "fy_start_month": 4, "fy_start_day": 1, "timezone": "Europe/London", "probation_months": 3},
    "AE": {"work_week": "5_day_sun_thu", "fy_start_month": 1, "fy_start_day": 1, "timezone": "Asia/Dubai", "probation_months": 6},
    "SG": {"work_week": "5_day_mon_fri", "fy_start_month": 1, "fy_start_day": 1, "timezone": "Asia/Singapore", "probation_months": 3},
}


def get_recommended_work_policy_defaults(country_code: str) -> dict[str, Any]:
    return _COUNTRY_RECOMMENDED_DEFAULTS.get(
        country_code.strip().upper(),
        {"work_week": "5_day_mon_fri", "fy_start_month": 1, "fy_start_day": 1, "timezone": "UTC", "probation_months": 3},
    )


def _parse_hhmm(val: str) -> int:
    parts = val.strip().split(":")
    if len(parts) != 2:
        raise ValueError("Time must be HH:MM")
    h, m = int(parts[0]), int(parts[1])
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError("Time out of range")
    return h * 60 + m


def compute_shift_minutes(start_time: str, end_time: str, unpaid_break_minutes: int, cross_midnight: bool) -> int:
    s_min = _parse_hhmm(start_time)
    e_min = _parse_hhmm(end_time)
    if cross_midnight:
        elapsed = (1440 - s_min) + e_min
    else:
        if e_min <= s_min:
            raise ValueError("End time must be after start time for same-day shifts")
        elapsed = e_min - s_min
    if unpaid_break_minutes < 0 or unpaid_break_minutes >= elapsed:
        raise ValueError("Break duration must be non-negative and less than total shift duration")
    return elapsed - unpaid_break_minutes


def calculate_financial_year(on_date: date, start_month: int, start_day: int = 1) -> dict[str, Any]:
    if not (1 <= start_month <= 12) or not (1 <= start_day <= 28):
        raise ValueError("Invalid financial year start month/day")
    if (on_date.month, on_date.day) >= (start_month, start_day):
        fy_start = date(on_date.year, start_month, start_day)
    else:
        fy_start = date(on_date.year - 1, start_month, start_day)
    next_start = date(fy_start.year + 1, start_month, start_day)
    fy_end = next_start - timedelta(days=1)
    if start_month == 1 and start_day == 1:
        label = f"FY {fy_start.year}"
    else:
        label = f"FY {fy_start.year}–{str(fy_end.year)[-2:]}"
    return {
        "label": label,
        "start_date": fy_start.isoformat(),
        "end_date": fy_end.isoformat(),
    }


def calculate_probation_end_date(joining_date: date, duration: int, unit: str) -> date:
    if duration <= 0:
        return joining_date
    if unit == "days":
        return joining_date + timedelta(days=duration)
    if unit == "months":
        total_months = joining_date.month - 1 + duration
        year = joining_date.year + total_months // 12
        month = total_months % 12 + 1
        last_day = calendar.monthrange(year, month)[1]
        day = min(joining_date.day, last_day)
        return date(year, month, day)
    raise ValueError("Probation unit must be 'days' or 'months'")


def validate_work_policy_payload(payload: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    if "work_week" in payload and payload["work_week"] is not None:
        ww = payload["work_week"]
        working_days = [str(d).upper() for d in ww.get("working_days", [])]
        weekly_off_days = [str(d).upper() for d in ww.get("weekly_off_days", [])]

        if not working_days:
            errors["work_week.working_days"] = "At least one working day is required"
        if any(d not in WEEKDAY_SET for d in working_days):
            errors["work_week.working_days"] = "Invalid weekday name"
        if any(d not in WEEKDAY_SET for d in weekly_off_days):
            errors["work_week.weekly_off_days"] = "Invalid weekday name"
        if set(working_days) & set(weekly_off_days):
            errors["work_week"] = "Working days and weekly off days cannot overlap"

        alt_rule = ww.get("alternate_saturday_rule", "")
        if ww.get("type") == "alternate_saturdays" and alt_rule not in {"1st_3rd", "2nd_4th"}:
            errors["work_week.alternate_saturday_rule"] = "Must be '1st_3rd' or '2nd_4th'"

    sh = payload.get("default_shift") or {}
    if sh:
        tz = str(sh.get("timezone", "UTC"))
        if not is_valid_iana_timezone(tz):
            errors["default_shift.timezone"] = "Invalid IANA timezone"
        try:
            compute_shift_minutes(
                str(sh.get("start_time", "")),
                str(sh.get("end_time", "")),
                int(sh.get("unpaid_break_minutes", 0)),
                bool(sh.get("cross_midnight", False)),
            )
        except ValueError as exc:
            errors["default_shift"] = str(exc)

    fy = payload.get("financial_year") or {}
    if fy:
        m = int(fy.get("start_month", 1))
        d = int(fy.get("start_day", 1))
        if not (1 <= m <= 12) or not (1 <= d <= 28):
            errors["financial_year"] = "Invalid financial year start month or day"

    prob = payload.get("probation") or {}
    if prob and prob.get("enabled"):
        dur = int(prob.get("duration", 0))
        unit = str(prob.get("unit", "months"))
        if dur <= 0:
            errors["probation.duration"] = "Probation duration must be positive when enabled"
        if unit not in {"days", "months"}:
            errors["probation.unit"] = "Probation unit must be 'days' or 'months'"

    return errors


async def upsert_default_shift(
    db: AsyncSession,
    *,
    tenant_id: str,
    name: str,
    start_time: str,
    end_time: str,
    unpaid_break_minutes: int,
    cross_midnight: bool,
    timezone_str: str,
    effective_from: date,
) -> WFShiftDefinition:
    existing = (
        await db.execute(
            select(WFShiftDefinition).where(
                WFShiftDefinition.tenant_id == tenant_id,
                WFShiftDefinition.code == "DEFAULT_ORG_SHIFT",
            )
        )
    ).scalar_one_or_none()
    if existing:
        existing.name = name
        existing.start_time_local = start_time
        existing.end_time_local = end_time
        existing.unpaid_break_minutes = unpaid_break_minutes
        existing.crosses_midnight = cross_midnight
        existing.timezone = timezone_str
        existing.effective_from = effective_from
        existing.version += 1
        return existing

    shift = WFShiftDefinition(
        tenant_id=tenant_id,
        code="DEFAULT_ORG_SHIFT",
        name=name,
        shift_type="fixed",
        timezone=timezone_str,
        start_time_local=start_time,
        end_time_local=end_time,
        crosses_midnight=cross_midnight,
        unpaid_break_minutes=unpaid_break_minutes,
        effective_from=effective_from,
    )
    db.add(shift)
    await db.flush()
    return shift


async def resolve_effective_work_policy(
    db: AsyncSession,
    *,
    tenant_id: str,
) -> OrganizationWorkPolicy | None:
    """Centralized cross-module resolver for Attendance, Leave, Payroll, Probation, and Timesheets."""
    return (
        await db.execute(
            select(OrganizationWorkPolicy).where(
                OrganizationWorkPolicy.tenant_id == tenant_id,
                OrganizationWorkPolicy.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
