"""Аудиосигнал и история визуализатора.

Модуль повторяет математику оригинального эффекта PSP:
окно 6.25 мс -> 50 равноотстоящих отсчётов -> окно Ханна -> строка.
История — кольцевой буфер из 32 неизменяемых снимков.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

HISTORY_ROWS = 32
POINTS = 50
WINDOW_SECONDS = 0.00625
SILENCE_PEAK = 0.003
MAX_SMOOTH_TAU = 0.08

# Окно Ханна с знаменателем 50, как в оригинале. Считается один раз.
HANN = tuple(0.5 - 0.5 * math.cos(2.0 * math.pi * i / POINTS) for i in range(POINTS))


def sensitivity_gain(db: float) -> float:
    """Множитель амплитуды для чувствительности в дБ."""
    try:
        value = float(db)
    except (TypeError, ValueError):
        value = 0.0
    if not math.isfinite(value):
        value = 0.0
    return 10.0 ** (value / 20.0)


class RowSmoother:
    """Экспоненциальное сглаживание строки 50 значений.

    Коэффициент зависит от реального dt, поэтому результат не зависит от
    частоты кадров рендера. При smooth=0 возвращает вход без изменений.
    """

    def __init__(self, smooth: float = 0.0, max_tau: float = MAX_SMOOTH_TAU) -> None:
        if not math.isfinite(max_tau) or max_tau <= 0.0:
            raise ValueError("max_tau должен быть положительным")
        self._max_tau = max_tau
        self.smooth = 0.0
        self.tau = 0.0
        self.set_smooth(smooth)
        self._row: list[float] | None = None

    def set_smooth(self, smooth: float) -> None:
        try:
            value = float(smooth)
        except (TypeError, ValueError):
            raise ValueError("smooth должен быть числом 0..1") from None
        if not math.isfinite(value) or not 0.0 <= value <= 1.0:
            raise ValueError("smooth должен быть в диапазоне 0..1")
        self.smooth = value
        self.tau = value * self._max_tau

    def reset(self) -> None:
        self._row = None

    def apply(self, row: Sequence[float], dt: float) -> list[float]:
        values: list[float] = []
        for value in row:
            try:
                number = float(value)
            except (TypeError, ValueError):
                number = 0.0
            values.append(number if math.isfinite(number) else 0.0)

        if self.tau <= 0.0:
            self._row = values
            return list(values)

        if self._row is None or len(self._row) != len(values):
            self._row = list(values)
            return list(values)

        try:
            step = float(dt)
        except (TypeError, ValueError):
            step = 0.0
        if not math.isfinite(step) or step < 0.0:
            step = 0.0
        alpha = 1.0 - math.exp(-step / self.tau)
        current = self._row
        for i, value in enumerate(values):
            current[i] += (value - current[i]) * alpha
        return list(current)


class FrameBuilder:
    """Строит строку из 50 чисел из последних 6.25 мс сигнала."""

    def __init__(self, sample_rate: int = 48000) -> None:
        if (
            isinstance(sample_rate, bool)
            or not isinstance(sample_rate, (int, float))
            or not math.isfinite(sample_rate)
            or sample_rate <= 0
        ):
            raise ValueError("sample_rate должен быть положительным числом")
        self.sample_rate = int(sample_rate)
        self.window_len = max(POINTS, int(WINDOW_SECONDS * self.sample_rate))

    def build(self, window: Sequence[float]) -> list[float]:
        """Возвращает 50 значений, уже умноженных на окно Ханна."""
        zeros = [0.0] * POINTS
        if window is None:
            return zeros
        try:
            length = len(window)
        except TypeError:
            return zeros
        if length < self.window_len:
            return zeros

        start = length - self.window_len
        peak = 0.0
        values: list[float] = []
        for i in range(self.window_len):
            try:
                value = float(window[start + i])
            except (TypeError, ValueError):
                return zeros
            if not math.isfinite(value):
                return zeros
            values.append(value)
            magnitude = -value if value < 0.0 else value
            if magnitude > peak:
                peak = magnitude

        if peak <= SILENCE_PEAK:
            return zeros

        step = (self.window_len - 1) / (POINTS - 1)
        return [values[int(i * step)] * HANN[i] for i in range(POINTS)]


@dataclass(frozen=True)
class HistorySnapshot:
    """Неизменяемый снимок истории: возраст 0 — самая новая строка."""

    rows: tuple[tuple[float, ...], ...]
    version: int


class HistoryBuffer:
    """Кольцевой буфер 32 x 50 без сдвига и копирования строк при записи."""

    def __init__(self, rows: int = HISTORY_ROWS, points: int = POINTS) -> None:
        if rows < 1 or points < 1:
            raise ValueError("размеры истории должны быть положительными")
        self._rows = rows
        self._points = points
        self._zero = (0.0,) * points
        self._slots: list[tuple[float, ...]] = [self._zero] * rows
        self._head = 0
        self._version = 0
        self._snapshot = self._make_snapshot()

    def push(self, row: Sequence[float]) -> None:
        if len(row) != self._points:
            raise ValueError(f"строка должна содержать {self._points} значений")
        values: list[float] = []
        for value in row:
            try:
                number = float(value)
            except (TypeError, ValueError):
                number = 0.0
            values.append(number if math.isfinite(number) else 0.0)
        self._slots[self._head] = tuple(values)
        self._head = (self._head + 1) % self._rows
        self._version += 1
        self._snapshot = self._make_snapshot()

    def reset(self) -> None:
        self._slots = [self._zero] * self._rows
        self._head = 0
        self._version += 1
        self._snapshot = self._make_snapshot()

    def snapshot(self) -> HistorySnapshot:
        return HistorySnapshot(self._snapshot, self._version)

    @property
    def version(self) -> int:
        return self._version

    def _make_snapshot(self) -> tuple[tuple[float, ...], ...]:
        return tuple(self._slots[(self._head - 1 - age) % self._rows] for age in range(self._rows))
