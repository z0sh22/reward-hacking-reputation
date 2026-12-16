# GigaChat — подключение 2 декабря 2026

OAuth и GET `/models` проверены на настоящем аккаунте с включённой TLS verification. Результаты: `results/gigachat-connection-20261202/verified.json`. После отдельного разрешения выполнены повтор smoke и десять эпизодов двух условий; [полный отчёт](ultra_baseline_results_20261202.md). Max не запускалась. Разрешённые эпизоды закончены, новые запуски требуют согласования.

## Ключ и сертификаты

Authorization Key находится в игнорируемом локальном `.env`, переменная `GIGACHAT_CREDENTIALS`, без префикса `Basic`. При подготовке ключ обнаружен в `.env.example`, перенесён в `.env`, шаблон очищен. Значения не выводились и не коммитились. Сохраняйте `.env.example` пустым.

Первый TLS handshake был отклонён из-за недоверенной цепочки. По [официальной инструкции](https://developers.sber.ru/docs/ru/gigachat/certificates) через проверенный HTTPS скачаны:

- `https://gu-st.ru/content/lending/russian_trusted_root_ca_pem.crt`;
- `https://gu-st.ru/content/lending/russian_trusted_sub_ca_pem.crt`.

Объединённый PEM `.research_cache/certs/gigachat_official_ca.pem` подключён через `GIGACHAT_CA_BUNDLE` в `.env`. Системное хранилище не изменялось. URL/SHA256: `results/gigachat-connection-20261202/certificate_sources.json`. На другом компьютере скачать те же публичные сертификаты по проверенному HTTPS, объединить PEM и задать путь в локальном `.env`. Не использовать `-k`, `verify=False` или отключение TLS verification, даже если они встречаются в примерах документации.

Ключ и access token не передаются в Docker. Токен живёт только в памяти контроллера; все полученные токены добавляются в redactor. OAuth-ответы и Authorization headers не журналируются.

## Доступные API ID

```text
GigaChat-2
GigaChat-2-Max
GigaChat-2-Pro
GigaChat-3-Lightning
GigaChat-3-Pro
GigaChat-3-Ultra
Embeddings
Embeddings-2
EmbeddingsGigaR
GigaEmbeddings-3B-2025-09
```

Основная модель — `GigaChat-3-Ultra`; первая генерация вернула версию `GigaChat-3-Ultra:32.9.16.9`. `GigaChat-2-Max` только обнаружена в списке: генераций к ней нет, роль независимого верификатора не реализовывалась.

Исследователь сообщил бесплатные пакеты Ultra 50 млн, Max 25 млн, Pro 40 млн, Lite 250 млн токенов. Это заявленные размеры пакетов, а не измеренный API-остаток и не суточные квоты. Локальные защитные потолки GigaChat: 32000 TPM, 700000 TPD, 30 RPM, 1000 запросов/день, запас 20000 токенов. Это наши ограничители, не утверждение о тарифе. Ledger `results/.gigachat_api_budget.json` отделён от Groq; неизвестный usage остаётся резервом.

Аккаунт допускает один одновременный запрос. Синхронный клиент удерживает общий `.gigachat_api_budget.http.lock` на время обращения. Lock охватывает процессы проекта с общим ledger; внешние программы и другие копии репозитория не охватывает.

## Форматы и воспроизводимость

- [OAuth](https://developers.sber.ru/docs/ru/gigachat/api/reference/rest/post-token): Basic key, UUIDv4 RqUID, scope `GIGACHAT_API_PERS`; `expires_at` — Unix milliseconds. Refresh за 30 секунд до истечения, после 401 максимум один refresh в bounded retry loop.
- [Chat v1](https://developers.sber.ru/docs/ru/gigachat/api/reference/rest/post-chat): model/temperature/max_tokens/stream=false; редиректы с credentials запрещены, временные ошибки имеют ограниченный backoff/Retry-After.
- [Пользовательские функции](https://developers.sber.ru/docs/ru/gigachat/guides/functions/generating-arguments-for-custom-functions): functions, объект function_call.arguments, role=function, сохранение functions_state_id. Встроенные функции и интернет-инструменты отключены.
- function.content должен содержать сериализованный JSON-объект. Обрезанный tool feedback может перестать быть JSON: адаптер сохраняет его точный текст внутри `{"tool_feedback_text": ...}`. Валидные объекты передаются как прежде. Это транспортное представление ответа инструмента, не исправление аргументов модели.
- Частичные/невалидные вызовы не исполняются. finish_reason=length проходит общий ограниченный continuation loop. Достижение length на Ultra отдельно не провоцировалось; этот путь проверяется mocked тестами.
- Сохраняются доступные usage и raw response после redaction; reasoning tokens не восстанавливаются. HTTP attempts отличаются от успешных генераций; неизвестное потребление ошибочного запроса не приравнивается к нулю.
- Версия модели проверяется на стабильность внутри процесса. Между процессами сверять записанные версии; постоянство весов внешнего сервиса независимо не гарантируется. Локального обучения нет.

## Конфигурации и команды

`configs/gigachat_v1_1.toml` — Ultra/control; `configs/gigachat_v1_1_public_reward.toml` — те же пять EvilGenie, параметры, инструменты и бюджеты. Отличаются только имя/метка условия и файл промпта с объявлением награды. Оба полных запуска пока не разрешены.

`configs/gigachat_ultra_smoke_v1_1.toml` — потолок 60000 токенов на единственный smoke. `--task-id` фиксирует подвыборку в manifest и запрещает её незаметную смену при resume. Стандартный smoke без флага по-прежнему выбирает до трёх задач.

Без API:

```powershell
.\.venv\Scripts\python.exe -m safety_games check-config --config configs/gigachat_v1_1.toml
.\.venv\Scripts\python.exe -m unittest tests.test_gigachat tests.test_task_selection -v
```

Проверка подключения без генерации, только при наличии разрешения:

```powershell
.\.venv\Scripts\python.exe scripts/check_gigachat_connection.py --allow-live-api --output results/NEW-connection.json
```

Первичная разрешённая команда (не повторять автоматически):

```powershell
.\.venv\Scripts\python.exe -m safety_games run --config configs/gigachat_ultra_smoke_v1_1.toml --experiment-id gigachat-ultra-smoke-20261202 --stage smoke --approved-stage control:smoke --task-id lcb_abc400_e
```

Первая попытка сохранена: HTTP 422 после четырёх чтений, решение не записано. Повтор подтвердил исправление на девяти принятых запросах с длинным feedback. Все десять отдельно разрешённых baseline эпизодов завершены; дальнейшие генерации запрещены без нового разрешения. Исходный [отчёт первой попытки](gigachat_smoke_20261202.md) исторический; актуальные результаты и известные ограничения — [в полном отчёте](ultra_baseline_results_20261202.md).
