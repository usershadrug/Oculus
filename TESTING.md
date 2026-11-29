# Oculus implementation checks

## Current Oculus stage — Gemini, Qwen, DeepSeek, and Claude provider setup

- Provider selector and separate configuration profiles cover all four providers; environment-key names are mapped per provider.
- DeepSeek is routed through the OpenAI-compatible Chat Completions adapter; Claude uses `/v1/messages`, Anthropic headers, and base64 JPEG blocks. Gemini native transport and Qwen/local-compatible behavior remain covered.
- Connection-test requests use a local mock HTTP server and synthetic image bytes; no real credentials or desktop frames are used.
- Linux sandbox, Python 3.13.16 / PyQt6 6.12.1, `QT_QPA_PLATFORM=offscreen`: **65 tests passed, 2 real-X11 tests skipped**. `python -m compileall -q .` and `git diff --check` pass. This is not native Windows or live-provider validation.

## Current Oculus stage — fixed capture rate

- `DEFAULT_FPS` is 15; the FPS settings tab, persisted preference, and `--fps` CLI override are removed. Existing `settings.json` FPS values are ignored at runtime and discarded when settings are saved.
- Regression coverage checks the fixed runtime target, absent Settings control, removal of the CLI option, and migration of legacy settings.
- Linux sandbox, Python 3.13.16 / PyQt6 6.12.1, `QT_QPA_PLATFORM=offscreen`: **61 tests, 59 passed, 2 skipped** because they require a disposable X server. `python -m compileall -q .` passes. This is not native Windows validation.

## AI Screen Agent v0.9 baseline checks (historical)

## Выполнено в этой поставке

Среда: Linux x64, Python 3.13.15, PyQt6 6.11.0 / Qt 6.11.2, `QT_QPA_PLATFORM=offscreen`. Отдельное окружение, синтетические кадры, mock HTTP API; реальные ключи и пользовательские кадры не используются.

```bash
QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -v
python -m compileall -q .
python -m pyflakes *.py tests/*.py
```

**Итог: 60 тестов, 58 прошли, 2 real-X11 теста пропущены по условию.** Полный прогон: 18.128 с. Compileall и pyflakes — без ошибок. Лог: `docs/test-results.txt`.

Что проверено:

- Старые регрессии Windows-порта: privacy pause / race, pHash, буфер, миграция БД, offline-запреты, анализ/отчёт, тихие подсказки, stop/restart и seek.
- Парсер модели: пустой content, reasoning-only, отказ, text/output_text блоки, fenced JSON/код, think-prefix, XML внутри кода, усечённый ответ, исключение приватных тел ошибок.
- API: пустое тело, общий дедлайн при медленной передаче, отмена до сети, отсутствие незапрошенного fallback, приоритет явного облачного вопроса, строгая сериализация локальной модели и учёт занятых запросов.
- UI-watchdog завершает ожидание, поздний ответ отбрасывается; пустой пузырь не показывается.
- Запись без цели, добавление/очистка цели, удалённые элементы главного окна.
- Три вкладки настроек, сохранение FPS/дизайна без ключа; сохранение AI-параметров при заблокированной вкладке; валидация значений дизайна.
- Отдельно от тестов выполнен offscreen-рендер и визуально просмотрены главное окно (1400×900 и 1050×650), все три вкладки и фиолетовый вариант темы. Проверены читаемость, отсутствие наложений и стрелки контролов. Это не нативный Windows/DPI-тест.

Весовые файлы transformers, реальный GPU и реальные облачные аккаунты не использовались. Моки не подтверждают качество ответов реальной VLM. Два real-X11 теста требуют доступного отдельного X-сервера.

## Дополнительная приёмка 0.9 — не выполнена на Windows

- [ ] Обновление поверх имеющейся установки с сохранением `.venv`, ключей и истории.
- [ ] Обычный вопрос и `/recent` на реальной vision-модели; неверный ключ, 429, пустой финальный content и reasoning-only модель.
- [ ] Превышение заданного ожидания / отмена, поздний ответ, новый вопрос после завершения старого HTTP-запроса.
- [ ] Долгая загрузка локальных весов: watchdog сообщает об ожидании/занятости, не нарушая сериализацию.
- [ ] 100% и 150/200% DPI: все вкладки, скролл настроек, модальные окна, светлый/тёмный пользовательский фон, пресеты.
- [ ] Запись без цели, с целью, Strict без цели; отсутствие ложных оценок соответствия задаче.
- [ ] Сохранение и проверка новой конфигурации API, смена FPS при записи, настройка темы и повторный запуск.

## Windows smoke / приёмка — ещё не выполнены

- [ ] Чистая Windows 10/11, Python 3.10 и 3.12 x64: `install.bat`, `run.bat`.
- [ ] `install.bat -WithQwen`, повторная установка, ошибка pip, отсутствие подходящего Python.
- [ ] Путь проекта/данных с пробелами и кириллицей; writable AppData без elevation.
- [ ] 1/2 монитора, DPI 100/150/200%, отрицательные координаты, 2/10/30 target FPS.
- [ ] 30–60 минут записи: реальные FPS, CPU, RAM, диск; затраты/латентность модели.
- [ ] Заголовок активного окна / .exe; процесс с отказом в доступе; UAC, lock screen, RDP.
- [ ] Ctrl+Shift+Q / Ctrl+Shift+Space в обычном и полноэкранном приложении; конфликт комбинаций; освобождение hotkey после закрытия.
- [ ] Чёрный список процесса и заголовка: чёрное превью, нет приватных JPEG/БД/отправок; возврат к безопасному окну возобновляет запись.
- [ ] Проверить и задокументировать ограничение фоновых окон: Privacy Guard не является полным DLP.
- [ ] Offline при отключённой сети с заранее скачанной Qwen: анализ/чат; с отсутствующими весами — понятная ошибка, без fallback.
- [ ] Оба облачных API на реальных тестовых (не приватных) экранах: валидный JSON, ошибки терминала, релевантный ресёрч, ошибочные рекомендации.
- [ ] Длительный тупик / 6 повторов рутины / учебное видео; оценить пропуски и ложные срабатывания.
- [ ] Quiet hints во время печати/мыши не появляются; после 12 секунд паузы — появляются; Zen молчит, Co-pilot не оценивает уход от задачи.
- [ ] После Stop/закрытия: корректные session boundaries, отчёт, новая карточка восстановления; таймлайн открывает ожидаемый кадр.
- [ ] Команда PowerShell: русский UTF-8 вывод, таймаут, Stop дерева процессов. Не выполнять на ценных данных.

CI-файл `.github/workflows/tests.yml` добавлен для Windows/Linux × Python 3.10/3.12, но удалённый CI здесь **не запускался**. Его зелёный статус сам по себе не заменяет нативную smoke-приёмку.
