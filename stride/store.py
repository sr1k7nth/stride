"""SQLite storage, recurrence and statistics for Stride."""

from __future__ import annotations

import calendar
import json
import os
import sqlite3
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

# --------------------------------------------------------------------- schema

SCHEMA_VERSION = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT    NOT NULL,
    created_at  INTEGER NOT NULL,
    deleted_at  INTEGER,
    done_at     INTEGER,          -- one-off tasks only
    recurrence  TEXT,             -- NULL for one-off tasks
    position    INTEGER NOT NULL DEFAULT 0  -- manual order
);
CREATE TABLE IF NOT EXISTS completions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id      INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    completed_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_completions_time ON completions (completed_at);
CREATE INDEX IF NOT EXISTS idx_completions_task ON completions (task_id, completed_at);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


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
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()

    # ------------------------------------------------------------- migration

    def _migrate(self) -> None:
        cols = {row["name"] for row in self.conn.execute("PRAGMA table_info(tasks)")}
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
            cols = {
                row["name"] for row in self.conn.execute("PRAGMA table_info(tasks)")
            }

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

    # ----------------------------------------------------------------- tasks

    def add(
        self, title: str, recurrence: Recurrence | None = None, when: int | None = None
    ) -> Task:
        title = title.strip()
        if not title:
            raise ValueError("task title must not be empty")
        now = when if when is not None else int(time.time())
        cur = self.conn.execute(
            """INSERT INTO tasks (title, created_at, recurrence, position)
               VALUES (?, ?, ?, COALESCE((SELECT MAX(position) + 1 FROM tasks), 0))""",
            (title, now, encode_recurrence(recurrence)),
        )
        self.conn.commit()
        return Task(cur.lastrowid, title, now, None, recurrence)

    def _rows(self, where: str = "", params: tuple = ()) -> list[Task]:
        rows = self.conn.execute(
            f"""SELECT t.id, t.title, t.created_at, t.done_at, t.recurrence,
                       t.position, MAX(c.completed_at) AS last_completed_at
                  FROM tasks t
                  LEFT JOIN completions c ON c.task_id = t.id
                 WHERE t.deleted_at IS NULL {where}
                 GROUP BY t.id""",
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
            )
            for r in rows
        ]

    def open_tasks(self, today: date | None = None) -> list[OpenTask]:
        """Open tasks with their next due date, due ones first."""
        today = today or date.today()
        start, end = day_bounds(today)
        today_done = {
            row["task_id"]
            for row in self.conn.execute(
                "SELECT DISTINCT task_id FROM completions WHERE completed_at >= ? AND completed_at < ?",
                (start, end),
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
        start, end = day_bounds(day)
        rows = self._rows(
            """AND (t.done_at >= ? AND t.done_at < ?)
               OR t.id IN (SELECT task_id FROM completions
                            WHERE completed_at >= ? AND completed_at < ?)""",
            (start, end, start, end),
        )
        # One row per task, exactly like the completion log.
        seen: dict[int, Task] = {}
        for task in rows:
            seen.setdefault(task.id, task)
        completed = list(seen.values())
        completed.sort(key=lambda t: self._last_completion_on(t.id, day) or start)
        return completed

    def _last_completion_on(self, task_id: int, day: date) -> int | None:
        start, end = day_bounds(day)
        row = self.conn.execute(
            """SELECT MAX(completed_at) FROM completions
                WHERE task_id = ? AND completed_at >= ? AND completed_at < ?""",
            (task_id, start, end),
        ).fetchone()
        return row[0]

    # ----------------------------------------------------------- completions

    def complete(self, task_id: int, when: int | None = None) -> None:
        now = when if when is not None else int(time.time())
        day = local_day(now)
        start, end = day_bounds(day)
        already = self.conn.execute(
            """SELECT 1 FROM completions
                WHERE task_id = ? AND completed_at >= ? AND completed_at < ?""",
            (task_id, start, end),
        ).fetchone()
        if already:
            return
        self.conn.execute(
            "INSERT INTO completions (task_id, completed_at) VALUES (?, ?)",
            (task_id, now),
        )
        task = self.conn.execute(
            "SELECT recurrence FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        if task and task["recurrence"] is None:
            self.conn.execute(
                "UPDATE tasks SET done_at = ? WHERE id = ?", (now, task_id)
            )
        self.conn.commit()

    def uncomplete(self, task_id: int, day: date | None = None) -> None:
        day = day or date.today()
        start, end = day_bounds(day)
        self.conn.execute(
            """DELETE FROM completions
                WHERE task_id = ? AND completed_at >= ? AND completed_at < ?""",
            (task_id, start, end),
        )
        self.conn.execute(
            "UPDATE tasks SET done_at = NULL WHERE id = ? AND done_at >= ? AND done_at < ?",
            (task_id, start, end),
        )
        self.conn.commit()

    def delete(self, task_id: int) -> None:
        self.conn.execute(
            "UPDATE tasks SET deleted_at = ? WHERE id = ?", (int(time.time()), task_id)
        )
        self.conn.commit()

    def reorder(self, ordered_ids: list[int]) -> None:
        """Persist a manual order: position 0, 1, 2, ... for the given ids."""
        self.conn.executemany(
            "UPDATE tasks SET position = ? WHERE id = ?",
            [(index, task_id) for index, task_id in enumerate(ordered_ids)],
        )
        self.conn.commit()

    def rename(self, task_id: int, title: str) -> None:
        title = title.strip()
        if title:
            self.conn.execute(
                "UPDATE tasks SET title = ? WHERE id = ?", (title, task_id)
            )
            self.conn.commit()

    def set_recurrence(self, task_id: int, rec: Recurrence | None) -> None:
        self.conn.execute(
            "UPDATE tasks SET recurrence = ? WHERE id = ?",
            (encode_recurrence(rec), task_id),
        )
        self.conn.commit()

    # ------------------------------------------------------------------ stats

    def daily_counts(self) -> dict[date, int]:
        rows = self.conn.execute(
            "SELECT completed_at FROM completions"
        ).fetchall()
        counts: dict[date, int] = {}
        for (ts,) in rows:
            day = local_day(ts)
            counts[day] = counts.get(day, 0) + 1
        return counts

    def total_completed(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM completions").fetchone()[0])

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
