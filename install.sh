#!/usr/bin/env bash
# Установщик vizp для Ubuntu/Linux: чистый Python 3.10+, без pip и venv.
set -euo pipefail

APP_NAME="vizp"
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${HOME}/.local"
INSTALL_DEPS=0
UNINSTALL=0
PURGE=0
FORCE=0
PYTHON="${PYTHON:-python3}"

usage() {
    cat <<'EOF'
vizp — установщик для Ubuntu/Linux

Использование:
  ./install.sh [опции]

Опции:
  --prefix DIR      куда установить (по умолчанию ~/.local)
  --python PATH     интерпретатор Python 3.10+ (по умолчанию python3)
  --install-deps    доустановить python3/pulseaudio-utils через apt
  --uninstall       удалить vizp из --prefix (конфиг сохраняется)
  --purge           вместе с --uninstall удалить ~/.config/vizp
  --force           перезаписать существующий vizp
  -h, --help        эта справка

Примеры:
  ./install.sh
  ./install.sh --install-deps
  ./install.sh --prefix "$HOME/.local"
  sudo ./install.sh --prefix /usr/local
  ./install.sh --uninstall
  ./install.sh --uninstall --purge
EOF
}

die() {
    printf '%s-installer: %s\n' "$APP_NAME" "$*" >&2
    exit 1
}

info() {
    printf '==> %s\n' "$*"
}

warn() {
    printf '%s-installer: %s\n' "$APP_NAME" "$*" >&2
}

is_our_launcher() {
    [ -f "$1" ] && grep -q 'share/vizp/lib' "$1" 2>/dev/null
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --prefix)
            [ "$#" -ge 2 ] || die "для --prefix нужен каталог"
            PREFIX="$2"
            shift 2
            ;;
        --prefix=*)
            PREFIX="${1#*=}"
            shift
            ;;
        --python)
            [ "$#" -ge 2 ] || die "для --python нужен путь"
            PYTHON="$2"
            shift 2
            ;;
        --python=*)
            PYTHON="${1#*=}"
            shift
            ;;
        --install-deps)
            INSTALL_DEPS=1
            shift
            ;;
        --uninstall)
            UNINSTALL=1
            shift
            ;;
        --purge)
            PURGE=1
            shift
            ;;
        --force)
            FORCE=1
            shift
            ;;
        -h | --help)
            usage
            exit 0
            ;;
        *)
            die "неизвестная опция: $1 (см. --help)"
            ;;
    esac
done

if [ "$PURGE" -eq 1 ] && [ "$UNINSTALL" -eq 0 ]; then
    die "--purge используется только вместе с --uninstall"
fi

case "$PREFIX" in
    "~") PREFIX="$HOME" ;;
    "~/"*) PREFIX="$HOME/${PREFIX#\~/}" ;;
esac
if [[ "$PREFIX" != /* ]]; then
    PREFIX="$PWD/$PREFIX"
fi
PREFIX="${PREFIX%/}"
[ -n "$PREFIX" ] || die "пустой --prefix"

LIB_ROOT="$PREFIX/share/vizp"
LIB_DIR="$LIB_ROOT/lib"
LAUNCHER="$PREFIX/bin/$APP_NAME"
DOC_DIR="$PREFIX/share/doc/$APP_NAME"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/$APP_NAME"

if [ "$UNINSTALL" -eq 1 ]; then
    if [ -e "$LAUNCHER" ] || [ -L "$LAUNCHER" ]; then
        if is_our_launcher "$LAUNCHER" || [ "$FORCE" -eq 1 ]; then
            rm -f "$LAUNCHER"
            info "удалён $LAUNCHER"
        else
            warn "пропускаю $LAUNCHER: это не установка vizp (для удаления нужен --force)"
        fi
    fi
    if [ -d "$LIB_ROOT" ]; then
        rm -rf "$LIB_ROOT"
        info "удалён $LIB_ROOT"
    fi
    if [ -d "$DOC_DIR" ]; then
        rm -rf "$DOC_DIR"
    fi
    if [ "$PURGE" -eq 1 ] && [ -d "$CONFIG_DIR" ]; then
        rm -rf "$CONFIG_DIR"
        info "удалён конфиг $CONFIG_DIR"
    fi
    info "готово"
    exit 0
fi

install_system_deps() {
    if ! grep -qiE '^(ID|ID_LIKE)=.*(ubuntu|debian)' /etc/os-release 2>/dev/null; then
        warn "автоустановка зависимостей поддерживается только на Ubuntu/Debian; пропускаю"
        return 0
    fi
    if ! command -v apt-get >/dev/null 2>&1; then
        warn "apt-get не найден; установите зависимости вручную"
        return 0
    fi
    local escalate=()
    if [ "$(id -u)" -ne 0 ]; then
        if command -v sudo >/dev/null 2>&1; then
            escalate=(sudo)
        else
            warn "для установки пакетов нужен sudo; пропускаю"
            return 0
        fi
    fi

    local packages=()
    if ! command -v "$PYTHON" >/dev/null 2>&1; then
        packages+=(python3)
    fi
    if ! command -v parec >/dev/null 2>&1 || ! command -v pactl >/dev/null 2>&1; then
        packages+=(pulseaudio-utils)
    fi
    if [ "${#packages[@]}" -eq 0 ]; then
        info "системные зависимости уже установлены"
        return 0
    fi

    local available=()
    local pkg
    for pkg in "${packages[@]}"; do
        if apt-cache show "$pkg" >/dev/null 2>&1; then
            available+=("$pkg")
        else
            warn "пакет $pkg не найден в apt"
        fi
    done
    if [ "${#available[@]}" -eq 0 ]; then
        warn "нечего устанавливать через apt"
        return 0
    fi

    info "устанавливаю: ${available[*]}"
    if ! "${escalate[@]}" apt-get install -y "${available[@]}"; then
        warn "apt-get install не удался; попробуйте: sudo apt update"
    fi
}

SRC_DIR="$SCRIPT_DIR/vizp"
[ -f "$SRC_DIR/__main__.py" ] || die "не найден каталог vizp рядом с install.sh; распакуйте архив целиком"

if [ "$INSTALL_DEPS" -eq 1 ]; then
    install_system_deps
fi

command -v "$PYTHON" >/dev/null 2>&1 || die "Python не найден: $PYTHON (установите python3 или запустите с --install-deps)"
PYTHON_BIN="$(command -v "$PYTHON")"
if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
    "$PYTHON_BIN" --version || true
    die "нужен Python 3.10 или новее"
fi

if ! command -v parec >/dev/null 2>&1 && ! command -v pw-record >/dev/null 2>&1; then
    warn "не найден parec или pw-record: установите pulseaudio-utils/pipewire-bin"
    warn "подсказка: ./install.sh --install-deps"
fi
if ! command -v pactl >/dev/null 2>&1; then
    warn "не найден pactl: авто-выбор monitor-источника может не работать"
fi

if [ -e "$LAUNCHER" ] || [ -L "$LAUNCHER" ]; then
    if [ "$FORCE" -eq 0 ] && ! is_our_launcher "$LAUNCHER"; then
        die "уже существует $LAUNCHER (не установка vizp); используйте --force или --uninstall"
    fi
fi

if ! mkdir -p "$PREFIX/bin" "$LIB_ROOT" "$DOC_DIR" 2>/dev/null; then
    die "не удалось создать $PREFIX (нужны права? используйте sudo или --prefix ~/.local)"
fi

info "копирую vizp в $LIB_DIR"
STAGE="$LIB_ROOT/.lib.new.$$"
trap 'rm -rf "$STAGE"' EXIT
rm -rf "$STAGE"
mkdir -p "$STAGE"
cp -a "$SRC_DIR" "$STAGE/vizp"
find "$STAGE/vizp" -type d -name __pycache__ -prune -exec rm -rf {} +
find "$STAGE/vizp" \( -name '*.pyc' -o -name '*.pyo' \) -delete
rm -rf "$LIB_DIR"
mv "$STAGE" "$LIB_DIR"
trap - EXIT

for doc in README.md INSTALL.md PARAMETERS.md CHANGELOG.md; do
    if [ -f "$SCRIPT_DIR/$doc" ]; then
        cp -f "$SCRIPT_DIR/$doc" "$DOC_DIR/"
    fi
done

rm -f "$LAUNCHER"
{
    printf '%s\n' '#!/bin/sh'
    printf '%s\n' 'SELF_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd) || exit 1'
    printf '%s\n' 'LIB_DIR="$SELF_DIR/../share/vizp/lib"'
    printf 'PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$LIB_DIR${PYTHONPATH:+:$PYTHONPATH}" exec %q -m vizp "$@"\n' "$PYTHON_BIN"
} >"$LAUNCHER"
chmod 755 "$LAUNCHER"

if ! INSTALLED_VERSION="$("$LAUNCHER" --version 2>/dev/null)"; then
    die "файлы установлены, но $LAUNCHER --version не работает"
fi

info "установлено: $INSTALLED_VERSION"
info "каталог: $LIB_DIR"
case ":${PATH}:" in
    *":$PREFIX/bin:"*) ;;
    *) warn "добавьте в PATH: export PATH=\"$PREFIX/bin:\$PATH\"" ;;
esac
info "запуск: vizp"
