"""Управление терминалом: alternate screen, cbreak, размер и восстановление."""

from __future__ import annotations

import os
import select
import sys
import termios
import tty


class TerminalError(RuntimeError):
    pass


class Terminal:
    """Контекстный менеджер, который всегда возвращает терминал в исходное состояние."""

    def __init__(self, in_fd: int | None = None, output=None) -> None:
        self.in_fd = sys.stdin.fileno() if in_fd is None else in_fd
        self.output = sys.stdout.buffer if output is None else output
        self._saved_attrs: list | None = None
        self._entered = False

    def __enter__(self) -> Terminal:
        if not os.isatty(self.in_fd):
            raise TerminalError("запуск возможен только в терминале (stdin не TTY)")
        try:
            self._saved_attrs = termios.tcgetattr(self.in_fd)
            tty.setcbreak(self.in_fd, termios.TCSANOW)
        except (termios.error, OSError) as error:
            self._saved_attrs = None
            raise TerminalError(f"не удалось перевести терминал в cbreak: {error}") from None
        self._entered = True
        try:
            self.write(b"\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[40m\x1b[2J\x1b[H")
        except OSError:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._entered:
            try:
                self.write(b"\x1b[0m\x1b[?7h\x1b[?25h\x1b[?1049l")
            except OSError:
                pass
            finally:
                self._entered = False
        if self._saved_attrs is not None:
            try:
                termios.tcsetattr(self.in_fd, termios.TCSANOW, self._saved_attrs)
            except (termios.error, OSError):
                pass
            finally:
                self._saved_attrs = None

    def size(self) -> tuple[int, int]:
        """(columns, rows), минимум 1x1. Вызывать только при старте/resize."""
        try:
            size = os.get_terminal_size(self.in_fd)
            columns = size.columns
            lines = size.lines
        except OSError:
            try:
                columns = int(os.environ.get("COLUMNS", "80") or 80)
            except ValueError:
                columns = 80
            try:
                lines = int(os.environ.get("LINES", "24") or 24)
            except ValueError:
                lines = 24
        return max(1, columns), max(1, lines)

    def write(self, data: bytes) -> None:
        self.output.write(data)
        self.output.flush()

    def read_keys(self, limit: int = 64) -> bytes:
        """Неблокирующее чтение доступных клавиш из cbreak-ввода."""
        try:
            if not select.select([self.in_fd], [], [], 0)[0]:
                return b""
            return os.read(self.in_fd, limit)
        except OSError:
            return b""
