from __future__ import annotations

import gc
import math

from vizp.bench import _free_running, _paced, _rss_kb
from vizp.dsp import HANN, HISTORY_ROWS, POINTS, HistoryBuffer
from vizp.render import AnsiScreen, render_frame


def test_benchmark_free_running_capacity() -> None:
    result = _free_running(80, 24, 144, color=False)
    assert result["fps"] > 144
    assert result["mean_ms"] < 1000 / 144
    assert result["bytes"] > 0


def test_benchmark_paced_short() -> None:
    result = _paced(0.5, 80, 24, 144, color=False)
    assert result["ticks"] >= 70
    assert 0.45 <= result["elapsed"] <= 1.5
    assert result["fps"] > 100
    assert result["interval_mean"] > 0


def test_long_render_does_not_grow_memory() -> None:
    history = HistoryBuffer(HISTORY_ROWS)
    screen = AnsiScreen(_Sink(), color=False)
    row = [0.5 * math.sin(i / 4.0) * HANN[i] for i in range(POINTS)]
    history.push(row)
    for _ in range(50):
        history.push(row)
    gc.collect()
    baseline = _rss_kb()
    for _ in range(1500):
        frame = render_frame(history.snapshot().rows, 100, 30)
        screen.draw(frame, 0.0)
    gc.collect()
    current = _rss_kb()
    assert current - baseline < 4 * 1024


def test_long_output_is_stable_size() -> None:
    sink = _CountingSink()
    screen = AnsiScreen(sink, color=False)
    frame = render_frame([[0.0] * POINTS] * HISTORY_ROWS, 80, 24)
    screen.draw(frame, 0.0)
    first = sink.total
    for _ in range(100):
        screen.draw(frame, 0.0)
    assert sink.total == first


class _Sink:
    def write(self, data: bytes) -> None:
        pass

    def flush(self) -> None:
        pass


class _CountingSink(_Sink):
    def __init__(self) -> None:
        self.total = 0

    def write(self, data: bytes) -> None:
        self.total += len(data)
