"""UnifiedPush / ntfy delivery.

Endpoints are ntfy topic URLs handed to the app by the ntfy Android
UnifiedPush distributor (or written down by hand for a self-hosted ntfy).
Payloads are small JSON objects sent as the POST body.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
import urllib.request
from typing import Any

logger = logging.getLogger("stride_server.push")


class PushSender:
    """Delivers pushes from a background thread so HTTP syncs never block."""

    def __init__(
        self,
        token: str | None = None,
        timeout: float = 5.0,
        queue_size: int = 256,
    ):
        self._token = token
        self._timeout = timeout
        self._queue: queue.Queue[tuple[str, dict[str, Any]] | None] = queue.Queue(
            maxsize=queue_size
        )
        self._thread = threading.Thread(
            target=self._run, name="stride-push", daemon=True
        )
        self._thread.start()

    def send(self, endpoint: str, payload: dict[str, Any]) -> None:
        try:
            self._queue.put_nowait((endpoint, payload))
        except queue.Full:
            logger.warning("push queue full; dropping %s notification", payload.get("type"))

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                return
            endpoint, payload = item
            try:
                self._post(endpoint, payload)
            except Exception as exc:  # noqa: BLE001 - delivery must never crash the loop
                logger.warning("push to %s failed: %s", _redact(endpoint), exc)

    def _post(self, endpoint: str, payload: dict[str, Any]) -> None:
        data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "stride-server/1",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        request = urllib.request.Request(endpoint, data=data, method="POST", headers=headers)
        with urllib.request.urlopen(request, timeout=self._timeout) as response:
            response.read(1024)

    def close(self) -> None:
        if not self._thread.is_alive():
            return
        try:
            self._queue.put(None, timeout=1)
        except queue.Full:
            return
        self._thread.join(timeout=self._timeout + 1)


def _redact(endpoint: str) -> str:
    """Topic URLs are capabilities; do not log them in full."""
    head, sep, tail = endpoint.rpartition("/")
    if not sep or len(tail) <= 4:
        return endpoint
    return f"{head}/…{tail[-4:]}"
