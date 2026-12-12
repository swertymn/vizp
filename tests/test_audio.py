from __future__ import annotations

import array
import math
import struct
import sys

import pytest

from vizp import audio
from vizp.audio import (
    AudioUnavailable,
    CaptureSource,
    MonitorSource,
    SampleRing,
    build_capture_command,
    choose_monitor,
    parse_monitor_sources,
)

PACTL_OUTPUT = """\
56\talsa_output.pci-0000_03_00.1.hdmi-stereo-extra3.monitor\tPipeWire\ts32le 2ch 48000Hz\tSUSPENDED
57\talsa_output.pci-0000_00_1b.0.analog-stereo.monitor\tPipeWire\ts32le 2ch 48000Hz\tIDLE
58\talsa_input.pci-0000_00_1b.0.analog-stereo\tPipeWire\ts32le 2ch 48000Hz\tRUNNING
70\teasyeffects_sink.monitor\tPipeWire\tfloat32le 2ch 48000Hz\tSUSPENDED
71\teasyeffects_source\tPipeWire\tfloat32le 2ch 48000Hz\tRUNNING
"""


def stereo_bytes(left: list[int], right: list[int]) -> bytes:
    values: list[int] = []
    for l_value, r_value in zip(left, right, strict=False):
        values.extend((l_value, r_value))
    return struct.pack(f"<{len(values)}h", *values)


def test_parse_monitor_sources() -> None:
    monitors = parse_monitor_sources(PACTL_OUTPUT)
    assert [monitor.name for monitor in monitors] == [
        "alsa_output.pci-0000_03_00.1.hdmi-stereo-extra3.monitor",
        "alsa_output.pci-0000_00_1b.0.analog-stereo.monitor",
        "easyeffects_sink.monitor",
    ]
    assert monitors[1].id == 57
    assert monitors[1].state == "IDLE"
    assert monitors[0].driver == "PipeWire"


def test_parse_monitor_sources_space_fallback() -> None:
    monitors = parse_monitor_sources("0  test.monitor  PipeWire  s16le  IDLE\n")
    assert len(monitors) == 1
    assert monitors[0].name == "test.monitor"


def test_choose_prefers_default_sink_monitor(monkeypatch: pytest.MonkeyPatch) -> None:
    monitors = parse_monitor_sources(PACTL_OUTPUT)
    monkeypatch.setattr(audio, "list_monitors", lambda: monitors)
    monkeypatch.setattr(
        audio,
        "get_default_sink",
        lambda: "alsa_output.pci-0000_00_1b.0.analog-stereo",
    )
    assert choose_monitor() == "alsa_output.pci-0000_00_1b.0.analog-stereo.monitor"


def test_choose_first_monitor_without_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monitors = parse_monitor_sources(PACTL_OUTPUT)
    monkeypatch.setattr(audio, "list_monitors", lambda: monitors)
    monkeypatch.setattr(audio, "get_default_sink", lambda: None)
    assert choose_monitor() == monitors[0].name


def test_choose_explicit_source(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        audio,
        "list_monitors",
        lambda: (_ for _ in ()).throw(AssertionError("не должен вызываться")),
    )
    assert choose_monitor("my.monitor") == "my.monitor"
    with pytest.raises(AudioUnavailable):
        choose_monitor("  ")


def test_choose_default_monitor_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        audio,
        "list_monitors",
        lambda: (_ for _ in ()).throw(AudioUnavailable("pactl недоступен")),
    )
    monkeypatch.setattr(audio.shutil, "which", lambda command: "/usr/bin/parec")
    assert choose_monitor() == "@DEFAULT_MONITOR@"


def test_choose_reports_no_audio(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        audio,
        "list_monitors",
        lambda: (_ for _ in ()).throw(AudioUnavailable("сервер недоступен")),
    )
    monkeypatch.setattr(audio.shutil, "which", lambda command: None)
    with pytest.raises(AudioUnavailable, match="сервер недоступен"):
        choose_monitor()


def test_build_capture_command_prefers_parec(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(audio.shutil, "which", lambda command: f"/usr/bin/{command}")
    command, backend = build_capture_command("test.monitor")
    assert backend == "parec"
    assert command[0] == "parec"
    assert "--device=test.monitor" in command
    assert "--format=s16le" in command
    assert "--rate=48000" in command


def test_build_capture_command_falls_back_to_pw_record(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        audio.shutil, "which", lambda command: None if command == "parec" else "/bin/pw-record"
    )
    command, backend = build_capture_command("test.monitor")
    assert backend == "pw-record"
    assert "--target=test.monitor" in command
    assert "--format=s16" in command


def test_build_capture_command_requires_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(audio.shutil, "which", lambda command: None)
    with pytest.raises(AudioUnavailable, match="parec"):
        build_capture_command("test.monitor")


def test_sample_ring_mono_mix_and_read() -> None:
    ring = SampleRing(rate=1000, seconds=0.1)
    data = stereo_bytes([32767, -32767, 0], [32767, 32767, 0])
    ring.write_s16_stereo(data)
    values = ring.read_last(3)
    assert values[0] == pytest.approx(65534 / 65536)
    assert values[1] == pytest.approx(0.0)
    assert values[2] == pytest.approx(0.0)
    assert ring.count == 3
    assert ring.last_chunk_at > 0


def test_sample_ring_wraps_and_limits() -> None:
    ring = SampleRing(rate=10, seconds=0.4)
    ring.write_mono([float(i) for i in range(10)])
    assert ring.count == 4
    assert ring.read_last(4) == [6.0, 7.0, 8.0, 9.0]
    assert ring.read_last(99) == [6.0, 7.0, 8.0, 9.0]
    ring.write_mono([10.0, 11.0])
    assert ring.read_last(4) == [8.0, 9.0, 10.0, 11.0]


def test_sample_ring_invalid_samples() -> None:
    ring = SampleRing(rate=100, seconds=1.0)
    ring.write_s16_stereo(b"")
    ring.write_s16_stereo(b"\x00")
    assert ring.read_last(10) == []
    ring.write_mono([float("nan"), 0.5])
    values = ring.read_last(2)
    assert values[0] == 0.0
    assert values[1] == pytest.approx(0.5)


def test_sample_ring_clear() -> None:
    ring = SampleRing(rate=100, seconds=1.0)
    ring.write_mono([1.0, 2.0, 3.0])
    ring.clear()
    assert ring.count == 0
    assert ring.read_last(10) == []
    assert ring.last_chunk_at == 0.0


def test_capture_source_reports_missing_backend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = CaptureSource("test.monitor")
    monkeypatch.setattr(audio.shutil, "which", lambda command: None)
    with pytest.raises(AudioUnavailable):
        source.start(timeout=0.1)
    source.stop()


def test_capture_source_reports_no_data(monkeypatch: pytest.MonkeyPatch) -> None:
    source = CaptureSource("test.monitor")
    monkeypatch.setattr(
        audio,
        "build_capture_command",
        lambda monitor, rate, channels: (["sleep", "5"], "sleep"),
    )
    with pytest.raises(AudioUnavailable, match="не выдал данные"):
        source.start(timeout=0.1)
    source.stop()


def test_ring_bytes_are_native_independent_endianness() -> None:
    ring = SampleRing(rate=100, seconds=1.0)
    payload = array.array("h", [1000, -1000])
    if sys.byteorder != "little":
        payload.byteswap()
    ring.write_s16_stereo(payload.tobytes())
    assert ring.read_last(1)[0] == pytest.approx(0.0)


def test_generated_sine_is_not_silent() -> None:
    ring = SampleRing(rate=48000, seconds=0.1)
    samples = [int(math.sin(2 * math.pi * 440 * i / 48000) * 20000) for i in range(480)]
    ring.write_s16_stereo(stereo_bytes(samples, samples))
    values = ring.read_last(480)
    assert max(abs(value) for value in values) > 0.5


def test_monitor_dataclass_fields() -> None:
    monitor = MonitorSource(1, "x.monitor", "PipeWire", "s16le", "IDLE")
    assert monitor.name.endswith(".monitor")
