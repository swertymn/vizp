from __future__ import annotations

import io
import os
import pty
import termios

import pytest

from vizp.terminal import Terminal, TerminalError


def test_terminal_requires_tty() -> None:
    with open(os.devnull, "rb") as null, pytest.raises(TerminalError):
        Terminal(in_fd=null.fileno(), output=io.BytesIO()).__enter__()


def test_terminal_enter_exit_restores_screen_and_termios() -> None:
    master, slave = pty.openpty()
    output = io.BytesIO()
    try:
        before = termios.tcgetattr(slave)
        terminal = Terminal(in_fd=slave, output=output)
        with terminal:
            during = termios.tcgetattr(slave)
            assert during != before
            assert terminal.size()[0] >= 1
        after = termios.tcgetattr(slave)
        assert after == before
        payload = output.getvalue()
        assert b"\x1b[?1049h" in payload
        assert b"\x1b[?25l" in payload
        assert b"\x1b[?7l" in payload
        assert b"\x1b[?1049l" in payload
        assert b"\x1b[?25h" in payload
        assert b"\x1b[?7h" in payload
    finally:
        os.close(master)
        os.close(slave)


def test_terminal_size_has_minimum() -> None:
    master, slave = pty.openpty()
    try:
        terminal = Terminal(in_fd=slave, output=io.BytesIO())
        columns, rows = terminal.size()
        assert columns >= 1
        assert rows >= 1
    finally:
        os.close(master)
        os.close(slave)
