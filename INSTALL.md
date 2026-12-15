# Установка vizp

`vizp` — чистый Python-пакет без сторонних библиотек. Для работы нужны Linux,
Python 3.10+ и инструменты PulseAudio/PipeWire (`parec` или `pw-record`, а
также `pactl` для автоматического выбора monitor-источника).

Установщик `install.sh` работает на любом Linux-дистрибутиве с `bash` и
умеет три вещи: установить, обновить и удалить `vizp`. Для самого `vizp`
права root не нужны: по умолчанию всё ставится в `~/.local`; `sudo` может
понадобиться только для `--install-deps`.

## Быстрая установка

Скачайте последний архив на странице
[GitHub Releases](https://github.com/swertymn/vizp/releases/latest), затем
распакуйте:

```sh
tar -xzf vizp-0.3.0-linux.tar.gz
cd vizp-0.3.0
./install.sh --install-deps
vizp
```

Одной командой (для публичного репозитория; из приватного скачайте архив
через веб-интерфейс GitHub):

```sh
curl -fsSL https://raw.githubusercontent.com/swertymn/vizp/main/install.sh | bash -s -- --install-deps
```

Если после распаковки потерялся бит выполнения, используйте
`bash install.sh` с теми же аргументами.

Без `--install-deps` установщик не меняет систему: он только проверяет
зависимости, копирует код `vizp` и создаёт лаунчер. Недостающие пакеты нужно
поставить вручную (см. таблицу ниже).

## Что установится

При установке в `~/.local`:

* `~/.local/bin/vizp` — запуск;
* `~/.local/share/vizp/lib/vizp/` — код пакета;
* `~/.local/share/doc/vizp/` — документация.

Если `~/.local/bin` ещё не в `PATH`:

```sh
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.profile
. ~/.profile
```

При запуске от root без `--prefix` установка идёт в `/usr/local`:
`/usr/local/bin/vizp`, `/usr/local/share/vizp/lib/vizp/`. Для системной
установки:

```sh
sudo ./install.sh --prefix /usr/local --install-deps
```

Настройки в `~/.config/vizp/settings.json` (или
`$XDG_CONFIG_HOME/vizp/settings.json`) не входят в установку и не
затрагиваются при обновлении и обычном удалении.

## Опции установщика

| Опция | Действие |
|---|---|
| *(без опции)* | установить или переустановить `vizp` |
| `--update` | обновить существующую установку |
| `--latest` | скачать свежие исходники с GitHub вместо локальных |
| `--source DIR` | взять исходники из каталога `DIR` |
| `--prefix DIR` | каталог установки (по умолчанию `~/.local`, от root — `/usr/local`) |
| `--python PATH` | явно выбрать Python 3.10+ |
| `--install-deps` | доустановить `python3` и `pulseaudio-utils`/`libpulse` |
| `--force` | перезаписать чужой файл `vizp` или удалить его |
| `--uninstall` | удалить `vizp`, настройки сохраняются |
| `--purge` | вместе с `--uninstall` удалить настройки |
| `-h`, `--help` | показать справку |

Полезные переменные окружения:

* `VIZP_PREFIX` — то же, что `--prefix`;
* `VIZP_SOURCE_DIR` — то же, что `--source`;
* `VIZP_REPO` — репозиторий GitHub (по умолчанию `swertymn/vizp`);
* `VIZP_REF` — ветка или тег (по умолчанию `main`);
* `VIZP_ARCHIVE_URL` — готовый URL архива с исходниками;
* `GH_TOKEN` или `GITHUB_TOKEN` — токен для приватного репозитория. Если
  токена нет, но `gh` авторизован, установщик возьмёт токен оттуда.

Примеры:

```sh
./install.sh --prefix "$HOME/.local"
./install.sh --install-deps
sudo ./install.sh --prefix /usr/local --install-deps
./install.sh --force
```

## Обновление

Обновление из нового архива:

```sh
tar -xzf vizp-0.3.0-linux.tar.gz
cd vizp-0.3.0
./install.sh --update
```

Обновление последней версией с GitHub:

```sh
./install.sh --update --latest
```

При обновлении заменяются код и лаунчер; `settings.json` не затрагивается.
Версия берётся из `vizp/__init__.py`; при `--latest` можно выбрать ветку или
тег через `VIZP_REF`:

```sh
VIZP_REF=beta ./install.sh --update --latest
```

Для приватного репозитория:

```sh
GH_TOKEN=github_pat_... ./install.sh --update --latest
```

## Удаление

```sh
./install.sh --uninstall             # код и лаунчер
./install.sh --uninstall --purge     # ещё и ~/.config/vizp
```

Если установка была системной, укажите тот же префикс:

```sh
sudo ./install.sh --prefix /usr/local --uninstall
```

Для установки из `.deb` используйте штатное удаление `apt`:

```sh
sudo apt remove vizp
```

## Зависимости по дистрибутивам

`--install-deps` сам определяет менеджер пакетов и ставит недостающее:

| Дистрибутив | Менеджер | Пакеты |
|---|---|---|
| Debian, Ubuntu | `apt` | `python3`, `pulseaudio-utils` |
| Fedora, RHEL | `dnf`/`yum` | `python3`, `pulseaudio-utils` |
| Arch Linux | `pacman` | `python`, `libpulse` |
| openSUSE | `zypper` | `python3`, `pulseaudio-utils` |
| Alpine | `apk` | `python3`, `pulseaudio-utils` |
| Void Linux | `xbps` | `python3`, `pulseaudio-utils` |
| Solus | `eopkg` | `python3`, `pulseaudio-utils` |
| Gentoo | `emerge` | вручную: `dev-lang/python`, `media-sound/pulseaudio` или PipeWire |
| NixOS | `nix` | вручную: `python3`, `pulseaudio` или PipeWire |

На системах с PipeWire пакет `pulseaudio-utils` — это только клиентские
утилиты PulseAudio-совместимости; аудиосервер менять не нужно. Для захвата
достаточно `parec` (PulseAudio/pipewire-pulse) или `pw-record` (PipeWire).

Ручная установка на популярных системах:

```sh
# Debian/Ubuntu
sudo apt install python3 pulseaudio-utils

# Fedora
sudo dnf install python3 pulseaudio-utils

# Arch
sudo pacman -S python libpulse

# openSUSE
sudo zypper install python3 pulseaudio-utils

# Alpine
sudo apk add bash python3 pulseaudio-utils

# Void
sudo xbps-install python3 pulseaudio-utils
```

Установщик требует `bash`. На Alpine он не входит в базовую систему:
`sudo apk add bash` (или запускайте `apk add`-команды вручную).

## Ubuntu/Debian: .deb

Скачайте `vizp_0.3.0_all.deb` на странице
[GitHub Releases](https://github.com/swertymn/vizp/releases/latest) или
соберите его командой `./scripts/build-release.sh`.

Системная установка:

```sh
sudo apt install ./vizp_0.3.0_all.deb
vizp
```

`apt` сам подтянет `python3` и `pulseaudio-utils`, если их нет.

Что установится:

* `/usr/bin/vizp` — запуск;
* `/opt/vizp/lib/vizp/` — код пакета;
* `/usr/share/doc/vizp/` — документация.

Удаление:

```sh
sudo apt remove vizp
```

Настройки в `~/.config/vizp/settings.json` при удалении сохраняются.

## Из исходников

```sh
# из каталога проекта
uv tool install .
# или: python3 -m pip install .
# или: pipx install .
```

## Сборка релиза

Из каталога проекта:

```sh
./scripts/build-release.sh
```

Появятся:

```text
dist/vizp_0.3.0_all.deb
dist/vizp-0.3.0-linux.tar.gz
dist/SHA256SUMS
```

Проверка контрольных сумм:

```sh
cd dist
sha256sum -c SHA256SUMS
```

Для `.deb` можно переопределить сопровождающего:

```sh
MAINTAINER='Имя <mail@example.com>' ./scripts/build-release.sh
```

## Если что-то не работает

**`vizp: command not found`**

Добавьте каталог установки в `PATH` (см. выше) или запустите абсолютным
путём: `~/.local/bin/vizp`.

**Слишком старый Python**

```sh
python3 --version
```

Нужен 3.10+. Установщик сам ищет `python3.13`, `python3.12`, `python3.11` и
`python3.10`, если системный `python3` старее. На Ubuntu 20.04 слишком старый
Python (3.8) — обновите систему или поставьте более новый Python отдельно.

**`parec`/`pactl` не найден**

```sh
./install.sh --install-deps
```

Если пакет не находится, обновите индекс пакетов:

```sh
sudo apt update          # Debian/Ubuntu
sudo dnf makecache       # Fedora
sudo pacman -Sy          # Arch
```

`pw-record` (PipeWire) тоже поддерживается, но автоматический выбор
monitor-источника использует `pactl`.

**`vizp: запуск возможен только в терминале`**

Запускайте `vizp` из обычного терминала, а не из файлового менеджера.
Для headless-проверки без терминала и звука:

```sh
vizp --benchmark --seconds 10
```

**Не находится monitor-источник**

```sh
vizp --list-sources
vizp --source NAME
```

**Не удаётся обновление с GitHub**

Для приватного репозитория нужен токен:

```sh
GH_TOKEN=github_pat_... ./install.sh --update --latest
```

Либо скачайте архив вручную и выполните `./install.sh --update` из него.

**`apt` не находит `pulseaudio-utils`**

Обновите список пакетов и повторите:

```sh
sudo apt update
./install.sh --install-deps
```

**Что можно передавать другим**

* `vizp-0.3.0-linux.tar.gz` — установка на любой Linux-дистрибутив (сам `vizp`
  ставится без root; зависимости — через `--install-deps` и `sudo` или
  вручную);
* `vizp_0.3.0_all.deb` — системная установка на Ubuntu/Debian с `sudo`.

`SHA256SUMS` стоит приложить для проверки целостности.
