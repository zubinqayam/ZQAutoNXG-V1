# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""Reading spreadsheets (.xlsx and .csv) without any extra software."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

MAX_FILE = 25 * 1024 * 1024
MAX_UNPACKED = 120 * 1024 * 1024
MAX_ROWS = 50_000
MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
DATE_IDS = {14, 15, 16, 17, 22, 27, 30, 36, 45, 46, 47, 50, 57}


class SheetError(ValueError):
    """A spreadsheet that cannot be read, in words for the user."""


def safe_xml(data: bytes) -> ElementTree.Element:
    """Parse XML from outside, refusing documents that define entities."""
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", data[:4096].replace(b"\x00", b""), re.I):
        raise ValueError("This file contains definitions that are not allowed.")
    return ElementTree.fromstring(data)  # noqa: S314 (entities are refused above)


def read_table(path: Path, sheet: str = "") -> list[dict[str, Any]]:
    """Return the rows of a spreadsheet as dictionaries keyed by column title."""
    if path.stat().st_size > MAX_FILE:
        raise SheetError("That file is over 25 MB, which is too large to read here.")
    kind = path.suffix.lower()
    if kind == ".xlsx":
        grid = _read_xlsx(path, sheet)
    elif kind in {".csv", ".tsv", ".txt"}:
        grid = _read_csv(path)
    elif kind == ".xls":
        raise SheetError("Old .xls files cannot be read. Save it as .xlsx in Excel.")
    else:
        raise SheetError("Choose an Excel (.xlsx) or CSV (.csv) file.")
    return _rows_from_grid(grid)


def _rows_from_grid(grid: list[list[Any]]) -> list[dict[str, Any]]:
    grid = [row for row in grid if any(str(cell).strip() for cell in row)]
    if not grid:
        raise SheetError("The spreadsheet is empty.")
    titles: list[str] = []
    for index, cell in enumerate(grid[0]):
        title = str(cell).strip() or f"Column {index + 1}"
        name, count = title, 2
        while name in titles:
            name, count = f"{title} ({count})", count + 1
        titles.append(name)
    rows = []
    for row in grid[1:]:
        padded = list(row) + [""] * (len(titles) - len(row))
        rows.append(dict(zip(titles, padded)))
    return rows


def _read_csv(path: Path) -> list[list[str]]:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
    try:
        dialect: Any = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    grid = []
    try:
        for row in csv.reader(io.StringIO(text, newline=""), dialect):
            grid.append(row)
            if len(grid) > MAX_ROWS:
                raise SheetError(f"That file has more than {MAX_ROWS:,} rows.")
    except csv.Error as exc:
        raise SheetError("That CSV file could not be read.") from exc
    return grid


def _member(book: zipfile.ZipFile, name: str) -> bytes | None:
    try:
        return book.read(name)
    except KeyError:
        return None


def _read_xlsx(path: Path, wanted: str) -> list[list[Any]]:
    try:
        with zipfile.ZipFile(path) as book:
            if sum(item.file_size for item in book.infolist()) > MAX_UNPACKED:
                raise SheetError("That spreadsheet is too large to read here.")
            return _read_book(book, wanted)
    except SheetError:
        raise
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError, ValueError) as exc:
        raise SheetError(
            "That Excel file could not be read. It may be damaged or have a password."
        ) from exc


def _read_book(book: zipfile.ZipFile, wanted: str) -> list[list[Any]]:
    workbook = safe_xml(book.read("xl/workbook.xml"))
    links = {
        item.get("Id"): item.get("Target", "")
        for item in safe_xml(book.read("xl/_rels/workbook.xml.rels"))
    }
    sheets = [
        (item.get("name", ""), links.get(item.get(f"{REL}id"), ""))
        for item in workbook.iter(f"{MAIN}sheet")
    ]
    if not sheets:
        raise SheetError("The spreadsheet has no sheets.")
    chosen = sheets[0]
    if wanted.strip():
        names = [name for name, _ in sheets]
        match = [item for item in sheets if item[0].casefold() == wanted.strip().casefold()]
        if not match:
            raise SheetError(
                f"There is no sheet called '{wanted}'. It has: {', '.join(names)}."
            )
        chosen = match[0]
    target = chosen[1]
    target = target.lstrip("/") if target.startswith("/") else f"xl/{target}"

    strings_data = _member(book, "xl/sharedStrings.xml")
    strings = []
    if strings_data:
        strings = [
            "".join(piece.text or "" for piece in item.iter(f"{MAIN}t"))
            for item in safe_xml(strings_data).iter(f"{MAIN}si")
        ]
    date_styles = _date_styles(_member(book, "xl/styles.xml"))
    props = workbook.find(f"{MAIN}workbookPr")
    since_1904 = props is not None and props.get("date1904") in {"1", "true"}

    grid: list[list[Any]] = []
    for row in safe_xml(book.read(target)).iter(f"{MAIN}row"):
        cells: list[Any] = []
        for cell in row.iter(f"{MAIN}c"):
            place = _column(cell.get("r", "")) if cell.get("r") else len(cells)
            if place > 2000:
                raise SheetError("That spreadsheet has too many columns.")
            cells.extend([""] * (place - len(cells)))
            cells.append(_cell(cell, strings, date_styles, since_1904))
        grid.append(cells)
        if len(grid) > MAX_ROWS:
            raise SheetError(f"That sheet has more than {MAX_ROWS:,} rows.")
    return grid


def _column(reference: str) -> int:
    number = 0
    for letter in re.match(r"[A-Z]*", reference.upper()).group():
        number = number * 26 + ord(letter) - 64
    return max(number - 1, 0)


def _date_styles(data: bytes | None) -> set[int]:
    if not data:
        return set()
    root = safe_xml(data)
    custom = set()
    for item in root.iter(f"{MAIN}numFmt"):
        code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", item.get("formatCode", ""))
        if re.search(r"[dy]", code, re.I):
            custom.add(int(item.get("numFmtId", "0")))
    formats = root.find(f"{MAIN}cellXfs")
    if formats is None:
        return set()
    return {
        index
        for index, item in enumerate(formats)
        if int(item.get("numFmtId", "0")) in DATE_IDS | custom
    }


def _cell(
    cell: ElementTree.Element, strings: list[str], dates: set[int], since_1904: bool
) -> Any:
    kind = cell.get("t", "n")
    if kind == "inlineStr":
        return "".join(piece.text or "" for piece in cell.iter(f"{MAIN}t"))
    value = cell.findtext(f"{MAIN}v")
    if value is None:
        return ""
    if kind == "s":
        return strings[int(value)]
    if kind == "b":
        return "yes" if value == "1" else "no"
    if kind in {"str", "e", "d"}:
        return value
    number = float(value)
    if int(cell.get("s", "0")) in dates:
        start = datetime(1904, 1, 1) if since_1904 else datetime(1899, 12, 30)
        moment = start + timedelta(days=number)
        if number == int(number):
            return moment.date().isoformat()
        return moment.isoformat(sep=" ", timespec="minutes")
    return int(number) if number == int(number) else number


def write_csv(rows: list[dict[str, Any]]) -> str:
    """Write rows as CSV that is safe to open in a spreadsheet program."""
    titles = list(dict.fromkeys(key for row in rows for key in row))
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow([_harmless(title) for title in titles])
    for row in rows:
        writer.writerow([_harmless(row.get(title, "")) for title in titles])
    return output.getvalue()


def _harmless(value: Any) -> Any:
    """Stop text that starts like a formula from running when Excel opens it."""
    if isinstance(value, str) and value[:1] in {"=", "+", "-", "@", "\t", "\r"}:
        try:
            float(value.replace(",", ""))
        except ValueError:
            return f"'{value}"
    return value
