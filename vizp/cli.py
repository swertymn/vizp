"""Командная строка vizp."""

from __future__ import annotations

import argparse
import math
import os
import sys

from . import __version__
from .app import TARGET_FPS, run_visualizer
from .audio import (
    AudioUnavailable,
    get_default_sink,
    list_monitors,
)
from .bench import run_benchmark
from .render import (
    DEFAULT_TRAIL,
    GRADIENTS,
    LINE_STYLES,
    MAX_TRAIL,
    TRAIL_DECAY_DEFAULT,
    VISUAL_STYLES,
    parse_color,
)
from .settings import (
    SENSITIVITY_MAX,
    SENSITIVITY_MIN,
    apply_saved_settings,
    explicit_options,
    load_settings,
)
from .terminal import TerminalError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vizp",
        description="Терминальный визуализатор системного звука (PipeWire/PulseAudio).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Команды:
  vizp
  vizp --list-sources
  vizp --source alsa_output.pci-0000_00_1b.0.analog-stereo.monitor
  vizp --color cyan
  vizp --color '#ff7a00' --trail 24
  vizp --color 190
  vizp --gradient vertical
  vizp --gradient horizontal-mirror
  vizp --sensitivity 6
  vizp --sensitivity -3
  vizp --smooth 0.8
  vizp --trail 24 --trail-decay 0.7
  vizp --color cyan --smooth 0.6 --trail 20
  vizp --line thin
  vizp --style bars
  vizp --ascii --fps 60
  vizp --benchmark --seconds 60

F1 во время работы открывает настройки в программе
(English / Русский). F2 переключает стиль визуализации:
wave, bars, radial, dots, waterfall. В самой визуализации
подсказки нет. Изменения сохраняются в
$XDG_CONFIG_HOME/vizp/settings.json (по умолчанию
~/.config/vizp/settings.json; путь можно задать через
VIZP_CONFIG); явные CLI-параметры важнее.

Цвет: auto (hue-цикл), имя (red, green, blue, yellow, cyan, magenta,
white, orange, purple, pink, teal, lime, gray), #RRGGBB, R,G,B
или оттенок 0..360. Выход: Ctrl+C.
""",
    )
    parser.add_argument(
        "--source",
        metavar="NAME",
        help="monitor-источник; по умолчанию монитор sink по умолчанию",
    )
    parser.add_argument(
        "--list-sources",
        action="store_true",
        help="показать доступные monitor-источники и выйти",
    )
    parser.add_argument(
        "--fps",
        type=int,
        default=TARGET_FPS,
        metavar="N",
        help=f"целевая частота рендеринга (по умолчанию {TARGET_FPS})",
    )
    color_group = parser.add_mutually_exclusive_group()
    color_group.add_argument(
        "--color",
        metavar="COLOR",
        default="auto",
        help="цвет: auto, имя, #RRGGBB, R,G,B или оттенок 0..360",
    )
    color_group.add_argument(
        "--no-color",
        action="store_true",
        help="только символы, без ANSI-цвета",
    )
    parser.add_argument(
        "--ascii",
        action="store_true",
        help="только ASCII вместо блоков разной плотности",
    )
    parser.add_argument(
        "--line",
        choices=LINE_STYLES,
        default="full",
        metavar="STYLE",
        help="стиль текущей линии: full (█) или thin (▀/▄, только для blocks)",
    )
    parser.add_argument(
        "--style",
        choices=VISUAL_STYLES,
        default="wave",
        metavar="STYLE",
        help="визуализация: wave, bars, radial, dots, waterfall (F2 переключает)",
    )
    parser.add_argument(
        "--trail",
        type=int,
        default=DEFAULT_TRAIL,
        metavar="N",
        help=f"сколько следов показывать, 0..{MAX_TRAIL} (по умолчанию {DEFAULT_TRAIL})",
    )
    parser.add_argument(
        "--gradient",
        choices=GRADIENTS,
        default="none",
        metavar="MODE",
        help="градиент: none, vertical, vertical-mirror, horizontal, horizontal-mirror",
    )
    parser.add_argument(
        "--sensitivity",
        type=float,
        default=0.0,
        metavar="DB",
        help=f"чувствительность в дБ, {SENSITIVITY_MIN:g}..{SENSITIVITY_MAX:g} (по умолчанию 0)",
    )
    parser.add_argument(
        "--smooth",
        type=float,
        default=0.0,
        metavar="VALUE",
        help="сглаживание 0..1 (по умолчанию 0 — выключено)",
    )
    parser.add_argument(
        "--trail-decay",
        type=float,
        default=TRAIL_DECAY_DEFAULT,
        metavar="VALUE",
        help=f"затухание следов 0..1 (по умолчанию {TRAIL_DECAY_DEFAULT:g})",
    )
    parser.add_argument(
        "--benchmark",
        action="store_true",
        help="headless-бенчмарк рендерера (без аудио и терминала)",
    )
    parser.add_argument(
        "--seconds",
        type=float,
        default=10.0,
        metavar="SEC",
        help="длительность headless-бенчмарка (по умолчанию 10)",
    )
    parser.add_argument(
        "--width",
        type=int,
        default=160,
        help="ширина кадра для бенчмарка (по умолчанию 160)",
    )
    parser.add_argument(
        "--height",
        type=int,
        default=48,
        help="высота кадра для бенчмарка (по умолчанию 48)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"vizp {__version__}",
    )
    return parser


def _list_sources() -> int:
    monitors = list_monitors()
    if not monitors:
        print(
            "vizp: monitor-источники PipeWire/PulseAudio не найдены. "
            "Укажите источник вручную: vizp --source NAME",
            file=sys.stderr,
        )
        return 1
    default_sink = get_default_sink()
    preferred = f"{default_sink}.monitor" if default_sink else None
    for monitor in monitors:
        marker = "*" if monitor.name == preferred else " "
        state = f" [{monitor.state}]" if monitor.state else ""
        print(f"{marker} {monitor.name}{state}")
    print("Запуск: vizp --source <имя>")
    return 0


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    args = parser.parse_args(raw_argv)
    apply_saved_settings(args, load_settings(), explicit_options(raw_argv))
    if args.fps < 1 or args.fps > 1000:
        parser.error("--fps должен быть в диапазоне 1..1000")
    if args.trail < 0 or args.trail > MAX_TRAIL:
        parser.error(f"--trail должен быть в диапазоне 0..{MAX_TRAIL}")
    if (
        not math.isfinite(args.sensitivity)
        or not SENSITIVITY_MIN <= args.sensitivity <= SENSITIVITY_MAX
    ):
        parser.error(
            f"--sensitivity должен быть в диапазоне {SENSITIVITY_MIN:g}..{SENSITIVITY_MAX:g} дБ"
        )
    if not math.isfinite(args.smooth) or not 0.0 <= args.smooth <= 1.0:
        parser.error("--smooth должен быть в диапазоне 0..1")
    if not math.isfinite(args.trail_decay) or not 0.0 <= args.trail_decay <= 1.0:
        parser.error("--trail-decay должен быть в диапазоне 0..1")
    try:
        args.color_rgb = parse_color(args.color)
    except ValueError as error:
        parser.error(str(error))
    if args.benchmark:
        if args.seconds <= 0 or args.width < 1 or args.height < 1:
            parser.error("--seconds, --width и --height должны быть положительными")
        try:
            return run_benchmark(args)
        except KeyboardInterrupt:
            return 130
        except Exception as error:
            if os.environ.get("VIZP_DEBUG"):
                raise
            print(f"vizp: ошибка бенчмарка: {error}", file=sys.stderr)
            return 1

    try:
        if args.list_sources:
            return _list_sources()
        return run_visualizer(args)
    except (AudioUnavailable, TerminalError) as error:
        print(f"vizp: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        return 0
    except Exception as error:
        if os.environ.get("VIZP_DEBUG"):
            raise
        print(f"vizp: непредвиденная ошибка: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
