"""Natural language time expression parser."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Optional


def parse_relative_time(expression: str) -> Optional[datetime]:
    """
    Parse a natural language time expression into a UTC datetime.

    Supports:
    - "tomorrow at 9am"
    - "in 2 hours"
    - "in 30 minutes"
    - "friday 3pm"
    - "next monday 8:30"
    - ISO 8601 passthrough
    """
    expr = expression.strip().lower()
    now  = datetime.now(timezone.utc)

    # ── ISO passthrough ───────────────────────────────────────────────────────
    try:
        dt = datetime.fromisoformat(expression)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        pass

    # ── "in N minutes/hours/days" ─────────────────────────────────────────────
    m = re.match(r"in\s+(\d+)\s+(minute|minutes|hour|hours|day|days)", expr)
    if m:
        n    = int(m.group(1))
        unit = m.group(2)
        if "minute" in unit:
            return now + timedelta(minutes=n)
        if "hour" in unit:
            return now + timedelta(hours=n)
        if "day" in unit:
            return now + timedelta(days=n)

    # ── "tomorrow [at] HH[:MM][am/pm]" ───────────────────────────────────────
    m = re.match(r"tomorrow\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", expr)
    if m:
        hour   = int(m.group(1))
        minute = int(m.group(2)) if m.group(2) else 0
        ampm   = m.group(3)
        hour   = _adjust_ampm(hour, ampm)
        base   = now + timedelta(days=1)
        return base.replace(hour=hour, minute=minute, second=0, microsecond=0)

    # ── "today [at] HH[:MM][am/pm]" ──────────────────────────────────────────
    m = re.match(r"today\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", expr)
    if m:
        hour   = int(m.group(1))
        minute = int(m.group(2)) if m.group(2) else 0
        ampm   = m.group(3)
        hour   = _adjust_ampm(hour, ampm)
        return now.replace(hour=hour, minute=minute, second=0, microsecond=0)

    # ── "friday 3pm" / "next monday 8:30" ────────────────────────────────────
    days_of_week = {
        "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
        "friday": 4, "saturday": 5, "sunday": 6,
    }
    for day_name, weekday in days_of_week.items():
        pattern = rf"(?:next\s+)?{day_name}\s+(?:at\s+)?(\d{{1,2}})(?::(\d{{2}}))?\s*(am|pm)?"
        m = re.match(pattern, expr)
        if m:
            hour   = int(m.group(1))
            minute = int(m.group(2)) if m.group(2) else 0
            ampm   = m.group(3)
            hour   = _adjust_ampm(hour, ampm)
            days_ahead = (weekday - now.weekday()) % 7 or 7
            target = now + timedelta(days=days_ahead)
            return target.replace(hour=hour, minute=minute, second=0, microsecond=0)

    # ── bare time "9am", "14:30" ──────────────────────────────────────────────
    m = re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$", expr)
    if m:
        hour   = int(m.group(1))
        minute = int(m.group(2)) if m.group(2) else 0
        ampm   = m.group(3)
        hour   = _adjust_ampm(hour, ampm)
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target < now:
            target += timedelta(days=1)
        return target

    return None  # Unrecognized expression


def _adjust_ampm(hour: int, ampm: Optional[str]) -> int:
    if ampm == "pm" and hour < 12:
        return hour + 12
    if ampm == "am" and hour == 12:
        return 0
    return hour
