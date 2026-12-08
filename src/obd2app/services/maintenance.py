"""Maintenance status from owner-supplied intervals. The app never invents intervals."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass(frozen=True)
class MaintStatus:
    status: str
    remaining_km: float | None
    remaining_days: int | None
    next_due_km: float | None
    next_due_date: str | None


def _add_months(when: datetime, months: int) -> datetime:
    month = when.month - 1 + months
    year = when.year + month // 12
    month = month % 12 + 1
    day = min(when.day, calendar.monthrange(year, month)[1])
    return when.replace(year=year, month=month, day=day)


def status_for(
    *,
    est_km: float | None,
    interval_km: float | None,
    interval_months: int | None,
    last_km: float | None,
    last_ts_ms: int | None,
    now_ms: int,
    due_soon_pct: float = 10.0,
    due_soon_days: int = 30,
) -> MaintStatus:
    if interval_km is None and interval_months is None:
        return MaintStatus("manual_only", None, None, None, None)
    if last_km is None and last_ts_ms is None:
        return MaintStatus("unknown_last_service", None, None, None, None)

    remaining_km: float | None = None
    next_due_km: float | None = None
    mile_state: str | None = None
    if interval_km is not None and last_km is not None and est_km is not None:
        next_due_km = last_km + interval_km
        remaining_km = next_due_km - est_km
        if remaining_km < 0:
            mile_state = "overdue"
        elif interval_km > 0 and remaining_km <= interval_km * (due_soon_pct / 100.0):
            mile_state = "due_soon"
        else:
            mile_state = "ok"

    remaining_days: int | None = None
    next_due_date: str | None = None
    date_state: str | None = None
    if interval_months is not None and last_ts_ms is not None:
        last = datetime.fromtimestamp(last_ts_ms / 1000.0, tz=UTC)
        due = _add_months(last, interval_months)
        now = datetime.fromtimestamp(now_ms / 1000.0, tz=UTC)
        remaining_days = (due.date() - now.date()).days
        next_due_date = due.date().isoformat()
        if remaining_days < 0:
            date_state = "overdue"
        elif remaining_days <= due_soon_days:
            date_state = "due_soon"
        else:
            date_state = "ok"

    rank = {"overdue": 3, "due_soon": 2, "ok": 1}
    chosen = "ok"
    for candidate in (mile_state, date_state):
        if candidate and rank[candidate] > rank[chosen]:
            chosen = candidate
    if mile_state is None and date_state is None:
        chosen = "unknown_last_service"
    return MaintStatus(chosen, remaining_km, remaining_days, next_due_km, next_due_date)


def oil_life_estimate(
    *,
    interval_km: float | None,
    interval_months: int | None,
    last_km: float | None,
    last_ts_ms: int | None,
    est_km: float | None,
    now_ms: int,
) -> tuple[float | None, str]:
    """Percent of oil life left from the last logged change.

    This is not the truck's Intelligent Oil-Life Monitor. A verified read-only
    Mode 22 PID for the 2024 Maverick hybrid is not in the catalog, so nothing
    is sent to the vehicle.
    """
    miles_pct: float | None = None
    if interval_km is not None and interval_km > 0 and last_km is not None and est_km is not None:
        used = max(0.0, est_km - last_km)
        miles_pct = max(0.0, min(100.0, 100.0 * (1.0 - used / interval_km)))
    time_pct: float | None = None
    if interval_months is not None and interval_months > 0 and last_ts_ms is not None:
        elapsed_days = max(0.0, (now_ms - last_ts_ms) / 86_400_000.0)
        span_days = interval_months * 30.44
        time_pct = max(0.0, min(100.0, 100.0 * (1.0 - elapsed_days / span_days)))
    values = [value for value in (miles_pct, time_pct) if value is not None]
    if not values:
        return (
            None,
            "Log an oil change to estimate oil life. The truck's own monitor is not read by this app.",
        )
    return (
        min(values),
        "Estimate from your last oil change and the miles and time since. Not the truck's oil-life monitor.",
    )
