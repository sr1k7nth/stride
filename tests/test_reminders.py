import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from stride.reminders import (
    DAY_MS,
    ReminderScheduler,
    due_reminders,
    format_reminder,
    notification_tag,
    occurrence_ms,
)
from stride.store import DAILY, INTERVAL, WEEKLY, Recurrence, Store

TZ = timezone.utc


def ts(day: date, hour: int = 8, minute: int = 0) -> int:
    return int(datetime(day.year, day.month, day.day, hour, minute, tzinfo=TZ).timestamp() * 1000)


def task(**overrides):
    base = {
        "uuid": "task-1",
        "title": "Water plants",
        "created_at": ts(date(2026, 12, 10), 8),
        "updated_at": ts(date(2026, 12, 10), 8),
        "deleted_at": None,
        "done_at": None,
        "recurrence": None,
        "position": 0,
        "reminder_time": None,
        "reminder_date": None,
    }
    base.update(overrides)
    return base


class DueRemindersTest(unittest.TestCase):
    def test_one_off_fires_once_at_scheduled_moment(self):
        t = task(reminder_time="09:00", reminder_date="2026-12-17")
        at = occurrence_ms(date(2026, 12, 17), "09:00", TZ)
        self.assertEqual(due_reminders([t], [], TZ, at - 1), [])
        due = due_reminders([t], [], TZ, at)
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0]["type"], "reminder")
        self.assertEqual(due[0]["occurrence"], "2026-12-17")
        self.assertEqual(due[0]["task_uuid"], "task-1")
        self.assertEqual(due[0]["reminder_time"], "09:00")
        self.assertEqual(due_reminders([t], [], TZ, at, {("task-1", "2026-12-17")}), [])

    def test_one_off_requires_date(self):
        t = task(reminder_time="09:00", reminder_date=None)
        at = occurrence_ms(date(2026, 12, 17), "09:00", TZ)
        self.assertEqual(due_reminders([t], [], TZ, at), [])

    def test_one_off_skipped_when_done_or_deleted(self):
        at = occurrence_ms(date(2026, 12, 17), "09:00", TZ)
        done = task(reminder_time="09:00", reminder_date="2026-12-17", done_at=at - 1000)
        deleted = task(reminder_time="09:00", reminder_date="2026-12-17", deleted_at=at - 1000)
        completed = task(reminder_time="09:00", reminder_date="2026-12-17")
        comp = {"task_uuid": "task-1", "day": "2026-12-17", "completed_at": at - 1000,
                "updated_at": at - 1000, "deleted_at": None}
        self.assertEqual(due_reminders([done], [], TZ, at), [])
        self.assertEqual(due_reminders([deleted], [], TZ, at), [])
        self.assertEqual(due_reminders([completed], [comp], TZ, at), [])

    def test_one_off_catches_up_for_24_hours(self):
        t = task(reminder_time="09:00", reminder_date="2026-12-17")
        scheduled = occurrence_ms(date(2026, 12, 17), "09:00", TZ)
        self.assertEqual(len(due_reminders([t], [], TZ, scheduled + DAY_MS - 1)), 1)
        self.assertEqual(due_reminders([t], [], TZ, scheduled + DAY_MS), [])

    def test_task_created_after_scheduled_moment_does_not_fire(self):
        scheduled = occurrence_ms(date(2026, 12, 17), "09:00", TZ)
        t = task(
            created_at=scheduled + 60_000,
            updated_at=scheduled + 60_000,
            reminder_time="09:00",
            reminder_date="2026-12-17",
        )
        self.assertEqual(due_reminders([t], [], TZ, scheduled + 120_000), [])

    def test_recurring_daily_due_on_creation_day_and_rings_when_uncompleted(self):
        t = task(
            recurrence="daily",
            reminder_time="09:00",
            created_at=ts(date(2026, 12, 17), 8),
            updated_at=ts(date(2026, 12, 17), 8),
        )
        at = occurrence_ms(date(2026, 12, 17), "09:00", TZ)
        self.assertEqual(due_reminders([t], [], TZ, at - 1), [])
        due = due_reminders([t], [], TZ, at)
        self.assertEqual([d["occurrence"] for d in due], ["2026-12-17"])

    def test_recurring_skipped_when_completed_that_day(self):
        t = task(
            recurrence="daily",
            reminder_time="09:00",
            created_at=ts(date(2026, 12, 17), 8),
            updated_at=ts(date(2026, 12, 17), 8),
        )
        comp = {"task_uuid": "task-1", "day": "2026-12-17", "completed_at": 1,
                "updated_at": 1, "deleted_at": None}
        at = occurrence_ms(date(2026, 12, 17), "09:00", TZ)
        self.assertEqual(due_reminders([t], [comp], TZ, at), [])
        # A tombstoned completion does not count: the reminder fires again.
        tomb = dict(comp, deleted_at=2)
        self.assertEqual(len(due_reminders([t], [tomb], TZ, at)), 1)

    def test_recurring_catch_up_same_day_only(self):
        t = task(
            recurrence="daily",
            reminder_time="09:00",
            created_at=ts(date(2026, 12, 16), 8),
            updated_at=ts(date(2026, 12, 16), 8),
        )
        at = occurrence_ms(date(2026, 12, 17), "23:59", TZ)
        self.assertEqual(len(due_reminders([t], [], TZ, at)), 1)
        # Just after midnight on the 18th the 17th's occurrence is gone; the
        # 18th's own reminder is not due yet at 00:00.
        after = occurrence_ms(date(2026, 12, 18), "00:00", TZ)
        self.assertEqual(due_reminders([t], [], TZ, after), [])

    def test_recurring_weekly_not_due_before_next_occurrence(self):
        # Completed on Thu 2026-12-10 -> next due Thu 2026-12-17.
        t = task(
            recurrence="weekly",
            reminder_time="09:00",
            created_at=ts(date(2026, 12, 1), 8),
            updated_at=ts(date(2026, 12, 10), 8),
        )
        comp = {"task_uuid": "task-1", "day": "2026-12-10", "completed_at": ts(date(2026, 12, 10), 8),
                "updated_at": ts(date(2026, 12, 10), 8), "deleted_at": None}
        before = occurrence_ms(date(2026, 12, 16), "09:00", TZ)
        on_due = occurrence_ms(date(2026, 12, 17), "09:00", TZ)
        self.assertEqual(due_reminders([t], [comp], TZ, before), [])
        due = due_reminders([t], [comp], TZ, on_due)
        self.assertEqual([d["occurrence"] for d in due], ["2026-12-17"])

    def test_recurring_overdue_rings_each_day(self):
        t = task(
            recurrence="every:3",
            reminder_time="09:00",
            created_at=ts(date(2026, 12, 10), 8),
            updated_at=ts(date(2026, 12, 10), 8),
        )
        due_day = date(2026, 12, 10)  # never completed: due from creation day on
        self.assertEqual(due_reminders([t], [], TZ, occurrence_ms(due_day - timedelta(days=1), "12:00", TZ)), [])
        self.assertEqual(due_reminders([t], [], TZ, occurrence_ms(due_day, "08:59", TZ)), [])
        self.assertEqual(len(due_reminders([t], [], TZ, occurrence_ms(due_day, "09:00", TZ))), 1)
        self.assertEqual(len(due_reminders([t], [], TZ, occurrence_ms(due_day + timedelta(days=1), "09:00", TZ))), 1)

    def test_deleted_and_no_reminder_ignored(self):
        at = occurrence_ms(date(2026, 12, 17), "09:00", TZ)
        no_time = task(recurrence="daily")
        deleted = task(recurrence="daily", reminder_time="09:00", deleted_at=1)
        self.assertEqual(due_reminders([no_time, deleted], [], TZ, at), [])

    def test_tag_and_format(self):
        self.assertEqual(notification_tag("abc", "2026-12-17"), "stride:abc:2026-12-17")
        title, body = format_reminder({"title": "Stretch", "reminder_time": "07:30"})
        self.assertEqual(title, "Stretch")
        self.assertIn("07:30", body)


class ReminderSchedulerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "stride.db")
        self.store.set_meta("device_id", "test-device")
        self.scheduler = ReminderScheduler(self.store, tz=TZ)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_tick_marks_sent_and_never_fires_twice(self):
        when = date(2026, 12, 17)
        task = self.store.add("Stretch", when=int(datetime(2026, 12, 17, 7, 0, tzinfo=TZ).timestamp()))
        self.store.set_reminder(task.id, "07:30")
        # A second set persists normally; adjust to a future one-off reminder.
        # A one-off reminder needs a date to fire.
        self.store.set_reminder(task.id, "07:30", "2026-12-17")
        at = occurrence_ms(when, "07:30", TZ)
        # The task was created at 07:00 on the due day, after the reminder was
        # configured; created_at (07:00) <= scheduled (07:30), so this fires.
        fired = self.scheduler.tick(at)
        # The task was created 07:00 local; reminder set via UI only at test
        # time, so created_at is in the past relative to 07:30.
        self.assertEqual([r["title"] for r in fired], ["Stretch"])
        self.assertEqual(self.scheduler.tick(at), [])
        self.assertEqual(self.scheduler.tick(at + 60_000), [])
        self.assertIn((fired[0]["task_uuid"], "2026-12-17"), self.store.sent_reminders())

    def test_completing_before_time_suppresses_reminder(self):
        when = date(2026, 12, 17)
        created = int(datetime(2026, 12, 17, 7, 0, tzinfo=TZ).timestamp())
        task = self.store.add("Stretch", when=created)
        self.store.set_reminder(task.id, "07:30")
        self.store.set_reminder(task.id, "07:30", "2026-12-17")
        # Complete at 07:15 local (before the 07:30 reminder).
        self.store.complete(task.id, when=int(datetime(2026, 12, 17, 7, 15, tzinfo=TZ).timestamp()))
        self.assertEqual(self.scheduler.tick(occurrence_ms(when, "07:30", TZ)), [])

    def test_recurring_reminder_through_store(self):
        created = int(datetime(2026, 12, 17, 8, 0, tzinfo=TZ).timestamp())
        task = self.store.add("Stretch", Recurrence(DAILY), when=created)
        self.store.set_reminder(task.id, "09:00")
        self.assertEqual(task.reminder_date, None)
        fired = self.scheduler.tick(occurrence_ms(date(2026, 12, 17), "09:00", TZ))
        self.assertEqual(len(fired), 1)
        self.assertEqual(fired[0]["occurrence"], "2026-12-17")
        # Next day, still uncompleted -> fires again with a new occurrence.
        fired2 = self.scheduler.tick(occurrence_ms(date(2026, 12, 18), "09:00", TZ))
        self.assertEqual([r["occurrence"] for r in fired2], ["2026-12-18"])

    def test_prunes_old_log_entries(self):
        self.store.mark_reminder_sent("old", "2020-01-01", 1)
        self.store.mark_reminder_sent("new", "2026-12-17", 1)
        self.scheduler.tick(occurrence_ms(date(2026, 12, 17), "10:00", TZ))
        self.assertEqual(self.store.sent_reminders(), {("new", "2026-12-17")})


if __name__ == "__main__":
    unittest.main()
