# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""Working out when a scheduled automation runs next, in this computer's time."""

from __future__ import annotations

import calendar
import re
from datetime import datetime, timedelta
from typing import Any

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEKDAY_NAMES = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)
LIMITS = {"minutes": 1440, "hours": 168}


def _clock(value: Any) -> tuple[int, int] | None:
    match = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", str(value))
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    return (hour, minute) if hour <= 23 and minute <= 59 else None


def _whole(value: Any, low: int, high: int) -> int | None:
    match = re.fullmatch(r"(\d{1,5})(?:\.0+)?", str(value).strip())
    number = int(match.group(1)) if match else -1
    return number if low <= number <= high else None


def problem(config: dict[str, Any]) -> str | None:
    """Say what is wrong with a schedule, or None when it can be used."""
    every = config.get("every", "day")
    if every in LIMITS:
        if _whole(config.get("interval", 15), 1, LIMITS[every]) is None:
            return f"Choose a whole number from 1 to {LIMITS[every]}."
        return None
    if every not in {"day", "week", "month"}:
        return "Choose how often this should run."
    if _clock(config.get("time", "08:00")) is None:
        return "Choose a time such as 08:00."
    if every == "week" and not set(config.get("days") or []) & set(WEEKDAYS):
        return "Choose at least one day of the week."
    if every == "month" and _whole(config.get("day_of_month", 1), 1, 31) is None:
        return "Choose a day from 1 to 31."
    return None


def next_run(config: dict[str, Any], after: datetime | None = None) -> datetime:
    """Return the first moment after `after` that fits the schedule."""
    wrong = problem(config)
    if wrong:
        raise ValueError(wrong)
    after = (after or datetime.now()).replace(tzinfo=None)
    every = config.get("every", "day")
    if every in LIMITS:
        size = _whole(config.get("interval", 15), 1, LIMITS[every]) or 1
        return after + timedelta(**{every: size})

    hour, minute = _clock(config.get("time", "08:00")) or (8, 0)
    if every == "month":
        wanted = _whole(config.get("day_of_month", 1), 1, 31) or 1
        year, month = after.year, after.month
        while True:
            day = min(wanted, calendar.monthrange(year, month)[1])
            moment = datetime(year, month, day, hour, minute)
            if moment > after:
                return moment
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)

    days = config.get("days") or []
    allowed = {
        index for index, day in enumerate(WEEKDAYS) if every == "day" or day in days
    }
    moment = after.replace(hour=hour, minute=minute, second=0, microsecond=0)
    while moment <= after or moment.weekday() not in allowed:
        moment += timedelta(days=1)
    return moment


def describe(config: dict[str, Any]) -> str:
    """Say a schedule in plain words."""
    every = config.get("every", "day")
    if every in {"minutes", "hours"}:
        size = int(config.get("interval", 15))
        return f"Every {every[:-1]}" if size == 1 else f"Every {size} {every}"
    at = config.get("time", "08:00")
    if every == "day":
        return f"Every day at {at}"
    if every == "week":
        days = [
            WEEKDAY_NAMES[WEEKDAYS.index(day)]
            for day in sorted(
                (day for day in config.get("days") or [] if day in WEEKDAYS),
                key=WEEKDAYS.index,
            )
        ]
        return f"Every {', '.join(days)} at {at}"
    return f"On day {config.get('day_of_month', 1)} of every month at {at}"
