#!/usr/bin/env bash
# Install Stride for the current user: launcher, desktop entry, icon, DMS bar plugin.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN="$HOME/.local/bin"
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor/scalable/apps"
PLUGIN="$HOME/.config/dms/plugins/stride"

mkdir -p "$BIN" "$APPS" "$ICONS" "$PLUGIN"

cat > "$BIN/stride" <<EOF
#!/usr/bin/env bash
# Launch the Stride todo widget.
export PYTHONPATH="$ROOT\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m stride "\$@"
EOF
chmod +x "$BIN/stride"

sed "s#@STRIDE@#$BIN/stride#" \
    "$ROOT/integrations/dev.sr1k7nth.Stride.desktop" > "$APPS/dev.sr1k7nth.Stride.desktop"
install -m 644 "$ROOT/integrations/dev.sr1k7nth.Stride.svg" "$ICONS/dev.sr1k7nth.Stride.svg"
install -m 644 "$ROOT/integrations/StrideWidget.qml" "$PLUGIN/StrideWidget.qml"
install -m 644 "$ROOT/integrations/plugin.json" "$PLUGIN/plugin.json"

command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" 2>/dev/null || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true

cat <<'TXT'

Installed Stride.

Two manual integration steps (deliberately not auto-edited):

1. niri — append the block from integrations/niri.kdl to ~/.config/niri/config.kdl
   (floating window rule + Mod+Shift+S), then:
       niri msg action load-config-file

2. DMS bar button — add "stride" to barConfigs[0].rightWidgets in
   ~/.config/dms/settings.json, then:
       systemctl --user restart dms

Run it any time with: stride
TXT
