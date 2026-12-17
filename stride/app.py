"""Stride — a todo widget with a completion heatmap."""

from __future__ import annotations

import subprocess
import sys
from datetime import date
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk, Pango  # noqa: E402

from .heatmap import Heatmap  # noqa: E402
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

        self._build_ui()
        self._install_shortcuts()
        self._choose_repeat(None)
        self.refresh()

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

        menu = Gtk.MenuButton()
        menu.set_icon_name("view-more-symbolic")
        menu.add_css_class("flat")
        menu.add_css_class("icon-button")
        menu.set_tooltip_text("Menu")
        model = Gio.Menu()
        model.append("Open data folder", "app.open-data-folder")
        model.append("Quit Stride", "app.quit")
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
            if self._repeat_revealer.get_reveal_child():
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
        self.refresh()
        entry.grab_focus()

    def select_day(self, day: date) -> None:
        if day > date.today():
            return
        self.filter_day = day
        self.refresh()

    def clear_filter(self) -> None:
        self.filter_day = None
        self.refresh()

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

        if done:
            heading = "DONE TODAY" if is_today else "COMPLETED"
            self.list.append(self._section_label(heading, top_gap=bool(due)))
            for task in done:
                self.list.append(self._task_row(task, done=True))

        if upcoming:
            self.list.append(self._section_label("UPCOMING", top_gap=True))
            for item in upcoming:
                self.list.append(self._task_row(item.task, done=False, due=item))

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
            return ""
        if due is not None and due.is_overdue(today):
            return _relative_day(due.due, today)
        return rec.label()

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
        self.refresh()
        self.heatmap.pulse_today()

    def _uncomplete(self, task_id: int, day: date) -> None:
        self.store.uncomplete(task_id, day)
        self.refresh()

    def _delete(self, task_id: int) -> None:
        self.store.delete(task_id)
        self.refresh()


class StrideApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.window: StrideWindow | None = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self._load_css()

        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.quit())
        self.add_action(quit_action)

        folder = Gio.SimpleAction.new("open-data-folder", None)
        folder.connect("activate", self._open_data_folder)
        self.add_action(folder)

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

    def do_activate(self):
        if self.window is None:
            self.window = StrideWindow(self)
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
    if "--count" in sys.argv[1:]:
        return _print_due_count()
    app = StrideApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
