#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)"
PACKAGING_DIR="$ROOT_DIR/packaging/linux"
ICONS_DIR="$ROOT_DIR/paperify/assets/icons"

DIST_DIR="${1:-dist}"
VERSION="${2:-}"
if [ -z "$VERSION" ]; then
    VERSION="$(sed -nE 's/^version[[:space:]]*=[[:space:]]*"([^"]+)"/\1/p' "$ROOT_DIR/pyproject.toml" | head -n 1)"
fi
VERSION="${VERSION#v}"
if [ -z "$VERSION" ]; then
    VERSION="1.1.0"
fi

BUNDLE_DIR="$DIST_DIR/Paperify"
OUT_TAR="$DIST_DIR/Paperify-linux-x86_64.tar.gz"
OUT_APPIMAGE="$DIST_DIR/Paperify-linux-x86_64.AppImage"
OUT_DEB="$DIST_DIR/paperify_${VERSION}_amd64.deb"
OUT_RPM="$DIST_DIR/paperify-${VERSION}-1.x86_64.rpm"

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
cat > "$TAR_ROOT/README-linux.txt" <<EOF
Paperify ${VERSION} for Linux
=============================

Quick install (current user, adds \`paperify\` command and app menu icon):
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

# 3. Build Debian / Ubuntu package (.deb)
if command -v dpkg-deb >/dev/null 2>&1; then
    DEB_ROOT="$STAGE_DIR/deb"
    mkdir -p \
        "$DEB_ROOT/DEBIAN" \
        "$DEB_ROOT/opt" \
        "$DEB_ROOT/usr/bin" \
        "$DEB_ROOT/usr/share/applications" \
        "$DEB_ROOT/usr/share/icons/hicolor/scalable/apps" \
        "$DEB_ROOT/usr/share/icons/hicolor/256x256/apps"

    cp -a "$BUNDLE_DIR" "$DEB_ROOT/opt/paperify"
    chmod +x "$DEB_ROOT/opt/paperify/Paperify"
    if [ -f "$DEB_ROOT/opt/paperify/_internal/PySide6/Qt/libexec/QtWebEngineProcess" ]; then
        chmod +x "$DEB_ROOT/opt/paperify/_internal/PySide6/Qt/libexec/QtWebEngineProcess"
    fi

    cat > "$DEB_ROOT/usr/bin/paperify" <<'EOF'
#!/usr/bin/env sh
exec /opt/paperify/Paperify "$@"
EOF
    chmod 755 "$DEB_ROOT/usr/bin/paperify"

    sed 's|^Exec=.*|Exec=/usr/bin/paperify %F|' "$PACKAGING_DIR/paperify.desktop" > "$DEB_ROOT/usr/share/applications/paperify.desktop"
    chmod 644 "$DEB_ROOT/usr/share/applications/paperify.desktop"
    cp -f "$ICONS_DIR/paperify.svg" "$DEB_ROOT/usr/share/icons/hicolor/scalable/apps/paperify.svg"
    cp -f "$ICONS_DIR/paperify.png" "$DEB_ROOT/usr/share/icons/hicolor/256x256/apps/paperify.png"
    chmod 644 \
        "$DEB_ROOT/usr/share/icons/hicolor/scalable/apps/paperify.svg" \
        "$DEB_ROOT/usr/share/icons/hicolor/256x256/apps/paperify.png"

    INSTALLED_SIZE="$(du -sk "$DEB_ROOT/opt" "$DEB_ROOT/usr" | awk '{sum += $1} END {print sum}')"
    cat > "$DEB_ROOT/DEBIAN/control" <<EOF
Package: paperify
Version: ${VERSION}
Section: education
Priority: optional
Architecture: amd64
Installed-Size: ${INSTALLED_SIZE}
Maintainer: Paperify Maintainers <noreply@github.com>
Homepage: https://github.com/Rixx457/Paperify
Depends: libgl1, libegl1, libxcb-cursor0 | libxcb1, libxkbcommon-x11-0, libnss3, libnspr4, libdbus-1-3, libfontconfig1, libfreetype6, libglib2.0-0t64 | libglib2.0-0, libasound2t64 | libasound2
Description: Offline desktop test and worksheet builder
 Paperify creates printable A4 examination papers and worksheets offline with
 nested sections and multi-subject layouts, visual LaTeX equations, Urdu
 Nastaleeq typography, and direct PDF export.
EOF

    cat > "$DEB_ROOT/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi
EOF
    cat > "$DEB_ROOT/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi
EOF
    chmod 755 "$DEB_ROOT/DEBIAN/postinst" "$DEB_ROOT/DEBIAN/postrm"

    dpkg-deb --root-owner-group --build "$DEB_ROOT" "$OUT_DEB"
    echo "Built $OUT_DEB"
else
    echo "Note: dpkg-deb not found; skipped .deb build." >&2
fi

# 4. Build Fedora / RHEL / openSUSE package (.rpm)
if command -v rpmbuild >/dev/null 2>&1; then
    RPM_TOP="$STAGE_DIR/rpmbuild"
    mkdir -p "$RPM_TOP"/{BUILD,RPMS,SOURCES,SPECS,SRPMS}
    ABS_BUNDLE_DIR="$(CDPATH= cd -- "$BUNDLE_DIR" && pwd)"

    cat > "$RPM_TOP/SPECS/paperify.spec" <<EOF
%global debug_package %{nil}
%global _build_id_links none
%global __strip /bin/true

Name:           paperify
Version:        ${VERSION}
Release:        1
Summary:        Offline desktop test and worksheet builder
License:        MIT
URL:            https://github.com/Rixx457/Paperify
AutoReqProv:    no

%description
Paperify creates printable A4 examination papers and worksheets offline with
nested sections and multi-subject layouts, visual LaTeX equations, Urdu
Nastaleeq typography, and direct PDF export.

%install
mkdir -p %{buildroot}/opt/paperify
mkdir -p %{buildroot}/usr/bin
mkdir -p %{buildroot}/usr/share/applications
mkdir -p %{buildroot}/usr/share/icons/hicolor/scalable/apps
mkdir -p %{buildroot}/usr/share/icons/hicolor/256x256/apps

cp -a "${ABS_BUNDLE_DIR}/." %{buildroot}/opt/paperify/
chmod +x %{buildroot}/opt/paperify/Paperify
if [ -f %{buildroot}/opt/paperify/_internal/PySide6/Qt/libexec/QtWebEngineProcess ]; then
    chmod +x %{buildroot}/opt/paperify/_internal/PySide6/Qt/libexec/QtWebEngineProcess
fi

cat > %{buildroot}/usr/bin/paperify <<'LAUNCHER'
#!/usr/bin/env sh
exec /opt/paperify/Paperify "\$@"
LAUNCHER
chmod 755 %{buildroot}/usr/bin/paperify

sed 's|^Exec=.*|Exec=/usr/bin/paperify %F|' "${PACKAGING_DIR}/paperify.desktop" > %{buildroot}/usr/share/applications/paperify.desktop
chmod 644 %{buildroot}/usr/share/applications/paperify.desktop
cp -f "${ICONS_DIR}/paperify.svg" %{buildroot}/usr/share/icons/hicolor/scalable/apps/paperify.svg
cp -f "${ICONS_DIR}/paperify.png" %{buildroot}/usr/share/icons/hicolor/256x256/apps/paperify.png
chmod 644 \
    %{buildroot}/usr/share/icons/hicolor/scalable/apps/paperify.svg \
    %{buildroot}/usr/share/icons/hicolor/256x256/apps/paperify.png

%post
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications >/dev/null 2>&1 || :
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || :
fi

%postun
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database /usr/share/applications >/dev/null 2>&1 || :
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || :
fi

%files
/opt/paperify
/usr/bin/paperify
/usr/share/applications/paperify.desktop
/usr/share/icons/hicolor/scalable/apps/paperify.svg
/usr/share/icons/hicolor/256x256/apps/paperify.png
EOF

    rpmbuild --define "_topdir $RPM_TOP" --target x86_64 -bb "$RPM_TOP/SPECS/paperify.spec"
    BUILT_RPM="$(find "$RPM_TOP/RPMS" -name '*.rpm' | head -n 1)"
    cp -f "$BUILT_RPM" "$OUT_RPM"
    echo "Built $OUT_RPM"
else
    echo "Note: rpmbuild not found; skipped .rpm build." >&2
fi
