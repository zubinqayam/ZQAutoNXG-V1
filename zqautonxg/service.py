# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""The running app: it owns the database, the engine and the clock."""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from zqautonxg import schedule
from zqautonxg.blocks import TRIGGERS
from zqautonxg.config import Settings
from zqautonxg.engine import BusyError, Engine, NotReadyError, find_problems
from zqautonxg.storage import Storage

logger = logging.getLogger("zqautonxg.service")

LATE_SECONDS = 90
SHEETS = {".xlsx", ".csv"}


class Service:
    """Starts automations when their moment comes."""

    def __init__(self, settings: Settings) -> None:
        settings.prepare()
        self.settings = settings
        self.storage = Storage(settings.database_path)
        self.engine = Engine(self.storage, settings)
        self.started = time.time()
        self.last_tick: float | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._sizes: dict[str, tuple[int, int]] = {}

    # Life ------------------------------------------------------------------

    def open(self) -> None:
        cut = self.storage.close_interrupted_runs()
        if cut:
            self.storage.log(
                "WARNING",
                ("1 run was" if cut == 1 else f"{cut} runs were")
                + " cut off when the app last closed.",
            )
        self.storage.log("INFO", "The app was opened.")
        if self.settings.background:
            self._thread = threading.Thread(
                target=self._loop, name="automation-clock", daemon=True
            )
            self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        self.engine.shutdown()
        self.storage.log("INFO", "The app was closed.")
        self.storage.close()

    @property
    def clock_running(self) -> bool:
        return bool(
            self._thread
            and self._thread.is_alive()
            and self.last_tick
            and time.time() - self.last_tick < 30
        )

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                logger.exception("The clock had a problem and carries on")
            self.last_tick = time.time()
            self._stop.wait(1)

    # Turning on and off ----------------------------------------------------

    def turn_on(self, workflow_id: str) -> dict[str, Any]:
        workflow = self.storage.get_workflow(workflow_id)
        problems = find_problems(workflow)
        if problems:
            raise NotReadyError(problems)
        kind = workflow["trigger"]["type"]
        if kind == "manual":
            raise NotReadyError(
                [
                    {
                        "step": "trigger",
                        "field": "type",
                        "message": "This one runs when you press Run. To have it run by "
                        "itself, change what starts it.",
                    }
                ]
            )
        if kind == "new_file":
            # Only files that arrive from now on count as new.
            self.storage.remember(workflow_id, "_files", self._snapshot())
        following = self._following(workflow) if kind == "schedule" else None
        self.storage.set_status(workflow_id, "on", following)
        self.storage.log("INFO", f"'{workflow['name']}' was turned on.", workflow_id)
        return self.storage.get_workflow(workflow_id)

    def turn_off(self, workflow_id: str) -> dict[str, Any]:
        workflow = self.storage.get_workflow(workflow_id)
        self.storage.set_status(workflow_id, "off", None)
        if workflow["status"] == "on":
            self.storage.log("INFO", f"'{workflow['name']}' was turned off.", workflow_id)
        return self.storage.get_workflow(workflow_id)

    def save(self, workflow_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Save changes. An automation that is on stays on only if it still works."""
        before = self.storage.get_workflow(workflow_id)
        after = self.storage.update_workflow(workflow_id, changes)
        if before["status"] != "on":
            return after
        if find_problems(after) or after["trigger"]["type"] == "manual":
            return self.turn_off(workflow_id)
        if before["trigger"] != after["trigger"]:
            return self.turn_on(workflow_id)
        return after

    def _following(self, workflow: dict[str, Any], after: datetime | None = None) -> str:
        moment = schedule.next_run(workflow["trigger"].get("config", {}), after)
        return moment.astimezone().isoformat(timespec="seconds")

    # Starting --------------------------------------------------------------

    def trial_data(self, workflow: dict[str, Any]) -> dict[str, Any]:
        """What the trigger would bring, for a run that a person starts by hand."""
        config = workflow["trigger"].get("config", {})
        kind = workflow["trigger"]["type"]
        if kind == "incoming":
            return {
                "data": {
                    str(item["name"]).strip(): item.get("value", "")
                    for item in config.get("example") or []
                    if str(item.get("name", "")).strip()
                }
            }
        if kind == "new_file":
            files = [path for path in self._files() if self._wanted(path, config)]
            if not files:
                raise NotReadyError(
                    [
                        {
                            "step": "trigger",
                            "field": "kind",
                            "message": "Add a file on the Files page first, so there is one to try.",
                        }
                    ]
                )
            return {"file": max(files, key=lambda path: path.stat().st_mtime).name}
        return {}

    def run_now(self, workflow_id: str, practice: bool = False) -> dict[str, Any]:
        workflow = self.storage.get_workflow(workflow_id)
        problems = find_problems(workflow)
        if problems:
            raise NotReadyError(problems)
        return self.engine.start(
            workflow, "you", practice=practice, trigger=self.trial_data(workflow)
        )

    def receive(self, token: str, data: Any) -> dict[str, Any]:
        workflow = self.storage.find_by_token(token)
        if workflow["trigger"]["type"] != "incoming" or workflow["status"] != "on":
            raise NotReadyError(
                [{"step": "trigger", "field": "", "message": "This link is turned off."}]
            )
        return self.engine.start(workflow, "a message to its link", trigger={"data": data})

    # The clock ---------------------------------------------------------------

    def tick(self, now: datetime | None = None) -> None:
        """Look once for anything that should start."""
        current = (now or datetime.now()).astimezone()
        for workflow in self.storage.list_workflows("on"):
            kind = workflow["trigger"]["type"]
            if kind == "schedule":
                self._check_schedule(workflow, current)
            elif kind == "new_file":
                self._check_files(workflow)

    def _check_schedule(self, workflow: dict[str, Any], current: datetime) -> None:
        if not workflow["next_run"]:
            self.storage.set_next_run(workflow["id"], self._following(workflow, current))
            return
        due = datetime.fromisoformat(workflow["next_run"])
        if due > current:
            return
        self.storage.set_next_run(
            workflow["id"], self._following(workflow, current.replace(tzinfo=None))
        )
        late = (current - due).total_seconds() > LATE_SECONDS
        if late:
            when = due.strftime("%d %b at %H:%M")
            catch_up = workflow["trigger"]["config"].get("catch_up", True)
            self.storage.log(
                "WARNING",
                f"'{workflow['name']}' was due on {when}, but the app was not running. "
                + ("Running it now." if catch_up else "It waits for the next time."),
                workflow["id"],
            )
            if not catch_up:
                return
        self._start(workflow, "its schedule", {})

    def _start(self, workflow: dict[str, Any], by: str, trigger: dict[str, Any]) -> bool:
        try:
            self.engine.start(workflow, by, trigger=trigger)
            return True
        except BusyError:
            self.storage.log(
                "WARNING",
                f"'{workflow['name']}' was skipped, because its last run is still going.",
                workflow["id"],
            )
        except NotReadyError as exc:
            self.storage.log("ERROR", f"'{workflow['name']}': {exc}", workflow["id"])
        return False

    # Files -------------------------------------------------------------------

    def _files(self) -> list[Path]:
        try:
            return [
                path
                for path in self.settings.files_dir.iterdir()
                if path.is_file() and not path.name.startswith((".", "~$"))
            ]
        except OSError:
            return []

    def _snapshot(self) -> dict[str, int]:
        found = {}
        for path in self._files():
            try:
                found[path.name] = path.stat().st_mtime_ns
            except OSError:
                continue
        return found

    @staticmethod
    def _wanted(path: Path, config: dict[str, Any]) -> bool:
        if config.get("kind", "sheet") == "sheet" and path.suffix.lower() not in SHEETS:
            return False
        part = str(config.get("name_has") or "").strip().casefold()
        return part in path.name.casefold()

    def _check_files(self, workflow: dict[str, Any]) -> None:
        if self.engine.is_active(workflow["id"]):
            return
        seen = self.storage.recall(workflow["id"], "_files") or {}
        own = self.storage.get_setting("_own_files", {})
        config = workflow["trigger"].get("config", {})
        for path in sorted(self._files()):
            try:
                facts = path.stat()
            except OSError:
                continue
            if seen.get(path.name) == facts.st_mtime_ns:
                continue
            # Wait until the file has stopped growing, so half-copied files are safe.
            mark = (facts.st_size, facts.st_mtime_ns)
            key = f"{workflow['id']}:{path.name}"
            if self._sizes.get(key) != mark:
                self._sizes[key] = mark
                continue
            self._sizes.pop(key, None)
            made_here = own.get(path.name) == facts.st_mtime_ns
            if made_here or not self._wanted(path, config):
                seen[path.name] = facts.st_mtime_ns
                self.storage.remember(workflow["id"], "_files", seen)
                continue
            if self._start(workflow, "a new file", {"file": path.name}):
                seen[path.name] = facts.st_mtime_ns
                self.storage.remember(workflow["id"], "_files", seen)
            return


def trigger_words(workflow: dict[str, Any]) -> str:
    """Say what starts an automation, for lists and read-aloud."""
    kind = workflow["trigger"]["type"]
    config = workflow["trigger"].get("config", {})
    if kind == "schedule":
        try:
            return schedule.describe(config)
        except (ValueError, KeyError, TypeError):
            return "At set times"
    if kind == "new_file":
        part = config.get("name_has")
        what = "a spreadsheet" if config.get("kind", "sheet") == "sheet" else "a file"
        return f"When {what} is added" + (f" with '{part}' in its name" if part else "")
    block = TRIGGERS.get(kind)
    return block.name if block else "Not set"
