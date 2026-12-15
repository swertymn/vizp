from __future__ import annotations

import io
import math
import re

import pytest

from vizp.dsp import HISTORY_ROWS, POINTS, FrameBuilder
from vizp.render import (
    AMPLITUDE_RATIO,
    AXIS_RATIO,
    BLOCK_RAMP,
    DEFAULT_TRAIL,
    GRADIENTS,
    MAX_TRAIL,
    RAMP,
    TRAIL_DECAY_DEFAULT,
    VISUAL_STYLES,
    AnsiScreen,
    AsciiFrame,
    amplitude_cells,
    axis_row,
    hue_at,
    hue_to_rgb,
    next_visual_style,
    parse_color,
    render_frame,
)


def zeros() -> list[float]:
    return [0.0] * POINTS


def signal(value: float = 0.8) -> list[float]:
    return [value] * POINTS


def history_with(age: int, row: list[float]) -> list[list[float]]:
    rows = [zeros() for _ in range(HISTORY_ROWS)]
    rows[age] = list(row)
    return rows


def row_text(frame: AsciiFrame, y: int) -> str:
    return frame.data[y * frame.width : (y + 1) * frame.width]


def nonempty_rows(frame: AsciiFrame) -> list[int]:
    return [y for y in range(frame.height) if row_text(frame, y).strip(" ")]


def max_level(frame: AsciiFrame, ramp: str = RAMP) -> int:
    return max(ramp.index(char) for char in frame.data)


def max_level_above_axis(frame: AsciiFrame, ramp: str = RAMP) -> int:
    axis = int(axis_row(frame.height))
    return max(ramp.index(char) for char in frame.data[: axis * frame.width])


def test_ascii_charset_is_pure_ascii() -> None:
    frame = render_frame(history_with(0, signal()), 80, 24, charset="ascii")
    assert frame.width == 80 and frame.height == 24
    assert len(frame.data) == 80 * 24
    assert set(frame.data) <= set(RAMP)
    assert all(ord(char) < 128 for char in frame.data)


def test_block_charset_uses_block_glyphs() -> None:
    frame = render_frame(history_with(0, signal()), 80, 24)  # blocks по умолчанию
    assert set(frame.data) <= set(BLOCK_RAMP)
    assert "█" in frame.data
    assert any(byte >= 128 for byte in frame.data.encode("utf-8"))


def test_unknown_charset_is_rejected() -> None:
    with pytest.raises(ValueError):
        render_frame(history_with(0, signal()), 40, 12, charset="unknown")


def test_silence_is_flat_line_near_axis() -> None:
    frame = render_frame([zeros()] * HISTORY_ROWS, 80, 24, charset="ascii")
    rows = nonempty_rows(frame)
    expected = round(axis_row(24))
    assert rows == [expected]
    assert max_level(frame) == len(RAMP) - 1


def test_positive_signal_goes_up_and_negative_down() -> None:
    height = 30
    axis = round(axis_row(height))
    positive = render_frame(history_with(0, signal(0.6)), 60, height, charset="ascii")
    negative = render_frame(history_with(0, signal(-0.6)), 60, height, charset="ascii")
    positive_rows = [y for y in nonempty_rows(positive) if row_text(positive, y).strip(" ")]
    negative_rows = [y for y in nonempty_rows(negative) if row_text(negative, y).strip(" ")]
    assert min(positive_rows) < axis < max(negative_rows)
    assert sum(1 for y in positive_rows if y < axis) > 0
    assert sum(1 for y in negative_rows if y > axis) > 0


def test_no_reflection_below_negative_wave() -> None:
    frame = render_frame(history_with(0, signal(0.7)), 80, 30, charset="ascii")
    axis = int(axis_row(30))
    rows = nonempty_rows(frame)
    assert all(y <= axis for y in rows)


def test_current_line_is_one_cell_thick() -> None:
    level = render_frame(history_with(0, signal(0.5)), 80, 30, charset="ascii")
    assert len(nonempty_rows(level)) == 1
    flat = render_frame(history_with(0, zeros()), 80, 30, charset="ascii")
    assert len(nonempty_rows(flat)) == 1


def test_thin_line_uses_half_blocks() -> None:
    frame = render_frame([zeros()] * HISTORY_ROWS, 80, 24, line_style="thin")
    rows = nonempty_rows(frame)
    assert len(rows) == 1
    assert set(frame.data) <= {" ", "▀", "▄"}
    assert "█" not in frame.data
    assert set(frame.data) & {"▀", "▄"}


def test_thin_line_uses_both_halves_and_subcell_positions() -> None:
    ramp = [(i / (POINTS - 1)) * 1.6 - 0.8 for i in range(POINTS)]
    frame = render_frame(history_with(0, ramp), 80, 30, line_style="thin")
    assert {"▀", "▄"} <= set(frame.data)


def test_thin_line_is_ignored_for_ascii() -> None:
    frame = render_frame(history_with(0, signal()), 80, 24, charset="ascii", line_style="thin")
    assert set(frame.data) <= set(RAMP)
    assert "@" in frame.data


def test_unknown_line_style_is_rejected() -> None:
    with pytest.raises(ValueError):
        render_frame(history_with(0, signal()), 40, 12, line_style="double")


@pytest.mark.parametrize("style", VISUAL_STYLES)
def test_visual_styles_render_ascii_frames(style: str) -> None:
    frame = render_frame(
        history_with(0, signal(0.6)),
        80,
        24,
        charset="ascii",
        style=style,
    )
    assert frame.width == 80
    assert frame.height == 24
    assert len(frame.data) == 80 * 24
    assert set(frame.data) <= set(RAMP)
    assert frame.data.strip()


def test_visual_styles_are_distinct() -> None:
    history = [
        signal(0.7),
        [math.sin(i / 4.0) * 0.6 for i in range(POINTS)],
        signal(-0.45),
        [math.cos(i / 3.0) * 0.4 for i in range(POINTS)],
    ] + [zeros() for _ in range(HISTORY_ROWS - 4)]
    frames = {
        style: render_frame(history, 80, 24, charset="ascii", style=style).data
        for style in VISUAL_STYLES
    }
    assert len(set(frames.values())) == len(VISUAL_STYLES)


def test_next_visual_style_cycles() -> None:
    assert next_visual_style("wave") == "bars"
    assert next_visual_style("bars") == "radial"
    assert next_visual_style("radial") == "dots"
    assert next_visual_style("dots") == "waterfall"
    assert next_visual_style("waterfall") == "wave"
    assert next_visual_style("unknown") == "wave"


def test_spectral_styles_use_provided_spectrum() -> None:
    rows = [zeros() for _ in range(HISTORY_ROWS)]
    silent = [(0.0,) * 32 for _ in range(HISTORY_ROWS)]
    loud = [
        tuple((0.8 if band % 4 == (age % 4) else 0.1) for band in range(32))
        for age in range(HISTORY_ROWS)
    ]
    for style in ("bars", "radial", "dots", "waterfall"):
        quiet_frame = render_frame(rows, 80, 24, charset="ascii", style=style, spectrum=silent)
        loud_frame = render_frame(rows, 80, 24, charset="ascii", style=style, spectrum=loud)
        assert set(quiet_frame.data) <= set(RAMP)
        assert set(loud_frame.data) <= set(RAMP)
        assert quiet_frame.data != loud_frame.data


def test_spectral_styles_ignore_waveform_and_use_spectrum() -> None:
    zero_rows = [zeros() for _ in range(HISTORY_ROWS)]
    wave_rows = [signal(0.7) for _ in range(HISTORY_ROWS)]
    spectrum = [
        tuple(0.5 if band < 16 else 0.05 for band in range(32)) for _ in range(HISTORY_ROWS)
    ]
    for style in ("bars", "radial", "dots", "waterfall"):
        from_zero = render_frame(zero_rows, 60, 20, charset="ascii", style=style, spectrum=spectrum)
        from_wave = render_frame(wave_rows, 60, 20, charset="ascii", style=style, spectrum=spectrum)
        assert from_zero.data == from_wave.data


def test_unknown_visual_style_is_rejected() -> None:
    with pytest.raises(ValueError):
        render_frame(history_with(0, signal()), 40, 12, style="spectrum")


def varied_spectrum() -> list[tuple[float, ...]]:
    return [
        tuple(
            max(0.0, min(1.0, 0.55 + 0.35 * math.sin((band + age * 2) / 3.0))) for band in range(32)
        )
        for age in range(HISTORY_ROWS)
    ]


@pytest.mark.parametrize(
    ("style", "allowed", "required"),
    [
        ("bars", set(" ▁▂▃▄▅▆▇█▔"), "█"),
        ("radial", set(" ░▀▄█"), "█"),
        ("dots", set(" •●"), "•"),
        ("waterfall", set(" ·•●"), "·"),
    ],
)
def test_spectral_block_styles_render_expected_glyphs(
    style: str, allowed: set[str], required: str
) -> None:
    frame = render_frame(
        [zeros() for _ in range(HISTORY_ROWS)],
        80,
        24,
        charset="blocks",
        style=style,
        spectrum=varied_spectrum(),
    )
    assert set(frame.data) <= allowed
    assert required in frame.data


def test_bars_fill_screen_without_peak_caps() -> None:
    frame = render_frame(
        [zeros() for _ in range(HISTORY_ROWS)],
        110,
        28,
        charset="blocks",
        style="bars",
        spectrum=varied_spectrum(),
    )
    assert "▔" not in frame.data
    bottom = frame.row(frame.height - 1)
    assert bottom[0] != " "
    assert bottom[-1] != " "
    assert "  " not in bottom


@pytest.mark.parametrize("width", [80, 110, 160, 240])
def test_dots_fill_screen(width: int) -> None:
    frame = render_frame(
        [zeros() for _ in range(HISTORY_ROWS)],
        width,
        28,
        charset="blocks",
        style="dots",
        spectrum=varied_spectrum(),
    )
    bottom = frame.row(frame.height - 1)
    assert bottom[0] != " "
    assert bottom[-1] != " "


def test_waterfall_covers_full_frequency_height() -> None:
    flat = [tuple(0.6 for _ in range(32)) for _ in range(HISTORY_ROWS)]
    frame = render_frame(
        [zeros() for _ in range(HISTORY_ROWS)],
        80,
        24,
        charset="blocks",
        style="waterfall",
        spectrum=flat,
    )
    assert frame.row(0).strip()
    assert frame.row(frame.height - 1).strip()


@pytest.mark.parametrize("style", [style for style in VISUAL_STYLES if style != "wave"])
def test_spectral_styles_render_tiny_terminals(style: str) -> None:
    for width, height in ((1, 1), (2, 2), (3, 1), (1, 8), (5, 4)):
        for charset in ("blocks", "ascii"):
            frame = render_frame(
                [zeros() for _ in range(HISTORY_ROWS)],
                width,
                height,
                charset=charset,
                style=style,
            )
            assert len(frame.data) == width * height


def test_waterfall_uses_older_spectrum_history() -> None:
    spectrum = [tuple(0.8 if band < 16 else 0.0 for band in range(32)) for _ in range(HISTORY_ROWS)]
    changed = list(spectrum)
    changed[-1] = tuple(0.0 for _ in range(32))
    current = render_frame(
        [zeros() for _ in range(HISTORY_ROWS)],
        80,
        24,
        style="waterfall",
        spectrum=spectrum,
    )
    older = render_frame(
        [zeros() for _ in range(HISTORY_ROWS)],
        80,
        24,
        style="waterfall",
        spectrum=changed,
    )
    assert current.data != older.data


def test_history_is_attenuated() -> None:
    current = render_frame(history_with(0, signal(0.9)), 80, 30, charset="ascii")
    middle = render_frame(history_with(16, signal(0.9)), 80, 30, charset="ascii")
    oldest = render_frame(history_with(31, signal(0.9)), 80, 30, charset="ascii")
    assert (
        max_level_above_axis(current) > max_level_above_axis(middle) > max_level_above_axis(oldest)
    )
    assert max_level(current) == len(RAMP) - 1


def test_block_trail_is_darker_than_current_line() -> None:
    current = render_frame(history_with(0, signal(0.9)), 80, 30)
    middle = render_frame(history_with(16, signal(0.9)), 80, 30)
    oldest = render_frame(history_with(31, signal(0.9)), 80, 30)
    assert (
        max_level_above_axis(current, BLOCK_RAMP)
        > max_level_above_axis(middle, BLOCK_RAMP)
        > max_level_above_axis(oldest, BLOCK_RAMP)
    )
    assert max_level(current, BLOCK_RAMP) == len(BLOCK_RAMP) - 1


def test_only_recent_trails_are_rendered() -> None:
    visible = render_frame(history_with(DEFAULT_TRAIL, signal()), 80, 30, charset="blocks")
    hidden = render_frame(history_with(DEFAULT_TRAIL + 1, signal()), 80, 30, charset="blocks")
    assert max_level_above_axis(visible, BLOCK_RAMP) > 0
    assert max_level_above_axis(hidden, BLOCK_RAMP) == 0


def test_trail_count_option() -> None:
    none = render_frame(history_with(1, signal()), 80, 30, charset="blocks", trail=0)
    one = render_frame(history_with(1, signal()), 80, 30, charset="blocks", trail=1)
    two = render_frame(history_with(2, signal()), 80, 30, charset="blocks", trail=1)
    assert max_level_above_axis(none, BLOCK_RAMP) == 0
    assert max_level_above_axis(one, BLOCK_RAMP) > 0
    assert max_level_above_axis(two, BLOCK_RAMP) == 0
    render_frame(history_with(1, signal()), 80, 30, trail=MAX_TRAIL)


@pytest.mark.parametrize("trail", [-1, MAX_TRAIL + 1, "x"])
def test_trail_count_is_validated(trail) -> None:
    with pytest.raises(ValueError):
        render_frame(history_with(0, signal()), 40, 12, trail=trail)


def test_sensitivity_changes_amplitude() -> None:
    def span(frame: AsciiFrame) -> int:
        axis = int(axis_row(frame.height))
        return max(axis - y for y in nonempty_rows(frame))

    base = render_frame(history_with(0, signal(0.5)), 80, 40, charset="ascii", sensitivity_db=0.0)
    louder = render_frame(history_with(0, signal(0.5)), 80, 40, charset="ascii", sensitivity_db=6.0)
    quieter = render_frame(
        history_with(0, signal(0.5)), 80, 40, charset="ascii", sensitivity_db=-6.0
    )
    assert span(louder) > span(base) > span(quieter)


def test_trail_decay_default_preserves_existing_look() -> None:
    implicit = render_frame(history_with(0, signal(0.5)), 80, 30)
    explicit = render_frame(
        history_with(0, signal(0.5)),
        80,
        30,
        trail_decay=TRAIL_DECAY_DEFAULT,
    )
    assert implicit.data == explicit.data


def test_trail_decay_controls_old_trails() -> None:
    default_old = render_frame(history_with(16, signal(0.9)), 80, 30, trail=MAX_TRAIL)
    no_decay_old = render_frame(
        history_with(16, signal(0.9)),
        80,
        30,
        trail=MAX_TRAIL,
        trail_decay=0.0,
    )
    default_far = render_frame(history_with(20, signal(0.9)), 80, 30, trail=MAX_TRAIL)
    strong_decay_far = render_frame(
        history_with(20, signal(0.9)),
        80,
        30,
        trail=MAX_TRAIL,
        trail_decay=1.0,
    )
    assert max_level_above_axis(no_decay_old, BLOCK_RAMP) > max_level_above_axis(
        default_old, BLOCK_RAMP
    )
    assert max_level_above_axis(strong_decay_far, BLOCK_RAMP) < max_level_above_axis(
        default_far, BLOCK_RAMP
    )


def test_trail_decay_does_not_change_trail_limit() -> None:
    hidden = render_frame(
        history_with(DEFAULT_TRAIL + 1, signal()),
        80,
        30,
        charset="blocks",
        trail_decay=0.0,
    )
    assert max_level_above_axis(hidden, BLOCK_RAMP) == 0


@pytest.mark.parametrize("value", [-0.1, 1.1, float("nan"), float("inf"), "x"])
def test_trail_decay_is_validated(value) -> None:
    with pytest.raises(ValueError):
        render_frame(history_with(0, signal()), 40, 12, trail_decay=value)


def test_new_render_parameters_work_together() -> None:
    frame = render_frame(
        history_with(0, signal(0.4)),
        80,
        30,
        sensitivity_db=5.0,
        charset="ascii",
        trail=20,
        trail_decay=0.8,
    )
    assert len(frame.data) == 80 * 30
    assert max_level(frame) > 0


def test_old_zero_rows_do_not_thicken_axis() -> None:
    only_current = render_frame(history_with(0, zeros()), 80, 30, charset="ascii")
    with_old_zeros = render_frame([zeros()] * HISTORY_ROWS, 80, 30, charset="ascii")
    assert only_current.data == with_old_zeros.data


def test_amplitude_scales_with_height() -> None:
    small = render_frame(history_with(0, signal(0.5)), 80, 20, charset="ascii")
    large = render_frame(history_with(0, signal(0.5)), 80, 40, charset="ascii")

    def span(frame: AsciiFrame) -> int:
        axis = int(axis_row(frame.height))
        rows = nonempty_rows(frame)
        return max(axis - y for y in rows)

    assert span(large) > span(small) * 1.7
    assert amplitude_cells(40) == pytest.approx(40 * AMPLITUDE_RATIO)


def test_axis_position_is_below_middle() -> None:
    for height in (10, 24, 60):
        assert axis_row(height) / (height - 1) == pytest.approx(AXIS_RATIO)
        assert axis_row(height) > height / 2 - 1


def test_tiny_terminal_sizes() -> None:
    for width, height in ((1, 1), (2, 2), (3, 1), (1, 8)):
        frame = render_frame([zeros()] * HISTORY_ROWS, width, height)
        assert len(frame.data) == width * height
        assert set(frame.data) <= set(BLOCK_RAMP)


def test_extreme_peaks_are_clipped_without_crash() -> None:
    for value in (10.0, -10.0, 1e9, -1e9):
        frame = render_frame(history_with(0, signal(value)), 80, 30, charset="ascii")
        assert len(frame.data) == 80 * 30
        assert all(ord(char) < 128 for char in frame.data)
        assert max_level(frame) <= len(RAMP) - 1


def test_invalid_rows_are_padded_and_sanitized() -> None:
    history = [
        [float("nan")] * POINTS,
        ["x"] * POINTS,
        [None] * POINTS,
        [1.0] * 10,
        None,
    ]
    frame = render_frame(history, 40, 12, charset="ascii")  # type: ignore[list-item]
    assert len(frame.data) == 40 * 12
    assert all(ord(char) < 128 for char in frame.data)


@pytest.mark.parametrize("width,height", [(0, 10), (10, 0), (-1, 5)])
def test_invalid_frame_size(width: int, height: int) -> None:
    with pytest.raises(ValueError):
        render_frame(history_with(0, signal()), width, height)


def test_hue_cycle_speed() -> None:
    assert hue_at(0.0) == pytest.approx(190.0)
    assert hue_at(1.0) == pytest.approx(195.1)
    assert hue_at(10.0) == pytest.approx(241.0)


def test_parse_color_formats() -> None:
    assert parse_color("auto") is None
    assert parse_color("") is None
    assert parse_color("cyan") == (0, 230, 255)
    assert parse_color("голубой") == (0, 230, 255)
    assert parse_color("amber") == (255, 190, 0)
    assert parse_color("сиреневый") == (170, 90, 255)
    assert parse_color("#ff7a00") == (255, 122, 0)
    assert parse_color("#f80") == (255, 136, 0)
    assert parse_color("rgb(1, 2, 3)") == (1, 2, 3)
    assert parse_color("1,2,3") == (1, 2, 3)
    assert parse_color("190") == hue_to_rgb(190)
    assert parse_color("360") == hue_to_rgb(0)


@pytest.mark.parametrize("value", ["nope", "999", "rgb(300,0,0)", "#gggggg", "1,2", "1,2,999"])
def test_parse_color_rejects_invalid_values(value: str) -> None:
    with pytest.raises(ValueError):
        parse_color(value)


def test_ansi_screen_fixed_color_stays_constant() -> None:
    output = io.BytesIO()
    screen = AnsiScreen(output, color=True, fixed_rgb=(10, 20, 30))
    frame = render_frame(history_with(0, signal()), 40, 12, charset="ascii")
    screen.draw(frame, 190.0)
    first = output.getvalue()
    assert b"\x1b[38;2;10;20;30m" in first
    start = len(first)
    assert screen.draw(frame, 270.0) == 0
    assert len(output.getvalue()) == start


def test_hue_to_rgb_is_in_range() -> None:
    for hue in (-90, 0, 190, 360, 720.5):
        red, green, blue = hue_to_rgb(hue)
        assert 0 <= red <= 255 and 0 <= green <= 255 and 0 <= blue <= 255
    assert hue_to_rgb(190) == (0, 191, 230)


def test_ansi_screen_skips_identical_frame() -> None:
    output = io.BytesIO()
    screen = AnsiScreen(output, color=True)
    frame = render_frame(history_with(0, signal()), 40, 12, charset="ascii")
    first = screen.draw(frame, 190.0)
    second = screen.draw(frame, 190.0)
    assert first > 0
    assert second == 0
    payload = output.getvalue()
    assert all(byte < 128 for byte in payload)
    assert b"\x1b[?1049" not in payload


def test_ansi_screen_diff_only_changed_rows() -> None:
    output = io.BytesIO()
    screen = AnsiScreen(output, color=True)
    frame1 = render_frame(history_with(0, zeros()), 40, 12, charset="ascii")
    screen.draw(frame1, 190.0)
    start = len(output.getvalue())
    frame2 = render_frame(history_with(0, signal(0.9)), 40, 12, charset="ascii")
    screen.draw(frame2, 190.0)
    diff = output.getvalue()[start:]
    assert diff
    assert all(byte < 128 for byte in diff)
    assert b"\x1b[2J" not in diff


def test_ansi_screen_repaints_on_color_change_without_clear() -> None:
    output = io.BytesIO()
    screen = AnsiScreen(output, color=True)
    frame = render_frame(history_with(0, signal()), 40, 12, charset="ascii")
    screen.draw(frame, 190.0)
    start = len(output.getvalue())
    screen.draw(frame, 190.7)
    repaint = output.getvalue()[start:]
    assert b"\x1b[38;2;" in repaint
    assert b"\x1b[2J" not in repaint
    assert b"@" in repaint


def _gradient_frame() -> AsciiFrame:
    builder = FrameBuilder(48000)
    row = builder.build(
        [math.sin(2.0 * math.pi * 80.0 * i / 48000) for i in range(builder.window_len)]
    )
    return render_frame([row] + [zeros()] * (HISTORY_ROWS - 1), 60, 24, charset="ascii")


def test_ansi_screen_gradient_modes_produce_multiple_colors() -> None:
    frame = _gradient_frame()
    for gradient in ("vertical", "vertical-mirror", "horizontal", "horizontal-mirror"):
        output = io.BytesIO()
        screen = AnsiScreen(output, color=True, gradient=gradient)
        screen.draw(frame, 190.0)
        payload = output.getvalue()
        colors = set(re.findall(rb"\x1b\[38;2;(\d+);(\d+);(\d+)m", payload))
        assert len(colors) > 1
        assert "█".encode() not in payload  # ASCII-кадр, не блоки


def test_ansi_screen_solid_uses_one_color() -> None:
    output = io.BytesIO()
    screen = AnsiScreen(output, color=True, gradient="none")
    screen.draw(_gradient_frame(), 190.0)
    payload = output.getvalue()
    colors = set(re.findall(rb"\x1b\[38;2;(\d+);(\d+);(\d+)m", payload))
    assert len(colors) == 1


def test_ansi_screen_gradient_validates_mode() -> None:
    with pytest.raises(ValueError):
        AnsiScreen(io.BytesIO(), gradient="diagonal")


def test_ansi_screen_gradient_without_color() -> None:
    output = io.BytesIO()
    screen = AnsiScreen(output, color=False, gradient="horizontal")
    screen.draw(_gradient_frame(), 190.0)
    assert b"\x1b[38;2;" not in output.getvalue()


def test_gradient_constants() -> None:
    assert "vertical" in GRADIENTS
    assert "vertical-mirror" in GRADIENTS
    assert "horizontal" in GRADIENTS
    assert "horizontal-mirror" in GRADIENTS


def test_ansi_screen_encodes_blocks_as_utf8() -> None:
    output = io.BytesIO()
    screen = AnsiScreen(output, color=True)
    frame = render_frame(history_with(0, signal()), 40, 12, charset="blocks")
    screen.draw(frame, 190.0)
    payload = output.getvalue()
    assert "█".encode() in payload
    assert b"\x1b[38;2;" in payload


def test_ansi_screen_does_not_draw_over_overlay_rect() -> None:
    output = io.BytesIO()
    screen = AnsiScreen(output, color=False)
    screen.draw(AsciiFrame(40, 12, " " * (40 * 12)), 190.0)
    screen.set_overlay_rect(0, 0, 12, 2)
    start = len(output.getvalue())
    screen.draw(AsciiFrame(40, 12, "X" * (40 * 12)), 190.0)
    diff = output.getvalue()[start:]
    assert b"\x1b[1;13H" in diff
    assert b"\x1b[2;13H" in diff
    assert b"\x1b[1;1H" not in diff
    assert b"\x1b[2;1H" not in diff
    assert b"\x1b[3;1H" in diff


def test_ansi_screen_overlay_can_be_cleared() -> None:
    output = io.BytesIO()
    screen = AnsiScreen(output, color=False)
    screen.set_overlay_rect(0, 0, 10, 2)
    screen.clear_overlay_rect()
    screen.force_repaint()
    screen.draw(AsciiFrame(40, 12, "X" * (40 * 12)), 190.0)
    assert b"\x1b[2J" in output.getvalue()
    assert b"\x1b[1;1H" in output.getvalue()


def test_ansi_screen_clears_on_resize() -> None:
    output = io.BytesIO()
    screen = AnsiScreen(output, color=True)
    screen.draw(render_frame(history_with(0, signal()), 40, 12), 190.0)
    start = len(output.getvalue())
    screen.draw(render_frame(history_with(0, signal()), 50, 14), 190.0)
    resized = output.getvalue()[start:]
    assert b"\x1b[2J" in resized


def test_ansi_screen_no_color() -> None:
    output = io.BytesIO()
    screen = AnsiScreen(output, color=False)
    screen.draw(render_frame(history_with(0, signal()), 40, 12), 190.0)
    screen.draw(render_frame(history_with(0, signal()), 40, 12), 250.0)
    payload = output.getvalue()
    assert b"\x1b[38;2;" not in payload


def test_frame_validates_data() -> None:
    with pytest.raises(ValueError):
        AsciiFrame(2, 2, b"abc")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        AsciiFrame(0, 2, "")
    with pytest.raises(ValueError):
        AsciiFrame(2, 2, "abc")


def test_low_and_high_frequency_rendering_differs() -> None:
    builder = FrameBuilder(48000)
    low_window = [math.sin(2.0 * math.pi * 80.0 * i / 48000) for i in range(builder.window_len)]
    high_window = [math.sin(2.0 * math.pi * 5000.0 * i / 48000) for i in range(builder.window_len)]
    low = render_frame([builder.build(low_window)] + [zeros()] * 31, 120, 36)
    high = render_frame([builder.build(high_window)] + [zeros()] * 31, 120, 36)
    assert low.data != high.data
    assert len(nonempty_rows(low)) <= len(nonempty_rows(high)) + 6
