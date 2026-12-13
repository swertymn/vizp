#!/usr/bin/env bash
# Собирает переносимый архив для любого дистрибутива и .deb для Ubuntu/Debian.
set -euo pipefail

ROOT="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
DIST="$ROOT/dist"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$ROOT/vizp/__init__.py")"
PROJECT_VERSION="$(sed -n 's/^version = "\(.*\)"$/\1/p' "$ROOT/pyproject.toml")"
MAINTAINER="${MAINTAINER:-vizp <vizp@localhost>}"
[ -n "$VERSION" ] || {
    echo "build-release: не удалось определить версию" >&2
    exit 1
}
[ "$VERSION" = "$PROJECT_VERSION" ] || {
    echo "build-release: версии не совпадают: vizp/__init__.py=$VERSION, pyproject.toml=$PROJECT_VERSION" >&2
    exit 1
}

command -v tar >/dev/null 2>&1 || {
    echo "build-release: нужен tar" >&2
    exit 1
}
command -v ar >/dev/null 2>&1 || {
    echo "build-release: нужен ar (binutils)" >&2
    exit 1
}

mkdir -p "$DIST"
STAGE="$DIST/vizp-$VERSION"
TARBALL="$DIST/vizp-$VERSION-linux.tar.gz"
DEB="$DIST/vizp_${VERSION}_all.deb"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/vizp-release.XXXXXX")"
trap 'rm -rf "$WORK" "$STAGE"' EXIT

# --- Переносимый архив с install.sh -----------------------------------------
rm -rf "$STAGE"
mkdir -p "$STAGE"
cp "$ROOT/install.sh" "$ROOT/pyproject.toml" "$ROOT/README.md" "$ROOT/README.ru.md" \
    "$ROOT/INSTALL.md" "$ROOT/PARAMETERS.md" "$ROOT/CHANGELOG.md" "$ROOT/LICENSE" "$STAGE/"
cp -a "$ROOT/vizp" "$STAGE/vizp"
find "$STAGE/vizp" -type d -name __pycache__ -prune -exec rm -rf {} +
find "$STAGE/vizp" \( -name '*.pyc' -o -name '*.pyo' \) -delete
chmod 755 "$STAGE/install.sh"
tar -C "$DIST" -czf "$TARBALL" "vizp-$VERSION"

# --- .deb -------------------------------------------------------------------
DATA_ROOT="$WORK/root"
mkdir -p "$DATA_ROOT/opt/vizp/lib" "$DATA_ROOT/usr/bin" "$DATA_ROOT/usr/share/doc/vizp"
cp -a "$ROOT/vizp" "$DATA_ROOT/opt/vizp/lib/vizp"
find "$DATA_ROOT/opt/vizp/lib/vizp" -type d -name __pycache__ -prune -exec rm -rf {} +
find "$DATA_ROOT/opt/vizp/lib/vizp" \( -name '*.pyc' -o -name '*.pyo' \) -delete

cp "$ROOT/README.md" "$ROOT/README.ru.md" "$ROOT/INSTALL.md" "$ROOT/PARAMETERS.md" \
    "$ROOT/CHANGELOG.md" "$ROOT/LICENSE" "$DATA_ROOT/usr/share/doc/vizp/"

cat >"$DATA_ROOT/usr/bin/vizp" <<'EOF'
#!/bin/sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="/opt/vizp/lib${PYTHONPATH:+:$PYTHONPATH}" exec /usr/bin/python3 -m vizp "$@"
EOF
chmod 755 "$DATA_ROOT/usr/bin/vizp"

find "$DATA_ROOT" -type d -exec chmod 755 {} +
find "$DATA_ROOT" -type f -not -path "$DATA_ROOT/usr/bin/vizp" -exec chmod 644 {} +
chmod 755 "$DATA_ROOT/usr/bin/vizp"

mkdir -p "$WORK/DEBIAN"
(
    cd "$DATA_ROOT"
    find opt usr -type f -print0 | LC_ALL=C sort -z | xargs -0 md5sum
) >"$WORK/DEBIAN/md5sums"
chmod 644 "$WORK/DEBIAN/md5sums"

SIZE="$(du -sk "$DATA_ROOT" | cut -f1)"
cat >"$WORK/DEBIAN/control" <<EOF
Package: vizp
Version: $VERSION
Architecture: all
Maintainer: $MAINTAINER
Section: sound
Priority: optional
Depends: python3 (>= 3.10), pulseaudio-utils
Recommends: pipewire-pulse | pulseaudio
Installed-Size: $SIZE
Description: Terminal audio visualizer in the style of PSP XMB visualizer #3
 vizp captures the system audio monitor and draws a live oscilloscope with
 a fading 32-row history in the terminal. F1 opens a compact settings panel.
EOF
chmod 644 "$WORK/DEBIAN/control"

(
    cd "$WORK/DEBIAN"
    tar --owner=0 --group=0 --numeric-owner -czf "$WORK/control.tar.gz" ./control ./md5sums
)
(
    cd "$DATA_ROOT"
    tar --owner=0 --group=0 --numeric-owner -czf "$WORK/data.tar.gz" ./opt ./usr
)
printf '2.0\n' >"$WORK/debian-binary"

rm -f "$DEB"
(
    cd "$WORK"
    ar rcs "$DEB" debian-binary control.tar.gz data.tar.gz
)

# --- Проверки и хэши ---------------------------------------------------------
ar t "$DEB" >/dev/null
if command -v dpkg-deb >/dev/null 2>&1; then
    dpkg-deb --info "$DEB" >/dev/null
fi
(
    cd "$DIST"
    sha256sum "$(basename "$TARBALL")" "$(basename "$DEB")" >"SHA256SUMS"
)

echo "Готово:"
echo "  $TARBALL"
echo "  $DEB"
echo "  $DIST/SHA256SUMS"
