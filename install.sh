#!/usr/bin/env bash
# install.sh — local installer for Dave BG Info
# Copies the baker, wrapper, example config, and XDG autostart entry.
# Does not require root. Bake-and-exit; no daemon or timer is installed.
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: ./install.sh [--dry-run] [--help]

Install Dave BG Info for the current user:

  ~/.local/share/dave-bg-info/     script, example config, and (if missing) hosts.json
  ~/.local/bin/dave-bg-info        CLI wrapper (bake / apply / dry-run)
  ~/.config/dave-bg-info/hosts.json
      copied from hosts.example.json only if not already present
  ~/.config/autostart/dave-bg-info.desktop
      login-only refresh (then exit)

Options:
  --dry-run   Print the actions that would be taken, then exit
  -h, --help  Show this help

After install, edit ~/.config/dave-bg-info/hosts.json to assign colors and
roles, then run:  dave-bg-info --apply
Add ~/.local/bin to your PATH if the command is not found.
EOF
}

DRY_RUN=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    -h|--help) usage; exit 0 ;;
    *)
      echo "install.sh: unknown option: $arg" >&2
      usage >&2
      exit 2
      ;;
  esac
done

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SHARE="${XDG_DATA_HOME:-$HOME/.local/share}/dave-bg-info"
BIN_DIR="${XDG_BIN_HOME:-$HOME/.local/bin}"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/dave-bg-info"
AUTOSTART_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"

SRC_SCRIPT="$ROOT/scripts/dave-bg-info.py"
SRC_EXAMPLE="$ROOT/hosts.example.json"
SRC_DESKTOP="$ROOT/linux/autostart/dave-bg-info.desktop"

if [[ ! -f "$SRC_SCRIPT" ]]; then
  echo "install.sh: cannot find $SRC_SCRIPT" >&2
  exit 1
fi
if [[ ! -f "$SRC_EXAMPLE" ]]; then
  echo "install.sh: cannot find $SRC_EXAMPLE" >&2
  exit 1
fi

run() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf 'DRY-RUN:'
    printf ' %q' "$@"
    printf '\n'
  else
    "$@"
  fi
}

say() { printf '%s\n' "$*"; }

say "Dave BG Info installer"
say "  source:  $ROOT"
say "  share:   $SHARE"
say "  bin:     $BIN_DIR/dave-bg-info"
say "  config:  $CONFIG_DIR/hosts.json"
say "  autostart: $AUTOSTART_DIR/dave-bg-info.desktop"
if [[ "$DRY_RUN" -eq 1 ]]; then
  say "  mode:    dry-run (no files will be written)"
fi

run mkdir -p "$SHARE/scripts" "$BIN_DIR" "$CONFIG_DIR" "$AUTOSTART_DIR"

run cp -f "$SRC_SCRIPT" "$SHARE/scripts/dave-bg-info.py"
run chmod 0755 "$SHARE/scripts/dave-bg-info.py"
run cp -f "$SRC_EXAMPLE" "$SHARE/hosts.example.json"

# Seed hosts.json in the share dir and in XDG config, but never overwrite.
if [[ -f "$SHARE/hosts.json" ]]; then
  say "  keep:    $SHARE/hosts.json (already present)"
else
  run cp -f "$SRC_EXAMPLE" "$SHARE/hosts.json"
  say "  seed:    $SHARE/hosts.json (from hosts.example.json)"
fi
if [[ -f "$CONFIG_DIR/hosts.json" ]]; then
  say "  keep:    $CONFIG_DIR/hosts.json (already present)"
else
  run cp -f "$SRC_EXAMPLE" "$CONFIG_DIR/hosts.json"
  say "  seed:    $CONFIG_DIR/hosts.json (from hosts.example.json)"
fi

# Wrapper in ~/.local/bin always points at the installed script.
WRAPPER="$BIN_DIR/dave-bg-info"
if [[ "$DRY_RUN" -eq 1 ]]; then
  say "DRY-RUN: write $WRAPPER"
else
  cat > "$WRAPPER" <<EOF
#!/bin/sh
# Dave BG Info — bake-and-exit wrapper installed by install.sh
exec python3 "$SHARE/scripts/dave-bg-info.py" "\$@"
EOF
  chmod 0755 "$WRAPPER"
fi

# Autostart: use the absolute wrapper path so a graphical session does
# not need ~/.local/bin on PATH. desktop-file-validate must pass.
DESKTOP_DEST="$AUTOSTART_DIR/dave-bg-info.desktop"
if [[ "$DRY_RUN" -eq 1 ]]; then
  say "DRY-RUN: write $DESKTOP_DEST (Exec=$WRAPPER --apply)"
else
  cat > "$DESKTOP_DEST" <<EOF
[Desktop Entry]
Type=Application
Name=Dave BG Info
Comment=Bake and apply a color-coded host identity wallpaper at login (then exit)
Exec=$WRAPPER --apply
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Phase=Application
OnlyShowIn=XFCE;GNOME;KDE;X-Cinnamon;MATE;LXQt;
StartupNotify=false
Terminal=false
Categories=Utility;
EOF
  chmod 0644 "$DESKTOP_DEST"
  if command -v desktop-file-validate >/dev/null 2>&1; then
    desktop-file-validate "$DESKTOP_DEST"
  fi
fi

if ! python3 -c "import PIL" >/dev/null 2>&1; then
  say "warning: Python Pillow is not installed. The baker needs it:"
  say "  sudo apt-get install -y python3-pil"
fi

say
if [[ "$DRY_RUN" -eq 1 ]]; then
  say "Dry-run complete. Re-run without --dry-run to install."
else
  say "Installed. Next steps:"
  say "  1. Edit $CONFIG_DIR/hosts.json  (host names, roles, colors)"
  say "  2. Preview:  dave-bg-info --render-only -o /tmp/dave-bg-info.png"
  say "  3. Apply:    dave-bg-info --apply"
  say "Login autostart is enabled; there is no background process or timer."
fi
