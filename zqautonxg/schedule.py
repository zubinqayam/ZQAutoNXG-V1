# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""Working out when a scheduled automation runs next, in this computer's time."""

from __future__ import annotations

import calendar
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


def _clock(value: str) -> tuple[int, int]:
    try:
        hour, minute = (int(part) for part in str(value).split(":")[:2])
    except ValueError as exc:
        raise ValueError("Choose a time such as 08:00.") from exc
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("Choose a time between 00:00 and 23:59.")
    return hour, minute


def _whole(value: Any, low: int, high: int, message: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(message) from exc
    if not low <= number <= high:
        raise ValueError(message)
    return number


def next_run(config: dict[str, Any], after: datetime | None = None) -> datetime:
    """Return the first moment after `after` that fits the schedule."""
    after = (after or datetime.now()).replace(tzinfo=None)
    every = config.get("every", "day")
    if every in {"minutes", "hours"}:
        limit = 1440 if every == "minutes" else 168
        size = _whole(
            config.get("interval", 15),
            1,
            limit,
            f"Choose a whole number from 1 to {limit}.",
        )
        return after + timedelta(**{every: size})

    hour, minute = _clock(config.get("time", "08:00"))
    if every == "day":
        allowed = set(range(7))
    elif every == "week":
        allowed = {
            WEEKDAYS.index(day) for day in config.get("days") or [] if day in WEEKDAYS
        }
        if not allowed:
            raise ValueError("Choose at least one day of the week.")
    elif every == "month":
        wanted = _whole(
            config.get("day_of_month", 1), 1, 31, "Choose a day from 1 to 31."
        )
        year, month = after.year, after.month
        while True:
            day = min(wanted, calendar.monthrange(year, month)[1])
            moment = datetime(year, month, day, hour, minute)
            if moment > after:
                return moment
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    else:
        raise ValueError("Choose how often this should run.")

    moment = after.replace(hour=hour, minute=minute, second=0, microsecond=0)
    for _ in range(9):
        if moment > after and moment.weekday() in allowed:
            return moment
        moment += timedelta(days=1)
    raise ValueError("That schedule never comes round.")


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
