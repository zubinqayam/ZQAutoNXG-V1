# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""Checks an automation and runs it, one real step after another."""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any

from zqautonxg import schedule, values
from zqautonxg.blocks import (
    STEPS,
    TRIGGERS,
    WATCHED,
    Block,
    StepContext,
    StepError,
    StopHere,
)
from zqautonxg.config import Settings
from zqautonxg.storage import Storage

logger = logging.getLogger("zqautonxg.engine")
MAX_STEPS = 30
RESERVED = {"trigger", "today", "now", "automation"}


class BusyError(Exception):
    """The automation is already running."""


class NotReadyError(ValueError):
    """The automation has settings that still need attention."""

    def __init__(self, problems: list[dict[str, str]]) -> None:
        super().__init__(problems[0]["message"])
        self.problems = problems


def _missing(value: Any) -> bool:
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, list):
        return not value or all(
            isinstance(item, dict) and not str(item.get("name", "")).strip()
            for item in value
        )
    return value is None


def _check_fields(
    block: Block, config: dict[str, Any], where: str, problems: list[dict[str, str]]
) -> None:
    for item in block.fields:
        if not item.applies(config, block.fields):
            continue
        value = config.get(item.key, item.default)
        if item.required and _missing(value):
            problems.append(
                {"step": where, "field": item.key, "message": f"{item.label}: fill this in."}
            )
            continue
        if item.kind == "choice" and value not in {key for key, _ in item.options or []}:
            problems.append(
                {"step": where, "field": item.key, "message": f"{item.label}: choose one."}
            )
        if (
            item.kind == "number"
            and not _missing(value)
            and not values.placeholders(value)
            and values.to_number(value) is None
        ):
            problems.append(
                {"step": where, "field": item.key, "message": f"{item.label}: enter a number."}
            )


def find_problems(workflow: dict[str, Any]) -> list[dict[str, str]]:
    """List everything that would stop this automation from running."""
    problems: list[dict[str, str]] = []
    trigger = workflow["trigger"]
    block = TRIGGERS.get(trigger.get("type", ""))
    if block is None:
        problems.append(
            {"step": "trigger", "field": "type", "message": "Choose what starts it."}
        )
    else:
        _check_fields(block, trigger.get("config", {}), "trigger", problems)
        if block.type == "schedule" and not problems:
            wrong = schedule.problem(trigger.get("config", {}))
            if wrong:
                problems.append({"step": "trigger", "field": "every", "message": wrong})
    steps = workflow["steps"]
    if not steps:
        problems.append(
            {"step": "steps", "field": "", "message": "Add at least one thing for it to do."}
        )
    if len(steps) > MAX_STEPS:
        problems.append(
            {"step": "steps", "field": "", "message": f"Use at most {MAX_STEPS} steps."}
        )
    earlier: dict[str, Block] = {}
    for step in steps:
        step_id, config = step["id"], step.get("config", {})
        block = STEPS.get(step["type"])
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,30}", step_id) or step_id in RESERVED:
            problems.append(
                {"step": step_id, "field": "", "message": f"'{step_id}' is not a usable step code."}
            )
        if step_id in earlier:
            problems.append(
                {"step": step_id, "field": "", "message": "Two steps have the same code."}
            )
        if block is None:
            problems.append(
                {"step": step_id, "field": "type", "message": "This kind of step does not exist."}
            )
            continue
        _check_fields(block, config, step_id, problems)
        for item in block.fields:
            if not item.applies(config, block.fields):
                continue
            for path in values.placeholders(config.get(item.key)):
                root, _, rest = path.partition(".")
                if root in RESERVED:
                    continue
                first = rest.split(".")[0]
                source = earlier.get(root)
                if source is None or (first and first not in dict(source.outputs)):
                    problems.append(
                        {
                            "step": step_id,
                            "field": item.key,
                            "message": f"{item.label}: '{{{{{path}}}}}' does not come from an earlier step.",
                        }
                    )
        earlier[step_id] = block
    return problems


class Engine:
    """Runs automations in the background and records what truly happened."""

    def __init__(self, storage: Storage, settings: Settings, workers: int = 4) -> None:
        self.storage, self.settings = storage, settings
        self._pool = ThreadPoolExecutor(workers, thread_name_prefix="automation")
        self._lock = threading.Lock()
        self._active: dict[str, str] = {}
        self._cancel: dict[str, threading.Event] = {}
        self.finished = {"success": 0, "failed": 0}

    def shutdown(self) -> None:
        with self._lock:
            for event in self._cancel.values():
                event.set()
        self._pool.shutdown(wait=True, cancel_futures=True)

    def start(
        self,
        workflow: dict[str, Any],
        started_by: str,
        *,
        practice: bool = False,
        trigger: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Begin a run and return at once. Progress is read from the run itself."""
        problems = find_problems(workflow)
        if problems:
            raise NotReadyError(problems)
        with self._lock:
            if workflow["id"] in self._active:
                raise BusyError("This automation is still running. Wait for it to finish.")
            run = self.storage.create_run(workflow, started_by, practice)
            self._active[workflow["id"]] = run["id"]
            self._cancel[run["id"]] = threading.Event()
        steps = [
            {
                "id": step["id"],
                "type": step["type"],
                "name": step.get("name") or STEPS[step["type"]].name,
                "status": "waiting",
            }
            for step in workflow["steps"]
        ]
        self.storage.update_run(run["id"], steps=steps)
        self._pool.submit(self._run, workflow, run, steps, trigger or {}, practice)
        return self.storage.get_run(run["id"])

    def cancel(self, run_id: str) -> bool:
        with self._lock:
            event = self._cancel.get(run_id)
        if event is None:
            return False
        event.set()
        return True

    def is_active(self, workflow_id: str) -> bool:
        with self._lock:
            return workflow_id in self._active

    def _run(
        self,
        workflow: dict[str, Any],
        run: dict[str, Any],
        steps: list[dict[str, Any]],
        trigger: dict[str, Any],
        practice: bool,
    ) -> None:
        run_id, workflow_id, name = run["id"], workflow["id"], workflow["name"]
        started = time.monotonic()
        status, summary = "failed", "Something unexpected went wrong inside the app."
        try:
            word = "Practice run" if practice else "Run"
            self.storage.log("INFO", f"{word} of '{name}' started.", workflow_id, run_id)
            status, summary = self._steps(workflow, run_id, steps, trigger, practice)
        except Exception:
            logger.exception("Run %s stopped unexpectedly", run_id)
        finally:
            try:
                self._finish(workflow, run_id, status, summary, steps, started, practice)
            except Exception:
                logger.exception("Could not record the end of run %s", run_id)
            finally:
                with self._lock:
                    self._active.pop(workflow_id, None)
                    self._cancel.pop(run_id, None)

    def _finish(
        self,
        workflow: dict[str, Any],
        run_id: str,
        status: str,
        summary: str,
        steps: list[dict[str, Any]],
        started: float,
        practice: bool,
    ) -> None:
        workflow_id, name = workflow["id"], workflow["name"]
        previous = next(
            (
                item["status"]
                for item in self.storage.list_runs(workflow_id, limit=20)
                if item["id"] != run_id and not item["practice"]
            ),
            None,
        )
        self.storage.update_run(
            run_id,
            status=status,
            summary=summary,
            steps=steps,
            completed_at=datetime.now().astimezone().isoformat(timespec="milliseconds"),
            duration_ms=round((time.monotonic() - started) * 1000),
        )
        level = {"failed": "ERROR", "partial": "WARNING"}.get(status, "INFO")
        self.storage.log(level, f"'{name}': {summary}", workflow_id, run_id)
        if status == "failed" and not practice and previous != "failed":
            self.storage.add_inbox(
                f"'{name}' could not finish", summary, workflow_id, run_id
            )
        if not practice:
            self.finished["failed" if status == "failed" else "success"] += 1
        self.storage.trim(workflow_id)

    def _steps(
        self,
        workflow: dict[str, Any],
        run_id: str,
        steps: list[dict[str, Any]],
        trigger: dict[str, Any],
        practice: bool,
    ) -> tuple[str, str]:
        moment = datetime.now()
        context: dict[str, Any] = {
            "trigger": trigger,
            "today": moment.date().isoformat(),
            "now": moment.strftime("%H:%M"),
            "automation": workflow["name"],
        }
        cancelled = self._cancel[run_id]
        memory: dict[str, Any] = {}
        troubles = 0
        for record, step in zip(steps, workflow["steps"]):
            if cancelled.is_set():
                self._skip_rest(steps)
                return "cancelled", "You stopped this run."
            block = STEPS[step["type"]]
            record["status"] = "running"
            record["started_at"] = datetime.now().astimezone().isoformat(timespec="milliseconds")
            self.storage.update_run(run_id, steps=steps)
            began = time.monotonic()
            ctx = StepContext(
                storage=self.storage,
                settings=self.settings,
                workflow_id=workflow["id"],
                workflow_name=workflow["name"],
                run_id=run_id,
                step_id=step["id"],
                about=json.dumps(
                    [step["type"], *(step.get("config", {}).get(key) for key in WATCHED)]
                ),
                practice=practice,
                cancelled=cancelled,
                pending_memory=memory,
            )
            try:
                output = self._attempt(block, step, context, ctx, record)
                if practice:
                    output = {**{key: None for key, _ in block.outputs}, **output}
                context[step["id"]] = output
                record["status"] = "practice" if "would" in output else "done"
                record["output"] = values.shorten(output)
            except StopHere as stop:
                record["status"], record["note"] = "stopped", str(stop)
                self._skip_rest(steps)
                self._save_memory(workflow["id"], memory)
                return "stopped", str(stop)
            except StepError as exc:
                record["status"], record["error"] = "failed", str(exc)
                if step.get("on_error") != "continue":
                    self._skip_rest(steps)
                    return "failed", f"Stopped at '{record['name']}': {exc}"
                troubles += 1
                context[step["id"]] = {key: None for key, _ in block.outputs}
            finally:
                record["duration_ms"] = round((time.monotonic() - began) * 1000)
                self.storage.update_run(run_id, steps=steps)
        if cancelled.is_set():
            return "cancelled", "You stopped this run."
        self._save_memory(workflow["id"], memory)
        if practice:
            return "success", "Practice run finished. Nothing was sent or saved."
        if troubles:
            many = "1 step" if troubles == 1 else f"{troubles} steps"
            return "partial", f"Finished, but {many} had a problem."
        return "success", "Everything was done."

    def _save_memory(self, workflow_id: str, memory: dict[str, Any]) -> None:
        for step_id, value in memory.items():
            self.storage.remember(workflow_id, step_id, value)

    @staticmethod
    def _skip_rest(steps: list[dict[str, Any]]) -> None:
        for record in steps:
            if record["status"] == "waiting":
                record["status"] = "skipped"

    @staticmethod
    def _attempt(
        block: Block,
        step: dict[str, Any],
        context: dict[str, Any],
        ctx: StepContext,
        record: dict[str, Any],
    ) -> dict[str, Any]:
        config = step.get("config", {})
        try:
            filled = {
                item.key: (values.fill_sum if item.kind == "sum" else values.fill_value)(
                    config.get(item.key, item.default), context
                )
                for item in block.fields
                if item.applies(config, block.fields)
            }
        except values.FillError as exc:
            raise StepError(str(exc), retry=False) from exc
        for item in block.fields:
            empty = item.key in filled and _missing(filled[item.key])
            # A practice run has no real results to pass on, so gaps are expected.
            if empty and item.required and item.kind != "value" and not ctx.practice:
                raise StepError(
                    f"{item.label} was empty when this step ran.", retry=False
                )
        tries = max(0, min(int(step.get("retries") or 0), 5)) + 1
        for number in range(1, tries + 1):
            record["attempts"] = number
            try:
                return block.run(ctx, filled)
            except StepError as exc:
                if not exc.retry or number == tries or ctx.cancelled.is_set():
                    raise
                ctx.storage.log(
                    "WARNING",
                    f"'{ctx.workflow_name}': '{record['name']}' did not work, trying again. {exc}",
                    ctx.workflow_id,
                    ctx.run_id,
                )
                ctx.cancelled.wait(min(2 ** (number - 1), 30))
            except StopHere:
                raise
            except Exception as exc:
                logger.exception("Step %s failed unexpectedly", block.type)
                raise StepError(
                    f"This step hit an unexpected problem ({type(exc).__name__}).",
                    retry=False,
                ) from exc
        raise StepError("This step did not finish.")
