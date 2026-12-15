"""Настройки, доступные по F1 во время работы vizp.

Цвет и градиент хранятся отдельно для каждого визуализатора.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar

from .render import (
    DEFAULT_CHARSET,
    DEFAULT_TRAIL,
    GRADIENTS,
    LINE_STYLES,
    MAX_TRAIL,
    TRAIL_DECAY_DEFAULT,
    VISUAL_STYLES,
    parse_color,
)

SENSITIVITY_MIN = -20.0
SENSITIVITY_MAX = 20.0
SMOOTH_STEP = 0.1
DECAY_STEP = 0.05
FPS_OPTIONS = (30, 60, 90, 120, 144)
CHARSET_OPTIONS = ("blocks", "ascii")
GRADIENT_OPTIONS = GRADIENTS
PANEL_WIDTH = 58
PANEL_HEIGHT = 13
PANEL_LABEL_WIDTH = 21

GRADIENT_LABELS = {
    "none": "none / нет",
    "vertical": "vertical / верт.",
    "vertical-mirror": "vert. mirror / верт. зерк.",
    "horizontal": "horizontal / гориз.",
    "horizontal-mirror": "horiz. mirror / гориз. зерк.",
}
CHARSET_LABELS = {"blocks": "blocks / блоки", "ascii": "ascii / ASCII"}
LINE_LABELS = {"full": "full / полная", "thin": "thin / тонкая"}
STYLE_LABELS = {
    "wave": "wave / волна",
    "bars": "bars / столбцы",
    "radial": "radial / круг",
    "dots": "dots / точки",
    "waterfall": "waterfall / водопад",
}
COLOR_LABELS = {
    "auto": "auto / авто",
    "red": "red / красный",
    "orange": "orange / оранжевый",
    "amber": "amber / янтарный",
    "yellow": "yellow / жёлтый",
    "lime": "lime / лайм",
    "green": "green / зелёный",
    "mint": "mint / мятный",
    "teal": "teal / бирюзовый",
    "cyan": "cyan / циан",
    "sky": "sky / небесный",
    "blue": "blue / синий",
    "indigo": "indigo / индиго",
    "violet": "violet / сиреневый",
    "purple": "purple / фиолетовый",
    "magenta": "magenta / пурпурный",
    "pink": "pink / розовый",
    "white": "white / белый",
    "gray": "gray / серый",
}
COLOR_OPTIONS = tuple(COLOR_LABELS)

DEFAULT_STYLE_COLORS = {
    "wave": "auto",
    "bars": "cyan",
    "radial": "magenta",
    "dots": "lime",
    "waterfall": "yellow",
}
DEFAULT_STYLE_GRADIENTS = {
    "wave": "none",
    "bars": "vertical",
    "radial": "vertical-mirror",
    "dots": "horizontal",
    "waterfall": "horizontal-mirror",
}
PROFILE_DEFAULTS = {
    "sensitivity": 0.0,
    "smooth": 0.0,
    "trail": DEFAULT_TRAIL,
    "trail_decay": TRAIL_DECAY_DEFAULT,
    "charset": DEFAULT_CHARSET,
    "line": "full",
}
DEFAULT_STYLE_SETTINGS = {style: dict(PROFILE_DEFAULTS) for style in VISUAL_STYLES}
STYLE_FIELDS = {
    "wave": (
        "sensitivity",
        "smooth",
        "trail",
        "trail_decay",
        "gradient",
        "color",
        "charset",
        "line",
        "style",
        "fps",
    ),
    "bars": (
        "sensitivity",
        "smooth",
        "trail_decay",
        "gradient",
        "color",
        "charset",
        "style",
        "fps",
    ),
    "radial": (
        "sensitivity",
        "smooth",
        "trail_decay",
        "gradient",
        "color",
        "charset",
        "style",
        "fps",
    ),
    "dots": (
        "sensitivity",
        "smooth",
        "trail",
        "trail_decay",
        "gradient",
        "color",
        "charset",
        "style",
        "fps",
    ),
    "waterfall": (
        "sensitivity",
        "smooth",
        "trail_decay",
        "gradient",
        "color",
        "charset",
        "style",
        "fps",
    ),
}


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _number(value: object, low: float, high: float, default: float) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(result):
        return default
    return _clamp(result, low, high)


def _sanitize_profile(raw: object, fallback: dict[str, object]) -> dict[str, object]:
    source = raw if isinstance(raw, dict) else {}
    base = dict(fallback)
    try:
        trail = int(source.get("trail", base["trail"]))
    except (TypeError, ValueError):
        trail = int(base["trail"])
    charset = str(source.get("charset", base["charset"]) or DEFAULT_CHARSET)
    if charset not in CHARSET_OPTIONS:
        charset = DEFAULT_CHARSET
    line_style = str(source.get("line", base["line"]) or "full")
    if line_style not in LINE_STYLES:
        line_style = "full"
    return {
        "sensitivity": _number(
            source.get("sensitivity"), SENSITIVITY_MIN, SENSITIVITY_MAX, float(base["sensitivity"])
        ),
        "smooth": _number(source.get("smooth"), 0.0, 1.0, float(base["smooth"])),
        "trail": int(_clamp(trail, 0, MAX_TRAIL)),
        "trail_decay": _number(source.get("trail_decay"), 0.0, 1.0, float(base["trail_decay"])),
        "charset": charset,
        "line": line_style,
    }


def config_path() -> Path:
    """Путь к JSON с настройками: VIZP_CONFIG или XDG config."""
    override = os.environ.get("VIZP_CONFIG")
    if override:
        return Path(override).expanduser()
    root = os.environ.get("XDG_CONFIG_HOME")
    base = Path(root) if root else Path.home() / ".config"
    return base / "vizp" / "settings.json"


def load_settings(path: Path | str | None = None) -> RuntimeSettings:
    target = Path(path) if path is not None else config_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return RuntimeSettings()
    if not isinstance(data, dict):
        return RuntimeSettings()
    return RuntimeSettings.from_mapping(data)


def save_settings(settings: RuntimeSettings, path: Path | str | None = None) -> bool:
    target = Path(path) if path is not None else config_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(
            json.dumps({"version": 1, **settings.to_mapping()}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, target)
        return True
    except (OSError, TypeError, ValueError):
        return False


def explicit_options(argv: list[str]) -> set[str]:
    """Имена явно переданных длинных CLI-опций."""
    result: set[str] = set()
    for token in argv:
        if token.startswith("--"):
            result.add(token.split("=", 1)[0])
    return result


def apply_saved_settings(args, saved: RuntimeSettings, explicit: set[str]) -> None:
    """Применяет сохранённые настройки к аргументам, не перекрывая явный CLI."""
    if "--style" not in explicit:
        args.style = saved.style
    profiles = saved.profile_snapshot()
    selected_style = str(getattr(args, "style", "wave") or "wave")
    if selected_style not in VISUAL_STYLES:
        selected_style = "wave"
    profile = profiles[selected_style]
    if "--sensitivity" not in explicit:
        args.sensitivity = profile["sensitivity"]
    if "--smooth" not in explicit:
        args.smooth = profile["smooth"]
    if "--trail" not in explicit:
        args.trail = profile["trail"]
    if "--trail-decay" not in explicit:
        args.trail_decay = profile["trail_decay"]
    if "--gradient" not in explicit:
        args.gradient = saved.gradient
    if "--color" not in explicit:
        args.color = saved.color_label
    if "--ascii" not in explicit:
        args.ascii = profile["charset"] == "ascii"
    if "--line" not in explicit:
        args.line = profile["line"]
    if "--fps" not in explicit:
        args.fps = saved.fps
    args.style_colors = dict(saved.style_colors)
    args.style_gradients = dict(saved.style_gradients)
    args.style_settings = profiles
    args.color_explicit = "--color" in explicit
    args.gradient_explicit = "--gradient" in explicit


@dataclass
class RuntimeSettings:
    sensitivity: float = 0.0
    smooth: float = 0.0
    trail: int = DEFAULT_TRAIL
    trail_decay: float = TRAIL_DECAY_DEFAULT
    gradient: str = "none"
    color_label: str = "auto"
    color_rgb: tuple[int, int, int] | None = None
    charset: str = DEFAULT_CHARSET
    line_style: str = "full"
    style: str = "wave"
    fps: int = 144
    style_colors: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_STYLE_COLORS))
    style_gradients: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_STYLE_GRADIENTS))
    style_settings: dict[str, dict[str, object]] = field(
        default_factory=lambda: {style: dict(PROFILE_DEFAULTS) for style in VISUAL_STYLES}
    )

    def current_profile(self) -> dict[str, object]:
        return {
            "sensitivity": float(self.sensitivity),
            "smooth": float(self.smooth),
            "trail": int(self.trail),
            "trail_decay": float(self.trail_decay),
            "charset": self.charset,
            "line": self.line_style,
        }

    def store_style_fields(self) -> None:
        """Сохраняет текущие визуальные параметры в профиль активного стиля."""
        style = self.style if self.style in VISUAL_STYLES else "wave"
        self.style_settings[style] = self.current_profile()

    def profile_snapshot(self) -> dict[str, dict[str, object]]:
        """Полный снимок профилей всех стилей с актуальным активным профилем."""
        profiles: dict[str, dict[str, object]] = {}
        for style in VISUAL_STYLES:
            raw = self.style_settings.get(style)
            profiles[style] = _sanitize_profile(raw, DEFAULT_STYLE_SETTINGS[style])
        active = self.style if self.style in VISUAL_STYLES else "wave"
        profiles[active] = _sanitize_profile(self.current_profile(), DEFAULT_STYLE_SETTINGS[active])
        return profiles

    def switch_style(self, style: str) -> None:
        """Запоминает настройки текущего стиля и загружает настройки нового."""
        self.store_style_fields()
        self.style = style if style in VISUAL_STYLES else "wave"
        self.sync_style()

    def sync_style(self) -> None:
        """Подставляет настройки, цвет и градиент текущего визуализатора."""
        style = self.style if self.style in VISUAL_STYLES else "wave"
        profile = _sanitize_profile(self.style_settings.get(style), DEFAULT_STYLE_SETTINGS[style])
        self.style_settings[style] = profile
        self.sensitivity = float(profile["sensitivity"])
        self.smooth = float(profile["smooth"])
        self.trail = int(profile["trail"])
        self.trail_decay = float(profile["trail_decay"])
        self.charset = str(profile["charset"])
        self.line_style = str(profile["line"])
        color_label = self.style_colors.get(style, "auto")
        gradient = self.style_gradients.get(style, "none")
        if gradient not in GRADIENT_OPTIONS:
            gradient = "none"
        self.color_label = color_label
        self.gradient = gradient
        try:
            self.color_rgb = None if color_label == "auto" else parse_color(color_label)
        except ValueError:
            self.color_label = "auto"
            self.color_rgb = None
            self.style_colors[style] = "auto"

    @classmethod
    def from_args(cls, args) -> RuntimeSettings:
        label = str(getattr(args, "color", "auto") or "auto")
        rgb = getattr(args, "color_rgb", None)
        line_style = str(getattr(args, "line", "full") or "full")
        if line_style not in LINE_STYLES:
            line_style = "full"
        style = str(getattr(args, "style", "wave") or "wave")
        if style not in VISUAL_STYLES:
            style = "wave"

        style_colors = getattr(args, "style_colors", None)
        if not isinstance(style_colors, dict):
            style_colors = dict(DEFAULT_STYLE_COLORS)
        else:
            style_colors = {
                key: str(value)
                for key, value in style_colors.items()
                if key in VISUAL_STYLES and isinstance(value, str)
            }
            for key in VISUAL_STYLES:
                style_colors.setdefault(key, DEFAULT_STYLE_COLORS[key])

        style_gradients = getattr(args, "style_gradients", None)
        if not isinstance(style_gradients, dict):
            style_gradients = dict(DEFAULT_STYLE_GRADIENTS)
        else:
            style_gradients = {
                key: str(value)
                for key, value in style_gradients.items()
                if key in VISUAL_STYLES and isinstance(value, str)
            }
            for key in VISUAL_STYLES:
                style_gradients.setdefault(key, DEFAULT_STYLE_GRADIENTS[key])

        raw_profiles = getattr(args, "style_settings", None)
        if not isinstance(raw_profiles, dict):
            style_settings = {key: dict(PROFILE_DEFAULTS) for key in VISUAL_STYLES}
        else:
            style_settings = {}
            for key in VISUAL_STYLES:
                raw = raw_profiles.get(key)
                style_settings[key] = _sanitize_profile(raw, DEFAULT_STYLE_SETTINGS[key])
        profile = _sanitize_profile(
            {
                "sensitivity": getattr(args, "sensitivity", 0.0),
                "smooth": getattr(args, "smooth", 0.0),
                "trail": getattr(args, "trail", DEFAULT_TRAIL),
                "trail_decay": getattr(args, "trail_decay", TRAIL_DECAY_DEFAULT),
                "charset": "ascii" if bool(getattr(args, "ascii", False)) else "blocks",
                "line": line_style,
            },
            DEFAULT_STYLE_SETTINGS[style],
        )
        style_settings[style] = profile

        gradient = str(getattr(args, "gradient", "none") or "none")
        if gradient not in GRADIENT_OPTIONS:
            gradient = "none"
        color_explicit = bool(getattr(args, "color_explicit", False))
        gradient_explicit = bool(getattr(args, "gradient_explicit", False))
        if color_explicit:
            style_colors[style] = label
        if gradient_explicit and gradient in GRADIENT_OPTIONS:
            style_gradients[style] = gradient

        settings = cls(
            sensitivity=float(profile["sensitivity"]),
            smooth=float(profile["smooth"]),
            trail=int(profile["trail"]),
            trail_decay=float(profile["trail_decay"]),
            gradient=gradient,
            color_label=label,
            color_rgb=rgb,
            charset=str(profile["charset"]),
            line_style=str(profile["line"]),
            style=style,
            fps=max(1, int(getattr(args, "fps", 144))),
            style_colors=style_colors,
            style_gradients=style_gradients,
            style_settings=style_settings,
        )
        settings.sync_style()
        return settings

    @classmethod
    def from_mapping(cls, data: dict) -> RuntimeSettings:
        """Восстанавливает настройки из JSON, мягко исправляя значения."""
        try:
            fps = int(data.get("fps", 144))
        except (TypeError, ValueError):
            fps = 144
        fps = int(_clamp(fps, 1, 1000))

        gradient = str(data.get("gradient", "none") or "none")
        if gradient not in GRADIENT_OPTIONS:
            gradient = "none"
        charset = str(data.get("charset", DEFAULT_CHARSET) or DEFAULT_CHARSET)
        if charset not in CHARSET_OPTIONS:
            charset = DEFAULT_CHARSET
        line_style = str(data.get("line", "full") or "full")
        if line_style not in LINE_STYLES:
            line_style = "full"
        style = str(data.get("style", "wave") or "wave")
        if style not in VISUAL_STYLES:
            style = "wave"
        label = str(data.get("color", "auto") or "auto")
        try:
            rgb = parse_color(label)
        except ValueError:
            label = "auto"
            rgb = None
        legacy_profile = _sanitize_profile(
            {
                "sensitivity": data.get("sensitivity"),
                "smooth": data.get("smooth"),
                "trail": data.get("trail"),
                "trail_decay": data.get("trail_decay"),
                "charset": charset,
                "line": line_style,
            },
            PROFILE_DEFAULTS,
        )
        style_settings_data = data.get("style_settings")
        style_settings: dict[str, dict[str, object]] = {}
        for key in VISUAL_STYLES:
            raw = style_settings_data.get(key) if isinstance(style_settings_data, dict) else None
            if isinstance(raw, dict):
                merged = dict(legacy_profile)
                for field_name in PROFILE_DEFAULTS:
                    if field_name in raw:
                        merged[field_name] = raw[field_name]
                style_settings[key] = _sanitize_profile(merged, legacy_profile)
            else:
                style_settings[key] = dict(legacy_profile)

        style_colors_data = data.get("style_colors")
        style_colors = dict(DEFAULT_STYLE_COLORS)
        if isinstance(style_colors_data, dict):
            for key in VISUAL_STYLES:
                value = style_colors_data.get(key)
                if isinstance(value, str):
                    style_colors[key] = value

        style_gradients_data = data.get("style_gradients")
        style_gradients = dict(DEFAULT_STYLE_GRADIENTS)
        if isinstance(style_gradients_data, dict):
            for key in VISUAL_STYLES:
                value = style_gradients_data.get(key)
                if isinstance(value, str) and value in GRADIENT_OPTIONS:
                    style_gradients[key] = value

        active_profile = style_settings[style]
        settings = cls(
            sensitivity=float(active_profile["sensitivity"]),
            smooth=float(active_profile["smooth"]),
            trail=int(active_profile["trail"]),
            trail_decay=float(active_profile["trail_decay"]),
            gradient=gradient,
            color_label=label,
            color_rgb=rgb,
            charset=str(active_profile["charset"]),
            line_style=str(active_profile["line"]),
            style=style,
            fps=fps,
            style_colors=style_colors,
            style_gradients=style_gradients,
            style_settings=style_settings,
        )
        settings.sync_style()
        return settings

    def to_mapping(self) -> dict:
        return {
            "sensitivity": self.sensitivity,
            "smooth": self.smooth,
            "trail": self.trail,
            "trail_decay": self.trail_decay,
            "gradient": self.gradient,
            "color": self.color_label,
            "charset": self.charset,
            "line": self.line_style,
            "style": self.style,
            "fps": self.fps,
            "style_colors": self.style_colors,
            "style_gradients": self.style_gradients,
            "style_settings": self.profile_snapshot(),
        }


class SettingsPanel:
    """Компактная панель настроек; открывается по F1, закрывается F1/Esc."""

    def __init__(self) -> None:
        self.selected = 0

    @staticmethod
    def visible_fields(settings: RuntimeSettings) -> tuple[str, ...]:
        style = settings.style if settings.style in VISUAL_STYLES else "wave"
        fields = STYLE_FIELDS[style]
        if settings.charset == "ascii":
            fields = tuple(field for field in fields if field != "line")
        return fields

    def select(self, field: str, settings: RuntimeSettings) -> None:
        fields = self.visible_fields(settings)
        if field in fields:
            self.selected = fields.index(field)
        else:
            self.selected = min(max(0, self.selected), max(0, len(fields) - 1))

    def _normalize_selection(self, fields: tuple[str, ...]) -> None:
        self.selected = min(max(0, self.selected), max(0, len(fields) - 1))

    def handle(self, key: str, settings: RuntimeSettings) -> bool:
        fields = self.visible_fields(settings)
        self._normalize_selection(fields)
        if key == "up":
            self.selected = (self.selected - 1) % len(fields)
            return True
        if key == "down":
            self.selected = (self.selected + 1) % len(fields)
            return True
        if key not in ("left", "right"):
            return False
        direction = -1 if key == "left" else 1
        field = fields[self.selected]
        self._adjust(field, direction, settings)
        if field == "style":
            self.select("style", settings)
        return True

    def _adjust(self, field: str, direction: int, settings: RuntimeSettings) -> None:
        if field == "sensitivity":
            settings.sensitivity = _clamp(
                round(settings.sensitivity + direction, 0),
                SENSITIVITY_MIN,
                SENSITIVITY_MAX,
            )
        elif field == "smooth":
            settings.smooth = _clamp(round(settings.smooth + direction * SMOOTH_STEP, 2), 0.0, 1.0)
        elif field == "trail":
            settings.trail = int(_clamp(settings.trail + direction, 0, MAX_TRAIL))
        elif field == "trail_decay":
            settings.trail_decay = _clamp(
                round(settings.trail_decay + direction * DECAY_STEP, 2), 0.0, 1.0
            )
        elif field == "gradient":
            current = (
                GRADIENT_OPTIONS.index(settings.gradient)
                if settings.gradient in GRADIENT_OPTIONS
                else 0
            )
            settings.gradient = GRADIENT_OPTIONS[(current + direction) % len(GRADIENT_OPTIONS)]
            settings.style_gradients[settings.style] = settings.gradient
        elif field == "color":
            current = (
                COLOR_OPTIONS.index(settings.color_label)
                if settings.color_label in COLOR_OPTIONS
                else 0
            )
            settings.color_label = COLOR_OPTIONS[(current + direction) % len(COLOR_OPTIONS)]
            settings.color_rgb = (
                None if settings.color_label == "auto" else parse_color(settings.color_label)
            )
            settings.style_colors[settings.style] = settings.color_label
        elif field == "charset":
            current = (
                CHARSET_OPTIONS.index(settings.charset)
                if settings.charset in CHARSET_OPTIONS
                else 0
            )
            settings.charset = CHARSET_OPTIONS[(current + direction) % len(CHARSET_OPTIONS)]
        elif field == "line":
            current = (
                LINE_STYLES.index(settings.line_style) if settings.line_style in LINE_STYLES else 0
            )
            settings.line_style = LINE_STYLES[(current + direction) % len(LINE_STYLES)]
        elif field == "style":
            current = VISUAL_STYLES.index(settings.style) if settings.style in VISUAL_STYLES else 0
            settings.switch_style(VISUAL_STYLES[(current + direction) % len(VISUAL_STYLES)])
        elif field == "fps":
            current = (
                FPS_OPTIONS.index(settings.fps)
                if settings.fps in FPS_OPTIONS
                else len(FPS_OPTIONS) - 1
            )
            settings.fps = FPS_OPTIONS[(current + direction) % len(FPS_OPTIONS)]
        if field in ("sensitivity", "smooth", "trail", "trail_decay", "charset", "line"):
            settings.store_style_fields()

    def _field_row(self, field: str, settings: RuntimeSettings) -> tuple[str, str]:
        if field == "sensitivity":
            return ("Sensitivity / Чувств.", f"{settings.sensitivity:+g} dB")
        if field == "smooth":
            return ("Smooth / Сглаж.", f"{settings.smooth:.1f}")
        if field == "trail":
            return ("Trails / Следы", str(settings.trail))
        if field == "trail_decay":
            return ("Trail decay / Затух.", f"{settings.trail_decay:.2f}")
        if field == "gradient":
            return (
                "Gradient / Градиент",
                GRADIENT_LABELS.get(settings.gradient, settings.gradient),
            )
        if field == "color":
            return ("Color / Цвет", COLOR_LABELS.get(settings.color_label, settings.color_label))
        if field == "charset":
            return ("Symbols / Символы", CHARSET_LABELS.get(settings.charset, settings.charset))
        if field == "line":
            return ("Line / Линия", LINE_LABELS.get(settings.line_style, settings.line_style))
        if field == "style":
            return ("Visual / Вид", STYLE_LABELS.get(settings.style, settings.style))
        return ("FPS / Частота", str(settings.fps))

    def _rows(self, settings: RuntimeSettings) -> list[tuple[str, str]]:
        return [self._field_row(field, settings) for field in self.visible_fields(settings)]

    def bounds(
        self,
        width: int,
        height: int,
        settings: RuntimeSettings | None = None,
    ) -> tuple[int, int]:
        """Размер компактной панели в левом верхнем углу."""
        row_count = len(self._rows(settings)) if settings is not None else 10
        required = min(PANEL_HEIGHT, row_count + 3)
        return min(PANEL_WIDTH, max(1, width)), min(required, max(1, height))

    def render(
        self,
        terminal,
        settings: RuntimeSettings,
        color_sgr: bytes | None = None,
    ) -> None:
        width, height = terminal.size()
        panel_width, panel_height = self.bounds(width, height, settings)
        if panel_width < 2 or panel_height < 1:
            return
        fields = self.visible_fields(settings)
        self._normalize_selection(fields)
        inner_width = panel_width - 2
        title = " vizp settings / настройки vizp "
        top = "┌" + title[:inner_width].ljust(inner_width, "─") + "┐"
        bottom = "└" + "─" * inner_width + "┘"

        lines: list[tuple[str, bool]] = [(top, False)]
        for index, (label, value) in enumerate(self._rows(settings)):
            marker = "> " if index == self.selected else "  "
            text = f"{marker}{label:<{PANEL_LABEL_WIDTH}} {value}"
            inner = text[:inner_width].ljust(inner_width)
            lines.append((f"│{inner}│", index == self.selected))
        hint = "↑↓/jk select · ←→/hl change · F2 style · F1/Esc"
        hint_inner = (" " + hint)[:inner_width].ljust(inner_width)
        lines.append((f"│{hint_inner}│", False))
        lines.append((bottom, False))

        payload = bytearray(b"\x1b[0m")
        for row, (line, selected) in enumerate(lines[:panel_height]):
            payload.extend(f"\x1b[{row + 1};1H".encode("ascii"))
            if selected:
                payload.extend(b"\x1b[7m")
            payload.extend(line.encode("utf-8"))
            if selected:
                payload.extend(b"\x1b[27m")
        payload.extend(color_sgr if color_sgr is not None else b"\x1b[0m")
        terminal.write(bytes(payload))


class KeyParser:
    """Разбирает F1, стрелки и одиночные клавиши из cbreak-ввода."""

    _SEQUENCES: ClassVar[dict[bytes, str]] = {
        b"\x1bOP": "f1",
        b"\x1b[11~": "f1",
        b"\x1b[[A": "f1",
        b"\x1bOQ": "f2",
        b"\x1b[12~": "f2",
        b"\x1b[[B": "f2",
        b"\x1b[A": "up",
        b"\x1bOA": "up",
        b"\x1b[B": "down",
        b"\x1bOB": "down",
        b"\x1b[C": "right",
        b"\x1bOC": "right",
        b"\x1b[D": "left",
        b"\x1bOD": "left",
    }
    _CHARS: ClassVar[dict[bytes, str]] = {
        b"j": "down",
        b"k": "up",
        b"h": "left",
        b"l": "right",
        b"\r": "enter",
        b"\n": "enter",
        b"q": "escape",
    }

    def __init__(self) -> None:
        self._buffer = b""

    def feed(self, data: bytes) -> list[str]:
        self._buffer += data
        keys: list[str] = []
        while self._buffer:
            matched = False
            for sequence in sorted(self._SEQUENCES, key=len, reverse=True):
                if self._buffer.startswith(sequence):
                    keys.append(self._SEQUENCES[sequence])
                    self._buffer = self._buffer[len(sequence) :]
                    matched = True
                    break
            if matched:
                continue
            if len(self._buffer) == 1 and self._buffer == b"\x1b":
                keys.append("escape")
                self._buffer = b""
                continue
            if len(self._buffer) > 1 and any(
                sequence.startswith(self._buffer) for sequence in self._SEQUENCES
            ):
                break
            char = self._buffer[:1]
            self._buffer = self._buffer[1:]
            keys.append(self._CHARS.get(char, char.decode("utf-8", "ignore")))
        return keys
