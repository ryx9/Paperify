#!/usr/bin/env sh
set -eu

SYSTEM_INSTALL=0
for arg in "$@"; do
    case "$arg" in
        --system) SYSTEM_INSTALL=1 ;;
        -h|--help)
            echo "Usage: ./uninstall.sh [--system]"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg" >&2
            exit 1
            ;;
    esac
done

if [ "$SYSTEM_INSTALL" -eq 1 ] || [ "$(id -u)" -eq 0 ]; then
    APP_DIR="/opt/paperify"
    BIN_DIR="/usr/local/bin"
    SHARE_DIR="/usr/local/share"
else
    XDG_DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
    APP_DIR="$XDG_DATA_HOME/paperify-app"
    BIN_DIR="$HOME/.local/bin"
    SHARE_DIR="$XDG_DATA_HOME"
fi

rm -rf "$APP_DIR"
rm -f "$BIN_DIR/paperify"
rm -f "$SHARE_DIR/applications/paperify.desktop"
rm -f "$SHARE_DIR/icons/hicolor/scalable/apps/paperify.svg"
rm -f "$SHARE_DIR/icons/hicolor/256x256/apps/paperify.png"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$SHARE_DIR/applications" >/dev/null 2>&1 || true
fi

echo "Paperify has been uninstalled."
echo "Your saved papers database (~/.local/share/Paperify/paperify.sqlite3) was preserved."
