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
SPECTRUM_BANDS = 32
SPECTRUM_FFT_SIZE = 1024
SPECTRUM_MIN_HZ = 50.0
SPECTRUM_MAX_HZ = 16000.0
SPECTRUM_FLOOR_DB = -42.0

# Окно Ханна с знаменателем 50, как в оригинале. Считается один раз.
HANN = tuple(0.5 - 0.5 * math.cos(2.0 * math.pi * i / POINTS) for i in range(POINTS))
_FFT_CACHE: dict[
    int, tuple[tuple[int, ...], tuple[tuple[complex, ...], ...], tuple[float, ...]]
] = {}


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


def _fft_tables(
    size: int,
) -> tuple[tuple[int, ...], tuple[tuple[complex, ...], ...], tuple[float, ...]]:
    cached = _FFT_CACHE.get(size)
    if cached is not None:
        return cached
    if size < 2 or size & (size - 1):
        raise ValueError("FFT size must be a power of two")
    levels = size.bit_length() - 1
    reversal = [0] * size
    for index in range(size):
        rev = 0
        value = index
        for _ in range(levels):
            rev = (rev << 1) | (value & 1)
            value >>= 1
        reversal[index] = rev
    twiddles: list[tuple[complex, ...]] = []
    length = 2
    while length <= size:
        angle = -2.0 * math.pi / length
        step = complex(math.cos(angle), math.sin(angle))
        half = length // 2
        stage = [1.0 + 0.0j] * half
        for i in range(1, half):
            stage[i] = stage[i - 1] * step
        twiddles.append(tuple(stage))
        length <<= 1
    hann = tuple(0.5 - 0.5 * math.cos(2.0 * math.pi * i / size) for i in range(size))
    result = (tuple(reversal), tuple(twiddles), hann)
    _FFT_CACHE[size] = result
    return result


def _fft(
    values: list[float], reversal: tuple[int, ...], twiddles: tuple[tuple[complex, ...], ...]
) -> list[complex]:
    size = len(values)
    spectrum = [0j] * size
    for index, value in enumerate(values):
        spectrum[reversal[index]] = complex(value, 0.0)
    length = 2
    for stage in twiddles:
        half = length // 2
        for start in range(0, size, length):
            for offset in range(half):
                left = spectrum[start + offset]
                right = spectrum[start + offset + half] * stage[offset]
                spectrum[start + offset] = left + right
                spectrum[start + offset + half] = left - right
        length <<= 1
    return spectrum


class SpectrumAnalyzer:
    """Преобразует последние сэмплы в 32 лог-полосы 0..1 по громкости в дБ."""

    def __init__(
        self,
        sample_rate: int = 48000,
        fft_size: int = SPECTRUM_FFT_SIZE,
        bands: int = SPECTRUM_BANDS,
        floor_db: float = SPECTRUM_FLOOR_DB,
    ) -> None:
        if sample_rate <= 0 or bands < 1 or not math.isfinite(floor_db) or floor_db >= 0.0:
            raise ValueError("некорректные параметры спектроанализатора")
        self.sample_rate = int(sample_rate)
        self.fft_size = int(fft_size)
        self.bands = int(bands)
        self.floor_db = float(floor_db)
        self._reversal, self._twiddles, self._hann = _fft_tables(self.fft_size)
        self._window_sq_sum = sum(value * value for value in self._hann)
        nyquist_bin = self.fft_size // 2
        ratio = SPECTRUM_MAX_HZ / SPECTRUM_MIN_HZ
        ranges: list[tuple[int, int]] = []
        for band in range(self.bands):
            low_hz = SPECTRUM_MIN_HZ * ratio ** (band / self.bands)
            high_hz = SPECTRUM_MIN_HZ * ratio ** ((band + 1) / self.bands)
            low_bin = max(1, int(low_hz * self.fft_size / self.sample_rate))
            high_bin = max(
                low_bin + 1,
                math.ceil(high_hz * self.fft_size / self.sample_rate),
            )
            high_bin = min(nyquist_bin, max(low_bin + 1, high_bin))
            if low_bin >= high_bin:
                low_bin = max(1, nyquist_bin - 1)
                high_bin = nyquist_bin
            ranges.append((low_bin, high_bin))
        self._ranges = tuple(ranges)

    def analyze(self, samples: Sequence[float]) -> list[float]:
        """Возвращает bands значений 0..1 (тишина — 0, 0 дБ — 1)."""
        size = self.fft_size
        source = list(samples or ())
        offset = max(0, size - len(source))
        take = min(len(source), size)
        windowed = [0.0] * size
        start = len(source) - take
        for index in range(take):
            try:
                value = float(source[start + index])
            except (TypeError, ValueError):
                value = 0.0
            if math.isfinite(value):
                windowed[offset + index] = value * self._hann[offset + index]
        spectrum = _fft(windowed, self._reversal, self._twiddles)
        floor = self.floor_db
        power_scale = self.fft_size * self._window_sq_sum
        result: list[float] = []
        for low_bin, high_bin in self._ranges:
            power = 0.0
            for bin_index in range(low_bin, high_bin):
                value = spectrum[bin_index]
                power += value.real * value.real + value.imag * value.imag
            if power <= 0.0 or power_scale <= 0.0:
                result.append(0.0)
                continue
            amplitude = 2.0 * math.sqrt(power / power_scale)
            if amplitude <= 1e-9:
                result.append(0.0)
                continue
            level = (20.0 * math.log10(amplitude) - floor) / (-floor)
            result.append(max(0.0, min(1.0, level)))
        return result


@dataclass(frozen=True)
class HistorySnapshot:
    """Неизменяемый снимок истории: возраст 0 — самая новая строка."""

    rows: tuple[tuple[float, ...], ...]
    version: int
    spectrum: tuple[tuple[float, ...], ...] = ()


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
