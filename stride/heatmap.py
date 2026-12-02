"""GitHub-style activity heatmap widget for completed tasks."""

from __future__ import annotations

import time
from datetime import date, timedelta

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Gdk, Gtk, Pango, PangoCairo  # noqa: E402

# Palette mirrors the Vague colour scheme (vague.nvim).
BG = "#141415"
ACCENT = "#9ed474"
TEXT = "#cdcdcd"
DIM = "#878787"
FAINT = "#606079"
GAP = 3
TOP = 16          # room for month labels
LEFT = 30         # room for weekday labels
CELL_MAX = 11
CELL_MIN = 7


def _rgb(hex_color: str) -> tuple[float, float, float]:
    return (
        int(hex_color[1:3], 16) / 255,
        int(hex_color[3:5], 16) / 255,
        int(hex_color[5:7], 16) / 255,
    )


def _mix(a: str, b: str, t: float) -> tuple[float, float, float]:
    ar, ag, ab = int(a[1:3], 16) / 255, int(a[3:5], 16) / 255, int(a[5:7], 16) / 255
    br, bg_, bb = int(b[1:3], 16) / 255, int(b[3:5], 16) / 255, int(b[5:7], 16) / 255
    return (ar + (br - ar) * t, ag + (bg_ - ag) * t, ab + (bb - ab) * t)


RAMP = [_mix(BG, ACCENT, t) for t in (0.0, 0.30, 0.52, 0.76, 1.0)]
EMPTY = _mix(BG, "#cdcdcd", 0.07)


def _rounded(cr, x: float, y: float, w: float, h: float, r: float) -> None:
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -1.5707963, 0)
    cr.arc(x + w - r, y + h - r, r, 0, 1.5707963)
    cr.arc(x + r, y + h - r, r, 1.5707963, 3.1415926)
    cr.arc(x + r, y + r, r, 3.1415926, 4.7123890)
    cr.close_path()


def _level(count: int, counts: dict[date, int]) -> int:
    if count <= 0:
        return 0
    peak = max(counts.values() or [1])
    if peak <= 4:
        return min(4, count)
    # Scale to the busiest day so quiet weeks still show texture.
    ratio = count / peak
    if ratio >= 0.75:
        return 4
    if ratio >= 0.5:
        return 3
    if ratio >= 0.25:
        return 2
    return 1


class Heatmap(Gtk.Box):
    """A weeks x 7 grid of completion counts with hover + click."""

    WEEKS = 26
    HEIGHT = 112

    def __init__(self, on_day_selected=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._counts: dict[date, int] = {}
        self._cells: dict[tuple[int, int], tuple[date, float, float, float]] = {}
        self._weeks = self.WEEKS
        self._hover: date | None = None
        self._selected: date | None = None
        self._summary = ""
        self._pulse_until = 0.0
        self._on_day_selected = on_day_selected

        self.area = Gtk.DrawingArea()
        self.area.set_content_height(self.HEIGHT)
        self.area.set_hexpand(True)
        self.area.set_draw_func(self._draw)
        self.area.add_controller(self._motion())
        self.area.add_controller(self._click())
        self.append(self.area)

        self.caption = Gtk.Label(xalign=0.0)
        self.caption.add_css_class("heatmap-caption")
        self.append(self.caption)

    # ------------------------------------------------------------- public API

    def set_counts(self, counts: dict[date, int], summary: str) -> None:
        self._counts = counts
        self._summary = summary
        self._refresh_caption()
        self.area.queue_draw()

    def set_selected(self, day: date | None) -> None:
        self._selected = day
        self.area.queue_draw()

    def pulse_today(self) -> None:
        self._pulse_until = time.monotonic() + 0.6
        self.area.add_tick_callback(self._tick)

    # -------------------------------------------------------------- internals

    def _tick(self, widget, frame_clock):
        widget.queue_draw()
        return time.monotonic() < self._pulse_until

    def _motion(self):
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        return motion

    def _click(self):
        click = Gtk.GestureClick()
        click.connect("released", self._on_click)
        return click

    def _on_motion(self, _c, x, y):
        day = None
        for (col, row), (d, cx, cy, size) in self._cells.items():
            if cx <= x <= cx + size and cy <= y <= cy + size:
                day = d
                break
        if day == self._hover:
            return
        self._hover = day
        self.area.set_cursor(
            Gdk.Cursor.new_from_name("pointer") if day else None
        )
        self._refresh_caption()
        self.area.queue_draw()

    def _on_leave(self, _c):
        self._hover = None
        self.area.set_cursor(None)
        self._refresh_caption()
        self.area.queue_draw()

    def _on_click(self, _c, _n, x, y):
        if self._hover and self._on_day_selected:
            self._on_day_selected(self._hover)

    def _refresh_caption(self) -> None:
        if self._hover is not None:
            n = self._counts.get(self._hover, 0)
            label = self._hover.strftime("%a %-d %b")
            self.caption.set_text(f"{label}  ·  {n} done" if n else f"{label}  ·  nothing")
        else:
            self.caption.set_text(self._summary)

    def _layout(self, width: float):
        gap = GAP
        top = TOP
        left = LEFT
        avail = max(60.0, width - left - 2)
        weeks = max(8, int((avail + gap) // (CELL_MAX + gap)))
        cell = (avail - (weeks - 1) * gap) / weeks
        cell = max(CELL_MIN, min(CELL_MAX, cell))
        # If cells shrank, use the extra width for more weeks rather than gaps.
        weeks = max(8, int((avail + gap) // (cell + gap)))
        return top, left, gap, cell, weeks

    def _draw(self, _area, cr, width, height):
        top, left, gap, cell, weeks = self._layout(width)
        self._weeks = weeks

        today = date.today()
        start = today - timedelta(days=today.weekday()) - timedelta(weeks=weeks - 1)
        self._cells = {}

        # Weekday labels, Monday-first.
        cr.set_source_rgb(*_rgb(DIM))
        font = Pango.FontDescription("8")
        for row, name in ((0, "Mon"), (2, "Wed"), (4, "Fri")):
            layout = self.create_pango_layout(name)
            layout.set_font_description(font)
            w, h = layout.get_pixel_size()
            cr.move_to(left - 5 - w, top + row * (cell + gap) + (cell - h) / 2)
            PangoCairo.show_layout(cr, layout)

        # Month labels.
        last_label_x = -100.0
        prev_month = None
        for col in range(weeks):
            monday = start + timedelta(weeks=col)
            if monday.month == prev_month:
                continue
            x = left + col * (cell + gap)
            if x - last_label_x < 34:
                continue
            prev_month = monday.month
            layout = self.create_pango_layout(monday.strftime("%b"))
            layout.set_font_description(font)
            cr.set_source_rgb(*_rgb(DIM))
            cr.move_to(x, 0)
            PangoCairo.show_layout(cr, layout)
            last_label_x = x

        # Cells.
        now = time.monotonic()
        pulse = 0.0
        if now < self._pulse_until:
            pulse = (self._pulse_until - now) / 0.6  # 1 -> 0

        for col in range(weeks):
            for row in range(7):
                day = start + timedelta(weeks=col, days=row)
                if day > today:
                    continue
                x = left + col * (cell + gap)
                y = top + row * (cell + gap)
                count = self._counts.get(day, 0)
                if count:
                    color = RAMP[_level(count, self._counts)]
                else:
                    color = EMPTY
                self._cells[(col, row)] = (day, x, y, cell)

                selected = day == self._selected
                hovered = day == self._hover

                if pulse and day == today:
                    color = _mix(ACCENT, "#ffffff", pulse * 0.5)
                if selected:
                    cr.set_source_rgb(*_mix(BG, TEXT, 0.75))
                    _rounded(cr, x - 1.5, y - 1.5, cell + 3, cell + 3, cell / 2)
                    cr.fill()

                cr.set_source_rgb(*color)
                _rounded(cr, x, y, cell, cell, max(2.0, cell * 0.24))
                cr.fill()

                if hovered:
                    cr.set_source_rgb(*_mix(BG, TEXT, 0.9))
                    cr.set_line_width(1.2)
                    _rounded(cr, x + 0.6, y + 0.6, cell - 1.2, cell - 1.2, cell * 0.22)
                    cr.stroke()
