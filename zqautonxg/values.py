# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""Turning what people type into values: placeholders, numbers and dates."""

from __future__ import annotations

import ast
import json
import math
import operator
import re
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

PLACEHOLDER = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")


class FillError(ValueError):
    """A placeholder points at something that is not there."""


def lookup(path: str, context: dict[str, Any]) -> Any:
    """Read a dotted path such as 'step1.items.0.title'. Never runs code."""
    value: Any = context
    walked: list[str] = []
    for part in path.split("."):
        part = part.strip()
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, dict):
            wanted = part.casefold()
            match = next((key for key in value if str(key).casefold() == wanted), None)
            if match is None:
                where = ".".join(walked) or "this automation"
                raise FillError(f"There is no '{part}' in {where}.")
            value = value[match]
        elif isinstance(value, list) and re.fullmatch(r"-?\d+", part):
            try:
                value = value[int(part)]
            except IndexError as exc:
                raise FillError(
                    f"{'.'.join(walked)} has only {len(value)} items."
                ) from exc
        else:
            raise FillError(f"There is no '{part}' in {'.'.join(walked)}.")
        walked.append(part)
    return value


def show(value: Any) -> str:
    """Write any value the way a person would expect to read it."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.6f}".rstrip("0").rstrip(".") if value == value else ""
    if isinstance(value, (list, tuple)):
        return "\n".join(f"- {_show_item(item)}" for item in value)
    if isinstance(value, dict):
        return ", ".join(f"{key}: {show(item)}" for key, item in value.items())
    return str(value)


def _show_item(item: Any) -> str:
    if isinstance(item, dict) and item.get("title"):
        link = item.get("link")
        return f"{item['title']} ({link})" if link else str(item["title"])
    return show(item)


def _exact(value: Any) -> str:
    """Write a number with every digit it has, for use in a sum."""
    if isinstance(value, float) and math.isfinite(value):
        return format(Decimal(repr(value)), "f")
    return show(value)


def fill(text: str, context: dict[str, Any], write: Callable[[Any], str] = show) -> str:
    """Replace every {{placeholder}} in a text."""
    return PLACEHOLDER.sub(lambda match: write(lookup(match.group(1), context)), text)


def fill_sum(text: Any, context: dict[str, Any]) -> str:
    """Fill a sum without rounding the numbers that go into it."""
    return fill("" if text is None else str(text), context, _exact)


def fill_value(value: Any, context: dict[str, Any]) -> Any:
    """Fill a setting. A lone placeholder keeps its type, so lists stay lists."""
    if isinstance(value, str):
        alone = PLACEHOLDER.fullmatch(value.strip())
        return lookup(alone.group(1), context) if alone else fill(value, context)
    if isinstance(value, dict):
        return {key: fill_value(item, context) for key, item in value.items()}
    if isinstance(value, list):
        return [fill_value(item, context) for item in value]
    return value


def placeholders(value: Any) -> list[str]:
    """Every placeholder path used anywhere inside a setting."""
    if isinstance(value, str):
        return PLACEHOLDER.findall(value)
    if isinstance(value, dict):
        return [path for item in value.values() for path in placeholders(item)]
    if isinstance(value, list):
        return [path for item in value for path in placeholders(item)]
    return []


def to_number(value: Any) -> float | None:
    """Read a number from text such as 'OMR 1,284.500' or '(45)'."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace("٫", ".").replace("٬", "").replace("−", "-")
    negative = text.startswith("(") and text.endswith(")")
    found = re.findall(r"-?\s*\d[\d,\s]*(?:\.\d+)?|-?\.\d+", text)
    if len(found) != 1:
        return None
    try:
        number = float(re.sub(r"[,\s]", "", found[0]))
    except ValueError:
        return None
    return -abs(number) if negative else number


DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d/%m/%y",
    "%d %b %Y",
    "%d %B %Y",
    "%d-%b-%Y",
    "%d-%b-%y",
    "%b %d, %Y",
    "%B %d, %Y",
)


def to_date(value: Any) -> date | None:
    """Read a date. Where day and month are unclear, the day comes first."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    for pattern in DATE_FORMATS:
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    return None


_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def calculate(sum_text: str) -> float:
    """Work out simple arithmetic. Only numbers and + - * / % ( ) are accepted."""
    text = sum_text.replace("×", "*").replace("÷", "/").replace(",", "")
    if len(text) > 500:
        raise ValueError("That sum is too long.")

    def solve(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return solve(node.body)
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, (int, float))
            and not isinstance(node.value, bool)
        ):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
            return _OPERATORS[type(node.op)](solve(node.left), solve(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPERATORS:
            return _OPERATORS[type(node.op)](solve(node.operand))
        raise ValueError

    try:
        return solve(ast.parse(text.strip(), mode="eval"))
    except ZeroDivisionError as exc:
        raise ValueError("That sum divides by zero.") from exc
    except (SyntaxError, ValueError, RecursionError, MemoryError, OverflowError) as exc:
        raise ValueError(
            f"'{sum_text}' is not a sum I can work out. Use numbers with + - * / ( )."
        ) from exc


def shorten(value: Any, limit: int = 20_000) -> Any:
    """Keep stored results to a sensible size, and say when they were cut."""
    if isinstance(value, str) and len(value) > limit:
        return f"{value[:limit]}\n[cut here: {len(value) - limit} more characters]"
    if isinstance(value, dict):
        return {str(key): shorten(item, limit) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        kept = [shorten(item, limit) for item in value[:200]]
        if len(value) > 200:
            kept.append(f"[cut here: {len(value) - 200} more items]")
        return kept
    try:
        json.dumps(value)
    except (TypeError, ValueError):
        return str(value)
    return value
