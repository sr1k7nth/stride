"""Entry point: ``python -m stride_server`` (configured through the environment)."""

from __future__ import annotations

import logging
import os
import signal
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .app import create_server
from .push import PushSender
from .reminders import ReminderScheduler, resolve_tz
from .store import ServerStore, default_db_path


@dataclass(frozen=True)
class Config:
    token: str
    db_path: Path
    host: str
    port: int
    tz_name: str | None
    ntfy_token: str | None
    reminder_interval: float

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Config":
        env = os.environ if env is None else env
        token = (env.get("STRIDE_TOKEN") or "").strip()
        if not token:
            raise ValueError("STRIDE_TOKEN must be set to a non-empty secret")
        port_raw = (env.get("STRIDE_PORT") or "8080").strip()
        try:
            port = int(port_raw)
        except ValueError:
            raise ValueError(f"STRIDE_PORT must be an integer, got {port_raw!r}") from None
        if not 1 <= port <= 65535:
            raise ValueError(f"STRIDE_PORT out of range: {port}")
        interval_raw = (env.get("STRIDE_REMINDER_INTERVAL") or "30").strip()
        try:
            interval = float(interval_raw)
        except ValueError:
            raise ValueError(
                f"STRIDE_REMINDER_INTERVAL must be a number, got {interval_raw!r}"
            ) from None
        if interval <= 0:
            raise ValueError("STRIDE_REMINDER_INTERVAL must be positive")
        db = (env.get("STRIDE_DB") or "").strip()
        return cls(
            token=token,
            db_path=Path(db) if db else default_db_path(),
            host=(env.get("STRIDE_HOST") or "0.0.0.0").strip(),
            port=port,
            tz_name=(env.get("STRIDE_TZ") or "").strip() or None,
            ntfy_token=(env.get("STRIDE_NTFY_TOKEN") or "").strip() or None,
            reminder_interval=interval,
        )


def _interrupt(signum: int, frame: object) -> None:
    raise KeyboardInterrupt


def main() -> int:
    logging.basicConfig(
        level=os.environ.get("STRIDE_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    log = logging.getLogger("stride_server")
    try:
        config = Config.from_env()
        tz = resolve_tz(config.tz_name)
    except ValueError as exc:
        print(f"stride-server: {exc}", file=sys.stderr)
        return 2

    store = ServerStore(config.db_path)
    push = PushSender(token=config.ntfy_token)
    scheduler = ReminderScheduler(store, push, tz, interval=config.reminder_interval)
    httpd = create_server(config.host, config.port, store, config.token, push)
    signal.signal(signal.SIGTERM, _interrupt)
    scheduler.start()
    log.info(
        "stride-server %s listening on http://%s:%d (db=%s, tz=%s)",
        __version__,
        config.host,
        config.port,
        config.db_path,
        tz,
    )
    try:
        httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        log.info("shutting down")
    finally:
        httpd.server_close()
        scheduler.stop()
        push.close()
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
