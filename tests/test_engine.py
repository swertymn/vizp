from __future__ import annotations

import math
import time

import pytest

from vizp.audio import SampleRing
from vizp.dsp import POINTS, SPECTRUM_BANDS
from vizp.engine import VisualizerEngine


def fill_sine(ring: SampleRing, freq: float = 440.0, seconds: float = 0.05) -> None:
    count = int(ring.rate * seconds)
    ring.write_mono([math.sin(2.0 * math.pi * freq * i / ring.rate) * 0.8 for i in range(count)])


def test_engine_builds_signal_row_from_fresh_ring() -> None:
    ring = SampleRing(rate=48000, seconds=0.2)
    fill_sine(ring)
    engine = VisualizerEngine(ring, sample_rate=48000)
    snapshot = engine.tick(now=ring.last_chunk_at + 0.01)
    row = snapshot.rows[0]
    assert len(row) == POINTS
    assert any(abs(value) > 0.1 for value in row)


def test_engine_stale_or_short_ring_is_silence() -> None:
    ring = SampleRing(rate=48000, seconds=0.2)
    engine = VisualizerEngine(ring, sample_rate=48000)
    assert all(value == 0.0 for value in engine.tick(now=time.monotonic()).rows[0])

    ring.write_mono([0.9] * 10)
    assert all(value == 0.0 for value in engine.tick(now=ring.last_chunk_at + 0.01).rows[0])

    fill_sine(ring)
    assert any(abs(value) > 0.1 for value in engine.tick(now=ring.last_chunk_at + 0.01).rows[0])
    assert all(value == 0.0 for value in engine.tick(now=ring.last_chunk_at + 1.0).rows[0])


def test_engine_pause_replaces_trail_with_flat_rows() -> None:
    ring = SampleRing(rate=48000, seconds=0.2)
    fill_sine(ring)
    engine = VisualizerEngine(ring, sample_rate=48000)
    moment = ring.last_chunk_at + 0.01
    engine.tick(now=moment)
    assert any(abs(value) > 0.1 for value in engine.snapshot().rows[0])
    for _ in range(32):
        engine.tick(now=moment + 1.0)
    snapshot = engine.snapshot()
    assert all(value == 0.0 for row in snapshot.rows for value in row)


def test_engine_history_advances_each_tick() -> None:
    ring = SampleRing(rate=48000, seconds=0.2)
    fill_sine(ring)
    engine = VisualizerEngine(ring, sample_rate=48000)
    first = engine.tick(now=ring.last_chunk_at + 0.01)
    second = engine.tick(now=ring.last_chunk_at + 0.02)
    assert second.version == first.version + 1
    assert second.rows[1] == first.rows[0]


def test_engine_thread_starts_and_stops() -> None:
    ring = SampleRing(rate=48000, seconds=0.2)
    fill_sine(ring)
    engine = VisualizerEngine(ring, sample_rate=48000)
    engine.start()
    deadline = time.monotonic() + 1.0
    while engine.snapshot().version == 0 and time.monotonic() < deadline:
        time.sleep(0.01)
    engine.stop()
    assert engine.snapshot().version > 0
    assert engine.last_row_at > 0


def test_engine_smooth_keeps_recent_signal_on_pause() -> None:
    ring = SampleRing(rate=48000, seconds=0.2)
    fill_sine(ring)
    sharp = VisualizerEngine(ring, sample_rate=48000, smooth=0.0)
    soft = VisualizerEngine(ring, sample_rate=48000, smooth=1.0)
    moment = ring.last_chunk_at + 0.01
    sharp.tick(now=moment)
    soft.tick(now=moment)
    ring.write_mono([0.0] * 480)
    pause = max(ring.last_chunk_at + 0.01, moment + 1.0 / 30.0)
    sharp_row = sharp.tick(now=pause).rows[0]
    soft_row = soft.tick(now=pause).rows[0]
    assert all(value == 0.0 for value in sharp_row)
    assert any(abs(value) > 0.05 for value in soft_row)


def test_engine_smooth_keeps_recent_spectrum_on_pause() -> None:
    ring = SampleRing(rate=48000, seconds=0.2)
    fill_sine(ring)
    sharp = VisualizerEngine(ring, sample_rate=48000, smooth=0.0)
    soft = VisualizerEngine(ring, sample_rate=48000, smooth=1.0)
    moment = ring.last_chunk_at + 0.01
    sharp.tick(now=moment)
    soft.tick(now=moment)
    ring.write_mono([0.0] * 1024)
    pause = max(ring.last_chunk_at + 0.01, moment + 1.0 / 30.0)
    sharp_spectrum = sharp.tick(now=pause).spectrum[0]
    soft_spectrum = soft.tick(now=pause).spectrum[0]
    assert all(value == 0.0 for value in sharp_spectrum)
    assert max(soft_spectrum) > 0.05


def test_engine_requires_positive_history_rate() -> None:
    with pytest.raises(ValueError):
        VisualizerEngine(None, history_hz=0)


class _BrokenRing:
    rate = 48000
    count = 300

    @property
    def last_chunk_at(self) -> float:
        raise RuntimeError("boom")


def test_engine_thread_reports_processing_error() -> None:
    engine = VisualizerEngine(_BrokenRing())  # type: ignore[arg-type]
    engine.start()
    deadline = time.monotonic() + 1.0
    while engine.error is None and time.monotonic() < deadline:
        time.sleep(0.01)
    engine.stop()
    assert engine.error is not None
    assert "boom" in engine.error


def test_engine_snapshot_includes_spectrum_history() -> None:
    ring = SampleRing(rate=48000, seconds=0.2)
    fill_sine(ring)
    engine = VisualizerEngine(ring, sample_rate=48000)
    snapshot = engine.tick(now=ring.last_chunk_at + 0.01)
    assert len(snapshot.spectrum) == 32
    assert len(snapshot.spectrum[0]) == SPECTRUM_BANDS
    assert max(snapshot.spectrum[0]) > 0.3
    for _ in range(32):
        engine.tick(now=ring.last_chunk_at + 2.0)
    paused = engine.snapshot()
    assert all(value == 0.0 for row in paused.spectrum for value in row)


def test_engine_can_skip_spectrum_analysis_for_wave() -> None:
    ring = SampleRing(rate=48000, seconds=0.2)
    fill_sine(ring)
    engine = VisualizerEngine(ring, sample_rate=48000)
    moment = ring.last_chunk_at + 0.01
    engine.set_spectrum_enabled(False)
    snapshot = engine.tick(now=moment)
    assert any(abs(value) > 0.1 for value in snapshot.rows[0])
    assert all(value == 0.0 for row in snapshot.spectrum for value in row)
    engine.set_spectrum_enabled(True)
    assert max(engine.tick(now=moment + 0.01).spectrum[0]) > 0.3
