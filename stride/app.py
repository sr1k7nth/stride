"""Stride — a todo widget with a completion heatmap."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

from .heatmap import Heatmap  # noqa: E402
from .reminders import (  # noqa: E402
    ReminderScheduler,
    format_reminder,
    notification_tag,
)
from .store import (  # noqa: E402
    BIWEEKLY,
    DAILY,
    INTERVAL,
    MONTHLY,
    WEEKDAYS,
    WEEKLY,
    Recurrence,
    Store,
    data_dir,
    normalize_reminder,
)
from .sync import (  # noqa: E402
    MAX_INTERVAL,
    MIN_INTERVAL,
    SyncClient,
    SyncConfig,
    SyncError,
    load_config,
    normalize_base_url,
    save_config,
)

APP_ID = "dev.sr1k7nth.Stride"
CSS_PATH = Path(__file__).with_name("style.css")

CHIPS: list[tuple[str, Recurrence | None]] = [
    ("Once", None),
    ("Daily", Recurrence(DAILY)),
    ("Weekdays", Recurrence(WEEKDAYS)),
    ("Weekly", Recurrence(WEEKLY)),
    ("Every 2 days", Recurrence(INTERVAL, 2)),
    ("Every 3 days", Recurrence(INTERVAL, 3)),
    ("Every 2 weeks", Recurrence(BIWEEKLY)),
    ("Monthly", Recurrence(MONTHLY)),
]


def _relative_day(day: date, today: date) -> str:
    delta = (day - today).days
    if delta == 0:
        return "today"
    if delta == 1:
        return "tomorrow"
    if delta == -1:
        return "yesterday"
    if delta > 1:
        return f"in {delta} days"
    return f"{-delta} days late"


def _move_in_order(ids: list[int], source_id: int, target_id: int) -> list[int]:
    """Move source_id next to target_id: before when dragging up, after when down."""
    if source_id == target_id or source_id not in ids or target_id not in ids:
        return list(ids)
    source_index = ids.index(source_id)
    target_index = ids.index(target_id)
    out = list(ids)
    out.remove(source_id)
    insert_at = out.index(target_id)
    if source_index < target_index:
        insert_at += 1
    out.insert(insert_at, source_id)
    return out


class StrideWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application):
        super().__init__(application=app, title="Stride")
        self.set_default_size(400, 660)
        self.set_size_request(340, 520)
        self.set_decorated(False)
        self.set_hide_on_close(True)
        self.add_css_class("stride-window")

        self.store = Store()
        self.filter_day: date | None = None
        self.pending_repeat: Recurrence | None = None
        self._chip_buttons: dict[str, Gtk.Button] = {}
        self._open_ids: list[int] = []
        self._drag_id: int | None = None

        # Sync state (network work runs on a worker thread; DB stays here).
        self.sync_cfg: SyncConfig = load_config(self.store)
        self._sync_in_flight = False
        self._sync_pending = False
        self._sync_source_id = 0
        self._sync_state = "ok" if self.sync_cfg.active else "off"
        self._sync_error = ""
        self._last_sync_attempt = 0.0

        # Reminders.
        self.reminders = ReminderScheduler(self.store)
        self.reminder_editor_for: int | None = None
        self._reminder_timer_id = 0
        self._sync_timer_id = 0

        self._build_ui()
        self._install_shortcuts()
        self._choose_repeat(None)
        self._update_sync_status()
        self.refresh()
        GLib.idle_add(self._startup_timers)

    def _startup_timers(self) -> bool:
        self._run_reminder_tick()
        self._sync_timer_id = GLib.timeout_add_seconds(5, self._periodic_sync_tick)
        self._reminder_timer_id = GLib.timeout_add_seconds(15, self._periodic_reminder_tick)
        if self.sync_cfg.active:
            self._last_sync_attempt = time.monotonic()
            self.start_sync("startup")
        return False

    # ------------------------------------------------------------------- UI

    def _build_ui(self) -> None:
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.card.add_css_class("card")
        self.set_child(self.card)

        self.card.append(self._build_header())
        self.card.append(self._build_body())

    def _build_header(self) -> Gtk.Widget:
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header.add_css_class("header")

        title = Gtk.Label(label="Stride")
        title.add_css_class("title")
        header.append(title)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        header.append(spacer)

        self.streak_pill = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.streak_pill.add_css_class("pill")
        dot = Gtk.Box()
        dot.add_css_class("dot")
        dot.set_size_request(6, 6)
        dot.set_valign(Gtk.Align.CENTER)
        self.streak_pill.append(dot)
        self.streak_label = Gtk.Label(label="start a streak")
        self.streak_pill.append(self.streak_label)
        header.append(self.streak_pill)

        self.sync_button = Gtk.Button()
        self.sync_button.add_css_class("flat")
        self.sync_button.add_css_class("sync-pill")
        self.sync_button.set_tooltip_text("Sync now")
        self.sync_button.set_valign(Gtk.Align.CENTER)
        self.sync_button.set_visible(False)
        self.sync_label = Gtk.Label(label="synced")
        self.sync_button.set_child(self.sync_label)
        self.sync_button.connect("clicked", lambda *_: self._on_sync_pill())
        header.append(self.sync_button)

        menu = Gtk.MenuButton()
        menu.set_icon_name("view-more-symbolic")
        menu.add_css_class("flat")
        menu.add_css_class("icon-button")
        menu.set_tooltip_text("Menu")
        model = Gio.Menu()
        model.append("Sync now", "app.sync-now")
        model.append("Sync settings…", "app.sync-settings")
        section = Gio.Menu()
        section.append("Open data folder", "app.open-data-folder")
        section.append("Quit Stride", "app.quit")
        model.append_section(None, section)
        menu.set_menu_model(model)
        header.append(menu)

        close = Gtk.Button()
        close.set_icon_name("window-close-symbolic")
        close.add_css_class("flat")
        close.add_css_class("icon-button")
        close.set_tooltip_text("Hide  (Esc)")
        close.connect("clicked", lambda *_: self.hide())
        header.append(close)

        handle = Gtk.WindowHandle()
        handle.set_child(header)
        return handle

    def _build_body(self) -> Gtk.Widget:
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class("body")

        self.add_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.add_row.add_css_class("add-row")

        self.entry = Gtk.Entry()
        self.entry.add_css_class("add-input")
        self.entry.set_placeholder_text("What needs doing?")
        self.entry.set_hexpand(True)
        self.entry.connect("activate", self._on_add)
        self.add_row.append(self.entry)

        self.repeat_button = Gtk.Button()
        self.repeat_button.add_css_class("repeat-button")
        self.repeat_button.set_tooltip_text("Repeat")
        self.repeat_label = Gtk.Label(label="Once")
        self.repeat_button.set_child(self.repeat_label)
        self.repeat_button.connect("clicked", lambda *_: self._toggle_tray())
        self.add_row.append(self.repeat_button)
        body.append(self.add_row)

        self.repeat_tray = self._build_repeat_tray()
        body.append(self.repeat_tray)

        self.sync_tray = self._build_sync_tray()
        body.append(self.sync_tray)

        self.filter_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.filter_bar.add_css_class("filter-bar")
        self.filter_label = Gtk.Label(xalign=0.0)
        self.filter_label.add_css_class("filter-label")
        self.filter_label.set_hexpand(True)
        self.filter_bar.append(self.filter_label)
        back = Gtk.Button(label="Back to today")
        back.add_css_class("chip-button")
        back.connect("clicked", lambda *_: self.clear_filter())
        self.filter_bar.append(back)
        self.filter_bar.set_visible(False)
        body.append(self.filter_bar)

        self.scroller = Gtk.ScrolledWindow()
        self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroller.set_vexpand(True)
        self.scroller.set_has_frame(False)
        self.scroller.add_css_class("task-scroll")

        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.list.add_css_class("task-list")
        self.scroller.set_child(self.list)
        body.append(self.scroller)

        sep = Gtk.Separator()
        sep.add_css_class("rule")
        body.append(sep)

        activity = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        activity.set_margin_top(2)
        heading = Gtk.Label(label="Activity", xalign=0.0)
        heading.add_css_class("section-label")
        activity.append(heading)
        filler = Gtk.Box()
        filler.set_hexpand(True)
        activity.append(filler)
        self.scope_label = Gtk.Label(label="6 months")
        self.scope_label.add_css_class("scope-label")
        activity.append(self.scope_label)
        body.append(activity)

        self.heatmap = Heatmap(on_day_selected=self.select_day)
        body.append(self.heatmap)

        return body

    def _build_repeat_tray(self) -> Gtk.Widget:
        revealer = Gtk.Revealer()
        revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        revealer.set_transition_duration(150)

        tray = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        tray.add_css_class("repeat-tray")

        row_a = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for label, rec in CHIPS[:4]:
            row_a.append(self._repeat_chip(label, rec))
        tray.append(row_a)

        row_b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for label, rec in CHIPS[4:]:
            row_b.append(self._repeat_chip(label, rec))
        tray.append(row_b)

        custom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        custom.add_css_class("custom-repeat")
        custom.append(Gtk.Label(label="Every", xalign=0.0))
        self.spin = Gtk.SpinButton.new_with_range(2, 30, 1)
        self.spin.set_value(4)
        self.spin.add_css_class("spin")
        self.spin.set_hexpand(False)
        custom.append(self.spin)
        custom.append(Gtk.Label(label="days", xalign=0.0))
        filler = Gtk.Box()
        filler.set_hexpand(True)
        custom.append(filler)
        use = Gtk.Button(label="Set")
        use.add_css_class("chip-button")
        use.connect("clicked", lambda *_: self._choose_repeat(Recurrence(INTERVAL, int(self.spin.get_value()))))
        custom.append(use)
        tray.append(custom)

        revealer.set_child(tray)
        self._repeat_revealer = revealer
        return revealer

    # ------------------------------------------------------------ sync tray

    def _build_sync_tray(self) -> Gtk.Widget:
        """Inline server settings tray (no separate dialog window/popover)."""
        revealer = Gtk.Revealer()
        revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        revealer.set_transition_duration(150)

        tray = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        tray.add_css_class("sync-tray")

        self.sync_url_entry = Gtk.Entry()
        self.sync_url_entry.set_placeholder_text(
            "Server URL, e.g. http://phone.tailnet.ts.net:8080"
        )
        self.sync_url_entry.set_hexpand(True)
        self.sync_url_entry.add_css_class("tray-input")
        tray.append(self.sync_url_entry)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.sync_token_entry = Gtk.Entry()
        self.sync_token_entry.set_placeholder_text("Bearer token")
        self.sync_token_entry.set_visibility(False)
        self.sync_token_entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.sync_token_entry.set_hexpand(True)
        self.sync_token_entry.add_css_class("tray-input")
        row.append(self.sync_token_entry)
        every = Gtk.Label(label="Every")
        row.append(every)
        self.sync_interval_spin = Gtk.SpinButton.new_with_range(
            MIN_INTERVAL, MAX_INTERVAL, 15
        )
        self.sync_interval_spin.set_value(60)
        self.sync_interval_spin.add_css_class("spin")
        row.append(self.sync_interval_spin)
        row.append(Gtk.Label(label="s"))
        tray.append(row)

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.sync_test_button = Gtk.Button(label="Test connection")
        self.sync_test_button.add_css_class("chip-button")
        self.sync_test_button.connect("clicked", lambda *_: self._on_test_connection())
        buttons.append(self.sync_test_button)
        save = Gtk.Button(label="Save")
        save.add_css_class("chip-button")
        save.add_css_class("primary")
        save.connect("clicked", lambda *_: self._on_save_sync())
        buttons.append(save)
        forget = Gtk.Button(label="Forget")
        forget.add_css_class("chip-button")
        forget.set_tooltip_text("Remove the server URL and token from this device")
        forget.connect("clicked", lambda *_: self._on_forget_sync())
        buttons.append(forget)
        filler = Gtk.Box()
        filler.set_hexpand(True)
        buttons.append(filler)
        close = Gtk.Button(label="Close")
        close.add_css_class("chip-button")
        close.connect("clicked", lambda *_: self._toggle_sync_tray(False))
        buttons.append(close)
        tray.append(buttons)

        self.sync_tray_status = Gtk.Label(xalign=0.0)
        self.sync_tray_status.add_css_class("tray-status")
        self.sync_tray_status.set_wrap(True)
        self.sync_tray_status.set_text(
            "Tokens are stored in the local Stride database. HTTPS (or a tailnet) recommended."
        )
        tray.append(self.sync_tray_status)

        revealer.set_child(tray)
        self._sync_revealer = revealer
        return revealer

    def open_sync_tray(self) -> None:
        cfg = self.sync_cfg
        self.sync_url_entry.set_text(cfg.url)
        self.sync_token_entry.set_text(cfg.token)
        self.sync_interval_spin.set_value(cfg.interval)
        self._set_sync_tray_status(
            f"Last error: {self._sync_error}" if self._sync_state == "error" and self._sync_error
            else "Tokens are stored in the local Stride database. HTTPS (or a tailnet) recommended."
        )
        self._toggle_sync_tray(True)
        self.sync_url_entry.grab_focus()

    def _toggle_sync_tray(self, show: bool | None = None) -> None:
        current = self._sync_revealer.get_reveal_child()
        target = (not current) if show is None else show
        if target:
            self._toggle_tray(False)
        self._sync_revealer.set_reveal_child(target)

    def _set_sync_tray_status(self, text: str, error: bool = False) -> None:
        self.sync_tray_status.set_text(text)
        self.sync_tray_status.remove_css_class("late")
        if error:
            self.sync_tray_status.add_css_class("late")

    def _sync_entries(self) -> tuple[str, str, int] | None:
        try:
            url = normalize_base_url(self.sync_url_entry.get_text())
        except ValueError as exc:
            self._set_sync_tray_status(str(exc), error=True)
            return None
        token = self.sync_token_entry.get_text().strip()
        if not token:
            self._set_sync_tray_status("Bearer token is required", error=True)
            return None
        return url, token, int(self.sync_interval_spin.get_value())

    def _on_test_connection(self) -> None:
        entries = self._sync_entries()
        if entries is None:
            return
        url, token, _interval = entries
        self._set_sync_tray_status("Testing connection…")
        self.sync_test_button.set_sensitive(False)
        threading.Thread(target=self._ping_worker, args=(url, token), daemon=True).start()

    def _ping_worker(self, url: str, token: str) -> None:
        try:
            info = SyncClient(url, token, timeout=10.0).ping()
        except SyncError as exc:
            GLib.idle_add(self._test_connection_done, None, str(exc))
            return
        except Exception as exc:  # noqa: BLE001 - report anything to the tray
            GLib.idle_add(self._test_connection_done, None, f"{type(exc).__name__}: {exc}")
            return
        GLib.idle_add(self._test_connection_done, info, None)

    def _test_connection_done(self, info, error) -> bool:
        self.sync_test_button.set_sensitive(True)
        if not self._sync_revealer.get_reveal_child():
            return False
        if error:
            self._set_sync_tray_status(f"Connection failed — {error}", error=True)
        else:
            version = info.get("version", "?")
            self._set_sync_tray_status(f"Connected — stride-server {version}")
        return False

    def _on_save_sync(self) -> None:
        entries = self._sync_entries()
        if entries is None:
            return
        url, token, interval = entries
        try:
            self.sync_cfg = save_config(
                self.store, SyncConfig(url=url, token=token, interval=interval, enabled=True)
            )
        except ValueError as exc:
            self._set_sync_tray_status(str(exc), error=True)
            return
        self._toggle_sync_tray(False)
        self._sync_state = "ok"
        self._sync_error = ""
        self._update_sync_status()
        self._last_sync_attempt = time.monotonic()
        self.start_sync("saved")

    def _on_forget_sync(self) -> None:
        if self._sync_source_id:
            GLib.source_remove(self._sync_source_id)
            self._sync_source_id = 0
        self.sync_cfg = save_config(self.store, SyncConfig())
        self._sync_state = "off"
        self._sync_error = ""
        self._sync_pending = False
        self.sync_url_entry.set_text("")
        self.sync_token_entry.set_text("")
        self._set_sync_tray_status("Sync disabled on this device; local data is untouched.")
        self._update_sync_status()

    def _on_sync_pill(self) -> None:
        if self.sync_cfg.active:
            self._last_sync_attempt = time.monotonic()
            self.start_sync("manual")
        else:
            self.open_sync_tray()

    # ------------------------------------------------------------------ sync

    def _schedule_sync(self) -> None:
        if not self.sync_cfg.active:
            return
        if self._sync_source_id:
            GLib.source_remove(self._sync_source_id)
        self._sync_source_id = GLib.timeout_add(1200, self._sync_debounce)

    def _sync_debounce(self) -> bool:
        self._sync_source_id = 0
        self._last_sync_attempt = time.monotonic()
        self.start_sync("edit")
        return False

    def _periodic_sync_tick(self) -> bool:
        if self.sync_cfg.active and not self._sync_in_flight:
            if time.monotonic() - self._last_sync_attempt >= self.sync_cfg.interval:
                self._last_sync_attempt = time.monotonic()
                self.start_sync("periodic")
        return True

    def start_sync(self, reason: str = "manual") -> None:
        cfg = self.sync_cfg
        if not cfg.active:
            if reason == "manual":
                self.open_sync_tray()
            return
        if self._sync_in_flight:
            self._sync_pending = True
            return
        self._sync_in_flight = True
        self._sync_state = "syncing"
        self._update_sync_status()
        snapshot = self.store.export_snapshot()
        device_id = self.store.device_id()
        threading.Thread(
            target=self._sync_worker,
            args=(cfg, device_id, snapshot["tasks"], snapshot["completions"]),
            daemon=True,
        ).start()

    def _sync_worker(self, cfg: SyncConfig, device_id: str, tasks, completions) -> None:
        try:
            result = SyncClient(cfg.url, cfg.token).sync_remote(device_id, tasks, completions)
        except SyncError as exc:
            GLib.idle_add(self._sync_done, None, str(exc))
            return
        except Exception as exc:  # noqa: BLE001 - surfaced in the status pill
            GLib.idle_add(self._sync_done, None, f"{type(exc).__name__}: {exc}")
            return
        GLib.idle_add(self._sync_done, result, None)

    def _sync_done(self, result, error) -> bool:
        self._sync_in_flight = False
        if error:
            self._sync_state = "error"
            self._sync_error = error
            self.store.set_meta("last_sync_error", error)
            self._update_sync_status()
        else:
            try:
                self.store.apply_snapshot(result["tasks"], result["completions"])
            except Exception as exc:  # noqa: BLE001 - keep the app usable
                self._sync_state = "error"
                self._sync_error = f"could not apply snapshot: {exc}"
                self._update_sync_status()
                return False
            self.store.set_meta("last_sync_ms", str(int(time.time() * 1000)))
            self.store.set_meta("last_sync_error", "")
            self._sync_state = "ok"
            self._sync_error = ""
            self._update_sync_status()
            self.refresh()
            self._run_reminder_tick()
        if self._sync_pending:
            self._sync_pending = False
            self._last_sync_attempt = time.monotonic()
            self.start_sync("pending")
        return False

    def _update_sync_status(self) -> None:
        active = self.sync_cfg.active
        self.sync_button.set_visible(active)
        self.sync_button.remove_css_class("syncing")
        self.sync_button.remove_css_class("error")
        if not active:
            return
        if self._sync_state == "syncing" or self._sync_in_flight:
            text, tooltip = "syncing…", "Syncing with the server…"
            self.sync_button.add_css_class("syncing")
        elif self._sync_state == "error":
            text, tooltip = "sync offline", self._sync_error or "Sync failed"
            self.sync_button.add_css_class("error")
        else:
            last = self.store.get_meta("last_sync_ms")
            stamp = ""
            if last:
                try:
                    stamp = datetime.fromtimestamp(int(last) / 1000).strftime("%H:%M")
                except (ValueError, OSError, OverflowError):
                    stamp = ""
            text, tooltip = (f"synced {stamp}" if stamp else "sync on"), "Sync now"
        self.sync_label.set_text(text)
        self.sync_button.set_tooltip_text(tooltip)

    # ------------------------------------------------------------- reminders

    def _periodic_reminder_tick(self) -> bool:
        self._run_reminder_tick()
        return True

    def _run_reminder_tick(self) -> None:
        try:
            due = self.reminders.tick()
        except Exception:  # noqa: BLE001 - never let a reminder tick kill the app
            return
        app = self.get_application()
        for reminder in due:
            if app is None:
                continue
            title, body = format_reminder(reminder)
            notif = Gio.Notification.new(title)
            notif.set_body(body)
            notif.set_default_action("app.show")
            # GNotification ids travel over D-Bus; keep them path-safe.
            notif_id = notification_tag(
                reminder["task_uuid"], reminder["occurrence"]
            ).replace(":", "-")
            app.send_notification(notif_id, notif)

    def _open_reminder_editor(self, task) -> None:
        if self.reminder_editor_for == task.id:
            self.reminder_editor_for = None
        else:
            self.reminder_editor_for = task.id
            self._toggle_tray(False)
            self._toggle_sync_tray(False)
        self.refresh()

    def _close_reminder_editor(self) -> None:
        self.reminder_editor_for = None

    def _reminder_editor(self, task) -> Gtk.Widget:
        """Inline editor shown directly below the task row."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.add_css_class("reminder-editor")

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Remind at"))
        time_entry = Gtk.Entry()
        time_entry.set_placeholder_text("HH:MM")
        time_entry.set_max_length(5)
        time_entry.set_width_chars(6)
        time_entry.add_css_class("tray-input")
        default_time = (datetime.now() + timedelta(hours=1)).strftime("%H:00")
        time_entry.set_text(task.reminder_time or default_time)
        row.append(time_entry)

        date_entry: Gtk.Entry | None = None
        if not task.is_recurring:
            row.append(Gtk.Label(label="on"))
            date_entry = Gtk.Entry()
            date_entry.set_placeholder_text("YYYY-MM-DD")
            date_entry.set_max_length(10)
            date_entry.set_width_chars(11)
            date_entry.add_css_class("tray-input")
            date_entry.set_text(task.reminder_date or date.today().isoformat())
            row.append(date_entry)
        else:
            row.append(Gtk.Label(label="on each due day"))
        filler = Gtk.Box()
        filler.set_hexpand(True)
        row.append(filler)
        box.append(row)

        error = Gtk.Label(xalign=0.0)
        error.add_css_class("reminder-error")
        error.set_wrap(True)
        error.set_visible(False)
        box.append(error)

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        def on_save(*_):
            raw_time = time_entry.get_text().strip()
            raw_date = date_entry.get_text().strip() if date_entry is not None else None
            try:
                if not raw_time:
                    raise ValueError("Enter a time as HH:MM")
                if not task.is_recurring and not raw_date:
                    raise ValueError("Pick a date (YYYY-MM-DD) for a one-off reminder")
                when, day = normalize_reminder(
                    raw_time, raw_date, recurring=task.is_recurring
                )
            except ValueError as exc:
                error.set_text(str(exc))
                error.set_visible(True)
                return
            self.store.set_reminder(task.id, when, day)
            self._close_reminder_editor()
            self._after_change()
            self._run_reminder_tick()

        def on_remove(*_):
            self.store.set_reminder(task.id, None)
            self._close_reminder_editor()
            self._after_change()

        def on_cancel(*_):
            self._close_reminder_editor()
            self.refresh()

        save = Gtk.Button(label="Set reminder")
        save.add_css_class("chip-button")
        save.add_css_class("primary")
        save.connect("clicked", on_save)
        buttons.append(save)
        if task.reminder_time:
            remove = Gtk.Button(label="Remove")
            remove.add_css_class("chip-button")
            remove.connect("clicked", on_remove)
            buttons.append(remove)
        gap = Gtk.Box()
        gap.set_hexpand(True)
        buttons.append(gap)
        cancel = Gtk.Button(label="Cancel")
        cancel.add_css_class("chip-button")
        cancel.connect("clicked", on_cancel)
        buttons.append(cancel)
        box.append(buttons)

        for entry in (time_entry, date_entry):
            if entry is not None:
                entry.connect("activate", on_save)
        return box

    @staticmethod
    def _reminder_tooltip(task) -> str:
        if not task.reminder_time:
            return "Add reminder"
        if task.is_recurring:
            return f"Reminder every due day at {task.reminder_time}"
        if task.reminder_date:
            return f"Reminder on {task.reminder_date} at {task.reminder_time}"
        return f"Reminder at {task.reminder_time} — no date set, so it will not fire"

    def _repeat_chip(self, label: str, rec: Recurrence | None) -> Gtk.Widget:
        button = Gtk.Button(label=label)
        button.add_css_class("chip")
        button.connect("clicked", lambda *_: self._choose_repeat(rec))
        key = "once" if rec is None else rec.label()
        self._chip_buttons[key] = button
        return button

    def _install_shortcuts(self) -> None:
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)

    def _on_key(self, _c, keyval, _code, state):
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        if keyval == Gdk.KEY_Escape:
            if self._sync_revealer.get_reveal_child():
                self._toggle_sync_tray(False)
            elif self.reminder_editor_for is not None:
                self._close_reminder_editor()
                self.refresh()
            elif self._repeat_revealer.get_reveal_child():
                self._toggle_tray(False)
            elif self.filter_day is not None:
                self.clear_filter()
            else:
                self.hide()
            return True
        if ctrl and keyval in (Gdk.KEY_q, Gdk.KEY_Q):
            self.get_application().quit()
            return True
        if ctrl and keyval in (Gdk.KEY_n, Gdk.KEY_N):
            self.clear_filter()
            self.entry.grab_focus()
            return True
        return False

    # ---------------------------------------------------------------- actions

    def _toggle_tray(self, show: bool | None = None) -> None:
        current = self._repeat_revealer.get_reveal_child()
        target = (not current) if show is None else show
        self._repeat_revealer.set_reveal_child(target)
        self.repeat_button.remove_css_class("open")
        if target:
            self.repeat_button.add_css_class("open")

    def _choose_repeat(self, rec: Recurrence | None) -> None:
        self.pending_repeat = rec
        self.repeat_label.set_text("Once" if rec is None else rec.label().capitalize())
        self.repeat_button.remove_css_class("active")
        if rec is not None:
            self.repeat_button.add_css_class("active")
        for key, button in self._chip_buttons.items():
            button.remove_css_class("selected")
        key = "once" if rec is None else rec.label()
        if key in self._chip_buttons:
            self._chip_buttons[key].add_css_class("selected")
        self._toggle_tray(False)

    def _on_add(self, entry: Gtk.Entry) -> None:
        title = entry.get_text().strip()
        if not title:
            return
        self.store.add(title, self.pending_repeat)
        entry.set_text("")
        self._choose_repeat(None)
        self._after_change()
        entry.grab_focus()

    def select_day(self, day: date) -> None:
        if day > date.today():
            return
        self.filter_day = day
        self.reminder_editor_for = None
        self.refresh()

    def clear_filter(self) -> None:
        self.filter_day = None
        self.reminder_editor_for = None
        self.refresh()

    def _after_change(self) -> None:
        """Refresh the UI after a local edit and schedule a debounced sync."""
        self.refresh()
        self._schedule_sync()

    # ---------------------------------------------------------------- refresh

    def refresh(self) -> None:
        counts = self.store.daily_counts()
        current, best = self.store.streaks(counts)
        total = self.store.total_completed()

        self.streak_label.set_text(
            f"{current}-day streak" if current else "start a streak"
        )

        if best >= 2:
            summary = f"{total} done all time  ·  best {best} days"
        else:
            summary = f"{total} done all time"
        self.heatmap.set_counts(counts, summary)
        self.heatmap.set_selected(self.filter_day)

        self._rebuild_list()

    def _rebuild_list(self) -> None:
        previous = self.scroller.get_vadjustment().get_value()
        while (child := self.list.get_first_child()) is not None:
            self.list.remove(child)

        today = date.today()
        is_today = self.filter_day is None or self.filter_day == today
        self.filter_bar.set_visible(self.filter_day is not None)
        self.add_row.set_visible(self.filter_day is None)

        if self.filter_day is not None:
            day = self.filter_day
            self.filter_label.set_text(
                f"{day.strftime('%A %-d %B')}  ·  {len(self.store.completed_on(day))} done"
            )

        open_tasks = self.store.open_tasks(today) if self.filter_day is None else []
        self._open_ids = [o.task.id for o in open_tasks]
        due = [o for o in open_tasks if o.is_due(today) and not o.completed_today]
        upcoming = [o for o in open_tasks if not o.is_due(today) and not o.completed_today]
        done = self.store.completed_on(self.filter_day or today)

        if due:
            self.list.append(self._section_label("TO DO"))
            for item in due:
                self.list.append(self._task_row(item.task, done=False, due=item))
                if self.reminder_editor_for == item.task.id:
                    self.list.append(self._reminder_editor(item.task))

        if done:
            heading = "DONE TODAY" if is_today else "COMPLETED"
            self.list.append(self._section_label(heading, top_gap=bool(due)))
            for task in done:
                self.list.append(self._task_row(task, done=True))

        if upcoming:
            self.list.append(self._section_label("UPCOMING", top_gap=True))
            for item in upcoming:
                self.list.append(self._task_row(item.task, done=False, due=item))
                if self.reminder_editor_for == item.task.id:
                    self.list.append(self._reminder_editor(item.task))

        if not due and not done and not upcoming:
            self.list.append(self._empty_state())

        def restore():
            self.scroller.get_vadjustment().set_value(previous)
            return False

        GLib.idle_add(restore)

    def _section_label(self, text: str, top_gap: bool = False) -> Gtk.Widget:
        label = Gtk.Label(label=text, xalign=0.0)
        label.add_css_class("section-label")
        label.set_margin_start(6)
        label.set_margin_top(12 if top_gap else 2)
        label.set_margin_bottom(4)
        return label

    def _empty_state(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_valign(Gtk.Align.CENTER)
        box.set_vexpand(True)
        box.add_css_class("empty")

        if self.filter_day is not None:
            title, hint = "A quiet day", "No tasks were completed on this date."
        else:
            title, hint = "Nothing on the list", "Type above and press Enter to add the first task."

        label = Gtk.Label(label=title)
        label.add_css_class("empty-title")
        box.append(label)
        hint_label = Gtk.Label(label=hint)
        hint_label.add_css_class("empty-hint")
        hint_label.set_wrap(True)
        hint_label.set_justify(Gtk.Justification.CENTER)
        box.append(hint_label)
        return box

    def _task_row(self, task, done: bool, due=None) -> Gtk.Widget:
        today = date.today()
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.add_css_class("task-row")
        if done:
            row.add_css_class("done")
        elif due is not None and not due.is_due(today):
            row.add_css_class("upcoming")

        if not done:
            row.append(self._drag_handle(row, task))

        check = Gtk.CheckButton()
        check.add_css_class("taskcheck")
        check.set_active(done)
        check.set_valign(Gtk.Align.CENTER)
        if done:
            day = self.filter_day or today
            check.connect("toggled", lambda *_: self._uncomplete(task.id, day))
        else:
            check.connect("toggled", lambda *_: self._complete(task.id))
        row.append(check)

        label = Gtk.Label(xalign=0.0)
        label.set_hexpand(True)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_single_line_mode(True)
        label.add_css_class("task-label")
        if done:
            label.add_css_class("done")
            label.set_markup(f"<s>{GLib.markup_escape_text(task.title)}</s>")
        else:
            label.set_text(task.title)
        row.append(label)

        hint = self._row_hint(task, done, due, today)
        if hint:
            hint_label = Gtk.Label(label=hint)
            hint_label.add_css_class("row-hint")
            if due is not None and due.is_overdue(today) and not done:
                hint_label.add_css_class("late")
            row.append(hint_label)

        if not done:
            bell = Gtk.Button()
            bell.set_icon_name(
                "alarm-symbolic" if task.reminder_time else "preferences-system-time-symbolic"
            )
            bell.add_css_class("bell-button")
            if task.reminder_time:
                bell.add_css_class("has-reminder")
            bell.set_tooltip_text(self._reminder_tooltip(task))
            bell.set_valign(Gtk.Align.CENTER)
            bell.connect("clicked", lambda *_, t=task: self._open_reminder_editor(t))
            row.append(bell)

        edit = Gtk.Button()
        edit.set_icon_name("document-edit-symbolic")
        edit.add_css_class("edit-button")
        edit.set_tooltip_text("Rename")
        edit.set_valign(Gtk.Align.CENTER)
        edit.connect("clicked", lambda *_: self._begin_edit(row, label, task))
        row.append(edit)
        reveal = []

        if not done:
            remove = Gtk.Button()
            remove.set_icon_name("window-close-symbolic")
            remove.add_css_class("delete-button")
            remove.set_tooltip_text("Delete")
            remove.set_valign(Gtk.Align.CENTER)
            remove.connect("clicked", lambda *_: self._delete(task.id))
            row.append(remove)
            reveal.append(remove)
            row.add_controller(self._drop_target(row, task))
        else:
            undo = Gtk.Label(label="undo")
            undo.add_css_class("undo-hint")
            row.append(undo)

        if reveal:
            self._reveal_on_hover(row, *reveal)
        return row

    # ------------------------------------------------------------ reordering

    def _drag_handle(self, row: Gtk.Widget, task) -> Gtk.Widget:
        handle = Gtk.Image.new_from_icon_name("drag-handle-symbolic")
        handle.add_css_class("drag-handle")
        handle.set_tooltip_text("Drag to reorder")
        handle.set_valign(Gtk.Align.CENTER)
        handle.set_opacity(0.35)

        source = Gtk.DragSource.new()
        source.set_actions(Gdk.DragAction.MOVE)

        def on_prepare(src, _x, _y):
            self._drag_id = task.id
            try:
                src.set_icon(Gtk.WidgetPaintable.new(row), 16, 16)
            except Exception:
                pass
            return Gdk.ContentProvider.new_for_value(f"stride-task:{task.id}")

        def on_end(_source, _drag, _paintable=None):
            self._drag_id = None

        source.connect("prepare", on_prepare)
        source.connect("drag-end", on_end)
        handle.add_controller(source)
        return handle

    def _drop_target(self, row: Gtk.Widget, task) -> Gtk.DropTarget:
        target = Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.MOVE)

        def on_enter(_target, _x, _y):
            row.add_css_class("drop-target")
            return Gdk.DragAction.MOVE

        def on_leave(_target):
            row.remove_css_class("drop-target")

        def on_drop(_target, value, _x, _y):
            row.remove_css_class("drop-target")
            return self._handle_drop(value, task.id)

        target.connect("enter", on_enter)
        target.connect("leave", on_leave)
        target.connect("drop", on_drop)
        return target

    def _handle_drop(self, value, target_id: int) -> bool:
        if not isinstance(value, str) or not value.startswith("stride-task:"):
            return False
        try:
            source_id = int(value.split(":", 1)[1])
        except ValueError:
            return False
        ids = list(self._open_ids)
        new_ids = _move_in_order(ids, source_id, target_id)
        if new_ids == ids:
            return False
        self.store.reorder(new_ids)
        self._refresh_soon()
        self._schedule_sync()
        return True

    @staticmethod
    def _row_hint(task, done: bool, due, today: date) -> str:
        rec = task.recurrence
        if done:
            if rec is None:
                return ""
            anchor = (
                date.fromtimestamp(task.last_completed_at)
                if task.last_completed_at
                else today
            )
            return f"next {_relative_day(rec.advance(anchor), today)}"
        if rec is None:
            base = ""
        elif due is not None and due.is_overdue(today):
            base = _relative_day(due.due, today)
        else:
            base = rec.label()
        if task.reminder_time:
            base = f"{base} · {task.reminder_time}" if base else task.reminder_time
        return base

    @staticmethod
    def _reveal_on_hover(row: Gtk.Widget, *children: Gtk.Widget) -> None:
        motion = Gtk.EventControllerMotion()

        def show(*_):
            for child in children:
                child.set_opacity(0.65)

        def hide(*_):
            for child in children:
                child.set_opacity(0.0)

        motion.connect("enter", show)
        motion.connect("leave", hide)
        for child in children:
            child.set_opacity(0.0)
        row.add_controller(motion)

    def _refresh_soon(self) -> None:
        GLib.idle_add(self._refresh_idle)

    def _refresh_idle(self) -> bool:
        self.refresh()
        return False

    def _begin_edit(self, row: Gtk.Widget, label: Gtk.Label, task) -> None:
        entry = Gtk.Entry()
        entry.set_text(task.title)
        entry.set_hexpand(True)
        entry.set_valign(Gtk.Align.CENTER)
        entry.add_css_class("rename-input")
        row.insert_child_after(entry, label)
        label.set_visible(False)

        finished = False

        def finish(save: bool) -> None:
            nonlocal finished
            if finished:
                return
            finished = True
            if save:
                new_title = entry.get_text().strip()
                if new_title and new_title != task.title:
                    self.store.rename(task.id, new_title)
                    self._schedule_sync()
            self._refresh_soon()

        entry.connect("activate", lambda *_: finish(True))

        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda *_: finish(True))
        entry.add_controller(focus)

        keys = Gtk.EventControllerKey()

        def on_key(_controller, keyval, _keycode, _state):
            if keyval == Gdk.KEY_Escape:
                finish(False)
                return True
            return False

        keys.connect("key-pressed", on_key)
        entry.add_controller(keys)

        entry.grab_focus()
        entry.select_region(0, -1)

    def _complete(self, task_id: int) -> None:
        self.store.complete(task_id)
        self._after_change()
        self.heatmap.pulse_today()

    def _uncomplete(self, task_id: int, day: date) -> None:
        self.store.uncomplete(task_id, day)
        self._after_change()

    def _delete(self, task_id: int) -> None:
        self.store.delete(task_id)
        if self.reminder_editor_for == task_id:
            self.reminder_editor_for = None
        self._after_change()


class StrideApp(Gtk.Application):
    def __init__(self, background: bool = False):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.window: StrideWindow | None = None
        self._startup_background = background

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self._load_css()

        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.quit())
        self.add_action(quit_action)

        folder = Gio.SimpleAction.new("open-data-folder", None)
        folder.connect("activate", self._open_data_folder)
        self.add_action(folder)

        sync_now = Gio.SimpleAction.new("sync-now", None)
        sync_now.connect("activate", lambda *_: self._sync_now())
        self.add_action(sync_now)

        sync_settings = Gio.SimpleAction.new("sync-settings", None)
        sync_settings.connect("activate", lambda *_: self._open_sync_settings())
        self.add_action(sync_settings)

        # Default action of reminder notifications: bring the window back.
        show = Gio.SimpleAction.new("show", None)
        show.connect("activate", lambda *_: self._show_window())
        self.add_action(show)

        self.set_accels_for_action("app.quit", ["<Primary>q"])
        self.set_accels_for_action("app.open-data-folder", ["<Primary>d"])

    def _load_css(self):
        if not CSS_PATH.exists():
            return
        provider = Gtk.CssProvider()
        provider.load_from_path(str(CSS_PATH))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def _open_data_folder(self, *_):
        path = data_dir()
        path.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["xdg-open", str(path)])

    def _sync_now(self):
        if self.window is not None:
            self.window.start_sync("manual")

    def _open_sync_settings(self):
        self._show_window(open_sync=True)

    def _show_window(self, open_sync: bool = False):
        if self.window is None:
            self.window = StrideWindow(self)
        self.window.present()
        if open_sync:
            self.window.open_sync_tray()
        else:
            self.window.entry.grab_focus()

    def do_activate(self):
        if self.window is None:
            self.window = StrideWindow(self)
            if self._startup_background:
                # Autostarted with the session: stay running quietly for
                # reminders and sync; launching Stride again shows the window.
                self._startup_background = False
                return
        else:
            # Clicking the taskbar icon again toggles the widget.
            if self.window.get_visible() and self.window.is_active():
                self.window.hide()
                return
        self.window.present()
        self.window.entry.grab_focus()


def _print_due_count() -> int:
    """Headless helper for the bar widget: prints the number of tasks due today."""
    store = Store()
    today = date.today()
    due = [o for o in store.open_tasks(today) if o.is_due(today) and not o.completed_today]
    print(len(due))
    store.close()
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--count" in args:
        return _print_due_count()
    background = "--background" in args
    # Strip our own flags: Gtk.Application would otherwise treat them as files.
    forwarded = [sys.argv[0]] + [a for a in args if a != "--background"]
    app = StrideApp(background=background)
    return app.run(forwarded)


if __name__ == "__main__":
    raise SystemExit(main())
