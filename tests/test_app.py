from __future__ import annotations

import contextlib
import fcntl
import json
import os
import pty
import re
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _set_pty_size(fd: int, rows: int, columns: int) -> None:
    fcntl.ioctl(
        fd,
        termios.TIOCSWINSZ,
        struct.pack("HHHH", rows, columns, 0, 0),
    )


def _read_pty(master: int, chunks: list[bytes], done: threading.Event) -> None:
    while not done.is_set():
        try:
            data = os.read(master, 65536)
        except OSError:
            break
        if not data:
            break
        chunks.append(data)


def _fake_parec(directory: Path) -> None:
    script = directory / "parec"
    script.write_text(
        f"""#!{sys.executable}
import math
import struct
import sys
import time

rate = 48000
frames = 960
phase = 0.0
step = 2.0 * math.pi * 440.0 / rate
while True:
    values = []
    for _ in range(frames):
        sample = int(math.sin(phase) * 16000)
        values.extend((sample, sample))
        phase += step
        if phase > 2.0 * math.pi:
            phase -= 2.0 * math.pi
    try:
        sys.stdout.buffer.write(struct.pack(f"<{{len(values)}}h", *values))
        sys.stdout.buffer.flush()
    except BrokenPipeError:
        break
    time.sleep(0.02)
""",
        encoding="utf-8",
    )
    script.chmod(0o755)


def _default_vizp_args() -> list[str]:
    return [
        "--source",
        "fake.monitor",
        "--fps",
        "144",
        "--trail",
        "4",
        "--color",
        "cyan",
        "--sensitivity",
        "6",
        "--smooth",
        "0.5",
        "--trail-decay",
        "0.7",
        "--gradient",
        "vertical",
    ]


def _spawn_vizp(
    tmp_path: Path,
    extra_env: dict[str, str],
    args: list[str] | None = None,
) -> tuple[subprocess.Popen, int, list[bytes], threading.Event, threading.Thread]:
    master, slave = pty.openpty()
    _set_pty_size(slave, 30, 100)
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ.get('PATH', '')}",
        "PYTHONUNBUFFERED": "1",
        **extra_env,
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "vizp", *(_default_vizp_args() if args is None else args)],
        stdin=slave,
        stdout=slave,
        stderr=slave,
        cwd=ROOT,
        env=env,
        start_new_session=True,
    )
    os.close(slave)
    chunks: list[bytes] = []
    done = threading.Event()
    reader = threading.Thread(target=_read_pty, args=(master, chunks, done), daemon=True)
    reader.start()
    return process, master, chunks, done, reader


def _shutdown(
    process: subprocess.Popen, master: int, done: threading.Event, reader: threading.Thread
) -> None:
    if process.poll() is None:
        process.kill()
        process.wait(timeout=5)
    done.set()
    with contextlib.suppress(OSError):
        os.close(master)
    reader.join(timeout=2)


def test_app_runs_resizes_and_exits_on_sigint() -> None:
    with tempfile.TemporaryDirectory() as directory:
        tmp_path = Path(directory)
        _fake_parec(tmp_path)
        process, master, chunks, done, reader = _spawn_vizp(tmp_path, {"VIZP_DEBUG": "0"})
        try:
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline and b"\x1b[?1049h" not in b"".join(chunks):
                time.sleep(0.02)
            assert b"\x1b[?1049h" in b"".join(chunks)

            os.write(master, b"\x1bOP")  # F1
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline and b"Sensitivity" not in b"".join(chunks):
                time.sleep(0.02)
            panel_text = b"".join(chunks).decode("utf-8", "replace")
            assert "Sensitivity / Чувств." in panel_text
            assert "F1/Esc" in panel_text

            panel_end = sum(len(chunk) for chunk in chunks)
            time.sleep(0.4)
            live_output = b"".join(chunks)[panel_end:]
            assert live_output  # визуализация продолжает обновляться под панелью
            assert b"Traceback" not in live_output

            os.write(master, b"\x1b[C")  # Right: +6 -> +7 dB
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline and b"+7 dB" not in b"".join(chunks):
                time.sleep(0.02)
            assert b"+7 dB" in b"".join(chunks)
            config_path = Path(os.environ["VIZP_CONFIG"])
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline and not config_path.exists():
                time.sleep(0.02)
            assert config_path.exists()
            assert json.loads(config_path.read_text(encoding="utf-8"))["sensitivity"] == 7.0

            os.write(master, b"\x1bOP")  # F1 closes settings
            time.sleep(0.2)

            os.write(master, b"\x1bOQ")  # F2: wave -> bars
            style_value = None
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                try:
                    style_value = json.loads(config_path.read_text(encoding="utf-8")).get("style")
                except (OSError, ValueError):
                    style_value = None
                if style_value == "bars":
                    break
                time.sleep(0.02)
            assert style_value == "bars"

            before_resize = sum(len(chunk) for chunk in chunks)
            _set_pty_size(master, 24, 80)
            os.kill(process.pid, signal.SIGWINCH)
            time.sleep(0.3)
            assert process.poll() is None
            resized_output = b"".join(chunks)[before_resize:]
            assert b"\x1b[2J" in resized_output

            os.kill(process.pid, signal.SIGINT)
            assert process.wait(timeout=5) == 0
        finally:
            _shutdown(process, master, done, reader)

        payload = b"".join(chunks)
        colors = set(re.findall(rb"\x1b\[38;2;(\d+);(\d+);(\d+)m", payload))
        assert len(colors) > 1
        assert b"\x1b[?1049l" in payload
        assert b"\x1b[?25h" in payload
        assert b"Traceback" not in payload


def _wait_for(chunks: list[bytes], needle: bytes, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if needle in b"".join(chunks):
            return True
        time.sleep(0.02)
    return False


def test_settings_persist_across_restarts() -> None:
    with tempfile.TemporaryDirectory() as directory:
        tmp_path = Path(directory)
        _fake_parec(tmp_path)
        config_path = Path(os.environ["VIZP_CONFIG"])
        env = {"VIZP_DEBUG": "0"}

        # Первая сессия: меняем чувствительность с 0 на +2 через F1.
        process, master, chunks, done, reader = _spawn_vizp(
            tmp_path, env, ["--source", "fake.monitor"]
        )
        try:
            assert _wait_for(chunks, b"\x1b[?1049h")
            os.write(master, b"\x1bOP")
            assert _wait_for(chunks, b"Sensitivity")
            os.write(master, b"\x1b[C")
            assert _wait_for(chunks, b"+1 dB")
            os.write(master, b"\x1b[C")
            assert _wait_for(chunks, b"+2 dB")
        finally:
            with contextlib.suppress(OSError):
                os.kill(process.pid, signal.SIGINT)
            try:
                assert process.wait(timeout=5) == 0
            finally:
                _shutdown(process, master, done, reader)

        assert json.loads(config_path.read_text(encoding="utf-8"))["sensitivity"] == 2.0

        # Вторая сессия без CLI-настроек должна показать сохранённые +2 dB.
        process, master, chunks, done, reader = _spawn_vizp(
            tmp_path, env, ["--source", "fake.monitor"]
        )
        try:
            assert _wait_for(chunks, b"\x1b[?1049h")
            os.write(master, b"\x1bOP")
            assert _wait_for(chunks, b"+2 dB")
            assert b"+2 dB" in b"".join(chunks)
        finally:
            with contextlib.suppress(OSError):
                os.kill(process.pid, signal.SIGINT)
            try:
                assert process.wait(timeout=5) == 0
            finally:
                _shutdown(process, master, done, reader)


def test_app_without_audio_backend_prints_clear_error() -> None:
    with tempfile.TemporaryDirectory() as directory:
        tmp_path = Path(directory)
        # В PATH нет parec/pw-record/pactl, но интерпретатор запускается по
        # абсолютному пути и пакет уже установлен.
        master, slave = pty.openpty()
        _set_pty_size(slave, 24, 80)
        env = {**os.environ, "PATH": str(tmp_path), "PYTHONUNBUFFERED": "1"}
        process = subprocess.Popen(
            [sys.executable, "-m", "vizp", "--source", "fake.monitor"],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            cwd=ROOT,
            env=env,
        )
        os.close(slave)
        chunks: list[bytes] = []
        done = threading.Event()
        reader = threading.Thread(target=_read_pty, args=(master, chunks, done), daemon=True)
        reader.start()
        try:
            assert process.wait(timeout=5) == 1
        finally:
            done.set()
            with contextlib.suppress(OSError):
                os.close(master)
            reader.join(timeout=2)
        payload = b"".join(chunks)
        assert b"parec" in payload or b"pw-record" in payload
        assert b"Traceback" not in payload
