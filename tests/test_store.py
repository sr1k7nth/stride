import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from stride.store import (
    BIWEEKLY,
    DAILY,
    INTERVAL,
    MONTHLY,
    WEEKDAYS,
    WEEKLY,
    Recurrence,
    Store,
    encode_recurrence,
    parse_recurrence,
)


def ts(day: date, hour: int = 10) -> int:
    return int(datetime(day.year, day.month, day.day, hour).timestamp())


class RecurrenceTest(unittest.TestCase):
    def test_roundtrip(self):
        for rec in (Recurrence(DAILY), Recurrence(INTERVAL, 3), Recurrence(WEEKDAYS)):
            self.assertEqual(parse_recurrence(encode_recurrence(rec)), rec)
        self.assertIsNone(parse_recurrence(encode_recurrence(None)))

    def test_advance(self):
        monday = date(2026, 11, 30)
        self.assertEqual(Recurrence(DAILY).advance(monday), date(2026, 12, 1))
        self.assertEqual(Recurrence(INTERVAL, 2).advance(monday), date(2026, 12, 2))
        self.assertEqual(Recurrence(WEEKLY).advance(monday), date(2026, 12, 7))
        self.assertEqual(Recurrence(BIWEEKLY).advance(monday), date(2026, 12, 14))

    def test_weekdays_skip_weekend(self):
        friday = date(2026, 12, 4)
        self.assertEqual(Recurrence(WEEKDAYS).advance(friday), date(2026, 12, 7))

    def test_monthly_clamps_short_months(self):
        self.assertEqual(Recurrence(MONTHLY).advance(date(2026, 1, 31)), date(2026, 2, 28))
        self.assertEqual(Recurrence(MONTHLY).advance(date(2026, 12, 15)), date(2027, 1, 15))

    def test_labels(self):
        self.assertEqual(Recurrence(INTERVAL, 2).label(), "every 2 days")
        self.assertEqual(Recurrence(WEEKDAYS).label(), "weekdays")
        self.assertEqual(Recurrence(DAILY).label(), "daily")


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "test.db")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    # -------------------------------------------------------------- one-offs

    def test_one_off_completion(self):
        day = date(2026, 12, 2)
        task = self.store.add("Ship release", when=ts(day, 8))
        self.assertEqual(len(self.store.open_tasks(day)), 1)

        self.store.complete(task.id, when=ts(day, 9))
        self.assertEqual(self.store.open_tasks(day), [])
        self.assertEqual([t.id for t in self.store.completed_on(day)], [task.id])
        self.assertEqual(self.store.total_completed(), 1)
        self.assertEqual(self.store.daily_counts(), {day: 1})

    def test_uncomplete_one_off(self):
        day = date(2026, 12, 2)
        task = self.store.add("Ship release", when=ts(day, 8))
        self.store.complete(task.id, when=ts(day, 9))
        self.store.uncomplete(task.id, day)
        self.assertEqual(len(self.store.open_tasks(day)), 1)
        self.assertEqual(self.store.completed_on(day), [])
        self.assertEqual(self.store.daily_counts(), {})

    def test_delete_hides_task_but_keeps_history(self):
        day = date(2026, 12, 2)
        task = self.store.add("Old task", when=ts(day, 8))
        self.store.complete(task.id, when=ts(day, 9))
        self.store.delete(task.id)
        self.assertEqual(self.store.open_tasks(day), [])
        self.assertEqual(self.store.total_completed(), 1)

    def test_rename(self):
        day = date(2026, 12, 2)
        task = self.store.add("Old name", when=ts(day, 8))
        self.store.rename(task.id, "  New name  ")
        self.assertEqual([t.task.title for t in self.store.open_tasks(day)], ["New name"])

    def test_reorder_open_tasks(self):
        day = date(2026, 12, 2)
        a = self.store.add("A", when=ts(day, 8))
        b = self.store.add("B", when=ts(day, 9))
        c = self.store.add("C", when=ts(day, 10))
        self.assertEqual(
            [o.task.title for o in self.store.open_tasks(day)], ["A", "B", "C"]
        )

        self.store.reorder([c.id, a.id, b.id])
        self.assertEqual(
            [o.task.title for o in self.store.open_tasks(day)], ["C", "A", "B"]
        )

        d = self.store.add("D", when=ts(day, 11))
        self.assertEqual(
            [o.task.title for o in self.store.open_tasks(day)], ["C", "A", "B", "D"]
        )

    # ------------------------------------------------------------- recurrence

    def test_daily_returns_next_day(self):
        day = date(2026, 12, 2)
        task = self.store.add("Stretch", Recurrence(DAILY), when=ts(day, 8))
        self.store.complete(task.id, when=ts(day, 9))

        task = self.store.open_tasks(day)[0].task
        self.assertEqual(task.due_date(), date(2026, 12, 3))
        # Still visible today as "done today".
        self.assertTrue(self.store.open_tasks(day)[0].completed_today)

        next_day = date(2026, 12, 3)
        item = self.store.open_tasks(next_day)[0]
        self.assertTrue(item.is_due(next_day))
        self.assertFalse(item.completed_today)

        self.store.complete(task.id, when=ts(next_day, 9))
        self.assertEqual(self.store.daily_counts()[next_day], 1)
        self.assertEqual(self.store.total_completed(), 2)

    def test_every_two_days_hides_off_day(self):
        day = date(2026, 12, 2)
        task = self.store.add("Gym", Recurrence(INTERVAL, 2), when=ts(day, 8))
        self.store.complete(task.id, when=ts(day, 9))

        tomorrow = day + timedelta(days=1)
        item = self.store.open_tasks(tomorrow)[0]
        self.assertFalse(item.is_due(tomorrow))
        self.assertEqual(item.due, day + timedelta(days=2))

    def test_weekday_task_due_monday_after_friday(self):
        friday = date(2026, 12, 4)
        task = self.store.add("Inbox zero", Recurrence(WEEKDAYS), when=ts(friday, 8))
        self.store.complete(task.id, when=ts(friday, 9))
        monday = date(2026, 12, 7)
        item = self.store.open_tasks(monday)[0]
        self.assertEqual(item.due, monday)
        self.assertTrue(item.is_due(monday))

    def test_double_completion_same_day_is_noop(self):
        day = date(2026, 12, 2)
        task = self.store.add("Water plants", Recurrence(DAILY), when=ts(day, 8))
        self.store.complete(task.id, when=ts(day, 9))
        self.store.complete(task.id, when=ts(day, 11))
        self.assertEqual(self.store.daily_counts()[day], 1)

    # ------------------------------------------------------------------ stats

    def test_streak_counts(self):
        today = date(2026, 12, 2)
        counts = {
            today: 2,
            today - timedelta(days=1): 1,
            today - timedelta(days=2): 3,
            today - timedelta(days=6): 1,
        }
        current, best = Store.streaks(counts, today)
        self.assertEqual(current, 3)
        self.assertEqual(best, 3)

    def test_streak_survives_missing_today(self):
        today = date(2026, 12, 2)
        counts = {today - timedelta(days=1): 1, today - timedelta(days=2): 1}
        current, best = Store.streaks(counts, today)
        self.assertEqual((current, best), (2, 2))

    def test_streak_empty(self):
        self.assertEqual(Store.streaks({}, date(2026, 12, 2)), (0, 0))

    # -------------------------------------------------------------- migration

    def test_migrates_v1_database(self):
        path = Path(self.tmp.name) / "old.db"
        conn = sqlite3.connect(path)
        conn.executescript(
            """
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                completed_at INTEGER,
                deleted_at INTEGER
            );
            """
        )
        day = date(2026, 11, 30)
        conn.execute(
            "INSERT INTO tasks (title, created_at, completed_at) VALUES ('legacy', ?, ?)",
            (ts(day, 8), ts(day, 9)),
        )
        conn.execute(
            "INSERT INTO tasks (title, created_at) VALUES ('legacy open', ?)",
            (ts(day, 8),),
        )
        conn.commit()
        conn.close()

        store = Store(path)
        self.assertEqual([t.task.title for t in store.open_tasks(day)], ["legacy open"])
        self.assertEqual([t.title for t in store.completed_on(day)], ["legacy"])
        self.assertEqual(store.total_completed(), 1)
        store.close()


    def test_migrates_v2_positions(self):
        path = Path(self.tmp.name) / "v2.db"
        conn = sqlite3.connect(path)
        conn.executescript(
            """
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                deleted_at INTEGER,
                done_at INTEGER,
                recurrence TEXT
            );
            CREATE TABLE completions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                completed_at INTEGER NOT NULL
            );
            """
        )
        day = date(2026, 12, 2)
        conn.execute(
            "INSERT INTO tasks (title, created_at) VALUES ('first', ?)", (ts(day, 8),)
        )
        conn.execute(
            "INSERT INTO tasks (title, created_at) VALUES ('second', ?)", (ts(day, 9),)
        )
        conn.commit()
        conn.close()

        store = Store(path)
        self.assertEqual(
            [t.task.title for t in store.open_tasks(day)], ["first", "second"]
        )
        self.assertEqual(
            [t.position for t in store._rows()], [0, 1]
        )
        store.close()


    def test_migrates_v3_to_v4(self):
        path = Path(self.tmp.name) / "v3.db"
        conn = sqlite3.connect(path)
        conn.executescript(
            """
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                deleted_at INTEGER,
                done_at INTEGER,
                recurrence TEXT,
                position INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE completions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                completed_at INTEGER NOT NULL
            );
            """
        )
        day = date(2026, 12, 2)
        conn.execute(
            "INSERT INTO tasks (title, created_at, recurrence, position) VALUES ('daily', ?, 'daily', 0)",
            (ts(day, 8),),
        )
        conn.execute(
            "INSERT INTO tasks (title, created_at, done_at, position) VALUES ('oneoff', ?, ?, 1)",
            (ts(day, 8), ts(day, 11)),
        )
        # Two completions on the same local day for the daily task: the
        # migration keeps one row per (task, day).
        for hour in (9, 10):
            conn.execute(
                "INSERT INTO completions (task_id, completed_at) VALUES (1, ?)",
                (ts(day, hour),),
            )
        conn.commit()
        conn.close()

        store = Store(path)
        self.assertEqual(store.get_meta("schema_version"), "4")
        backups = list(path.parent.glob("v3.db.bak-pre-v4-*"))
        self.assertEqual(len(backups), 1)
        rows = store._rows()
        self.assertEqual([t.title for t in rows], ["daily", "oneoff"])
        self.assertTrue(all(t.uuid for t in rows))
        self.assertEqual(len({t.uuid for t in rows}), 2)
        self.assertGreaterEqual(rows[0].updated_at, ts(day, 10) * 1000)
        self.assertGreaterEqual(rows[1].updated_at, ts(day, 11) * 1000)
        self.assertEqual(store.task_by_uuid(rows[0].uuid).title, "daily")
        counts = store.conn.execute(
            "SELECT task_id, day, COUNT(*) AS n FROM completions GROUP BY task_id, day"
        ).fetchall()
        self.assertEqual([(r["task_id"], r["day"], r["n"]) for r in counts], [(1, day.isoformat(), 1)])
        self.assertEqual(store.daily_counts(), {day: 1})
        snapshot = store.export_snapshot()
        self.assertEqual({t["title"] for t in snapshot["tasks"]}, {"daily", "oneoff"})
        self.assertEqual(snapshot["completions"][0]["day"], day.isoformat())
        self.assertIsNone(snapshot["tasks"][0]["reminder_time"])

        # Reopening is a no-op: same identities, no second backup.
        first_uuid = rows[0].uuid
        store.close()
        store = Store(path)
        self.assertEqual(store._rows()[0].uuid, first_uuid)
        self.assertEqual(len(list(path.parent.glob("v3.db.bak-pre-v4-*"))), 1)
        store.close()

    def test_v4_multi_day_completions_survive(self):
        day = date(2026, 12, 2)
        task = self.store.add("Read", when=ts(day, 8))
        self.store.complete(task.id, when=ts(day, 9))
        self.store.complete(task.id, when=ts(day + timedelta(days=1), 9))
        self.assertEqual(
            self.store.daily_counts(), {day: 1, day + timedelta(days=1): 1}
        )
        self.assertEqual(len(self.store.export_snapshot()["completions"]), 2)


if __name__ == "__main__":
    unittest.main()
