# Stride

**A tiny Linux todo widget with a GitHub-style completion heatmap.**

Stride is a frameless GTK4 app for your desktop: add tasks, tick them off, watch
your last six months fill up, and let recurring tasks come back when they are
next due. Everything is stored locally in SQLite — no account, no cloud. An
optional self-hostable sync server ([`server/`](server)) and an Android app
with home-screen widgets ([`android/`](android)) keep your tasks, completions
and reminders in step across devices; see [Mobile and sync](#mobile-and-sync).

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
- **Reminders** — click the bell on a task to set an inline reminder. Recurring
  tasks ring at that time on every due day; one-off tasks ring once on the
  chosen date. Notifications use the system notification daemon and also fire
  when the window is hidden in `--background` mode.
- **Optional sync** — connect the self-hosted server from the inline sync tray
  (URL, bearer token, interval, Test connection, Sync now). The header pill
  shows `synced HH:MM`, `syncing…`, `sync offline` or `Sync settings…`. Edits
  sync a moment later, on start and on a timer; see
  [Mobile and sync](#mobile-and-sync).
- **Android app & widgets** — the Kotlin + Jetpack Glance app in
  [`android/`](android) has a resizable Today widget and a 4×4 12-week heatmap
  widget, the same tasks and completions, local reminder alarms, 15-minute
  background sync and UnifiedPush/ntfy support.
- **Local-first storage** — one SQLite file, plain Unix timestamps, easy to back
  up or inspect. Works offline; sync is optional and self-hosted.
- **Vague theme** — colours taken from [vague.nvim](https://github.com/vague-theme/vague.nvim);
  no gradients, no noise. The Android app and widgets use the same palette.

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

Building the optional Android app needs JDK 17 and Android SDK platform 35
(with build-tools 35); see [Android app](#android-app).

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
| Set / clear a reminder | Click the bell on a row; enter a time (and date for a one-off), then Set or Remove |
| Sync now / Sync settings | Header sync pill, or ⋮ → Sync now / Sync settings… |
| Focus the input | <kbd>Ctrl</kbd>+<kbd>N</kbd> |
| Open the data folder | <kbd>Ctrl</kbd>+<kbd>D</kbd> or ⋮ → Open data folder |
| Quit completely | <kbd>Ctrl</kbd>+<kbd>Q</kbd> or ⋮ → Quit Stride |
| View a day | Click a heatmap cell; click again or <kbd>Esc</kbd> to clear |

Closing with × or <kbd>Esc</kbd> only hides the window — Stride stays running so
the bar count and single-instance toggle keep working.

### Reminders (desktop)

Click the bell button on any row. An inline editor opens under the row (no
popover): enter a 24-hour `HH:MM` time; one-off tasks also need a `YYYY-MM-DD`
date. `Set` saves, `Remove` clears, `Cancel` or <kbd>Esc</kbd> closes. A task
with a reminder shows a filled accent bell and the time at the end of its hint.

- **Recurring tasks** ring at the chosen time on every due day until completed
  for that day.
- **One-off tasks** ring once at the chosen date and time; if the machine was
  asleep, the reminder catches up for 24 hours.
- A task created after the scheduled moment never fires for that occurrence.
- The local scheduler ticks every 15 seconds, on startup and after each sync.
  Sent reminders are recorded in `reminder_log` so each occurrence is shown at
  most once (even if a push also arrives with the same tag).
- Notifications use `Gio.Notification` via GTK; clicking one calls `app.show`
  and presents the window. The notification id is
  `stride:<task_uuid>:<occurrence>` (with `:` replaced by `-` in the GNotification
  id, where required by the spec).

### Sync (desktop)

Open **Sync settings…** from the header pill or the ⋮ menu. The inline tray has:

| Field | Notes |
| --- | --- |
| Server URL | Base URL such as `https://stride.example.org` or `http://100.x.y.z:8080`; a trailing `/api/v1` is stripped |
| Bearer token | `STRIDE_TOKEN` configured on the server |
| Interval | Seconds, 15–3600 (default 60) |
| Test connection | Calls `GET /api/v1/ping` and reports the server version |
| Save / Forget | Saves config or clears URL, token and interval |

The header pill shows sync state: `syncing…`, `synced HH:MM`, `sync offline`
(with the error in the tray), or `Sync settings…` when not configured. Stride
syncs on startup, 1.2 seconds after a local edit, on the interval, and from
**Sync now**. Network calls run on a worker thread; the database is only
touched on the main loop. Last-write-wins merges by `(updated_at, device_id)`
with tombstones, and the server's merged snapshot is authoritative. The sync
protocol and reminder rules are documented in [`docs/sync.md`](docs/sync.md).

### Run in the background / autostart

```sh
stride --background
```

Starts Stride hidden: the window is created but not shown, while the sync
timer, debounced sync after edits, reminder scheduler and notification actions
keep running. Launching `stride` again (or clicking a reminder notification)
shows the window. A simple XDG autostart entry:

```ini
# ~/.config/autostart/stride.desktop
[Desktop Entry]
Type=Application
Name=Stride
Exec=env PYTHONPATH=/path/to/stride python3 -m stride --background
Icon=dev.sr1k7nth.Stride
Terminal=false
X-GNOME-Autostart-enabled=true
```

Or with systemd user services:

```ini
# ~/.config/systemd/user/stride.service
[Unit]
Description=Stride todo widget

[Service]
Type=simple
Environment=PYTHONPATH=/path/to/stride
ExecStart=/usr/bin/python3 -m stride --background
Restart=on-failure
WantedBy=default.target
```

Then `systemctl --user enable --now stride.service`. Use `XDG_DATA_HOME` in the
environment if you run Stride against a non-default data directory.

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

To retheme, edit the hex values in both desktop files and restart Stride. The
desktop icon (`integrations/dev.sr1k7nth.Stride.svg`) uses the same colours.
The Android app mirrors the palette in
[`ui/StrideTheme.kt`](android/app/src/main/java/dev/sr1k7nth/stride/ui/StrideTheme.kt),
the Glance widget colours in
[`widget/TodayWidget.kt`](android/app/src/main/java/dev/sr1k7nth/stride/widget/TodayWidget.kt),
and the launcher/notification resources in `android/app/src/main/res/values/`.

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

Schema (version 4):

- `tasks` — `id`, `uuid`, `title`, `created_at`, `updated_at`, `deleted_at`,
  `done_at`, `recurrence`, `position` (manual order), `reminder_time`
  (`HH:MM` or null), `reminder_date` (`YYYY-MM-DD`, one-off tasks only)
- `completions` — `id`, `task_id`, `day` (`YYYY-MM-DD` local date),
  `completed_at`, `updated_at`, `deleted_at`; unique per `(task_id, day)`.
  Un-ticking a day keeps a tombstone so it propagates through sync.
- `reminder_log` — `task_uuid`, `occurrence`, `fired_at`; local dedupe for
  reminder notifications, never synced
- `meta` — schema version, `device_id`, sync config (`sync_url`, `sync_token`,
  `sync_interval`, `sync_enabled`) and status (`last_sync_ms`, `last_sync_error`)

Back up by copying the file. Deleting a task writes a tombstone; completion
history stays so the heatmap stays intact. Older v1 (`completed_at`), v2
(no `position`) and v3 databases are migrated automatically on first launch;
the v3→v4 migration first writes a backup next to the database
(`stride.db.bak-pre-v4-<timestamp>`), assigns UUIDs and update timestamps, adds
reminder fields, and deduplicates completions that fall on the same local day.
New tasks are appended to the end of the list, and the existing order is kept
on upgrade.

Sync does not replace that: the desktop database remains the local source of
truth and works offline. The sync client exports the whole state, sends it to
the server, and applies the returned merged snapshot, keeping any local edit
made while the request was in flight. The server keeps its own merged copy;
the local SQLite file is never replaced wholesale.

## Mobile and sync

Your Stride tasks, completions and reminders on your phone as home-screen
widgets, kept in sync with the desktop through a self-hosted server.

| Piece | State |
|---|---|
| Sync server (`server/`) — stdlib Python + SQLite, bearer token, full-state last-write-wins merge, reminder scheduler, ntfy/UnifiedPush publisher, `GET /healthz` | **Available** — 76 tests |
| Container image `ghcr.io/sr1k7nth/stride-server` (amd64 + arm64), Compose file, deploy guide incl. hosting on a spare Android phone | **Available** |
| Desktop — schema v4 (UUIDs, `updated_at`, tombstones, reminders), inline sync tray + status pill, sync client, reminder bells/editor + local notifications, `stride --background` autostart | **Available** — 53 tests |
| Android app (`android/`, Kotlin + Jetpack Glance + Compose Material 3) — **Today widget** 4×3 default, resizable 4×2–4×4, fixed header/footer, scrollable task list, tap-to-complete, quick-add, task sheet, delete; **Heatmap widget** 4×4 last 12 weeks; task sheet with repeat/reminder, streak/heatmap UI, settings screen, SQLite cache, WorkManager sync, local `AlarmManager` reminders, UnifiedPush/ntfy support | **Available** — debug and release APKs build, 11 unit tests pass; see [Android app](#android-app) |
| Signed release APK | Built in CI when Android signing secrets are configured; debug APK is always produced |

### Android app

The app lives in [`android/`](android) with package id `dev.sr1k7nth.stride`.

**Build locally** (JDK 17 and Android SDK platform 35 / build-tools 35):

```sh
cd android
./gradlew testDebugUnitTest assembleDebug
# APK: app/build/outputs/apk/debug/app-debug.apk
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

The Gradle wrapper downloads Gradle 8.11.1 and dependencies on first use.
GitHub Actions also builds and tests every change under `android/`
([`.github/workflows/android.yml`](.github/workflows/android.yml)) and uploads
`stride-debug.apk` as the `stride-android-apk` artifact. To also produce a
signed release APK there, add repository secrets
`ANDROID_KEYSTORE_BASE64` (base64 of a JKS keystore),
`ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS` and `ANDROID_KEY_PASSWORD`;
the workflow then uploads `stride-release.apk` alongside the debug APK. Without
those secrets, local `assembleRelease` still works and produces
`app-release-unsigned.apk` for manual signing.

**Widgets**

- **Stride Today** (default 4×3, resizable 4×2–4×4): fixed header with the date
  and current streak, a scrollable list of due/overdue and upcoming tasks
  (3–4 rows visible at the default size, more when enlarged), and a fixed
  footer with counts, `+ Add` and `Open`. The circle completes a task for
  today; tapping the title opens the app's task sheet for editing; `×` deletes
  the task (a sync tombstone).
- **Stride Heatmap** (4×4): the last twelve weeks of completions, Monday-first,
  with a five-step green ramp, total completed, current streak and best streak.
  Tapping a cell opens the app.

Add either widget from the Android home-screen widget picker. Both refresh
after edits, syncs, reminders and day rollover (the worker and alarm ticks
re-run them).

**In the app**

- Quick-add field and **+** button. The task sheet edits title, repeat preset
  (Once, Daily, Weekdays, Weekly, Every 2 weeks, Monthly), reminder on/off,
  time `HH:MM`, date `YYYY-MM-DD` for one-offs, and deletes with confirmation.
- Lists split into `TO DO`, `DONE TODAY` and `UPCOMING`, with a streak card and
  a 12-week heatmap. Checkboxes complete/un-complete; `×` deletes.
- **Settings**: server URL, bearer token, sync interval (15/30/60 minutes),
  Test connection, Save, Forget, Sync now, push status/controls, and links to
  allow notifications or exact alarms if Android has blocked them.
- **Sync**: WorkManager periodic work every 15–60 minutes (`NetworkType.CONNECTED`),
  debounced one-shot work after every local edit, a one-shot on push receipt,
  and one on Save. Reminder pushes call sync too, as documented in
  [`docs/sync.md`](docs/sync.md). The local cache mirrors the sync wire schema
  in SQLite and merges the server snapshot per record.
- **Reminders**: `AlarmManager` (`setExactAndAllowWhileIdle` when permitted,
  otherwise `setAndAllowWhileIdle`) schedules the next due trigger from the
  same rules as desktop/server. `ReminderReceiver` shows notifications with tag
  `stride:<task_uuid>:<occurrence>` and logs them in `reminder_log`; boot,
  app update, time/timezone changes and exact-alarm permission changes re-arm
  the alarm. One-off reminders catch up for 24 hours; recurring reminders ring
  on each due day until completed.
- **Push**: install the [ntfy](https://ntfy.sh) Android app (or another
  UnifiedPush distributor), open Settings → **Enable push** and pick the
  distributor if prompted. UnifiedPush delivers an endpoint; the app registers
  it with `POST /api/v1/push/register` using the saved server URL/token. Push
  is optional: everything works with polling and local alarms. If no
  distributor is installed the status stays on "Waiting for a distributor…".

Android 13+ asks for notification permission on first launch; if denied,
Settings → **Open notification settings** takes you to the system toggle.
On Android 12+ exact alarms are a special access; Settings offers **Allow exact
alarms** when it is off. The manifest allows cleartext HTTP so a LAN or
Tailscale `http://` server works; put HTTPS in front for public hosts.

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
stride              # show the widget (or toggle it if already focused)
stride --background # start hidden; sync, timers and reminders keep running
stride --count      # print the number of tasks due today, then exit
```

`--count` is headless and side-effect free — useful for status bars, scripts and
the DMS plugin. `--background` is intended for autostart entries; a second
`stride` launch or a reminder notification presents the window.

## Development

```sh
git clone https://github.com/sr1k7nth/linux-todo.git
cd linux-todo

# Run from the source tree without installing
PYTHONPATH=. python3 -m stride

# Desktop tests (53: store/migration, recurrence, streaks, ordering,
# reminders, sync + real-server end-to-end)
PYTHONPATH=. python3 -m unittest discover -s tests -v

# Server tests (76: validation, merge, reminders, HTTP) — stdlib only
cd server && python3 -m unittest discover -s tests -t . -v

# Android unit tests + debug APK (needs JDK 17 + Android SDK 35)
cd ../android && ./gradlew testDebugUnitTest assembleDebug
```

Layout:

```
stride/store.py       SQLite schema v4, snapshot export/apply, reminder log, migrations
stride/reminders.py   local reminder rules and scheduler (GNotification in app.py)
stride/sync.py        sync config, HTTP client (worker thread) and sync-once merge
stride/heatmap.py     cairo heatmap widget (hover, click, pulse)
stride/app.py         GTK4 window, task lists, reminders, sync tray/status, --background, --count
stride/style.css      Vague palette and widget styling
tests/                53 desktop unit tests (store, recurrence, streaks, migration, order, reminders, sync)
server/               self-hostable sync server: stdlib Python + SQLite, Dockerfile, Compose
server/tests/         76 server unit tests (protocol, merge, reminders, HTTP)
android/              Kotlin + Jetpack Glance app, two widgets, Gradle wrapper, 11 unit tests
docs/sync.md          sync protocol, merge rules, reminder rules, push, endpoints
docs/deploy.md        deployment guide (Compose, VPS, PaaS, spare phone, ntfy, backups)
.github/workflows/    CI: server tests + multi-arch image to GHCR, Android tests + APK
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
and the second launch toggles visibility. Use `Ctrl+Q` to quit fully. If it was
started with `--background`, the second launch shows the hidden window.

**Sync pill shows `sync offline`** — open the sync tray (click the pill) and
check the error under the fields. Run **Test connection**; it calls
`GET /api/v1/ping`. Common causes: missing scheme in the URL, wrong bearer
token (`401`), server not listening on that interface/firewall, or a
self-signed HTTPS certificate. A trailing `/api/v1` in the URL is accepted.
`syncing…` can stay for a few seconds while the worker finishes a request on a
slow link; after success it becomes `synced HH:MM`.

**No reminder notifications** — Stride sends reminders through the desktop
notification daemon (`Gio.Notification`). Check that notifications are not in
"Do not disturb" mode and that a notification daemon is running. The task must
be open (not completed/deleted); recurring reminders ring on each due day until
completed, and a one-off reminder needs a date. A reminder set for a time
already past today does not fire retroactively if the task was created after
that moment; a one-off past reminder catches up for 24 hours. If the clock or
timezone changes, the next 15-second tick reschedules.

**Reminder appears twice / old reminders repeat** — normally the
`reminder_log` table prevents repeats. If you copied a database from an old
Stride version, the bounded catch-up windows still apply; removing a stuck row
from `reminder_log` (or un-ticking/re-ticking the task) resets that occurrence.

**Android: no reminder notification** — allow notifications (Settings → Open
notification settings), allow exact alarms for precise timing, and exempt
Stride (and ntfy) from battery optimization. Recurring tasks must be due; a
one-off needs a date. Open the app once after boot or timezone changes so
`BootReceiver` can re-arm the alarm.

**Android: push says "Waiting for a distributor…"** — install the ntfy app (or
another UnifiedPush distributor), make sure it is selected as the UnifiedPush
distributor, tap **Enable push** again in Stride, then **Refresh** in Settings.
Check that URL/token are saved first: the endpoint is registered with
`POST /api/v1/push/register` using those credentials. Without push, sync still
runs every 15 minutes and local alarms still show reminders.

**Android build fails** — use JDK 17, install Android SDK platform 35 and
build-tools 35, and run from `android/` with `./gradlew`. The first build
downloads Gradle and dependencies.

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
The Android app is uninstalled like any other app (`adb uninstall
dev.sr1k7nth.stride` or from Android settings); remove widgets first if the
launcher asks.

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
