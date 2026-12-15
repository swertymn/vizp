"""Headless-бенчмарк рендерера: 144 FPS, равномерность, память, деградация."""

from __future__ import annotations

import gc
import math
import os
import statistics
import time

from .dsp import HANN, HISTORY_ROWS, POINTS, SPECTRUM_BANDS, HistoryBuffer, RowSmoother
from .render import (
    DEFAULT_TRAIL,
    TRAIL_DECAY_DEFAULT,
    AnsiScreen,
    hue_at,
    render_frame,
)

TARGET_FPS = 144
CAPACITY_FRAMES = 720


class NullSink:
    """Принимает ANSI-байты, не выводя их в терминал."""

    def __init__(self) -> None:
        self.total = 0

    def write(self, data: bytes) -> None:
        self.total += len(data)

    def flush(self) -> None:
        pass


def _synthetic_row(t: float) -> list[float]:
    phase = 2.0 * math.pi * t
    row = [0.0] * POINTS
    for i in range(POINTS):
        x = i / (POINTS - 1)
        value = (
            0.55 * math.sin(2.0 * math.pi * (1.35 + 0.3 * math.sin(t * 0.27)) * x + phase * 1.7)
            + 0.22 * math.sin(2.0 * math.pi * (6.0 + 1.5 * math.sin(t * 0.11)) * x - phase * 3.1)
            + 0.10 * math.sin(2.0 * math.pi * 17.0 * x + phase * 5.0)
        )
        row[i] = value * HANN[i] * (0.7 + 0.3 * math.sin(t * 0.31))
    return row


def _synthetic_spectrum(t: float) -> list[float]:
    values: list[float] = []
    for band in range(SPECTRUM_BANDS):
        x = band / (SPECTRUM_BANDS - 1)
        value = 0.55 * (0.5 + 0.5 * math.sin(2.0 * math.pi * (1.5 * x + t * 0.33))) + 0.25 * (
            0.5 + 0.5 * math.sin(2.0 * math.pi * (5.0 * x - t * 0.7))
        )
        values.append(max(0.0, min(1.0, value)))
    return values


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * fraction)))
    return ordered[index]


def _rss_kb() -> int:
    try:
        with open("/proc/self/statm", encoding="ascii") as handle:
            pages = int(handle.read().split()[1])
        return pages * os.sysconf("SC_PAGE_SIZE") // 1024
    except (OSError, ValueError, IndexError):
        return 0


def _free_running(
    width: int,
    height: int,
    fps: int,
    color: bool,
    charset: str = "blocks",
    trail: int = DEFAULT_TRAIL,
    fixed_rgb: tuple[int, int, int] | None = None,
    trail_decay: float = TRAIL_DECAY_DEFAULT,
    sensitivity_db: float = 0.0,
    smooth: float = 0.0,
    gradient: str = "none",
    line_style: str = "full",
    style: str = "wave",
) -> dict[str, float]:
    history = HistoryBuffer(HISTORY_ROWS)
    spectrum_history = HistoryBuffer(HISTORY_ROWS, SPECTRUM_BANDS)
    smoother = RowSmoother(smooth)
    sink = NullSink()
    screen = AnsiScreen(sink, color=color, fixed_rgb=fixed_rgb, gradient=gradient)
    durations: list[float] = []
    t = 0.0
    before = _rss_kb()
    for _ in range(CAPACITY_FRAMES):
        row = smoother.apply(_synthetic_row(t), 1.0 / fps)
        history.push(row)
        spectrum_history.push(_synthetic_spectrum(t))
        started = time.perf_counter()
        frame = render_frame(
            history.snapshot().rows,
            width,
            height,
            sensitivity_db=sensitivity_db,
            charset=charset,
            trail=trail,
            trail_decay=trail_decay,
            line_style=line_style,
            style=style,
            spectrum=spectrum_history.snapshot().rows,
        )
        screen.draw(frame, hue_at(t))
        durations.append(time.perf_counter() - started)
        t += 1.0 / fps
    elapsed = sum(durations)
    after = _rss_kb()
    return {
        "fps": len(durations) / elapsed if elapsed > 0 else 0.0,
        "mean_ms": statistics.fmean(durations) * 1000.0,
        "p99_ms": _percentile(durations, 0.99) * 1000.0,
        "max_ms": max(durations) * 1000.0,
        "bytes": float(sink.total),
        "rss_delta_kb": float(after - before),
    }


def _paced(
    seconds: float,
    width: int,
    height: int,
    fps: int,
    color: bool,
    charset: str = "blocks",
    trail: int = DEFAULT_TRAIL,
    fixed_rgb: tuple[int, int, int] | None = None,
    trail_decay: float = TRAIL_DECAY_DEFAULT,
    sensitivity_db: float = 0.0,
    smooth: float = 0.0,
    gradient: str = "none",
    line_style: str = "full",
    style: str = "wave",
) -> dict[str, object]:
    period = 1.0 / fps
    frames = max(2, int(seconds * fps))
    history = HistoryBuffer(HISTORY_ROWS)
    spectrum_history = HistoryBuffer(HISTORY_ROWS, SPECTRUM_BANDS)
    smoother = RowSmoother(smooth)
    sink = NullSink()
    screen = AnsiScreen(sink, color=color, fixed_rgb=fixed_rgb, gradient=gradient)
    started = time.monotonic()
    next_at = started
    tick_times: list[float] = []
    render_times: list[float] = []
    tick = 0
    t = 0.0
    before_rss = _rss_kb()
    while tick < frames:
        now = time.monotonic()
        if now < next_at:
            time.sleep(next_at - now)
        actual = time.monotonic()
        tick_times.append(actual)
        row = smoother.apply(_synthetic_row(t), period)
        history.push(row)
        spectrum_history.push(_synthetic_spectrum(t))
        before = time.perf_counter()
        frame = render_frame(
            history.snapshot().rows,
            width,
            height,
            sensitivity_db=sensitivity_db,
            charset=charset,
            trail=trail,
            trail_decay=trail_decay,
            line_style=line_style,
            style=style,
            spectrum=spectrum_history.snapshot().rows,
        )
        screen.draw(frame, hue_at(t))
        render_times.append(time.perf_counter() - before)
        tick += 1
        t += period
        next_at += period
        if time.monotonic() - next_at > period * 2.0:
            next_at = time.monotonic() + period

    elapsed = tick_times[-1] - tick_times[0] if len(tick_times) > 1 else 0.0
    intervals = [(tick_times[i] - tick_times[i - 1]) * 1000.0 for i in range(1, len(tick_times))]
    quarter = max(1, len(render_times) // 4)
    first_render = statistics.fmean(render_times[:quarter])
    last_render = statistics.fmean(render_times[-quarter:])
    after_rss = _rss_kb()
    return {
        "ticks": len(tick_times),
        "elapsed": elapsed,
        "fps": (len(tick_times) - 1) / elapsed if elapsed > 0 else 0.0,
        "interval_mean": statistics.fmean(intervals) if intervals else 0.0,
        "interval_p99": _percentile(intervals, 0.99),
        "interval_max": max(intervals) if intervals else 0.0,
        "render_mean": statistics.fmean(render_times) * 1000.0,
        "render_p99": _percentile(render_times, 0.99) * 1000.0,
        "render_max": max(render_times) * 1000.0,
        "bytes": sink.total,
        "rss_delta_kb": after_rss - before_rss,
        "degradation": (last_render / first_render) if first_render > 0 else 1.0,
        "first_fps": quarter / (tick_times[quarter] - tick_times[0])
        if quarter < len(tick_times) and tick_times[quarter] > tick_times[0]
        else 0.0,
        "last_fps": quarter / (tick_times[-1] - tick_times[-1 - quarter])
        if quarter < len(tick_times) and tick_times[-1] > tick_times[-1 - quarter]
        else 0.0,
    }


def run_benchmark(args) -> int:
    seconds = max(1.0, float(getattr(args, "seconds", 10.0)))
    width = max(1, int(getattr(args, "width", 160)))
    height = max(1, int(getattr(args, "height", 48)))
    fps = max(1, int(getattr(args, "fps", TARGET_FPS)))
    color = not bool(getattr(args, "no_color", False))
    charset = "ascii" if bool(getattr(args, "ascii", False)) else "blocks"
    trail = max(0, min(31, int(getattr(args, "trail", DEFAULT_TRAIL))))
    fixed_rgb = getattr(args, "color_rgb", None)
    trail_decay = float(getattr(args, "trail_decay", TRAIL_DECAY_DEFAULT))
    sensitivity_db = float(getattr(args, "sensitivity", 0.0))
    smooth = float(getattr(args, "smooth", 0.0))
    gradient = str(getattr(args, "gradient", "none") or "none")
    line_style = str(getattr(args, "line", "full") or "full")
    style = str(getattr(args, "style", "wave") or "wave")

    gc.collect()
    free = _free_running(
        width,
        height,
        fps,
        color,
        charset,
        trail,
        fixed_rgb,
        trail_decay,
        sensitivity_db,
        smooth,
        gradient,
        line_style,
        style,
    )
    paced = _paced(
        seconds,
        width,
        height,
        fps,
        color,
        charset,
        trail,
        fixed_rgb,
        trail_decay,
        sensitivity_db,
        smooth,
        gradient,
        line_style,
        style,
    )
    budget_ms = 1000.0 / fps
    target_fps = fps
    fps_ok = paced["fps"] >= target_fps * 0.90
    render_ok = free["mean_ms"] < budget_ms and paced["render_mean"] < budget_ms
    jitter_ok = paced["interval_p99"] <= budget_ms * 3.0
    memory_ok = paced["rss_delta_kb"] < 16 * 1024
    stable_ok = seconds < 3.0 or paced["degradation"] < 3.0
    ok = fps_ok and render_ok and jitter_ok and memory_ok and stable_ok

    print("vizp: headless benchmark")
    print(
        f"  кадр: {width}x{height}, символы: {charset}, следов: {trail}, "
        f"цвет: {getattr(args, 'color', 'auto')}, "
        f"чувствительность: {sensitivity_db:g} дБ, smooth: {smooth:g}, "
        f"trail-decay: {trail_decay:g}, градиент: {gradient}, "
        f"линия: {line_style}, стиль: {style}, "
        f"цель: {fps} FPS, длительность: {seconds:.1f} с"
    )
    print(
        f"  интервалы: среднее {paced['interval_mean']:.3f} мс, "
        f"p99 {paced['interval_p99']:.3f} мс, макс {paced['interval_max']:.3f} мс"
    )
    print(
        f"  рендер: среднее {paced['render_mean']:.3f} мс, "
        f"p99 {paced['render_p99']:.3f} мс, макс {paced['render_max']:.3f} мс "
        f"(бюджет {budget_ms:.3f} мс)"
    )
    print(
        f"  фактические кадры: {paced['ticks']} за {paced['elapsed']:.3f} с, {paced['fps']:.2f} FPS"
    )
    print(
        f"  стабильность: начало {paced['first_fps']:.1f} FPS, "
        f"конец {paced['last_fps']:.1f} FPS, "
        f"деградация рендера x{paced['degradation']:.2f}"
    )
    print(
        f"  буфер без ожидания: {free['fps']:.1f} FPS, "
        f"рендер {free['mean_ms']:.3f}/{free['p99_ms']:.3f} мс (среднее/p99)"
    )
    print(
        f"  вывод: {paced['bytes'] / (1024 * 1024):.2f} МБ, "
        f"память: {paced['rss_delta_kb'] / 1024:+.2f} МБ"
    )
    checks = [
        (f"{fps} FPS", fps_ok),
        ("бюджет рендера", render_ok),
        ("равномерность", jitter_ok),
        ("память", memory_ok),
        ("без деградации", stable_ok),
    ]
    print(
        "  проверки: " + ", ".join(f"{name}: {'OK' if value else 'FAIL'}" for name, value in checks)
    )
    print("ИТОГ: " + ("OK" if ok else "FAIL"))
    return 0 if ok else 1
