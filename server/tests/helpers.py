"""Shared builders for server tests."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from stride_server.protocol import normalize_completion, normalize_task

# UTC+05:30 with no DST: local dates and times are unambiguous in tests.
TZ = ZoneInfo("Asia/Kolkata")


def ms(year: int, month: int, day: int, hour: int = 0, minute: int = 0, second: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, second, tzinfo=TZ).timestamp() * 1000)


def raw_task(uuid: str = "t1", **overrides) -> dict:
    base = {
        "uuid": uuid,
        "title": f"Task {uuid}",
        "created_at": ms(2026, 12, 17, 8),
        "updated_at": ms(2026, 12, 17, 8),
        "deleted_at": None,
        "done_at": None,
        "recurrence": None,
        "position": 0,
        "reminder_time": None,
        "reminder_date": None,
    }
    base.update(overrides)
    return base


def task(uuid: str = "t1", **overrides) -> dict:
    return normalize_task(raw_task(uuid, **overrides))


def completion(task_uuid: str = "t1", day: str = "2026-12-17", **overrides) -> dict:
    base = {
        "task_uuid": task_uuid,
        "day": day,
        "completed_at": ms(2026, 12, 17, 9),
        "updated_at": ms(2026, 12, 17, 9),
        "deleted_at": None,
    }
    base.update(overrides)
    return normalize_completion(base)


class FakePush:
    def __init__(self):
        self.sent: list[tuple[str, dict]] = []

    def send(self, endpoint: str, payload: dict) -> None:
        self.sent.append((endpoint, payload))

    def close(self) -> None:
        pass
