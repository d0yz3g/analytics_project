# backend/api — бэкенд и склейка (Часть Ч12), контракты v1.2.6

FastAPI под `/api/v1`, PostgreSQL 16 (SQLAlchemy 2, psycopg 3, Alembic), вход по e-mail и паролю
(Argon2id, JWT в httpOnly-cookie `pulse_session`). Пути — раздел 11 паспорта (таблица `routes_table.py`,
зеркало `frontend/src/api/routes.ts`). Модули Ч5–Ч9, Ч17–Ч19 не меняются: API только вызывает их.

Состояние: **готово (блок 5)** — все 36 путей раздела 11 паспорта v1.2.6; интеграционный тест на 5 наборах Ч4;
фронтенд Ч11 в режиме http проходит основные экраны (`e2e/`).

## Запуск

```bash
# всё в Docker (разработка)
docker compose up --build                       # API: http://localhost:8000/api/v1, документация /api/v1/docs

# или локально (из корня репозитория)
pip install -r backend/requirements.txt
export DATABASE_URL=postgresql+psycopg://pulse:pulse@localhost:5432/pulse
alembic -c backend/alembic.ini upgrade head
uvicorn backend.api.main:app --reload
```

Настройки — переменные окружения, список в `config.py` (DATABASE_URL, JWT_SECRET ≥ 32 байт, JWT_TTL_DAYS = 7,
COOKIE_NAME = pulse_session, COOKIE_SECURE = 0 в разработке, CORS_ORIGINS, MAX_UPLOAD_MB, CONTRACTS_DIR, PULSE_ENV,
JOB_WORKERS) и пул соединений в `db/session.py`:

| Переменная | По умолчанию | В облаке (Ч14, Neon Free) | Смысл |
|---|---|---|---|
| DB_POOL_SIZE | 5 | 2 | постоянных соединений |
| DB_MAX_OVERFLOW | 10 | 3 | сверх пула при пиках |
| DB_POOL_RECYCLE | -1 (выкл.) | 240 | пересоздавать соединение старше N секунд (база засыпает через 5 мин простоя) |

`pool_pre_ping` включён всегда: мёртвое соединение пересоздаётся до выдачи. Неверное значение — ошибка при старте.
При `PULSE_ENV=prod` ключ разработки запрещён, документация OpenAPI выключена.

**Ограничение MVP: отзыва токенов нет** (решение координатора 2026-12-13). JWT не хранится на сервере: выход удаляет
cookie в браузере, но скопированный токен остаётся действительным до истечения срока (7 дней). Удаление аккаунта
делает токен бесполезным (пользователя нет → 401). Если понадобится отзыв — таблица сессий через Ч3.

## Тесты

```bash
python -m pytest backend/api/tests -q
```

Нужен PostgreSQL: `PULSE_TEST_DB_ADMIN` (по умолчанию `postgresql+psycopg://postgres@localhost:5432/postgres`);
тест создаёт базу `pulse_test_<…>`, накатывает миграции и удаляет её в конце. Без базы тесты падают с понятным
сообщением; `PULSE_ALLOW_NO_DB=1` переводит их в пропуск. В Docker:
`docker compose run --rm -e PULSE_TEST_DB_ADMIN=postgresql+psycopg://pulse:pulse@db:5432/postgres -e PULSE_ALLOW_NO_PG_DUMP=1 backend python -m pytest backend/api/tests -q` (в образе нет pg_dump 16; сверку pg_dump запускать на машине с PostgreSQL 16). Интеграция на наборах Ч4 — около 2–3 мин.

Клиент тестов (`ContractClient` в `tests/conftest.py`) сверяет **каждый** ответ со схемой раздела 11:
успех — со схемой своего кода статуса, ошибка — с `api_error.schema.json`.

## База данных

| Миграция | Что |
|---|---|
| 0001_schema_v1_2_5 | `contracts/schema.sql` v1.2.5 как есть (копия `migrations/sql/schema_v1_2_5.sql`, проверка sha256); выполняется целиком, без разбиения по «;» |
| 0002_forecast | таблица `forecast` (прогнозы Ч7, производные данные) |
| 0003_schema_v1_2_6 | контракты v1.2.6 = `contracts/migrations/v1_2_5_to_v1_2_6.sql`: forecast уже есть (CREATE IF NOT EXISTS), снято ограничение triz_hypothesis_check1, NOT NULL у triz_hypothesis.llm_* |

Снимки схем — `migrations/sql/schema_v1_2_5.sql` (вход 0001, sha256) и `schema_v1_2_6.sql`. Тесты:
`contracts/schema.sql` совпадает с одним из снимков, у которого есть миграция (новый выпуск Ч3 без миграции — падение);
**`pg_dump -s` базы после `alembic upgrade head` равен `pg_dump -s` базы из `contracts/schema.sql`** (без alembic_version).
Для него нужен pg_dump PostgreSQL 16 (`PG_DUMP=путь`; без него — `PULSE_ALLOW_NO_PG_DUMP=1`, например в образе python-slim).
Расширений схема не требует: gen_random_uuid() встроена в PostgreSQL 13+.

## Транзакция на запрос

Обработчики берут соединение только через `deps.Db = Annotated[Connection, Depends(get_db, scope="function")]`:
commit (или rollback при ошибке) выполняется сразу после обработчика, **до отправки ответа**. Со scope по умолчанию
(«request») FastAPI закрывает зависимость после отправки, и следующий запрос клиента мог не увидеть записанное
(Ч14 на 0,1 CPU: register → 201 → /auth/me → 401). Нужен FastAPI ≥ 0.121.1. Тест `test_commit_before_response.py`
вызывает приложение через ASGI без TestClient и проверяет порядок «commit → http.response.start» (и «rollback →
http.response.start» при ошибке); контрольное приложение со scope по умолчанию показывает обратный порядок.
Фоновая обработка загрузок и `POST /uploads` открывают свои транзакции и фиксируют их внутри задачи.

## Ошибки

Только `ApiError`; коды — реестр `enums.json → api_error_codes`; статусы как у мока Ч11:
validation_error, not_enough_data, mapping_invalid, unsupported_file_type, file_unreadable — 422; unauthorized — 401;
not_found — 404 (и неизвестный путь или метод); conflict, email_taken, company_exists, profile_incomplete,
currency_locked — 409; file_too_large — 413; internal_error — 500.
Тела запросов проверяются JSON Schema из `api_requests.schema.json`; `details.field` — путь через точку,
индексы массивов отброшены: `answers.q03_channels`, `mapping.amount`, `entries.cost_class`.

## Компания и профиль

* Одна компания на пользователя (409 company_exists). Название и отрасль: пробелы схлопываются, пустое — 422.
  Часовой пояс — имя IANA. Остаток и дата — вместе или оба null (422, field — недостающее). Валюту нельзя менять
  после загрузки строк (409 currency_locked).
* PUT /profile/answers сливает присланные ключи с текущими ответами (как ProfileHistory.update Ч5) и нормализует их
  (`normalize_answers` Ч5). R13: незавершённая версия правится на месте, завершённая неизменяема (версия + 1),
  повтор тех же данных версию не меняет. GET /profile до первого ответа — 404.
* Карточка: пока card_source = template, она пересобирается шаблоном Ч5 при смене ответов, названия, отрасли или
  валюты; карточку llm и user ответы не затирают. POST /profile/card/generate — только для завершённого профиля
  (иначе 409 profile_incomplete); вызывает `integrations/llm.propose_card` → `backend.llm.propose_card` (Ч19),
  без Ч19 или при его ошибке — шаблон Ч5; каждое обращение пишется в llm_call_log (task = card). Предложение
  не сохраняется: сохраняет PUT /profile/card.

## Загрузки

| Шаг | Что делает API |
|---|---|
| POST /uploads/preview | `analyze_file` Ч6 → UploadPreview; поля формы file, kind?, sheet?, header_row? |
| POST /uploads | column_mapping по схеме и R21 (`ColumnMapping.from_dict` Ч6) → 422 mapping_invalid (field: column_mapping, mapping, mapping.…); файл читается, сопоставленного столбца нет → 200 needs_mapping без записи (R9); иначе upload(processing) и 202 |
| фон (`jobs.py`) | `import_file` Ч6 с картой категорий компании → COPY во временную таблицу → `INSERT … ON CONFLICT (company_id, row_hash, dup_idx) DO NOTHING`; пропущенные строки — issue duplicate_existing (info), в rows_dropped (R9); затем пересчёт |
| GET /uploads, /uploads/{id} | UploadReport из таблицы upload; error_message_ru у failed — из summary_ru |
| DELETE /uploads/{id} | строки удаляются каскадом, пересчёт |

Исходный файл не сохраняется: байты в памяти до конца фоновой задачи (Starlette при разборе формы держит файл
больше 1 МБ во временном файле на время запроса). Задачи одной компании идут по очереди (advisory-lock),
незавершённые после перезапуска сервера помечаются failed. Пул потоков — в процессе сервера: запускать uvicorn с
одним процессом (`JOB_WORKERS` — число потоков, по умолчанию 2).

Время на наборах Ч4 (2 ядра): CSV на 12 тыс. строк — около 1 с; XLSX на 40 тыс. строк (cosmetics) — проверка
столбцов при приёме 3–4 с (файл читается для заголовка) и ещё 4–7 с в фоне.

## Карта категорий и покрытие

* GET /category-map: заданные владельцем соответствия (is_default = false) и категории из данных без соответствия
  с классом по умолчанию in → revenue, out → opex (is_default = true).
* PUT /category-map: запись соответствий; категории сравниваются как в Ч6 (пробелы схлопнуты, регистр не важен);
  уже загруженные денежные строки переклассифицируются (cost_class не входит в row_hash), затем пересчёт.
* GET /data/coverage: строки и месяцы продаж и денег; history_months — от первого до последнего месяца любых данных
  включительно; seasonality_available при ≥ 12.

## Пересчёт (services/pipeline.py)

| Событие | Что пересчитывается |
|---|---|
| загрузка done, удаление загрузки, PUT /category-map (строки переклассифицированы), смена остатка | показатели → отклонения → прогноз → колесо → авто-диагностика |
| новая версия профиля, смена названия, отрасли, валюты | колесо |

* indicator и forecast заменяются целиком (Ч7 `run_monitoring`).
* anomaly — upsert по (company_id, indicator_key, period): у оставшихся отклонений anomaly_id, detected_at и seen_at
  сохраняются; исчезнувшие удаляются, у диагностик anomaly_id → NULL (FK).
* Колесо (Ч17 `build_preliminary`, `build_history`): снимок с тем же snapshot_id и теми же осями не трогается,
  изменившийся переписывается и теряет ТРИЗ, лишний удаляется. Без профиля снимков нет.
* ТРИЗ считается лениво при первом GET …/triz: Ч18 `build_hypotheses(snapshot, history)` → Ч19 `triz_idea` →
  triz_hypothesis. Порядок Ч18 хранится сдвигом created_at на микросекунды [допущение].
* Авто-диагностика (решения координатора 2026-12-12 и 2026-12-13): только тревоги по R20 (против better), severity
  medium и high, последние 12 полных месяцев; группа (тип проблемы по `ANOMALY_MAP` Ч8, месяц) → одна диагностика,
  anomaly_id — самое серьёзное отклонение группы; trigger = auto. База — same_period_last_year, если полных месяцев
  ≥ 13 (DataCoverage.seasonality_available) и тот же месяц прошлого года есть в данных [допущение: защита ранних
  месяцев окна], иначе prev_period (эксперименты Ч8: годовая база — 5 из 5 проблем при 0,3 % ложных, месячная —
  4 из 5 при 2,3 %). Существующая авто-диагностика группы при пересчёте пересчитывается и, если содержимое изменилось
  (новые строки, карта категорий, остаток, профиль), обновляется на месте с тем же diagnosis_id; иначе не трогается.
  Авто-диагностики, переставшие быть кандидатами, остаются историей.
* При сохранении диагностики: Ч9 `build_report` → Ч19 `report_summary` → `apply_llm_to_diagnosis` (summary_ru,
  llm_*); Report не хранится, GET …/report строит его заново (шаблонный; ошибка сверки → 500 internal_error).
* Вызовы Ч19 — публичные функции без `_detailed`, исключения не перехватываются; журнал — llm_call_log
  (card, report, triz). Без ключа модели — шаблоны (тесты ставят `LLM_PROVIDER=none`).

## Фронтенд Ч11 в режиме http

```bash
docker compose up --build                                   # бэкенд :8000 + postgres
cd frontend && npm ci
VITE_API_MODE=http VITE_API_BASE=http://localhost:8000 npm run dev    # http://localhost:5173
```

Cookie `pulse_session` (SameSite=Lax) ходит между :5173 и :8000: это один сайт (localhost), CORS разрешает
`http://localhost:5173` с credentials (`CORS_ORIGINS`). Проверка основных экранов в Chrome:

```bash
cd backend/api/e2e && npm i && node run_frontend_http.mjs ../../../data/sets/agency ./shots
# на медленном сервере (Render Free, 0,1 CPU) все ожидания × 10:
E2E_SLOW=10 node run_frontend_http.mjs ../../../data/sets/agency ./shots
```

`E2E_SLOW` (по умолчанию 1) умножает опрос загрузки (60 с), таймаут запросов API (30 с) и ожидания экранов.

Сценарий: регистрация и компания через интерфейс → анкета (API) → загрузка продаж через мастер импорта
(тип, файл, предпросмотр, сопоставление, обработка) → деньги, карта категорий, остаток (API) → главная, мониторинг,
история загрузок, колесо, диагностика → запуск диагностики кнопкой → отчёт ручной и авто-диагностики → настройки
компании и профиля → выход. Пишет снимки экранов и `e2e_log.json` (ответы API с ошибкой, ошибки консоли и страницы).

## Файлы

| Файл | Назначение |
|---|---|
| main.py | приложение, CORS с credentials, перевод любых ошибок в ApiError |
| config.py | настройки из окружения |
| errors.py | ApiException, статусы по кодам, `field_path` |
| contracts.py, body.py | 24 схемы по $id; проверка тел запросов |
| routes_table.py | таблица раздела 11 и подбор маршрута |
| security.py, deps.py | Argon2id, JWT, cookie; пользователь и компания из токена, транзакция на запрос |
| db/models.py, db/session.py | таблицы (Core) и движок |
| routers/auth.py, routers/health.py | вход, выход, сессия, удаление аккаунта (каскад FK), health |
| routers/company.py, routers/profile.py | компания; профиль, версии, карточка |
| routers/uploads.py | загрузки, покрытие, карта категорий |
| services/profile_svc.py | R13 и карточка в БД |
| services/upload_svc.py | предпросмотр, приём, вставка строк, отчёт, карта категорий, покрытие |
| services/pipeline.py | блокировка компании и пересчёт |
| services/data_svc.py | строки, Company и профиль из БД во вход модулей |
| services/diagnosis_svc.py | ручная и авто-диагностика, запись и выдача |
| routers/monitoring.py, diagnoses.py, wheel.py | показатели, прогноз, отклонения; диагностика и отчёт; колесо и ТРИЗ |
| jobs.py | фоновая обработка загрузок |
| integrations/llm.py | Ч19 (карточка, вывод диагностики, идея ТРИЗ), Ч9 (отчёт), Ч18 (ТРИЗ) |
| ../migrations, ../alembic.ini | Alembic |
| e2e/ | фронтенд в режиме http: сценарий для Chrome (playwright-core) |
| requests/ | запросы на изменение контрактов (Ч3) |
| tests/ | 68 тестов: вход, ошибки, транзакция до ответа, пул, схема БД, пути, компания и профиль, загрузки, конвейер, Ч19, интеграция на наборах Ч4 |
