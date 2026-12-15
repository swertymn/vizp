"""Основной цикл vizp: рендер 144 Гц, история 30 Гц, чистый выход по Ctrl+C."""

from __future__ import annotations

import contextlib
import signal
import sys
import threading
import time
from dataclasses import replace

from .audio import AudioUnavailable, CaptureSource, choose_monitor
from .engine import VisualizerEngine
from .render import AnsiScreen, AsciiFrame, hue_at, next_visual_style, render_frame
from .settings import (
    KeyParser,
    RuntimeSettings,
    SettingsPanel,
    save_settings,
)
from .terminal import Terminal, TerminalError

TARGET_FPS = 144


def _install_signals(stop: threading.Event, resize: threading.Event) -> dict[int, object]:
    previous: dict[int, object] = {}
    if threading.current_thread() is not threading.main_thread():
        return previous

    def on_stop(signum, frame) -> None:
        stop.set()

    def on_resize(signum, frame) -> None:
        resize.set()

    stop_signals = [signal.SIGINT, signal.SIGTERM]
    if hasattr(signal, "SIGHUP"):
        stop_signals.append(signal.SIGHUP)
    for signum in stop_signals:
        try:
            previous[signum] = signal.getsignal(signum)
            signal.signal(signum, on_stop)
        except (ValueError, OSError):
            pass
    if hasattr(signal, "SIGWINCH"):
        try:
            previous[signal.SIGWINCH] = signal.getsignal(signal.SIGWINCH)
            signal.signal(signal.SIGWINCH, on_resize)
        except (ValueError, OSError):
            pass
    return previous


def _restore_signals(previous: dict[int, object]) -> None:
    for signum, handler in previous.items():
        with contextlib.suppress(ValueError, OSError):
            signal.signal(signum, handler)


def _apply_settings(
    engine: VisualizerEngine, screen: AnsiScreen, settings: RuntimeSettings
) -> None:
    engine.set_smooth(settings.smooth)
    engine.set_spectrum_enabled(settings.style != "wave")
    screen.fixed_rgb = settings.color_rgb
    screen.gradient = settings.gradient
    screen.force_repaint()


def _render_loop(
    source: CaptureSource,
    engine: VisualizerEngine,
    settings: RuntimeSettings,
    color_enabled: bool,
    stop: threading.Event,
    resize: threading.Event,
) -> int:
    interval = 1.0 / max(1, settings.fps)
    started = time.monotonic()
    deadline = started
    last_frame: AsciiFrame | None = None
    last_version = -1
    last_size = (0, 0)
    last_color_step: int | None = None
    panel = SettingsPanel()
    key_parser = KeyParser()
    panel_open = False
    panel_dirty = False

    with Terminal() as terminal:
        width, height = terminal.size()
        screen = AnsiScreen(
            terminal.output,
            color=color_enabled,
            fixed_rgb=settings.color_rgb,
            gradient=settings.gradient,
        )
        while not stop.is_set():
            now = time.monotonic()
            if resize.is_set():
                resize.clear()
                width, height = terminal.size()
                last_size = (0, 0)
                if panel_open:
                    panel_width, panel_height = panel.bounds(width, height, settings)
                    screen.set_overlay_rect(0, 0, panel_width, panel_height)
                    panel_dirty = True

            for key in key_parser.feed(terminal.read_keys()):
                if key == "f1":
                    panel_open = not panel_open
                    if panel_open:
                        panel_width, panel_height = panel.bounds(width, height, settings)
                        screen.set_overlay_rect(0, 0, panel_width, panel_height)
                        panel_dirty = True
                    else:
                        screen.clear_overlay_rect()
                        _apply_settings(engine, screen, settings)
                        last_frame = None
                        last_version = -1
                        last_size = (0, 0)
                        last_color_step = None
                    continue
                if key == "f2":
                    settings.switch_style(next_visual_style(settings.style))
                    save_settings(settings)
                    _apply_settings(engine, screen, settings)
                    screen.force_repaint()
                    last_frame = None
                    last_version = -1
                    last_size = (0, 0)
                    last_color_step = None
                    if panel_open:
                        panel_width, panel_height = panel.bounds(width, height, settings)
                        screen.set_overlay_rect(0, 0, panel_width, panel_height)
                        panel.select("style", settings)
                    panel_dirty = panel_open
                    continue
                if panel_open:
                    if key in ("escape", "q"):
                        panel_open = False
                        screen.clear_overlay_rect()
                        _apply_settings(engine, screen, settings)
                        last_frame = None
                        last_version = -1
                        last_size = (0, 0)
                        last_color_step = None
                    else:
                        previous = replace(settings)
                        if panel.handle(key, settings):
                            panel_dirty = True
                            if settings != previous:
                                save_settings(settings)
                                _apply_settings(engine, screen, settings)
                                panel_width, panel_height = panel.bounds(width, height, settings)
                                screen.set_overlay_rect(0, 0, panel_width, panel_height)
                                new_interval = 1.0 / max(1, settings.fps)
                                if new_interval != interval:
                                    interval = new_interval
                                    deadline = time.monotonic() + interval

            repaints_before = screen.full_repaints
            drew = False
            snapshot = engine.snapshot()
            hue = hue_at(now - started)
            color_step = 0 if settings.color_rgb is not None else int(hue * 2.0)
            needs_frame = snapshot.version != last_version or (width, height) != last_size
            if needs_frame:
                last_frame = render_frame(
                    snapshot.rows,
                    width,
                    height,
                    sensitivity_db=settings.sensitivity,
                    charset=settings.charset,
                    trail=settings.trail,
                    trail_decay=settings.trail_decay,
                    line_style=settings.line_style,
                    style=settings.style,
                    spectrum=snapshot.spectrum,
                )
                last_version = snapshot.version
                last_size = (width, height)

            if last_frame is not None and (needs_frame or color_step != last_color_step):
                try:
                    screen.draw(last_frame, hue)
                except (BrokenPipeError, OSError):
                    return 0
                last_color_step = color_step
                drew = True

            if panel_open and (panel_dirty or (drew and screen.full_repaints != repaints_before)):
                panel.render(terminal, settings, screen.color_sequence(hue))
                panel_dirty = False

            fatal = source.fatal_error
            if fatal:
                raise AudioUnavailable(f"системный звук: {fatal}")
            engine_error = engine.error
            if engine_error:
                raise AudioUnavailable(f"обработка сигнала: {engine_error}")

            deadline += interval
            now = time.monotonic()
            if deadline <= now:
                missed = int((now - deadline) / interval) + 1
                deadline += missed * interval
            delay = deadline - now
            if delay > 0.0:
                time.sleep(delay)
    return 0


def run_visualizer(args) -> int:
    """Запускает визуализатор в текущем терминале. Возвращает код выхода."""
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise TerminalError(
            "запуск возможен только в терминале; для headless-проверки используйте vizp --benchmark"
        )

    stop = threading.Event()
    resize = threading.Event()
    previous_signals = _install_signals(stop, resize)
    source: CaptureSource | None = None
    engine: VisualizerEngine | None = None
    try:
        monitor = choose_monitor(getattr(args, "source", None))
        if stop.is_set():
            return 0
        source = CaptureSource(monitor)
        source.start()
        if stop.is_set():
            return 0
        settings = RuntimeSettings.from_args(args)
        engine = VisualizerEngine(
            source.ring,
            sample_rate=source.ring.rate,
            smooth=settings.smooth,
        )
        engine.set_spectrum_enabled(settings.style != "wave")
        engine.start()
        return _render_loop(
            source,
            engine,
            settings,
            color_enabled=not bool(getattr(args, "no_color", False)),
            stop=stop,
            resize=resize,
        )
    finally:
        if engine is not None:
            engine.stop()
        if source is not None:
            source.stop()
        _restore_signals(previous_signals)
