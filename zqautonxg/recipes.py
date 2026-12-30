# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""Ready-made automations, and matching plain words to one of them."""

from __future__ import annotations

import copy
import re
from typing import Any


def _step(step_id: str, kind: str, config: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"id": step_id, "type": kind, "config": config, **extra}


RECIPES: list[dict[str, Any]] = [
    {
        "id": "website-down",
        "name": "Tell me if my website stops working",
        "icon": "pulse",
        "for": "Anyone with a website or an online shop",
        "description": "Checks your site every 5 minutes. Tells you when it stops working, and again when it is back.",
        "ask": [{"step": "check", "field": "url", "label": "Your website address"}],
        "trigger": {"type": "schedule", "config": {"every": "minutes", "interval": 5, "catch_up": False}},
        "steps": [
            _step("check", "site_check", {"url": "", "slow_seconds": 10}, retries=1),
            _step("only", "decide", {"left": "{{check.changed}}", "rule": "yes"}),
            _step("tell", "notify", {"title": "Website check", "message": "{{check.message}}"}),
        ],
    },
    {
        "id": "expiry-dates",
        "name": "Warn me before things expire",
        "icon": "calendar",
        "for": "Licences, medical checks, contracts, visas",
        "description": "Every morning it looks through your spreadsheet and lists whatever is due in the next 30 days or already late.",
        "ask": [
            {"step": "sheet", "field": "file", "label": "Your spreadsheet"},
            {"step": "sheet", "field": "column", "label": "Column with the expiry date"},
            {"step": "sheet", "field": "value", "label": "How many days ahead"},
        ],
        "trigger": {"type": "schedule", "config": {"every": "day", "time": "08:00", "catch_up": True}},
        "steps": [
            _step("sheet", "spreadsheet", {"file": "", "rule": "due", "column": "Expiry date", "value": "30"}),
            _step("only", "decide", {"left": "{{sheet.count}}", "rule": "more", "right": "0"}),
            _step("tell", "notify", {"title": "{{sheet.count}} due soon or late", "message": "{{sheet.text}}"}),
        ],
    },
    {
        "id": "page-change",
        "name": "Tell me when a web page changes",
        "icon": "eye",
        "for": "Prices, tenders, job pages, notices",
        "description": "Looks at a page every few hours and shows you exactly what was added or removed.",
        "ask": [{"step": "watch", "field": "url", "label": "Address of the page"}],
        "trigger": {"type": "schedule", "config": {"every": "hours", "interval": 3, "catch_up": True}},
        "steps": [
            _step("watch", "page_watch", {"url": ""}, retries=2),
            _step("only", "decide", {"left": "{{watch.changed}}", "rule": "yes"}),
            _step("tell", "notify", {"title": "Changed: {{watch.title}}", "message": "{{watch.summary}}\n\n{{watch.url}}"}),
        ],
    },
    {
        "id": "add-up-files",
        "name": "Add up a spreadsheet as soon as it arrives",
        "icon": "table",
        "for": "Expenses, sales sheets, timesheets",
        "description": "Drop a spreadsheet on the Files page. It adds up a column and keeps the totals in a list.",
        "ask": [{"step": "sheet", "field": "add_up", "label": "Column to add up"}],
        "trigger": {"type": "new_file", "config": {"kind": "sheet"}},
        "steps": [
            _step("sheet", "spreadsheet", {"file": "{{trigger.file}}", "rule": "all", "add_up": "Amount"}),
            _step("keep", "save_to_list", {
                "list": "Spreadsheet totals", "what": "columns", "skip_repeats": False,
                "columns": [
                    {"name": "Date", "value": "{{today}}"},
                    {"name": "File", "value": "{{trigger.file}}"},
                    {"name": "Rows", "value": "{{sheet.count}}"},
                    {"name": "Total", "value": "{{sheet.total}}"},
                ],
            }),
            _step("tell", "notify", {
                "title": "{{trigger.file}}: total {{sheet.total}}",
                "message": "{{sheet.count}} rows. Average {{sheet.average}}, largest {{sheet.largest}}. Cells that were not numbers: {{sheet.not_numbers}}.",
            }),
        ],
    },
    {
        "id": "news-digest",
        "name": "Send me the news I care about",
        "icon": "news",
        "for": "Keeping up with a topic or a competitor",
        "description": "Every morning it reads a news feed and gives you only the new items about your words.",
        "ask": [
            {"step": "news", "field": "url", "label": "Address of the news feed"},
            {"step": "news", "field": "words", "label": "Words to look for"},
        ],
        "trigger": {"type": "schedule", "config": {"every": "day", "time": "07:30", "catch_up": True}},
        "steps": [
            _step("news", "news_feed", {"url": "", "words": "", "limit": 10}, retries=2),
            _step("only", "decide", {"left": "{{news.count}}", "rule": "more", "right": "0"}),
            _step("tell", "notify", {"title": "{{news.count}} new items", "message": "{{news.text}}"}),
        ],
    },
    {
        "id": "collect-enquiries",
        "name": "Collect enquiries in one list",
        "icon": "link",
        "for": "Website forms and other apps",
        "description": "Gives you a private link. Whatever a form sends to it is saved in a list, and you get a message.",
        "ask": [{"step": "keep", "field": "list", "label": "Name of the list"}],
        "trigger": {
            "type": "incoming",
            "config": {"example": [
                {"name": "name", "value": "Aisha"},
                {"name": "phone", "value": "9000 0000"},
                {"name": "message", "value": "Please call me about a quote"},
            ]},
        },
        "steps": [
            _step("keep", "save_to_list", {
                "list": "Enquiries", "what": "columns", "skip_repeats": False,
                "columns": [
                    {"name": "Date", "value": "{{today}}"},
                    {"name": "Name", "value": "{{trigger.data.name}}"},
                    {"name": "Phone", "value": "{{trigger.data.phone}}"},
                    {"name": "Message", "value": "{{trigger.data.message}}"},
                ],
            }),
            _step("tell", "notify", {"title": "New enquiry from {{trigger.data.name}}", "message": "{{trigger.data.message}}"}),
        ],
    },
    {
        "id": "reminder",
        "name": "Remind me regularly",
        "icon": "bell",
        "for": "Weekly reports, payments, calls",
        "description": "Puts a message in your inbox at the times you choose.",
        "ask": [{"step": "tell", "field": "title", "label": "What to remind you about"}],
        "trigger": {"type": "schedule", "config": {"every": "week", "days": ["sun"], "time": "09:00", "catch_up": True}},
        "steps": [_step("tell", "notify", {"title": "", "message": ""})],
    },
    {
        "id": "weekly-report",
        "name": "Make a weekly file from a saved list",
        "icon": "file",
        "for": "Handing a tidy file to someone else",
        "description": "Every Thursday it writes your saved list to a spreadsheet file and tells you that it is ready.",
        "ask": [{"step": "make", "field": "list", "label": "Which saved list"}],
        "trigger": {"type": "schedule", "config": {"every": "week", "days": ["thu"], "time": "15:00", "catch_up": True}},
        "steps": [
            _step("make", "make_file", {"name": "Report {{today}}", "format": "csv", "from": "list", "list": ""}),
            _step("tell", "notify", {"title": "Your weekly file is ready", "message": "{{make.file}} is on the Files page."}),
        ],
    },
]  # fmt: skip


def recipes() -> list[dict[str, Any]]:
    return copy.deepcopy(RECIPES)


def _recipe(recipe_id: str) -> dict[str, Any]:
    return copy.deepcopy(next(item for item in RECIPES if item["id"] == recipe_id))


DAYS = {
    "monday": "mon", "tuesday": "tue", "wednesday": "wed", "thursday": "thu",
    "friday": "fri", "saturday": "sat", "sunday": "sun",
}  # fmt: skip

SIGNS: list[tuple[str, str]] = [
    ("expiry-dates", r"expir|renew|\bdue\b|licen[cs]e|visa\b|valid until|runs? out"),
    ("website-down", r"\b(web)?site\b.*\b(down|up|work|slow|offline|stops?)|\b(down|offline)\b.*\b(web)?site\b|uptime|(?:www\.|https?://).*\b(?:down|working|offline)\b"),
    ("collect-enquiries", r"enquir|inquir|\bform\b|\bleads?\b|webhook|incoming"),
    ("news-digest", r"\bnews\b|\brss\b|\bfeed\b|headlines|articles?\b|blog"),
    ("weekly-report", r"\b(make|write|create|export)\b.*\b(file|csv|report)\b.*\blist\b|\blist\b.*\b(file|csv|report)\b"),
    ("page-change", r"\bpage\b|\bprices?\b|chang|tender|notice"),
    ("add-up-files", r"spreadsheet|excel|\bcsv\b|add up|\btotal|\bsum\b|expenses?\b|timesheet"),
    ("reminder", r"remind|remember|don'?t (let me )?forget|every|each"),
]  # fmt: skip


TOPIC_END = re.compile(r" (?:every|each|from|at|in the)\b|[.,]", re.I)


def _is_site_name(text: str) -> bool:
    parts = text.split(".")
    ending = parts[-1]
    return (
        len(parts) > 1
        and all(part.replace("-", "").isalnum() for part in parts)
        and len(ending) > 1
        and ending.isalpha()
    )


def _is_email(word: str) -> bool:
    name, _, site = word.partition("@")
    return bool(name) and _is_site_name(site)


def _is_link(word: str) -> bool:
    if word.lower().startswith(("http://", "https://")):
        return True
    return _is_site_name(word.split("/")[0])


def _time(text: str) -> str | None:
    match = re.search(r"\b(\d{1,2})(?::(\d{2}))? ?(am|pm)\b", text)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2) or 0)
        if 1 <= hour <= 12 and minute < 60:
            hour = hour % 12 + (12 if match.group(3) == "pm" else 0)
            return f"{hour:02d}:{minute:02d}"
    match = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", text)
    if match:
        return f"{int(match.group(1)):02d}:{match.group(2)}"
    for word, moment in (("noon", "12:00"), ("morning", "08:00"), ("evening", "18:00"), ("night", "21:00")):
        if word in text:
            return moment
    return None


def _schedule(text: str) -> dict[str, Any] | None:
    match = re.search(r"\bevery (?:(\d{1,4}) ?)?(minute|min|hour)s?\b", text)
    if match:
        unit = "hours" if match.group(2) == "hour" else "minutes"
        return {"every": unit, "interval": int(match.group(1) or 1)}
    at = _time(text)
    days = [code for word, code in DAYS.items() if re.search(rf"\b{word}s?\b", text)]
    if re.search(r"\bweekdays?\b|working days?", text):
        days = ["sun", "mon", "tue", "wed", "thu"]
    if days:
        return {"every": "week", "days": days, **({"time": at} if at else {})}
    match = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)\b", text)
    if re.search(r"\bmonth", text):
        day = int(match.group(1)) if match and 1 <= int(match.group(1)) <= 31 else 1
        return {"every": "month", "day_of_month": day, **({"time": at} if at else {})}
    if re.search(r"\bweek(ly)?\b", text):
        return {"every": "week", "days": ["sun"], **({"time": at} if at else {})}
    if at or re.search(r"\b(daily|every day|each day)\b", text):
        return {"every": "day", **({"time": at} if at else {})}
    return None


def suggest(text: str) -> dict[str, Any] | None:
    """Match plain words to a ready-made automation and fill in what they say.

    This is keyword matching on this computer. It does not use an AI service.
    """
    original = " ".join(text.split())
    lowered = original.lower()
    chosen = next((name for name, sign in SIGNS if re.search(sign, lowered)), None)
    if chosen is None:
        return None
    recipe = _recipe(chosen)
    understood: list[str] = []
    timing = _schedule(lowered)
    if timing and recipe["trigger"]["type"] == "schedule":
        keep = recipe["trigger"]["config"]
        recipe["trigger"]["config"] = {
            "time": keep.get("time", "08:00"),
            "catch_up": keep.get("catch_up", True),
            **timing,
        }
        understood.append("when")
    words = [word.strip(".,;:!?()<>\"'") for word in original.split()]
    email = next((word for word in words if _is_email(word)), None)
    link = next((word for word in words if _is_link(word)), None)
    if link:
        address = link if "://" in link else f"https://{link}"
        for step in recipe["steps"]:
            if "url" in step["config"]:
                step["config"]["url"] = address
                understood.append("website")
    if chosen == "expiry-dates":
        ahead = re.search(r"\b(\d{1,4}) ?(day|week|month)", lowered)
        if ahead:
            size = int(ahead.group(1)) * {"day": 1, "week": 7, "month": 30}[ahead.group(2)]
            recipe["steps"][0]["config"]["value"] = str(size)
            understood.append("how far ahead")
    if chosen == "news-digest":
        about = re.search(r"\babout (.+)", original, re.I)
        topic = TOPIC_END.split(about.group(1))[0].strip() if about else ""
        if topic:
            recipe["steps"][0]["config"]["words"] = topic
            understood.append("topic")
    if chosen == "reminder":
        what = re.sub(
            r"(?i)^(please )?remind me( (to|about|that|of)\b)?|"
            r"\b(every|each) (\d{1,4} ?)?(day|week|month|morning|evening|night|weekday|minute|hour|"
            + "|".join(DAYS)
            + r")s?\b|\bat \d{1,2}(:\d{2})? ?(am|pm)?\b|\bon the \d{1,2}(st|nd|rd|th)\b",
            " ",
            original,
        )
        what = " ".join(what.split()).strip(" .,")
        if what:
            recipe["steps"][0]["config"]["title"] = what[:1].upper() + what[1:]
            understood.append("what")
    if email:
        recipe["steps"][-1] = {
            "id": "tell",
            "type": "send_email",
            "config": {
                "to": email,
                "subject": recipe["steps"][-1]["config"].get("title", ""),
                "message": recipe["steps"][-1]["config"].get("message") or recipe["steps"][-1]["config"].get("title", ""),
            },
        }
        understood.append("who to email")
    recipe["understood"] = understood
    return recipe
