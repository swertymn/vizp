#!/usr/bin/env bash
# Универсальный установщик vizp для Linux.
# Установка, обновление и удаление без pip, venv и прав root (по умолчанию).
# Нужны bash и Python 3.10+; системные зависимости ставятся через --install-deps.
set -euo pipefail

APP_NAME="vizp"
REPO_DEFAULT="swertymn/vizp"
REF_DEFAULT="main"

ACTION="install"
PREFIX="${VIZP_PREFIX:-}"
PYTHON="${PYTHON:-}"
INSTALL_DEPS=0
PURGE=0
FORCE=0
LATEST=0
SOURCE_ARG="${VIZP_SOURCE_DIR:-}"
SCRIPT_DIR=""
SOURCE_DIR=""
PYTHON_BIN=""
PM=""
TEMP_DIR=""
STAGE=""

usage() {
    cat <<'EOF'
vizp — универсальный установщик для Linux

Использование:
  ./install.sh [действие] [опции]
  curl -fsSL URL/install.sh | bash -s -- [действие] [опции]

Действия:
  (без действия)    установить или переустановить vizp
  --update          обновить существующую установку
  --uninstall       удалить vizp (настройки сохраняются)
  --purge           вместе с --uninstall удалить ~/.config/vizp

Опции:
  --prefix DIR      куда установить (по умолчанию ~/.local, от root — /usr/local)
  --python PATH     интерпретатор Python 3.10+ (по умолчанию ищется автоматически)
  --source DIR      каталог с исходниками (где лежит vizp/__main__.py)
  --latest          скачать свежие исходники с GitHub вместо локальных
  --install-deps    доустановить python3 и pulseaudio-utils/libpulse
  --force           перезаписать чужой файл vizp или принудительно удалить
  -h, --help        эта справка

Переменные окружения:
  VIZP_PREFIX          то же, что --prefix
  VIZP_SOURCE_DIR      то же, что --source
  VIZP_REPO            репозиторий GitHub (по умолчанию swertymn/vizp)
  VIZP_REF             ветка или тег (по умолчанию main)
  VIZP_ARCHIVE_URL     готовый URL архива с исходниками
  GH_TOKEN/GITHUB_TOKEN  токен для приватного репозитория

Примеры:
  ./install.sh
  ./install.sh --install-deps
  ./install.sh --prefix "$HOME/.local"
  sudo ./install.sh --prefix /usr/local --install-deps
  ./install.sh --update
  ./install.sh --update --latest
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

have() {
    command -v "$1" >/dev/null 2>&1
}

cleanup() {
    if [ -n "${STAGE:-}" ]; then
        rm -rf "$STAGE" 2>/dev/null || true
    fi
    if [ -n "${TEMP_DIR:-}" ]; then
        rm -rf "$TEMP_DIR" 2>/dev/null || true
    fi
}

trap cleanup EXIT
trap 'exit 130' HUP INT TERM

set_action() {
    if [ "$ACTION" != "install" ] && [ "$ACTION" != "$1" ]; then
        die "нельзя одновременно использовать --update и --uninstall"
    fi
    ACTION="$1"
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
        --source)
            [ "$#" -ge 2 ] || die "для --source нужен каталог"
            SOURCE_ARG="$2"
            shift 2
            ;;
        --source=*)
            SOURCE_ARG="${1#*=}"
            shift
            ;;
        --install-deps)
            INSTALL_DEPS=1
            shift
            ;;
        --update)
            set_action "update"
            shift
            ;;
        --uninstall)
            set_action "uninstall"
            shift
            ;;
        --purge)
            PURGE=1
            shift
            ;;
        --latest)
            LATEST=1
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
        --)
            shift
            break
            ;;
        *)
            die "неизвестная опция: $1 (см. --help)"
            ;;
    esac
done

[ "$#" -eq 0 ] || die "лишние аргументы: $*"

if [ "$PURGE" -eq 1 ] && [ "$ACTION" != "uninstall" ]; then
    die "--purge используется только вместе с --uninstall"
fi

if [ -z "$PREFIX" ]; then
    if [ "$(id -u)" -eq 0 ]; then
        PREFIX="/usr/local"
    else
        PREFIX="${HOME}/.local"
    fi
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

if [ -n "${BASH_SOURCE[0]:-}" ]; then
    case "${BASH_SOURCE[0]}" in
        "" | /dev/fd/* | /proc/self/fd/* | /dev/stdin) ;;
        *)
            if [ -f "${BASH_SOURCE[0]}" ]; then
                SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)" \
                    || SCRIPT_DIR=""
            fi
            ;;
    esac
fi

is_our_launcher() {
    [ -f "$1" ] && grep -q 'share/vizp/lib' "$1" 2>/dev/null
}

is_installed() {
    [ -f "$LAUNCHER" ] && is_our_launcher "$LAUNCHER"
}

installed_version() {
    [ -x "$LAUNCHER" ] || return 1
    "$LAUNCHER" --version 2>/dev/null | head -n 1
}

find_local_source() {
    local dir
    for dir in "$@"; do
        [ -n "$dir" ] || continue
        if [ -f "$dir/vizp/__main__.py" ]; then
            printf '%s\n' "$dir"
            return 0
        fi
    done
    return 1
}

pm_available() {
    case "$1" in
        apt) have apt-get ;;
        dnf) have dnf ;;
        yum) have yum ;;
        pacman) have pacman ;;
        zypper) have zypper ;;
        apk) have apk ;;
        xbps) have xbps-install ;;
        eopkg) have eopkg ;;
        swupd) have swupd ;;
        emerge) have emerge ;;
        *) return 1 ;;
    esac
}

detect_pm_from_os_release() {
    [ -r /etc/os-release ] || return 1

    local id=""
    local like=""
    local probe=""
    local candidate=""

    id="$(sed -n 's/^ID=//p' /etc/os-release 2>/dev/null | head -n 1 | tr -d '"' || true)"
    like="$(sed -n 's/^ID_LIKE=//p' /etc/os-release 2>/dev/null | head -n 1 | tr -d '"' || true)"
    probe=" $id $like "

    case "$probe" in
        *debian* | *ubuntu*) candidate="apt" ;;
        *fedora* | *rhel* | *centos* | *rocky* | *alma* | *amzn*) candidate="dnf" ;;
        *arch* | *manjaro*) candidate="pacman" ;;
        *opensuse* | *suse*) candidate="zypper" ;;
        *alpine*) candidate="apk" ;;
        *void*) candidate="xbps" ;;
        *solus*) candidate="eopkg" ;;
        *gentoo*) candidate="emerge" ;;
        *clear-linux*) candidate="swupd" ;;
        *) return 1 ;;
    esac

    if pm_available "$candidate"; then
        PM="$candidate"
        return 0
    fi
    if [ "$candidate" = "dnf" ] && have yum; then
        PM="yum"
        return 0
    fi
    return 1
}

detect_pm() {
    local candidate
    if detect_pm_from_os_release; then
        return 0
    fi
    for candidate in apt dnf yum pacman zypper apk xbps eopkg swupd emerge; do
        if pm_available "$candidate"; then
            PM="$candidate"
            return 0
        fi
    done
    PM=""
    return 1
}

print_dep_hint() {
    case "${PM:-}" in
        apt) warn "Debian/Ubuntu: sudo apt install python3 pulseaudio-utils" ;;
        dnf) warn "Fedora/RHEL: sudo dnf install python3 pulseaudio-utils" ;;
        yum) warn "Fedora/RHEL: sudo yum install python3 pulseaudio-utils" ;;
        pacman) warn "Arch: sudo pacman -S python libpulse" ;;
        zypper) warn "openSUSE: sudo zypper install python3 pulseaudio-utils" ;;
        apk) warn "Alpine: sudo apk add python3 pulseaudio-utils" ;;
        xbps) warn "Void: sudo xbps-install python3 pulseaudio-utils" ;;
        eopkg) warn "Solus: sudo eopkg install python3 pulseaudio-utils" ;;
        emerge) warn "Gentoo: установите dev-lang/python и media-sound/pulseaudio или pipewire" ;;
        *) warn "Установите python3 (3.10+) и pulseaudio-utils или libpulse" ;;
    esac
}

python_package() {
    case "$PM" in
        pacman) printf '%s\n' "python" ;;
        swupd) printf '%s\n' "python3-basic" ;;
        *) printf '%s\n' "python3" ;;
    esac
}

pulse_package() {
    case "$PM" in
        pacman) printf '%s\n' "libpulse" ;;
        swupd) printf '%s\n' "" ;;
        *) printf '%s\n' "pulseaudio-utils" ;;
    esac
}

run_pm() {
    local cmd=()
    case "$PM" in
        apt) cmd=(env DEBIAN_FRONTEND=noninteractive apt-get install -y) ;;
        dnf) cmd=(dnf install -y) ;;
        yum) cmd=(yum install -y) ;;
        pacman) cmd=(pacman -S --needed --noconfirm) ;;
        zypper) cmd=(zypper --non-interactive install) ;;
        apk) cmd=(apk add) ;;
        xbps) cmd=(xbps-install -Sy) ;;
        eopkg) cmd=(eopkg install -y) ;;
        swupd) cmd=(swupd bundle-add) ;;
        *) return 1 ;;
    esac

    if [ "$(id -u)" -eq 0 ]; then
        "${cmd[@]}" "$@"
    elif have sudo; then
        sudo "${cmd[@]}" "$@"
    elif have doas; then
        doas "${cmd[@]}" "$@"
    else
        warn "нужен root, sudo или doas для установки пакетов"
        return 1
    fi
}

python_ok() {
    local bin="$1"
    have "$bin" || return 1
    "$bin" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' \
        >/dev/null 2>&1
}

resolve_python() {
    local candidates=()
    local candidate path
    if [ -n "$PYTHON" ]; then
        candidates+=("$PYTHON")
    else
        candidates=(python3 python3.15 python3.14 python3.13 python3.12 python3.11 python3.10 python)
    fi
    for candidate in "${candidates[@]}"; do
        if python_ok "$candidate"; then
            path="$(command -v "$candidate")"
            PYTHON_BIN="$path"
            return 0
        fi
    done
    return 1
}

install_system_deps() {
    if ! detect_pm; then
        warn "не удалось определить менеджер пакетов"
        print_dep_hint
        return 0
    fi

    info "менеджер пакетов: $PM"

    if [ "$PM" = "emerge" ]; then
        warn "автоустановка зависимостей на Gentoo не поддерживается"
        print_dep_hint
        return 0
    fi

    local packages=()
    local pkg

    if ! resolve_python; then
        pkg="$(python_package)"
        if [ -n "$pkg" ]; then
            packages+=("$pkg")
        fi
    fi

    if ! have parec || ! have pactl; then
        pkg="$(pulse_package)"
        if [ -n "$pkg" ]; then
            packages+=("$pkg")
        fi
    fi

    if [ "${#packages[@]}" -eq 0 ]; then
        info "системные зависимости уже установлены"
        return 0
    fi

    info "устанавливаю: ${packages[*]}"
    if ! run_pm "${packages[@]}"; then
        warn "не удалось установить пакеты автоматически"
        print_dep_hint
        warn "если пакет не найден, обновите индекс: apt update / dnf makecache / pacman -Sy"
    fi
}

check_audio_tools() {
    local missing=0

    if ! have parec && ! have pw-record; then
        warn "не найден parec или pw-record: захват системного звука не будет работать"
        missing=1
    fi
    if ! have pactl; then
        warn "не найден pactl: автоматический выбор monitor-источника может не работать"
        missing=1
    fi

    if [ "$missing" -eq 1 ]; then
        if [ "$INSTALL_DEPS" -eq 0 ]; then
            warn "подсказка: запустите установщик с --install-deps"
        fi
        print_dep_hint
    fi
}

github_token() {
    if [ -n "${GH_TOKEN:-}" ]; then
        printf '%s' "$GH_TOKEN"
        return 0
    fi
    if [ -n "${GITHUB_TOKEN:-}" ]; then
        printf '%s' "$GITHUB_TOKEN"
        return 0
    fi
    if have gh; then
        gh auth token 2>/dev/null || true
    fi
}

download_file() {
    local url="$1"
    local dest="$2"
    shift 2

    if have curl; then
        local args=(-fsSL --retry 3 --connect-timeout 15 -o "$dest")
        local header
        for header in "$@"; do
            args+=(-H "$header")
        done
        curl "${args[@]}" "$url"
    elif have wget; then
        local args=(-q -O "$dest")
        local header
        for header in "$@"; do
            args+=("--header=$header")
        done
        wget "${args[@]}" "$url"
    else
        warn "нужен curl или wget для скачивания исходников"
        return 127
    fi
}

fetch_source() {
    local repo="${VIZP_REPO:-$REPO_DEFAULT}"
    local ref="${VIZP_REF:-$REF_DEFAULT}"
    local url="${VIZP_ARCHIVE_URL:-}"
    local token=""
    local headers=()

    TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/vizp-install.XXXXXX")" \
        || die "не удалось создать временный каталог"
    local archive="$TEMP_DIR/source.tar.gz"
    local dest="$TEMP_DIR/src"
    mkdir -p "$dest"

    if [ -z "$url" ]; then
        token="$(github_token)"
        if [ -n "$token" ]; then
            url="https://api.github.com/repos/$repo/tarball/$ref"
            headers=(
                "Authorization: Bearer $token"
                "Accept: application/vnd.github+json"
            )
        else
            url="https://codeload.github.com/$repo/tar.gz/$ref"
        fi
        info "скачиваю исходники: $repo@$ref"
    else
        info "скачиваю исходники: $url"
    fi

    if [ "${#headers[@]}" -gt 0 ]; then
        if ! download_file "$url" "$archive" "${headers[@]}"; then
            die "не удалось скачать исходники: $url (для приватного репозитория задайте GH_TOKEN)"
        fi
    else
        if ! download_file "$url" "$archive"; then
            die "не удалось скачать исходники: $url"
        fi
    fi

    if ! tar -xzf "$archive" -C "$dest"; then
        die "не удалось распаковать архив с исходниками"
    fi

    local main_py
    main_py="$(find "$dest" -type f -path '*/vizp/__main__.py' 2>/dev/null | head -n 1 || true)"
    [ -n "$main_py" ] || die "в архиве не найден каталог vizp"

    SOURCE_DIR="$(dirname "$(dirname "$main_py")")"
    info "исходники: $SOURCE_DIR"
}

resolve_source() {
    if [ -n "$SOURCE_ARG" ]; then
        SOURCE_DIR="$(find_local_source "$SOURCE_ARG")" \
            || die "в $SOURCE_ARG нет каталога vizp с __main__.py"
        return 0
    fi

    if [ "$LATEST" -eq 0 ]; then
        if SOURCE_DIR="$(find_local_source "$SCRIPT_DIR" "$SCRIPT_DIR/.." "$PWD")"; then
            return 0
        fi
    fi

    fetch_source
}

do_uninstall() {
    local removed=0

    if [ -e "$LAUNCHER" ] || [ -L "$LAUNCHER" ]; then
        if is_our_launcher "$LAUNCHER" || [ "$FORCE" -eq 1 ]; then
            rm -f "$LAUNCHER"
            info "удалён $LAUNCHER"
            removed=1
        else
            warn "пропускаю $LAUNCHER: это не установка vizp (для удаления нужен --force)"
        fi
    fi

    if [ -d "$LIB_ROOT" ]; then
        rm -rf "$LIB_ROOT"
        info "удалён $LIB_ROOT"
        removed=1
    fi

    if [ -d "$DOC_DIR" ]; then
        rm -rf "$DOC_DIR"
        removed=1
    fi

    if [ "$PURGE" -eq 1 ] && [ -d "$CONFIG_DIR" ]; then
        rm -rf "$CONFIG_DIR"
        info "удалён конфиг $CONFIG_DIR"
        removed=1
    fi

    if [ "$removed" -eq 0 ]; then
        warn "в $PREFIX не найдена установка vizp (проверьте --prefix)"
    else
        info "готово"
    fi
}

do_install() {
    local old_version=""
    local source_version=""
    local new_version=""

    if is_installed; then
        old_version="$(installed_version || true)"
    fi

    if [ "$ACTION" = "update" ]; then
        info "обновляю установку в $PREFIX: ${old_version:-версия неизвестна}"
    fi

    [ -f "$SOURCE_DIR/vizp/__main__.py" ] || die "не найден каталог vizp в $SOURCE_DIR"

    source_version="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$SOURCE_DIR/vizp/__init__.py" | head -n 1 || true)"
    if [ -n "$source_version" ]; then
        info "версия исходников: $source_version"
    fi

    if [ "$INSTALL_DEPS" -eq 1 ]; then
        install_system_deps
    fi

    if ! resolve_python; then
        print_dep_hint
        die "нужен Python 3.10 или новее (проверьте python3 --version)"
    fi

    check_audio_tools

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
    rm -rf "$STAGE"
    mkdir -p "$STAGE"
    cp -a "$SOURCE_DIR/vizp" "$STAGE/vizp"
    find "$STAGE/vizp" -type d -name __pycache__ -prune -exec rm -rf {} \;
    find "$STAGE/vizp" \( -name '*.pyc' -o -name '*.pyo' \) -exec rm -f {} \;
    rm -rf "$LIB_DIR"
    mv "$STAGE" "$LIB_DIR"
    STAGE=""

    local doc
    for doc in README.md README.ru.md INSTALL.md PARAMETERS.md CHANGELOG.md LICENSE; do
        if [ -f "$SOURCE_DIR/$doc" ]; then
            cp -f "$SOURCE_DIR/$doc" "$DOC_DIR/"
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

    if ! new_version="$("$LAUNCHER" --version 2>/dev/null)"; then
        die "файлы установлены, но $LAUNCHER --version не работает"
    fi

    if [ "$ACTION" = "update" ]; then
        info "обновлено: $old_version -> $new_version"
    else
        info "установлено: $new_version"
    fi
    info "каталог: $LIB_DIR"

    case ":${PATH}:" in
        *":$PREFIX/bin:"*) ;;
        *) warn "добавьте в PATH: export PATH=\"$PREFIX/bin:\$PATH\"" ;;
    esac
    info "запуск: vizp"
}

detect_pm || true

if [ "$ACTION" = "update" ] && ! is_installed; then
    die "vizp не установлен в $PREFIX; сначала выполните установку"
fi

if [ "$ACTION" = "uninstall" ]; then
    do_uninstall
    exit 0
fi

resolve_source
do_install
