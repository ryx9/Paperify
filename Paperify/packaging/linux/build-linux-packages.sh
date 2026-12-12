#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)"
PACKAGING_DIR="$ROOT_DIR/packaging/linux"
ICONS_DIR="$ROOT_DIR/paperify/assets/icons"

DIST_DIR="${1:-dist}"
BUNDLE_DIR="$DIST_DIR/Paperify"
OUT_TAR="$DIST_DIR/Paperify-linux-x86_64.tar.gz"
OUT_APPIMAGE="$DIST_DIR/Paperify-linux-x86_64.AppImage"

if [ ! -f "$BUNDLE_DIR/Paperify" ]; then
    echo "Error: Expected PyInstaller onedir bundle at $BUNDLE_DIR/Paperify" >&2
    exit 1
fi

STAGE_DIR="$(mktemp -d)"
trap 'rm -rf "$STAGE_DIR"' EXIT

# 1. Build tarball installer bundle (.tar.gz)
TAR_ROOT="$STAGE_DIR/tar/Paperify-linux-x86_64"
mkdir -p "$TAR_ROOT"
cp -a "$BUNDLE_DIR" "$TAR_ROOT/Paperify"
cp -f "$PACKAGING_DIR/install.sh" "$TAR_ROOT/install.sh"
cp -f "$PACKAGING_DIR/uninstall.sh" "$TAR_ROOT/uninstall.sh"
cp -f "$PACKAGING_DIR/paperify.desktop" "$TAR_ROOT/paperify.desktop"
cp -f "$ICONS_DIR/paperify.svg" "$TAR_ROOT/paperify.svg"
cp -f "$ICONS_DIR/paperify.png" "$TAR_ROOT/paperify.png"
cat > "$TAR_ROOT/README-linux.txt" <<'EOF'
Paperify for Linux
==================

Quick install (current user, adds `paperify` command and app menu icon):
  ./install.sh

System-wide install (/opt/paperify):
  sudo ./install.sh --system

Run directly without installing:
  ./Paperify/Paperify

Uninstall (preserves saved papers in ~/.local/share/Paperify):
  ./uninstall.sh
EOF
chmod +x "$TAR_ROOT/install.sh" "$TAR_ROOT/uninstall.sh" "$TAR_ROOT/Paperify/Paperify"

tar -C "$STAGE_DIR/tar" -czf "$OUT_TAR" Paperify-linux-x86_64
echo "Built $OUT_TAR"

# 2. Build portable AppImage
APPIMAGE_TOOL="${APPIMAGETOOL:-$(command -v appimagetool || true)}"
if [ -n "$APPIMAGE_TOOL" ]; then
    APPDIR="$STAGE_DIR/Paperify.AppDir"
    mkdir -p \
        "$APPDIR/usr/lib" \
        "$APPDIR/usr/share/applications" \
        "$APPDIR/usr/share/icons/hicolor/scalable/apps" \
        "$APPDIR/usr/share/icons/hicolor/256x256/apps"

    cp -a "$BUNDLE_DIR" "$APPDIR/usr/lib/paperify"
    cp -f "$PACKAGING_DIR/AppRun" "$APPDIR/AppRun"
    chmod +x "$APPDIR/AppRun" "$APPDIR/usr/lib/paperify/Paperify"
    if [ -f "$APPDIR/usr/lib/paperify/_internal/PySide6/Qt/libexec/QtWebEngineProcess" ]; then
        chmod +x "$APPDIR/usr/lib/paperify/_internal/PySide6/Qt/libexec/QtWebEngineProcess"
    fi

    cp -f "$PACKAGING_DIR/paperify.desktop" "$APPDIR/paperify.desktop"
    cp -f "$PACKAGING_DIR/paperify.desktop" "$APPDIR/usr/share/applications/paperify.desktop"
    cp -f "$ICONS_DIR/paperify.svg" "$APPDIR/paperify.svg"
    cp -f "$ICONS_DIR/paperify.png" "$APPDIR/.DirIcon"
    cp -f "$ICONS_DIR/paperify.svg" "$APPDIR/usr/share/icons/hicolor/scalable/apps/paperify.svg"
    cp -f "$ICONS_DIR/paperify.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/paperify.png"

    ARCH=x86_64 "$APPIMAGE_TOOL" --appimage-extract-and-run "$APPDIR" "$OUT_APPIMAGE"
    chmod +x "$OUT_APPIMAGE"
    echo "Built $OUT_APPIMAGE"
else
    echo "Note: appimagetool not found; skipped AppImage build." >&2
fi
