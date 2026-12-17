import time
import unittest
from datetime import date

from stride_server.reminders import (
    DAY_MS,
    ReminderScheduler,
    due_reminders,
    occurrence_ms,
    resolve_tz,
)
from stride_server.store import ServerStore

from .helpers import TZ, FakePush, completion, ms, raw_task, task


def due(tasks, completions=(), at=None, sent=frozenset()):
    at = ms(2026, 12, 17, 9) if at is None else at
    return due_reminders(tasks, completions, TZ, at, sent)


class HelpersTest(unittest.TestCase):
    def test_occurrence_ms(self):
        self.assertEqual(
            occurrence_ms(date(2026, 12, 17), "09:00", TZ), ms(2026, 12, 17, 9)
        )
        self.assertEqual(
            occurrence_ms(date(2026, 12, 17), "23:59", TZ), ms(2026, 12, 17, 23, 59)
        )

    def test_resolve_tz(self):
        self.assertEqual(str(resolve_tz("UTC")), "UTC")
        self.assertEqual(str(resolve_tz("Asia/Kolkata")), "Asia/Kolkata")
        self.assertIsNotNone(resolve_tz(None))
        with self.assertRaises(ValueError):
            resolve_tz("Mars/Olympus")

    def test_resolve_tz_uses_env_tz_when_name_empty(self):
        import os
        from unittest import mock

        with mock.patch.dict(os.environ, {"TZ": ":America/New_York"}):
            self.assertEqual(str(resolve_tz(None)), "America/New_York")
        with mock.patch.dict(os.environ, {"TZ": ""}):
            self.assertIsNotNone(resolve_tz(None))


class OneOffReminderTest(unittest.TestCase):
    def one_off(self, **overrides):
        base = dict(title="Call mom", reminder_time="09:00", reminder_date="2026-12-17")
        base.update(overrides)
        return task("t1", **base)

    def test_fires_at_scheduled_moment(self):
        result = due([self.one_off()], at=ms(2026, 12, 17, 9))
        self.assertEqual(
            result,
            [
                {
                    "type": "reminder",
                    "task_uuid": "t1",
                    "occurrence": "2026-12-17",
                    "title": "Call mom",
                    "reminder_time": "09:00",
                }
            ],
        )

    def test_does_not_fire_before(self):
        self.assertEqual(due([self.one_off()], at=ms(2026, 12, 17, 8, 59)), [])

    def test_catch_up_window_is_one_day(self):
        scheduled = ms(2026, 12, 17, 9)
        self.assertEqual(len(due([self.one_off()], at=scheduled + 60_000)), 1)
        self.assertEqual(len(due([self.one_off()], at=scheduled + DAY_MS - 1)), 1)
        self.assertEqual(due([self.one_off()], at=scheduled + DAY_MS), [])

    def test_sent_is_not_repeated(self):
        at = ms(2026, 12, 17, 9)
        self.assertEqual(due([self.one_off()], at=at, sent={("t1", "2026-12-17")}), [])

    def test_done_task_is_skipped(self):
        done = self.one_off(done_at=ms(2026, 12, 17, 8, 30))
        self.assertEqual(due([done]), [])

    def test_live_completion_skips_but_deleted_completion_does_not(self):
        live = completion("t1", "2026-12-17")
        self.assertEqual(due([self.one_off()], [live]), [])
        tombstoned = completion("t1", "2026-12-17", deleted_at=ms(2026, 12, 17, 8, 45))
        self.assertEqual(len(due([self.one_off()], [tombstoned])), 1)

    def test_deleted_task_is_skipped(self):
        self.assertEqual(due([self.one_off(deleted_at=123)]), [])

    def test_task_created_after_scheduled_moment_does_not_fire(self):
        late = self.one_off(created_at=ms(2026, 12, 17, 9, 30))
        self.assertEqual(due([late], at=ms(2026, 12, 17, 10)), [])

    def test_future_reminder_date(self):
        future = self.one_off(reminder_date="2026-12-20")
        self.assertEqual(due([future], at=ms(2026, 12, 17, 9)), [])
        fired = due([future], at=ms(2026, 12, 20, 9))
        self.assertEqual(fired[0]["occurrence"], "2026-12-20")

    def test_requires_time_and_date(self):
        # Raw records: validation rejects these on the wire, but the scheduler
        # must also tolerate them if they ever end up in storage.
        no_time = raw_task("t1", reminder_time=None, reminder_date="2026-12-17")
        no_date = raw_task("t1", reminder_time="09:00", reminder_date=None)
        self.assertEqual(due([no_time]), [])
        self.assertEqual(due([no_date]), [])

    def test_corrupt_recurrence_is_ignored(self):
        corrupt = raw_task("t1", recurrence="yearly", reminder_time="09:00")
        self.assertEqual(due([corrupt]), [])


class RecurringReminderTest(unittest.TestCase):
    def daily(self, **overrides):
        return task("t1", title="LeetCode", recurrence="daily", reminder_time="09:00", **overrides)

    def test_daily_fires_on_its_due_day(self):
        result = due([self.daily()], at=ms(2026, 12, 17, 9))
        self.assertEqual(result[0]["occurrence"], "2026-12-17")
        self.assertEqual(result[0]["type"], "reminder")
        self.assertEqual(result[0]["title"], "LeetCode")

    def test_catch_up_only_on_the_same_local_day(self):
        # Fires late if the server comes back during the same day...
        self.assertEqual(len(due([self.daily()], at=ms(2026, 12, 17, 23, 59))), 1)
        # ...and fires at the next day's own time, never re-sending the 17th.
        self.assertEqual(due([self.daily()], at=ms(2026, 12, 18, 8, 59)), [])
        fired = due(
            [self.daily()], at=ms(2026, 12, 18, 9), sent={("t1", "2026-12-17")}
        )
        self.assertEqual(fired[0]["occurrence"], "2026-12-18")

    def test_created_after_time_waits_for_next_day(self):
        late = self.daily(created_at=ms(2026, 12, 17, 10))
        self.assertEqual(due([late], at=ms(2026, 12, 17, 10, 30)), [])
        result = due([late], at=ms(2026, 12, 18, 9))
        self.assertEqual(result[0]["occurrence"], "2026-12-18")

    def test_completed_today_does_not_fire(self):
        self.assertEqual(due([self.daily()], [completion("t1", "2026-12-17")]), [])

    def test_completed_yesterday_still_due_today(self):
        self.assertEqual(len(due([self.daily()], [completion("t1", "2026-12-16")])), 1)

    def test_overdue_task_rings_each_day_until_done(self):
        created = self.daily(created_at=ms(2026, 12, 14, 8))
        self.assertEqual(len(due([created], at=ms(2026, 12, 17, 9))), 1)
        # Completed on the 17th: no more reminders that day.
        self.assertEqual(
            due([created], [completion("t1", "2026-12-17")], at=ms(2026, 12, 17, 9)), []
        )

    def test_weekly_future_due_date_does_not_fire(self):
        weekly = task(
            "t1",
            title="Weekly review",
            recurrence="weekly",
            reminder_time="09:00",
            created_at=ms(2026, 12, 10, 8),
        )
        done_last_week = completion("t1", "2026-12-10")
        self.assertEqual(
            due([weekly], [done_last_week], at=ms(2026, 12, 16, 9)), []
        )
        fired = due([weekly], [done_last_week], at=ms(2026, 12, 17, 9))
        self.assertEqual(fired[0]["occurrence"], "2026-12-17")

    def test_tombstoned_completion_does_not_advance_due_date(self):
        weekly = task(
            "t1",
            title="Weekly review",
            recurrence="weekly",
            reminder_time="09:00",
            created_at=ms(2026, 12, 10, 8),
        )
        undone = completion("t1", "2026-12-10", deleted_at=ms(2026, 12, 10, 10))
        self.assertEqual(len(due([weekly], [undone], at=ms(2026, 12, 17, 9))), 1)

    def test_done_at_is_ignored_for_recurring(self):
        # done_at only applies to one-off tasks; a stray value must not suppress.
        self.assertEqual(len(due([self.daily(done_at=123)], at=ms(2026, 12, 17, 9))), 1)

    def test_sent_is_not_repeated(self):
        self.assertEqual(
            due([self.daily()], at=ms(2026, 12, 17, 9), sent={("t1", "2026-12-17")}), []
        )

    def test_deleted_task_and_missing_time(self):
        self.assertEqual(due([self.daily(deleted_at=1)]), [])
        self.assertEqual(
            due([task("t1", recurrence="daily")], at=ms(2026, 12, 17, 9)), []
        )


class SchedulerTest(unittest.TestCase):
    def setUp(self):
        self.store = ServerStore(":memory:")
        self.push = FakePush()
        self.scheduler = ReminderScheduler(self.store, self.push, TZ)

    def tearDown(self):
        self.store.close()

    def seed(self):
        self.store.merge(
            [task("t1", title="Call mom", reminder_time="09:00", reminder_date="2026-12-17")],
            [],
            "device-a",
            ms(2026, 12, 17, 8),
        )
        self.store.set_push_endpoint("device-a", "https://ntfy.sh/device-a")
        self.store.set_push_endpoint("device-b", "https://ntfy.sh/device-b")

    def test_tick_pushes_to_all_devices_once(self):
        self.seed()
        at = ms(2026, 12, 17, 9)
        fired = self.scheduler.tick(at)
        self.assertEqual(len(fired), 1)
        self.assertEqual(len(self.push.sent), 2)
        self.assertEqual(
            {endpoint for endpoint, _ in self.push.sent},
            {"https://ntfy.sh/device-a", "https://ntfy.sh/device-b"},
        )
        self.assertTrue(all(payload["type"] == "reminder" for _, payload in self.push.sent))
        self.assertEqual(self.store.sent_reminders(), {("t1", "2026-12-17")})

        again = self.scheduler.tick(at)
        self.assertEqual(again, [])
        self.assertEqual(len(self.push.sent), 2)

    def test_tick_without_subscribers_still_marks_sent(self):
        self.store.merge(
            [task("t1", reminder_time="09:00", reminder_date="2026-12-17")],
            [],
            "device-a",
            ms(2026, 12, 17, 8),
        )
        fired = self.scheduler.tick(ms(2026, 12, 17, 9))
        self.assertEqual(len(fired), 1)
        self.assertEqual(self.push.sent, [])
        self.assertEqual(self.store.sent_reminders(), {("t1", "2026-12-17")})

    def test_not_due_yet(self):
        self.seed()
        self.assertEqual(self.scheduler.tick(ms(2026, 12, 17, 8, 59)), [])

    def test_prunes_old_sent_markers(self):
        self.store.mark_reminder_sent("t9", "2026-12-01", 1)
        self.store.mark_reminder_sent("t9", "2026-12-16", 1)
        self.scheduler.tick(ms(2026, 12, 17, 9))
        self.assertEqual(self.store.sent_reminders(), {("t9", "2026-12-16")})

    def test_background_thread_ticks_and_stops(self):
        self.seed()
        self.scheduler.interval = 0.01
        self.scheduler.start()
        try:
            deadline = time.time() + 2
            while not self.push.sent and time.time() < deadline:
                time.sleep(0.01)
            self.assertEqual(len(self.push.sent), 2)
        finally:
            self.scheduler.stop()
        self.assertFalse(self.scheduler._thread.is_alive())


if __name__ == "__main__":
    unittest.main()
