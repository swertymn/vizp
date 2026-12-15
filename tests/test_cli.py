from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from vizp import cli
from vizp.audio import AudioUnavailable, MonitorSource
from vizp.render import GRADIENTS, MAX_TRAIL, TRAIL_DECAY_DEFAULT
from vizp.settings import RuntimeSettings, save_settings

ROOT = Path(__file__).resolve().parents[1]


def test_version(capsys) -> None:
    try:
        cli.main(["--version"])
    except SystemExit as error:
        assert error.code == 0
    output = capsys.readouterr()
    assert "vizp 0.3.0" in output.out


def test_list_sources_marks_default(monkeypatch, capsys) -> None:
    monitors = [
        MonitorSource(1, "one.monitor", state="IDLE"),
        MonitorSource(2, "two.monitor", state="RUNNING"),
    ]
    monkeypatch.setattr(cli, "list_monitors", lambda: monitors)
    monkeypatch.setattr(cli, "get_default_sink", lambda: "two")
    assert cli.main(["--list-sources"]) == 0
    output = capsys.readouterr().out
    assert "* two.monitor [RUNNING]" in output
    assert "one.monitor" in output


def test_list_sources_empty(monkeypatch, capsys) -> None:
    monkeypatch.setattr(cli, "list_monitors", lambda: [])
    assert cli.main(["--list-sources"]) == 1
    assert "не найдены" in capsys.readouterr().err


def test_list_sources_error(monkeypatch, capsys) -> None:
    def fail():
        raise AudioUnavailable("pactl недоступен")

    monkeypatch.setattr(cli, "list_monitors", fail)
    assert cli.main(["--list-sources"]) == 1
    assert "pactl недоступен" in capsys.readouterr().err


def test_no_terminal_reports_clear_error(capsys) -> None:
    assert cli.main([]) == 1
    error = capsys.readouterr().err
    assert "только в терминале" in error
    assert "Traceback" not in error


def test_benchmark_cli_headless() -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "vizp",
            "--benchmark",
            "--seconds",
            "1",
            "--width",
            "80",
            "--height",
            "24",
            "--sensitivity",
            "6",
            "--smooth",
            "0.5",
            "--trail-decay",
            "0.7",
            "--trail",
            "20",
            "--color",
            "cyan",
            "--gradient",
            "vertical",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert completed.returncode == 0
    assert "ИТОГ: OK" in completed.stdout
    assert "чувствительность: 6" in completed.stdout
    assert "smooth: 0.5" in completed.stdout
    assert "trail-decay: 0.7" in completed.stdout
    assert "градиент: vertical" in completed.stdout
    assert "Traceback" not in completed.stdout + completed.stderr


def test_help_lists_commands_and_examples(capsys) -> None:
    try:
        cli.main(["--help"])
    except SystemExit as error:
        assert error.code == 0
    output = capsys.readouterr().out
    assert "--color" in output
    assert "--trail" in output
    assert "--list-sources" in output
    assert "Команды:" in output
    assert "--benchmark" in output
    assert "--sensitivity" in output
    assert "--smooth" in output
    assert "--trail-decay" in output
    assert "--gradient" in output
    assert "--line" in output
    assert "--style" in output
    assert "F2" in output
    assert "F1" in output
    assert "English / Русский" in output


def test_saved_settings_are_used_by_cli(capsys) -> None:
    assert save_settings(RuntimeSettings(sensitivity=6.0, line_style="thin", style="bars"))
    assert (
        cli.main(
            [
                "--benchmark",
                "--seconds",
                "1",
                "--width",
                "40",
                "--height",
                "12",
                "--no-color",
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "чувствительность: 6" in output
    assert "линия: thin" in output
    assert "стиль: bars" in output


def test_gradient_argument_accepts_all_modes() -> None:
    parser = cli.build_parser()
    for mode in GRADIENTS:
        assert parser.parse_args(["--gradient", mode]).gradient == mode
    try:
        cli.main(["--benchmark", "--gradient", "diagonal"])
    except SystemExit as error:
        assert error.code == 2


def test_new_arguments_defaults_and_parsing() -> None:
    parser = cli.build_parser()
    defaults = parser.parse_args([])
    assert defaults.sensitivity == 0.0
    assert defaults.smooth == 0.0
    assert defaults.trail_decay == TRAIL_DECAY_DEFAULT
    assert defaults.gradient == "none"
    assert defaults.line == "full"
    assert defaults.style == "wave"
    parsed = parser.parse_args(["--sensitivity", "-3", "--smooth", "0.8", "--trail-decay", "0.7"])
    assert parsed.sensitivity == -3.0
    assert parsed.smooth == 0.8
    assert parsed.trail_decay == 0.7
    assert parser.parse_args(["--line", "thin"]).line == "thin"
    assert parser.parse_args(["--style", "dots"]).style == "dots"


@pytest.mark.parametrize(
    "argument,value",
    [
        ("--sensitivity", "-21"),
        ("--sensitivity", "21"),
        ("--sensitivity", "nan"),
        ("--sensitivity", "inf"),
        ("--smooth", "-0.1"),
        ("--smooth", "1.1"),
        ("--smooth", "nan"),
        ("--trail-decay", "-0.1"),
        ("--trail-decay", "1.1"),
        ("--trail-decay", "nan"),
    ],
)
def test_new_argument_ranges_are_validated(capsys, argument, value) -> None:
    try:
        cli.main(["--benchmark", argument, value])
    except SystemExit as error:
        assert error.code == 2
    assert argument in capsys.readouterr().err


@pytest.mark.parametrize(
    "new_args",
    [
        ["--sensitivity", "-20", "--smooth", "0", "--trail-decay", "0"],
        ["--sensitivity", "20", "--smooth", "1", "--trail-decay", "1"],
    ],
)
def test_new_argument_bounds_are_accepted(new_args) -> None:
    assert (
        cli.main(
            [
                "--benchmark",
                "--seconds",
                "1",
                "--width",
                "40",
                "--height",
                "12",
                "--no-color",
                *new_args,
            ]
        )
        == 0
    )


@pytest.mark.parametrize(
    "argv",
    [
        ["--sensitivity", "6"],
        ["--sensitivity", "-3"],
        ["--smooth", "0.8"],
        ["--smooth", "0"],
        ["--trail", "24", "--trail-decay", "0.7"],
        ["--fps", "144", "--smooth", "0.5"],
        ["--color", "cyan", "--smooth", "0.6", "--trail", "20"],
        ["--gradient", "horizontal-mirror", "--trail-decay", "0.4"],
        ["--no-color", "--sensitivity", "5", "--trail-decay", "0.8"],
    ],
)
def test_example_commands_parse(argv) -> None:
    cli.build_parser().parse_args(argv)


def test_color_argument_is_validated(capsys) -> None:
    try:
        cli.main(["--benchmark", "--color", "not-a-color"])
    except SystemExit as error:
        assert error.code == 2
    assert "неизвестный цвет" in capsys.readouterr().err


def test_color_and_no_color_are_exclusive(capsys) -> None:
    try:
        cli.main(["--benchmark", "--color", "cyan", "--no-color"])
    except SystemExit as error:
        assert error.code == 2
    assert "--no-color" in capsys.readouterr().err


def test_trail_argument_is_validated(capsys) -> None:
    try:
        cli.main(["--benchmark", "--trail", str(MAX_TRAIL + 1)])
    except SystemExit as error:
        assert error.code == 2
    assert "--trail" in capsys.readouterr().err


def test_benchmark_rejects_invalid_sizes(capsys) -> None:
    try:
        cli.main(["--benchmark", "--width", "0"])
    except SystemExit as error:
        assert error.code == 2
    assert "положительными" in capsys.readouterr().err
