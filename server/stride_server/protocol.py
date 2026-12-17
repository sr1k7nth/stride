"""Wire format for the sync API: validation and normalisation.

Everything that enters the server passes through here, so the store only
ever sees canonical records. Timestamps are integer milliseconds since the
Unix epoch; calendar days are ``YYYY-MM-DD`` strings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from .recurrence import encode_recurrence, parse_recurrence

MAX_TITLE = 1000
MAX_UUID = 64
MAX_ENDPOINT = 2048
MAX_TASKS = 100_000
MAX_COMPLETIONS = 500_000

TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class ValidationError(ValueError):
    """A request or record failed validation."""


@dataclass(frozen=True)
class SyncRequest:
    device_id: str
    tasks: list[dict[str, Any]]
    completions: list[dict[str, Any]]


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _int(value: Any, field: str) -> int:
    if not _is_int(value) or value < 0:
        raise ValidationError(f"{field} must be a non-negative integer")
    return int(value)


def _optional_int(value: Any, field: str) -> int | None:
    if value is None:
        return None
    return _int(value, field)


def _identifier(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a string")
    value = value.strip()
    if not value:
        raise ValidationError(f"{field} must not be empty")
    if len(value) > MAX_UUID:
        raise ValidationError(f"{field} is too long (max {MAX_UUID})")
    return value


def _day(value: Any, field: str, *, required: bool = False) -> str | None:
    if value is None:
        if required:
            raise ValidationError(f"{field} is required")
        return None
    if not isinstance(value, str) or not DATE_RE.match(value):
        raise ValidationError(f"{field} must be a YYYY-MM-DD date")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValidationError(f"{field} is not a valid date") from None
    return value


def _time(value: Any, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not TIME_RE.match(value):
        raise ValidationError(f"{field} must be HH:MM (24-hour)")
    return value


def normalize_device_id(value: Any) -> str:
    return _identifier(value, "device_id")


def normalize_task(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValidationError("each task must be an object")
    uuid = _identifier(raw.get("uuid"), "task.uuid")
    title = raw.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ValidationError(f"task {uuid}: title must be a non-empty string")
    title = title.strip()
    if len(title) > MAX_TITLE:
        raise ValidationError(f"task {uuid}: title is too long (max {MAX_TITLE})")
    recurrence_raw = raw.get("recurrence")
    if recurrence_raw in (None, ""):
        recurrence = None
    elif isinstance(recurrence_raw, str):
        try:
            recurrence = encode_recurrence(parse_recurrence(recurrence_raw))
        except ValueError as exc:
            raise ValidationError(f"task {uuid}: recurrence: {exc}") from None
    else:
        raise ValidationError(f"task {uuid}: recurrence must be a string or null")
    position = raw.get("position", 0)
    if not _is_int(position) or position < 0:
        raise ValidationError(f"task {uuid}: position must be a non-negative integer")
    reminder_time = _time(raw.get("reminder_time"), f"task {uuid}: reminder_time")
    reminder_date = _day(raw.get("reminder_date"), f"task {uuid}: reminder_date")
    if recurrence is not None and reminder_date is not None:
        raise ValidationError(
            f"task {uuid}: reminder_date is only allowed for one-off tasks"
        )
    if reminder_date is not None and reminder_time is None:
        raise ValidationError(f"task {uuid}: reminder_date requires reminder_time")
    return {
        "uuid": uuid,
        "title": title,
        "created_at": _int(raw.get("created_at"), f"task {uuid}: created_at"),
        "updated_at": _int(raw.get("updated_at"), f"task {uuid}: updated_at"),
        "deleted_at": _optional_int(raw.get("deleted_at"), f"task {uuid}: deleted_at"),
        "done_at": _optional_int(raw.get("done_at"), f"task {uuid}: done_at"),
        "recurrence": recurrence,
        "position": int(position),
        "reminder_time": reminder_time,
        "reminder_date": reminder_date,
    }


def normalize_completion(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValidationError("each completion must be an object")
    task_uuid = _identifier(raw.get("task_uuid"), "completion.task_uuid")
    day = _day(raw.get("day"), f"completion {task_uuid}: day", required=True)
    return {
        "task_uuid": task_uuid,
        "day": day,
        "completed_at": _int(
            raw.get("completed_at"), f"completion {task_uuid}/{day}: completed_at"
        ),
        "updated_at": _int(
            raw.get("updated_at"), f"completion {task_uuid}/{day}: updated_at"
        ),
        "deleted_at": _optional_int(
            raw.get("deleted_at"), f"completion {task_uuid}/{day}: deleted_at"
        ),
    }


def parse_sync_body(body: Any) -> SyncRequest:
    if not isinstance(body, dict):
        raise ValidationError("request body must be a JSON object")
    device_id = normalize_device_id(body.get("device_id"))
    raw_tasks = body.get("tasks", [])
    raw_completions = body.get("completions", [])
    if not isinstance(raw_tasks, list):
        raise ValidationError("tasks must be a list")
    if not isinstance(raw_completions, list):
        raise ValidationError("completions must be a list")
    if len(raw_tasks) > MAX_TASKS:
        raise ValidationError(f"too many tasks (max {MAX_TASKS})")
    if len(raw_completions) > MAX_COMPLETIONS:
        raise ValidationError(f"too many completions (max {MAX_COMPLETIONS})")
    tasks = [normalize_task(t) for t in raw_tasks]
    seen: set[str] = set()
    for task in tasks:
        if task["uuid"] in seen:
            raise ValidationError(f"duplicate task uuid in snapshot: {task['uuid']}")
        seen.add(task["uuid"])
    completions = [normalize_completion(c) for c in raw_completions]
    seen_keys: set[tuple[str, str]] = set()
    for completion in completions:
        key = (completion["task_uuid"], completion["day"])
        if key in seen_keys:
            raise ValidationError(
                f"duplicate completion in snapshot: {key[0]} on {key[1]}"
            )
        seen_keys.add(key)
    return SyncRequest(device_id=device_id, tasks=tasks, completions=completions)


def normalize_push_registration(body: Any) -> tuple[str, str | None]:
    """Return (device_id, endpoint); an empty/null endpoint unregisters push."""
    if not isinstance(body, dict):
        raise ValidationError("request body must be a JSON object")
    device_id = normalize_device_id(body.get("device_id"))
    endpoint = body.get("endpoint")
    if endpoint is None or endpoint == "":
        return device_id, None
    if not isinstance(endpoint, str):
        raise ValidationError("endpoint must be a string or null")
    endpoint = endpoint.strip()
    if len(endpoint) > MAX_ENDPOINT:
        raise ValidationError(f"endpoint is too long (max {MAX_ENDPOINT})")
    if not (endpoint.startswith("https://") or endpoint.startswith("http://")):
        raise ValidationError("endpoint must start with http:// or https://")
    if any(ch.isspace() for ch in endpoint):
        raise ValidationError("endpoint must not contain whitespace")
    return device_id, endpoint
