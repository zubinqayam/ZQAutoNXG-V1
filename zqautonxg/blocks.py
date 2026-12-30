# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""The building blocks of an automation: what starts it and what it can do.

Every block here does real work. A block's settings are filled with the results
of earlier steps before it runs, and what it returns is what later steps can use.
"""

from __future__ import annotations

import difflib
import json
import re
import smtplib
import ssl
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from zqautonxg import net, sheets, values
from zqautonxg.config import Settings
from zqautonxg.storage import Storage


# The settings that say what a step looks at.
WATCHED = ("url", "start", "end", "only")


class StepError(Exception):
    """A step that could not do its job. The text is shown to the user."""

    def __init__(self, message: str, *, retry: bool = True) -> None:
        super().__init__(message)
        self.retry = retry


class StopHere(Exception):
    """A step decided that there is nothing more to do. Not a failure."""


@dataclass
class StepContext:
    """What a running step may use."""

    storage: Storage
    settings: Settings
    workflow_id: str
    workflow_name: str
    run_id: str
    step_id: str
    # What the step looks at. What it remembers counts only while this is the same.
    about: str
    practice: bool
    cancelled: threading.Event
    # Kept until the whole run is over, so that a later failure does not make the
    # next run believe that a change was already reported.
    pending_memory: dict[str, Any]

    @property
    def allow_private(self) -> bool:
        return bool(self.storage.get_setting("allow_private_network", False))

    def recall(self) -> Any:
        saved = self.storage.recall(self.workflow_id, self.step_id)
        # Version 7.0.0 saved the bare value. That counts as nothing remembered yet.
        if not isinstance(saved, dict) or saved.get("about") != self.about:
            return None
        return saved.get("value")

    def remember(self, value: Any) -> None:
        if not self.practice:
            self.pending_memory[self.step_id] = {"about": self.about, "value": value}

    def fetch(self, url: str, **options: Any) -> net.WebResponse:
        try:
            return net.fetch(url, allow_private=self.allow_private, **options)
        except net.BlockedAddressError as exc:
            raise StepError(str(exc), retry=False) from exc
        except net.WebError as exc:
            raise StepError(str(exc)) from exc


@dataclass
class Field:
    key: str
    label: str
    kind: str = "text"
    required: bool = False
    help: str = ""
    placeholder: str = ""
    options: list[tuple[str, str]] | None = None
    default: Any = None
    show_if: dict[str, list[str]] | None = None
    secret: bool = False
    more: bool = False

    def as_dict(self) -> dict[str, Any]:
        data = {key: value for key, value in self.__dict__.items() if value}
        if self.options:
            data["options"] = [{"value": a, "label": b} for a, b in self.options]
        if self.default is not None:
            data["default"] = self.default
        return data

    def applies(self, config: dict[str, Any], fields: list[Field]) -> bool:
        if not self.show_if:
            return True
        defaults = {item.key: item.default for item in fields}
        return all(
            str(config.get(key, defaults.get(key))) in wanted
            for key, wanted in self.show_if.items()
        )


@dataclass
class Block:
    type: str
    name: str
    icon: str
    group: str
    says: str
    fields: list[Field] = field(default_factory=list)
    outputs: list[tuple[str, str]] = field(default_factory=list)
    run: Callable[[StepContext, dict[str, Any]], dict[str, Any]] | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "name": self.name,
            "icon": self.icon,
            "group": self.group,
            "says": self.says,
            "fields": [item.as_dict() for item in self.fields],
            "outputs": [{"key": key, "label": label} for key, label in self.outputs],
        }


# Reading pages ---------------------------------------------------------------


class _PageText(HTMLParser):
    """Keeps the title and the words of a page, and drops everything else."""

    HIDDEN = {"script", "style", "noscript", "template", "svg", "head"}
    BREAKS = {
        "p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
        "section", "article", "header", "footer", "table", "ul", "ol", "option",
    }  # fmt: skip

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title, self._parts, self._hidden, self._in_title = "", [], 0, False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title" and not self.title:
            self._in_title = True
        if tag in self.HIDDEN:
            self._hidden += 1
        if tag in self.BREAKS:
            self._parts.append("\n")
        if tag == "body":
            self._hidden = 0

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        if tag in self.HIDDEN and self._hidden:
            self._hidden -= 1
        if tag in self.BREAKS:
            self._parts.append("\n")
        elif tag in {"td", "th"}:
            self._parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif not self._hidden:
            self._parts.append(data)

    @property
    def text(self) -> str:
        lines = (re.sub(r"\s+", " ", line).strip() for line in "".join(self._parts).split("\n"))
        return "\n".join(line for line in lines if line)


def page_text(response: net.WebResponse) -> tuple[str, str]:
    kind = response.headers.get("content-type", "").lower()
    if "html" in kind or response.text.lstrip()[:1] == "<":
        page = _PageText()
        page.feed(response.text)
        page.close()
        return re.sub(r"\s+", " ", page.title).strip(), page.text
    if kind and not re.search(r"text|json|xml|javascript", kind):
        raise StepError(
            "That address is a file, not a page with words to read.", retry=False
        )
    return "", response.text.strip()


def _good(response: net.WebResponse) -> net.WebResponse:
    if response.status in {401, 403}:
        raise StepError(
            f"The website refused to show this page (code {response.status}). "
            "It may need a sign-in.",
            retry=False,
        )
    if response.status == 404:
        raise StepError("That page was not found (code 404).", retry=False)
    if not response.ok:
        raise StepError(f"The website answered with an error (code {response.status}).")
    return response


def _between(text: str, start: str, end: str) -> str:
    if start:
        place = text.casefold().find(start.casefold())
        if place < 0:
            raise StepError(f"The words '{start}' were not found on the page.")
        text = text[place + len(start) :]
    if end:
        place = text.casefold().find(end.casefold())
        if place < 0:
            raise StepError(f"The words '{end}' were not found after that.")
        text = text[:place]
    return text.strip()


def run_web_page(ctx: StepContext, config: dict[str, Any]) -> dict[str, Any]:
    response = _good(ctx.fetch(config["url"]))
    title, text = page_text(response)
    start, end = config.get("start") or "", config.get("end") or ""
    picked = _between(text, start, end) if start or end else ""
    return {
        "title": title or response.url,
        "text": text,
        "picked": picked,
        "number": values.to_number(picked) if picked else None,
        "url": response.url,
    }


def run_site_check(ctx: StepContext, config: dict[str, Any]) -> dict[str, Any]:
    slow_ms = int(float(config.get("slow_seconds") or 10) * 1000)
    status, elapsed, reason = 0, 0, ""
    try:
        response = ctx.fetch(config["url"], timeout=max(slow_ms / 1000 + 5, 15))
        status, elapsed = response.status, response.elapsed_ms
        if response.status >= 400:
            reason = f"it answered with error code {response.status}"
        elif config.get("must_contain"):
            _, text = page_text(response)
            if str(config["must_contain"]).casefold() not in text.casefold():
                reason = f"the words '{config['must_contain']}' are missing"
        if not reason and elapsed > slow_ms:
            reason = f"it took {elapsed / 1000:.1f} seconds to answer"
    except StepError as exc:
        if not exc.retry:
            raise
        reason = str(exc).rstrip(".")
        reason = reason[:1].lower() + reason[1:]
    working = not reason
    before = ctx.recall()
    was_working = before["working"] if before else True
    ctx.remember({"working": working})
    message = (
        f"{config['url']} is working. It answered in {elapsed / 1000:.1f} seconds."
        if working
        else f"{config['url']} has a problem: {reason}."
    )
    return {
        "working": working,
        "changed": working != was_working,
        "message": message,
        "status": status,
        "seconds": round(elapsed / 1000, 2),
    }


def run_page_watch(ctx: StepContext, config: dict[str, Any]) -> dict[str, Any]:
    response = _good(ctx.fetch(config["url"]))
    title, text = page_text(response)
    start, end = config.get("start") or "", config.get("end") or ""
    if start or end:
        text = _between(text, start, end)
    lines = text.splitlines()
    if config.get("only"):
        wanted = str(config["only"]).casefold()
        lines = [line for line in lines if wanted in line.casefold()]
    before = ctx.recall()
    ctx.remember({"lines": lines[:5000]})
    added: list[str] = []
    removed: list[str] = []
    if before is not None:
        for line in difflib.ndiff(before["lines"], lines[:5000]):
            if line.startswith("+ "):
                added.append(line[2:])
            elif line.startswith("- "):
                removed.append(line[2:])
    changed = bool(added or removed)
    if before is None:
        summary = "First look. The page is saved, and the next run compares with it."
    elif changed:
        parts = []
        if added:
            parts.append("New:\n" + "\n".join(added[:20]))
        if removed:
            parts.append("Gone:\n" + "\n".join(removed[:20]))
        summary = "\n\n".join(parts)
    else:
        summary = "Nothing has changed since the last check."
    return {
        "changed": changed,
        "summary": summary,
        "title": title or response.url,
        "url": response.url,
        "text": "\n".join(lines),
    }


def _feed_items(root: ElementTree.Element) -> list[dict[str, str]]:
    def local(tag: str) -> str:
        return tag.rsplit("}", 1)[-1].lower()

    found = []
    for entry in root.iter():
        if local(entry.tag) not in {"item", "entry"}:
            continue
        data = {"title": "", "link": "", "date": "", "id": "", "summary": ""}
        for child in entry:
            name, text = local(child.tag), "".join(child.itertext()).strip()
            if name == "title":
                data["title"] = re.sub(r"\s+", " ", text)
            elif name == "link":
                if child.get("rel", "alternate") == "alternate":
                    data["link"] = child.get("href") or text or data["link"]
            elif name in {"guid", "id"}:
                data["id"] = text
            elif name in {"pubdate", "published", "updated", "date"}:
                data["date"] = data["date"] or text
            elif name in {"description", "summary", "content"} and not data["summary"]:
                page = _PageText()
                page.feed(text)
                page.close()
                data["summary"] = page.text[:500]
        data["id"] = data["id"] or data["link"] or data["title"]
        if data["title"] or data["link"]:
            found.append(data)
    return found


def run_news_feed(ctx: StepContext, config: dict[str, Any]) -> dict[str, Any]:
    response = _good(ctx.fetch(config["url"]))
    try:
        items = _feed_items(sheets.safe_xml(response.body))
    except (ElementTree.ParseError, ValueError) as exc:
        raise StepError(
            "That address is not a news feed. Feeds are often called RSS or Atom, "
            "and their address usually ends in /feed or /rss.",
            retry=False,
        ) from exc
    seen = list(ctx.recall() or [])
    known = set(seen)
    fresh = [item for item in items if item["id"] not in known]
    ctx.remember((seen + [item["id"] for item in fresh])[-3000:])
    words = [
        word.strip().casefold()
        for word in str(config.get("words") or "").split(",")
        if word.strip()
    ]
    if words:
        fresh = [
            item
            for item in fresh
            if any(word in f"{item['title']} {item['summary']}".casefold() for word in words)
        ]
    limit = int(config.get("limit") or 10)
    chosen = [
        {key: item[key] for key in ("title", "link", "date", "summary")}
        for item in fresh[:limit]
    ]
    return {
        "count": len(chosen),
        "items": chosen,
        "text": values.show(chosen),
        "first_title": chosen[0]["title"] if chosen else "",
    }


def run_web_request(ctx: StepContext, config: dict[str, Any]) -> dict[str, Any]:
    method = config.get("method") or "GET"
    headers = {
        str(item["name"]).strip(): str(item["value"])
        for item in config.get("headers") or []
        if str(item.get("name", "")).strip()
    }
    if any(re.search(r"[\r\n]", f"{key}{value}") for key, value in headers.items()):
        raise StepError("Extra details cannot contain line breaks.", retry=False)
    body = None
    if method != "GET":
        text = config.get("body")
        if isinstance(text, (dict, list)):
            text = json.dumps(text)
        body = str(text or "").encode()
        headers.setdefault("Content-Type", "application/json")
        if ctx.practice:
            return {
                "would": f"Send this to {config['url']}:\n{body.decode()}",
                "status": None,
                "data": None,
                "text": "",
            }
    response = ctx.fetch(config["url"], method=method, headers=headers, body=body)
    if response.status >= 400:
        raise StepError(
            f"The service answered with an error (code {response.status}): "
            f"{response.text[:300]}",
            retry=response.status >= 500 or response.status == 429,
        )
    try:
        data = response.json()
    except net.WebError:
        data = None
    return {"status": response.status, "data": data, "text": response.text}


# Working with information ------------------------------------------------------


def file_path(folder: Path, name: str) -> Path:
    """A file inside the app's own files folder, and nowhere else."""
    name = str(name or "").strip()
    path = folder / name
    if (
        not name
        or name.startswith(".")
        or re.search(r'[\\/:*?"<>|\x00-\x1f]', name)
        or path.resolve().parent != folder.resolve()
    ):
        raise StepError(f"'{name}' is not a usable file name.", retry=False)
    return path


def _row_matches(cell: Any, rule: str, wanted: str) -> bool:
    text = str(cell).strip()
    if rule in {"more", "less"}:
        left, right = values.to_number(cell), values.to_number(wanted)
        if right is None:
            raise StepError(f"'{wanted}' is not a number to compare with.", retry=False)
        if left is None:
            return False
        return left > right if rule == "more" else left < right
    if rule in {"due", "past"}:
        moment = values.to_date(cell)
        if moment is None:
            return False
        if rule == "past":
            return moment < date.today()
        days = values.to_number(wanted)
        if days is None:
            raise StepError("Enter how many days ahead to look.", retry=False)
        return moment <= date.today() + timedelta(days=int(days))
    return _compare(text, rule, wanted)


def run_spreadsheet(ctx: StepContext, config: dict[str, Any]) -> dict[str, Any]:
    path = file_path(ctx.settings.files_dir, config["file"])
    if not path.is_file():
        raise StepError(
            f"There is no file called '{path.name}' in your files.", retry=False
        )
    try:
        rows = sheets.read_table(path, str(config.get("sheet") or ""))
    except sheets.SheetError as exc:
        raise StepError(str(exc), retry=False) from exc
    titles = list(rows[0]) if rows else []

    def column(name: str) -> str:
        match = [item for item in titles if item.casefold() == name.strip().casefold()]
        if not match:
            raise StepError(
                f"There is no column called '{name}'. This file has: {', '.join(titles)}.",
                retry=False,
            )
        return match[0]

    chosen = rows
    rule = config.get("rule") or "all"
    if rule != "all" and rows:
        title = column(str(config.get("column") or ""))
        wanted = values.show(config.get("value"))
        chosen = [row for row in rows if _row_matches(row[title], rule, wanted)]
    result: dict[str, Any] = {
        "count": len(chosen),
        "all_rows": len(rows),
        "rows": chosen,
        "text": values.show(chosen[:50])
        + (f"\n(and {len(chosen) - 50} more)" if len(chosen) > 50 else ""),
        "total": None,
        "average": None,
        "smallest": None,
        "largest": None,
        "not_numbers": None,
    }
    if config.get("add_up") and rows:
        title = column(str(config["add_up"]))
        cells = [row[title] for row in chosen if str(row[title]).strip()]
        numbers = [values.to_number(cell) for cell in cells]
        good = [number for number in numbers if number is not None]
        result["not_numbers"] = len(numbers) - len(good)
        result["total"] = round(sum(good), 6)
        if good:
            result["average"] = round(sum(good) / len(good), 6)
            result["smallest"], result["largest"] = min(good), max(good)
    return result


def _compare(left: Any, rule: str, right: Any) -> bool:
    left_text = values.show(left).strip()
    right_text = values.show(right).strip()
    if rule == "yes":
        return left_text.casefold() in {"yes", "true", "1"}
    if rule == "no":
        return left_text.casefold() in {"no", "false", "0", ""}
    if rule == "empty":
        return not left_text
    if rule == "not_empty":
        return bool(left_text)
    if rule in {"more", "less"}:
        first, second = values.to_number(left), values.to_number(right)
        if first is None or second is None:
            bad = left_text if first is None else right_text
            raise StepError(f"'{bad}' is not a number, so it cannot be compared.", retry=False)
        return first > second if rule == "more" else first < second
    if rule == "contains":
        return right_text.casefold() in left_text.casefold()
    if rule == "not_contains":
        return right_text.casefold() not in left_text.casefold()
    same = left_text.casefold() == right_text.casefold()
    if not same:
        first, second = values.to_number(left), values.to_number(right)
        same = (
            first is not None
            and first == second
            and re.fullmatch(r"[-\d.,\s]+", left_text) is not None
            and re.fullmatch(r"[-\d.,\s]+", right_text) is not None
        )
    if rule == "is":
        return same
    if rule == "is_not":
        return not same
    raise StepError("Choose how to compare.", retry=False)


COMPARISONS = [
    ("yes", "is yes"),
    ("no", "is no"),
    ("is", "is exactly"),
    ("is_not", "is not"),
    ("contains", "contains"),
    ("not_contains", "does not contain"),
    ("more", "is more than"),
    ("less", "is less than"),
    ("empty", "is empty"),
    ("not_empty", "is not empty"),
]


DENIED = {
    "is": "is not", "is_not": "is", "contains": "does not contain",
    "not_contains": "contains", "more": "is not more than", "less": "is not less than",
    "empty": "is not empty", "not_empty": "is empty",
}  # fmt: skip


def run_decide(ctx: StepContext, config: dict[str, Any]) -> dict[str, Any]:
    left, rule = config.get("left"), config.get("rule") or "yes"
    right = config.get("right")
    good = _compare(left, rule, right)

    def quoted(value: Any) -> str:
        text = values.show(value).replace("\n", " ").strip()
        if re.fullmatch(r"-?[\d.,]+", text):
            return text
        return f"'{text if len(text) < 80 else text[:77] + '...'}'" if text else "it"

    if rule in {"yes", "no"}:
        reason = f"the answer was {'yes' if good == (rule == 'yes') else 'no'}"
    else:
        words = dict(COMPARISONS)[rule] if good else DENIED[rule]
        tail = "" if rule in {"empty", "not_empty"} else f" {quoted(right)}"
        reason = f"{quoted(left)} {words}{tail}"
    if good:
        return {"answer": f"It carried on, because {reason}."}
    if ctx.practice:
        return {
            "would": f"Stop here, because {reason}. This practice run carries on "
            "so that you can see the other steps."
        }
    raise StopHere(f"Nothing more to do, because {reason}.")


def run_calculate(ctx: StepContext, config: dict[str, Any]) -> dict[str, Any]:
    try:
        result = values.calculate(str(config["sum"]))
    except ValueError as exc:
        raise StepError(str(exc), retry=False) from exc
    places = int(config.get("decimals") or 0)
    return {"result": round(result, places), "text": f"{result:,.{places}f}"}


def run_write_text(ctx: StepContext, config: dict[str, Any]) -> dict[str, Any]:
    return {"text": values.show(config["text"])}


def run_wait(ctx: StepContext, config: dict[str, Any]) -> dict[str, Any]:
    seconds = float(config.get("amount") or 1)
    seconds *= 60 if config.get("unit") == "minutes" else 1
    if not 0 < seconds <= 3600:
        raise StepError("Choose a wait of up to 60 minutes.", retry=False)
    if ctx.practice:
        return {"would": f"Wait {seconds:g} seconds."}
    ctx.cancelled.wait(seconds)
    return {"waited": seconds}


# Results -----------------------------------------------------------------------


def run_notify(ctx: StepContext, config: dict[str, Any]) -> dict[str, Any]:
    title = values.show(config["title"]).strip()[:200]
    message = values.show(config.get("message")).strip()
    if ctx.practice:
        return {"would": f"Show you this message:\n{title}\n{message}".strip()}
    ctx.storage.add_inbox(title, message, ctx.workflow_id, ctx.run_id)
    return {"title": title, "message": message}


def _addresses(text: str) -> list[str]:
    found = [part.strip() for part in re.split(r"[,;\n]", text) if part.strip()]
    for address in found:
        if not re.fullmatch(r"[^@\s<>\"]+@[^@\s<>\"]+\.[^@\s<>\"]+", address):
            raise StepError(f"'{address}' is not a full email address.", retry=False)
    if not found:
        raise StepError("Enter who should get the email.", retry=False)
    if len(found) > 20:
        raise StepError("One email can go to 20 people at most.", retry=False)
    return found


def send_email(
    account: dict[str, Any],
    recipients: list[str],
    subject: str,
    text: str,
    attachment: Path | None = None,
) -> None:
    """Send one message through the user's own mail account."""
    message = EmailMessage()
    sender = account.get("address") or account.get("user") or ""
    message["From"] = formataddr((account.get("name") or "", parseaddr(sender)[1]))
    message["To"] = ", ".join(recipients)
    message["Subject"] = re.sub(r"[\r\n]+", " ", subject)
    message.set_content(text)
    if attachment is not None:
        message.add_attachment(
            attachment.read_bytes(),
            maintype="application",
            subtype="octet-stream",
            filename=attachment.name,
        )
    host, port = account["host"], int(account.get("port") or 587)
    security = account.get("security") or "starttls"
    context = ssl.create_default_context()
    try:
        if security == "tls":
            server: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=30, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=30)
        with server:
            if security == "starttls":
                server.starttls(context=context)
            elif security == "none" and host not in {"localhost", "127.0.0.1"}:
                raise StepError(
                    "Mail can only be sent without encryption on this computer.",
                    retry=False,
                )
            if account.get("password"):
                server.login(account.get("user") or sender, account["password"])
            server.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        raise StepError(
            "Your mail service did not accept the user name or password. Many "
            "services need an 'app password' made for this purpose.",
            retry=False,
        ) from exc
    except smtplib.SMTPRecipientsRefused as exc:
        raise StepError("Your mail service refused that recipient.", retry=False) from exc
    except smtplib.SMTPException as exc:
        raise StepError(f"Your mail service refused the message: {exc}") from exc
    except OSError as exc:
        raise StepError("Could not reach your mail service. Check its address.") from exc


def run_send_email(ctx: StepContext, config: dict[str, Any]) -> dict[str, Any]:
    recipients = _addresses(values.show(config["to"]))
    subject = values.show(config["subject"])
    text = values.show(config["message"])
    attachment = None
    if config.get("attach"):
        attachment = file_path(ctx.settings.files_dir, values.show(config["attach"]))
    if ctx.practice:
        return {"would": f"Email {', '.join(recipients)}\nSubject: {subject}\n\n{text}"}
    if attachment is not None and not attachment.is_file():
        raise StepError(f"There is no file called '{attachment.name}'.", retry=False)
    account = ctx.storage.get_setting("email")
    if not account or not account.get("host"):
        raise StepError("Set up your email in Settings first.", retry=False)
    send_email(account, recipients, subject, text, attachment)
    return {"sent_to": ", ".join(recipients), "subject": subject}


def run_chat_message(ctx: StepContext, config: dict[str, Any]) -> dict[str, Any]:
    text = values.show(config["message"])
    if ctx.practice:
        return {"would": f"Post this to your channel:\n{text}"}
    if not str(config["link"]).startswith("https://") and not ctx.allow_private:
        raise StepError("The channel link must start with https://", retry=False)
    key = "content" if config.get("app") == "discord" else "text"
    response = ctx.fetch(
        config["link"],
        method="POST",
        headers={"Content-Type": "application/json"},
        body=json.dumps({key: text[:1900] if key == "content" else text}).encode(),
    )
    if response.status >= 400:
        raise StepError(
            f"The chat service refused the message (code {response.status}).",
            retry=response.status >= 500 or response.status == 429,
        )
    return {"posted": text}


def run_save_to_list(ctx: StepContext, config: dict[str, Any]) -> dict[str, Any]:
    name = values.show(config["list"]).strip()[:80]
    if not name:
        raise StepError("Give the list a name.", retry=False)
    if config.get("what") == "rows":
        rows = config.get("rows")
        if not isinstance(rows, list):
            raise StepError("Choose a list of rows or items to save.", retry=False)
        rows = [row if isinstance(row, dict) else {"value": row} for row in rows]
    else:
        rows = [
            {
                str(item["name"]).strip(): item.get("value")
                for item in config.get("columns") or []
                if str(item.get("name", "")).strip()
            }
        ]
        if not rows[0]:
            raise StepError("Add at least one column to save.", retry=False)
    if config.get("skip_repeats", True):
        have = {
            json.dumps(item["data"], sort_keys=True, default=str)
            for item in ctx.storage.list_records(name)
        }
        fresh = []
        for row in rows:
            mark = json.dumps(json.loads(json.dumps(row, default=str)), sort_keys=True)
            if mark not in have:
                have.add(mark)
                fresh.append(row)
        rows = fresh
    if ctx.practice:
        return {
            "would": f"Add {len(rows)} new row(s) to '{name}':\n{values.show(rows[:5])}",
            "added": len(rows),
        }
    if rows:
        ctx.storage.add_records(name, rows, ctx.run_id)
    return {"added": len(rows), "list": name, "size": ctx.storage.count_records(name)}


def run_make_file(ctx: StepContext, config: dict[str, Any]) -> dict[str, Any]:
    kind = config.get("format") or "txt"
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", values.show(config["name"])).strip(" .")
    if name.lower().endswith(f".{kind}"):
        name = name[: -len(kind) - 1]
    path = file_path(ctx.settings.files_dir, f"{name[:120]}.{kind}")
    if kind == "csv":
        source = config.get("rows")
        if config.get("from") != "step":
            wanted = values.show(config.get("list"))
            source = [
                {"Saved on": item["timestamp"][:10], **item["data"]}
                for item in reversed(ctx.storage.list_records(wanted))
            ]
            if not source:
                raise StepError(f"The list '{wanted}' is empty.", retry=False)
        if not isinstance(source, list):
            raise StepError("Choose a list of rows to put in the file.", retry=False)
        rows = [row if isinstance(row, dict) else {"value": row} for row in source]
        content = "\ufeff" + sheets.write_csv(rows)
    else:
        content = values.show(config.get("content"))
    if ctx.practice:
        return {"would": f"Make the file '{path.name}'.", "file": path.name}
    path.write_text(content, encoding="utf-8", newline="")
    own = ctx.storage.get_setting("_own_files", {})
    own[path.name] = path.stat().st_mtime_ns
    ctx.storage.set_setting("_own_files", dict(list(own.items())[-500:]))
    return {"file": path.name, "size": path.stat().st_size}


# The catalogue -----------------------------------------------------------------

URL = "https://example.com"
BETWEEN = [
    Field("start", "Start after these words", more=True, help="Leave empty to use the whole page."),
    Field("end", "Stop before these words", more=True),
]

STEPS: dict[str, Block] = {
    block.type: block
    for block in [
        Block(
            "site_check", "Check that a website works", "pulse", "Look something up",
            "Opens the address and tells you if it is up, slow or down.",
            [
                Field("url", "Website address", "url", True, placeholder=URL),
                Field("must_contain", "Words that should be on the page", more=True,
                      help="If they are missing, it counts as a problem."),
                Field("slow_seconds", "Count it as slow after (seconds)", "number", default=10, more=True),
            ],
            [("message", "What was found"), ("working", "Is it working?"),
             ("changed", "Did that change since last time?"), ("seconds", "Seconds to answer"),
             ("status", "Answer code")],
            run_site_check,
        ),
        Block(
            "page_watch", "Notice when a web page changes", "eye", "Look something up",
            "Remembers the page and shows what was added or removed since the last run.",
            [
                Field("url", "Web page address", "url", True, placeholder=URL),
                Field("only", "Only lines with this word", more=True,
                      help="For example a product name or the word 'price'."),
                *BETWEEN,
            ],
            [("summary", "What changed"), ("changed", "Did it change?"), ("title", "Page title"),
             ("url", "Page address"), ("text", "All the words on the page")],
            run_page_watch,
        ),
        Block(
            "news_feed", "Read new items from a news feed", "news", "Look something up",
            "Brings only the items it has not shown you before.",
            [
                Field("url", "Feed address", "url", True, placeholder=f"{URL}/feed",
                      help="News sites and blogs often call this RSS."),
                Field("words", "Only items about these words", placeholder="health, Oman",
                      help="Separate words with commas. Leave empty for everything."),
                Field("limit", "At most this many items", "number", default=10, more=True),
            ],
            [("text", "The items as a list"), ("count", "How many new items"),
             ("first_title", "Title of the first item"), ("items", "The items, for saving to a list")],
            run_news_feed,
        ),
        Block(
            "web_page", "Read a web page", "page", "Look something up",
            "Copies the words from a page, or one piece of it such as a price.",
            [Field("url", "Web page address", "url", True, placeholder=URL), *BETWEEN],
            [("title", "Page title"), ("text", "All the words on the page"),
             ("picked", "The piece you picked out"), ("number", "That piece as a number"),
             ("url", "Page address")],
            run_web_page,
        ),
        Block(
            "spreadsheet", "Read a spreadsheet", "table", "Look something up",
            "Finds rows in an Excel or CSV file and adds up a column.",
            [
                Field("file", "File", "file", True, help="Files that you add are kept on the Files page."),
                Field("rule", "Which rows", "choice", default="all", options=[
                    ("all", "All rows"), ("due", "Date is due within some days, or has passed"),
                    ("past", "Date has already passed"), ("contains", "Column contains"),
                    ("is", "Column is exactly"), ("is_not", "Column is not"),
                    ("more", "Column is more than"), ("less", "Column is less than"),
                    ("empty", "Column is empty"), ("not_empty", "Column is not empty")]),
                Field("column", "Column to look at", required=True, placeholder="Expiry date",
                      show_if={"rule": ["due", "past", "contains", "is", "is_not", "more", "less",
                                        "empty", "not_empty"]}),
                Field("value", "Compare with", required=True, placeholder="30",
                      help="For dates, the number of days ahead to look.",
                      show_if={"rule": ["due", "contains", "is", "is_not", "more", "less"]}),
                Field("add_up", "Column to add up", placeholder="Amount"),
                Field("sheet", "Sheet name", more=True, help="Leave empty for the first sheet."),
            ],
            [("text", "The rows as a list"), ("count", "How many rows were found"),
             ("total", "Total"), ("average", "Average"), ("smallest", "Smallest"),
             ("largest", "Largest"), ("all_rows", "Rows in the file"),
             ("not_numbers", "Cells that were not numbers"), ("rows", "The rows, for saving or a file")],
            run_spreadsheet,
        ),
        Block(
            "web_request", "Talk to another service", "plug", "Look something up",
            "For services with a web address for data (an API).",
            [
                Field("method", "What to do", "choice", default="GET", options=[
                    ("GET", "Get data"), ("POST", "Send data"), ("PUT", "Replace data"),
                    ("PATCH", "Change data"), ("DELETE", "Delete data")]),
                Field("url", "Service address", "url", True, placeholder="https://api.example.com/items"),
                Field("body", "Data to send (JSON)", "longtext",
                      show_if={"method": ["POST", "PUT", "PATCH", "DELETE"]}),
                Field("headers", "Extra details (headers)", "pairs", secret=True, more=True),
            ],
            [("data", "The data"), ("text", "The answer as text"), ("status", "Answer code")],
            run_web_request,
        ),
        Block(
            "decide", "Carry on only if", "fork", "Decide and work out",
            "Stops quietly when there is nothing to tell you.",
            [
                Field("left", "Look at", "value", True),
                Field("rule", "It", "choice", default="yes", options=COMPARISONS),
                Field("right", "This", show_if={"rule": ["is", "is_not", "contains", "not_contains",
                                                         "more", "less"]}, required=True),
            ],
            [("answer", "What it decided")],
            run_decide,
        ),
        Block(
            "calculate", "Do a sum", "sum", "Decide and work out",
            "Works out a sum, such as adding 5% VAT.",
            [
                Field("sum", "The sum", "sum", True, placeholder="100 * 1.05"),
                Field("decimals", "Decimal places", "number", default=3),
            ],
            [("result", "The result"), ("text", "The result, neatly written")],
            run_calculate,
        ),
        Block(
            "write_text", "Write a text", "pen", "Decide and work out",
            "Puts results into your own words, to use in later steps.",
            [Field("text", "Text", "longtext", True)],
            [("text", "The text")],
            run_write_text,
        ),
        Block(
            "wait", "Wait", "clock", "Decide and work out", "Pauses before the next step.",
            [
                Field("amount", "How long", "number", True, default=5),
                Field("unit", "Unit", "choice", default="seconds",
                      options=[("seconds", "seconds"), ("minutes", "minutes")]),
            ],
            [], run_wait,
        ),
        Block(
            "notify", "Show me a message", "bell", "Tell someone or save it",
            "Puts a message in your inbox here.",
            [
                Field("title", "Title", required=True),
                Field("message", "Message", "longtext"),
            ],
            [("title", "Title"), ("message", "Message")],
            run_notify,
        ),
        Block(
            "send_email", "Send an email", "mail", "Tell someone or save it",
            "Sends from your own mail account. Set it up once in Settings.",
            [
                Field("to", "To", required=True, placeholder="name@example.com",
                      help="Separate several addresses with commas."),
                Field("subject", "Subject", required=True),
                Field("message", "Message", "longtext", True),
                Field("attach", "Attach a file", "file", more=True),
            ],
            [("sent_to", "Who it went to"), ("subject", "Subject")],
            run_send_email,
        ),
        Block(
            "chat_message", "Post to Slack, Teams or Discord", "chat", "Tell someone or save it",
            "Uses the channel's incoming webhook link.",
            [
                Field("app", "Where", "choice", default="slack",
                      options=[("slack", "Slack"), ("teams", "Microsoft Teams"), ("discord", "Discord")]),
                Field("link", "Channel link", "url", True, secret=True,
                      help="Made in the chat app, under incoming webhooks. Keep it private."),
                Field("message", "Message", "longtext", True),
            ],
            [("posted", "What was posted")],
            run_chat_message,
        ),
        Block(
            "save_to_list", "Add to a saved list", "list", "Tell someone or save it",
            "Keeps a table here that you can search, print or download.",
            [
                Field("list", "List name", "list", True, placeholder="Enquiries"),
                Field("what", "What to save", "choice", default="columns",
                      options=[("columns", "One row that I describe"), ("rows", "All rows from an earlier step")]),
                Field("columns", "Columns", "pairs", True, show_if={"what": ["columns"]}),
                Field("rows", "Rows", "value", True, show_if={"what": ["rows"]}),
                Field("skip_repeats", "Leave out rows that are already on the list", "yesno", default=True),
            ],
            [("added", "How many rows were added"), ("size", "Rows on the list now")],
            run_save_to_list,
        ),
        Block(
            "make_file", "Make a file", "file", "Tell someone or save it",
            "Writes a report that you can download from the Files page.",
            [
                Field("name", "File name", required=True, placeholder="Report {{today}}"),
                Field("format", "Kind of file", "choice", default="txt",
                      options=[("txt", "Text"), ("csv", "Spreadsheet (CSV)")]),
                Field("content", "What to write", "longtext", True, show_if={"format": ["txt"]}),
                Field("from", "Rows come from", "choice", default="list", show_if={"format": ["csv"]},
                      options=[("list", "A saved list"), ("step", "An earlier step")]),
                Field("list", "Saved list", "list", True, show_if={"format": ["csv"], "from": ["list"]}),
                Field("rows", "Rows", "value", True, show_if={"format": ["csv"], "from": ["step"]}),
            ],
            [("file", "File name")],
            run_make_file,
        ),
    ]
}  # fmt: skip

TRIGGERS: dict[str, Block] = {
    block.type: block
    for block in [
        Block("manual", "When I press Run", "hand", "Start", "Nothing happens until you press Run."),
        Block(
            "schedule", "At set times", "clock", "Start",
            "Runs by itself while the app is open on this computer.",
            [
                Field("every", "How often", "choice", default="day", options=[
                    ("minutes", "Every few minutes"), ("hours", "Every few hours"),
                    ("day", "Every day"), ("week", "Every week"), ("month", "Every month")]),
                Field("interval", "Every how many", "number", True, default=15,
                      show_if={"every": ["minutes", "hours"]}),
                Field("days", "On", "days", True, default=["sun"], show_if={"every": ["week"]}),
                Field("day_of_month", "On day", "number", True, default=1, show_if={"every": ["month"]}),
                Field("time", "At", "time", True, default="08:00",
                      show_if={"every": ["day", "week", "month"]}),
                Field("catch_up", "If the app was closed at that time, run when it opens again",
                      "yesno", default=True),
            ],
        ),
        Block(
            "new_file", "When a file is added", "file", "Start",
            "Runs for each new file on the Files page or in the files folder.",
            [
                Field("kind", "Which files", "choice", default="sheet", options=[
                    ("sheet", "Spreadsheets (.xlsx, .csv)"), ("any", "Any file")]),
                Field("name_has", "Only if the name contains", placeholder="invoice"),
            ],
            [("file", "Name of the new file")],
        ),
        Block(
            "incoming", "When something is sent to a link", "link", "Start",
            "Gives you a private link that a form or another app can send to.",
            [
                Field("example", "What will be sent", "pairs",
                      help="Name each piece, with an example to use when you try it out."),
            ],
        ),
    ]
}  # fmt: skip


def catalogue() -> dict[str, Any]:
    return {
        "triggers": [block.as_dict() for block in TRIGGERS.values()],
        "steps": [block.as_dict() for block in STEPS.values()],
        "everywhere": [
            {"key": "today", "label": "Today's date"},
            {"key": "now", "label": "The time now"},
            {"key": "automation", "label": "Name of this automation"},
        ],
    }
