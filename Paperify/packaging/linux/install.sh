#!/usr/bin/env sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
SYSTEM_INSTALL=0

for arg in "$@"; do
    case "$arg" in
        --system)
            SYSTEM_INSTALL=1
            ;;
        -h|--help)
            cat <<'EOF'
Usage: ./install.sh [--system]

Installs Paperify, the `paperify` command, and desktop application menu entry.
By default installs for the current user under ~/.local (no sudo required).
Pass --system (with sudo/root) to install system-wide under /opt/paperify.
EOF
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

APPS_DIR="$SHARE_DIR/applications"
ICON_SVG_DIR="$SHARE_DIR/icons/hicolor/scalable/apps"
ICON_PNG_DIR="$SHARE_DIR/icons/hicolor/256x256/apps"

if [ ! -d "$SCRIPT_DIR/Paperify" ] || [ ! -f "$SCRIPT_DIR/Paperify/Paperify" ]; then
    echo "Error: Could not find Paperify bundle in $SCRIPT_DIR/Paperify" >&2
    exit 1
fi

echo "Installing Paperify to $APP_DIR..."
mkdir -p "$APP_DIR" "$BIN_DIR" "$APPS_DIR" "$ICON_SVG_DIR" "$ICON_PNG_DIR"

rm -rf "$APP_DIR.tmp"
cp -a "$SCRIPT_DIR/Paperify" "$APP_DIR.tmp"
chmod +x "$APP_DIR.tmp/Paperify"
if [ -f "$APP_DIR.tmp/_internal/PySide6/Qt/libexec/QtWebEngineProcess" ]; then
    chmod +x "$APP_DIR.tmp/_internal/PySide6/Qt/libexec/QtWebEngineProcess"
fi

rm -rf "$APP_DIR"
mv "$APP_DIR.tmp" "$APP_DIR"

cat > "$BIN_DIR/paperify" <<EOF
#!/usr/bin/env sh
exec "$APP_DIR/Paperify" "\$@"
EOF
chmod +x "$BIN_DIR/paperify"

if [ -f "$SCRIPT_DIR/paperify.svg" ]; then
    cp -f "$SCRIPT_DIR/paperify.svg" "$ICON_SVG_DIR/paperify.svg"
fi
if [ -f "$SCRIPT_DIR/paperify.png" ]; then
    cp -f "$SCRIPT_DIR/paperify.png" "$ICON_PNG_DIR/paperify.png"
fi

sed "s|^Exec=.*|Exec=$BIN_DIR/paperify %F|" "$SCRIPT_DIR/paperify.desktop" > "$APPS_DIR/paperify.desktop"
chmod 644 "$APPS_DIR/paperify.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "$SHARE_DIR/icons/hicolor" >/dev/null 2>&1 || true
fi

echo "Paperify installed successfully!"
echo "  Command:  $BIN_DIR/paperify"
echo "  Launcher: $APPS_DIR/paperify.desktop"

case ":${PATH:-}:" in
    *":$BIN_DIR:"*) ;;
    *)
        echo ""
        echo "Note: $BIN_DIR is not in your PATH. Add this to your shell profile to run 'paperify' from terminal:"
        echo "  export PATH=\"$BIN_DIR:\$PATH\""
        ;;
esac
