# Stride

**A tiny Linux todo widget with a GitHub-style completion heatmap.**

Stride is a frameless GTK4 app for your desktop: add tasks, tick them off, watch
your last six months fill up, and let recurring tasks come back when they are
next due. Everything is stored locally in SQLite — no account, no cloud. An
optional self-hostable sync server ([`server/`](server)) and an Android widget
with the same tasks are being added; see [Mobile and sync](#mobile-and-sync).

![Stride — todo list with a completion heatmap](docs/screenshot.png)

<p align="center">
  <img src="docs/bar.png" width="520" alt="Stride's checklist button in a DMS bar">
  <br>
  <sub>The optional DMS bar button, with a live count of tasks due today.</sub>
</p>

<p align="center">
  <a href="https://www.python.org/"><img alt="Python 3.9+" src="https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white"></a>
  <a href="https://docs.gtk.org/gtk4/"><img alt="GTK 4" src="https://img.shields.io/badge/GTK-4-4A86CF?logo=gtk&logoColor=white"></a>
  <a href="https://sqlite.org/"><img alt="SQLite" src="https://img.shields.io/badge/SQLite-local-003B57?logo=sqlite&logoColor=white"></a>
  <a href="https://github.com/vague-theme/vague.nvim"><img alt="Theme: Vague" src="https://img.shields.io/badge/theme-Vague-b4d4cf"></a>
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-9ed474"></a>
  <img alt="Platform: Linux" src="https://img.shields.io/badge/platform-Linux-FCC624?logo=linux&logoColor=black">
</p>

---

## Contents

- [Features](#features)
- [Supported environments](#supported-environments)
- [Requirements](#requirements)
- [Installation](#installation)
  - [Quick install](#quick-install)
  - [Bar button (DMS)](#bar-button-dms)
  - [Floating window and keybind (niri)](#floating-window-and-keybind-niri)
  - [Other desktops](#other-desktops)
- [Usage](#usage)
- [Repeat rules](#repeat-rules)
- [Heatmap and streaks](#heatmap-and-streaks)
- [Theming](#theming)
- [Your data](#your-data)
- [Mobile and sync](#mobile-and-sync)
- [Command line](#command-line)
- [Development](#development)
- [Troubleshooting](#troubleshooting)
- [Uninstall](#uninstall)
- [Credits and links](#credits-and-links)
- [License](#license)

---

## Features

- **Fast task capture** — type in the box, press <kbd>Enter</kbd>. Repeat rule is
  one click away.
- **Complete / undo** — click the circle. Recurring tasks keep their history and
  reappear on their next due date; one-off tasks stay done.
- **Rename in place** — click the pencil on any row, edit the title, press
  <kbd>Enter</kbd> to save or <kbd>Esc</kbd> to cancel.
- **Reorder the list** — drag a row by its handle (⠿) onto another row. The
  manual order is saved in the database and survives restarts.
- **Due, done and upcoming** — rows are grouped into `TO DO`, `DONE TODAY` and
  `UPCOMING`; overdue tasks show how many days late they are.
- **Completion heatmap** — six months of daily totals, shaded on a five-step
  ramp. Hover a cell for the date and count; click it to see that day's
  completed tasks.
- **Streaks** — consecutive days with at least one completion, plus your best
  run shown under the heatmap.
- **Bar badge** — the optional DMS widget shows how many tasks are due today and
  opens Stride on click.
- **Single instance** — launching `stride` again toggles the window instead of
  starting a second copy.
- **Local-first storage** — one SQLite file, plain Unix timestamps, easy to back
  up or inspect. Works offline; sync is optional and self-hosted.
- **Vague theme** — colours taken from [vague.nvim](https://github.com/vague-theme/vague.nvim);
  no gradients, no noise.

## Supported environments

Stride is a normal GTK4 application, so it runs on **any modern Linux desktop**.
The extras (bar button, floating rule, keybind) are desktop-specific.

| Environment | Status | Notes |
| --- | --- | --- |
| **Fedora 45 + [niri](https://github.com/YaLTeR/niri) + [DMS](https://github.com/duxlabs-dev/dux-shell)** | ✅ Tested | Reference setup: floating top-right window, `Mod+Shift+S`, bar button. |
| Other Wayland compositors — Hyprland, Sway, labwc, River, Wayfire | ✅ Works | Plain GTK4 window. Float/place it with your compositor's window rules; bind `stride` to a key. |
| GNOME, KDE Plasma, Xfce, Cinnamon, MATE | ✅ Works | Launch from the app menu or bind `stride` to a keyboard shortcut in your DE settings. |
| i3, bspwm, awesome, other X11 WMs | ✅ Works | Runs through GTK's X11 backend; use your WM to float it. |
| macOS / Windows | ❌ Not supported | Linux-only paths, XDG data dir and Linux packaging; untested elsewhere. |

**Tested on:** Fedora 45, Wayland, niri, Python 3.15, GTK 4.24, PyGObject 3.58.

## Requirements

| Requirement | Why |
| --- | --- |
| Linux | XDG paths, Unix timestamps, `.desktop` integration |
| Python 3.9+ | App and store |
| [GTK 4](https://docs.gtk.org/gtk4/) + [PyGObject](https://pygobject.gnome.org/) | UI |
| [PyCairo](https://pycairo.readthedocs.io/) + PangoCairo | Heatmap drawing |
| [SQLite](https://sqlite.org/) | Storage (bundled with Python) |

Install the system packages — no `pip install` is required:

```sh
# Fedora
sudo dnf install python3-gobject gtk4 python3-cairo

# Arch, CachyOS, EndeavourOS, Manjaro
sudo pacman -S python-gobject gtk4 python-cairo

# Debian, Ubuntu, Pop!_OS, Linux Mint
sudo apt install python3-gi gir1.2-gtk-4.0 python3-cairo
```

> **Using a virtualenv?** Create it with `--system-site-packages` so PyGObject
> and GTK's typelibs remain visible:
> `python3 -m venv --system-site-packages .venv`

Optional, only for the bar button and niri extras:

- [Dux Modular Shell (DMS)](https://github.com/duxlabs-dev/dux-shell) — formerly
  DankMaterialShell. Provides the plugin system for the taskbar button.
- [niri](https://github.com/YaLTeR/niri) — provides the floating window rule and
  `Mod+Shift+S` binding used here.

## Installation

### Quick install

```sh
git clone https://github.com/sr1k7nth/linux-todo.git
cd linux-todo
./install.sh
```

`install.sh` is per-user and never uses `sudo`. It installs:

| What | Where |
| --- | --- |
| Launcher script | `~/.local/bin/stride` |
| Desktop entry | `~/.local/share/applications/dev.sr1k7nth.Stride.desktop` |
| Icon | `~/.local/share/icons/hicolor/scalable/apps/dev.sr1k7nth.Stride.svg` |
| DMS plugin | `~/.config/dms/plugins/stride/` |

Then start it with:

```sh
stride
```

Make sure `~/.local/bin` is on your `PATH` (it is on Fedora Workstation by
default; otherwise add `export PATH="$HOME/.local/bin:$PATH"` to your shell rc).

The installer deliberately does **not** edit your compositor or shell config.
The two optional integration steps are below.

### Bar button (DMS)

The plugin ships in `integrations/StrideWidget.qml` and is copied by
`install.sh`. To put it in the bar:

1. Enable and load the plugin:

   ```sh
   dms ipc call plugins enable stride
   dms ipc call plugin-scan scan
   dms ipc call plugin-scan list     # should contain: stride  loaded  widget  Stride
   ```

2. Add the widget to the bar. Either use DMS Settings → **Bar** and add
   **Stride** to the right section, or edit
   `~/.config/dms/settings.json`:

   ```json
   "barConfigs": [
     {
       "rightWidgets": ["stride", "systemTray", "..."]
     }
   ]
   ```

   Then restart the shell:

   ```sh
   systemctl --user restart dms.service
   ```

The button uses the `checklist` icon and shows the number of tasks due today.
Clicking it (or right-clicking) runs `stride`; clicking again hides the window.
The count refreshes every minute via `stride --count` — a headless helper that
only reads the database.

### Floating window and keybind (niri)

Append the contents of [`integrations/niri.kdl`](integrations/niri.kdl) to
`~/.config/niri/config.kdl`, or copy this block:

```kdl
window-rule {
    match app-id=r#"^dev\.sr1k7nth\.Stride$"#
    open-floating true
    default-column-width { fixed 400; }
    default-window-height { fixed 660; }
    default-floating-position x=24 y=64 relative-to="top-right"
}

binds {
    Mod+Shift+S hotkey-overlay-title="Stride: tasks & heatmap" { spawn "stride"; }
}
```

Reload niri:

```sh
niri validate && niri msg action load-config-file
```

Now `Mod+Shift+S` shows or hides Stride in the top-right corner. `Esc` hides it
too, and the window is frameless with a draggable header.

### Other desktops

No config is required. Add Stride to your app launcher (it appears as
**Stride**), or bind `stride` to a shortcut:

- **GNOME:** Settings → Keyboard → Custom Shortcuts → `stride`
- **KDE Plasma:** System Settings → Shortcuts → Custom → `stride`
- **Hyprland:** `bind = SUPER, S, exec, stride`
- **Sway:** `bindsym $mod+Shift+s exec stride`
- **X11 WMs:** bind `stride` however your WM prefers.

To keep it floating, match the window class `dev.sr1k7nth.Stride` in your
compositor/WM rules.

## Usage

| Action | How |
| --- | --- |
| Show / hide | `stride`, the DMS bar button, or your keybind |
| Hide | <kbd>Esc</kbd>, the × button, or launch `stride` again while focused |
| Add a task | Type, then <kbd>Enter</kbd> |
| Change repeat rule | Click the repeat chip (`Once`) on the right of the input |
| Complete / undo | Click the circle |
| Rename a task | Click the pencil, edit, <kbd>Enter</kbd> saves, <kbd>Esc</kbd> cancels |
| Reorder tasks | Drag the handle on the left of a row and drop it on another row |
| Delete a task | Hover the row, click the × |
| Focus the input | <kbd>Ctrl</kbd>+<kbd>N</kbd> |
| Open the data folder | <kbd>Ctrl</kbd>+<kbd>D</kbd> or ⋮ → Open data folder |
| Quit completely | <kbd>Ctrl</kbd>+<kbd>Q</kbd> or ⋮ → Quit Stride |
| View a day | Click a heatmap cell; click again or <kbd>Esc</kbd> to clear |

Closing with × or <kbd>Esc</kbd> only hides the window — Stride stays running so
the bar count and single-instance toggle keep working.

## Repeat rules

| Rule | Behaviour |
| --- | --- |
| **Once** | Disappears from the list when completed (history is kept) |
| **Daily** | Due again the next day |
| **Weekdays** | Monday–Friday; Friday's task is next due Monday |
| **Weekly** | Every 7 days |
| **Every 2 days / Every 3 days** | Fixed interval in days |
| **Every 2 weeks** | Every 14 days |
| **Monthly** | Same day next month; month-end is clamped (Jan 31 → Feb 28/29) |
| **Custom** | Any interval from 2 to 30 days |

Recurring tasks accrue one row per completion in the `completions` table, so the
heatmap and streak survive forever. One-off tasks use `tasks.done_at` instead.

## Heatmap and streaks

- One cell per day, newest on the right, roughly six months visible.
- Shade is a five-step mix of the background and the Vague green (`#9ed474`);
  empty days use a faint line colour.
- Hover shows `Wed, Dec 2 · 3 done`; click filters the list to that day.
- Completing a task pulses today's cell.
- The header pill is the current streak (consecutive days with ≥ 1 completion);
  the caption under the heatmap shows your best streak and all-time total.

## Theming

The whole palette lives in two small files:

- [`stride/style.css`](stride/style.css) — GTK widget colours (`@define-color`
  block at the top).
- [`stride/heatmap.py`](stride/heatmap.py) — `BG`, `ACCENT`, `TEXT`, `DIM`,
  `FAINT`, plus the ramp.

Current [Vague](https://github.com/vague-theme/vague.nvim) mapping:

| Role | Vague token | Hex |
| --- | --- | --- |
| Window / card background | `bg` | `#141415` |
| Raised surfaces (input, tray, hover) | `inactiveBg` | `#1c1c24` |
| Borders and rules | `line` | `#252530` |
| Primary text | `fg` | `#cdcdcd` |
| Secondary text | `floatBorder` | `#878787` |
| Muted labels | `comment` | `#606079` |
| Accent (focus, streak dot, chips) | `builtin` | `#b4d4cf` |
| Heatmap green | — | `#9ed474` |
| Overdue / late | `error` | `#d8647e` |

To retheme, edit the hex values in both files and restart Stride. The desktop
icon (`integrations/dev.sr1k7nth.Stride.svg`) uses the same colours.

The window size and floating position are set by `default-column-width` /
`default-window-height` in the niri rule, and by `set_default_size(400, 660)` in
`stride/app.py`.

## Your data

```
~/.local/share/stride/stride.db
```

`XDG_DATA_HOME` is respected. The file is plain SQLite:

```sh
sqlite3 ~/.local/share/stride/stride.db
```

Schema (version 3):

- `tasks` — `id`, `title`, `created_at`, `deleted_at`, `done_at`, `recurrence`,
  `position` (manual order within the due/upcoming groups)
- `completions` — `id`, `task_id`, `completed_at` (one row per recurring completion)
- `meta` — schema version / bookkeeping

Back up by copying the file. Deleting a task hides it but keeps its completion
history, so your heatmap stays intact. Older v1 (`completed_at`) and v2
(no `position`) databases are migrated automatically on first launch; new
tasks are appended to the end of the list, and the existing order is kept on
upgrade.

Sync does not change that: the desktop database stays the local source of
truth. When the sync client lands (schema v4) it adds a task UUID, update
timestamps and reminder fields, and keys completions by calendar day — migrated
automatically after a backup. The server keeps its own merged copy; this file
is never replaced by it.

## Mobile and sync

Goal: your Stride tasks on your phone, as a home-screen widget that stays in
sync with the desktop, plus reminders on both sides. The server is built and
documented; the desktop sync client and the Android app are the next phases.

| Piece | State |
|---|---|
| Sync server (`server/`) — stdlib Python + SQLite, bearer token, full-state last-write-wins merge, reminder scheduler, ntfy/UnifiedPush publisher, `GET /healthz` | **Available now** |
| Container image `ghcr.io/sr1k7nth/stride-server` (amd64 + arm64), Compose file, deploy guide incl. hosting on a spare Android phone | **Available now** |
| Desktop: schema v4 (UUIDs, `updated_at`, tombstones, reminders), sync client + status, reminder bell/tray with notifications, `stride --background` autostart | Next phase |
| Android (Kotlin + Jetpack Glance): **Today widget** 4×3 (resizable 4×2–4×4) showing the streak and 3–4 todos with the rest scrollable, tap-to-complete, quick-add, task sheet, delete confirm; **Activity widget** 4×4 mini heatmap; Room cache, WorkManager sync every 15 min, local reminder alarms, settings screen | Next phase |
| ntfy push registration, reminder pushes, signed release APK | After that |

### Try the server

```sh
cd server
cp .env.example .env        # set STRIDE_TOKEN and STRIDE_TZ
docker compose up -d
curl http://127.0.0.1:8080/healthz     # {"status":"ok"}
```

Without Docker (VPS, Raspberry Pi, Termux on an Android phone):

```sh
cd server
STRIDE_TOKEN=dev-secret STRIDE_TZ=UTC ./run.sh
```

- [`docs/sync.md`](docs/sync.md) — the protocol: wire format, merge rules,
  reminder rules, push payloads, endpoint reference and client notes.
- [`docs/deploy.md`](docs/deploy.md) — configuration, Compose, HTTPS/Tailscale,
  systemd, Fly.io/Railway/Render, the spare-Android-phone runbook, push setup,
  backups and troubleshooting.

The server is one small Python process and a SQLite file, protected by a single
bearer token. Put HTTPS in front for public hosts (Caddy or Tailscale Serve), or
keep it on a tailnet/LAN. Reminders fire on the server for push delivery and
locally on each device, deduplicated by a `task_uuid:occurrence` notification
tag. There is no account system and no Postgres yet — SQLite needs a persistent
volume or disk.

## Command line

```sh
stride            # show the widget (or toggle it if already focused)
stride --count    # print the number of tasks due today, then exit
```

`--count` is headless and side-effect free — useful for status bars, scripts and
the DMS plugin.

## Development

```sh
git clone https://github.com/sr1k7nth/linux-todo.git
cd linux-todo

# Run from the source tree without installing
PYTHONPATH=. python3 -m stride

# Desktop tests (24: store, recurrence, streaks, migration, ordering)
PYTHONPATH=. python3 -m unittest discover -s tests -v

# Server tests (76: validation, merge, reminders, HTTP) — stdlib only
cd server && python3 -m unittest discover -s tests -t . -v
```

Layout:

```
stride/store.py       SQLite schema, recurrence math, day counts, streaks, migration, ordering
stride/heatmap.py     cairo heatmap widget (hover, click, pulse)
stride/app.py         GTK4 window, task lists, rename, drag-to-reorder, --count CLI
stride/style.css      Vague palette and widget styling
tests/                24 desktop unit tests (store, recurrence, streaks, migration, drop order)
server/               self-hostable sync server: stdlib Python + SQLite, Dockerfile, Compose
server/tests/         76 server unit tests (protocol, merge, reminders, HTTP)
docs/sync.md          sync protocol, merge rules, reminder rules, push, endpoints
docs/deploy.md        deployment guide (Compose, VPS, PaaS, spare phone, ntfy, backups)
.github/workflows/    CI: server tests, multi-arch image to GHCR
integrations/         niri snippet, DMS plugin, desktop entry, icon
install.sh            per-user installer
```

To use a throwaway database, point `XDG_DATA_HOME` somewhere else:

```sh
XDG_DATA_HOME=/tmp/stride-dev PYTHONPATH=. python3 -m stride
```

## Troubleshooting

**`GtkGizmo (slider) reported min width -2` on startup** — harmless GTK
warning from the spin button inside the repeat tray. It does not affect the UI.

**The bar button does not appear** — check that DMS loaded the plugin and that
the widget is in your bar config:

```sh
dms ipc call plugin-scan list          # expect: stride  loaded  widget  Stride
python3 -c "import json;d=json.load(open('$HOME/.config/dms/settings.json'));print(d['barConfigs'][0]['rightWidgets'])"
systemctl --user restart dms.service
```

**Clicking the button does nothing** — make sure `stride` is on `PATH`:
`command -v stride`. The plugin runs it without a shell.

**The window is not floating / not top-right** — the niri rule matches the app
ID exactly (`dev.sr1k7nth.Stride`). Run `niri validate` and
`niri msg action load-config-file`, then close and reopen Stride.

**GTK4 / PyGObject import errors** — install the distro packages from
[Requirements](#requirements). Inside a venv, recreate it with
`--system-site-packages`.

**A second launch starts nothing** — that is intended: Stride is single-instance
and the second launch toggles visibility. Use `Ctrl+Q` to quit fully.

## Uninstall

```sh
rm -rf ~/projects/stride
rm -f  ~/.local/bin/stride
rm -f  ~/.local/share/applications/dev.sr1k7nth.Stride.desktop
rm -f  ~/.local/share/icons/hicolor/scalable/apps/dev.sr1k7nth.Stride.svg
rm -rf ~/.config/dms/plugins/stride
```

Then remove `"stride"` from `barConfigs[0].rightWidgets` in
`~/.config/dms/settings.json` and the Stride `window-rule` / `binds` block from
`~/.config/niri/config.kdl`, and restart both:

```sh
systemctl --user restart dms.service
niri msg action load-config-file
```

Your history stays in `~/.local/share/stride/stride.db` until you delete it too.

## Credits and links

- **[Vague](https://github.com/vague-theme/vague.nvim)** — the colour scheme this
  app is themed with. Palette values come from
  [`lua/vague/config/internal.lua`](https://github.com/vague-theme/vague.nvim/blob/main/lua/vague/config/internal.lua).
- **[niri](https://github.com/YaLTeR/niri)** — scrollable-tiling Wayland
  compositor; window rule and keybind.
- **[Dux Modular Shell (DMS)](https://github.com/duxlabs-dev/dux-shell)** —
  formerly DankMaterialShell; bar plugin host.
- **[GTK 4](https://docs.gtk.org/gtk4/)** and
  **[PyGObject](https://pygobject.gnome.org/)** — UI toolkit and bindings.
- **[PyCairo](https://pycairo.readthedocs.io/)** — heatmap drawing.
- **[SQLite](https://sqlite.org/)** — storage.
- **[ntfy](https://ntfy.sh)** and
  **[UnifiedPush](https://unifiedpush.org)** — push delivery for the Android
  widget and its reminders.
- **[Tailscale](https://tailscale.com)** — optional private networking for the
  self-hosted server.
- **[Material Symbols](https://fonts.google.com/icons)** — the `checklist` icon
  in the bar.

Inspired by GitHub's contribution graph and habit trackers such as
[GitHub's own streak view](https://docs.github.com/en/account-and-profile).

## License

[MIT](LICENSE) © 2026 sr1k7nth
