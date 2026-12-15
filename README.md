<p align="center">
  <a href="README.md">English</a> · <a href="README.ru.md">Русский</a>
</p>

<p align="center">
  <a href="https://github.com/swertymn/vizp/releases"><img src="https://img.shields.io/github/v/release/swertymn/vizp?style=flat-square&label=release&color=7c5cff" alt="Release"></a>
  <a href="https://github.com/swertymn/vizp/actions/workflows/ci.yml"><img src="https://github.com/swertymn/vizp/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square" alt="Python">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0-blue?style=flat-square" alt="License"></a>
</p>

![vizp demo](docs/demo.gif)

# vizp — terminal audio visualizer

`vizp` visualizes Linux system audio (PipeWire/PulseAudio) as a live
oscilloscope in the style of Sony PSP visualizer #3: a smooth line with a
fading history and a slowly shifting color. No GUI, no player, no extra
interface — the whole screen is dedicated to the visualization.

## Features

- Five styles: `wave` — the classic PSP wave, `bars` — a full-screen spectrum
  equalizer with even spacing, `radial` — a symmetric filled polar spectrum
  with a guide ring, `dots` — a LED-style dot-matrix spectrum, `waterfall` —
  a scrolling dot-matrix time-frequency spectrogram.
- Every visualizer remembers its own color, gradient, sensitivity, smoothing,
  trail count, trail decay and symbol set when you switch styles.
- A 32-row history: the number of trails and their decay speed are configurable.
- The F1 panel shows only the settings that actually affect the current style.
- Smoothing works for both the wave and spectral styles; FPS is global.
- Automatic hue cycle or 18 named colors in rainbow order in the F1 panel,
  plus HEX/RGB/hue; vertical and horizontal gradients.
- Density blocks `░▒▓█` (plus `▁▂▃▄▅▆▇▀▄▔` for bars and smooth edges, and
  `·•●` for the dot styles) or strict ASCII.
- Settings persist between runs.
- Terminal resize handling, clean exit and screen restoration.

## Installation

### Any Linux distribution

A single `install.sh` script installs, updates and removes `vizp`. It requires
bash and Python 3.10+ (on Alpine: `apk add bash`). Missing dependencies
(`python3`, `pulseaudio-utils` or `libpulse`) can be installed automatically.
Supported package managers: `apt`, `dnf`/`yum`, `pacman`, `zypper`, `apk`,
`xbps` and `eopkg`; on other systems the installer prints the required
commands.

Download the latest archive from
[GitHub Releases](https://github.com/swertymn/vizp/releases/latest), then
install it:

```sh
tar -xzf vizp-0.3.0-linux.tar.gz
cd vizp-0.3.0
./install.sh --install-deps
vizp
```

One-liner (for a public repository; for a private one, download the archive):

```sh
curl -fsSL https://raw.githubusercontent.com/swertymn/vizp/main/install.sh | bash -s -- --install-deps
```

Update and removal:

```sh
./install.sh --update           # update from a new archive
./install.sh --update --latest  # fetch the latest version from GitHub
./install.sh --uninstall        # remove, keep settings
./install.sh --uninstall --purge  # remove settings as well
```

By default, installation goes to `~/.local`, or `/usr/local` when run as root.
Use `--prefix` to change the location. Without `--install-deps`, the installer
only copies files and does not modify the system; installing system
dependencies may require `sudo`.

### Ubuntu/Debian: .deb

Download `vizp_0.3.0_all.deb` from
[GitHub Releases](https://github.com/swertymn/vizp/releases/latest), or build
release files with `./scripts/build-release.sh`.

```sh
sudo apt install ./vizp_0.3.0_all.deb
vizp
```

### From source

Requirements: Linux with PipeWire or PulseAudio, Python 3.10+, `parec`
(PulseAudio/pipewire-pulse) or `pw-record` (PipeWire), and `pactl` for
automatic monitor source selection.

```sh
# from the project directory
uv tool install .
# or: python3 -m pip install .
# or: pipx install .
```

## Running

```sh
vizp
```

The visualizer opens immediately and renders the system audio output. Press
`Ctrl+C` to quit; the terminal and cursor are restored.

## Controls

Primary controls:

| Key | Action |
|---|---|
| `F1` | open or close the settings panel |
| `F2` | switch the visualization style |
| `Ctrl+C` | quit |

`F1` opens a compact panel in the top-left corner; the visualization keeps
updating around it. The panel is bilingual (English / Russian).

In the panel:

| Key | Action |
|---|---|
| `↑` / `↓` or `j` / `k` | select an option |
| `←` / `→` or `h` / `l` | change the value |
| `F2` | switch the style |
| `F1`, `Esc` or `q` | close the panel |

The panel shows only the settings relevant to the current style: trails for
`wave` and `dots`, line style only for `wave` with block symbols, and the
visual style and FPS for every style. Every style keeps its own sensitivity,
smoothing, trail, decay, color, gradient and symbol set; FPS is shared.
Changes apply immediately and are saved to `~/.config/vizp/settings.json` (or
`$XDG_CONFIG_HOME/vizp/settings.json`; the path can be overridden with
`VIZP_CONFIG`). Explicit command-line options take priority for the current
run.

## Launch options

| Option | Action |
|---|---|
| `--list-sources` | list available monitor sources |
| `--source NAME` | select the source manually |
| `--fps N` | target render rate (default: 144) |
| `--trail N` | number of trails to show, 0..31 (default: 16) |
| `--sensitivity DB` | sensitivity in dB, -20..20 |
| `--smooth VALUE` | smoothing, 0..1 |
| `--trail-decay VALUE` | trail decay, 0..1 |
| `--gradient MODE` | `none`, `vertical`, `vertical-mirror`, `horizontal`, `horizontal-mirror` |
| `--line STYLE` | `full` (default) or `thin` (half-blocks `▀`/`▄`) |
| `--style STYLE` | `wave`, `bars`, `radial`, `dots`, `waterfall` |
| `--color COLOR` | `auto`, a name, `#RRGGBB`, `R,G,B` or a hue `0..360` |
| `--no-color` | no ANSI color |
| `--ascii` | strict ASCII instead of `░▒▓█` blocks |
| `--benchmark --seconds N` | headless renderer benchmark |
| `--version` | show the version |
| `--help` | all options and examples |

By default, the monitor of the current sink is used. If automatic selection
does not work, pass a name from `--list-sources`, for example:

```sh
vizp --source alsa_output.pci-0000_00_1b.0.analog-stereo.monitor
```

For detailed installation, update and removal instructions, see
[INSTALL.md](INSTALL.md) (in Russian).

## License

GPL-3.0. See [LICENSE](LICENSE).

---

`vizp` is an independent project and is not affiliated with, endorsed by or
sponsored by Sony Interactive Entertainment. PSP is a trademark of Sony
Interactive Entertainment. No original Sony firmware, code or assets are
included.
