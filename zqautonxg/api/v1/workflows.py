# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""Automations: make, change, run, turn on and off, share."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qsl

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from zqautonxg import recipes
from zqautonxg.api.v1.common import KNOWN, ServiceDep, problem
from zqautonxg.blocks import STEPS, catalogue
from zqautonxg.engine import find_problems
from zqautonxg.models.workflow import RunRequest, Words, WorkflowCreate, WorkflowUpdate
from zqautonxg.service import Service, trigger_words

router = APIRouter(tags=["automations"])


def _shown(
    service: Service, workflow: dict[str, Any], last: dict[str, Any] | None = None
) -> dict[str, Any]:
    if last is None:
        last = service.storage.last_runs().get(workflow["id"])
    shown = {key: value for key, value in workflow.items() if key != "hook_token"}
    shown["when"] = trigger_words(workflow)
    shown["problems"] = find_problems(workflow)
    shown["running"] = service.engine.is_active(workflow["id"])
    shown["last_run"] = last or None
    if workflow["trigger"]["type"] == "incoming":
        shown["hook_path"] = f"/api/v1/hooks/{workflow['hook_token']}"
    return shown


@router.get("/catalogue")
def get_catalogue() -> dict[str, Any]:
    return {**catalogue(), "recipes": recipes.recipes()}


@router.post("/suggest")
def suggest(words: Words) -> dict[str, Any]:
    """Match plain words to a ready-made automation, by keywords, on this computer."""
    return {"match": recipes.suggest(words.text)}


@router.get("/workflows")
def list_workflows(service: ServiceDep) -> list[dict[str, Any]]:
    last = service.storage.last_runs()
    return [
        _shown(service, item, last.get(item["id"], {}))
        for item in service.storage.list_workflows()
    ]


@router.post("/workflows", status_code=201)
def create_workflow(body: WorkflowCreate, service: ServiceDep) -> dict[str, Any]:
    workflow = service.storage.create_workflow(body.model_dump())
    service.storage.log("INFO", f"'{workflow['name']}' was made.", workflow["id"])
    return _shown(service, workflow)


@router.get("/workflows/{workflow_id}")
def get_workflow(workflow_id: str, service: ServiceDep) -> dict[str, Any]:
    try:
        return _shown(service, service.storage.get_workflow(workflow_id))
    except KNOWN as exc:
        raise problem(exc) from exc


@router.put("/workflows/{workflow_id}")
def update_workflow(
    workflow_id: str, body: WorkflowUpdate, service: ServiceDep
) -> dict[str, Any]:
    changes = {
        key: value
        for key, value in body.model_dump(exclude_unset=True).items()
        if value is not None
    }
    try:
        return _shown(service, service.save(workflow_id, changes))
    except KNOWN as exc:
        raise problem(exc) from exc


@router.delete("/workflows/{workflow_id}", status_code=204)
def delete_workflow(workflow_id: str, service: ServiceDep) -> None:
    try:
        workflow = service.storage.get_workflow(workflow_id)
        if service.engine.is_active(workflow_id):
            raise HTTPException(409, "It is running. Stop the run first.")
        service.storage.delete_workflow(workflow_id)
        service.storage.log("INFO", f"'{workflow['name']}' was deleted.")
    except KNOWN as exc:
        raise problem(exc) from exc


@router.post("/workflows/{workflow_id}/on")
def turn_on(workflow_id: str, service: ServiceDep) -> dict[str, Any]:
    try:
        return _shown(service, service.turn_on(workflow_id))
    except KNOWN as exc:
        raise problem(exc) from exc


@router.post("/workflows/{workflow_id}/off")
def turn_off(workflow_id: str, service: ServiceDep) -> dict[str, Any]:
    try:
        return _shown(service, service.turn_off(workflow_id))
    except KNOWN as exc:
        raise problem(exc) from exc


@router.post("/workflows/{workflow_id}/run", status_code=202)
def run_workflow(
    workflow_id: str, body: RunRequest, service: ServiceDep
) -> dict[str, Any]:
    try:
        return service.run_now(workflow_id, body.practice)
    except KNOWN as exc:
        raise problem(exc) from exc


@router.post("/workflows/{workflow_id}/copy", status_code=201)
def copy_workflow(workflow_id: str, service: ServiceDep) -> dict[str, Any]:
    try:
        source = service.storage.get_workflow(workflow_id)
    except KNOWN as exc:
        raise problem(exc) from exc
    source["name"] = f"{source['name'][:110]} (copy)"
    return _shown(service, service.storage.create_workflow(source))


@router.get("/workflows/{workflow_id}/export")
def export_workflow(workflow_id: str, service: ServiceDep) -> Response:
    """A file to share. Private links and keys are left out."""
    try:
        workflow = service.storage.get_workflow(workflow_id)
    except KNOWN as exc:
        raise problem(exc) from exc
    for step in workflow["steps"]:
        block = STEPS.get(step["type"])
        for item in block.fields if block else []:
            if item.secret:
                step["config"].pop(item.key, None)
    shared = {
        "zqautonxg": 1,
        **{key: workflow[key] for key in ("name", "description", "trigger", "steps")},
    }
    return Response(
        json.dumps(shared, indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="automation.json"'},
    )


@router.get("/workflows/{workflow_id}/versions")
def list_versions(workflow_id: str, service: ServiceDep) -> list[dict[str, Any]]:
    return service.storage.list_versions(workflow_id)


@router.post("/workflows/{workflow_id}/versions/{version_id}/restore")
def restore_version(
    workflow_id: str, version_id: int, service: ServiceDep
) -> dict[str, Any]:
    try:
        was_on = service.storage.get_workflow(workflow_id)["status"] == "on"
        service.turn_off(workflow_id)
        workflow = service.storage.restore_version(workflow_id, version_id)
        if was_on and not find_problems(workflow):
            workflow = service.turn_on(workflow_id)
        return _shown(service, workflow)
    except KNOWN as exc:
        raise problem(exc) from exc


@router.api_route("/hooks/{token}", methods=["POST"], status_code=202)
async def receive(token: str, request: Request, service: ServiceDep) -> dict[str, str]:
    """The private link of an automation that starts when something is sent to it."""
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > 256 * 1024:
            raise HTTPException(413, "That is too much to send at once.")
    kind = request.headers.get("content-type", "")
    if "application/x-www-form-urlencoded" in kind:
        data: Any = dict(parse_qsl(body.decode("utf-8", "replace")))
    else:
        try:
            data = json.loads(body or b"{}")
        except ValueError as exc:
            raise HTTPException(400, "Send JSON or an ordinary web form.") from exc
    try:
        run = service.receive(token, data)
    except KNOWN as exc:
        raise problem(exc) from exc
    return {"status": "accepted", "run_id": run["id"]}
