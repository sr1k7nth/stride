"""Recurrence rules; the wire encoding matches the desktop app's store.py.

One-off tasks have no recurrence. Recurring tasks use one of ``daily``,
``weekdays``, ``weekly``, ``biweekly``, ``monthly`` or ``every:N`` (N >= 2).
This is a deliberate copy of the desktop logic so the server stays
dependency-free; see docs/sync.md.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta

MONTHLY, WEEKLY, BIWEEKLY = "monthly", "weekly", "biweekly"
DAILY, WEEKDAYS = "daily", "weekdays"
INTERVAL = "every"
KINDS = (DAILY, WEEKDAYS, WEEKLY, BIWEEKLY, MONTHLY)
_INTERVAL_RE = re.compile(r"^every:([0-9]+)$")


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
            return d + timedelta(days=self.interval)
        raise ValueError(f"unknown recurrence kind: {self.kind!r}")


def _add_month(d: date) -> date:
    month = d.month % 12 + 1
    year = d.year + (1 if d.month == 12 else 0)
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def parse_recurrence(value: str | None) -> Recurrence | None:
    """Parse the stored/wire encoding. Rejects anything non-canonical."""
    if value is None or value == "":
        return None
    match = _INTERVAL_RE.match(value)
    if match:
        n = int(match.group(1))
        if n < 2:
            raise ValueError(f"interval recurrence must be at least every:2, got {value!r}")
        return Recurrence(INTERVAL, n)
    if value not in KINDS:
        raise ValueError(f"unknown recurrence: {value!r}")
    return Recurrence(value)


def encode_recurrence(rec: Recurrence | None) -> str | None:
    if rec is None:
        return None
    if rec.kind == INTERVAL:
        return f"{INTERVAL}:{rec.interval}"
    return rec.kind
