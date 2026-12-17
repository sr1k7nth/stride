import http.client
import json
import threading
import unittest

from stride_server.app import MAX_BODY, create_server
from stride_server.store import ServerStore

from .helpers import FakePush, completion, ms, task

TOKEN = "test-token"
NOW = ms(2026, 12, 17, 12)


class HttpTest(unittest.TestCase):
    def setUp(self):
        self.store = ServerStore(":memory:")
        self.push = FakePush()
        self.httpd = create_server(
            "127.0.0.1", 0, self.store, TOKEN, self.push, clock=lambda: NOW
        )
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        self.store.close()

    # ------------------------------------------------------------ helpers

    def request(self, method, path, body=None, token=TOKEN, raw=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        hdrs = dict(headers or {})
        if token is not None:
            hdrs["Authorization"] = f"Bearer {token}"
        if raw is not None:
            data = raw
        elif body is not None:
            data = json.dumps(body).encode("utf-8")
        else:
            data = None
        if data is not None:
            hdrs.setdefault("Content-Type", "application/json")
        try:
            conn.request(method, path, body=data, headers=hdrs)
            response = conn.getresponse()
            payload = response.read()
            parsed = json.loads(payload) if payload else None
            return response.status, dict(response.getheaders()), parsed
        finally:
            conn.close()

    def sync(self, device="device-a", tasks=(), completions=()):
        return self.request(
            "POST",
            "/api/v1/sync",
            {"device_id": device, "tasks": list(tasks), "completions": list(completions)},
        )

    # -------------------------------------------------------------- tests

    def test_healthz_needs_no_auth(self):
        status, headers, body = self.request("GET", "/healthz", token=None)
        self.assertEqual(status, 200)
        self.assertEqual(body, {"status": "ok"})
        self.assertTrue(headers["Content-Type"].startswith("application/json"))

    def test_ping_requires_bearer_token(self):
        status, headers, body = self.request("GET", "/api/v1/ping", token=None)
        self.assertEqual(status, 401)
        self.assertEqual(headers.get("WWW-Authenticate"), "Bearer")
        self.assertEqual(body, {"error": "unauthorized"})

        for token in ("wrong", ""):
            status, _, _ = self.request("GET", "/api/v1/ping", token=token)
            self.assertEqual(status, 401)

        status, _, _ = self.request(
            "GET", "/api/v1/ping", token=None, headers={"Authorization": "Basic test-token"}
        )
        self.assertEqual(status, 401)

        status, _, body = self.request("GET", "/api/v1/ping")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["server_time"], NOW)
        self.assertIn("version", body)

    def test_unknown_routes(self):
        self.assertEqual(self.request("GET", "/nope", token=None)[0], 401)
        self.assertEqual(self.request("GET", "/nope")[0], 404)
        self.assertEqual(self.request("POST", "/api/v1/nope", {"a": 1})[0], 404)

    def test_method_not_allowed(self):
        status, _, body = self.request("PUT", "/api/v1/sync", {"device_id": "d"})
        self.assertEqual(status, 405)
        self.assertEqual(body, {"error": "method not allowed"})
        self.assertEqual(self.request("DELETE", "/api/v1/sync")[0], 405)

    def test_sync_roundtrip_and_broadcast(self):
        self.assertTrue(
            self.request(
                "POST",
                "/api/v1/push/register",
                {"device_id": "device-b", "endpoint": "https://ntfy.sh/device-b"},
            )[0]
            == 200
        )
        self.request(
            "POST",
            "/api/v1/push/register",
            {"device_id": "device-a", "endpoint": "https://ntfy.sh/device-a"},
        )

        status, _, body = self.sync(
            "device-a",
            [task("t1", title="LeetCode", recurrence="daily", reminder_time="21:00")],
            [completion("t1")],
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["server_time"], NOW)
        self.assertEqual([t["uuid"] for t in body["tasks"]], ["t1"])
        self.assertEqual(body["tasks"][0]["title"], "LeetCode")
        self.assertEqual(len(body["completions"]), 1)

        # Only the other device gets nudged.
        self.assertEqual(
            self.push.sent, [("https://ntfy.sh/device-b", {"type": "sync"})]
        )

        # Another device pulling with an empty local state receives everything
        # and, since nothing changed on the server, does not nudge anyone.
        status, _, pulled = self.sync("device-c")
        self.assertEqual(status, 200)
        self.assertEqual([t["uuid"] for t in pulled["tasks"]], ["t1"])
        self.assertEqual(len(pulled["completions"]), 1)
        self.assertEqual(len(self.push.sent), 1)

    def test_sync_last_write_wins(self):
        self.sync("device-a", [task("t1", title="newer", updated_at=2000)])
        status, _, body = self.sync(
            "device-b", [task("t1", title="older", updated_at=1500)]
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["tasks"][0]["title"], "newer")
        self.assertEqual(self.push.sent, [])

    def test_sync_updated_record_nudges_other_devices(self):
        self.sync("device-a", [task("t1", updated_at=1000)])
        self.request(
            "POST",
            "/api/v1/push/register",
            {"device_id": "device-a", "endpoint": "https://ntfy.sh/device-a"},
        )
        self.sync("device-b", [task("t1", updated_at=2000, title="changed")])
        self.assertEqual(
            self.push.sent, [("https://ntfy.sh/device-a", {"type": "sync"})]
        )

    def test_sync_validation_errors(self):
        status, _, body = self.request("POST", "/api/v1/sync", raw=b"{not json")
        self.assertEqual(status, 400)
        self.assertEqual(body, {"error": "invalid JSON"})

        self.assertEqual(self.request("POST", "/api/v1/sync", raw=b"[1, 2]")[0], 400)

        status, _, body = self.sync("device-a", [dict(task("t1"), title="   ")])
        self.assertEqual(status, 400)
        self.assertIn("title", body["error"])

        status, _, body = self.sync("device-a", [], [completion("missing")])
        self.assertEqual(status, 400)
        self.assertIn("unknown task", body["error"])
        self.assertEqual(self.store.snapshot().tasks, [])

        status, _, body = self.request("POST", "/api/v1/sync", {"tasks": []})
        self.assertEqual(status, 400)
        self.assertIn("device_id", body["error"])

    def test_push_registration(self):
        status, _, body = self.request(
            "POST",
            "/api/v1/push/register",
            {"device_id": "device-a", "endpoint": "https://ntfy.sh/topic"},
        )
        self.assertEqual((status, body), (200, {"ok": True}))
        self.assertEqual(
            self.store.push_subscribers(),
            [("device-a", "https://ntfy.sh/topic")],
        )

        status, _, _ = self.request(
            "POST",
            "/api/v1/push/register",
            {"device_id": "device-a", "endpoint": ""},
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.store.push_subscribers(), [])

        status, _, body = self.request(
            "POST",
            "/api/v1/push/register",
            {"device_id": "device-a", "endpoint": "ftp://nope"},
        )
        self.assertEqual(status, 400)
        self.assertIn("endpoint", body["error"])

        self.assertEqual(
            self.request("POST", "/api/v1/push/register", raw=b"[]")[0], 400
        )

    def test_export(self):
        self.sync("device-a", [task("t1")], [completion("t1")])
        self.request(
            "POST",
            "/api/v1/push/register",
            {"device_id": "device-a", "endpoint": "https://ntfy.sh/secret-topic"},
        )
        status, _, body = self.request("GET", "/api/v1/export")
        self.assertEqual(status, 200)
        self.assertEqual(body["server_time"], NOW)
        self.assertEqual([t["uuid"] for t in body["tasks"]], ["t1"])
        self.assertEqual(len(body["completions"]), 1)
        self.assertEqual(body["devices"], [{"device_id": "device-a", "last_seen": NOW}])
        self.assertNotIn("secret-topic", json.dumps(body))

    def test_export_requires_auth(self):
        self.assertEqual(self.request("GET", "/api/v1/export", token=None)[0], 401)

    def test_trailing_slash_is_accepted(self):
        self.assertEqual(self.request("GET", "/healthz/", token=None)[0], 200)
        self.assertEqual(self.request("GET", "/api/v1/ping/")[0], 200)

    def test_missing_content_length(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.putrequest("POST", "/api/v1/ping")
            conn.putheader("Authorization", f"Bearer {TOKEN}")
            conn.endheaders()
            response = conn.getresponse()
            body = json.loads(response.read())
            self.assertEqual(response.status, 411)
            self.assertEqual(body, {"error": "Content-Length required"})
            self.assertEqual(response.getheader("Connection"), "close")
        finally:
            conn.close()

    def test_oversized_body_is_rejected_without_reading(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.putrequest("POST", "/api/v1/sync")
            conn.putheader("Authorization", f"Bearer {TOKEN}")
            conn.putheader("Content-Length", str(MAX_BODY + 1))
            conn.endheaders()
            response = conn.getresponse()
            body = json.loads(response.read())
            self.assertEqual(response.status, 413)
            self.assertIn("too large", body["error"])
            self.assertEqual(response.getheader("Connection"), "close")
        finally:
            conn.close()

    def test_create_server_requires_token(self):
        with self.assertRaises(ValueError):
            create_server("127.0.0.1", 0, self.store, "", self.push)


if __name__ == "__main__":
    unittest.main()
