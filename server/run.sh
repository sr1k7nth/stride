#!/bin/sh
# Run stride-server without a container: Termux, a VPS, a Raspberry Pi, a dev box.
#
# Required:  STRIDE_TOKEN=<secret>
# Optional:  STRIDE_TZ, STRIDE_DB, STRIDE_HOST, STRIDE_PORT, STRIDE_NTFY_TOKEN
# See .env.example and docs/deploy.md.
set -eu
cd "$(dirname "$0")"
exec python3 -m stride_server
