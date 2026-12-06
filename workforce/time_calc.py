from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class MaterializedInterval:
    start_instant: datetime
    end_instant: datetime
    elapsed_minutes: int
    net_minutes: int
    dst_resolution: str


def _parse_hhmm(hhmm: str) -> time:
    parts = hhmm.strip().split(":")
    return time(int(parts[0]), int(parts[1]))


def materialize_shift_interval(
    *,
    work_date: date,
    start_hhmm: str,
    end_hhmm: str,
    tz_name: str,
    crosses_midnight: bool,
    unpaid_break_minutes: int = 0,
) -> MaterializedInterval:
    """
    Materialize a local wall-clock shift into timezone-aware UTC instants.
    Half-open [start, end). Handles DST spring-forward and fall-back transitions.
    """
    tz = ZoneInfo(tz_name)
    start_t = _parse_hhmm(start_hhmm)
    end_t = _parse_hhmm(end_hhmm)

    end_date = work_date + timedelta(days=1) if (crosses_midnight or end_t <= start_t) else work_date

    local_start = datetime.combine(work_date, start_t, tzinfo=tz)
    local_end = datetime.combine(end_date, end_t, tzinfo=tz)

    start_utc = local_start.astimezone(timezone.utc)
    end_utc = local_end.astimezone(timezone.utc)

    elapsed_minutes = int((end_utc - start_utc).total_seconds() // 60)
    if elapsed_minutes < 0:
        raise ValueError("Shift end instant precedes start instant")

    # Detect DST transition across the interval
    start_offset = local_start.utcoffset()
    end_offset = local_end.utcoffset()
    if start_offset != end_offset:
        dst_resolution = "spring_forward" if (end_offset or timedelta(0)) > (start_offset or timedelta(0)) else "fall_back"
    else:
        dst_resolution = "standard"

    net_minutes = max(0, elapsed_minutes - unpaid_break_minutes)
    return MaterializedInterval(
        start_instant=start_utc,
        end_instant=end_utc,
        elapsed_minutes=elapsed_minutes,
        net_minutes=net_minutes,
        dst_resolution=dst_resolution,
    )
