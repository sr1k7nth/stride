import tempfile
import unittest
from pathlib import Path

from stride_server.protocol import ValidationError
from stride_server.store import ServerStore

from .helpers import completion, ms, task

AT = ms(2026, 12, 17, 10)


class MergeTest(unittest.TestCase):
    def setUp(self):
        self.store = ServerStore(":memory:")

    def tearDown(self):
        self.store.close()

    def merge(self, tasks=(), completions=(), device="device-a", at=AT):
        return self.store.merge(list(tasks), list(completions), device, at)

    def test_insert_and_roundtrip(self):
        result = self.merge(
            [task("t1", title="LeetCode", reminder_time="21:00", recurrence="daily")],
            [completion("t1")],
            at=12345,
        )
        self.assertTrue(result.changed)
        self.assertEqual([t["uuid"] for t in result.tasks], ["t1"])
        self.assertEqual(result.tasks[0]["title"], "LeetCode")
        self.assertEqual(result.completions[0]["task_uuid"], "t1")
        self.assertNotIn("updated_by", result.tasks[0])
        self.assertEqual(self.store.devices(), [{"device_id": "device-a", "last_seen": 12345}])

        snapshot = self.store.snapshot()
        self.assertEqual(snapshot.tasks, result.tasks)
        self.assertEqual(snapshot.completions, result.completions)

    def test_newer_wins_and_stale_is_ignored(self):
        self.merge([task("t1", title="new", updated_at=2000)], device="device-a")
        stale = self.merge([task("t1", title="stale", updated_at=1500)], device="device-b")
        self.assertFalse(stale.changed)
        self.assertEqual(stale.tasks[0]["title"], "new")

        fresh = self.merge([task("t1", title="newest", updated_at=2500)], device="device-b")
        self.assertTrue(fresh.changed)
        self.assertEqual(fresh.tasks[0]["title"], "newest")
        self.assertEqual(self.store.snapshot().tasks[0]["title"], "newest")

    def test_resent_identical_record_is_not_a_change(self):
        self.merge([task("t1", updated_at=2000)], device="device-a")
        again = self.merge([task("t1", updated_at=2000)], device="device-a")
        self.assertFalse(again.changed)

    def test_equal_timestamp_breaks_tie_by_device_id(self):
        first = self.merge([task("t1", title="from-a", updated_at=1000)], device="device-a")
        self.assertTrue(first.changed)
        second = self.merge([task("t1", title="from-b", updated_at=1000)], device="device-b")
        self.assertTrue(second.changed)
        self.assertEqual(second.tasks[0]["title"], "from-b")

        loser = self.merge([task("t1", title="a-again", updated_at=1000)], device="device-a")
        self.assertFalse(loser.changed)
        self.assertEqual(loser.tasks[0]["title"], "from-b")

    def test_task_tombstone_propagates_and_blocks_stale_writes(self):
        self.merge([task("t1", updated_at=1000)], device="device-a")
        deleted = self.merge(
            [task("t1", updated_at=2000, deleted_at=2000)], device="device-b"
        )
        self.assertTrue(deleted.changed)
        self.assertEqual(deleted.tasks[0]["deleted_at"], 2000)

        stale = self.merge([task("t1", updated_at=1500)], device="device-a")
        self.assertFalse(stale.changed)
        self.assertEqual(stale.tasks[0]["deleted_at"], 2000)

    def test_completion_tombstone_and_revive(self):
        self.merge([task("t1")], device="device-a")
        live = self.merge(completions=[completion("t1", updated_at=1000)], device="device-a")
        self.assertTrue(live.changed)
        self.assertIsNone(live.completions[0]["deleted_at"])

        undone = self.merge(
            completions=[completion("t1", updated_at=2000, deleted_at=2000)],
            device="device-b",
        )
        self.assertTrue(undone.changed)
        self.assertEqual(undone.completions[0]["deleted_at"], 2000)

        stale = self.merge(completions=[completion("t1", updated_at=1500)], device="device-a")
        self.assertFalse(stale.changed)
        self.assertEqual(stale.completions[0]["deleted_at"], 2000)

        revived = self.merge(completions=[completion("t1", updated_at=3000)], device="device-a")
        self.assertTrue(revived.changed)
        self.assertIsNone(revived.completions[0]["deleted_at"])

    def test_completions_are_keyed_by_task_and_day(self):
        self.merge(
            [task("t1"), task("t2")],
            [completion("t1", "2026-12-16"), completion("t1", "2026-12-17"), completion("t2", "2026-12-17")],
        )
        snapshot = self.store.snapshot()
        self.assertEqual(len(snapshot.completions), 3)
        older = self.store.merge(
            [], [completion("t1", "2026-12-17", updated_at=1, completed_at=5)], "device-b"
        )
        self.assertFalse(older.changed)
        self.assertEqual(len(older.completions), 3)

    def test_orphan_completion_is_rejected_atomically(self):
        with self.assertRaises(ValidationError):
            self.merge([task("t1")], [completion("missing")])
        self.assertEqual(self.store.snapshot().tasks, [])
        self.assertEqual(self.store.snapshot().completions, [])
        self.assertEqual(self.store.devices(), [])

    def test_completion_for_task_in_same_request_is_accepted(self):
        result = self.merge([task("t1")], [completion("t1")])
        self.assertTrue(result.changed)
        self.assertEqual(len(result.completions), 1)

    def test_snapshot_ordering_is_deterministic(self):
        self.merge(
            [task("b"), task("a")],
            [completion("b", "2026-12-17"), completion("a", "2026-12-17"), completion("a", "2026-12-16")],
        )
        snapshot = self.store.snapshot()
        self.assertEqual([t["uuid"] for t in snapshot.tasks], ["a", "b"])
        self.assertEqual(
            [(c["task_uuid"], c["day"]) for c in snapshot.completions],
            [("a", "2026-12-16"), ("a", "2026-12-17"), ("b", "2026-12-17")],
        )


class PersistenceTest(unittest.TestCase):
    def test_reopen_keeps_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "stride.db"
            store = ServerStore(path)
            store.merge([task("t1")], [completion("t1")], "device-a", AT)
            store.set_push_endpoint("device-a", "https://ntfy.sh/topic")
            store.close()

            again = ServerStore(path)
            try:
                snapshot = again.snapshot()
                self.assertEqual([t["uuid"] for t in snapshot.tasks], ["t1"])
                self.assertEqual(len(snapshot.completions), 1)
                self.assertEqual(
                    again.push_subscribers(), [("device-a", "https://ntfy.sh/topic")]
                )
            finally:
                again.close()


class DevicesTest(unittest.TestCase):
    def setUp(self):
        self.store = ServerStore(":memory:")

    def tearDown(self):
        self.store.close()

    def test_push_registration_and_unregister(self):
        self.store.set_push_endpoint("d1", "https://ntfy.sh/one")
        self.store.set_push_endpoint("d2", "https://ntfy.sh/two")
        self.assertEqual(
            self.store.push_subscribers(),
            [("d1", "https://ntfy.sh/one"), ("d2", "https://ntfy.sh/two")],
        )

        self.store.set_push_endpoint("d1", "https://ntfy.sh/new")
        self.assertEqual(self.store.push_subscribers()[0], ("d1", "https://ntfy.sh/new"))

        self.store.set_push_endpoint("d1", None)
        self.assertEqual(
            self.store.push_subscribers(), [("d2", "https://ntfy.sh/two")]
        )

    def test_devices_hide_endpoints(self):
        self.store.merge([task("t1")], [], "d1", AT)
        self.store.set_push_endpoint("d1", "https://ntfy.sh/secret-topic")
        devices = self.store.devices()
        self.assertEqual(devices, [{"device_id": "d1", "last_seen": AT}])
        self.assertNotIn("push_endpoint", devices[0])

    def test_sync_does_not_clear_registered_endpoint(self):
        self.store.set_push_endpoint("d1", "https://ntfy.sh/topic")
        self.store.merge([task("t1")], [], "d1", AT)
        self.assertEqual(
            self.store.push_subscribers(), [("d1", "https://ntfy.sh/topic")]
        )


class SentRemindersTest(unittest.TestCase):
    def setUp(self):
        self.store = ServerStore(":memory:")

    def tearDown(self):
        self.store.close()

    def test_mark_dedupe_and_prune(self):
        self.assertEqual(self.store.sent_reminders(), set())
        self.store.mark_reminder_sent("t1", "2026-12-17", 1)
        self.store.mark_reminder_sent("t1", "2026-12-17", 2)
        self.store.mark_reminder_sent("t1", "2026-12-18", 3)
        self.assertEqual(
            self.store.sent_reminders(), {("t1", "2026-12-17"), ("t1", "2026-12-18")}
        )
        self.assertEqual(self.store.prune_sent_reminders("2026-12-18"), 1)
        self.assertEqual(self.store.sent_reminders(), {("t1", "2026-12-18")})


if __name__ == "__main__":
    unittest.main()
