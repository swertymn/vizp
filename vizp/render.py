"""Рендерер кадра и оптимизированный вывод ANSI в терминал.

Кадр — чистая перерисовка из истории: текущая линия и заданное число следов,
от старых к новым. Линия занимает одну ячейку по толщине. По умолчанию
используются блоки разной плотности (░▒▓█), для строгого ASCII есть режим
``charset="ascii"``. Вывод в терминал — только изменившиеся участки строк.
"""

from __future__ import annotations

import codecs
import colorsys
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass

from .dsp import HISTORY_ROWS, POINTS, sensitivity_gain

AXIS_RATIO = 0.545
AMPLITUDE_RATIO = 100.0 / 272.0
HUE_START = 190.0
HUE_DEG_PER_SEC = 5.1

# Плотность символов передаёт яркость. ASCII-режим сохраняет совместимость,
# блоки дают более «квадратную» и плотную картинку.
ASCII_RAMP = " .:-=+*#%@"
BLOCK_RAMP = " ░▒▓█"
CHARSETS = {"ascii": ASCII_RAMP, "blocks": BLOCK_RAMP}
DEFAULT_CHARSET = "blocks"
RAMP = ASCII_RAMP  # историческое имя для ASCII-режима
GRADIENTS = ("none", "vertical", "horizontal", "horizontal-mirror")
LINE_STYLES = ("full", "thin")
GRADIENT_SPREAD = 100.0
GRADIENT_BANDS = 24

COLOR_NAMES = {
    "red": (255, 0, 0),
    "green": (0, 255, 0),
    "blue": (0, 80, 255),
    "yellow": (255, 220, 0),
    "cyan": (0, 230, 255),
    "magenta": (255, 0, 220),
    "white": (235, 235, 235),
    "orange": (255, 140, 0),
    "purple": (150, 0, 255),
    "pink": (255, 70, 160),
    "teal": (0, 180, 160),
    "lime": (120, 255, 0),
    "aqua": (0, 230, 255),
    "gray": (150, 150, 150),
    "grey": (150, 150, 150),
}
COLOR_ALIASES = {
    "красный": "red",
    "зеленый": "green",
    "зелёный": "green",
    "синий": "blue",
    "желтый": "yellow",
    "жёлтый": "yellow",
    "циан": "cyan",
    "голубой": "cyan",
    "белый": "white",
    "оранжевый": "orange",
    "фиолетовый": "purple",
    "розовый": "pink",
    "бирюзовый": "teal",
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


def render_frame(
    history: Sequence[Sequence[float]],
    width: int,
    height: int,
    sensitivity_db: float = 0.0,
    charset: str = DEFAULT_CHARSET,
    trail: int = DEFAULT_TRAIL,
    trail_decay: float = TRAIL_DECAY_DEFAULT,
    line_style: str = "full",
) -> AsciiFrame:
    """Преобразует историю (возраст 0 — новая строка) в кадр.

    ``line_style="thin"`` рисует текущую линию полублоками ``▀``/``▄``
    с удвоенным вертикальным разрешением. Для ASCII-набора стиль
    игнорируется, чтобы кадр оставался строго ASCII.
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

    taps = _x_taps(width)
    field = bytearray(width * height)
    line_glyphs: dict[int, str] = {}
    axis = (height - 1) * AXIS_RATIO
    scale = height * AMPLITUDE_RATIO * sensitivity_gain(sensitivity_db)
    trail_exponent = TRAIL_DECAY_CURVE * decay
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
        t = abs(y - (height - 1) / 2.0) / ((height - 1) / 2.0)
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
            if base_hls is not None and self.gradient != "vertical"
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
        if self.gradient == "vertical":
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
    "AnsiScreen",
    "AsciiFrame",
    "amplitude_cells",
    "axis_row",
    "hue_at",
    "hue_to_rgb",
    "parse_color",
    "render_frame",
]
