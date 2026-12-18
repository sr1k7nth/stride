"""Sync client for the Stride server (docs/sync.md). Standard library only.

The network part (:class:`SyncClient`) is thread-safe and touches no SQLite;
the window snapshots the store on the main thread, calls ``sync_remote`` in a
worker thread, then applies the response back on the main thread.
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from .store import Store

DEFAULT_INTERVAL = 60
MIN_INTERVAL = 15
MAX_INTERVAL = 3600
USER_AGENT = "Stride-Desktop/1.1"


class SyncError(Exception):
    """A sync request failed; ``status`` is the HTTP status when there was one."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class SyncConfig:
    url: str = ""
    token: str = ""
    interval: int = DEFAULT_INTERVAL
    enabled: bool = False

    @property
    def configured(self) -> bool:
        return bool(self.url and self.token)

    @property
    def active(self) -> bool:
        return self.enabled and self.configured


def normalize_base_url(raw: str) -> str:
    """Canonical base URL: scheme + host, no trailing slash or /api/v1."""
    url = (raw or "").strip().rstrip("/")
    if not url:
        raise ValueError("Server URL is required")
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ValueError("Server URL must start with http:// or https://")
    host_part = url.split("://", 1)[1]
    if not host_part or host_part.startswith("/"):
        raise ValueError("Server URL needs a host")
    for suffix in ("/api/v1", "/api"):
        if url.endswith(suffix):
            url = url[: -len(suffix)].rstrip("/")
            break
    return url


def validate_config(cfg: SyncConfig) -> SyncConfig:
    url = normalize_base_url(cfg.url)
    token = (cfg.token or "").strip()
    if not token:
        raise ValueError("Bearer token is required")
    if any(ch.isspace() for ch in token):
        raise ValueError("Bearer token must not contain spaces")
    interval = int(cfg.interval)
    if not MIN_INTERVAL <= interval <= MAX_INTERVAL:
        raise ValueError(f"Sync interval must be between {MIN_INTERVAL} and {MAX_INTERVAL} seconds")
    return SyncConfig(url=url, token=token, interval=interval, enabled=True)


def load_config(store: Store) -> SyncConfig:
    try:
        interval = int(store.get_meta("sync_interval", str(DEFAULT_INTERVAL)) or DEFAULT_INTERVAL)
    except ValueError:
        interval = DEFAULT_INTERVAL
    return SyncConfig(
        url=store.get_meta("sync_url", "") or "",
        token=store.get_meta("sync_token", "") or "",
        interval=max(MIN_INTERVAL, min(MAX_INTERVAL, interval)),
        enabled=store.get_meta("sync_enabled", "0") == "1",
    )


def save_config(store: Store, cfg: SyncConfig) -> SyncConfig:
    """Validate and persist; raises ValueError with a user-facing message."""
    if not (cfg.url.strip() or cfg.token.strip()):
        cleared = SyncConfig()
        store.set_meta("sync_url", "")
        store.set_meta("sync_token", "")
        store.set_meta("sync_interval", str(DEFAULT_INTERVAL))
        store.set_meta("sync_enabled", "0")
        return cleared
    clean = validate_config(cfg)
    store.set_meta("sync_url", clean.url)
    store.set_meta("sync_token", clean.token)
    store.set_meta("sync_interval", str(clean.interval))
    store.set_meta("sync_enabled", "1")
    return clean


def _error_message(body: bytes) -> str:
    try:
        data = json.loads(body.decode("utf-8"))
        if isinstance(data, dict) and isinstance(data.get("error"), str):
            return data["error"]
    except (ValueError, UnicodeDecodeError):
        pass
    return ""


class SyncClient:
    def __init__(self, base_url: str, token: str, timeout: float = 15.0):
        self.base_url = normalize_base_url(base_url)
        self.token = token.strip()
        self.timeout = timeout

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = None
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        if payload is not None:
            data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base_url + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            try:
                message = _error_message(exc.read())
            finally:
                exc.close()
            if exc.code == 401:
                detail = "token rejected"
            elif exc.code == 413:
                detail = "snapshot too large"
            else:
                detail = message or exc.reason or "request failed"
            raise SyncError(f"HTTP {exc.code}: {detail}", status=exc.code) from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise SyncError(f"cannot reach server: {reason}") from None
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise SyncError("server returned invalid JSON") from None
        if not isinstance(parsed, dict):
            raise SyncError("server returned an unexpected response")
        return parsed

    def ping(self) -> dict[str, Any]:
        """Token check for the settings tray: returns ok/server_time/version."""
        data = self._request("GET", "/api/v1/ping")
        if data.get("ok") is not True:
            raise SyncError("server did not confirm the token")
        return data

    def sync_remote(self, device_id: str, tasks: list[dict], completions: list[dict]) -> dict[str, Any]:
        """POST our whole state and return the merged snapshot (no DB access)."""
        data = self._request(
            "POST",
            "/api/v1/sync",
            {"device_id": device_id, "tasks": tasks, "completions": completions},
        )
        if not isinstance(data.get("tasks"), list) or not isinstance(data.get("completions"), list):
            raise SyncError("server response is missing tasks/completions")
        return data


def sync_once(store: Store, client: SyncClient) -> dict[str, Any]:
    """Convenience for tests/CLI: export, POST, apply on this thread."""
    snapshot = store.export_snapshot()
    result = client.sync_remote(store.device_id(), snapshot["tasks"], snapshot["completions"])
    applied = store.apply_snapshot(result["tasks"], result["completions"])
    store.set_meta("last_sync_ms", str(int(__import__("time").time() * 1000)))
    store.set_meta("last_sync_error", "")
    return {"remote": result, "applied": applied}
