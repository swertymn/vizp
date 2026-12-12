# Установка vizp на Ubuntu

`vizp` — чистый Python-пакет без сторонних библиотек. Для работы нужны только
Python 3.10+ и инструменты PulseAudio/PipeWire (`parec`, `pactl`, при
необходимости `pw-record`).

Поддерживаются Ubuntu 22.04+ и Debian 12+. На Ubuntu 20.04 слишком старый
Python (3.8).

## Вариант 1: .deb (системная установка)

```sh
sudo apt install ./vizp_0.1.0_all.deb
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

## Вариант 2: переносимый архив (без sudo)

```sh
tar -xzf vizp-0.1.0-ubuntu.tar.gz
cd vizp-0.1.0
./install.sh
vizp
```

Если после распаковки потерялся бит выполнения, используйте
`bash install.sh` с теми же аргументами.

По умолчанию установка идёт в `~/.local`:

* `~/.local/bin/vizp` — запуск;
* `~/.local/share/vizp/lib/vizp/` — код;
* `~/.local/share/doc/vizp/` — документация.

Если `~/.local/bin` ещё не в `PATH`:

```sh
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.profile
. ~/.profile
```

### Опции установщика

```sh
./install.sh --install-deps          # доустановить python3/pulseaudio-utils через apt
./install.sh --prefix ~/.local       # явно выбрать каталог
sudo ./install.sh --prefix /usr/local
./install.sh --force                 # перезаписать существующий vizp

./install.sh --uninstall             # удалить, настройки сохранить
./install.sh --uninstall --purge     # удалить вместе с ~/.config/vizp
```

`--install-deps` работает только на Ubuntu/Debian и использует `apt-get`.
Без этого флага установщик ничего не меняет в системе, только копирует файлы.

## Обновление

Запустите установщик новой версии тем же способом. Это заменит код и
лаунчер; `settings.json` не затрагивается.

## Сборка релиза

Из каталога проекта:

```sh
./scripts/build-release.sh
```

Появятся:

```text
dist/vizp_0.1.0_all.deb
dist/vizp-0.1.0-ubuntu.tar.gz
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

**`parec`/`pactl` не найден**

```sh
sudo apt install pulseaudio-utils
```

На PipeWire это клиентские утилиты PulseAudio-совместимости; аудиосервер
менять не нужно. `pw-record` (пакет `pipewire-bin`) тоже поддерживается, но
автовыбор monitor-источника использует `pactl`.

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

**`vizp: command not found`**

Добавьте каталог установки в `PATH` (см. выше) или запустите абсолютным
путём: `~/.local/bin/vizp`.

**Слишком старый Python**

```sh
python3 --version
```

Нужен 3.10+. Обновите Ubuntu или используйте систему с более новым Python.

**`apt` не находит `pulseaudio-utils`**

Обновите список пакетов и повторите:

```sh
sudo apt update
./install.sh --install-deps
```

## Что можно передавать другим

Достаточно отправить один файл:

* `vizp_0.1.0_all.deb` — для Ubuntu/Debian с `sudo`;
* `vizp-0.1.0-ubuntu.tar.gz` — если нужна установка без root.

`SHA256SUMS` стоит приложить для проверки целостности.
