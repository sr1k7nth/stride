"""SQLite storage and last-write-wins merge for the sync server."""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from .protocol import ValidationError

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    uuid          TEXT PRIMARY KEY,
    title         TEXT    NOT NULL,
    created_at    INTEGER NOT NULL,
    updated_at    INTEGER NOT NULL,
    updated_by    TEXT    NOT NULL DEFAULT '',
    deleted_at    INTEGER,
    done_at       INTEGER,
    recurrence    TEXT,
    position      INTEGER NOT NULL DEFAULT 0,
    reminder_time TEXT,
    reminder_date TEXT
);
CREATE TABLE IF NOT EXISTS completions (
    task_uuid    TEXT    NOT NULL,
    day          TEXT    NOT NULL,
    completed_at INTEGER NOT NULL,
    updated_at   INTEGER NOT NULL,
    updated_by   TEXT    NOT NULL DEFAULT '',
    deleted_at   INTEGER,
    PRIMARY KEY (task_uuid, day)
);
CREATE TABLE IF NOT EXISTS devices (
    device_id     TEXT PRIMARY KEY,
    push_endpoint TEXT,
    last_seen     INTEGER
);
CREATE TABLE IF NOT EXISTS sent_reminders (
    task_uuid  TEXT    NOT NULL,
    occurrence TEXT    NOT NULL,
    fired_at   INTEGER NOT NULL,
    PRIMARY KEY (task_uuid, occurrence)
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

TASK_FIELDS = (
    "uuid",
    "title",
    "created_at",
    "updated_at",
    "deleted_at",
    "done_at",
    "recurrence",
    "position",
    "reminder_time",
    "reminder_date",
)
COMPLETION_FIELDS = (
    "task_uuid",
    "day",
    "completed_at",
    "updated_at",
    "deleted_at",
)

_UPSERT_TASK = """
INSERT INTO tasks (uuid, title, created_at, updated_at, updated_by, deleted_at,
                   done_at, recurrence, position, reminder_time, reminder_date)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (uuid) DO UPDATE SET
    title = excluded.title,
    created_at = excluded.created_at,
    updated_at = excluded.updated_at,
    updated_by = excluded.updated_by,
    deleted_at = excluded.deleted_at,
    done_at = excluded.done_at,
    recurrence = excluded.recurrence,
    position = excluded.position,
    reminder_time = excluded.reminder_time,
    reminder_date = excluded.reminder_date
"""

_UPSERT_COMPLETION = """
INSERT INTO completions (task_uuid, day, completed_at, updated_at, updated_by, deleted_at)
VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT (task_uuid, day) DO UPDATE SET
    completed_at = excluded.completed_at,
    updated_at = excluded.updated_at,
    updated_by = excluded.updated_by,
    deleted_at = excluded.deleted_at
"""


def now_ms() -> int:
    return int(time.time() * 1000)


@dataclass(frozen=True)
class Snapshot:
    tasks: list[dict[str, Any]]
    completions: list[dict[str, Any]]


@dataclass(frozen=True)
class MergeResult(Snapshot):
    changed: bool = False


def _wins(new_ts: int, new_by: str, old_ts: int, old_by: str) -> bool:
    """Last write wins; equal timestamps break ties by device id."""
    return (new_ts, new_by) > (old_ts, old_by)


class ServerStore:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._memory = str(path) == ":memory:"
        if not self._memory:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        # isolation_level=None: we manage transactions explicitly.
        self.conn = sqlite3.connect(
            str(self.path), check_same_thread=False, isolation_level=None
        )
        self.conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            if not self._memory:
                self.conn.execute("PRAGMA journal_mode=WAL")
                self.conn.execute("PRAGMA synchronous=NORMAL")
            self.conn.execute("PRAGMA busy_timeout=5000")
            self.conn.executescript(SCHEMA)
            self.conn.execute(
                "INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )

    # ------------------------------------------------------------ reading

    def _read_tasks(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM tasks ORDER BY uuid"
        ).fetchall()
        return [{field: row[field] for field in TASK_FIELDS} for row in rows]

    def _read_completions(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM completions ORDER BY task_uuid, day"
        ).fetchall()
        return [
            {field: row[field] for field in COMPLETION_FIELDS} for row in rows
        ]

    def snapshot(self) -> Snapshot:
        with self._lock:
            return Snapshot(self._read_tasks(), self._read_completions())

    # -------------------------------------------------------------- merge

    def merge(
        self,
        tasks: list[dict[str, Any]],
        completions: list[dict[str, Any]],
        device_id: str,
        at_ms: int | None = None,
    ) -> MergeResult:
        """Merge a full-state push from a device. Returns the merged snapshot."""
        at_ms = now_ms() if at_ms is None else at_ms
        with self._lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                known = {
                    row["uuid"] for row in self.conn.execute("SELECT uuid FROM tasks")
                }
                incoming_ids = {task["uuid"] for task in tasks}
                for completion in completions:
                    if (
                        completion["task_uuid"] not in known
                        and completion["task_uuid"] not in incoming_ids
                    ):
                        raise ValidationError(
                            "completion references unknown task "
                            f"{completion['task_uuid']} on {completion['day']}"
                        )

                changed = False
                existing = {
                    row["uuid"]: row
                    for row in self.conn.execute("SELECT * FROM tasks")
                }
                for task in tasks:
                    prev = existing.get(task["uuid"])
                    if prev is not None and not _wins(
                        task["updated_at"], device_id, prev["updated_at"], prev["updated_by"]
                    ):
                        continue
                    self.conn.execute(
                        _UPSERT_TASK,
                        (
                            task["uuid"],
                            task["title"],
                            task["created_at"],
                            task["updated_at"],
                            device_id,
                            task["deleted_at"],
                            task["done_at"],
                            task["recurrence"],
                            task["position"],
                            task["reminder_time"],
                            task["reminder_date"],
                        ),
                    )
                    changed = True

                existing_completions = {
                    (row["task_uuid"], row["day"]): row
                    for row in self.conn.execute("SELECT * FROM completions")
                }
                for completion in completions:
                    key = (completion["task_uuid"], completion["day"])
                    prev = existing_completions.get(key)
                    if prev is not None and not _wins(
                        completion["updated_at"],
                        device_id,
                        prev["updated_at"],
                        prev["updated_by"],
                    ):
                        continue
                    self.conn.execute(
                        _UPSERT_COMPLETION,
                        (
                            completion["task_uuid"],
                            completion["day"],
                            completion["completed_at"],
                            completion["updated_at"],
                            device_id,
                            completion["deleted_at"],
                        ),
                    )
                    changed = True

                self.conn.execute(
                    """INSERT INTO devices (device_id, last_seen) VALUES (?, ?)
                       ON CONFLICT (device_id) DO UPDATE SET
                           last_seen = excluded.last_seen""",
                    (device_id, at_ms),
                )
                self.conn.execute("COMMIT")
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            return MergeResult(
                tasks=self._read_tasks(),
                completions=self._read_completions(),
                changed=changed,
            )

    # ------------------------------------------------------------ devices

    def set_push_endpoint(self, device_id: str, endpoint: str | None) -> None:
        with self._lock:
            self.conn.execute(
                """INSERT INTO devices (device_id, push_endpoint) VALUES (?, ?)
                   ON CONFLICT (device_id) DO UPDATE SET
                       push_endpoint = excluded.push_endpoint""",
                (device_id, endpoint),
            )

    def push_subscribers(self) -> list[tuple[str, str]]:
        """(device_id, endpoint) for every device with a registered endpoint."""
        with self._lock:
            rows = self.conn.execute(
                """SELECT device_id, push_endpoint FROM devices
                   WHERE push_endpoint IS NOT NULL AND push_endpoint != ''
                   ORDER BY device_id"""
            ).fetchall()
            return [(row["device_id"], row["push_endpoint"]) for row in rows]

    def devices(self) -> list[dict[str, Any]]:
        """Device list without push endpoints (they are bearer-like secrets)."""
        with self._lock:
            rows = self.conn.execute(
                "SELECT device_id, last_seen FROM devices ORDER BY device_id"
            ).fetchall()
            return [
                {"device_id": row["device_id"], "last_seen": row["last_seen"]}
                for row in rows
            ]

    # ---------------------------------------------------------- reminders

    def sent_reminders(self) -> set[tuple[str, str]]:
        with self._lock:
            return {
                (row["task_uuid"], row["occurrence"])
                for row in self.conn.execute(
                    "SELECT task_uuid, occurrence FROM sent_reminders"
                )
            }

    def mark_reminder_sent(
        self, task_uuid: str, occurrence: str, fired_at: int
    ) -> None:
        with self._lock:
            self.conn.execute(
                """INSERT OR IGNORE INTO sent_reminders (task_uuid, occurrence, fired_at)
                   VALUES (?, ?, ?)""",
                (task_uuid, occurrence, fired_at),
            )

    def prune_sent_reminders(self, before_day: str) -> int:
        with self._lock:
            cur = self.conn.execute(
                "DELETE FROM sent_reminders WHERE occurrence < ?", (before_day,)
            )
            return cur.rowcount

    # -------------------------------------------------------------- close

    def close(self) -> None:
        with self._lock:
            self.conn.close()


def default_db_path() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / "stride-server" / "stride.db"
