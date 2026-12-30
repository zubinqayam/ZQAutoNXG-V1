# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""Everything the app remembers, in one SQLite file on this computer."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterable
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

SCHEMA = """
CREATE TABLE IF NOT EXISTS workflows (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'off',
    definition TEXT NOT NULL,
    hook_token TEXT NOT NULL UNIQUE,
    next_run TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workflow_id TEXT NOT NULL,
    saved_at TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    definition TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS versions_workflow ON versions(workflow_id, id);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    workflow_id TEXT NOT NULL,
    workflow_name TEXT NOT NULL,
    started_by TEXT NOT NULL,
    practice INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    completed_at TEXT,
    duration_ms INTEGER,
    steps TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS runs_workflow ON runs(workflow_id, started_at);
CREATE INDEX IF NOT EXISTS runs_started ON runs(started_at);
CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL,
    workflow_id TEXT,
    run_id TEXT
);
CREATE TABLE IF NOT EXISTS inbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    workflow_id TEXT,
    run_id TEXT,
    is_read INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    list_name TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    data TEXT NOT NULL,
    run_id TEXT
);
CREATE INDEX IF NOT EXISTS records_list ON records(list_name, id);
CREATE TABLE IF NOT EXISTS memory (
    workflow_id TEXT NOT NULL,
    step_id TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (workflow_id, step_id)
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

KEEP_RUNS_PER_WORKFLOW = 200
KEEP_LOGS = 5000
KEEP_VERSIONS = 20


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class NotFoundError(LookupError):
    """The thing asked for is not in the database."""


class Storage:
    """A small, thread-safe wrapper around SQLite."""

    def __init__(self, path: Path | str) -> None:
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False, timeout=10)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.executescript(SCHEMA)
        self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @contextmanager
    def _write(self):
        with self._lock:
            try:
                yield self._db
                self._db.commit()
            except BaseException:
                self._db.rollback()
                raise

    def _all(self, sql: str, args: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, tuple(args)).fetchall()

    def _one(self, sql: str, args: Iterable[Any] = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._db.execute(sql, tuple(args)).fetchone()

    def check(self) -> bool:
        """Prove that the database can be written, not only opened."""
        with self._write() as db:
            db.execute(
                "INSERT INTO settings(key, value) VALUES('_health', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (json.dumps(now_iso()),),
            )
        return True

    # Automations -----------------------------------------------------------

    @staticmethod
    def _workflow(row: sqlite3.Row) -> dict[str, Any]:
        definition = json.loads(row["definition"])
        return {
            "id": row["id"],
            "name": row["name"],
            "description": row["description"],
            "status": row["status"],
            "trigger": definition["trigger"],
            "steps": definition["steps"],
            "hook_token": row["hook_token"],
            "next_run": row["next_run"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def create_workflow(self, data: dict[str, Any]) -> dict[str, Any]:
        workflow_id, stamp = str(uuid4()), now_iso()
        definition = json.dumps({"trigger": data["trigger"], "steps": data["steps"]})
        with self._write() as db:
            db.execute(
                "INSERT INTO workflows(id, name, description, status, definition, "
                "hook_token, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?)",
                (
                    workflow_id,
                    data["name"],
                    data.get("description") or "",
                    "off",
                    definition,
                    uuid4().hex + uuid4().hex,
                    stamp,
                    stamp,
                ),
            )
        return self.get_workflow(workflow_id)

    def get_workflow(self, workflow_id: str) -> dict[str, Any]:
        row = self._one("SELECT * FROM workflows WHERE id = ?", (workflow_id,))
        if row is None:
            raise NotFoundError("That automation no longer exists.")
        return self._workflow(row)

    def find_by_token(self, token: str) -> dict[str, Any]:
        row = self._one("SELECT * FROM workflows WHERE hook_token = ?", (token,))
        if row is None:
            raise NotFoundError("That incoming link does not exist.")
        return self._workflow(row)

    def list_workflows(self, status: str | None = None) -> list[dict[str, Any]]:
        if status:
            rows = self._all(
                "SELECT * FROM workflows WHERE status = ? ORDER BY created_at DESC",
                (status,),
            )
        else:
            rows = self._all("SELECT * FROM workflows ORDER BY created_at DESC")
        return [self._workflow(row) for row in rows]

    def update_workflow(self, workflow_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        with self._write() as db:
            current = self.get_workflow(workflow_id)
            definition = json.dumps(
                {
                    "trigger": changes.get("trigger", current["trigger"]),
                    "steps": changes.get("steps", current["steps"]),
                }
            )
            name = changes.get("name", current["name"])
            description = changes.get("description", current["description"]) or ""
            before = json.dumps(
                {"trigger": current["trigger"], "steps": current["steps"]}
            )
            if (before, current["name"], current["description"]) == (
                definition,
                name,
                description,
            ):
                return current
            db.execute(
                "INSERT INTO versions(workflow_id, saved_at, name, description, "
                "definition) VALUES(?,?,?,?,?)",
                (
                    workflow_id,
                    current["updated_at"],
                    current["name"],
                    current["description"],
                    before,
                ),
            )
            db.execute(
                "DELETE FROM versions WHERE workflow_id = ? AND id NOT IN ("
                "SELECT id FROM versions WHERE workflow_id = ? ORDER BY id DESC LIMIT ?)",
                (workflow_id, workflow_id, KEEP_VERSIONS),
            )
            db.execute(
                "UPDATE workflows SET name=?, description=?, definition=?, updated_at=? "
                "WHERE id=?",
                (name, description, definition, now_iso(), workflow_id),
            )
        return self.get_workflow(workflow_id)

    def set_status(self, workflow_id: str, status: str, next_run: str | None) -> None:
        with self._write() as db:
            db.execute(
                "UPDATE workflows SET status = ?, next_run = ? WHERE id = ?",
                (status, next_run, workflow_id),
            )

    def set_next_run(self, workflow_id: str, next_run: str | None) -> None:
        with self._write() as db:
            db.execute(
                "UPDATE workflows SET next_run = ? WHERE id = ? AND status = 'on'",
                (next_run, workflow_id),
            )

    def delete_workflow(self, workflow_id: str) -> None:
        with self._write() as db:
            self.get_workflow(workflow_id)
            for table in ("versions", "runs", "memory"):
                db.execute(
                    f"DELETE FROM {table} WHERE workflow_id = ?",  # noqa: S608
                    (workflow_id,),
                )
            db.execute("DELETE FROM workflows WHERE id = ?", (workflow_id,))

    def list_versions(self, workflow_id: str) -> list[dict[str, Any]]:
        rows = self._all(
            "SELECT * FROM versions WHERE workflow_id = ? ORDER BY id DESC",
            (workflow_id,),
        )
        return [
            {
                "id": row["id"],
                "saved_at": row["saved_at"],
                "name": row["name"],
                "steps": len(json.loads(row["definition"])["steps"]),
            }
            for row in rows
        ]

    def restore_version(self, workflow_id: str, version_id: int) -> dict[str, Any]:
        row = self._one(
            "SELECT * FROM versions WHERE workflow_id = ? AND id = ?",
            (workflow_id, version_id),
        )
        if row is None:
            raise NotFoundError("That earlier version is no longer kept.")
        definition = json.loads(row["definition"])
        return self.update_workflow(
            workflow_id,
            {"name": row["name"], "description": row["description"], **definition},
        )

    # Runs ------------------------------------------------------------------

    @staticmethod
    def _run(row: sqlite3.Row, with_steps: bool = True) -> dict[str, Any]:
        run = {key: row[key] for key in row.keys() if key != "steps"}
        run["practice"] = bool(row["practice"])
        if with_steps:
            run["steps"] = json.loads(row["steps"])
        return run

    def create_run(
        self, workflow: dict[str, Any], started_by: str, practice: bool
    ) -> dict[str, Any]:
        run_id = str(uuid4())
        with self._write() as db:
            db.execute(
                "INSERT INTO runs(id, workflow_id, workflow_name, started_by, practice, "
                "status, started_at) VALUES(?,?,?,?,?,?,?)",
                (
                    run_id,
                    workflow["id"],
                    workflow["name"],
                    started_by,
                    int(practice),
                    "running",
                    now_iso(),
                ),
            )
        return self.get_run(run_id)

    def update_run(self, run_id: str, **changes: Any) -> None:
        if "steps" in changes:
            changes["steps"] = json.dumps(changes["steps"], default=str)
        columns = ", ".join(f"{key} = ?" for key in changes)
        with self._write() as db:
            db.execute(
                f"UPDATE runs SET {columns} WHERE id = ?",  # noqa: S608
                (*changes.values(), run_id),
            )

    def get_run(self, run_id: str) -> dict[str, Any]:
        row = self._one("SELECT * FROM runs WHERE id = ?", (run_id,))
        if row is None:
            raise NotFoundError("That run is no longer kept.")
        return self._run(row)

    def list_runs(
        self, workflow_id: str | None = None, limit: int = 50, status: str | None = None
    ) -> list[dict[str, Any]]:
        where, args = [], []
        if workflow_id:
            where.append("workflow_id = ?")
            args.append(workflow_id)
        if status:
            where.append("status = ?")
            args.append(status)
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        rows = self._all(
            f"SELECT * FROM runs {clause} ORDER BY started_at DESC LIMIT ?",  # noqa: S608
            (*args, limit),
        )
        return [self._run(row, with_steps=False) for row in rows]

    def last_runs(self) -> dict[str, dict[str, Any]]:
        rows = self._all(
            "SELECT runs.* FROM runs JOIN (SELECT workflow_id, MAX(started_at) AS latest "
            "FROM runs WHERE practice = 0 GROUP BY workflow_id) AS newest "
            "ON runs.workflow_id = newest.workflow_id AND runs.started_at = newest.latest"
        )
        return {row["workflow_id"]: self._run(row, with_steps=False) for row in rows}

    def count_runs(self, since: str) -> dict[str, int]:
        rows = self._all(
            "SELECT status, COUNT(*) AS total FROM runs "
            "WHERE started_at >= ? AND practice = 0 GROUP BY status",
            (since,),
        )
        return {row["status"]: row["total"] for row in rows}

    def close_interrupted_runs(self) -> int:
        """Runs still marked as running at start-up were cut off by a shutdown."""
        with self._write() as db:
            cursor = db.execute(
                "UPDATE runs SET status = 'interrupted', completed_at = ?, "
                "summary = 'The app was closed before this run finished.' "
                "WHERE status = 'running'",
                (now_iso(),),
            )
        return cursor.rowcount

    def trim(self, workflow_id: str) -> None:
        with self._write() as db:
            db.execute(
                "DELETE FROM runs WHERE workflow_id = ? AND status != 'running' AND id "
                "NOT IN (SELECT id FROM runs WHERE workflow_id = ? "
                "ORDER BY started_at DESC LIMIT ?)",
                (workflow_id, workflow_id, KEEP_RUNS_PER_WORKFLOW),
            )
            db.execute(
                "DELETE FROM logs WHERE id <= (SELECT MAX(id) FROM logs) - ?",
                (KEEP_LOGS,),
            )

    # Activity log ----------------------------------------------------------

    def log(
        self,
        level: str,
        message: str,
        workflow_id: str | None = None,
        run_id: str | None = None,
    ) -> None:
        with self._write() as db:
            db.execute(
                "INSERT INTO logs(timestamp, level, message, workflow_id, run_id) "
                "VALUES(?,?,?,?,?)",
                (now_iso(), level.upper(), message, workflow_id, run_id),
            )

    def list_logs(
        self, limit: int = 100, level: str | None = None, search: str | None = None
    ) -> list[dict[str, Any]]:
        where, args = [], []
        if level:
            where.append("level = ?")
            args.append(level.upper())
        if search:
            where.append("instr(lower(message), lower(?)) > 0")
            args.append(search)
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        rows = self._all(
            f"SELECT * FROM logs {clause} ORDER BY id DESC LIMIT ?",  # noqa: S608
            (*args, limit),
        )
        return [dict(row) for row in reversed(rows)]

    # Inbox -----------------------------------------------------------------

    def add_inbox(
        self, title: str, body: str, workflow_id: str | None, run_id: str | None
    ) -> int:
        with self._write() as db:
            cursor = db.execute(
                "INSERT INTO inbox(timestamp, title, body, workflow_id, run_id) "
                "VALUES(?,?,?,?,?)",
                (now_iso(), title, body, workflow_id, run_id),
            )
        return int(cursor.lastrowid)

    def list_inbox(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._all("SELECT * FROM inbox ORDER BY id DESC LIMIT ?", (limit,))
        return [{**dict(row), "is_read": bool(row["is_read"])} for row in rows]

    def unread_count(self) -> int:
        return int(self._one("SELECT COUNT(*) FROM inbox WHERE is_read = 0")[0])

    def mark_read(self, message_id: int | None = None) -> None:
        with self._write() as db:
            if message_id is None:
                db.execute("UPDATE inbox SET is_read = 1")
            else:
                db.execute("UPDATE inbox SET is_read = 1 WHERE id = ?", (message_id,))

    def delete_inbox(self, message_id: int) -> None:
        with self._write() as db:
            db.execute("DELETE FROM inbox WHERE id = ?", (message_id,))

    # Saved lists -----------------------------------------------------------

    def add_records(
        self, list_name: str, rows: list[dict[str, Any]], run_id: str | None
    ) -> int:
        stamp = now_iso()
        with self._write() as db:
            db.executemany(
                "INSERT INTO records(list_name, timestamp, data, run_id) VALUES(?,?,?,?)",
                [
                    (list_name, stamp, json.dumps(row, default=str), run_id)
                    for row in rows
                ],
            )
        return self.count_records(list_name)

    def count_records(self, list_name: str) -> int:
        row = self._one(
            "SELECT COUNT(*) FROM records WHERE list_name = ?", (list_name,)
        )
        return int(row[0])

    def list_lists(self) -> list[dict[str, Any]]:
        rows = self._all(
            "SELECT list_name AS name, COUNT(*) AS count, MAX(timestamp) AS updated_at "
            "FROM records GROUP BY list_name ORDER BY updated_at DESC"
        )
        return [dict(row) for row in rows]

    def list_records(self, list_name: str, limit: int | None = None) -> list[dict[str, Any]]:
        """The rows of a list, newest first. All of them, unless there is a limit."""
        rows = self._all(
            "SELECT * FROM records WHERE list_name = ? ORDER BY id DESC LIMIT ?",
            (list_name, -1 if limit is None else limit),
        )
        return [
            {
                "id": row["id"],
                "timestamp": row["timestamp"],
                "data": json.loads(row["data"]),
            }
            for row in rows
        ]

    def delete_record(self, record_id: int) -> None:
        with self._write() as db:
            db.execute("DELETE FROM records WHERE id = ?", (record_id,))

    def delete_list(self, list_name: str) -> None:
        with self._write() as db:
            db.execute("DELETE FROM records WHERE list_name = ?", (list_name,))

    # Step memory and settings ------------------------------------------------

    def recall(self, workflow_id: str, step_id: str) -> Any:
        row = self._one(
            "SELECT value FROM memory WHERE workflow_id = ? AND step_id = ?",
            (workflow_id, step_id),
        )
        return json.loads(row["value"]) if row else None

    def remember(self, workflow_id: str, step_id: str, value: Any) -> None:
        with self._write() as db:
            db.execute(
                "INSERT INTO memory(workflow_id, step_id, value) VALUES(?,?,?) "
                "ON CONFLICT(workflow_id, step_id) DO UPDATE SET value = excluded.value",
                (workflow_id, step_id, json.dumps(value, default=str)),
            )

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self._one("SELECT value FROM settings WHERE key = ?", (key,))
        return json.loads(row["value"]) if row else default

    def set_setting(self, key: str, value: Any) -> None:
        with self._write() as db:
            db.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )
