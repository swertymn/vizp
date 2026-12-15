from __future__ import annotations

import json
from types import SimpleNamespace

from vizp.settings import (
    COLOR_OPTIONS,
    DEFAULT_STYLE_GRADIENTS,
    FPS_OPTIONS,
    KeyParser,
    RuntimeSettings,
    SettingsPanel,
    apply_saved_settings,
    config_path,
    explicit_options,
    load_settings,
    save_settings,
)


class FakeTerminal:
    def __init__(self, width: int = 100, height: int = 30) -> None:
        self.width = width
        self.height = height
        self.payload = b""

    def size(self) -> tuple[int, int]:
        return self.width, self.height

    def write(self, data: bytes) -> None:
        self.payload += data


def test_runtime_settings_from_args() -> None:
    args = SimpleNamespace(
        sensitivity=6.0,
        smooth=0.5,
        trail=20,
        trail_decay=0.7,
        gradient="vertical",
        color="cyan",
        color_rgb=(0, 230, 255),
        ascii=True,
        line="thin",
        style="radial",
        fps=60,
        color_explicit=True,
        gradient_explicit=True,
    )
    settings = RuntimeSettings.from_args(args)
    assert settings.sensitivity == 6.0
    assert settings.smooth == 0.5
    assert settings.trail == 20
    assert settings.trail_decay == 0.7
    assert settings.gradient == "vertical"
    assert settings.color_label == "cyan"
    assert settings.color_rgb == (0, 230, 255)
    assert settings.charset == "ascii"
    assert settings.line_style == "thin"
    assert settings.style == "radial"
    assert settings.fps == 60


def test_runtime_settings_defaults() -> None:
    settings = RuntimeSettings.from_args(SimpleNamespace())
    assert settings.sensitivity == 0.0
    assert settings.smooth == 0.0
    assert settings.trail == 16
    assert settings.trail_decay == 0.5
    assert settings.gradient == "none"
    assert settings.color_rgb is None
    assert settings.charset == "blocks"
    assert settings.line_style == "full"
    assert settings.style == "wave"
    assert settings.fps == 144


def test_color_options_follow_rainbow_order() -> None:
    assert COLOR_OPTIONS[:12] == (
        "auto",
        "red",
        "orange",
        "amber",
        "yellow",
        "lime",
        "green",
        "mint",
        "teal",
        "cyan",
        "sky",
        "blue",
    )
    for color in ("indigo", "violet", "purple", "magenta", "pink", "white", "gray"):
        assert color in COLOR_OPTIONS


def test_key_parser_sequences() -> None:
    parser = KeyParser()
    assert parser.feed(b"\x1bOP") == ["f1"]
    assert parser.feed(b"\x1b[11~") == ["f1"]
    assert parser.feed(b"\x1bOQ") == ["f2"]
    assert parser.feed(b"\x1b[12~") == ["f2"]
    assert parser.feed(b"\x1b[A") == ["up"]
    assert parser.feed(b"\x1b[B\x1b[C\x1b[D") == ["down", "right", "left"]
    assert parser.feed(b"jkhl") == ["down", "up", "left", "right"]
    assert parser.feed(b"\x1b") == ["escape"]
    assert parser.feed(b"q") == ["escape"]


def test_key_parser_handles_split_f1() -> None:
    parser = KeyParser()
    assert parser.feed(b"\x1bO") == []
    assert parser.feed(b"P") == ["f1"]


def select_field(panel: SettingsPanel, settings: RuntimeSettings, field: str) -> None:
    fields = panel.visible_fields(settings)
    assert field in fields
    panel.selected = fields.index(field)


def test_settings_panel_changes_values() -> None:
    settings = RuntimeSettings()
    panel = SettingsPanel()

    panel.handle("right", settings)
    assert settings.sensitivity == 1.0
    panel.handle("left", settings)
    assert settings.sensitivity == 0.0

    select_field(panel, settings, "smooth")
    panel.handle("right", settings)
    assert settings.smooth == 0.1
    select_field(panel, settings, "trail")
    panel.handle("left", settings)
    assert settings.trail == 15
    select_field(panel, settings, "trail_decay")
    panel.handle("right", settings)
    assert settings.trail_decay == 0.55

    select_field(panel, settings, "gradient")
    panel.handle("right", settings)
    assert settings.gradient == "vertical"
    panel.handle("right", settings)
    assert settings.gradient == "vertical-mirror"
    panel.handle("right", settings)
    assert settings.gradient == "horizontal"
    panel.handle("right", settings)
    assert settings.gradient == "horizontal-mirror"

    select_field(panel, settings, "color")
    panel.handle("right", settings)
    assert settings.color_label == "red"
    assert settings.color_rgb == (255, 0, 0)

    select_field(panel, settings, "line")
    panel.handle("right", settings)
    assert settings.line_style == "thin"
    panel.handle("left", settings)
    assert settings.line_style == "full"

    select_field(panel, settings, "charset")
    panel.handle("right", settings)
    assert settings.charset == "ascii"
    assert "line" not in panel.visible_fields(settings)
    panel.handle("left", settings)
    assert settings.charset == "blocks"

    select_field(panel, settings, "style")
    panel.handle("right", settings)
    assert settings.style == "bars"
    assert panel.selected == panel.visible_fields(settings).index("style")
    panel.handle("left", settings)
    assert settings.style == "wave"

    select_field(panel, settings, "fps")
    start = FPS_OPTIONS.index(settings.fps)
    panel.handle("left", settings)
    assert settings.fps == FPS_OPTIONS[(start - 1) % len(FPS_OPTIONS)]


def test_settings_panel_clamps_and_navigates() -> None:
    settings = RuntimeSettings(sensitivity=20.0, smooth=1.0, trail=31, trail_decay=1.0)
    panel = SettingsPanel()
    for _ in range(3):
        panel.handle("right", settings)
    assert settings.sensitivity == 20.0
    panel.selected = 1
    panel.handle("right", settings)
    assert settings.smooth == 1.0
    panel.selected = 2
    panel.handle("right", settings)
    assert settings.trail == 31
    panel.selected = 3
    panel.handle("right", settings)
    assert settings.trail_decay == 1.0
    panel.handle("down", settings)
    assert panel.selected == 4
    panel.handle("up", settings)
    assert panel.selected == 3


def test_settings_roundtrip(tmp_path) -> None:
    path = tmp_path / "settings.json"
    settings = RuntimeSettings(
        sensitivity=6.0,
        smooth=0.5,
        trail=20,
        trail_decay=0.7,
        gradient="vertical",
        color_label="cyan",
        color_rgb=(0, 230, 255),
        charset="ascii",
        line_style="thin",
        style="bars",
        fps=60,
        style_colors={"bars": "cyan"},
        style_gradients={"bars": "vertical"},
    )
    assert save_settings(settings, path)
    loaded = load_settings(path)
    assert loaded.sensitivity == 6.0
    assert loaded.smooth == 0.5
    assert loaded.trail == 20
    assert loaded.trail_decay == 0.7
    assert loaded.gradient == "vertical"
    assert loaded.color_label == "cyan"
    assert loaded.color_rgb == (0, 230, 255)
    assert loaded.charset == "ascii"
    assert loaded.line_style == "thin"
    assert loaded.style == "bars"
    assert loaded.fps == 60
    assert loaded.style_colors["bars"] == "cyan"
    assert loaded.style_gradients["bars"] == "vertical"


def test_corrupt_settings_fall_back_to_defaults(tmp_path) -> None:
    path = tmp_path / "settings.json"
    path.write_text("{not json", encoding="utf-8")
    loaded = load_settings(path)
    assert loaded == RuntimeSettings()
    path.write_text("[]", encoding="utf-8")
    assert load_settings(path) == RuntimeSettings()


def test_invalid_saved_values_are_clamped(tmp_path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "sensitivity": 99,
                "smooth": -1,
                "trail": 99,
                "trail_decay": 2,
                "gradient": "diagonal",
                "color": "not-a-color",
                "charset": "unicode",
                "line": "diagonal",
                "style": "spectrum",
                "fps": 5000,
            }
        ),
        encoding="utf-8",
    )
    loaded = load_settings(path)
    assert loaded.sensitivity == 20.0
    assert loaded.smooth == 0.0
    assert loaded.trail == 31
    assert loaded.trail_decay == 1.0
    assert loaded.gradient == "none"
    assert loaded.color_label == "auto"
    assert loaded.charset == "blocks"
    assert loaded.line_style == "full"
    assert loaded.style == "wave"
    assert loaded.fps == 1000


def test_config_path_override(monkeypatch, tmp_path) -> None:
    path = tmp_path / "custom.json"
    monkeypatch.setenv("VIZP_CONFIG", str(path))
    assert config_path() == path


def test_config_path_uses_xdg_config_home(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("VIZP_CONFIG", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert config_path() == tmp_path / "vizp" / "settings.json"


def test_config_path_falls_back_to_home(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("VIZP_CONFIG", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert config_path() == tmp_path / ".config" / "vizp" / "settings.json"


def test_save_settings_reports_unwritable_path(tmp_path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    assert not save_settings(RuntimeSettings(), blocker / "settings.json")


def test_explicit_line_overrides_saved_line() -> None:
    args = SimpleNamespace(
        sensitivity=0.0,
        smooth=0.0,
        trail=16,
        trail_decay=0.5,
        gradient="none",
        color="auto",
        ascii=False,
        line="full",
        style="wave",
        fps=144,
    )
    apply_saved_settings(args, RuntimeSettings(line_style="thin"), {"--line"})
    assert args.line == "full"


def test_explicit_style_overrides_saved_style() -> None:
    args = SimpleNamespace(
        sensitivity=0.0,
        smooth=0.0,
        trail=16,
        trail_decay=0.5,
        gradient="none",
        color="auto",
        ascii=False,
        line="full",
        style="wave",
        fps=144,
    )
    apply_saved_settings(args, RuntimeSettings(style="bars"), {"--style"})
    assert args.style == "wave"


def test_explicit_color_overrides_style_default() -> None:
    args = SimpleNamespace(
        color="cyan",
        gradient="none",
        style="radial",
        color_explicit=True,
        gradient_explicit=False,
    )
    settings = RuntimeSettings.from_args(args)
    assert settings.style_colors["radial"] == "cyan"
    assert settings.color_label == "cyan"
    assert settings.style_gradients["radial"] == DEFAULT_STYLE_GRADIENTS["radial"]


def test_explicit_color_overrides_saved_color() -> None:
    args = SimpleNamespace(
        sensitivity=0.0,
        smooth=0.0,
        trail=16,
        trail_decay=0.5,
        gradient="none",
        color="green",
        ascii=False,
        fps=144,
    )
    apply_saved_settings(args, RuntimeSettings(color_label="cyan"), {"--color"})
    assert args.color == "green"


def test_apply_saved_settings_respects_explicit_cli() -> None:
    args = SimpleNamespace(
        sensitivity=0.0,
        smooth=0.0,
        trail=16,
        trail_decay=0.5,
        gradient="none",
        color="auto",
        ascii=False,
        fps=144,
    )
    saved = RuntimeSettings(
        sensitivity=6.0,
        smooth=0.5,
        trail=20,
        trail_decay=0.7,
        gradient="vertical",
        color_label="cyan",
        charset="ascii",
        fps=60,
    )
    apply_saved_settings(args, saved, {"--trail"})
    assert args.sensitivity == 6.0
    assert args.smooth == 0.5
    assert args.trail == 16  # явный CLI
    assert args.trail_decay == 0.7
    assert args.gradient == "vertical"
    assert args.color == "cyan"
    assert args.ascii is True
    assert args.fps == 60
    assert explicit_options(["--sensitivity=-3", "--trail", "4"]) == {
        "--sensitivity",
        "--trail",
    }


def test_style_specific_color_and_gradient_are_independent() -> None:
    settings = RuntimeSettings()
    settings.style = "bars"
    settings.sync_style()
    assert settings.color_label == "cyan"
    assert settings.gradient == "vertical"

    settings.style = "radial"
    settings.sync_style()
    assert settings.color_label == "magenta"
    assert settings.gradient == "vertical-mirror"

    settings.style = "dots"
    settings.sync_style()
    assert settings.color_label == "lime"
    assert settings.gradient == "horizontal"


def test_panel_updates_current_style_color_and_gradient() -> None:
    settings = RuntimeSettings(style="waterfall")
    settings.sync_style()
    panel = SettingsPanel()

    select_field(panel, settings, "color")
    panel.handle("right", settings)
    assert settings.style_colors["waterfall"] == settings.color_label
    assert settings.color_rgb is not None

    select_field(panel, settings, "gradient")
    panel.handle("right", settings)
    assert settings.style_gradients["waterfall"] == settings.gradient


def test_panel_shows_only_settings_relevant_for_style() -> None:
    panel = SettingsPanel()
    expected = {
        "wave": {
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
        },
        "bars": {
            "sensitivity",
            "smooth",
            "trail_decay",
            "gradient",
            "color",
            "charset",
            "style",
            "fps",
        },
        "radial": {
            "sensitivity",
            "smooth",
            "trail_decay",
            "gradient",
            "color",
            "charset",
            "style",
            "fps",
        },
        "dots": {
            "sensitivity",
            "smooth",
            "trail",
            "trail_decay",
            "gradient",
            "color",
            "charset",
            "style",
            "fps",
        },
        "waterfall": {
            "sensitivity",
            "smooth",
            "trail_decay",
            "gradient",
            "color",
            "charset",
            "style",
            "fps",
        },
    }
    for style, fields in expected.items():
        settings = RuntimeSettings(style=style)
        settings.sync_style()
        assert set(panel.visible_fields(settings)) == fields
        assert SettingsPanel().bounds(100, 30, settings)[1] == len(fields) + 3

    ascii_wave = RuntimeSettings(charset="ascii")
    assert "line" not in panel.visible_fields(ascii_wave)
    assert SettingsPanel().bounds(100, 30, ascii_wave)[1] == 12


def test_panel_render_hides_irrelevant_rows() -> None:
    panel = SettingsPanel()
    terminal = FakeTerminal()
    bars = RuntimeSettings(style="bars")
    bars.sync_style()
    panel.render(terminal, bars)
    text = terminal.payload.decode("utf-8")
    assert "Sensitivity / Чувств." in text
    assert "Smooth / Сглаж." in text
    assert "Trail decay / Затух." in text
    assert "Gradient / Градиент" in text
    assert "Trails / Следы" not in text
    assert "Line / Линия" not in text


def test_style_switch_restores_per_style_visual_settings() -> None:
    settings = RuntimeSettings()
    settings.smooth = 0.5
    settings.trail = 8
    settings.trail_decay = 0.7
    settings.style_colors["wave"] = "yellow"
    settings.style_gradients["wave"] = "horizontal"
    settings.switch_style("dots")
    panel = SettingsPanel()
    select_field(panel, settings, "trail")
    panel.handle("right", settings)
    assert settings.trail == 17
    settings.style_colors["dots"] = "lime"
    settings.style_gradients["dots"] = "vertical"

    settings.switch_style("wave")
    assert settings.smooth == 0.5
    assert settings.trail == 8
    assert settings.trail_decay == 0.7
    assert settings.color_label == "yellow"
    assert settings.gradient == "horizontal"

    settings.switch_style("dots")
    assert settings.trail == 17
    assert settings.color_label == "lime"
    assert settings.gradient == "vertical"


def test_panel_style_switch_keeps_style_row_selected() -> None:
    settings = RuntimeSettings()
    settings.trail = 8
    settings.store_style_fields()
    panel = SettingsPanel()
    select_field(panel, settings, "style")
    panel.handle("right", settings)
    assert settings.style == "bars"
    assert panel.selected == panel.visible_fields(settings).index("style")
    assert "trail" not in panel.visible_fields(settings)
    panel.handle("left", settings)
    assert settings.style == "wave"
    assert settings.trail == 8


def test_apply_saved_settings_loads_profile_of_selected_style() -> None:
    saved = RuntimeSettings()
    saved.sensitivity = 4.0
    saved.store_style_fields()
    saved.switch_style("dots")
    saved.sensitivity = 7.0
    saved.trail = 3
    saved.store_style_fields()
    saved.switch_style("wave")
    args = SimpleNamespace(
        sensitivity=0.0,
        smooth=0.0,
        trail=16,
        trail_decay=0.5,
        gradient="none",
        color="auto",
        ascii=False,
        line="full",
        style="dots",
        fps=144,
    )
    apply_saved_settings(args, saved, {"--style"})
    assert args.style == "dots"
    assert args.sensitivity == 7.0
    assert args.trail == 3
    settings = RuntimeSettings.from_args(args)
    assert settings.style == "dots"
    assert settings.sensitivity == 7.0
    assert settings.trail == 3


def test_invalid_saved_style_profiles_are_clamped(tmp_path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "style": "dots",
                "style_settings": {
                    "dots": {
                        "sensitivity": 99,
                        "smooth": -5,
                        "trail": 999,
                        "trail_decay": 4,
                        "charset": "weird",
                        "line": "weird",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    loaded = load_settings(path)
    assert loaded.sensitivity == 20.0
    assert loaded.smooth == 0.0
    assert loaded.trail == 31
    assert loaded.trail_decay == 1.0
    assert loaded.charset == "blocks"
    assert loaded.line_style == "full"


def test_per_style_settings_roundtrip(tmp_path) -> None:
    path = tmp_path / "settings.json"
    settings = RuntimeSettings()
    settings.sensitivity = 4.0
    settings.trail = 6
    settings.switch_style("dots")
    settings.trail = 20
    settings.charset = "ascii"
    settings.store_style_fields()
    assert save_settings(settings, path)
    loaded = load_settings(path)
    assert loaded.style == "dots"
    assert loaded.trail == 20
    assert loaded.charset == "ascii"
    loaded.switch_style("wave")
    assert loaded.sensitivity == 4.0
    assert loaded.trail == 6
    assert loaded.charset == "blocks"


def test_settings_panel_restores_visualizer_color() -> None:
    terminal = FakeTerminal()
    color = b"\x1b[38;2;1;2;3m"
    SettingsPanel().render(terminal, RuntimeSettings(), color)
    assert terminal.payload.endswith(color)


def test_settings_panel_is_bilingual() -> None:
    terminal = FakeTerminal()
    SettingsPanel().render(terminal, RuntimeSettings())
    text = terminal.payload.decode("utf-8")
    assert "Sensitivity / Чувств." in text
    assert "Trail decay / Затух." in text
    assert "Gradient / Градиент" in text
    assert "Line / Линия" in text
    assert "Visual / Вид" in text
    assert "wave / волна" in text
    assert "↑↓/jk select" in text
    assert "F1/Esc" in text
    assert b"\x1b[2J" not in terminal.payload
