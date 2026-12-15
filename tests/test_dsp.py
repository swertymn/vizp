from __future__ import annotations

import itertools
import math
import random

import pytest

from vizp.dsp import (
    HANN,
    HISTORY_ROWS,
    POINTS,
    SILENCE_PEAK,
    SPECTRUM_BANDS,
    SPECTRUM_FFT_SIZE,
    FrameBuilder,
    HistoryBuffer,
    RowSmoother,
    SpectrumAnalyzer,
    sensitivity_gain,
)


def sine_window(freq: float, rate: int = 48000, amplitude: float = 0.9) -> list[float]:
    builder = FrameBuilder(rate)
    return [
        math.sin(2.0 * math.pi * freq * i / rate) * amplitude for i in range(builder.window_len)
    ]


def zero_crossings(values: list[float]) -> int:
    return sum(1 for a, b in itertools.pairwise(values) if (a < 0.0) != (b < 0.0))


def test_hann_window_matches_original_formula() -> None:
    assert len(HANN) == POINTS
    assert HANN[0] == pytest.approx(0.0, abs=1e-12)
    assert HANN[25] == pytest.approx(1.0)
    assert HANN[49] == pytest.approx(0.00394, abs=1e-5)
    assert HANN[12] == pytest.approx(0.5 - 0.5 * math.cos(2.0 * math.pi * 12 / 50))


def test_frame_builder_exact_golden_formula() -> None:
    rate = 48000
    builder = FrameBuilder(rate)
    samples = [math.sin(2.0 * math.pi * 1000.0 * i / rate) * 0.7 for i in range(builder.window_len)]
    row = builder.build(samples)
    assert len(row) == POINTS
    step = (builder.window_len - 1) / (POINTS - 1)
    for i in range(POINTS):
        expected = samples[int(i * step)] * HANN[i]
        assert row[i] == pytest.approx(expected, abs=1e-12)


def test_frame_builder_uses_last_window_not_old_samples() -> None:
    builder = FrameBuilder(8000)
    old = [1.0] * builder.window_len
    fresh = [0.0] * builder.window_len
    row = builder.build(old + fresh)
    assert row == [0.0] * POINTS


def test_silence_and_threshold() -> None:
    builder = FrameBuilder(48000)
    assert builder.build([0.0] * builder.window_len) == [0.0] * POINTS
    quiet = [SILENCE_PEAK * 0.99] * builder.window_len
    assert builder.build(quiet) == [0.0] * POINTS
    loud = [SILENCE_PEAK * 1.01] * builder.window_len
    assert any(value != 0.0 for value in builder.build(loud))


def test_short_and_empty_windows_are_silence() -> None:
    builder = FrameBuilder(48000)
    assert builder.build([]) == [0.0] * POINTS
    assert builder.build([0.5] * (builder.window_len - 1)) == [0.0] * POINTS
    assert builder.build(None) == [0.0] * POINTS


def test_invalid_values_do_not_crash() -> None:
    builder = FrameBuilder(48000)
    broken = [float("nan")] * builder.window_len
    assert builder.build(broken) == [0.0] * POINTS
    mixed = [float("inf")] + [0.5] * (builder.window_len - 1)
    assert builder.build(mixed) == [0.0] * POINTS
    strings = ["x"] * builder.window_len
    assert builder.build(strings) == [0.0] * POINTS


def test_sample_rate_adapts_window_length() -> None:
    assert FrameBuilder(44100).window_len == 275
    assert FrameBuilder(48000).window_len == 300
    builder = FrameBuilder(44100)
    samples = [math.sin(2.0 * math.pi * 440.0 * i / 44100) for i in range(builder.window_len)]
    assert any(value != 0.0 for value in builder.build(samples))


def test_invalid_sample_rate() -> None:
    for rate in (0, -1, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            FrameBuilder(rate)  # type: ignore[arg-type]


def test_sensitivity_gain() -> None:
    assert sensitivity_gain(0) == pytest.approx(1.0)
    assert sensitivity_gain(5) == pytest.approx(1.7783, abs=1e-4)
    assert sensitivity_gain(-5) == pytest.approx(0.5623, abs=1e-4)
    assert sensitivity_gain(float("nan")) == pytest.approx(1.0)


def test_low_frequency_is_wide_arch() -> None:
    builder = FrameBuilder(48000)
    row = builder.build(sine_window(80.0))
    assert zero_crossings(row) <= 2
    peak = max(range(POINTS), key=lambda i: abs(row[i]))
    assert 15 <= peak <= 35


def test_audio_band_preserves_shape() -> None:
    builder = FrameBuilder(48000)
    low = builder.build(sine_window(80.0))
    mid = builder.build(sine_window(1000.0))
    high = builder.build(sine_window(5000.0))
    assert zero_crossings(low) < zero_crossings(mid) < zero_crossings(high)
    assert zero_crossings(mid) >= 8
    assert zero_crossings(high) >= 30


def test_amplitude_and_peaks() -> None:
    builder = FrameBuilder(48000)
    row = builder.build(sine_window(1000.0, amplitude=1.0))
    assert max(abs(value) for value in row) > 0.9
    quiet = builder.build(sine_window(1000.0, amplitude=0.004))
    assert max(abs(value) for value in quiet) < 0.005


def test_history_ring_order_and_wrap() -> None:
    history = HistoryBuffer()
    rows = [[float(i)] * POINTS for i in range(HISTORY_ROWS + 5)]
    for row in rows:
        history.push(row)
    snapshot = history.snapshot()
    assert len(snapshot.rows) == HISTORY_ROWS
    assert all(value == 36.0 for value in snapshot.rows[0])
    assert all(value == 35.0 for value in snapshot.rows[1])
    assert all(value == 5.0 for value in snapshot.rows[31])


def test_history_snapshot_is_immutable() -> None:
    history = HistoryBuffer()
    history.push([1.0] * POINTS)
    old = history.snapshot()
    history.push([2.0] * POINTS)
    assert all(value == 1.0 for value in old.rows[0])
    assert all(value == 2.0 for value in history.snapshot().rows[0])


def test_pause_does_not_shrink_or_clear_history_immediately() -> None:
    history = HistoryBuffer()
    signal_row = [0.5] * POINTS
    history.push(signal_row)
    for _ in range(HISTORY_ROWS - 1):
        history.push([0.0] * POINTS)
    snapshot = history.snapshot()
    assert all(value == 0.5 for value in snapshot.rows[31])
    assert all(value == 0.0 for value in snapshot.rows[0])
    history.push([0.0] * POINTS)
    assert all(value == 0.0 for value in history.snapshot().rows[31])


def test_history_reset_and_versions() -> None:
    history = HistoryBuffer()
    history.push([1.0] * POINTS)
    version = history.version
    history.reset()
    assert history.version > version
    assert all(value == 0.0 for row in history.snapshot().rows for value in row)


def test_history_rejects_wrong_length() -> None:
    history = HistoryBuffer()
    with pytest.raises(ValueError):
        history.push([0.0] * (POINTS - 1))


def test_row_smoother_zero_is_passthrough() -> None:
    smoother = RowSmoother(0.0)
    row = [0.1 * i for i in range(POINTS)]
    assert smoother.apply(row, 1.0 / 30.0) == row


def test_row_smoother_reduces_step() -> None:
    smoother = RowSmoother(1.0)
    assert smoother.apply([1.0] * POINTS, 0.0) == [1.0] * POINTS
    row = smoother.apply([0.0] * POINTS, 1.0 / 30.0)
    assert all(0.0 < value < 1.0 for value in row)
    assert row[0] == pytest.approx(math.exp(-(1.0 / 30.0) / smoother.tau), abs=0.01)


def test_row_smoother_is_time_based() -> None:
    one = RowSmoother(1.0)
    two = RowSmoother(1.0)
    one.apply([1.0] * POINTS, 0.0)
    two.apply([1.0] * POINTS, 0.0)
    one.apply([0.0] * POINTS, 1.0 / 144.0)
    one.apply([0.0] * POINTS, 1.0 / 144.0)
    two.apply([0.0] * POINTS, 1.0 / 72.0)
    assert one.apply([0.0] * POINTS, 0.0) == pytest.approx(two.apply([0.0] * POINTS, 0.0), abs=0.01)


@pytest.mark.parametrize("value", [-0.1, 1.1, float("nan"), float("inf"), "x"])
def test_row_smoother_validates_input(value) -> None:
    with pytest.raises(ValueError):
        RowSmoother(value)


def test_spectrum_analyzer_silence_is_zero() -> None:
    analyzer = SpectrumAnalyzer(48000)
    assert analyzer.analyze([0.0] * SPECTRUM_FFT_SIZE) == [0.0] * SPECTRUM_BANDS


def test_spectrum_analyzer_keeps_high_bands_visible_for_broadband_noise() -> None:
    analyzer = SpectrumAnalyzer(48000)
    rng = random.Random(1)
    samples = [rng.uniform(-0.5, 0.5) for _ in range(SPECTRUM_FFT_SIZE)]
    levels = analyzer.analyze(samples)
    high = levels[SPECTRUM_BANDS // 2 :]
    assert min(high) > 0.3
    assert sum(high) / len(high) > 0.4


def test_spectrum_analyzer_finds_tone_band() -> None:
    analyzer = SpectrumAnalyzer(48000)
    low = analyzer.analyze(
        [math.sin(2.0 * math.pi * 110.0 * i / 48000) * 0.5 for i in range(SPECTRUM_FFT_SIZE)]
    )
    mid = analyzer.analyze(
        [math.sin(2.0 * math.pi * 440.0 * i / 48000) * 0.5 for i in range(SPECTRUM_FFT_SIZE)]
    )
    high = analyzer.analyze(
        [math.sin(2.0 * math.pi * 4000.0 * i / 48000) * 0.5 for i in range(SPECTRUM_FFT_SIZE)]
    )
    assert len(low) == len(mid) == len(high) == SPECTRUM_BANDS
    low_band = max(range(SPECTRUM_BANDS), key=low.__getitem__)
    mid_band = max(range(SPECTRUM_BANDS), key=mid.__getitem__)
    high_band = max(range(SPECTRUM_BANDS), key=high.__getitem__)
    assert low_band < mid_band < high_band
    assert max(low) > 0.5
    quiet = analyzer.analyze(
        [math.sin(2.0 * math.pi * 440.0 * i / 48000) * 0.02 for i in range(SPECTRUM_FFT_SIZE)]
    )
    assert max(quiet) < max(mid)
