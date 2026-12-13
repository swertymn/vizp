#!/usr/bin/env bash
# Записывает короткое демо vizp в GIF через asciinema + agg.
# Запускать из терминала с играющей музыкой; выход из vizp — Ctrl+C.
set -euo pipefail

ROOT="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${1:-$ROOT/docs/demo.gif}"
CAST="$(mktemp "${TMPDIR:-/tmp}/vizp-demo.XXXXXX.cast")"

cleanup() {
    rm -f "$CAST"
}
trap cleanup EXIT

if ! command -v asciinema >/dev/null 2>&1; then
    printf 'record-demo: нужен asciinema\n' >&2
    printf '  uv tool install asciinema\n' >&2
    printf '  или: pipx install asciinema / sudo apt install asciinema\n' >&2
    exit 1
fi

if ! command -v agg >/dev/null 2>&1; then
    printf 'record-demo: нужен agg (asciinema gif generator)\n' >&2
    printf '  https://github.com/asciinema/agg\n' >&2
    exit 1
fi

if [ -n "${VIZP_CMD:-}" ]; then
    CMD="$VIZP_CMD"
elif command -v vizp >/dev/null 2>&1; then
    CMD="vizp"
elif [ -f "$ROOT/vizp/__main__.py" ]; then
    CMD="python3 -m vizp"
    export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
else
    printf 'record-demo: vizp не найден; установите его или задайте VIZP_CMD\n' >&2
    exit 1
fi

mkdir -p "$(dirname -- "$OUT")"

printf 'Запись демо. Включите музыку, дождитесь красивого кадра и нажмите Ctrl+C в vizp.\n'
printf 'После этого agg соберёт GIF: %s\n\n' "$OUT"

asciinema rec --quiet --overwrite --cols 100 --rows 30 --idle-time-limit 2 \
    --command "$CMD" "$CAST"
agg --theme github-dark --fps-cap 20 "$CAST" "$OUT"

printf '\nГотово: %s\n' "$OUT"
