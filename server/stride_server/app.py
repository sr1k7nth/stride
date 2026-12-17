"""HTTP API for the Stride sync server (stdlib only)."""

from __future__ import annotations

import hmac
import json
import logging
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import urlsplit

from . import __version__
from .protocol import (
    ValidationError,
    normalize_push_registration,
    parse_sync_body,
)
from .store import ServerStore

logger = logging.getLogger("stride_server.http")

MAX_BODY = 4 * 1024 * 1024


def _now_ms() -> int:
    return int(time.time() * 1000)


class HttpError(Exception):
    def __init__(
        self, status: int, message: str, headers: dict[str, str] | None = None
    ):
        super().__init__(message)
        self.status = status
        self.message = message
        self.headers = headers or {}


@dataclass
class AppContext:
    store: ServerStore
    token: str
    push: Any
    clock: Callable[[], int] = _now_ms


class StrideHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], ctx: AppContext):
        self.ctx = ctx
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    server_version = "StrideServer/1"
    protocol_version = "HTTP/1.1"
    server: StrideHTTPServer

    # ---------------------------------------------------------------- logs

    def log_message(self, format: str, *args: Any) -> None:
        logger.info("%s %s", self.address_string(), format % args)

    def log_error(self, format: str, *args: Any) -> None:
        logger.warning("%s %s", self.address_string(), format % args)

    # ----------------------------------------------------------- responses

    def _send_json(
        self, status: int, payload: Any, headers: dict[str, str] | None = None
    ) -> None:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    # --------------------------------------------------------------- body

    def _read_json(self) -> Any:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise HttpError(411, "Content-Length required")
        try:
            length = int(raw_length)
        except ValueError:
            raise HttpError(400, "invalid Content-Length") from None
        if length < 0 or length > MAX_BODY:
            raise HttpError(413, f"request body too large (max {MAX_BODY} bytes)")
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise HttpError(400, "invalid JSON") from None

    # --------------------------------------------------------------- auth

    def _authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        scheme, _, value = header.partition(" ")
        if scheme.lower() != "bearer":
            return False
        token = value.strip().encode("utf-8")
        return hmac.compare_digest(token, self.server.ctx.token.encode("utf-8"))

    def _require_auth(self) -> None:
        if not self._authorized():
            raise HttpError(401, "unauthorized", {"WWW-Authenticate": "Bearer"})

    # ------------------------------------------------------------- routing

    def _dispatch(self, method: str) -> None:
        try:
            path = urlsplit(self.path).path
            if len(path) > 1:
                path = path.rstrip("/") or "/"
            if method == "GET":
                self._handle_get(path)
            elif method == "POST":
                body = self._read_json()
                self._handle_post(path, body)
            else:
                # The request body was not read; do not parse it as a request.
                self.close_connection = True
                raise HttpError(
                    405, "method not allowed", {"Allow": "GET, HEAD, POST"}
                )
        except HttpError as exc:
            if exc.status in (411, 413):
                # The request body was not drained; do not reuse the socket.
                self.close_connection = True
            self._send_json(exc.status, {"error": exc.message}, exc.headers)
        except ValidationError as exc:
            self._send_json(400, {"error": str(exc)})
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:  # noqa: BLE001 - last line of defence
            logger.exception("unhandled error for %s %s", self.command, self.path)
            self.close_connection = True
            try:
                self._send_json(500, {"error": "internal server error"})
            except OSError:
                pass

    def _handle_get(self, path: str) -> None:
        ctx = self.server.ctx
        if path == "/healthz":
            return self._send_json(200, {"status": "ok"})
        self._require_auth()
        if path == "/api/v1/ping":
            return self._send_json(
                200,
                {"ok": True, "server_time": ctx.clock(), "version": __version__},
            )
        if path == "/api/v1/export":
            snapshot = ctx.store.snapshot()
            return self._send_json(
                200,
                {
                    "server_time": ctx.clock(),
                    "tasks": snapshot.tasks,
                    "completions": snapshot.completions,
                    "devices": ctx.store.devices(),
                },
            )
        raise HttpError(404, "not found")

    def _handle_post(self, path: str, body: Any) -> None:
        self._require_auth()
        ctx = self.server.ctx
        if path == "/api/v1/sync":
            request = parse_sync_body(body)
            result = ctx.store.merge(
                request.tasks, request.completions, request.device_id, ctx.clock()
            )
            if result.changed:
                for device_id, endpoint in ctx.store.push_subscribers():
                    if device_id != request.device_id:
                        ctx.push.send(endpoint, {"type": "sync"})
            return self._send_json(
                200,
                {
                    "server_time": ctx.clock(),
                    "tasks": result.tasks,
                    "completions": result.completions,
                },
            )
        if path == "/api/v1/push/register":
            device_id, endpoint = normalize_push_registration(body)
            ctx.store.set_push_endpoint(device_id, endpoint)
            return self._send_json(200, {"ok": True})
        raise HttpError(404, "not found")

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_HEAD(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")


def create_server(
    host: str,
    port: int,
    store: ServerStore,
    token: str,
    push: Any,
    clock: Callable[[], int] | None = None,
) -> StrideHTTPServer:
    if not token:
        raise ValueError("token must not be empty")
    ctx = AppContext(store=store, token=token, push=push, clock=clock or _now_ms)
    return StrideHTTPServer((host, port), ctx)
