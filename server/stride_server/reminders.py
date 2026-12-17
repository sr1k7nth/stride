"""Reminder scheduling: when due, dedupe, push."""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .push import PushSender
from .recurrence import parse_recurrence
from .store import ServerStore, now_ms

logger = logging.getLogger("stride_server.reminders")

DAY_MS = 86_400_000


def resolve_tz(name: str | None) -> Any:
    """Resolve STRIDE_TZ; empty falls back to TZ, /etc/localtime, then the
    current fixed offset. IANA zones are preferred so DST is followed."""
    if name:
        try:
            return ZoneInfo(name)
        except ZoneInfoNotFoundError:
            raise ValueError(f"unknown timezone: {name!r}") from None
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
    except (OSError, ZoneInfoNotFoundError):
        pass
    return datetime.now().astimezone().tzinfo


def local_date(ms: int, tz: Any) -> date:
    return datetime.fromtimestamp(ms / 1000, tz).date()


def occurrence_ms(day: date, hhmm: str, tz: Any) -> int:
    hour, minute = (int(part) for part in hhmm.split(":"))
    return int(datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz).timestamp() * 1000)


def due_reminders(
    tasks: Iterable[dict[str, Any]],
    completions: Iterable[dict[str, Any]],
    tz: Any,
    at_ms: int,
    already_sent: set[tuple[str, str]] | frozenset[tuple[str, str]] = frozenset(),
    window_ms: int = DAY_MS,
) -> list[dict[str, Any]]:
    """Reminder payloads that should fire now.

    Rules (docs/sync.md):
    - one-off: fires at reminder_date + reminder_time once, unless done/deleted
    - recurring: the task's due date is the next occurrence after its last
      completion (or the creation day if never completed). From that day on
      the task is due until completed, and the reminder rings at reminder_time
      on each day it is due and not completed that day. Its occurrence is
      therefore simply the local calendar day it fires on.
    - late firing: one-off reminders have one window (24h) after the scheduled
      moment; recurring reminders catch up on the same local day only, since
      the next day has its own reminder
    - tasks created after the scheduled moment do not fire for it
    - a reminder is never emitted twice for the same (task_uuid, occurrence)
    """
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
        if not hhmm:
            continue
        try:
            recurrence = parse_recurrence(task.get("recurrence"))
        except ValueError:
            continue
        uuid = task["uuid"]
        if recurrence is None:
            if not task.get("reminder_date"):
                continue
            occurrence = date.fromisoformat(task["reminder_date"])
            if task.get("done_at") is not None:
                continue
            if (uuid, occurrence.isoformat()) in live_days:
                continue
        else:
            anchor = last_day.get(uuid)
            created = local_date(task["created_at"], tz)
            due = recurrence.advance(date.fromisoformat(anchor)) if anchor else created
            if due > today:
                continue
            occurrence = today
            if (uuid, occurrence.isoformat()) in live_days:
                continue
        key = (uuid, occurrence.isoformat())
        if key in already_sent:
            continue
        scheduled = occurrence_ms(occurrence, hhmm, tz)
        if at_ms < scheduled or at_ms >= scheduled + window_ms:
            continue
        if task["created_at"] > scheduled:
            # The task did not exist yet at the scheduled moment: the user
            # just created it with a time that had already passed.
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


@dataclass
class ReminderScheduler:
    store: ServerStore
    push: PushSender
    tz: Any
    interval: float = 30.0
    keep_days: int = 7
    _stop: threading.Event = field(default_factory=threading.Event, init=False)
    _thread: threading.Thread | None = field(default=None, init=False)

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, name="stride-reminders", daemon=True
        )
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - keep the scheduler alive
                logger.exception("reminder tick failed")
            if self._stop.wait(self.interval):
                return

    def tick(self, at_ms: int | None = None) -> list[dict[str, Any]]:
        """Fire due reminders once. Returns the payloads that were sent."""
        at = now_ms() if at_ms is None else at_ms
        snapshot = self.store.snapshot()
        sent = self.store.sent_reminders()
        due = due_reminders(snapshot.tasks, snapshot.completions, self.tz, at, sent)
        subscribers = self.store.push_subscribers()
        for reminder in due:
            self.store.mark_reminder_sent(
                reminder["task_uuid"], reminder["occurrence"], at
            )
            logger.info(
                "reminder %s for %s on %s",
                reminder["title"],
                reminder["task_uuid"],
                reminder["occurrence"],
            )
            for _device_id, endpoint in subscribers:
                self.push.send(endpoint, reminder)
        cutoff = (local_date(at, self.tz) - timedelta(days=self.keep_days)).isoformat()
        self.store.prune_sent_reminders(cutoff)
        return due
