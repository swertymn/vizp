"""Движок: независимый ритм записи строк истории (30 Гц по умолчанию)."""

from __future__ import annotations

import threading
import time

from .audio import STALE_SECONDS, SampleRing
from .dsp import (
    HISTORY_ROWS,
    POINTS,
    SPECTRUM_BANDS,
    FrameBuilder,
    HistoryBuffer,
    HistorySnapshot,
    RowSmoother,
    SpectrumAnalyzer,
)

HISTORY_HZ = 30.0


class VisualizerEngine:
    """Читает последние 6.25 мс из кольца и записывает строки в историю."""

    def __init__(
        self,
        ring: SampleRing | None,
        sample_rate: int = 48000,
        history_hz: float = HISTORY_HZ,
        stale_after: float = STALE_SECONDS,
        smooth: float = 0.0,
    ) -> None:
        if history_hz <= 0:
            raise ValueError("history_hz должен быть положительным")
        self._ring = ring
        self._history_hz = float(history_hz)
        self._stale_after = max(0.0, float(stale_after))
        self._builder = FrameBuilder(sample_rate)
        self._analyzer = SpectrumAnalyzer(sample_rate)
        self._history = HistoryBuffer(HISTORY_ROWS)
        self._spectrum_history = HistoryBuffer(HISTORY_ROWS, SPECTRUM_BANDS)
        self._needed_samples = max(self._builder.window_len, self._analyzer.fft_size)
        self._smoother = RowSmoother(smooth)
        self._spectrum_smoother = RowSmoother(smooth)
        self._spectrum_enabled = True
        self._last_tick_at = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._last_row_at = 0.0
        self._error: str | None = None

    def _combined_snapshot(self) -> HistorySnapshot:
        rows = self._history.snapshot().rows
        spectrum = self._spectrum_history.snapshot().rows
        return HistorySnapshot(rows, self._history.version, spectrum)

    def tick(self, now: float | None = None) -> HistorySnapshot:
        moment = time.monotonic() if now is None else float(now)
        row: list[float] | None = None
        spectrum: list[float] | None = None
        ring = self._ring
        if ring is not None:
            last_chunk = ring.last_chunk_at
            if (
                last_chunk > 0.0
                and moment - last_chunk <= self._stale_after
                and ring.count >= self._needed_samples
            ):
                samples = ring.read_last(self._needed_samples)
                row = self._builder.build(samples)
                if self._spectrum_enabled:
                    spectrum = self._analyzer.analyze(samples)
        if row is None:
            row = [0.0] * POINTS
        if spectrum is None:
            spectrum = [0.0] * SPECTRUM_BANDS
        dt = moment - self._last_tick_at if self._last_tick_at > 0.0 else 1.0 / self._history_hz
        row = self._smoother.apply(row, dt)
        spectrum = self._spectrum_smoother.apply(spectrum, dt)
        with self._lock:
            self._history.push(row)
            self._spectrum_history.push(spectrum)
            self._last_row_at = moment
            self._last_tick_at = moment
            return self._combined_snapshot()

    def snapshot(self) -> HistorySnapshot:
        with self._lock:
            return self._combined_snapshot()

    def reset(self) -> None:
        with self._lock:
            self._history.reset()
            self._spectrum_history.reset()
            self._smoother.reset()
            self._spectrum_smoother.reset()
            self._last_tick_at = 0.0

    def set_smooth(self, smooth: float) -> None:
        with self._lock:
            self._smoother.set_smooth(smooth)
            self._spectrum_smoother.set_smooth(smooth)

    def set_spectrum_enabled(self, enabled: bool) -> None:
        """Включает расчёт спектра только для спектральных стилей."""
        with self._lock:
            self._spectrum_enabled = bool(enabled)

    @property
    def builder(self) -> FrameBuilder:
        return self._builder

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        with self._lock:
            self._error = None
        self._thread = threading.Thread(target=self._run, name="vizp-engine", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        interval = 1.0 / self._history_hz
        deadline = time.monotonic()
        while not self._stop.is_set():
            now = time.monotonic()
            if now >= deadline:
                try:
                    self.tick(now)
                except Exception as error:
                    with self._lock:
                        self._error = str(error)
                    return
                deadline += interval
                if deadline < now - interval:
                    deadline = now + interval
            wait = deadline - time.monotonic()
            if wait > 0.0:
                self._stop.wait(min(wait, interval))

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=1.0)
        self._thread = None

    @property
    def last_row_at(self) -> float:
        with self._lock:
            return self._last_row_at

    @property
    def error(self) -> str | None:
        with self._lock:
            return self._error
