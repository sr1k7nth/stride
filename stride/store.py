"""SQLite storage, recurrence and statistics for Stride."""

from __future__ import annotations

import calendar
import os
import re
import sqlite3
import time
import uuid as uuidlib
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

# --------------------------------------------------------------------- schema

SCHEMA_VERSION = 4

# Columns added in v4 (uuid, updated_at, reminder_time, reminder_date, and
# completion day/updated_at/deleted_at) are nullable in the SQL schema even
# though the app always writes them: old databases go through the additive
# migration below and SQLite has no "ADD COLUMN ... NOT NULL" without a
# default. Timestamps: created_at/done_at/deleted_at/completed_at are Unix
# seconds (as they always were); updated_at is Unix milliseconds so that
# last-write-wins sync works even for two edits in the same second.
SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid          TEXT,
    title         TEXT    NOT NULL,
    created_at    INTEGER NOT NULL,
    updated_at    INTEGER,
    deleted_at    INTEGER,
    done_at       INTEGER,
    recurrence    TEXT,
    position      INTEGER NOT NULL DEFAULT 0,
    reminder_time TEXT,
    reminder_date TEXT
);
CREATE TABLE IF NOT EXISTS completions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id      INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    day          TEXT,
    completed_at INTEGER NOT NULL,
    updated_at   INTEGER,
    deleted_at   INTEGER
);
CREATE INDEX IF NOT EXISTS idx_completions_time ON completions (completed_at);
CREATE TABLE IF NOT EXISTS reminder_log (
    task_uuid  TEXT    NOT NULL,
    occurrence TEXT    NOT NULL,
    fired_at   INTEGER NOT NULL,
    PRIMARY KEY (task_uuid, occurrence)
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def now_ms() -> int:
    return int(time.time() * 1000)


def new_uuid() -> str:
    return str(uuidlib.uuid4())


def data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / "stride"


def default_db_path() -> Path:
    return data_dir() / "stride.db"


def local_day(ts: int) -> date:
    return datetime.fromtimestamp(ts).date()


def day_bounds(day: date) -> tuple[int, int]:
    """Unix range [start, end) for a local calendar day."""
    start = datetime(day.year, day.month, day.day)
    return int(start.timestamp()), int((start + timedelta(days=1)).timestamp())


def normalize_reminder(
    reminder_time: str | None,
    reminder_date: str | None = None,
    recurring: bool = False,
) -> tuple[str | None, str | None]:
    """Validate and canonicalise a reminder. Returns (time, date) or (None, None)."""
    if reminder_time is None or reminder_time == "":
        return None, None
    if not isinstance(reminder_time, str) or not TIME_RE.match(reminder_time):
        raise ValueError("reminder time must be HH:MM (24-hour)")
    if recurring:
        return reminder_time, None
    if reminder_date in (None, ""):
        return reminder_time, None
    if not isinstance(reminder_date, str) or not DATE_RE.match(reminder_date):
        raise ValueError("reminder date must be YYYY-MM-DD")
    date.fromisoformat(reminder_date)  # raises ValueError on impossible dates
    return reminder_time, reminder_date


# ----------------------------------------------------------------- recurrence

MONTHLY, WEEKLY, BIWEEKLY = "monthly", "weekly", "biweekly"
DAILY, WEEKDAYS = "daily", "weekdays"
INTERVAL = "every"


@dataclass(frozen=True)
class Recurrence:
    kind: str
    interval: int = 1

    def label(self) -> str:
        if self.kind == DAILY:
            return "daily"
        if self.kind == WEEKDAYS:
            return "weekdays"
        if self.kind == WEEKLY:
            return "weekly"
        if self.kind == BIWEEKLY:
            return "biweekly"
        if self.kind == MONTHLY:
            return "monthly"
        if self.kind == INTERVAL:
            return "every day" if self.interval == 1 else f"every {self.interval} days"
        return "once"

    def advance(self, d: date) -> date:
        """Next occurrence strictly after d."""
        if self.kind == DAILY:
            return d + timedelta(days=1)
        if self.kind == WEEKDAYS:
            nxt = d + timedelta(days=1)
            while nxt.weekday() >= 5:
                nxt += timedelta(days=1)
            return nxt
        if self.kind == WEEKLY:
            return d + timedelta(days=7)
        if self.kind == BIWEEKLY:
            return d + timedelta(days=14)
        if self.kind == MONTHLY:
            return _add_month(d)
        if self.kind == INTERVAL:
            return d + timedelta(days=max(2, self.interval))
        raise ValueError(f"unknown recurrence kind: {self.kind}")


def _add_month(d: date) -> date:
    month = d.month % 12 + 1
    year = d.year + (1 if d.month == 12 else 0)
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def parse_recurrence(value: str | None) -> Recurrence | None:
    if not value:
        return None
    if value.startswith(INTERVAL + ":"):
        return Recurrence(INTERVAL, max(2, int(value.split(":", 1)[1])))
    return Recurrence(value)


def encode_recurrence(rec: Recurrence | None) -> str | None:
    if rec is None:
        return None
    if rec.kind == INTERVAL:
        return f"{INTERVAL}:{rec.interval}"
    return rec.kind


PRESETS: list[tuple[str, Recurrence | None]] = [
    ("Once", None),
    ("Daily", Recurrence(DAILY)),
    ("Weekdays (Mon–Fri)", Recurrence(WEEKDAYS)),
    ("Every 2 days", Recurrence(INTERVAL, 2)),
    ("Every 3 days", Recurrence(INTERVAL, 3)),
    ("Weekly", Recurrence(WEEKLY)),
    ("Every 2 weeks", Recurrence(BIWEEKLY)),
    ("Monthly", Recurrence(MONTHLY)),
]


# ---------------------------------------------------------------------- model


@dataclass(frozen=True)
class Task:
    id: int
    title: str
    created_at: int
    done_at: int | None
    recurrence: Recurrence | None
    last_completed_at: int | None = None
    position: int = 0
    uuid: str = ""
    updated_at: int = 0
    reminder_time: str | None = None
    reminder_date: str | None = None

    @property
    def is_recurring(self) -> bool:
        return self.recurrence is not None

    def due_date(self) -> date:
        """Day this task is next expected."""
        if self.recurrence is None:
            return local_day(self.created_at)
        anchor = self.last_completed_at
        return self.recurrence.advance(local_day(anchor)) if anchor else local_day(self.created_at)


@dataclass(frozen=True)
class OpenTask:
    task: Task
    due: date
    completed_today: bool

    def is_due(self, today: date) -> bool:
        return self.due <= today

    def is_overdue(self, today: date) -> bool:
        return self.due < today


class Store:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path is not None else default_db_path()
        self._memory = str(self.path) == ":memory:"
        if not self._memory:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        # Foreign keys are declared for documentation but not enforced: the v1
        # -> v2 migration relies on dropping the renamed table without
        # cascading into completions, and every delete in the app is a soft
        # delete anyway.
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()

    # ------------------------------------------------------------- migration

    def _columns(self, table: str) -> set[str]:
        return {row["name"] for row in self.conn.execute(f"PRAGMA table_info({table})")}

    def _backup(self, reason: str) -> Path | None:
        """Write a consistent copy of the database next to it (sqlite backup API)."""
        if self._memory or not self.path.exists():
            return None
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = self.path.with_name(f"{self.path.name}.bak-{reason}-{stamp}")
        dest = sqlite3.connect(str(target))
        try:
            self.conn.backup(dest)
        finally:
            dest.close()
        return target

    def _migrate(self) -> None:
        cols = self._columns("tasks")
        if "completed_at" in cols and "done_at" not in cols:
            # v1 -> v2: keep titles and completion history.
            self.conn.executescript(
                """
                ALTER TABLE tasks RENAME TO tasks_v1;
                CREATE TABLE tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    deleted_at INTEGER,
                    done_at INTEGER,
                    recurrence TEXT
                );
                INSERT INTO tasks (id, title, created_at, deleted_at, done_at, recurrence)
                    SELECT id, title, created_at, deleted_at, completed_at, NULL FROM tasks_v1;
                INSERT INTO completions (task_id, completed_at)
                    SELECT id, completed_at FROM tasks_v1 WHERE completed_at IS NOT NULL;
                DROP TABLE tasks_v1;
                """
            )
            cols = self._columns("tasks")

        if "position" not in cols:
            # v2 -> v3: manual ordering. Seed with creation order.
            self.conn.execute(
                "ALTER TABLE tasks ADD COLUMN position INTEGER NOT NULL DEFAULT 0"
            )
            self.conn.execute(
                """UPDATE tasks SET position = (
                       SELECT COUNT(*) FROM tasks t2
                       WHERE t2.created_at < tasks.created_at
                          OR (t2.created_at = tasks.created_at AND t2.id < tasks.id)
                   )"""
            )
            self.conn.commit()
            cols = self._columns("tasks")

        if "uuid" not in cols or "updated_at" not in cols or "reminder_time" not in cols:
            self._migrate_v4()
            cols = self._columns("tasks")

        self._ensure_indexes()
        self.conn.execute(
            """INSERT INTO meta (key, value) VALUES ('schema_version', ?)
               ON CONFLICT (key) DO UPDATE SET value = excluded.value""",
            (str(SCHEMA_VERSION),),
        )
        self.conn.commit()

    def _migrate_v4(self) -> None:
        """v3 -> v4: sync identity, update timestamps, reminders, completion days."""
        self._backup("pre-v4")
        cols = self._columns("tasks")
        for column, kind in (
            ("uuid", "TEXT"),
            ("updated_at", "INTEGER"),
            ("reminder_time", "TEXT"),
            ("reminder_date", "TEXT"),
        ):
            if column not in cols:
                self.conn.execute(f"ALTER TABLE tasks ADD COLUMN {column} {kind}")

        ccols = self._columns("completions")
        for column, kind in (
            ("day", "TEXT"),
            ("updated_at", "INTEGER"),
            ("deleted_at", "INTEGER"),
        ):
            if column not in ccols:
                self.conn.execute(f"ALTER TABLE completions ADD COLUMN {column} {kind}")

        # Seed task identity, update key and reminders. updated_at is the most
        # recent known activity in milliseconds, so an old database does not
        # look older than edits made after the upgrade.
        last_completion: dict[int, int] = {}
        for row in self.conn.execute(
            "SELECT task_id, MAX(completed_at) AS m FROM completions GROUP BY task_id"
        ):
            if row["m"]:
                last_completion[row["task_id"]] = row["m"]
        for row in self.conn.execute("SELECT * FROM tasks").fetchall():
            task_uuid = row["uuid"] or new_uuid()
            candidates = [row["created_at"]]
            for key in ("done_at", "deleted_at"):
                if row[key]:
                    candidates.append(row[key])
            if last_completion.get(row["id"]):
                candidates.append(last_completion[row["id"]])
            updated_at = row["updated_at"] or max(candidates) * 1000
            self.conn.execute(
                "UPDATE tasks SET uuid = ?, updated_at = ? WHERE id = ?",
                (task_uuid, updated_at, row["id"]),
            )

        # Completion days are local calendar dates of completed_at. Rows that
        # land on the same (task, day) are deduplicated, keeping the earliest.
        seen: set[tuple[int, str]] = set()
        for row in self.conn.execute(
            "SELECT * FROM completions ORDER BY completed_at, id"
        ).fetchall():
            day = row["day"] or local_day(row["completed_at"]).isoformat()
            if (row["task_id"], day) in seen:
                self.conn.execute("DELETE FROM completions WHERE id = ?", (row["id"],))
                continue
            seen.add((row["task_id"], day))
            updated_at = row["updated_at"] or row["completed_at"] * 1000
            self.conn.execute(
                "UPDATE completions SET day = ?, updated_at = ? WHERE id = ?",
                (day, updated_at, row["id"]),
            )
        self.conn.commit()

    def _ensure_indexes(self) -> None:
        self.conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_uuid ON tasks (uuid)"
        )
        self.conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_completions_task_day"
            " ON completions (task_id, day)"
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_completions_day ON completions (day)"
        )

    # ----------------------------------------------------------------- tasks

    def add(
        self, title: str, recurrence: Recurrence | None = None, when: int | None = None
    ) -> Task:
        title = title.strip()
        if not title:
            raise ValueError("task title must not be empty")
        created = when if when is not None else int(time.time())
        stamp = now_ms()
        task_uuid = new_uuid()
        cur = self.conn.execute(
            """INSERT INTO tasks (uuid, title, created_at, updated_at, recurrence, position)
               VALUES (?, ?, ?, ?, ?, COALESCE((SELECT MAX(position) + 1 FROM tasks), 0))""",
            (task_uuid, title, created, stamp, encode_recurrence(recurrence)),
        )
        self.conn.commit()
        position = self.conn.execute(
            "SELECT position FROM tasks WHERE id = ?", (cur.lastrowid,)
        ).fetchone()["position"]
        return Task(
            cur.lastrowid,
            title,
            created,
            None,
            recurrence,
            position=position,
            uuid=task_uuid,
            updated_at=stamp,
        )

    def _rows(self, where: str = "", params: tuple = ()) -> list[Task]:
        rows = self.conn.execute(
            f"""SELECT t.id, t.uuid, t.title, t.created_at, t.updated_at, t.done_at,
                       t.recurrence, t.position, t.reminder_time, t.reminder_date,
                       MAX(c.completed_at) AS last_completed_at
                  FROM tasks t
                  LEFT JOIN completions c
                    ON c.task_id = t.id AND c.deleted_at IS NULL
                 WHERE t.deleted_at IS NULL {where}
                 GROUP BY t.id
                 ORDER BY t.id""",
            params,
        ).fetchall()
        return [
            Task(
                id=r["id"],
                title=r["title"],
                created_at=r["created_at"],
                done_at=r["done_at"],
                recurrence=parse_recurrence(r["recurrence"]),
                last_completed_at=r["last_completed_at"],
                position=r["position"],
                uuid=r["uuid"] or "",
                updated_at=r["updated_at"] or 0,
                reminder_time=r["reminder_time"],
                reminder_date=r["reminder_date"],
            )
            for r in rows
        ]

    def task(self, task_id: int) -> Task | None:
        rows = self._rows("AND t.id = ?", (task_id,))
        return rows[0] if rows else None

    def task_by_uuid(self, task_uuid: str) -> Task | None:
        rows = self._rows("AND t.uuid = ?", (task_uuid,))
        return rows[0] if rows else None

    def open_tasks(self, today: date | None = None) -> list[OpenTask]:
        """Open tasks with their next due date, due ones first."""
        today = today or date.today()
        today_s = today.isoformat()
        today_done = {
            row["task_id"]
            for row in self.conn.execute(
                """SELECT DISTINCT task_id FROM completions
                    WHERE day = ? AND deleted_at IS NULL""",
                (today_s,),
            )
        }
        tasks = self._rows("AND t.done_at IS NULL")
        out = [
            OpenTask(t, t.due_date(), t.id in today_done)
            for t in tasks
            if t.is_recurring or t.id not in today_done
        ]
        out.sort(
            key=lambda o: (
                not o.is_due(today),
                o.task.position,
                o.due,
                o.task.created_at,
            )
        )
        return out

    def completed_on(self, day: date) -> list[Task]:
        day_s = day.isoformat()
        rows = self._rows(
            """AND (t.done_at >= ? AND t.done_at < ?
                   OR t.id IN (SELECT task_id FROM completions
                                WHERE day = ? AND deleted_at IS NULL))""",
            (*day_bounds(day), day_s),
        )
        seen: dict[int, Task] = {}
        for task in rows:
            seen.setdefault(task.id, task)
        completed = list(seen.values())
        completed.sort(
            key=lambda t: (
                self._last_completion_on(t.id, day)
                or t.done_at
                or day_bounds(day)[0]
            )
        )
        return completed

    def _last_completion_on(self, task_id: int, day: date) -> int | None:
        row = self.conn.execute(
            """SELECT MAX(completed_at) FROM completions
                WHERE task_id = ? AND day = ? AND deleted_at IS NULL""",
            (task_id, day.isoformat()),
        ).fetchone()
        return row[0]

    # ----------------------------------------------------------- completions

    def complete(self, task_id: int, when: int | None = None) -> None:
        task = self.conn.execute(
            "SELECT recurrence FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        if task is None:
            return
        stamp_sec = when if when is not None else int(time.time())
        day_s = local_day(stamp_sec).isoformat()
        stamp_ms = now_ms()
        existing = self.conn.execute(
            "SELECT id, deleted_at FROM completions WHERE task_id = ? AND day = ?",
            (task_id, day_s),
        ).fetchone()
        if existing is not None and existing["deleted_at"] is None:
            return
        if existing is not None:
            # Revive an un-completed day with a fresh timestamp.
            self.conn.execute(
                """UPDATE completions
                      SET completed_at = ?, updated_at = ?, deleted_at = NULL
                    WHERE id = ?""",
                (stamp_sec, stamp_ms, existing["id"]),
            )
        else:
            self.conn.execute(
                """INSERT INTO completions (task_id, day, completed_at, updated_at)
                   VALUES (?, ?, ?, ?)""",
                (task_id, day_s, stamp_sec, stamp_ms),
            )
        if task["recurrence"] is None:
            self.conn.execute(
                "UPDATE tasks SET done_at = ?, updated_at = ? WHERE id = ?",
                (stamp_sec, stamp_ms, task_id),
            )
        self.conn.commit()

    def uncomplete(self, task_id: int, day: date | None = None) -> None:
        day = day or date.today()
        stamp_ms = now_ms()
        stamp_sec = stamp_ms // 1000
        row = self.conn.execute(
            "SELECT id FROM completions WHERE task_id = ? AND day = ? AND deleted_at IS NULL",
            (task_id, day.isoformat()),
        ).fetchone()
        if row is not None:
            self.conn.execute(
                "UPDATE completions SET deleted_at = ?, updated_at = ? WHERE id = ?",
                (stamp_sec, stamp_ms, row["id"]),
            )
        task = self.conn.execute(
            "SELECT done_at FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        if (
            task is not None
            and task["done_at"] is not None
            and local_day(task["done_at"]) == day
        ):
            self.conn.execute(
                "UPDATE tasks SET done_at = NULL, updated_at = ? WHERE id = ?",
                (stamp_ms, task_id),
            )
        self.conn.commit()

    def complete_by_uuid(self, task_uuid: str, when: int | None = None) -> bool:
        task = self.task_by_uuid(task_uuid)
        if task is None:
            return False
        self.complete(task.id, when)
        return True

    def delete(self, task_id: int) -> None:
        self.conn.execute(
            """UPDATE tasks SET deleted_at = ?, updated_at = ?
                WHERE id = ? AND deleted_at IS NULL""",
            (int(time.time()), now_ms(), task_id),
        )
        self.conn.commit()

    def reorder(self, ordered_ids: list[int]) -> None:
        """Persist a manual order: position 0, 1, 2, ... for the given ids."""
        stamp = now_ms()
        current = {
            row["id"]: row["position"]
            for row in self.conn.execute("SELECT id, position FROM tasks")
        }
        for index, task_id in enumerate(ordered_ids):
            if task_id in current and current[task_id] != index:
                self.conn.execute(
                    "UPDATE tasks SET position = ?, updated_at = ? WHERE id = ?",
                    (index, stamp, task_id),
                )
        self.conn.commit()

    def rename(self, task_id: int, title: str) -> None:
        title = title.strip()
        if not title:
            return
        self.conn.execute(
            "UPDATE tasks SET title = ?, updated_at = ? WHERE id = ? AND title != ?",
            (title, now_ms(), task_id, title),
        )
        self.conn.commit()

    def set_recurrence(self, task_id: int, rec: Recurrence | None) -> None:
        stamp = now_ms()
        self.conn.execute(
            """UPDATE tasks
                  SET recurrence = ?, updated_at = ?,
                      reminder_date = CASE WHEN ? IS NULL THEN reminder_date ELSE NULL END
                WHERE id = ?""",
            (encode_recurrence(rec), stamp, encode_recurrence(rec), task_id),
        )
        self.conn.commit()

    def set_reminder(
        self,
        task_id: int,
        reminder_time: str | None,
        reminder_date: str | None = None,
    ) -> None:
        row = self.conn.execute(
            "SELECT recurrence FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        if row is None:
            return
        time_s, date_s = normalize_reminder(
            reminder_time, reminder_date, recurring=row["recurrence"] is not None
        )
        self.conn.execute(
            """UPDATE tasks SET reminder_time = ?, reminder_date = ?, updated_at = ?
                WHERE id = ?""",
            (time_s, date_s, now_ms(), task_id),
        )
        self.conn.commit()

    # -------------------------------------------------------- sync snapshot

    def export_snapshot(self) -> dict:
        """Full state in wire format (docs/sync.md): timestamps in milliseconds."""
        tasks = [
            {
                "uuid": row["uuid"],
                "title": row["title"],
                "created_at": row["created_at"] * 1000,
                "updated_at": row["updated_at"] or 0,
                "deleted_at": None if row["deleted_at"] is None else row["deleted_at"] * 1000,
                "done_at": None if row["done_at"] is None else row["done_at"] * 1000,
                "recurrence": row["recurrence"],
                "position": row["position"],
                "reminder_time": row["reminder_time"],
                "reminder_date": row["reminder_date"],
            }
            for row in self.conn.execute("SELECT * FROM tasks ORDER BY id")
            if row["uuid"]
        ]
        completions = [
            {
                "task_uuid": row["task_uuid"],
                "day": row["day"],
                "completed_at": row["completed_at"] * 1000,
                "updated_at": row["updated_at"] or 0,
                "deleted_at": None if row["deleted_at"] is None else row["deleted_at"] * 1000,
            }
            for row in self.conn.execute(
                """SELECT t.uuid AS task_uuid, c.day, c.completed_at, c.updated_at, c.deleted_at
                     FROM completions c JOIN tasks t ON t.id = c.task_id
                    WHERE c.day IS NOT NULL AND t.uuid IS NOT NULL
                    ORDER BY c.day, t.uuid"""
            )
        ]
        return {"tasks": tasks, "completions": completions}

    def apply_snapshot(self, tasks: list[dict], completions: list[dict]) -> dict:
        """Upsert a server snapshot by UUID / (task, day). Never deletes rows.

        Rows the server did not return (for example after the server lost its
        data) stay locally and are pushed again on the next sync.
        """
        inserted = updated = 0
        id_by_uuid = {
            row["uuid"]: row["id"]
            for row in self.conn.execute("SELECT id, uuid FROM tasks WHERE uuid IS NOT NULL")
        }
        try:
            for item in tasks:
                task_uuid = item.get("uuid")
                title = (item.get("title") or "").strip()
                if not isinstance(task_uuid, str) or not task_uuid or not title:
                    continue
                try:
                    recurrence = encode_recurrence(parse_recurrence(item.get("recurrence")))
                except ValueError:
                    continue
                created = int(item.get("created_at") or 0) // 1000
                updated_at = int(item.get("updated_at") or 0)
                deleted = (
                    None if item.get("deleted_at") is None else int(item["deleted_at"]) // 1000
                )
                done = None if item.get("done_at") is None else int(item["done_at"]) // 1000
                position = max(0, int(item.get("position") or 0))
                reminder_time = item.get("reminder_time")
                reminder_date = item.get("reminder_date")
                if not isinstance(reminder_time, str) or not TIME_RE.match(reminder_time):
                    reminder_time = None
                if reminder_time is None:
                    reminder_date = None
                elif recurrence is not None:
                    reminder_date = None
                elif not isinstance(reminder_date, str) or not DATE_RE.match(reminder_date):
                    reminder_date = None
                existing = id_by_uuid.get(task_uuid)
                if existing is None:
                    cur = self.conn.execute(
                        """INSERT INTO tasks (uuid, title, created_at, updated_at, deleted_at,
                                              done_at, recurrence, position,
                                              reminder_time, reminder_date)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            task_uuid,
                            title,
                            created,
                            updated_at,
                            deleted,
                            done,
                            recurrence,
                            position,
                            reminder_time,
                            reminder_date,
                        ),
                    )
                    id_by_uuid[task_uuid] = cur.lastrowid
                    inserted += 1
                else:
                    # A local edit made while the sync request was in flight
                    # has a newer updated_at: keep it, it goes out next sync.
                    row = self.conn.execute(
                        "SELECT updated_at FROM tasks WHERE id = ?", (existing,)
                    ).fetchone()
                    if row is not None and (row["updated_at"] or 0) > updated_at:
                        continue
                    self.conn.execute(
                        """UPDATE tasks SET title = ?, created_at = ?, updated_at = ?,
                               deleted_at = ?, done_at = ?, recurrence = ?, position = ?,
                               reminder_time = ?, reminder_date = ?
                           WHERE id = ?""",
                        (
                            title,
                            created,
                            updated_at,
                            deleted,
                            done,
                            recurrence,
                            position,
                            reminder_time,
                            reminder_date,
                            existing,
                        ),
                    )
                    updated += 1
            for item in completions:
                task_id = id_by_uuid.get(item.get("task_uuid"))
                day = item.get("day")
                if task_id is None or not isinstance(day, str) or not DATE_RE.match(day):
                    continue
                try:
                    date.fromisoformat(day)
                except ValueError:
                    continue
                completed = int(item.get("completed_at") or 0) // 1000
                updated_at = int(item.get("updated_at") or 0)
                deleted = (
                    None if item.get("deleted_at") is None else int(item["deleted_at"]) // 1000
                )
                # Same in-flight guard as tasks: never let an older snapshot
                # overwrite a completion that changed locally in the meantime.
                self.conn.execute(
                    """INSERT INTO completions (task_id, day, completed_at, updated_at, deleted_at)
                       VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT (task_id, day) DO UPDATE SET
                           completed_at = excluded.completed_at,
                           updated_at = excluded.updated_at,
                           deleted_at = excluded.deleted_at
                       WHERE excluded.updated_at >= COALESCE(completions.updated_at, 0)""",
                    (task_id, day, completed, updated_at, deleted),
                )
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise
        return {"tasks_inserted": inserted, "tasks_updated": updated}

    # -------------------------------------------------------------- config

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return default if row is None else row["value"]

    def set_meta(self, key: str, value: str | None) -> None:
        if value is None:
            self.conn.execute("DELETE FROM meta WHERE key = ?", (key,))
        else:
            self.conn.execute(
                """INSERT INTO meta (key, value) VALUES (?, ?)
                   ON CONFLICT (key) DO UPDATE SET value = excluded.value""",
                (key, value),
            )
        self.conn.commit()

    def device_id(self) -> str:
        """Stable per-installation id used for sync tie-breaks."""
        value = self.get_meta("device_id")
        if not value:
            value = new_uuid()
            self.set_meta("device_id", value)
        return value

    # -------------------------------------------------------- reminder log

    def sent_reminders(self) -> set[tuple[str, str]]:
        return {
            (row["task_uuid"], row["occurrence"])
            for row in self.conn.execute("SELECT task_uuid, occurrence FROM reminder_log")
        }

    def mark_reminder_sent(self, task_uuid: str, occurrence: str, fired_at: int) -> None:
        self.conn.execute(
            """INSERT OR IGNORE INTO reminder_log (task_uuid, occurrence, fired_at)
               VALUES (?, ?, ?)""",
            (task_uuid, occurrence, fired_at),
        )
        self.conn.commit()

    def prune_reminder_log(self, before_day: str) -> int:
        cur = self.conn.execute(
            "DELETE FROM reminder_log WHERE occurrence < ?", (before_day,)
        )
        self.conn.commit()
        return cur.rowcount

    # ------------------------------------------------------------------ stats

    def daily_counts(self) -> dict[date, int]:
        counts: dict[date, int] = {}
        for row in self.conn.execute(
            """SELECT day, COUNT(*) AS n FROM completions
                WHERE deleted_at IS NULL AND day IS NOT NULL
                GROUP BY day"""
        ):
            try:
                day = date.fromisoformat(row["day"])
            except ValueError:
                continue
            counts[day] = counts.get(day, 0) + int(row["n"])
        return counts

    def total_completed(self) -> int:
        return int(
            self.conn.execute(
                "SELECT COUNT(*) FROM completions WHERE deleted_at IS NULL"
            ).fetchone()[0]
        )

    @staticmethod
    def streaks(counts: dict[date, int], today: date | None = None) -> tuple[int, int]:
        """(current, best) streak of consecutive days with >=1 completion."""
        today = today or date.today()
        days = sorted(d for d, n in counts.items() if n > 0)
        if not days:
            return 0, 0

        best = run = 1
        for prev, cur in zip(days, days[1:]):
            run = run + 1 if (cur - prev).days == 1 else 1
            best = max(best, run)

        day_set = set(days)
        cursor = today if today in day_set else today - timedelta(days=1)
        current = 0
        while cursor in day_set:
            current += 1
            cursor -= timedelta(days=1)
        return current, best

    def counts_between(self, start: date, end: date) -> int:
        return sum(n for d, n in self.daily_counts().items() if start <= d <= end)

    def close(self) -> None:
        self.conn.close()
