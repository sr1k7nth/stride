import unittest
from datetime import date

from stride_server.protocol import (
    ValidationError,
    normalize_completion,
    normalize_push_registration,
    normalize_task,
    parse_sync_body,
)
from stride_server.recurrence import (
    BIWEEKLY,
    DAILY,
    INTERVAL,
    MONTHLY,
    WEEKDAYS,
    WEEKLY,
    Recurrence,
    encode_recurrence,
    parse_recurrence,
)

from .helpers import completion, raw_task


class RecurrenceTest(unittest.TestCase):
    def test_roundtrip(self):
        for value in ("daily", "weekdays", "weekly", "biweekly", "monthly", "every:2", "every:14"):
            self.assertEqual(encode_recurrence(parse_recurrence(value)), value)
        self.assertIsNone(parse_recurrence(None))
        self.assertIsNone(parse_recurrence(""))
        self.assertEqual(parse_recurrence("every:5"), Recurrence(INTERVAL, 5))

    def test_rejects_non_canonical(self):
        for value in ("once", "every:1", "every:0", "every:x", "every:", "yearly", "daily:1", "Daily"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_recurrence(value)

    def test_advance(self):
        day = date(2026, 12, 17)  # Thursday
        self.assertEqual(Recurrence(DAILY).advance(day), date(2026, 12, 18))
        self.assertEqual(Recurrence(INTERVAL, 3).advance(day), date(2026, 12, 20))
        self.assertEqual(Recurrence(WEEKLY).advance(day), date(2026, 12, 24))
        self.assertEqual(Recurrence(BIWEEKLY).advance(day), date(2026, 12, 31))

    def test_weekdays_skip_weekend(self):
        friday = date(2026, 12, 18)
        self.assertEqual(Recurrence(WEEKDAYS).advance(friday), date(2026, 12, 21))

    def test_monthly_clamps_to_month_end(self):
        self.assertEqual(Recurrence(MONTHLY).advance(date(2026, 1, 31)), date(2026, 2, 28))
        self.assertEqual(Recurrence(MONTHLY).advance(date(2026, 12, 31)), date(2027, 1, 31))
        self.assertEqual(Recurrence(MONTHLY).advance(date(2028, 1, 31)), date(2028, 2, 29))


class TaskValidationTest(unittest.TestCase):
    def test_accepts_and_normalises(self):
        result = normalize_task(
            raw_task(
                title="  LeetCode  ",
                reminder_time="09:05",
                reminder_date="2026-12-20",
                recurrence=None,
                position=3,
            )
        )
        self.assertEqual(result["title"], "LeetCode")
        self.assertEqual(result["reminder_time"], "09:05")
        self.assertEqual(result["reminder_date"], "2026-12-20")
        self.assertEqual(result["position"], 3)
        self.assertIsNone(result["recurrence"])

    def test_recurring_reminder_ignores_date_but_rejects_it(self):
        good = normalize_task(raw_task(recurrence="daily", reminder_time="09:00"))
        self.assertEqual(good["recurrence"], "daily")
        with self.assertRaises(ValidationError):
            normalize_task(
                raw_task(recurrence="daily", reminder_time="09:00", reminder_date="2026-12-20")
            )

    def test_rejects_bad_fields(self):
        cases = {
            "not an object": "task",
            "missing title": raw_task(title=None),
            "blank title": raw_task(title="   "),
            "long title": raw_task(title="x" * 1001),
            "empty uuid": raw_task(uuid=" "),
            "long uuid": raw_task(uuid="x" * 65),
            "bool created_at": raw_task(created_at=True),
            "negative updated_at": raw_task(updated_at=-1),
            "missing created_at": {k: v for k, v in raw_task().items() if k != "created_at"},
            "bad recurrence": raw_task(recurrence="once"),
            "bad interval": raw_task(recurrence="every:1"),
            "non-string recurrence": raw_task(recurrence=5),
            "negative position": raw_task(position=-1),
            "bool position": raw_task(position=False),
            "bad time": raw_task(reminder_time="9:00"),
            "hour 24": raw_task(reminder_time="24:00"),
            "minute 60": raw_task(reminder_time="09:60"),
            "date without time": raw_task(reminder_date="2026-12-20"),
            "bad date": raw_task(reminder_time="09:00", reminder_date="2026-02-30"),
            "bad date format": raw_task(reminder_time="09:00", reminder_date="17-12-2026"),
            "bool deleted_at": raw_task(deleted_at=True),
        }
        for name, raw in cases.items():
            with self.subTest(name=name), self.assertRaises(ValidationError):
                normalize_task(raw)


class CompletionValidationTest(unittest.TestCase):
    def test_accepts(self):
        result = normalize_completion(
            {
                "task_uuid": "t1",
                "day": "2026-12-17",
                "completed_at": 1000,
                "updated_at": 1001,
                "extra": "ignored",
            }
        )
        self.assertEqual(result["deleted_at"], None)
        self.assertEqual(result["day"], "2026-12-17")

    def test_rejects_bad_values(self):
        good = completion()
        without_day = {k: v for k, v in good.items() if k != "day"}
        cases = {
            "no day": without_day,
            "bad day": {**good, "day": "2026-13-01"},
            "impossible day": {**good, "day": "2026-02-30"},
            "bad task": {**good, "task_uuid": ""},
            "bool timestamp": {**good, "updated_at": True},
            "junk": [],
        }
        for name, raw in cases.items():
            with self.subTest(name=name), self.assertRaises(ValidationError):
                normalize_completion(raw)


class SyncBodyTest(unittest.TestCase):
    def test_defaults_and_roundtrip(self):
        request = parse_sync_body({"device_id": "device-a"})
        self.assertEqual(request.device_id, "device-a")
        self.assertEqual((request.tasks, request.completions), ([], []))

        request = parse_sync_body(
            {"device_id": "device-a", "tasks": [raw_task()], "completions": [{**completion(), "task_uuid": "t1"}]}
        )
        self.assertEqual(len(request.tasks), 1)
        self.assertEqual(len(request.completions), 1)

    def test_rejects_bad_snapshots(self):
        cases = {
            "not object": [],
            "no device": {"tasks": []},
            "tasks not list": {"device_id": "d", "tasks": {}},
            "completions not list": {"device_id": "d", "completions": "x"},
            "duplicate task": {"device_id": "d", "tasks": [raw_task(), raw_task()]},
            "duplicate completion": {
                "device_id": "d",
                "completions": [completion(), completion()],
            },
        }
        for name, body in cases.items():
            with self.subTest(name=name), self.assertRaises(ValidationError):
                parse_sync_body(body)

    def test_duplicate_uuids_with_different_content_still_rejected(self):
        body = {"device_id": "d", "tasks": [raw_task(title="a"), raw_task(title="b")]}
        with self.assertRaises(ValidationError):
            parse_sync_body(body)


class PushRegistrationTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(
            normalize_push_registration({"device_id": "d1", "endpoint": "https://ntfy.sh/abc"}),
            ("d1", "https://ntfy.sh/abc"),
        )
        self.assertEqual(
            normalize_push_registration({"device_id": "d1", "endpoint": " http://10.0.0.2/up "}),
            ("d1", "http://10.0.0.2/up"),
        )

    def test_unregister(self):
        self.assertEqual(normalize_push_registration({"device_id": "d1"}), ("d1", None))
        self.assertEqual(
            normalize_push_registration({"device_id": "d1", "endpoint": ""}), ("d1", None)
        )

    def test_rejects_bad_endpoint(self):
        for endpoint in ("ftp://host/topic", "ntfy.sh/topic", 42, "https://host/a b", "https://" + "x" * 2100):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValidationError):
                normalize_push_registration({"device_id": "d1", "endpoint": endpoint})
        with self.assertRaises(ValidationError):
            normalize_push_registration({"endpoint": "https://ntfy.sh/abc"})


if __name__ == "__main__":
    unittest.main()
