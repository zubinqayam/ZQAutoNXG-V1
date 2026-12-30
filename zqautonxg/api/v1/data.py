# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""Runs, activity, inbox, saved lists, files and settings."""

from __future__ import annotations

import mimetypes
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response

from zqautonxg import sheets
from zqautonxg.api.v1.common import KNOWN, ServiceDep, problem
from zqautonxg.blocks import StepError, file_path, send_email
from zqautonxg.models.workflow import SettingsUpdate, TestEmail
from zqautonxg.service import Service

router = APIRouter()
MAX_UPLOAD = 25 * 1024 * 1024


# Overview and runs ---------------------------------------------------------------


@router.get("/overview", tags=["overview"])
def overview(service: ServiceDep) -> dict[str, Any]:
    """The true state of things, counted from the saved runs."""
    midnight = (
        datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).astimezone()
    )
    today = service.storage.count_runs(
        midnight.astimezone(timezone.utc).isoformat(timespec="milliseconds")
    )
    week = service.storage.count_runs(
        (midnight - timedelta(days=6))
        .astimezone(timezone.utc)
        .isoformat(timespec="milliseconds")
    )
    active = service.storage.list_workflows("on")
    coming = sorted(
        (
            {"id": item["id"], "name": item["name"], "at": item["next_run"]}
            for item in active
            if item["next_run"]
        ),
        key=lambda item: datetime.fromisoformat(item["at"]),
    )
    return {
        "today": today,
        "week": week,
        "on": len(active),
        "coming": coming[:5],
        "unread": service.storage.unread_count(),
        "clock_running": service.clock_running,
    }


@router.get("/runs", tags=["runs"])
def list_runs(
    service: ServiceDep,
    workflow_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    return service.storage.list_runs(workflow_id, limit)


@router.get("/runs/{run_id}", tags=["runs"])
def get_run(run_id: str, service: ServiceDep) -> dict[str, Any]:
    try:
        return service.storage.get_run(run_id)
    except KNOWN as exc:
        raise problem(exc) from exc


@router.post("/runs/{run_id}/cancel", tags=["runs"])
def cancel_run(run_id: str, service: ServiceDep) -> dict[str, bool]:
    return {"stopping": service.engine.cancel(run_id)}


@router.get("/logs/history", tags=["activity"])
def logs(
    service: ServiceDep,
    limit: int = Query(default=100, ge=1, le=1000),
    level: str | None = None,
    search: str | None = Query(default=None, max_length=200),
) -> list[dict[str, Any]]:
    return service.storage.list_logs(limit, level, search)


# Inbox ---------------------------------------------------------------------------


@router.get("/inbox", tags=["inbox"])
def inbox(service: ServiceDep) -> list[dict[str, Any]]:
    return service.storage.list_inbox()


@router.post("/inbox/read", status_code=204, tags=["inbox"])
def read_all(service: ServiceDep) -> None:
    service.storage.mark_read()


@router.post("/inbox/{message_id}/read", status_code=204, tags=["inbox"])
def read_one(message_id: int, service: ServiceDep) -> None:
    service.storage.mark_read(message_id)


@router.delete("/inbox/{message_id}", status_code=204, tags=["inbox"])
def delete_message(message_id: int, service: ServiceDep) -> None:
    service.storage.delete_inbox(message_id)


# Saved lists -----------------------------------------------------------------------


@router.get("/lists", tags=["lists"])
def lists(service: ServiceDep) -> list[dict[str, Any]]:
    return service.storage.list_lists()


@router.get("/lists/rows", tags=["lists"])
def list_rows(
    service: ServiceDep, name: str, limit: int = Query(default=500, ge=1, le=5000)
) -> list[dict[str, Any]]:
    return service.storage.list_records(name, limit)


@router.get("/lists/download", tags=["lists"])
def download_list(service: ServiceDep, name: str) -> Response:
    rows = [
        {"Saved on": item["timestamp"][:10], **item["data"]}
        for item in reversed(service.storage.list_records(name))
    ]
    if not rows:
        raise HTTPException(404, "That list is empty.")
    return Response(
        "\ufeff" + sheets.write_csv(rows),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="list.csv"'},
    )


@router.delete("/lists/rows/{record_id}", status_code=204, tags=["lists"])
def delete_row(record_id: int, service: ServiceDep) -> None:
    service.storage.delete_record(record_id)


@router.delete("/lists", status_code=204, tags=["lists"])
def delete_list(service: ServiceDep, name: str) -> None:
    service.storage.delete_list(name)
    service.storage.log("INFO", f"The list '{name}' was deleted.")


# Files -------------------------------------------------------------------------------


def _path(service: Service, name: str) -> Any:
    try:
        return file_path(service.settings.files_dir, name)
    except StepError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/files", tags=["files"])
def files(service: ServiceDep) -> dict[str, Any]:
    found = []
    for path in service.settings.files_dir.iterdir():
        if path.is_file() and not path.name.startswith("."):
            facts = path.stat()
            found.append(
                {
                    "name": path.name,
                    "size": facts.st_size,
                    "changed_at": datetime.fromtimestamp(facts.st_mtime)
                    .astimezone()
                    .isoformat(),
                    "readable": path.suffix.lower() in {".xlsx", ".csv", ".tsv"},
                }
            )
    found.sort(key=lambda item: item["changed_at"], reverse=True)
    return {"folder": str(service.settings.files_dir), "files": found}


@router.put("/files/{name}", status_code=201, tags=["files"])
async def upload(name: str, request: Request, service: ServiceDep) -> dict[str, Any]:
    path = _path(service, name)
    partial = path.with_name(f".{path.name}.part")
    size = 0
    try:
        with partial.open("wb") as handle:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "Files can be up to 25 MB.")
                handle.write(chunk)
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)
    service.storage.log("INFO", f"The file '{path.name}' was added.")
    return {"name": path.name, "size": size}


@router.get("/files/{name}", tags=["files"])
def download(name: str, service: ServiceDep) -> FileResponse:
    path = _path(service, name)
    if not path.is_file():
        raise HTTPException(404, "That file is no longer there.")
    kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return FileResponse(path, media_type=kind, filename=path.name)


@router.get("/files/{name}/preview", tags=["files"])
def preview(name: str, service: ServiceDep) -> dict[str, Any]:
    path = _path(service, name)
    if not path.is_file():
        raise HTTPException(404, "That file is no longer there.")
    try:
        rows = sheets.read_table(path)
    except sheets.SheetError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"columns": list(rows[0]) if rows else [], "rows": rows[:20], "count": len(rows)}


@router.delete("/files/{name}", status_code=204, tags=["files"])
def delete_file(name: str, service: ServiceDep) -> None:
    _path(service, name).unlink(missing_ok=True)
    service.storage.log("INFO", f"The file '{name}' was deleted.")


# Settings ------------------------------------------------------------------------------


@router.get("/settings", tags=["settings"])
def get_settings(service: ServiceDep) -> dict[str, Any]:
    email = dict(service.storage.get_setting("email") or {})
    email["password_saved"] = bool(email.pop("password", ""))
    return {
        "email": email,
        "allow_private_network": service.storage.get_setting("allow_private_network", False),
        "data_folder": str(service.settings.data_dir),
        "access_code_set": bool(service.settings.access_code),
    }


@router.put("/settings", tags=["settings"])
def put_settings(body: SettingsUpdate, service: ServiceDep) -> dict[str, Any]:
    if body.email is not None:
        saved = service.storage.get_setting("email") or {}
        email = body.email.model_dump()
        # A saved password is only reused with the server it was saved for.
        same = email["host"] == saved.get("host") and email["user"] == saved.get("user")
        if email["password"] is None:
            email["password"] = saved.get("password", "") if same else ""
        service.storage.set_setting("email", email)
        service.storage.log("INFO", "Your email settings were saved.")
    if body.allow_private_network is not None:
        service.storage.set_setting("allow_private_network", body.allow_private_network)
        service.storage.log(
            "WARNING" if body.allow_private_network else "INFO",
            "Automations may "
            + ("now" if body.allow_private_network else "no longer")
            + " open addresses on your own network.",
        )
    return get_settings(service)


@router.post("/settings/test-email", tags=["settings"])
def test_email(body: TestEmail, service: ServiceDep) -> dict[str, str]:
    account = service.storage.get_setting("email")
    if not account or not account.get("host"):
        raise HTTPException(422, "Save your email settings first.")
    try:
        send_email(
            account,
            [body.to],
            "Test from ZQAutoNXG",
            "Your email is set up. Automations can now send messages from this account.",
        )
    except StepError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"sent_to": body.to}
