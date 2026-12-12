"""Захват системного звука PipeWire/PulseAudio и ограниченный кольцевой буфер."""

from __future__ import annotations

import array
import contextlib
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass

SAMPLE_RATE = 48000
CHANNELS = 2
STALE_SECONDS = 0.5


class AudioUnavailable(RuntimeError):
    """Понятная ошибка аудиоподсистемы (без traceback для пользователя)."""


@dataclass(frozen=True)
class MonitorSource:
    id: int | None
    name: str
    driver: str = ""
    spec: str = ""
    state: str = ""


def _run(cmd: list[str], timeout: float = 3.0) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env={**os.environ, "LC_ALL": "C"},
        )
    except FileNotFoundError:
        raise AudioUnavailable(f"{cmd[0]} не найден в PATH") from None
    except subprocess.TimeoutExpired:
        raise AudioUnavailable(f"{cmd[0]} не ответил за {timeout:g} с") from None
    except OSError as error:
        raise AudioUnavailable(f"{cmd[0]}: {error}") from None


def _last_line(text: str) -> str:
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    return lines[-1] if lines else ""


def parse_monitor_sources(output: str) -> list[MonitorSource]:
    """Разбирает вывод `pactl list short sources`, оставляя monitor-источники."""
    result: list[MonitorSource] = []
    for line in str(output or "").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            parts = line.split()
        if len(parts) < 2:
            continue
        try:
            source_id: int | None = int(parts[0])
        except ValueError:
            source_id = None
        name = parts[1].strip()
        if not name.endswith(".monitor"):
            continue
        driver = parts[2].strip() if len(parts) > 2 else ""
        spec = parts[3].strip() if len(parts) > 3 else ""
        state = parts[4].strip() if len(parts) > 4 else ""
        result.append(MonitorSource(source_id, name, driver, spec, state))
    return result


def list_monitors(timeout: float = 3.0) -> list[MonitorSource]:
    if not shutil.which("pactl"):
        raise AudioUnavailable("pactl не найден в PATH")
    completed = _run(["pactl", "list", "short", "sources"], timeout=timeout)
    if completed.returncode != 0:
        detail = _last_line(completed.stderr) or f"код {completed.returncode}"
        raise AudioUnavailable(f"pactl: {detail}")
    return parse_monitor_sources(completed.stdout)


def get_default_sink(timeout: float = 3.0) -> str | None:
    """Имя sink по умолчанию; None, если узнать не удалось."""
    if not shutil.which("pactl"):
        return None
    try:
        completed = _run(["pactl", "get-default-sink"], timeout=timeout)
        if completed.returncode == 0:
            name = str(completed.stdout or "").strip()
            if name:
                return name
    except AudioUnavailable:
        pass
    try:
        completed = _run(["pactl", "info"], timeout=timeout)
        if completed.returncode == 0:
            for line in str(completed.stdout or "").splitlines():
                if line.startswith("Default Sink:"):
                    name = line.split(":", 1)[1].strip()
                    if name:
                        return name
    except AudioUnavailable:
        pass
    return None


def choose_monitor(explicit: str | None = None) -> str:
    """Выбирает monitor-источник. Явно заданный источник не проверяется списком."""
    if explicit is not None:
        name = explicit.strip()
        if not name:
            raise AudioUnavailable("пустое имя источника")
        return name

    errors: list[str] = []
    monitors: list[MonitorSource] = []
    try:
        monitors = list_monitors()
    except AudioUnavailable as error:
        errors.append(str(error))

    if monitors:
        sink = get_default_sink()
        if sink:
            preferred = f"{sink}.monitor"
            for monitor in monitors:
                if monitor.name == preferred:
                    return monitor.name
        return monitors[0].name

    # parec понимает специальное имя @DEFAULT_MONITOR@ и в PipeWire, и в
    # PulseAudio. Это оставляет vizp работоспособным даже без pactl.
    if shutil.which("parec"):
        return "@DEFAULT_MONITOR@"
    if errors:
        raise AudioUnavailable("не найден monitor-источник системного звука: " + errors[0])
    raise AudioUnavailable("не найден monitor-источник системного звука")


def build_capture_command(
    monitor: str, rate: int = SAMPLE_RATE, channels: int = CHANNELS
) -> tuple[list[str], str]:
    """Команда захвата raw s16le stereo и имя backend."""
    if shutil.which("parec"):
        return (
            [
                "parec",
                f"--device={monitor}",
                "--format=s16le",
                f"--rate={rate}",
                f"--channels={channels}",
                "--latency-msec=20",
            ],
            "parec",
        )
    if shutil.which("pw-record"):
        return (
            [
                "pw-record",
                f"--target={monitor}",
                "--format=s16",
                f"--rate={rate}",
                f"--channels={channels}",
                "--raw",
                "--latency=20ms",
                "-",
            ],
            "pw-record",
        )
    raise AudioUnavailable("не найдены parec или pw-record (PipeWire/PulseAudio)")


class SampleRing:
    """Потокобезопасное кольцо моно-сэмплов примерно на одну секунду."""

    def __init__(self, rate: int = SAMPLE_RATE, seconds: float = 1.0) -> None:
        if rate <= 0 or seconds <= 0:
            raise ValueError("размер кольца должен быть положительным")
        self.rate = int(rate)
        self.size = max(1, int(self.rate * seconds))
        self._buffer = array.array("d", [0.0]) * self.size
        self._write = 0
        self._count = 0
        self._last_chunk = 0.0
        self._lock = threading.Lock()

    def write_s16_stereo(self, data: bytes | bytearray | memoryview) -> None:
        if not data:
            return
        raw = bytes(data)
        if len(raw) < 4:
            return
        raw = raw[: len(raw) - (len(raw) % 2)]
        samples = array.array("h")
        samples.frombytes(raw)
        if sys.byteorder != "little":
            samples.byteswap()
        frames = len(samples) // 2
        if frames <= 0:
            return
        mono = [(samples[2 * i] + samples[2 * i + 1]) / 65536.0 for i in range(frames)]
        with self._lock:
            buffer = self._buffer
            write = self._write
            size = self.size
            for value in mono:
                buffer[write] = value
                write += 1
                if write == size:
                    write = 0
            self._write = write
            self._count = min(size, self._count + frames)
            self._last_chunk = time.monotonic()

    def write_mono(self, values: Sequence[float]) -> None:
        clean: list[float] = []
        for value in values:
            try:
                number = float(value)
            except (TypeError, ValueError):
                number = 0.0
            clean.append(number if math.isfinite(number) else 0.0)
        if not clean:
            return
        with self._lock:
            buffer = self._buffer
            write = self._write
            size = self.size
            for value in clean:
                buffer[write] = value
                write += 1
                if write == size:
                    write = 0
            self._write = write
            self._count = min(size, self._count + len(clean))
            self._last_chunk = time.monotonic()

    def read_last(self, count: int) -> list[float]:
        if count <= 0:
            return []
        with self._lock:
            count = min(int(count), self._count)
            if count <= 0:
                return []
            start = (self._write - count) % self.size
            end = start + count
            if end <= self.size:
                return list(self._buffer[start:end])
            return list(self._buffer[start:]) + list(self._buffer[: end - self.size])

    def clear(self) -> None:
        with self._lock:
            for i in range(self.size):
                self._buffer[i] = 0.0
            self._write = 0
            self._count = 0
            self._last_chunk = 0.0

    @property
    def count(self) -> int:
        with self._lock:
            return self._count

    @property
    def last_chunk_at(self) -> float:
        with self._lock:
            return self._last_chunk


def _drain_stderr(stream, chunks: bytearray) -> None:
    try:
        while True:
            part = stream.read(1024)
            if not part:
                break
            chunks.extend(part)
            if len(chunks) > 4096:
                del chunks[:-4096]
    except (OSError, ValueError):
        pass


class CaptureSource:
    """Фоновый процесс parec/pw-record с автоперезапуском при обрыве."""

    def __init__(
        self,
        monitor: str,
        ring: SampleRing | None = None,
        rate: int = SAMPLE_RATE,
    ) -> None:
        self.monitor = monitor
        self.rate = int(rate)
        self.ring = ring or SampleRing(self.rate)
        self.backend = ""
        self._command: list[str] = []
        self._proc: subprocess.Popen[bytes] | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._first_data = threading.Event()
        self._fatal_event = threading.Event()
        self._lock = threading.Lock()
        self._last_error: str | None = None
        self._has_data = False

    @property
    def fatal_error(self) -> str | None:
        with self._lock:
            return self._last_error if self._fatal_event.is_set() else None

    @property
    def last_error(self) -> str | None:
        with self._lock:
            return self._last_error

    def start(self, timeout: float = 1.5) -> None:
        if self._thread is not None:
            return
        self._command, self.backend = build_capture_command(self.monitor, self.rate, CHANNELS)
        self._stop.clear()
        self._fatal_event.clear()
        self._first_data.clear()
        self._thread = threading.Thread(target=self._run, name="vizp-audio", daemon=True)
        self._thread.start()
        if not self._first_data.wait(timeout):
            error = self.fatal_error
            self.stop()
            raise AudioUnavailable(
                error or f"{self.backend}: источник не выдал данные за {timeout:g} с"
            )
        error = self.fatal_error
        if error:
            self.stop()
            raise AudioUnavailable(error)

    def _run(self) -> None:
        failures = 0
        while not self._stop.is_set():
            try:
                proc = subprocess.Popen(
                    self._command,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    bufsize=0,
                    close_fds=True,
                )
            except OSError as error:
                self._fail(f"{self.backend}: {error}")
                return

            with self._lock:
                self._proc = proc
            process_started = time.monotonic()
            stderr_bytes = bytearray()
            stderr_thread = threading.Thread(
                target=_drain_stderr,
                args=(proc.stderr, stderr_bytes),
                name="vizp-audio-stderr",
                daemon=True,
            )
            stderr_thread.start()

            try:
                while not self._stop.is_set():
                    chunk = os.read(proc.stdout.fileno(), 8192)
                    if not chunk:
                        break
                    self.ring.write_s16_stereo(chunk)
                    if not self._has_data:
                        self._has_data = True
                        self._first_data.set()
            except (OSError, ValueError):
                pass
            finally:
                if self._stop.is_set():
                    self._terminate(proc)
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    self._terminate(proc)
                stderr_thread.join(timeout=0.3)
                with self._lock:
                    self._proc = None

            if self._stop.is_set():
                return

            detail = _last_line(stderr_bytes.decode("utf-8", "replace"))
            if not detail:
                detail = f"{self.backend} завершился (код {proc.returncode})"
            with self._lock:
                self._last_error = detail

            # Если источник не выдал ни одного пакета, это ошибка запуска
            # (неверное имя, недоступный сервер), а не временный обрыв.
            if not self._has_data:
                self._fail(detail)
                return

            if time.monotonic() - process_started > 10.0:
                failures = 0
            failures += 1
            if failures >= 3:
                self._fail(detail)
                return
            self._stop.wait(1.0)

    def _terminate(self, proc: subprocess.Popen[bytes]) -> None:
        with contextlib.suppress(OSError):
            proc.terminate()
        try:
            proc.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(OSError):
                proc.kill()

    def _fail(self, message: str) -> None:
        with self._lock:
            self._last_error = message
        self._fatal_event.set()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            proc = self._proc
        if proc is not None:
            self._terminate(proc)
        thread = self._thread
        if thread is not None:
            thread.join(timeout=2.0)
        self._thread = None

    def __enter__(self) -> CaptureSource:
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()
