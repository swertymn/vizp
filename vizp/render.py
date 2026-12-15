"""Рендерер кадра и оптимизированный вывод ANSI в терминал.

Кадр — чистая перерисовка из истории: текущая линия и заданное число следов,
от старых к новым. Стили ``wave``, ``bars``, ``radial``, ``dots`` и
``waterfall`` рисуют по истории; спектральные дополнительно используют снимок
спектра 32×32. По умолчанию применяются блоки и точечные символы разной
плотности, для строгого ASCII есть режим ``charset="ascii"``.
Вывод в терминал — только изменившиеся участки строк.
"""

from __future__ import annotations

import codecs
import colorsys
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass

from .dsp import HISTORY_ROWS, POINTS, SPECTRUM_BANDS, sensitivity_gain

AXIS_RATIO = 0.545
AMPLITUDE_RATIO = 100.0 / 272.0
HUE_START = 190.0
HUE_DEG_PER_SEC = 5.1

# Плотность символов передаёт яркость. ASCII-режим сохраняет совместимость,
# блоки дают более «квадратную» и плотную картинку.
ASCII_RAMP = " .:-=+*#%@"
BLOCK_RAMP = " ░▒▓█"
_LOWER_BLOCK_RAMP = " ▁▂▃▄▅▆▇█"
CHARSETS = {"ascii": ASCII_RAMP, "blocks": BLOCK_RAMP}
DEFAULT_CHARSET = "blocks"
RAMP = ASCII_RAMP  # историческое имя для ASCII-режима
GRADIENTS = ("none", "vertical", "vertical-mirror", "horizontal", "horizontal-mirror")
LINE_STYLES = ("full", "thin")
VISUAL_STYLES = ("wave", "bars", "radial", "dots", "waterfall")
GRADIENT_SPREAD = 100.0
GRADIENT_BANDS = 24

COLOR_NAMES = {
    "red": (255, 0, 0),
    "orange": (255, 140, 0),
    "amber": (255, 190, 0),
    "yellow": (255, 220, 0),
    "lime": (120, 255, 0),
    "green": (0, 255, 0),
    "mint": (0, 255, 150),
    "teal": (0, 180, 160),
    "cyan": (0, 230, 255),
    "sky": (80, 180, 255),
    "blue": (0, 80, 255),
    "indigo": (90, 80, 255),
    "violet": (170, 90, 255),
    "purple": (150, 0, 255),
    "magenta": (255, 0, 220),
    "pink": (255, 70, 160),
    "white": (235, 235, 235),
    "gray": (150, 150, 150),
    "aqua": (0, 230, 255),
    "grey": (150, 150, 150),
}
COLOR_ALIASES = {
    "красный": "red",
    "оранжевый": "orange",
    "янтарный": "amber",
    "желтый": "yellow",
    "жёлтый": "yellow",
    "лайм": "lime",
    "зеленый": "green",
    "зелёный": "green",
    "мятный": "mint",
    "бирюзовый": "teal",
    "циан": "cyan",
    "голубой": "cyan",
    "небесный": "sky",
    "синий": "blue",
    "индиго": "indigo",
    "сиреневый": "violet",
    "фиолетовый": "purple",
    "пурпурный": "magenta",
    "розовый": "pink",
    "белый": "white",
    "серый": "gray",
    "авто": "auto",
}

# След должен читаться как более тёмный тон, а не как вторая яркая линия.
TRAIL_BRIGHTNESS = 0.16
TRAIL_DECAY_DEFAULT = 0.5
TRAIL_DECAY_CURVE = 2.5
DEFAULT_TRAIL = 16
MAX_TRAIL = HISTORY_ROWS - 1

_ZERO_ROW = (0.0,) * POINTS
_WATERFALL_CURVE = tuple(round(255.0 * (value / 255.0) ** 1.1) for value in range(256))


def _build_waterfall_lookup(ramp: str) -> tuple[str, ...]:
    """Быстрый перевод яркости 0..1 в символ спектрограммы."""
    chars: list[str] = []
    for index in range(256):
        value = index / 255.0
        if value <= 0.05:
            chars.append(" ")
            continue
        mapped = (value - 0.05) / 0.95
        if mapped > 1.0:
            mapped = 1.0
        mapped = mapped**0.85
        level = min(3, max(1, math.ceil(mapped * 3.0)))
        chars.append(ramp[level])
    return tuple(chars)


_WATERFALL_LOOKUPS = {
    "ascii": _build_waterfall_lookup(" .:*"),
    "blocks": _build_waterfall_lookup(" ·•●"),
}


def parse_color(value: str) -> tuple[int, int, int] | None:
    """Разбирает --color. None означает автоматический hue-цикл."""
    text = str(value or "").strip().lower()
    if not text or text in {"auto", "default", "cycle"}:
        return None
    text = COLOR_ALIASES.get(text, text)
    if text in COLOR_NAMES:
        return COLOR_NAMES[text]

    if text.startswith("#"):
        raw = text[1:]
        if len(raw) == 3:
            raw = "".join(char * 2 for char in raw)
        if re.fullmatch(r"[0-9a-f]{6}", raw):
            return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16))

    match = re.fullmatch(r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", text)
    if match:
        channels = tuple(int(part) for part in match.groups())
        if all(0 <= channel <= 255 for channel in channels):
            return channels  # type: ignore[return-value]

    if "," in text:
        parts = [part.strip() for part in text.split(",")]
        if len(parts) == 3:
            try:
                channels = tuple(int(part) for part in parts)
            except ValueError:
                channels = ()
            if len(channels) == 3 and all(0 <= channel <= 255 for channel in channels):
                return channels  # type: ignore[return-value]

    try:
        hue = float(text)
    except ValueError:
        hue = -1.0
    if 0.0 <= hue <= 360.0:
        return hue_to_rgb(hue)

    raise ValueError(f"неизвестный цвет: {value}")


def _build_decode_table(ramp: str, thresholds: tuple[int, ...] | None = None) -> str:
    chars: list[str] = []
    for value in range(256):
        if thresholds is None:
            level = (value * (len(ramp) - 1) + 127) // 255
        else:
            level = 0
            for index, threshold in enumerate(thresholds):
                if value >= threshold:
                    level = index
        chars.append(ramp[level])
    return "".join(chars)


# Пороги для блоков подобраны так, чтобы след оставался заметно темнее
# текущей линии, но не исчезал из-за четырёх непустых уровней.
_DECODE_TABLES = {
    "ascii": _build_decode_table(ASCII_RAMP),
    "blocks": _build_decode_table(BLOCK_RAMP, (0, 5, 40, 130, 200)),
}

# Кэш выборки 50 точек по колонкам терминала: (i0, i1, доля между ними).
_X_CACHE: dict[int, tuple[tuple[int, int, float], ...]] = {}


def _x_taps(width: int) -> tuple[tuple[int, int, float], ...]:
    cached = _X_CACHE.get(width)
    if cached is not None:
        return cached
    taps: list[tuple[int, int, float]] = []
    if width <= 1:
        positions = [(POINTS - 1) * 0.5]
    else:
        positions = [(POINTS - 1) * x / (width - 1) for x in range(width)]
    for position in positions:
        i0 = int(position)
        if i0 >= POINTS - 1:
            i0 = POINTS - 2
            fraction = 1.0
        else:
            fraction = position - i0
        taps.append((i0, i0 + 1, fraction))
    result = tuple(taps)
    if len(_X_CACHE) > 32:
        _X_CACHE.clear()
    _X_CACHE[width] = result
    return result


@dataclass(frozen=True)
class AsciiFrame:
    width: int
    height: int
    data: str

    def __post_init__(self) -> None:
        if self.width < 1 or self.height < 1:
            raise ValueError("размер кадра должен быть положительным")
        if not isinstance(self.data, str):
            raise ValueError("данные кадра должны быть строкой")
        if len(self.data) != self.width * self.height:
            raise ValueError("длина данных кадра не совпадает с размером")

    def row(self, index: int) -> str:
        offset = index * self.width
        return self.data[offset : offset + self.width]


def next_visual_style(style: str) -> str:
    """Следующий стиль по кругу; неизвестный стиль считается wave."""
    try:
        index = VISUAL_STYLES.index(style)
    except ValueError:
        index = -1
    return VISUAL_STYLES[(index + 1) % len(VISUAL_STYLES)]


def _put_pixel(field: bytearray, width: int, height: int, x: int, y: int, value: int) -> None:
    if 0 <= x < width and 0 <= y < height:
        index = y * width + x
        if value > field[index]:
            field[index] = value


def _draw_line(
    field: bytearray,
    width: int,
    height: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    value: int,
) -> None:
    """Рисует отрезок по Брезенхему, не выходя за кадр."""
    dx = abs(x1 - x0)
    sx = 1 if x0 < x1 else -1
    dy = -abs(y1 - y0)
    sy = 1 if y0 < y1 else -1
    error = dx + dy
    while True:
        _put_pixel(field, width, height, x0, y0, value)
        if x0 == x1 and y0 == y1:
            break
        doubled = 2 * error
        if doubled >= dy:
            error += dy
            x0 += sx
        if doubled <= dx:
            error += dx
            y0 += sy


def _normalize_spectrum(
    spectrum: Sequence[Sequence[float]] | None,
    rows: Sequence[Sequence[float]],
) -> list[tuple[float, ...]]:
    """Приводит историю спектра к 32 полосам 0..1; без неё строит заглушку."""
    if spectrum:
        source = list(spectrum)[:HISTORY_ROWS]
        result: list[tuple[float, ...]] = []
        for row in source:
            values = [0.0] * SPECTRUM_BANDS
            try:
                length = len(row)
            except TypeError:
                length = 0
            for index in range(min(length, SPECTRUM_BANDS)):
                try:
                    value = float(row[index])
                except (TypeError, ValueError, IndexError, KeyError):
                    continue
                if math.isfinite(value):
                    values[index] = max(0.0, min(1.0, value))
            result.append(tuple(values))
        result.extend([(0.0,) * SPECTRUM_BANDS] * (HISTORY_ROWS - len(result)))
        return result

    result = []
    for row in rows:
        values = []
        for band in range(SPECTRUM_BANDS):
            start = band * POINTS // SPECTRUM_BANDS
            end = max(start + 1, (band + 1) * POINTS // SPECTRUM_BANDS)
            peak = max(abs(row[index]) for index in range(start, end))
            values.append(min(1.0, peak))
        result.append(tuple(values))
    return result


def _resample_bands(values: Sequence[float], count: int) -> list[float]:
    if count <= 0:
        return []
    source = list(values)
    if not source:
        return [0.0] * count
    if count == 1:
        return [sum(source) / len(source)]
    if count >= len(source):
        last = len(source) - 1
        result: list[float] = []
        for index in range(count):
            position = index * last / (count - 1)
            low = int(position)
            high = min(low + 1, last)
            fraction = position - low
            result.append(source[low] * (1.0 - fraction) + source[high] * fraction)
        return result
    result = []
    length = len(source)
    for index in range(count):
        start = index * length // count
        end = max(start + 1, (index + 1) * length // count)
        chunk = source[start:end]
        result.append(sum(chunk) / len(chunk))
    return result


def _smooth_bands(values: Sequence[float]) -> list[float]:
    length = len(values)
    if length < 3:
        return list(values)
    result: list[float] = []
    for index, value in enumerate(values):
        left = values[index - 1] if index > 0 else value
        right = values[index + 1] if index + 1 < length else value
        result.append((left + 2.0 * value + right) * 0.25)
    return result


def _spectrum_envelope(
    spectrum_rows: Sequence[Sequence[float]],
    band_count: int,
    gain: float,
    trail_count: int,
    trail_decay: float,
    with_peaks: bool = True,
) -> tuple[list[float], list[float], list[list[float]]]:
    """Сглаживает полосы по частоте и времени и считает затухающие пики."""
    resampled = [_smooth_bands(_resample_bands(row, band_count)) for row in spectrum_rows]
    decay = max(0.0, min(1.0, trail_decay))
    attack = 0.24
    release = 0.07 + 0.12 * (1.0 - decay)
    peak_ages = min(HISTORY_ROWS, max(1, trail_count + 1))
    decay_speed = 0.5 + decay
    levels: list[float] = []
    peaks: list[float] = []
    for band in range(band_count):
        level = 0.0
        for age in range(HISTORY_ROWS - 1, -1, -1):
            sample = resampled[age][band]
            alpha = attack if sample > level else release
            level += (sample - level) * alpha
        level = max(0.0, min(1.0, level * gain))
        levels.append(level)
        if not with_peaks:
            peaks.append(level)
            continue
        peak = 0.0
        for age in range(peak_ages):
            factor = 1.0 - (age * decay_speed) / peak_ages
            if factor <= 0.0:
                break
            value = resampled[age][band] * factor
            if value > peak:
                peak = value
        peaks.append(max(level, max(0.0, min(1.0, peak * gain))))
    return levels, peaks, resampled


def _render_bars(
    spectrum_rows: Sequence[Sequence[float]],
    width: int,
    height: int,
    gain: float,
    trail_count: int,
    trail_decay: float,
    charset: str,
) -> AsciiFrame:
    """Полноэкранный спектральный эквалайзер с плавными верхушками."""
    bar_width = 3 if width >= 16 else 2 if width >= 8 else 1
    if bar_width == 1:
        bar_count = max(1, width)
        bar_widths = [1] * bar_count
        gap_widths: list[int] = []
    else:
        slot_width = bar_width + 1
        bar_count = max(1, (width + 1) // slot_width)
        bar_widths = [bar_width] * bar_count
        gap_widths = [1] * (bar_count - 1)
        used = sum(bar_widths) + sum(gap_widths)
        leftover = width - used
        if leftover == 1:
            bar_widths[bar_count // 2] += 1
        elif leftover == 2:
            bar_widths[0] += 1
            bar_widths[-1] += 1
        elif leftover == 3:
            bar_widths[0] += 1
            bar_widths[bar_count // 2] += 1
            bar_widths[-1] += 1

    base_levels, _, _ = _spectrum_envelope(
        spectrum_rows, SPECTRUM_BANDS, gain, trail_count, trail_decay, with_peaks=False
    )
    levels = _resample_bands(base_levels, bar_count)
    grid = [" "] * (width * height)
    ascii_mode = charset == "ascii"

    x_positions: list[int] = []
    cursor = 0
    for index in range(bar_count):
        x_positions.append(cursor)
        cursor += bar_widths[index]
        if gap_widths and index < bar_count - 1:
            cursor += gap_widths[index]

    for index in range(bar_count):
        x0 = x_positions[index]
        x1 = min(width, x0 + bar_widths[index])
        if x0 >= width:
            continue
        level = max(0.0, min(1.0, levels[index]))

        if ascii_mode:
            cells = round(level * height)
            for row_from_bottom in range(cells):
                y = height - 1 - row_from_bottom
                for x in range(x0, x1):
                    grid[y * width + x] = "#"
        else:
            units = round(level * height * 8.0)
            full_cells, remainder = divmod(units, 8)
            for row_from_bottom in range(full_cells):
                y = height - 1 - row_from_bottom
                for x in range(x0, x1):
                    grid[y * width + x] = "█"
            if remainder and full_cells < height:
                glyph = _LOWER_BLOCK_RAMP[remainder]
                y = height - 1 - full_cells
                for x in range(x0, x1):
                    grid[y * width + x] = glyph

    return AsciiFrame(width, height, "".join(grid))


_RADIAL_BANDS = 16
_RADIAL_SAMPLE = tuple[int, int, float, float]  # low, high, fraction, threshold
_RADIAL_CELL = tuple[_RADIAL_SAMPLE | None, _RADIAL_SAMPLE | None, bool]
_RADIAL_CACHE: dict[tuple[int, int], list[list[_RADIAL_CELL]]] = {}


def _radial_geometry(width: int, height: int) -> list[list[_RADIAL_CELL]]:
    """Кэширует полярную геометрию кадра: две полуячейки и rim-кольцо."""
    key = (width, height)
    cached = _RADIAL_CACHE.get(key)
    if cached is not None:
        return cached

    tau = 2.0 * math.pi
    radius = max(0.25, min(height * 0.46, width * 0.23))
    base = radius * 0.20
    outer = radius * 0.88
    rim = radius * 0.96
    denominator = outer - base
    center_x = width * 0.25
    center_y = height * 0.5
    ring_cells: set[tuple[int, int]] = set()
    if width > 2 and height > 2:
        center_col = (width - 1) / 2.0
        center_row = (height - 1) / 2.0
        radius_cols = max(1.0, rim * 2.0)
        radius_rows = max(1.0, rim)
        steps = max(64, round(12.0 * max(radius_cols, radius_rows)))
        for step in range(steps):
            angle = tau * step / steps
            ring_x = round(center_col + math.cos(angle) * radius_cols)
            ring_y = round(center_row + math.sin(angle) * radius_rows)
            for point_x, point_y in (
                (ring_x, ring_y),
                (width - 1 - ring_x, ring_y),
                (ring_x, height - 1 - ring_y),
                (width - 1 - ring_x, height - 1 - ring_y),
            ):
                if 0 <= point_x < width and 0 <= point_y < height:
                    ring_cells.add((point_x, point_y))
    geometry: list[list[_RADIAL_CELL]] = []

    for y in range(height):
        row: list[_RADIAL_CELL] = []
        for x in range(width):
            cell_center_x = (x + 0.5) * 0.5 - center_x
            ring = (x, y) in ring_cells
            samples: list[_RADIAL_SAMPLE | None] = []
            for sub in (0, 1):
                px = cell_center_x
                py = y + 0.25 + 0.5 * sub - center_y
                r = math.hypot(px, py)
                if r > outer:
                    samples.append(None)
                    continue
                theta = (math.atan2(px, -py) + tau) % tau
                t = theta / tau
                u = (t * 2.0) % 1.0
                factor = 1.0 - abs(2.0 * u - 1.0)
                position = factor * (_RADIAL_BANDS - 1)
                if position >= _RADIAL_BANDS - 1:
                    low = high = _RADIAL_BANDS - 1
                    fraction = 0.0
                else:
                    low = int(position)
                    high = low + 1
                    fraction = position - low
                    fraction = fraction * fraction * (3.0 - 2.0 * fraction)
                threshold = (r - base) / denominator
                samples.append((low, high, fraction, max(0.0, threshold)))
            row.append((samples[0], samples[1], ring))
        geometry.append(row)

    if len(_RADIAL_CACHE) > 16:
        _RADIAL_CACHE.clear()
    _RADIAL_CACHE[key] = geometry
    return geometry


def _render_radial(
    spectrum_rows: Sequence[Sequence[float]],
    width: int,
    height: int,
    gain: float,
    trail_count: int,
    trail_decay: float,
    charset: str,
) -> AsciiFrame:
    """Симметричный полярный спектр: плавная залитая форма и тусклое кольцо."""
    levels, _, _ = _spectrum_envelope(
        spectrum_rows, _RADIAL_BANDS, gain, trail_count, trail_decay, with_peaks=False
    )
    mapped = [max(0.0, min(1.0, (level - 0.03) / 0.97)) ** 0.78 for level in levels]
    ascii_mode = charset == "ascii"
    geometry = _radial_geometry(width, height)
    grid: list[str] = []

    for row_cells in geometry:
        chars: list[str] = []
        for top_sample, bottom_sample, ring in row_cells:
            top = False
            bottom = False
            if top_sample is not None:
                low, high, fraction, threshold = top_sample
                top = mapped[low] + (mapped[high] - mapped[low]) * fraction >= threshold
            if bottom_sample is not None:
                low, high, fraction, threshold = bottom_sample
                bottom = mapped[low] + (mapped[high] - mapped[low]) * fraction >= threshold
            if ascii_mode:
                if top or bottom:
                    chars.append("#")
                elif ring:
                    chars.append(".")
                else:
                    chars.append(" ")
            elif top and bottom:
                chars.append("█")
            elif top:
                chars.append("▀")
            elif bottom:
                chars.append("▄")
            elif ring:
                chars.append("░")
            else:
                chars.append(" ")
        grid.append("".join(chars))

    return AsciiFrame(width, height, "".join(grid))


def _dot_positions(width: int, count: int) -> list[int]:
    """Позиции точек, заполняющие всю ширину кадра."""
    if count <= 0:
        return []
    positions = [0]
    for index in range(1, count):
        step = 2
        if width % 2 == 0 and index == count - 1:
            step = 3
        positions.append(positions[-1] + step)
    return positions


def _render_dots(
    spectrum_rows: Sequence[Sequence[float]],
    width: int,
    height: int,
    gain: float,
    trail_count: int,
    trail_decay: float,
    charset: str,
) -> AsciiFrame:
    """Точечная LED-матрица: ровные столбцы и падающие пики."""
    dot_cols = max(1, (width + 1) // 2)
    base_levels, base_peaks, _ = _spectrum_envelope(
        spectrum_rows, SPECTRUM_BANDS, gain, trail_count, trail_decay
    )
    levels = _resample_bands(base_levels, dot_cols)
    peaks = _resample_bands(base_peaks, dot_cols)
    grid = [" "] * (width * height)
    ascii_mode = charset == "ascii"
    dot = "*" if ascii_mode else "•"
    peak_dot = "#" if ascii_mode else "●"
    positions = _dot_positions(width, dot_cols)

    for col in range(dot_cols):
        x = positions[col]
        if x >= width:
            break
        level = max(0.0, min(1.0, (levels[col] - 0.02) / 0.98))
        peak = max(0.0, min(1.0, (peaks[col] - 0.02) / 0.98))
        dots = round(level * height)
        for row_from_bottom in range(dots):
            y = height - 1 - row_from_bottom
            grid[y * width + x] = dot
        if peak > level + 0.035:
            peak_dots = round(peak * height)
            if peak_dots > dots:
                y = height - peak_dots
                if 0 <= y < height:
                    grid[y * width + x] = peak_dot

    return AsciiFrame(width, height, "".join(grid))


def _render_waterfall(
    spectrum_rows: Sequence[Sequence[float]],
    width: int,
    height: int,
    gain: float,
    trail_decay: float,
    charset: str,
) -> AsciiFrame:
    """Точечная спектрограмма: время по X, частота по Y, точки разной плотности."""
    prepared = [_smooth_bands(_smooth_bands(list(row))) for row in spectrum_rows[:HISTORY_ROWS]]
    while len(prepared) < HISTORY_ROWS:
        prepared.append([0.0] * SPECTRUM_BANDS)
    timed: list[list[float]] = []
    for age in range(HISTORY_ROWS):
        previous = prepared[max(0, age - 1)]
        current = prepared[age]
        following = prepared[min(HISTORY_ROWS - 1, age + 1)]
        timed.append(
            [
                0.25 * previous[band] + 0.5 * current[band] + 0.25 * following[band]
                for band in range(SPECTRUM_BANDS)
            ]
        )

    dot_cols = max(1, (width + 1) // 2)
    positions = _dot_positions(width, dot_cols)
    lookup = _WATERFALL_LOOKUPS[charset]
    max_age = HISTORY_ROWS - 1
    fade_strength = 0.35 + 0.35 * max(0.0, min(1.0, trail_decay))
    age_taps: list[tuple[int, int, float, float]] = []
    for col in range(dot_cols):
        age_position = (1.0 - col / (dot_cols - 1)) * max_age if dot_cols > 1 else 0.0
        low = int(age_position)
        fraction = age_position - low
        high = min(max_age, low + 1)
        age_norm = age_position / max_age if max_age else 0.0
        fade = max(0.35, 1.0 - age_norm * fade_strength)
        age_taps.append((low, high, fraction, fade))

    band_taps: list[tuple[int, int, float]] = []
    for y in range(height):
        if height > 1:
            band_position = (height - 1 - y) / (height - 1) * (SPECTRUM_BANDS - 1)
        else:
            band_position = (SPECTRUM_BANDS - 1) * 0.5
        low = int(band_position)
        high = min(SPECTRUM_BANDS - 1, low + 1)
        band_taps.append((low, high, band_position - low))

    grid = [" "] * (width * height)
    for col, (age_low, age_high, age_fraction, fade) in enumerate(age_taps):
        x = positions[col]
        if x >= width:
            break
        row_low = timed[age_low]
        row_high = timed[age_high]
        blended = [
            row_low[band] + (row_high[band] - row_low[band]) * age_fraction
            for band in range(SPECTRUM_BANDS)
        ]
        fade_gain = gain * fade
        cell_y = x
        for y in range(height):
            band_low, band_high, band_fraction = band_taps[y]
            value = blended[band_low]
            if band_high != band_low:
                value += (blended[band_high] - value) * band_fraction
            value *= fade_gain
            if value > 0.0:
                glyph = lookup[255] if value >= 1.0 else lookup[int(value * 255.0)]
                if glyph != " ":
                    grid[cell_y] = glyph
            cell_y += width

    return AsciiFrame(width, height, "".join(grid))


def render_frame(
    history: Sequence[Sequence[float]],
    width: int,
    height: int,
    sensitivity_db: float = 0.0,
    charset: str = DEFAULT_CHARSET,
    trail: int = DEFAULT_TRAIL,
    trail_decay: float = TRAIL_DECAY_DEFAULT,
    line_style: str = "full",
    style: str = "wave",
    spectrum: Sequence[Sequence[float]] | None = None,
) -> AsciiFrame:
    """Преобразует историю (возраст 0 — новая строка) в кадр.

    ``style`` выбирает визуализацию: wave, bars, radial, dots, waterfall.
    Для спектральных стилей ``spectrum`` — история 32 полос (возраст 0 —
    новая); без неё строится приблизительная заглушка из строк.
    ``line_style="thin"`` действует на классическую волну и рисует текущую
    линию полублоками ``▀``/``▄``. Для ASCII-набора стиль игнорируется,
    чтобы кадр оставался строго ASCII.
    """
    if width < 1 or height < 1:
        raise ValueError("размер кадра должен быть положительным")
    try:
        trail_count = int(trail)
    except (TypeError, ValueError):
        raise ValueError("trail должен быть целым числом") from None
    if not 0 <= trail_count <= MAX_TRAIL:
        raise ValueError(f"trail должен быть в диапазоне 0..{MAX_TRAIL}")
    try:
        decay = float(trail_decay)
    except (TypeError, ValueError):
        raise ValueError("trail_decay должен быть числом 0..1") from None
    if not math.isfinite(decay) or not 0.0 <= decay <= 1.0:
        raise ValueError("trail_decay должен быть в диапазоне 0..1")
    if line_style not in LINE_STYLES:
        raise ValueError(f"неизвестный стиль линии: {line_style}")
    if style not in VISUAL_STYLES:
        raise ValueError(f"неизвестный стиль визуализации: {style}")
    try:
        decode_table = _DECODE_TABLES[charset]
    except KeyError:
        raise ValueError(f"неизвестный набор символов: {charset}") from None

    source = list(history or ())[:HISTORY_ROWS]
    rows: list[tuple[float, ...]] = []
    for row in source:
        values = [0.0] * POINTS
        try:
            length = len(row)
        except TypeError:
            length = 0
        for i in range(min(length, POINTS)):
            try:
                number = float(row[i])
            except (TypeError, ValueError, IndexError, KeyError):
                continue
            if math.isfinite(number):
                values[i] = number
        rows.append(tuple(values))
    rows.extend([_ZERO_ROW] * (HISTORY_ROWS - len(rows)))

    gain = sensitivity_gain(sensitivity_db)
    trail_exponent = TRAIL_DECAY_CURVE * decay
    if style != "wave":
        spectrum_rows = _normalize_spectrum(spectrum, rows)
        if style == "bars":
            return _render_bars(spectrum_rows, width, height, gain, trail_count, decay, charset)
        if style == "radial":
            return _render_radial(spectrum_rows, width, height, gain, trail_count, decay, charset)
        if style == "dots":
            return _render_dots(spectrum_rows, width, height, gain, trail_count, decay, charset)
        return _render_waterfall(spectrum_rows, width, height, gain, decay, charset)

    taps = _x_taps(width)
    field = bytearray(width * height)
    line_glyphs: dict[int, str] = {}
    axis = (height - 1) * AXIS_RATIO
    scale = height * AMPLITUDE_RATIO * gain
    thin_line = line_style == "thin" and charset == "blocks"

    for age in range(HISTORY_ROWS - 1, -1, -1):
        if age > trail_count:
            continue
        row = rows[age]
        if age > 0 and not any(row):
            # Нулевые старые строки рисуются на оси; их перекрывает текущая.
            continue
        if age == 0:
            attenuation = 1.0
        else:
            k = (HISTORY_ROWS - age) / HISTORY_ROWS
            attenuation = TRAIL_BRIGHTNESS * (k**trail_exponent)
            if attenuation < 0.01:
                continue
        core = int(255.0 * attenuation)
        if core <= 0:
            continue
        thin_row = thin_line and age == 0
        # Тонкая линия соединяется более тусклыми блоками, чтобы не выглядеть толще.
        join = max(1, (core * (3 if thin_row else 4)) // 5)
        previous_y: int | None = None

        for x, (i0, i1, fraction) in enumerate(taps):
            value = row[i0] + (row[i1] - row[i0]) * fraction
            y = axis - value * scale
            if not (-1.0 <= y <= height):
                previous_y = None
                continue
            if thin_row:
                if not (0.0 <= y < height):
                    previous_y = None
                    continue
                yi = math.floor(y)
                glyph = "▀" if y - yi < 0.5 else "▄"
            else:
                yi = int(y + 0.5) if y >= 0.0 else int(y - 0.5)
                glyph = ""

            if previous_y is not None and abs(yi - previous_y) > 1:
                start = min(yi, previous_y) + 1
                stop = max(yi, previous_y)
                for yy in range(start, stop):
                    if 0 <= yy < height:
                        index = yy * width + x
                        if join > field[index]:
                            field[index] = join

            if 0 <= yi < height:
                index = yi * width + x
                if core > field[index]:
                    field[index] = core
                if glyph:
                    line_glyphs[index] = glyph
            previous_y = yi

    data = codecs.charmap_decode(bytes(field), "strict", decode_table)[0]
    if line_glyphs:
        chars = list(data)
        for index, glyph in line_glyphs.items():
            chars[index] = glyph
        data = "".join(chars)
    return AsciiFrame(width, height, data)


def hue_to_rgb(hue: float, lightness: float = 0.45) -> tuple[int, int, int]:
    red, green, blue = colorsys.hls_to_rgb((hue % 360.0) / 360.0, lightness, 1.0)
    return (
        max(0, min(255, round(red * 255))),
        max(0, min(255, round(green * 255))),
        max(0, min(255, round(blue * 255))),
    )


class AnsiScreen:
    """Дифференциальный вывод кадра. Только изменившиеся участки строк."""

    def __init__(
        self,
        output,
        color: bool = True,
        fixed_rgb: tuple[int, int, int] | None = None,
        gradient: str = "none",
    ) -> None:
        if gradient not in GRADIENTS:
            raise ValueError(f"неизвестный градиент: {gradient}")
        self.output = output
        self.color = color
        self.fixed_rgb = fixed_rgb
        self.gradient = gradient
        self._previous: str | None = None
        self._width = 0
        self._height = 0
        self._color_step: int | None = None
        self._overlay_rect: tuple[int, int, int, int] | None = None
        self.bytes_written = 0
        self.frames_drawn = 0
        self.full_repaints = 0

    def set_overlay_rect(self, x: int, y: int, width: int, height: int) -> None:
        """Защищает прямоугольник (например, панель F1) от перерисовки кадра."""
        self._overlay_rect = (max(0, x), max(0, y), max(0, width), max(0, height))

    def clear_overlay_rect(self) -> None:
        self._overlay_rect = None

    def _clip_span(self, y: int, start: int, end: int) -> list[tuple[int, int]]:
        """Убирает из полуинтервала [start, end) защищённую область."""
        rect = self._overlay_rect
        if rect is None or end <= start:
            return [(start, end)] if end > start else []
        x, top, width, height = rect
        right = x + width
        if width <= 0 or height <= 0 or not top <= y < top + height:
            return [(start, end)]
        if end <= x or start >= right:
            return [(start, end)]
        spans: list[tuple[int, int]] = []
        if start < x:
            spans.append((start, min(end, x)))
        if end > right:
            spans.append((max(start, right), end))
        return [(left, right_edge) for left, right_edge in spans if right_edge > left]

    def force_repaint(self) -> None:
        self._previous = None
        self._width = 0
        self._height = 0
        self._color_step = None

    def color_sequence(self, hue: float) -> bytes:
        """SGR текущего базового цвета; нужен после временной панели."""
        if not self.color:
            return b"\x1b[0m"
        return self._sgr(self._base_hls(hue))

    def _base_hls(self, hue: float) -> tuple[float, float, float]:
        if self.fixed_rgb is not None:
            red, green, blue = self.fixed_rgb
            return colorsys.rgb_to_hls(red / 255.0, green / 255.0, blue / 255.0)
        return ((hue % 360.0) / 360.0, 0.45, 1.0)

    @staticmethod
    def _sgr(hls: tuple[float, float, float], offset: float = 0.0) -> bytes:
        hue_value, lightness, saturation = hls
        red, green, blue = colorsys.hls_to_rgb(
            (hue_value + offset / 360.0) % 1.0, lightness, saturation
        )
        return (f"\x1b[38;2;{round(red * 255)};{round(green * 255)};{round(blue * 255)}m").encode(
            "ascii"
        )

    def _band_sgrs(self, base_hls: tuple[float, float, float]) -> list[bytes]:
        result: list[bytes] = []
        mirrored = self.gradient == "horizontal-mirror"
        for index in range(GRADIENT_BANDS):
            t = (index + 0.5) / GRADIENT_BANDS
            offset = GRADIENT_SPREAD * t if mirrored else (t - 0.5) * GRADIENT_SPREAD
            result.append(self._sgr(base_hls, offset))
        return result

    def _band_at(self, x: int, width: int) -> int:
        if width <= 1:
            return 0
        if self.gradient == "horizontal-mirror":
            half = (width - 1) / 2.0
            t = abs(x - half) / half
        else:
            t = x / (width - 1)
        return min(GRADIENT_BANDS - 1, int(t * GRADIENT_BANDS))

    def _row_sgr(self, base_hls: tuple[float, float, float], y: int, height: int) -> bytes:
        if height <= 1:
            return self._sgr(base_hls)
        if self.gradient == "vertical-mirror":
            t = abs(y - (height - 1) / 2.0) / ((height - 1) / 2.0)
        else:
            t = y / (height - 1)
        return self._sgr(base_hls, GRADIENT_SPREAD * t)

    def draw(self, frame: AsciiFrame, hue: float) -> int:
        color_step = 0 if self.fixed_rgb is not None else int((hue % 360.0) * 2.0) % 720
        size_changed = frame.width != self._width or frame.height != self._height
        first_draw = self._previous is None
        color_changed = self.color and (self._color_step is None or color_step != self._color_step)
        content_changed = frame.data != self._previous
        gradient = self.gradient != "none" and self.color
        base_hls = self._base_hls(hue) if gradient else None
        band_sgrs = (
            self._band_sgrs(base_hls)
            if base_hls is not None and self.gradient not in ("vertical", "vertical-mirror")
            else None
        )

        if not (first_draw or size_changed or color_changed or content_changed):
            return 0

        chunks: list[bytes] = []
        if self.color and not gradient and (color_changed or first_draw):
            chunks.append(self._sgr(self._base_hls(hue)))

        clear = first_draw or size_changed
        if clear:
            chunks.append(b"\x1b[2J")
            self.full_repaints += 1

        # Если цвет изменился, сначала обычный diff (он затрёт исчезнувшие
        # символы пробелами), затем перекрасим все видимые символы заново.
        if content_changed and not clear:
            self._append_diff(chunks, frame, self._previous, base_hls, band_sgrs)

        if clear or color_changed:
            self._append_repaint(chunks, frame, base_hls, band_sgrs)
            if color_changed and not clear:
                self.full_repaints += 1

        if chunks:
            payload = b"".join(chunks)
            self.output.write(payload)
            self.output.flush()
            self.bytes_written += len(payload)
            self.frames_drawn += 1

        self._previous = frame.data
        self._width = frame.width
        self._height = frame.height
        if self.color:
            self._color_step = color_step
        return len(payload) if chunks else 0

    def _append_segment(
        self,
        chunks: list[bytes],
        row: str,
        start: int,
        end: int,
        y: int,
        frame: AsciiFrame,
        base_hls: tuple[float, float, float] | None,
        band_sgrs: list[bytes] | None,
    ) -> None:
        if not self.color or base_hls is None:
            chunks.append(row[start:end].encode("utf-8"))
            return
        if self.gradient in ("vertical", "vertical-mirror"):
            chunks.append(self._row_sgr(base_hls, y, frame.height))
            chunks.append(row[start:end].encode("utf-8"))
            return

        assert band_sgrs is not None
        x = start
        while x < end:
            band = self._band_at(x, frame.width)
            next_x = x + 1
            while next_x < end and self._band_at(next_x, frame.width) == band:
                next_x += 1
            chunks.append(band_sgrs[band])
            chunks.append(row[x:next_x].encode("utf-8"))
            x = next_x

    def _append_diff(
        self,
        chunks: list[bytes],
        frame: AsciiFrame,
        previous: str,
        base_hls: tuple[float, float, float] | None,
        band_sgrs: list[bytes] | None,
    ) -> None:
        width = frame.width
        for y in range(frame.height):
            offset = y * width
            new_row = frame.data[offset : offset + width]
            old_row = previous[offset : offset + width]
            if new_row == old_row:
                continue
            first = 0
            while new_row[first] == old_row[first]:
                first += 1
            last = width - 1
            while new_row[last] == old_row[last]:
                last -= 1
            for start, end in self._clip_span(y, first, last + 1):
                chunks.append(f"\x1b[{y + 1};{start + 1}H".encode("ascii"))
                self._append_segment(chunks, new_row, start, end, y, frame, base_hls, band_sgrs)

    def _append_repaint(
        self,
        chunks: list[bytes],
        frame: AsciiFrame,
        base_hls: tuple[float, float, float] | None,
        band_sgrs: list[bytes] | None,
    ) -> None:
        width = frame.width
        for y in range(frame.height):
            offset = y * width
            row = frame.data[offset : offset + width]
            stripped = row.strip(" ")
            if not stripped:
                continue
            start = len(row) - len(row.lstrip(" "))
            end = start + len(stripped)
            for span_start, span_end in self._clip_span(y, start, end):
                chunks.append(f"\x1b[{y + 1};{span_start + 1}H".encode("ascii"))
                self._append_segment(
                    chunks, row, span_start, span_end, y, frame, base_hls, band_sgrs
                )


def hue_at(elapsed: float, start: float = HUE_START) -> float:
    """Медленный независимый от звука hue-цикл."""
    return (start + elapsed * HUE_DEG_PER_SEC) % 360.0


def amplitude_cells(height: int, sensitivity_db: float = 0.0) -> float:
    """Максимальное отклонение в строках терминала."""
    return height * AMPLITUDE_RATIO * sensitivity_gain(sensitivity_db)


def axis_row(height: int) -> float:
    return (height - 1) * AXIS_RATIO


__all__ = [
    "AMPLITUDE_RATIO",
    "ASCII_RAMP",
    "AXIS_RATIO",
    "BLOCK_RAMP",
    "CHARSETS",
    "COLOR_ALIASES",
    "COLOR_NAMES",
    "DEFAULT_CHARSET",
    "DEFAULT_TRAIL",
    "GRADIENTS",
    "GRADIENT_BANDS",
    "GRADIENT_SPREAD",
    "HUE_DEG_PER_SEC",
    "HUE_START",
    "MAX_TRAIL",
    "RAMP",
    "TRAIL_DECAY_CURVE",
    "TRAIL_DECAY_DEFAULT",
    "VISUAL_STYLES",
    "AnsiScreen",
    "AsciiFrame",
    "amplitude_cells",
    "axis_row",
    "hue_at",
    "hue_to_rgb",
    "next_visual_style",
    "parse_color",
    "render_frame",
]
