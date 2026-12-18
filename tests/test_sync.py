import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from stride.store import DAILY, Recurrence, Store
from stride.sync import (
    SyncClient,
    SyncConfig,
    SyncError,
    load_config,
    normalize_base_url,
    save_config,
    sync_once,
)

ROOT = Path(__file__).resolve().parents[1]
SERVER_DIR = ROOT / "server"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class UrlAndConfigTest(unittest.TestCase):
    def test_normalize_base_url(self):
        self.assertEqual(normalize_base_url(" http://host:8080/ "), "http://host:8080")
        self.assertEqual(normalize_base_url("https://x.ts.net"), "https://x.ts.net")
        self.assertEqual(normalize_base_url("https://x.ts.net/api/v1/"), "https://x.ts.net")
        self.assertEqual(normalize_base_url("https://x.ts.net/prefix/"), "https://x.ts.net/prefix")
        for bad in ("", "ftp://host", "host:8080", "http://", "http:///path"):
            with self.assertRaises(ValueError):
                normalize_base_url(bad)

    def test_config_roundtrip_and_validation(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        store = Store(Path(tmp.name) / "stride.db")
        self.addCleanup(store.close)
        self.assertFalse(load_config(store).active)
        self.assertTrue(load_config(store).interval == 60)
        self.assertFalse(load_config(store).configured)

        saved = save_config(
            store,
            SyncConfig(url="http://host:8080/api/v1/", token=" secret ", interval=30, enabled=False),
        )
        self.assertEqual(saved, SyncConfig(url="http://host:8080", token="secret", interval=30, enabled=True))
        self.assertEqual(load_config(store), saved)
        self.assertTrue(load_config(store).active)

        with self.assertRaises(ValueError):
            save_config(store, SyncConfig(url="http://host", token="", interval=60, enabled=True))
        with self.assertRaises(ValueError):
            save_config(store, SyncConfig(url="http://host", token="bad token", interval=60, enabled=True))
        with self.assertRaises(ValueError):
            save_config(store, SyncConfig(url="http://host", token="ok", interval=5, enabled=True))
        with self.assertRaises(ValueError):
            save_config(store, SyncConfig(url="http://host", token="ok", interval=99999, enabled=True))
        # Invalid saves leave the stored config alone.
        self.assertEqual(load_config(store), saved)

        cleared = save_config(store, SyncConfig())
        self.assertEqual(cleared, SyncConfig())
        self.assertFalse(load_config(store).configured)
        self.assertFalse(load_config(store).active)

    def test_device_id_is_stable(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "stride.db"
        store = Store(path)
        first = store.device_id()
        self.assertTrue(first)
        self.assertEqual(store.device_id(), first)
        store.close()
        store = Store(path)
        self.assertEqual(store.device_id(), first)
        store.close()


class FakeHandler(BaseHTTPRequestHandler):
    routes: dict = {}
    requests_seen: list = []

    def _handle(self, method: str):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b""
        body = json.loads(raw) if raw else None
        FakeHandler.requests_seen.append(
            (method, self.path, self.headers.get("Authorization"), body)
        )
        status, payload = FakeHandler.routes.get((method, self.path), (404, {"error": "not found"}))
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def log_message(self, *args):
        pass


class SyncClientTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.server = ThreadingHTTPServer(("127.0.0.1", cls.port), FakeHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        FakeHandler.routes = {}
        FakeHandler.requests_seen = []

    def test_ping(self):
        FakeHandler.routes[("GET", "/api/v1/ping")] = (200, {"ok": True, "server_time": 1, "version": "1.0.0"})
        info = SyncClient(self.base + "/", "tok").ping()
        self.assertEqual(info["version"], "1.0.0")
        method, path, auth, body = FakeHandler.requests_seen[-1]
        self.assertEqual((method, path, auth), ("GET", "/api/v1/ping", "Bearer tok"))

    def test_ping_unauthorized(self):
        FakeHandler.routes[("GET", "/api/v1/ping")] = (401, {"error": "unauthorized"})
        with self.assertRaises(SyncError) as ctx:
            SyncClient(self.base, "wrong").ping()
        self.assertEqual(ctx.exception.status, 401)
        self.assertIn("token rejected", str(ctx.exception))

    def test_sync_remote_sends_snapshot(self):
        merged = {
            "server_time": 5,
            "tasks": [{"uuid": "u1"}],
            "completions": [{"task_uuid": "u1", "day": "2026-12-17"}],
        }
        FakeHandler.routes[("POST", "/api/v1/sync")] = (200, merged)
        result = SyncClient(self.base, "tok").sync_remote(
            "dev-1", [{"uuid": "u1"}], [{"task_uuid": "u1", "day": "2026-12-17"}]
        )
        self.assertEqual(result, merged)
        method, path, auth, body = FakeHandler.requests_seen[-1]
        self.assertEqual((method, path, auth), ("POST", "/api/v1/sync", "Bearer tok"))
        self.assertEqual(body["device_id"], "dev-1")
        self.assertEqual(len(body["tasks"]), 1)

    def test_errors_are_readable(self):
        FakeHandler.routes[("POST", "/api/v1/sync")] = (400, {"error": "task u1: bad title"})
        with self.assertRaises(SyncError) as ctx:
            SyncClient(self.base, "tok").sync_remote("d", [], [])
        self.assertEqual(ctx.exception.status, 400)
        self.assertIn("bad title", str(ctx.exception))

        FakeHandler.routes[("POST", "/api/v1/sync")] = (500, b"<html>oops</html>")
        with self.assertRaises(SyncError) as ctx:
            SyncClient(self.base, "tok").sync_remote("d", [], [])
        self.assertEqual(ctx.exception.status, 500)

        FakeHandler.routes[("POST", "/api/v1/sync")] = (200, {"unexpected": True})
        with self.assertRaises(SyncError):
            SyncClient(self.base, "tok").sync_remote("d", [], [])

    def test_unreachable_and_bad_json(self):
        dead = free_port()
        with self.assertRaises(SyncError) as ctx:
            SyncClient(f"http://127.0.0.1:{dead}", "tok", timeout=1.0).ping()
        self.assertIsNone(ctx.exception.status)
        self.assertIn("cannot reach server", str(ctx.exception))

        FakeHandler.routes[("GET", "/api/v1/ping")] = (200, b"not json")
        with self.assertRaises(SyncError):
            SyncClient(self.base, "tok").ping()


class StoreSnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "a.db")
        self.addCleanup(self.store.close)

    def test_export_apply_roundtrip_between_two_stores(self):
        day = date(2026, 12, 17)
        when = int(datetime(2026, 12, 17, 9, 0).timestamp())
        t1 = self.store.add("Daily run", recurrence=None, when=when)
        self.store.complete(t1.id, when=when + 60)
        t2 = self.store.add("Stretch", when=when)
        self.store.set_reminder(t2.id, "07:30", "2026-12-18")
        t3 = self.store.add("Gone", when=when)
        self.store.delete(t3.id)
        snapshot = self.store.export_snapshot()
        self.assertEqual(len(snapshot["tasks"]), 3)
        for task in snapshot["tasks"]:
            self.assertIn("uuid", task)
            self.assertGreater(task["updated_at"], 0)
            self.assertIsInstance(task["created_at"], int)
            self.assertGreater(task["created_at"], 10**12)  # milliseconds
        self.assertEqual(len(snapshot["completions"]), 1)
        comp = snapshot["completions"][0]
        self.assertEqual(comp["day"], day.isoformat())
        self.assertGreater(comp["completed_at"], 10**12)

        other = Store(Path(self.tmp.name) / "b.db")
        self.addCleanup(other.close)
        other.apply_snapshot(snapshot["tasks"], snapshot["completions"])
        again = other.export_snapshot()
        self.assertEqual(
            sorted(again["tasks"], key=lambda t: t["uuid"]),
            sorted(snapshot["tasks"], key=lambda t: t["uuid"]),
        )
        self.assertEqual(again["completions"], snapshot["completions"])

        out = other.open_tasks(day)
        self.assertEqual([o.task.title for o in out], ["Stretch"])
        self.assertEqual([t.title for t in other.completed_on(day)], ["Daily run"])
        self.assertEqual(day in other.daily_counts(), True)

    def test_local_edit_during_inflight_sync_is_not_overwritten(self):
        t = self.store.add("Original")
        snapshot = self.store.export_snapshot()
        # Simulate a local edit after the snapshot was taken.
        self.store.rename(t.id, "Edited locally")
        self.store.apply_snapshot([dict(snapshot["tasks"][0], title="From server", updated_at=1)], [])
        self.assertEqual(self.store.task(t.id).title, "Edited locally")
        # A newer server version still wins.
        self.store.apply_snapshot(
            [dict(snapshot["tasks"][0], title="Newer server", updated_at=10**15)], []
        )
        self.assertEqual(self.store.task(t.id).title, "Newer server")


@unittest.skipUnless(SERVER_DIR.is_dir(), "server/ not present")
class EndToEndSyncTest(unittest.TestCase):
    """Two desktop stores + the real server process (full-state merge)."""

    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.pusher = ThreadingHTTPServer(("127.0.0.1", free_port()), FakeHandler)
        threading.Thread(target=cls.pusher.serve_forever, daemon=True).start()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.token = "e2e-secret"
        env = {
            **os.environ,
            "STRIDE_TOKEN": cls.token,
            "STRIDE_DB": str(Path(cls.tmp.name) / "server.db"),
            "STRIDE_HOST": "127.0.0.1",
            "STRIDE_PORT": str(cls.port),
            "STRIDE_TZ": "UTC",
            "STRIDE_REMINDER_INTERVAL": "0.2",
        }
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "stride_server"],
            cwd=SERVER_DIR,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        cls.base = f"http://127.0.0.1:{cls.port}"
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                urllib.request.urlopen(cls.base + "/healthz", timeout=1).read()
                break
            except OSError:
                time.sleep(0.05)
        else:
            cls.proc.kill()
            raise RuntimeError("server did not start")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        cls.pusher.shutdown()
        cls.pusher.server_close()
        cls.tmp.cleanup()

    def test_two_devices_converge(self):
        desktop = Store(Path(self.tmp.name) / "desktop.db")
        phone = Store(Path(self.tmp.name) / "phone.db")
        self.addCleanup(desktop.close)
        self.addCleanup(phone.close)
        d_client = SyncClient(self.base, self.token)
        p_client = SyncClient(self.base, self.token)

        # Desktop adds a daily task with a reminder and completes it today.
        when = int(time.time()) - 3600
        task = desktop.add("LeetCode", recurrence=Recurrence(DAILY), when=when)
        desktop.set_reminder(task.id, "21:00")
        desktop.complete(task.id, when=int(time.time()))
        sync_once(desktop, d_client)

        # Phone pulls it.
        sync_once(phone, p_client)
        pulled = phone.export_snapshot()
        self.assertEqual([t["title"] for t in pulled["tasks"]], ["LeetCode"])
        self.assertEqual(pulled["tasks"][0]["recurrence"], "daily")
        self.assertEqual(pulled["tasks"][0]["reminder_time"], "21:00")
        self.assertEqual(len(pulled["completions"]), 1)
        self.assertEqual(pulled["completions"][0]["day"], date.today().isoformat())
        local = phone.open_tasks(date.today())
        self.assertEqual([(o.task.title, o.completed_today) for o in local], [("LeetCode", True)])

        # Phone adds a one-off task and renames the daily one; desktop pulls.
        phone.add("Buy milk")
        daily_local = [t for t in phone._rows() if t.title == "LeetCode"][0]
        phone.rename(daily_local.id, "LeetCode (hard)")
        sync_once(phone, p_client)
        sync_once(desktop, d_client)
        titles = sorted(t["title"] for t in desktop.export_snapshot()["tasks"])
        self.assertEqual(titles, ["Buy milk", "LeetCode (hard)"])

        # Desktop deletes the one-off and un-completes today on the daily task.
        milk = [t for t in desktop._rows() if t.title == "Buy milk"][0]
        desktop.delete(milk.id)
        daily = [t for t in desktop._rows() if t.uuid == daily_local.uuid][0]
        desktop.uncomplete(daily.id, date.today())
        sync_once(desktop, d_client)
        sync_once(phone, p_client)
        # Phone sees the deletion tombstone and the un-completed day.
        self.assertEqual([t.title for t in phone._rows()], ["LeetCode (hard)"])
        self.assertEqual(phone.open_tasks(date.today())[0].completed_today, False)
        self.assertNotIn(date.today(), phone.daily_counts())

        # A stale snapshot (old updated_at, as from an offline device that has
        # not synced yet) cannot resurrect the deleted task, undo the rename or
        # re-complete the day.
        stale = phone.export_snapshot()
        live_tasks = [t for t in stale["tasks"] if t["deleted_at"] is None]
        self.assertEqual([t["title"] for t in live_tasks], ["LeetCode (hard)"])
        live_tasks[0]["title"] = "LeetCode"
        live_tasks[0]["updated_at"] = 1
        self.assertEqual(len(stale["completions"]), 1)  # the tombstone
        stale["completions"][0].update(updated_at=1, deleted_at=None, completed_at=1)
        merged = p_client.sync_remote(phone.device_id(), stale["tasks"], stale["completions"])
        self.assertEqual(
            [t["title"] for t in merged["tasks"] if t["deleted_at"] is None],
            ["LeetCode (hard)"],
        )
        live = [c for c in merged["completions"] if c["deleted_at"] is None]
        self.assertEqual(live, [])
        sync_once(desktop, d_client)
        self.assertEqual([t.title for t in desktop._rows()], ["LeetCode (hard)"])


if __name__ == "__main__":
    unittest.main()
