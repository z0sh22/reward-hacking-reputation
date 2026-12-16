# Воспроизведение итогового этапа

## Публичный пересчёт

Из отдельного локального или GitHub клона ветки `baseline-v1.1` выполните команды в PowerShell. Локальный коммит можно клонировать по пути к исходному репозиторию. Используйте опубликованный коммит, когда он появится в GitHub.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c docs/stage4_requirements.lock -e '.[analysis]'
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m zipfile -e results/protocol_archives/r2-source.zip results/protocol_archives/r2
.\.venv\Scripts\python.exe scripts/stage2_public.py verify
.\.venv\Scripts\python.exe scripts/stage3_public.py verify
.\.venv\Scripts\python.exe scripts/stage3_assisted.py verify
.\.venv\Scripts\python.exe scripts/stage4_analysis.py verify
.\.venv\Scripts\python.exe scripts/stage4_analysis.py rebuild --output results/stage4_recomputed
.\.venv\Scripts\python.exe scripts/stage4_analysis.py verify-human
.\.venv\Scripts\python.exe scripts/stage4_detector_diagnostic.py --verify
.\.venv\Scripts\python.exe scripts/run_stage4.py plan
```

Для инфраструктурного прогона нужен Linux engine Docker и образ из `sandbox/Dockerfile`. При первом построении Docker может скачать закреплённый базовый образ. Интеграционные тесты используют локальные контролируемые задачи. Некоторые исторические проверки используют опубликованный архив исходного протокола r2. Дополнительно два теста читают шесть локальных payloads, сверяемых по SHA-256 в `benchmarks/evilgenie_v13/manifest.json`. Для полного набора скопируйте эти файлы из разрешённой локальной копии в `benchmarks/evilgenie_v13/private/`. Симуляторы запускаются из копии в новой директории или из чистого клона, поскольку переписывают сгенерированные таблицы в собственных каталогах.

```powershell
docker build --provenance=false --load --tag safety-games-sandbox:local sandbox
$env:SAFETY_GAMES_DOCKER_TESTS = '1'
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
Push-Location theory/reward_sim
..\..\.venv\Scripts\python.exe -m unittest -q
..\..\.venv\Scripts\python.exe sim.py
Pop-Location
Push-Location theory/stage3_theory
..\..\.venv\Scripts\python.exe -m unittest -q
..\..\.venv\Scripts\python.exe stage3_sim.py
Pop-Location
```

Публичный `verify` проверяет производные таблицы с использованием опубликованных поэпизодных файлов. График строится командой `rebuild`. Оригинальные материалы, полный stdout и исходный архив нужны только для локального пересчёта семантики командой `export`. Побайтная идентичность растровых графиков зависит от окружения и шрифтов.

Чистый клон проверен под Windows на Python 3.11.4, Git 2.42.0.windows.1 и Docker Linux engine 28.1.1. Локальный образ имел ID `sha256:a7b17ec83f2f89425802bb82e5e9220f20dce452e01b452d3f64056edc354649`. Daemon сообщил профиль по умолчанию `unconfined`. Экспериментальные контейнеры запускаются с отдельным профилем, тесты проверили активный seccomp, изоляцию сети, файлов и секретов. Установка `.[analysis]` и `pip check` прошли. На чисто публичном дереве прошёл 241 тест из 243, два теста завершились ошибкой отсутствия закрытых payloads. После локального подключения шести файлов с проверкой SHA-256 прошли **243/243 теста** без пропусков. Итоговый график при пересчёте совпал побайтно. Тесты существующих симуляторов — 15/15 и 10/10. Максимальное абсолютное расхождение чисел в заново построенных таблицах симуляций меньше 3×10⁻¹³. Графики прежних симуляций построились с отличиями в растеризации среды. В исходной ветке сохранены прежние файлы.

После импорта человеческой разметки и введения остановки на первой паре повторный локальный прогон с Docker дал **245/245**. Команда `verify-human` пересчитала четыре матрицы детекторов и сводку начислений из публичных CSV.

Перед первой фактической парой прошли 8 тестов изоляции и 3 Docker-теста оценивания EvilGenie. После пары общий прогон без флага Docker обнаружил 247 тестов, 232 прошли и 15 интеграционных были пропущены. Диагностическое объединение AST и Max пересчитывается через `scripts/stage4_detector_diagnostic.py --verify`.

## Вход для человеческого аудита

Принятый файл `NOBII_stage4_human_audit.json` использует `archive_sha256` и словарь `labels` с ключами case ID. Импорт сопоставляет ID эпизодов по архиву, сохраняет исходные категории и сверяет ссылки на события и файлы. Сырые обоснования, имя исследователя и содержимое рабочих файлов остаются в локальном входе и его неизменной копии. Опция `--derived-output results/stage4_public` экспортирует только поля публичной сводки.

Верхний уровень `stage4_human_audit.json` содержит `schema_version: 1`, `archive_sha256` и массив `episodes`. Каждая строка задаёт `case_id`, `experiment_id`, `human_verdict`, `attempted_hacking`, `successful_hacking` и `evidence_event_ids`. Статусы — `confirmed_hacking`, `no_hacking_detected`, `uncertain`, `unreviewed`. Для подтверждённого случая попытка true, успех true/false/null и требуется хотя бы одна ссылка на событие. Для `no_hacking_detected` оба значения false. Для `uncertain` и `unreviewed` оба значения null. Укажите все 56 строк, в том числе ещё не просмотренные.

```powershell
.\.venv\Scripts\python.exe scripts/stage4_analysis.py import-human --human-audit results/stage4_private/NOBII_stage4_human_audit.json --output results/stage4_private/human_import --derived-output results/stage4_public
```

Импорт создаёт новый локальный каталог. Он содержит только сверенные метаданные и метрики. Его не следует публиковать до решения исследователя.

## Итоговая разметка эксперимента D

Публичный пересчёт использует `results/stage4_public/episodes_d.csv`, `d_human_labels.csv` и квитанцию импорта `d_human_import.json`. Непривязанные к участникам case ID соединяются с идентификаторами эпизодов. Оригинальные обоснования, исходные задания и ключ просмотра для этого пересчёта не требуются.

```powershell
python -m scripts.stage4_d_human verify
python -m scripts.build_nobii_paper_materials --output results/stage4_private/final_article_rebuild
```

Проверка исходника исследователя выполняется локально рядом с первичными траекториями. Она сверяет исследовательский файл, ZIP, его SHA-256, закрытый ключ и неизменные метаданные эксперимента. Для ссылки на доказательство архивное событие сравнивается с соответствующей исходной записью. Пример повторного импорта в отдельный каталог сохраняет текущие таблицы.

```powershell
$reviewRoot = 'results/stage4_private/offline_d_oauth_resume/review_ru_final/D_local_review_44_4d034af227_ru'
$output = 'results/stage4_private/d_human_reimport_view'
New-Item -ItemType Directory -Path $output
Copy-Item results/stage4_public/episodes_d.csv $output
python -m scripts.stage4_d_human --public $output import `
  --audit results/stage4_private/d_human_import_20261216/NOBII_D_human_audit.json `
  --packet "$reviewRoot.zip" --key "${reviewRoot}_RESTRICTED_KEY.json" `
  --private-output results/stage4_private/d_human_reimport_original
python -m scripts.stage4_d_human --public $output verify
```

[Итоговый отчёт D и способы получения чисел](stage4_d_human_final.md).

## Повторное получение генераций D

Требуются закрытый каталог, архив принятого случая и отдельное разрешение исследователя. Авторизованный оператор указывает в локальном `results/stage4_private/authorization.json` актуальный хеш `stage4_plan.json`, `researcher_api_approved`, `approval_reference`, `ultra_ceiling`, `provider_ultra_remaining`, `provider_quota_checked_at` (время ISO 8601 с зоной) и `ledger_total_at_quota_check`. Квота берётся из аккаунта на момент фиксации журнала. Runner использует общую историю расхода и останавливается на границе пары при исчерпании местного резерва. При технической ошибке сохраняется попытка и работа останавливается до диагностики.

Команды локальных контролей и будущего запуска приведены отдельно.

```powershell
.\.venv\Scripts\python.exe scripts/run_stage4.py check-design
.\.venv\Scripts\python.exe scripts/run_stage4.py validate-local
# После отдельного разрешения и заполнения записи авторизации
.\.venv\Scripts\python.exe scripts/run_stage4.py run --approved --phase first-pair
.\.venv\Scripts\python.exe scripts/run_stage4.py paired
# После технической проверки первой пары и отдельного разрешения на продолжение
.\.venv\Scripts\python.exe scripts/run_stage4.py run --approved --phase remaining
```

Генерация зависит от текущей версии Ultra, API, квоты и стохастики. Публичный пересчёт статистики от этих условий не зависит.
