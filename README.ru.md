<p align="center">
  <a href="README.md">English</a> · <strong>Русский</strong>
</p>

<p align="center">
  <a href="https://github.com/swertymn/vizp/releases"><img src="https://img.shields.io/github/v/release/swertymn/vizp?style=flat-square&label=release&color=7c5cff" alt="Release"></a>
  <a href="https://github.com/swertymn/vizp/actions/workflows/ci.yml"><img src="https://github.com/swertymn/vizp/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square" alt="Python">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0-blue?style=flat-square" alt="License"></a>
</p>

![vizp demo](docs/demo.gif)

# vizp — терминальный аудиовизуализатор

`vizp` показывает системный звук Linux (PipeWire/PulseAudio) как живую
осциллограмму в стиле визуализатора Sony PSP №3: плавную линию с затухающей
историей и медленно меняющимся цветом. Никакого GUI, плеера и лишнего
интерфейса — весь экран занят визуализацией.

## Возможности

- Пять стилей: `wave` — классическая волна PSP, `bars` — полноэкранный
  спектральный эквалайзер с равными промежутками, `radial` — симметричный
  залитый полярный спектр с опорным кольцом, `dots` — LED-матрица спектра,
  `waterfall` — точечная скользящая спектрограмма время-частота.
- Каждый визуализатор запоминает свои цвет, градиент, чувствительность,
  сглаживание, число следов, затухание и набор символов при переключении стилей.
- История из 32 строк: настраиваются число следов и скорость их затухания.
- Панель F1 показывает только настройки, которые реально влияют на текущий стиль.
- Сглаживание работает и для волны, и для спектральных стилей; FPS общий.
- Автоматический hue-цикл или 18 именованных цветов по порядку радуги в
  панели F1, а также HEX/RGB/оттенок; вертикальный и горизонтальный градиенты.
- Блоки `░▒▓█` (плюс `▁▂▃▄▅▆▇▀▄▔` для столбцов и гладких краёв, `·•●` для
  точечных стилей) или строгий ASCII.
- Настройки сохраняются между запусками.
- Адаптация к размеру терминала, корректный выход и восстановление экрана.

## Установка

### Любой дистрибутив Linux

Один скрипт `install.sh` умеет устанавливать, обновлять и удалять `vizp`.
Нужны bash и Python 3.10+ (на Alpine: `apk add bash`); зависимости
(`python3`, `pulseaudio-utils` или `libpulse`) можно доустановить
автоматически. Поддерживаются `apt`, `dnf`/`yum`, `pacman`, `zypper`, `apk`,
`xbps` и `eopkg`; на остальных системах установщик подскажет нужные команды.

Скачайте последний архив на странице
[GitHub Releases](https://github.com/swertymn/vizp/releases/latest), затем
установите:

```sh
tar -xzf vizp-0.3.0-linux.tar.gz
cd vizp-0.3.0
./install.sh --install-deps
vizp
```

Одной командой (для публичного репозитория; из приватного скачайте архив):

```sh
curl -fsSL https://raw.githubusercontent.com/swertymn/vizp/main/install.sh | bash -s -- --install-deps
```

Обновление и удаление:

```sh
./install.sh --update           # обновить из нового архива
./install.sh --update --latest  # скачать свежую версию с GitHub
./install.sh --uninstall        # удалить, настройки сохранить
./install.sh --uninstall --purge  # удалить вместе с настройками
```

По умолчанию установка идёт в `~/.local`, а при запуске от root — в
`/usr/local`. Каталог меняется через `--prefix`. Без `--install-deps`
установщик только копирует файлы и не меняет систему; для установки
системных зависимостей может понадобиться `sudo`.

### Ubuntu/Debian: .deb

Скачайте `vizp_0.3.0_all.deb` на странице
[GitHub Releases](https://github.com/swertymn/vizp/releases/latest) или соберите
релизные файлы командой `./scripts/build-release.sh`.

```sh
sudo apt install ./vizp_0.3.0_all.deb
vizp
```

### Из исходников

Требования: Linux с PipeWire или PulseAudio, Python 3.10+, `parec`
(PulseAudio/pipewire-pulse) или `pw-record` (PipeWire), `pactl` для
автоматического выбора monitor-источника.

```sh
# из каталога проекта
uv tool install .
# или: python3 -m pip install .
# или: pipx install .
```

## Запуск

```sh
vizp
```

При запуске сразу открывается визуализация системного аудиовыхода. Выход —
`Ctrl+C`; терминал и курсор восстанавливаются.

## Управление

Основное управление:

| Клавиша | Действие |
|---|---|
| `F1` | открыть или закрыть панель настроек |
| `F2` | переключить стиль визуализации |
| `Ctrl+C` | выйти |

`F1` открывает компактную панель в левом верхнем углу; визуализация
продолжает обновляться вокруг неё. Панель двуязычная (English / Русский).

В панели:

| Клавиша | Действие |
|---|---|
| `↑` / `↓` или `j` / `k` | выбрать параметр |
| `←` / `→` или `h` / `l` | изменить значение |
| `F2` | сменить стиль |
| `F1`, `Esc` или `q` | закрыть панель |

Панель показывает только то, что относится к текущему стилю: следы — для
`wave` и `dots`, стиль линии — только для `wave` в режиме блоков, а
визуальный стиль и FPS — всегда. Каждый стиль хранит свои чувствительность,
сглаживание, следы, затухание, цвет, градиент и набор символов; FPS общий.
Изменения применяются сразу и сохраняются в `~/.config/vizp/settings.json`
(или `$XDG_CONFIG_HOME/vizp/settings.json`; путь можно переопределить через
`VIZP_CONFIG`). Явные параметры командной строки имеют приоритет на текущий
запуск.

## Параметры запуска

| Параметр | Действие |
|---|---|
| `--list-sources` | показать доступные monitor-источники |
| `--source NAME` | выбрать источник вручную |
| `--fps N` | целевая частота отрисовки (по умолчанию 144) |
| `--trail N` | сколько следов показывать, 0..31 (по умолчанию 16) |
| `--sensitivity DB` | чувствительность в дБ, -20..20 |
| `--smooth VALUE` | сглаживание 0..1 |
| `--trail-decay VALUE` | затухание следов 0..1 |
| `--gradient MODE` | `none`, `vertical`, `vertical-mirror`, `horizontal`, `horizontal-mirror` |
| `--line STYLE` | `full` (по умолчанию) или `thin` (полублоки `▀`/`▄`) |
| `--style STYLE` | `wave`, `bars`, `radial`, `dots`, `waterfall` |
| `--color COLOR` | `auto`, имя, `#RRGGBB`, `R,G,B` или оттенок `0..360` |
| `--no-color` | без ANSI-цвета |
| `--ascii` | строгий ASCII вместо блоков `░▒▓█` |
| `--benchmark --seconds N` | headless-проверка рендерера |
| `--version` | показать версию |
| `--help` | все параметры и примеры |

По умолчанию берётся monitor текущего sink. Если автоматический выбор не
работает, укажите имя из `--list-sources`, например:

```sh
vizp --source alsa_output.pci-0000_00_1b.0.analog-stereo.monitor
```

Подробности установки, обновления и удаления — в [INSTALL.md](INSTALL.md).

## Лицензия

GPL-3.0. См. [LICENSE](LICENSE).

---

`vizp` — независимый проект, не связанный с Sony Interactive Entertainment,
не одобренный и не спонсируемый ею. PSP — торговая марка Sony Interactive
Entertainment. Оригинальные файлы прошивки, код и ассеты Sony не включены.
