"""Desktop reminder rules and scheduler (no GTK imports: unit-testable).

Mirrors the server's reminder rules (docs/sync.md) in the device's local
timezone. The desktop app ticks a ReminderScheduler on a timer and turns each
returned reminder into a GNotification. Identities are logged in the local
``reminder_log`` table so a reminder is never shown twice.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .store import Store, local_day, now_ms

DAY_MS = 86_400_000
KEEP_DAYS = 7


def resolve_local_tz() -> tzinfo:
    """Best-effort local IANA zone (TZ, /etc/localtime), else fixed offset."""
    env_tz = os.environ.get("TZ", "").strip().lstrip(":")
    if env_tz:
        try:
            return ZoneInfo(env_tz)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    try:
        target = str(Path("/etc/localtime").resolve())
        marker = "/zoneinfo/"
        if marker in target:
            return ZoneInfo(target.split(marker, 1)[1])
    except (OSError, ZoneInfoNotFoundError, ValueError):
        pass
    return datetime.now().astimezone().tzinfo or ZoneInfo("UTC")


def local_date(ms: int, tz: tzinfo) -> date:
    return datetime.fromtimestamp(ms / 1000, tz).date()


def occurrence_ms(day: date, hhmm: str, tz: tzinfo) -> int:
    hour, minute = (int(part) for part in hhmm.split(":"))
    return int(datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz).timestamp() * 1000)


def notification_tag(task_uuid: str, occurrence: str) -> str:
    """Shared identity for local reminders, e.g. ``stride:<uuid>:2026-12-17``."""
    return f"stride:{task_uuid}:{occurrence}"


def due_reminders(
    tasks: Iterable[dict[str, Any]],
    completions: Iterable[dict[str, Any]],
    tz: tzinfo,
    at_ms: int,
    already_sent: Iterable[tuple[str, str]] = (),
    window_ms: int = DAY_MS,
) -> list[dict[str, Any]]:
    """Reminder payloads due at ``at_ms`` (same shape as the push payload)."""
    sent = set(already_sent)
    live_days: set[tuple[str, str]] = set()
    last_day: dict[str, str] = {}
    for completion in completions:
        if completion.get("deleted_at") is not None:
            continue
        key = (completion["task_uuid"], completion["day"])
        live_days.add(key)
        if completion["day"] > last_day.get(completion["task_uuid"], ""):
            last_day[completion["task_uuid"]] = completion["day"]

    today = local_date(at_ms, tz)
    out: list[dict[str, Any]] = []
    for task in tasks:
        if task.get("deleted_at") is not None:
            continue
        hhmm = task.get("reminder_time")
        recurrence = task.get("recurrence")
        if not hhmm:
            continue
        parsed = None
        if recurrence:
            from .store import parse_recurrence

            try:
                parsed = parse_recurrence(recurrence)
            except ValueError:
                continue
        uuid = task["uuid"]

        if parsed is None:
            if not task.get("reminder_date"):
                continue
            try:
                occurrence = date.fromisoformat(task["reminder_date"])
            except ValueError:
                continue
            if task.get("done_at") is not None:
                continue
            if (uuid, occurrence.isoformat()) in live_days:
                continue
        else:
            anchor = last_day.get(uuid)
            created = local_date(task["created_at"], tz)
            due = parsed.advance(date.fromisoformat(anchor)) if anchor else created
            if due > today:
                continue
            occurrence = today
            if (uuid, occurrence.isoformat()) in live_days:
                continue

        key = (uuid, occurrence.isoformat())
        if key in sent:
            continue
        scheduled = occurrence_ms(occurrence, hhmm, tz)
        if at_ms < scheduled or at_ms >= scheduled + window_ms:
            continue
        if task["created_at"] > scheduled:
            # Created after the scheduled moment (e.g. a 09:00 reminder added
            # at 10:00): do not fire for this occurrence.
            continue
        out.append(
            {
                "type": "reminder",
                "task_uuid": uuid,
                "occurrence": occurrence.isoformat(),
                "title": task["title"],
                "reminder_time": hhmm,
            }
        )
    out.sort(key=lambda item: (item["occurrence"], item["reminder_time"], item["task_uuid"]))
    return out


def format_reminder(reminder: dict[str, Any]) -> tuple[str, str]:
    """(notification title, body) for a reminder payload."""
    title = reminder.get("title") or "Stride"
    return title, f"Reminder · {reminder.get('reminder_time', '')}"


class ReminderScheduler:
    """Store-backed ticker shared by the GTK window and tests."""

    def __init__(self, store: Store, tz: tzinfo | None = None, window_ms: int = DAY_MS):
        self.store = store
        self.tz = tz or resolve_local_tz()
        self.window_ms = window_ms

    def tick(self, at_ms: int | None = None) -> list[dict[str, Any]]:
        at = now_ms() if at_ms is None else at_ms
        snapshot = self.store.export_snapshot()
        due = due_reminders(
            snapshot["tasks"],
            snapshot["completions"],
            self.tz,
            at,
            self.store.sent_reminders(),
            self.window_ms,
        )
        for reminder in due:
            self.store.mark_reminder_sent(reminder["task_uuid"], reminder["occurrence"], at)
        cutoff = (local_date(at, self.tz) - timedelta(days=KEEP_DAYS)).isoformat()
        self.store.prune_reminder_log(cutoff)
        return due


__all__ = [
    "DAY_MS",
    "ReminderScheduler",
    "due_reminders",
    "format_reminder",
    "local_date",
    "notification_tag",
    "occurrence_ms",
    "resolve_local_tz",
]
