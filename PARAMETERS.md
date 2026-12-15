# Параметры и функции

Справочник по CLI-параметрам, константам и внутреннему API `vizp`.
Внутренние функции не являются стабильным публичным API и могут меняться
вместе с реализацией. Результаты замеров приведены на 2026-12-08.

## 1. Командная строка

| Параметр | По умолчанию | Описание |
|---|---|---|
| `vizp` | — | Запуск визуализации системного звука |
| `-h`, `--help` | — | Показать опции, команды и примеры |
| `--version` | — | Показать версию (`vizp 0.2.0`) |
| `--source NAME` | monitor текущего sink | Выбрать monitor-источник вручную |
| `--list-sources` | — | Показать доступные monitor-источники и выйти |
| `--fps N` | `144` | Целевая частота цикла отрисовки, `1..1000` |
| `--trail N` | `16` | Сколько следов показывать, `0..31` |
| `--sensitivity DB` | `0` | Чувствительность в дБ, `-20..20` |
| `--smooth VALUE` | `0` | Сглаживание строк, `0..1` |
| `--trail-decay VALUE` | `0.5` | Затухание следов по возрасту, `0..1` |
| `--gradient MODE` | `none` | Градиент: none/vertical/vertical-mirror/horizontal/horizontal-mirror |
| `--color COLOR` | `auto` | Цвет: auto/имя/HEX/RGB/оттенок |
| `--no-color` | выкл. | Отключить ANSI-цвет; несовместим с `--color` |
| `--ascii` | выкл. | ASCII-символы вместо блоков `░▒▓█` |
| `--line STYLE` | `full` | Стиль линии: `full`/`thin` (`▀`/`▄`, только blocks) |
| `--style STYLE` | `wave` | Визуализация: wave/bars/radial/dots/waterfall |
| `--benchmark` | выкл. | Headless-бенчмарк без аудио и терминала |
| `--seconds SEC` | `10` | Длительность бенчмарка, > 0 |
| `--width W` | `160` | Ширина кадра для бенчмарка |
| `--height H` | `48` | Высота кадра для бенчмарка |

Примеры:

```sh
vizp
vizp --list-sources
vizp --source alsa_output.pci-0000_00_1b.0.analog-stereo.monitor
vizp --trail 0
vizp --trail 24 --color cyan
vizp --sensitivity 6
vizp --sensitivity -3
vizp --smooth 0.8
vizp --trail 24 --trail-decay 0.7
vizp --gradient vertical
vizp --gradient horizontal
vizp --gradient horizontal-mirror
vizp --fps 144 --smooth 0.5
vizp --color cyan --smooth 0.6 --trail 20
vizp --no-color --sensitivity 5 --trail-decay 0.8
vizp --color '#ff7a00'
vizp --color 190
vizp --line thin
vizp --style bars
vizp --style waterfall
vizp --ascii --fps 60
vizp --benchmark --seconds 60
```

Выход из визуализации — `Ctrl+C`.

## 2. Форматы `--color`

| Формат | Пример | Результат |
|---|---|---|
| `auto` | `--color auto` | Автоматический hue-цикл |
| Имя | `--color cyan` | Фиксированный цвет |
| HEX | `--color '#ff7a00'` | `#RRGGBB` или `#RGB` |
| RGB | `--color rgb(0,200,255)` | Компоненты 0..255 |
| RGB без обёртки | `--color 0,200,255` | То же |
| Оттенок | `--color 190` | Фиксированный HSL-оттенок 0..360 |

Имена в порядке панели F1: `auto`, `red`, `orange`, `amber`, `yellow`,
`lime`, `green`, `mint`, `teal`, `cyan`, `sky`, `blue`, `indigo`, `violet`,
`purple`, `magenta`, `pink`, `white`, `gray` (плюс алиасы `aqua`, `grey` и
русские: `красный`, `оранжевый`, `янтарный`, `жёлтый`, `лайм`, `зелёный`,
`мятный`, `бирюзовый`, `циан`, `голубой`, `небесный`, `синий`, `индиго`,
`сиреневый`, `фиолетовый`, `пурпурный`, `розовый`, `белый`, `серый`,
`авто`).

При фиксированном цвете hue-цикл останавливается; меняется только
содержимое кадра. При `auto` цвет продолжает цикл даже на паузе.

## 2a. Чувствительность, сглаживание и затухание

- `--sensitivity DB` — множитель `sensitivity_gain(db)` применяется к
  амплитуде при рендере: `10^(db/20)`. Положительные значения увеличивают
  волну, отрицательные уменьшают. Допустимо `-20..20`.
- `--smooth VALUE` — экспоненциальное сглаживание 50 значений строки.
  Коэффициент считается по реальному `dt`: `1 − exp(−dt / τ)`, где
  `τ = VALUE · 0.08 с`. Поэтому сглаживание не зависит от FPS рендера.
  `0` отключает фильтр, `1` даёт максимальное сглаживание (τ ≈ 80 мс).
- `--trail-decay VALUE` — показатель затухания следов:
  `attenuation = TRAIL_BRIGHTNESS · k^(2.5·VALUE)`, где
  `k = (32 − age)/32`. `0` — без затухания по возрасту, `1` — максимальное.
  Значение `0.5` даёт прежний показатель `1.25`, то есть сохраняет текущий
  внешний вид.

## 2b. Градиенты

| Режим | Геометрия |
|---|---|
| `none` | Один цвет на кадр (по умолчанию) |
| `vertical` | По Y, сверху вниз |
| `vertical-mirror` | По Y, зеркально относительно середины экрана |
| `horizontal` | По X, слева направо |
| `horizontal-mirror` | По X, зеркально относительно центра |

Градиент использует базовый цвет `--color` (или текущий hue-цикл) и
разворачивает оттенок на `GRADIENT_SPREAD = 100°`. Горизонтальные режимы
квантуются на `GRADIENT_BANDS = 24` полосы. Вертикальный режим задаёт цвет
на строку. Зеркальные режимы симметричны относительно центра.

## 2c. Настройки по F1

Во время работы `F1` открывает компактную панель настроек в левом верхнем
углу; `F1` или `Esc` закрывает её. Панель двуязычная (English / Русский).
Она не очищает экран: визуализация продолжает обновляться вокруг панели,
а область панели защищена от перерисовки кадра.

Управление: `Up/Down` — выбор, `Left/Right` — изменение, `F1/Esc` — закрыть.
Также работают `j/k/h/l`.

Панель показывает только настройки, которые влияют на текущий стиль:

- `wave` — чувствительность, сглаживание, следы, затухание, градиент, цвет,
  символы, стиль линии (только для `blocks`), стиль и FPS;
- `bars`, `radial`, `waterfall` — чувствительность, сглаживание, затухание,
  градиент, цвет, символы, стиль и FPS;
- `dots` — то же, что `bars`, плюс число следов.

Высота панели равна числу видимых строк плюс 3 и не превышает 13.
`F2` переключает визуальный стиль по кругу и сохраняет его в конфиг.
Каждый стиль хранит собственные чувствительность, сглаживание, следы,
затухание, набор символов, стиль линии, цвет и градиент; при переключении
стиля подставляется его профиль. FPS общий для всех стилей. Каждое
изменение сразу применяется к текущей сессии и сохраняется в JSON-конфиг,
поэтому действует и при следующем запуске. Явно переданные CLI-флаги на
текущий запуск имеют приоритет над сохранёнными значениями. Панель сохраняет
снимок всех текущих настроек, включая значения, полученные из CLI в этом
запуске.

Путь конфига:

1. `VIZP_CONFIG`, если задан;
2. `$XDG_CONFIG_HOME/vizp/settings.json`;
3. `~/.config/vizp/settings.json`.

Файл создаётся атомарно. Ошибки чтения/записи не ломают визуализацию:
используются значения по умолчанию.

Схема файла:

```json
{
  "version": 1,
  "sensitivity": 0.0,
  "smooth": 0.0,
  "trail": 16,
  "trail_decay": 0.5,
  "gradient": "none",
  "color": "auto",
  "charset": "blocks",
  "line": "full",
  "style": "wave",
  "fps": 144,
  "style_colors": {"wave": "auto", "bars": "cyan", "radial": "magenta", "dots": "lime", "waterfall": "yellow"},
  "style_gradients": {"wave": "none", "bars": "vertical", "radial": "vertical-mirror", "dots": "horizontal", "waterfall": "horizontal-mirror"},
  "style_settings": {
    "wave": {"sensitivity": 0.0, "smooth": 0.0, "trail": 16, "trail_decay": 0.5, "charset": "blocks", "line": "full"},
    "bars": {"sensitivity": 0.0, "smooth": 0.0, "trail": 16, "trail_decay": 0.5, "charset": "blocks", "line": "full"},
    "radial": {"sensitivity": 0.0, "smooth": 0.0, "trail": 16, "trail_decay": 0.5, "charset": "blocks", "line": "full"},
    "dots": {"sensitivity": 0.0, "smooth": 0.0, "trail": 16, "trail_decay": 0.5, "charset": "blocks", "line": "full"},
    "waterfall": {"sensitivity": 0.0, "smooth": 0.0, "trail": 16, "trail_decay": 0.5, "charset": "blocks", "line": "full"}
  }
}
```

Верхние поля `sensitivity`…`line` дублируют активный стиль; старый конфиг
без `style_settings` загружается с верхними значениями для всех стилей.

## 3. Аудиопараметры

| Параметр | Значение | Смысл |
|---|---|---|
| `SAMPLE_RATE` | `48000` | Частота захвата |
| `CHANNELS` | `2` | Stereo |
| Формат | `s16le` | Raw PCM от `parec`/`pw-record` |
| `STALE_SECONDS` | `0.5` | Порог устаревания последнего чанка |
| Кольцо | 1 секунда | `SampleRing(rate, seconds=1.0)` |
| Моно-смешение | `(L + R) / 65536` | Нормализация в `[-1, 1]` |
| Capture latency | 20 мс | `--latency-msec=20` / `--latency=20ms` |

## 4. DSP и история

| Параметр | Значение | Смысл |
|---|---|---|
| `POINTS` | `50` | Точек в строке |
| `WINDOW_SECONDS` | `0.00625` | Окно анализа 6.25 мс |
| `window_len` | `floor(0.00625·rate)` | 300 при 48 кГц, 275 при 44.1 кГц |
| `HANN` | `0.5−0.5·cos(2πi/50)` | Окно Ханна, знаменатель 50 |
| `SILENCE_PEAK` | `0.003` | Порог тишины (−50 дБFS) |
| `HISTORY_ROWS` | `32` | Строк в кольце истории |
| `HISTORY_HZ` | `30` | Частота записи истории |
| `MAX_SMOOTH_TAU` | `0.08` | Максимальная постоянная сглаживания |
| Длина следа | `32/30 ≈ 1.07 с` | Для полного кольца |

`FrameBuilder.build(window)` берёт последние `window_len` отсчётов,
проверяет пик, выбирает 50 равноотстоящих точек и применяет Ханна один раз.

`HistoryBuffer.push(row)` записывает строку в кольцо; возраст 0 — самая новая
строка. Снимок неизменяемый: `HistorySnapshot(rows, version, spectrum)`.

`RowSmoother(smooth=0, max_tau=0.08)` — экспоненциальный фильтр строки.
В движке используются два таких фильтра: для строк волны и для 32 полос
спектра. `apply(row, dt)` обновляет состояние по реальному времени; при
`smooth=0` возвращает вход без изменений. `τ = smooth · max_tau`.

## 5. Рендер

| Параметр | Значение | Смысл |
|---|---|---|
| `AXIS_RATIO` | `0.545` | Ось на 54.5 % высоты |
| `AMPLITUDE_RATIO` | `100/272` | Амплитуда `H·100/272` |
| `HUE_START` | `190°` | Стартовый оттенок |
| `HUE_DEG_PER_SEC` | `5.1` | Скорость hue-цикла |
| `DEFAULT_TRAIL` | `16` | Показываемых следов по умолчанию |
| `MAX_TRAIL` | `31` | Максимум следов (текущая + 31 = 32 строки) |
| `TRAIL_BRIGHTNESS` | `0.16` | Базовая яркость следа |
| `TRAIL_DECAY_DEFAULT` | `0.5` | Значение по умолчанию для `--trail-decay` |
| `TRAIL_DECAY_CURVE` | `2.5` | Коэффициент показателя затухания |
| `BLOCK_RAMP` | `" ░▒▓█"` | Блоки плотности |
| `ASCII_RAMP` | `" .:-=+*#%@"` | ASCII-плотность |
| `DEFAULT_CHARSET` | `"blocks"` | Режим символов по умолчанию |
| `SPECTRUM_BANDS` | `32` | Лог-полос спектра |
| `SPECTRUM_FFT_SIZE` | `1024` | Размер FFT для спектра |
| `SPECTRUM_FLOOR_DB` | `-42` | Нижний порог шкалы спектра |
| `LINE_STYLES` | `full, thin` | Стили текущей линии |
| `VISUAL_STYLES` | `wave, bars, radial, dots, waterfall` | Стили визуализации |
| `GRADIENTS` | `none, vertical, vertical-mirror, horizontal, horizontal-mirror` | Режимы градиента |
| `GRADIENT_SPREAD` | `100°` | Размах оттенка градиента |
| `GRADIENT_BANDS` | `24` | Полос квантования по X |

Следы старше `trail` не рисуются. При `--trail 0` остаётся только текущая
линия. История при этом всё равно хранит 32 строки. `--trail-decay` меняет
только яркость старых следов и не меняет кольцо или лимит `--trail`.

## 6. Тайминг и бенчмарк

| Параметр | Значение | Смысл |
|---|---|---|
| `TARGET_FPS` | `144` | Цель рендер-цикла |
| Бюджет кадра | `1000/144 ≈ 6.94 мс` | Для 144 FPS |
| `CAPACITY_FRAMES` | `720` | Кадров в free-running замере |
| Порог FPS | `≥ 90 %` цели | Проверка бенчмарка |
| Порог p99 интервалов | `≤ 3×` бюджета | Равномерность |
| Порог памяти | `< 16 МБ` | Деградация памяти |

Планировщик использует абсолютные дедлайны по `time.monotonic()`. Если
кадр не успел, пропущенные дедлайны отбрасываются без догоняющего всплеска.
`time.sleep()`/`Event.wait()` используются вместо busy-wait.

## 7. Переменные окружения

| Переменная | Значение | Действие |
|---|---|---|
| `VIZP_DEBUG` | `1` | Пробросить traceback вместо краткого сообщения |
| `VIZP_CONFIG` | путь | Переопределить файл настроек |
| `COLUMNS` | число | Fallback ширины, если размер терминала недоступен |
| `LINES` | число | Fallback высоты, если размер терминала недоступен |
| `LANG`/`LC_ALL` | UTF-8 | Желательно для блоков `░▒▓█` |

Если терминал не поддерживает UTF-8, используйте `--ascii`.

## 8. Функции и классы по модулям

### `vizp.dsp`

| Функция/класс | Описание |
|---|---|
| `sensitivity_gain(db) -> float` | Множитель `10^(db/20)`; нечисловые значения → 0 дБ |
| `FrameBuilder(sample_rate=48000)` | Строитель строки; `.window_len` — длина окна |
| `FrameBuilder.build(window) -> list[float]` | 50 значений после Ханна; короткий/битый вход → нули |
| `RowSmoother(smooth=0, max_tau=0.08)` | Экспоненциальное сглаживание строки |
| `RowSmoother.apply(row, dt)` | Шаг фильтра по реальному времени |
| `RowSmoother.reset()` | Сбросить состояние фильтра |
| `HistoryBuffer(rows=32, points=50)` | Кольцевой буфер истории |
| `HistoryBuffer.push(row)` | Записать строку; проверяет длину, чистит NaN/inf |
| `HistoryBuffer.reset()` | Обнулить историю и сбросить голову |
| `HistoryBuffer.snapshot() -> HistorySnapshot` | Неизменяемый снимок в порядке возраста |
| `HistoryBuffer.version` | Счётчик изменений |
| `HistorySnapshot(rows, version, spectrum)` | `rows[0]` — новая строка, `rows[31]` — старая; `spectrum` — история спектра |

### `vizp.audio`

| Функция/класс | Описание |
|---|---|
| `AudioUnavailable` | Понятная ошибка аудиоподсистемы |
| `MonitorSource(id, name, driver, spec, state)` | Monitor-источник |
| `parse_monitor_sources(output)` | Разбор `pactl list short sources` |
| `list_monitors(timeout=3.0)` | Список monitor-источников |
| `get_default_sink(timeout=3.0)` | Имя sink по умолчанию или `None` |
| `choose_monitor(explicit=None)` | Явный источник, default monitor или fallback |
| `build_capture_command(monitor, rate=48000, channels=2)` | Команда и backend (`parec`/`pw-record`) |
| `SampleRing(rate=48000, seconds=1.0)` | Потокобезопасное моно-кольцо |
| `SampleRing.write_s16_stereo(data)` | Запись raw s16le stereo |
| `SampleRing.write_mono(values)` | Запись готовых float-значений |
| `SampleRing.read_last(count)` | Последние `count` значений |
| `SampleRing.clear()` | Очистка кольца |
| `SampleRing.count` | Сколько валидных значений |
| `SampleRing.last_chunk_at` | Время последнего чанка (monotonic) |
| `CaptureSource(monitor, ring=None, rate=48000)` | Фоновый процесс захвата |
| `CaptureSource.start(timeout=1.5)` | Запуск и ожидание первых данных |
| `CaptureSource.stop()` | Остановка процесса и потока |
| `CaptureSource.fatal_error` | Фатальная ошибка или `None` |
| `CaptureSource.last_error` | Последняя ошибка |
| `CaptureSource.__enter__/__exit__` | Контекстный менеджер |

### `vizp.engine`

| Функция/класс | Описание |
|---|---|
| `VisualizerEngine(ring, sample_rate=48000, history_hz=30, stale_after=0.5, smooth=0)` | Движок истории |
| `engine.tick(now=None) -> HistorySnapshot` | Один шаг: кольцо → строка → история |
| `engine.snapshot() -> HistorySnapshot` | Текущий снимок |
| `engine.reset()` | Сбросить историю |
| `engine.start()/stop()` | Фоновый поток 30 Гц |
| `engine.error` | Ошибка обработки или `None` |
| `engine.last_row_at` | Время последней строки |
| `engine.builder` | Используемый `FrameBuilder` |

### `vizp.render`

| Функция/класс | Описание |
|---|---|
| `parse_color(value) -> tuple[int,int,int] \| None` | Разбор `--color`; `None` — auto |
| `render_frame(history, width, height, sensitivity_db=0, charset="blocks", trail=16, trail_decay=0.5, line_style="full", style="wave", spectrum=None)` | История → `AsciiFrame` |
| `AsciiFrame(width, height, data)` | Кадр; `.row(y)` — строка символов |
| `hue_to_rgb(hue, lightness=0.45)` | HSL-оттенок → RGB |
| `hue_at(elapsed, start=190)` | Оттенок с учётом времени |
| `next_visual_style(style)` | Следующий стиль по кругу для F2 |
| `SpectrumAnalyzer(sample_rate=48000)` | FFT 1024 → 32 лог-полосы 0..1 по мощности бинов |
| `SpectrumAnalyzer.analyze(samples)` | Спектр последних 1024 отсчётов |
| `amplitude_cells(height, sensitivity_db=0)` | Амплитуда в строках |
| `axis_row(height)` | Позиция оси |
| `AnsiScreen(output, color=True, fixed_rgb=None, gradient="none")` | Дифференциальный ANSI-вывод, цвет/градиент |
| `screen.draw(frame, hue) -> int` | Вывести изменения; возвращает число байт |
| `screen.force_repaint()` | Сбросить предыдущий кадр |
| `screen.set_overlay_rect(x, y, w, h)` | Защитить прямоугольник панели от перерисовки |
| `screen.clear_overlay_rect()` | Снять защиту панели |
| `screen.color_sequence(hue)` | SGR текущего цвета для восстановления после панели |
| `screen.bytes_written`, `.frames_drawn`, `.full_repaints` | Метрики вывода |

### `vizp.settings`

| Функция/класс | Описание |
|---|---|
| `RuntimeSettings` | Текущие настройки сессии (sensitivity, smooth, trail, decay, gradient, color, charset, line, style, fps) |
| `RuntimeSettings.from_args(args)` | Начальные значения из CLI |
| `SettingsPanel` | Компактная двуязычная панель F1 поверх визуализации |
| `SettingsPanel.bounds(width, height)` | Размер панели с учётом терминала |
| `SettingsPanel.handle(key, settings)` | Навигация и изменение значений |
| `SettingsPanel.render(terminal, settings, color_sgr=None)` | Отрисовка панели и восстановление цвета |
| `KeyParser.feed(data)` | Разбор F1, стрелок, Esc и одиночных клавиш |
| `config_path() -> Path` | Путь к JSON-конфигу с учётом `VIZP_CONFIG`/XDG |
| `load_settings(path=None) -> RuntimeSettings` | Чтение и валидация настроек |
| `save_settings(settings, path=None) -> bool` | Атомарная запись JSON |
| `explicit_options(argv) -> set[str]` | Какие длинные CLI-опции переданы явно |
| `apply_saved_settings(args, saved, explicit)` | Наложение сохранённых значений с приоритетом CLI |

### `vizp.terminal`

| Функция/класс | Описание |
|---|---|
| `TerminalError` | Ошибка терминала |
| `Terminal(in_fd=None, output=None)` | Контекстный менеджер терминала |
| `Terminal.size() -> (columns, rows)` | Размер, минимум 1×1 |
| `Terminal.write(data)` | Запись и flush |
| `Terminal.read_keys(limit=64)` | Неблокирующее чтение клавиш |
| `Terminal.__enter__/__exit__` | Alternate screen, cbreak, восстановление |

### `vizp.app`

| Функция | Описание |
|---|---|
| `run_visualizer(args) -> int` | Запуск аудио, движка и главного цикла |
| `TARGET_FPS` | `144` |
| Внутренние `_install_signals`/`_restore_signals` | SIGINT/SIGTERM/SIGHUP и SIGWINCH |
| Внутренний `_render_loop` | Дедлайны, resize, рендер, вывод |

### `vizp.bench`

| Функция | Описание |
|---|---|
| `run_benchmark(args) -> int` | Headless-бенчмарк, печать отчёта |
| `_free_running(width, height, fps, color, charset, trail, fixed_rgb, trail_decay, sensitivity_db, smooth, gradient, line_style, style)` | Замер без ожидания |
| `_paced(seconds, width, height, fps, color, charset, trail, fixed_rgb, trail_decay, sensitivity_db, smooth, gradient, line_style, style)` | Замер с целевыми интервалами |
| `_synthetic_row(t)` | Синтетический сигнал |
| `_percentile(values, fraction)` | p99 и другие перцентили |
| `_rss_kb()` | Текущий RSS из `/proc/self/statm` |

### `vizp.cli`

| Функция | Описание |
|---|---|
| `build_parser() -> argparse.ArgumentParser` | Парсер CLI и help |
| `main(argv=None) -> int` | Точка входа; коды 0/1/2/130 |

## 9. Взаимодействие параметров

- `--fps` меняет только цикл отрисовки; история остаётся 30 Гц.
- `--sensitivity` меняет амплитуду при рендере, не меняя данные строки.
- `--smooth` меняет только скорость перехода строк; история и её буфер
  остаются прежними, время сглаживания не зависит от `--fps`.
- `--trail-decay` меняет только затухание старых строк, не `--trail` и не
  кольцевую историю.
- `--trail` меняет только отображение; буфер истории остаётся 32 строки.
- `--gradient` меняет только раскраску; геометрия, история и яркость не
  меняются. При `--no-color` градиент не виден.
- Панель F1 — компактный оверлей, а не полноэкранный режим: визуализация
  продолжает обновляться, а прямоугольник панели исключается из ANSI-диффа.
- `F1` сохраняет настройки в JSON и применяет их при следующем запуске.
- Явные CLI-параметры важнее сохранённых; неэкспортированные CLI-значения
  остаются начальными.
- `--gradient` и `--color` совместимы: фиксированный цвет становится базой
  градиента.
- `--color` фиксирует цвет; `auto` возвращает hue-цикл.
- `--color` и `--no-color` несовместимы.
- `--ascii` меняет только набор символов; цвета и геометрия не меняются.
- `--line thin` меняет только отрисовку текущей линии: полублоки дают вдвое
  больше вертикальных позиций. Следы, цвета и история не меняются.
- В режиме `--ascii` стиль `thin` игнорируется, чтобы сохранить строгий ASCII.
- `--style` меняет способ отрисовки истории; чувствительность, сглаживание,
  следы, затухание, набор символов, стиль линии, цвет и градиент
  запоминаются отдельно для каждого стиля; FPS общий.
- `F2` циклически переключает стили и сохраняет выбор; явный `--style`
  перекрывает сохранённое значение на текущий запуск.
- В панели F1 видны только параметры, влияющие на текущий стиль; при
  переключении стиля подставляется его сохранённый профиль.
- `--line` влияет только на `wave` с блоками; остальные стили строят свою
  геометрию, в ASCII-режиме стиль линии скрыт.
- `--trail` влияет на `wave` и `dots`; у `bars`, `radial` и `waterfall`
  параметр скрыт, потому что они не рисуют следы.
- `--source` отключает автопоиск monitor-источника.
- `--benchmark` не использует аудио и реальный терминал; параметры кадра
  задаются `--width`/`--height`.

## 10. Связанные документы

- [ARCHITECTURE.md](ARCHITECTURE.md) — архитектура и поток данных.
- [CHANGELOG.md](CHANGELOG.md) — история изменений.
- [README.md](README.md) — установка и запуск.
- [README.ru.md](README.ru.md) — русская версия README.

## 11. Проверки

- `pytest`: 225 headless-тестов.
- `ruff check` и `ruff format --check` без ошибок.
- `python -m compileall` без ошибок.
- Все восемь примеров команд из задания запущены в PTY с поддельным
  `parec`; коды 0, без traceback.
- Бенчмарк с новыми параметрами (`--sensitivity 6 --smooth 0.5
  --trail-decay 0.7 --trail 24 --color cyan`): 144.00 FPS, память +1.00 МБ.
- `--line thin` на 160×48: 144.00 FPS, рендер в пределах бюджета.
- Все пять стилей на 160×48 держат 144.00 FPS; самый тяжёлый — waterfall.
- Установщик проверен во временном префиксе, включая путь с пробелами;
  `.deb` и переносимый архив собраны и распакованы.
- Градиенты `vertical`, `vertical-mirror`, `horizontal`, `horizontal-mirror`: 144.00 FPS
  в 5-секундных headless-замерах.
- F1 проверен в PTY: панель открывается поверх визуализации, значение
  чувствительности меняется стрелкой, визуализация продолжает выводиться,
  панель закрывается, файл настроек обновляется, а новая сессия без
  CLI-флагов показывает сохранённое значение.
- Сохранение/чтение JSON, повреждённый конфиг, клампинг значений и
  приоритет явных CLI-флагов проверены тестами.
- Профили настроек по стилям, скрытие неактуальных строк панели F1 и
  сглаживание спектра проверены тестами.
