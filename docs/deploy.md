# Deploying the Stride sync server

The server in [`server/`](../server) is a single stdlib-only Python process with
a SQLite file. It runs anywhere Python 3.9+ runs: a container, a VPS, a
Raspberry Pi, or a spare Android phone in Termux. It has no accounts and no
database server to babysit; you configure a secret token and a timezone and you
are done.

- Protocol reference: [`docs/sync.md`](sync.md)
- Image: `ghcr.io/sr1k7nth/stride-server:latest` (`linux/amd64` and `linux/arm64`)
- Health endpoint: `GET /healthz`

## Contents

- [Configuration](#configuration)
- [Docker Compose (recommended)](#docker-compose-recommended)
- [HTTPS and Tailscale Serve](#https-and-tailscale-serve)
- [Plain process (VPS, home server, systemd)](#plain-process-vps-home-server-systemd)
- [PaaS hosts: Fly.io, Railway, Render](#paas-hosts-flyio-railway-render)
- [Using a spare Android phone](#using-a-spare-android-phone)
- [Push notifications (ntfy)](#push-notifications-ntfy)
- [Backups and upgrades](#backups-and-upgrades)
- [Troubleshooting](#troubleshooting)

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `STRIDE_TOKEN` | **required** | Bearer secret every client sends. Generate: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `STRIDE_DB` | `$XDG_DATA_HOME/stride-server/stride.db` (usually `~/.local/share/stride-server/stride.db`); `/data/stride.db` in the image | SQLite file. Its parent directory is created on start. |
| `STRIDE_TZ` | host timezone (`UTC` in the image) | IANA zone used to interpret reminder times, e.g. `Asia/Kolkata`, `Europe/Berlin`. **Set this explicitly in containers.** |
| `STRIDE_HOST` | `0.0.0.0` | Bind address. |
| `STRIDE_PORT` | `8080` | Listen port. |
| `STRIDE_NTFY_TOKEN` | empty | Optional bearer token sent with pushes to a protected ntfy topic. |
| `STRIDE_REMINDER_INTERVAL` | `30` | Seconds between reminder scheduler ticks. |
| `STRIDE_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. |

The server refuses to start without `STRIDE_TOKEN` and exits with status 2.
There is no Postgres support yet; SQLite needs a persistent volume or disk.
Hosts without persistent disks are not supported for now.

## Docker Compose (recommended)

```sh
git clone https://github.com/sr1k7nth/linux-todo.git
cd linux-todo/server

cp .env.example .env
# edit .env: set STRIDE_TOKEN and STRIDE_TZ
docker compose up -d
docker compose ps                       # wait for "healthy"
curl http://127.0.0.1:8080/healthz      # {"status":"ok"}
```

What you get:

- Container `stride-server` from the published image (`build: .` is only used
  with `docker compose up --build`), restart `unless-stopped`, running as
  non-root uid 10001.
- A named volume `stride-data` mounted at `/data`; the database lives at
  `/data/stride.db`.
- Port published on `127.0.0.1:8080` by default. Set `STRIDE_BIND=0.0.0.0` in
  `.env` to expose it on the LAN or tailnet directly, and `STRIDE_HOST_PORT` to
  change the host port.
- A healthcheck hitting `/healthz` every 30 s.

Without Compose:

```sh
docker run -d --name stride-server --restart unless-stopped \
  -p 127.0.0.1:8080:8080 \
  -v stride-data:/data \
  -e STRIDE_TOKEN="<secret>" \
  -e STRIDE_TZ="Asia/Kolkata" \
  ghcr.io/sr1k7nth/stride-server:latest
```

If `docker pull` says the package is not found or denied, make the GHCR
package public once: GitHub → your profile → **Packages** →
`stride-server` → **Package settings** → **Change visibility** → Public.

## HTTPS and Tailscale Serve

Never expose a plain-HTTP port to the public internet: the bearer token would
travel in clear text. Pick one:

**Reverse proxy with automatic certificates** (public domain, Caddy on the
same host as the container):

```caddyfile
stride.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

**Tailscale Serve** (private to your tailnet, no ports opened, valid HTTPS
certificate on your `*.ts.net` name; needs the Tailscale CLI on a Linux host):

```sh
tailscale serve --bg http://127.0.0.1:8080
# → https://<machine>.<tailnet>.ts.net
```

Requires the HTTPS certificate feature enabled for the tailnet (MagicDNS +
HTTPS in the Tailscale admin console). Every client device just needs
Tailscale installed and connected to the same tailnet.

**Plain HTTP over the tailnet or LAN** is fine when WireGuard (Tailscale) or
your own network already encrypts it, for example a server on a phone
(see below) or a Raspberry Pi reachable only at `http://192.168.x.y:8080`.
The Android app allows cleartext HTTP for these private
addresses (`android:usesCleartextTraffic="true"` in its manifest).

## Plain process (VPS, home server, systemd)

Requirements: Python 3.9+ (3.12 recommended) and the `tzdata` package on the
system for `STRIDE_TZ`. No pip installs.

```sh
git clone https://github.com/sr1k7nth/linux-todo.git
cd linux-todo/server

sudo useradd --system --home /var/lib/stride-server --shell /usr/sbin/nologin stride
sudo install -d -o stride -g stride /var/lib/stride-server
sudo cp -r stride_server /opt/stride-server/

sudo tee /etc/stride-server.env >/dev/null <<'EOF'
STRIDE_TOKEN=<secret>
STRIDE_TZ=Asia/Kolkata
STRIDE_HOST=127.0.0.1
STRIDE_PORT=8080
STRIDE_DB=/var/lib/stride-server/stride.db
EOF
sudo chmod 600 /etc/stride-server.env
```

`/etc/systemd/system/stride-server.service`:

```ini
[Unit]
Description=Stride sync server
After=network-online.target
Wants=network-online.target

[Service]
User=stride
Group=stride
EnvironmentFile=/etc/stride-server.env
ExecStart=/usr/bin/python3 -m stride_server
WorkingDirectory=/opt/stride-server
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/stride-server
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now stride-server
systemctl status stride-server
curl http://127.0.0.1:8080/healthz
```

For a quick test from the checkout you can skip systemd:

```sh
STRIDE_TOKEN=dev-secret STRIDE_TZ=UTC ./run.sh
```

## PaaS hosts: Fly.io, Railway, Render

All three want the same three things: the image
`ghcr.io/sr1k7nth/stride-server:latest`, the secret `STRIDE_TOKEN` (plus
`STRIDE_TZ`), and **persistent storage mounted at `/data`**. If the host has no
persistent disk, the database is wiped on every deploy.

**Fly.io** — uses the prebuilt image, so no local Docker needed:

```sh
fly launch --image ghcr.io/sr1k7nth/stride-server:latest \
  --no-deploy --name stride-server --region <nearest>
fly volumes create stride_data --size 1 --region <nearest>
```

In `fly.toml`: keep `[env]` with `STRIDE_TZ = "Asia/Kolkata"`, add

```toml
[mounts]
  source = "stride_data"
  destination = "/data"

[http_service]
  internal_port = 8080
  force_https = true
```

```sh
fly secrets set STRIDE_TOKEN="<secret>"
fly deploy
curl https://stride-server.fly.dev/healthz
```

**Railway** — *New Project → Deploy from Docker image* with
`ghcr.io/sr1k7nth/stride-server:latest`, then add variables `STRIDE_TOKEN` and
`STRIDE_TZ`, attach a Volume mounted at `/data`, and generate a domain. Railway
enforces HTTPS on the generated domain.

**Render** — *New → Web Service → Deploy an existing image* with the same
image, add a **Disk** mounted at `/data` (1 GB is plenty), add the two
environment variables, and deploy. Render provides HTTPS. Set the health check
path to `/healthz`.

## Using a spare Android phone

This is a fun, genuinely working host **if the phone stays plugged in and on
Wi-Fi**. Android will fight you a little: Doze, the OOM killer and the phantom
process killer all want to stop long-running processes. The recipe below
covers the usual blockers, but treat a phone as a secondary option; a €4 VPS or
a Raspberry Pi is less work.

**Docker does not run on an unrooted phone.** Skip the container here: the
server is stdlib-only, so it runs as a plain Termux process.

1. **Install Termux and Termux:Boot from F-Droid** (the Play Store build is
   deprecated). Open Termux:Boot once after installing.
2. In Termux:
   ```sh
   pkg update && pkg upgrade
   pkg install python git tzdata
   git clone https://github.com/sr1k7nth/linux-todo.git ~/linux-todo
   ```
   Put your configuration in a file only you can read:
   ```sh
   cat > ~/.stride.env <<'EOF'
   export STRIDE_TOKEN="<secret>"
   export STRIDE_TZ="Asia/Kolkata"
   export STRIDE_PORT=8080
   export STRIDE_DB="$HOME/.local/share/stride-server/stride.db"
   EOF
   chmod 600 ~/.stride.env
   ```
   Try it once in the foreground:
   ```sh
   . ~/.stride.env
   ~/linux-todo/server/run.sh
   ```
   From another device on the same Wi-Fi: `curl http://<phone-lan-ip>:8080/healthz`.
3. **Keep it awake.** Run `termux-wake-lock` (or Termux notification → *Acquire
   wakelock*). In Android settings, set Termux battery usage to
   **Unrestricted** / disable battery optimization. On Xiaomi/Oppo/Vivo/
   Samsung also enable autostart / "no restrictions" for Termux in the OEM
   battery screen if there is one.
4. **Auto-start and auto-restart.** A Termux:Boot hook starts a tiny restart
   loop at boot: if the server crashes or is killed, it comes back two seconds
   later, and the log is appended to `~/stride-server.log`:
   ```sh
   mkdir -p ~/.termux/boot
   cat > ~/.termux/boot/stride.sh <<'EOF'
   #!/data/data/com.termux/files/usr/bin/sh
   termux-wake-lock
   . "$HOME/.stride.env"
   cd "$HOME/linux-todo/server"
   (
     while true; do
       python3 -m stride_server >> "$HOME/stride-server.log" 2>&1
       sleep 2
     done
   ) &
   EOF
   chmod +x ~/.termux/boot/stride.sh
   ```
   To test the hook without rebooting, run `~/.termux/boot/stride.sh` (after
   making sure no copy of the server is already running). To stop it, kill the
   Python process (`pkill -f stride_server` in Termux — do not run that from a
   Linux desktop, where it could match other things) and the script's loop, or
   reboot.
5. **Android 12+ phantom-process killer.** It may kill background processes
   that look like stray native daemons. With USB debugging enabled, run once
   from a computer:
   ```sh
   adb shell settings put global settings_enable_monitor_phantom_procs false
   ```
   If the settings app or a reboot reverts it, repeat the command.
6. **Reach it from anywhere with Tailscale.** Install the Tailscale Android app
   on the spare phone, sign in, and enable **Always-on VPN** for it. Every
   device on your tailnet can then reach the server at
   `http://<phone-name>.<your-tailnet>.ts.net:8080` (MagicDNS) or
   `http://100.x.y.z:8080` — encrypted by WireGuard, no ports opened, works on
   mobile data and Wi-Fi alike. Install Tailscale on the desktop and on the
   phone that runs the widget too.
7. **In the Android app:** Settings → server URL
   `http://<phone-name>.<tailnet>.ts.net:8080`, paste the token, *Test
   connection*, *Sync now*. Plain `http://` is expected here; the tailnet
   encrypts the link.

Notes and limitations for the phone host:

- The Tailscale Android app does not expose the `tailscale serve` CLI, so with
  the app alone you get `http://` on the tailnet, not `https://`. If you need
  a real certificate, run `tailscale` inside Termux instead (TUN-less, userspace
  networking), or put Cloudflare Tunnel (`cloudflared`) in Termux in front of
  `127.0.0.1:8080`. For private tailnet traffic the plain-HTTP-over-WireGuard
  mode is fine.
- No Play Services dependency, no root, no wake issues beyond Doze.
- Updating: `cd ~/linux-todo && git pull`, then restart the process (it comes
  straight back if the boot loop is running). The database is untouched.
- If the phone reboots and does not come back on its own, open Termux once;
  Termux:Boot is unreliable on some OEM ROMs.
- The same recipe works on a Raspberry Pi or any always-on Linux box with
  Python 3.9+.

## Push notifications (ntfy)

Push is what lets the main phone sync immediately after the desktop changes
something, and gives the server a second way to deliver reminders. It uses
[ntfy](https://ntfy.sh) as the UnifiedPush distributor, which means the phone
needs the **ntfy app** installed (from F-Droid, Play Store, or a self-hosted
APK) and selected as the UnifiedPush distributor. Without it, the app falls
back to 15-minute polling and local alarms, which is still fully functional.

- The Android app asks the ntfy distributor for its endpoint (a topic URL such
  as `https://ntfy.sh/up1234abcd`) and registers it with
  `POST /api/v1/push/register`. No server-side topic setup is required.
- To use your **own ntfy server** instead, point the ntfy app at it; the
  endpoint your app registers is whatever that server hands out. If the topic
  needs authentication, set `STRIDE_NTFY_TOKEN` on the Stride server to the
  bearer token (ntfy access token) it should send when posting.
- Public ntfy.sh topics are guessable by default; the UnifiedPush endpoint is
  random and unguessable, and the payloads contain only a task title and date.
  Self-host ntfy if you want the topic and metadata on infrastructure you
  control.
- Test a push manually to confirm a topic works:
  ```sh
  curl -d '{"type":"sync"}' -H 'Content-Type: application/json' https://ntfy.sh/<topic>
  ```
- The server never logs full endpoint URLs (only the last four characters).

## Backups and upgrades

The database is one SQLite file at `STRIDE_DB` (`/data/stride.db` in Docker).
Everything that matters is in it; there is nothing else to back up (push
endpoints and reminder markers included).

- **Consistent copy while running** (Python's backup API, no extra packages):
  ```sh
  python3 -c "import sqlite3,sys; s=sqlite3.connect('/data/stride.db'); d=sqlite3.connect('/path/to/backup.db'); s.backup(d); d.close(); s.close()"
  ```
  Inside Compose, prefix with `docker compose exec stride-server`.
- **Simplest:** `docker compose stop stride-server`, copy the volume (or
  `docker cp stride-server:/data/stride.db ./stride-backup.db`), start again.
- **JSON snapshot:** `curl -H "Authorization: Bearer $STRIDE_TOKEN" https://<host>/api/v1/export > stride-export.json`
  (contains tasks, completions and device ids, never push endpoints).
- Restore by putting the `.db` file in place while the server is stopped;
  restart afterwards.

Updating: `docker compose pull && docker compose up -d` for the image,
`git pull` and a process restart (`sudo systemctl restart stride-server`, or
kill the Python process under Termux) for a plain checkout. The schema is created automatically on first start and is
versioned in `meta`; keep a backup before major upgrades. Client and server
are versioned independently; the API prefix is `/api/v1` (see
[`docs/sync.md`](sync.md#versioning)).

## Troubleshooting

- **`STRIDE_TOKEN must be set`** — copy `.env.example` to `.env` and fill in
  `STRIDE_TOKEN` (Compose reads it from `.env`), or export it before `run.sh`.
- **Everything returns `401`** — the `Authorization: Bearer <token>` header is
  missing or does not match `STRIDE_TOKEN` exactly (watch for trailing
  whitespace when pasting). `/healthz` is the only unauthenticated route.
- **`400` with an `error` message** — the request failed validation; the
  message names the field, e.g. `task 8a1c…: title must be a non-empty string`
  or `completion references unknown task …`. The whole request is rejected
  without applying anything.
- **Reminders fire at the wrong hour** — `STRIDE_TZ` is wrong or unset
  (containers default to UTC). Reminder times are wall-clock times in that
  zone. Restart the server after changing it. A reminder whose time passed
  before the server started still fires within its catch-up window (until the
  end of the local day for recurring tasks, 24 h for one-off tasks).
- **No push arrives** — confirm the phone has the ntfy app installed and set
  as UnifiedPush distributor, that the app registered its endpoint (register
  again from the app), and check server logs for `push to … failed`. Battery
  optimization for ntfy and for the widget app must also be off to receive
  pushes promptly.
- **Data disappears after redeploy** — no volume/disk mounted at `/data` (or
  `STRIDE_DB` not pointing at persistent storage). Check `docker compose ps`
  and the volume mount.
- **`413 request body too large`** — a client sent over 4 MiB in one sync.
  Normal personal data is orders of magnitude smaller; check for a runaway
  client generating records.
- **Phone host stops responding after a while** — battery optimization or the
  phantom-process killer stopped Termux; see steps 3 and 5 above.
- **Healthcheck fails after changing the port** — inside Docker the server
  must stay on 8080 (`STRIDE_PORT` is pinned by Compose); change the *host*
  port with `STRIDE_HOST_PORT` instead.
