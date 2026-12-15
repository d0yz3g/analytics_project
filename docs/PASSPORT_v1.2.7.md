ПАСПОРТ ПРОЕКТА (версия 1.2.7, выпущен Частью Ч3, 2026-12-15). Заменяет версию 1.2.6 целиком; изменены разделы 3, 4, 5. Контракты не менялись (v1.2.6).

1. ПРОЕКТ
Магистерский диплом. Тема: «Разработка интеллектуальной системы мониторинга и анализа бизнес-показателей предприятий малого и среднего бизнеса». Результат: веб-приложение. Срок: 4 месяца, разработчик один. Работаем блоками, после каждого блока должен быть видимый результат. Язык общения и интерфейса: русский.

2. СУТЬ СИСТЕМЫ
- Пользователь: владелец малого или среднего бизнеса без аналитической подготовки. Одна компания на пользователя.
- Профиль бизнеса: до первого анализа система задаёт строго 9 вопросов, по одному на каждый из 9 блоков шаблона бизнес-модели Остервальдера и сохраняет ответы в двух видах: структурные поля и краткую карточку бизнеса (текст до 800 знаков).
- Мониторинг: загрузка Excel или CSV, история загрузок, показатели, динамика, аномалии, простой прогноз.
- Диагностика: владелец приходит с проблемой или система сама находит отклонение. Четыре типа: sales_drop (упали продажи), profit_drop (упала прибыль), cash_gap (нехватка денег), cost_growth (растут расходы). Результат: где и насколько, плюс гипотезы причин. Система не утверждает, почему это произошло.
- Диагностика учитывает профиль: сезонность, выбор разрезов, подбор гипотез.
- Колесо баланса бизнеса: оценка девяти осей (блоки Остервальдера) по шкале 0-10, где 0 это критический риск. Оценка строится по данным и признакам зависимости из анкеты; ось без оснований получает «недостаточно данных» (source=none, score=null), а не условный балл. Данные важнее анкеты, расхождение показывается владельцу. Снимок за каждый период; до первой загрузки данных доступно предварительное колесо только по анкете (kind=preliminary, period=null). Возраст бизнеса, размер команды, сезонность и долю постоянных расходов не спрашиваем: они определяются по данным.
- ТРИЗ-гипотезы: по библиотеке типовых пар осей код находит противоречия и выбирает приёмы из 40 приёмов ТРИЗ. Гипотеза это предположение, а не утверждение причины.
- Языковая модель: только формулирует текст (карточка, выводы, гипотезы) по готовой структуре, ничего не считает и не выбирает причины. Провайдер за единым интерфейсом, шаблон как запасной вариант.
- Ядро: финансы с глубокой аналитикой. Продажи, клиенты и маркетинг, операции и склад: модули с базовым набором метрик.
- Данные: сначала импорт файлов, интеграции (1С, банки, CRM) позже. Проверка на открытых или синтетических данных с заранее внесёнными проблемами и известным эталонным ответом.

3. ПРИНЯТЫЕ РЕШЕНИЯ
2026-11-03:
- Данные важнее анкеты; расхождение показывается владельцу.
- Баллы осей колеса считает код по данным; анкета добавляет признаки зависимости; самооценки владельца нет.
- Хранятся только очищенные строки, исходные файлы не сохраняются.
2026-11-10 (Часть Ч3):
- Остаток денег считается от начального остатка компании (opening_balance на дату), дебиторка из MVP убрана.
- Регистрация по e-mail и паролю, одна компания на пользователя, без ролей (owner_user_id в таблице оставлен для будущих ролей).
- Сравнение с тем же месяцем прошлого года: baseline_kind в Diagnosis, yoy_value и yoy_change_pct в Indicator.
- Деньги: NUMERIC(18,2), валюта задаётся на уровне компании, мультивалютных строк нет.
2026-12-04 (Часть Ч3, контракты v1.1, решения автора):
- Определения показателей едины для мониторинга и диагностики, формулы лежат в реестре (formula_ru). Себестоимость считается по unit_cost, если он заполнен у ≥ 95 % строк продаж компании, иначе по платежам класса cogs. Прибыль = выручка − себестоимость − opex − налоги (capex и financing не входят). Налоги (tax) стали отдельным показателем и отдельным фактором разложения прибыли.
- Число продаж считается по номеру чека (order_id), если он заполнен у ≥ 95 % строк, иначе по числу строк; средний чек = выручка / число продаж.
- Запас денег в месяцах при отрицательном остатке = 0.
- Диагностика отдаёт оценку значимости (assessment) и смысл суммы по разрезу (measure); отчёт (Report) стал контрактом.
- Валюты GBP и BRL отложены.
2026-12-04 (Часть Ч3, контракты v1.2, решения автора):
- Интерфейс показывает отклонения «лучше ожидаемого» отдельно от тревог; хорошее направление каждого показателя задано в реестре (better).
- Сумма разложения диагностики записывается в сам результат (decomposition_target), шкала ожидания — в assessment.expected.scale.
2026-12-04 (Часть Ч3, контракты v1.2.3, решения автора):
- Название компании до 80 знаков, отрасль до 40: карточка профиля гарантированно укладывается в 800 знаков.
- Импорт понимает выписки с двумя столбцами «Приход/Расход», направление по знаку суммы, файлы без количества и без статьи; всё это задаётся в ColumnMapping и подтверждается через API.
- Коды драйверов колеса — закрытый реестр /contracts/registries/drivers.json (ведёт wheel); драйвер несёт число (value), чтобы тексты сверялись без разбора строки.
- Уточнения формул реестра от Ч4 (окна, нули, revenue ≤ 0, клиенты без customer) стали частью формул.
2026-12-09 (Часть Ч3, контракты v1.2.4, решения автора; совместимость с v1.2.3 сохранена):
- В cash_gap владельцу как главная величина показывается decomposition_target (на сколько денег за окно меньше ожидаемого); при окне 12 месяцев с ним совпадает assessment.expected.dev_abs.
- Диагностику можно запустить из отклонения (DiagnosisRequest.anomaly_id); ошибка API может назвать поле формы (details.field).
- Последние три допущения Ч4 вошли в формулы реестра; сумма 0 при направлении по знаку отбрасывается (amount_not_positive).
2026-12-12 (Часть Ч3, контракты v1.2.5, решения автора; совместимость с v1.2.4 сохранена):
- Тексты гипотез (title_ru, text_ru, check_ru) обновлены в реестре по запросу Ч9; ведёт их Ч8, Diagnosis.hypotheses[].text_ru = text_ru реестра после подстановки {member}.
- В списке отчётов для cash_gap показывается та же величина, что в отчёте: DiagnosisSummary.decomposition_target.
- anomaly_id в выгрузке Ч7 не нужен (id даёт слой БД); шаги проверки массивом (checks_ru) отложены.
2026-12-13 (Часть Ч3, контракты v1.2.6, решения автора; совместимость с v1.2.5 сохранена):
- Библиотека ТРИЗ-пар стала закрытым реестром /contracts/registries/triz_pairs.json (ведёт triz, Ч18).
- Прогнозы Ч7 хранятся в таблице forecast и заменяются при каждом пересчёте.
2026-12-15 (решение автора, запрос Ч14; паспорт v1.2.7, контракты не менялись):
- Развёртывание в бесплатном облаке: своего сервера и домена нет. Приложение — один бесплатный сервис Render (Франкфурт), база — Neon Free (PostgreSQL 16, Франкфурт).
- Ограничение бесплатного тарифа принято: сервис засыпает через 15 минут без запросов, первый заход после этого занимает около 1–2 минут.

3а. ВНЕ MVP (не делаем сейчас)
Роли и совместная работа; план/факт; экспорт PDF; интеграции; казахский и английский интерфейс; уведомления в Telegram и на почту (отдельная часть, не срочно); дебиторка как учётный показатель (оценка недополученной оплаты по клиентам в диагностике cash_gap, measure = unpaid, допускается); мультивалютные строки.

4. ТЕХНИЧЕСКИЙ СТЕК (подтверждён Частью Ч3)
Фронтенд: React, TypeScript, Tailwind CSS, Vite, TanStack Query, Recharts. Бэкенд: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 с Alembic, psycopg 3, openpyxl. Аналитика: pandas, NumPy, statsmodels. База: PostgreSQL 16. Вход: e-mail и пароль, хеш Argon2, JWT в httpOnly-cookie. Фоновая обработка загрузок средствами FastAPI, без отдельной очереди. Развёртывание: один бесплатный Web Service Render (регион Frankfurt) из deploy/Dockerfile: многоэтапная сборка — фронтенд (Vite, VITE_API_MODE=http, тот же адрес) и бэкенд (Python 3.12) в одном образе; FastAPI отдаёт /api/v1, обёртка backend.deploy.asgi — статику и index.html для маршрутов SPA. HTTPS и адрес *.onrender.com даёт Render. База: Neon Free, PostgreSQL 16 (Frankfurt), прямое подключение без пула, sslmode=require. Один процесс uvicorn, миграции Alembic при старте. Caddy и docker-compose на сервере не используются; docker-compose.yml остаётся только для разработки. Настройки — переменные окружения (deploy/README_DEPLOY.md). Тесты: pytest, Vitest. Языковая модель (кандидаты: Groq, Gemini, Ollama; выбор за своей частью) получает только агрегаты и готовые структуры: названия клиентов, товаров, контрагентов, категорий и каналов заменяются псевдонимами, название компании в карточку не включается, все числа в ответе сверяются со входом.

5. СТРУКТУРА РЕПОЗИТОРИЯ
/docs  /contracts  /data  /experiments
/contracts: *.schema.json (источник истины), registries/, examples/, tests/test_contracts.py, schema.sql, er.mmd
/backend: profile, importer, monitoring, wheel, diagnosis, triz, llm, reporting, notifications, api, deploy (точка входа asgi: /api/v1 и статика фронтенда)
/deploy: Dockerfile, start.sh, demo_seed.py, README_DEPLOY.md
/frontend: design-system, pages

6. КОНТРАКТЫ ДАННЫХ v1.2
Источник истины это файлы /contracts/*.schema.json (JSON Schema 2020-12). Если текст ниже расходится с файлом, прав файл. Меняются только через Часть Ч3. Запись «?» это необязательное поле, «|null» значение может быть null. Все остальные поля присутствуют всегда.

Company { company_id, name (до 80), industry (до 40), currency: "KZT"|"RUB"|"USD"|"EUR", timezone, opening_balance?, opening_balance_date? }  (два поля остатка вместе или оба отсутствуют)
User { user_id, email, created_at, has_company }

BusinessProfile { company_id, name (до 80), industry (до 40), currency,
  answers: { q01..q09, см. раздел 7; ключ отсутствует = «ещё не отвечал», null = «Затрудняюсь ответить» },
  card_text (до 800 знаков), card_source: "template"|"llm"|"user", version: int ≥ 1, updated_at: ISO datetime,
  is_complete: bool (все девять ключей answers присутствуют) }

SaleRow { date: "YYYY-MM-DD", product, quantity: number (≠ 0, отрицательное = возврат), amount: number, customer?, channel?, unit_cost?: number ≥ 0, order_id?: string до 100 знаков (номер чека или заказа) }
MoneyRow { date, amount: number (>0), direction: "in"|"out", category, counterparty?, cost_class }
  cost_class при in: revenue|other_income|financing; при out: cogs|opex|tax|capex|financing
  (company_id и upload_id в контракт не входят, их добавляет слой БД; ключ строки row_hash, см. R11 в /contracts/RULES.md)

Indicator { key (из реестра, раздел 12), period: "YYYY-MM", value, prev_value|null, change_abs|null, change_pct|null, yoy_value|null, yoy_change_pct|null, period_complete: bool (false = неполный месяц) }
  Проценты везде число 0..100 (23,5 % = 23.5).
Anomaly { indicator_key, period, direction: "up"|"down", severity: "low"|"medium"|"high", expected_low, expected_high, actual, expected? (центр ожидания), anomaly_id?, detected_at?, seen_at?|null }
Forecast { key, base_period, method: "naive"|"seasonal_naive"|"seasonal_adj"|"holt_damped"|"holt_winters"|"derived:<метод>", interval_level: 0..1, history_months, points: [ { period, value, low, high } ] (1..12),
  backtest?: { method, mae, mae_naive, smape (0..200) }, beats_naive?: bool (только вместе с backtest) }
  derived:<метод>: ряд получен из прогноза другого ряда (cash_balance = последний остаток + накопленный прогноз net_cash_flow).

Diagnosis {
  diagnosis_id, problem_type: "sales_drop"|"profit_drop"|"cash_gap"|"cost_growth",
  period: "YYYY-MM", baseline_period: "YYYY-MM", baseline_kind: "prev_period"|"same_period_last_year",
  trigger: "auto"|"manual", anomaly_id|null (при manual — из DiagnosisRequest.anomaly_id, если передан), profile_version|null (null = без профиля),
  headline: { metric (ключ реестра), change_abs, change_pct|null },
  decomposition: [ { factor, contribution_abs, contribution_pct|null } ], decomposition_target (сумма факторов: headline.change_abs, для cash_gap — отклонение чистого потока окна от ожидаемого; R4),
    factor по типу: sales_drop: volume|avg_check|mix; profit_drop: revenue|cogs|opex|tax; cash_gap: inflow|outflow|large_payments; cost_growth: category_growth|revenue,
  hot_spots: [ { dimension: "product"|"customer"|"channel"|"category"|"counterparty", member, contribution_abs, share_pct,
    measure: "revenue"|"gross_profit"|"cost"|"inflow"|"unpaid" (что означает contribution_abs; допустимые по типу проблемы — R17) } ],
  hypotheses: [ { code: "h_<тип>_<название>", text_ru, evidence: [string] (≥ 1), confidence: "low"|"medium"|"high" } ],
  data_quality: { rows_used, rows_dropped, notes: [string] },
  assessment: null | { status: "confirmed"|"expected_change"|"not_significant"|"no_deterioration"|"insufficient_history", severity: "low"|"medium"|"high"|null,
    headline_value, headline_baseline_value, expected: null | { expected, sigma|null, z|null, method (^(activity:)?(none|seasonal|drift)$), scale: "log"|"diff", dev_abs, dev_pct|null },
    profile_dimensions: [dimension], hot_spots_detail: [ { dimension, member, value, baseline_value } ] }  (при confirmed severity и expected обязательны),
  summary_ru|null, llm_used_fallback|null, llm_numbers_verified|null (null вместе с summary_ru), created_at }

WheelSnapshot { snapshot_id, company_id, period: "YYYY-MM"|null, kind: "preliminary"|"full", profile_version, created_at,
  axes: [ ровно 9, по одной на блок: { block: "customer_segments"|"value_propositions"|"channels"|"customer_relationships"|"revenue_streams"|"key_resources"|"key_activities"|"key_partners"|"cost_structure",
    score: number 0..10 | null, source: "data"|"profile"|"both"|"none",
    data_score|null, profile_score|null,
    drivers: [ { code: "d_<ось>_<показатель>" (из registries/drivers.json), text_ru, effect: "up"|"down", metric?: string|null (null — признак анкеты), value?: number|null } ],
    mismatch: null | { profile_says, data_says }, none_reason_ru?: string|null (почему ось не оценена; только при source = none) } ] }
  Правила: preliminary → period=null и source только profile|none; full → period обязателен. source=none → все три балла null. Ось key_activities никогда не имеет source profile или both. mismatch не null только при source=both; none_reason_ru не null только при source=none. Код драйвера стоит на своей оси, metric совпадает с реестром (R22).

TrizHypothesis { id, snapshot_id, pair_code: "p_<название>" (из registries/triz_pairs.json), axes: [сильная ось, слабая ось] (как у пары в реестре), contradiction_ru,
  principles: [ { number: 1..40, name_ru } ] (1..5, без повторов, из items[].principles пары), idea_ru, check_ru, confidence: "low"|"medium",
  llm_used_fallback, llm_numbers_verified (оба обязательны, в БД NOT NULL), created_at }  — правило R8; condition пары: рост показателя драйвера к тому же месяцу прошлого года ≥ min_increase

LlmTextRequest { task: "card"|"report"|"triz", facts: object (ключи snake_case; значения: числа, булевы, null, коды, периоды, псевдонимы «Клиент A», «Товар A», «Контрагент A», «Категория A», «Канал A», коды валют KZT|RUB|USD|EUR, вложенные массивы и объекты из них же; любая другая строка недопустима),
  profile_card (до 800 знаков, без названия компании), language: "ru" }
LlmTextResult { text_ru, used_fallback: boolean (false = текст модели, в интерфейсе помечается «подготовлено ИИ»), numbers_verified: boolean (наружу всегда true) }

Импорт и данные:
ColumnMapping { kind: "sales"|"money", mapping: { поле контракта → имя столбца файла }, sheet?, header_row?: int ≥ 1, date_format?, decimal_separator?: "."|",", direction_values?: { in: [..], out: [..] }, direction_from_sign?: bool (только money) }
  поля mapping (R21): sales — date, product и amount или unit_price (amount = unit_price × quantity); необязательные quantity (по умолчанию 1), customer, channel, unit_cost, order_id, currency.
  money — date и ровно один способ направления: amount + direction (значения в direction_values) | amount_in + amount_out (два столбца «Приход/Расход») | amount + direction_from_sign = true;
  необязательные category (иначе категория по умолчанию), counterparty, currency. currency — только для проверки currency_mismatch. Один столбец — не больше одного поля.
UploadPreview { sheets, sheet|null, columns, sample_rows (до 10), rows_estimate, suggested_mapping|null }
UploadReport { upload_id|null, kind|null (null только при needs_mapping и failed), filename, status: "processing"|"done"|"failed"|"needs_mapping", column_mapping|null, rows_total, rows_loaded, rows_dropped,
  issues: [ { code (без приставки drop_), severity: "error"|"warning"|"info", column|null, count, example_rows (до 5), message_ru } ], period_from|null, period_to|null, error_message_ru|null, created_at, finished_at|null,
  summary_ru?, exact_duplicate_rows?, unmapped_categories?: [ { direction, category, rows, suggested_cost_class? } ] (только money) }
  needs_mapping бывает только в ответе API: запись не создаётся, upload_id = null, rows_loaded = 0.
CategoryMapEntry { direction, category, cost_class, is_default? }
DataCoverage { sales|null, money|null: { rows, period_from, period_to }, history_months, seasonality_available (≥ 12 месяцев), has_opening_balance }
ApiError { error: { code, message_ru, details?: { field?: string (поле формы с ошибкой, путь через точку: mapping.amount, answers.q03_channels), … } } }
DiagnosisSummary { diagnosis_id, problem_type, period, baseline_kind, trigger, headline, decomposition_target? (как в Diagnosis; для cash_gap в списке показывается оно), status?|null, created_at }
IndicatorRegistryItem { key, module, name_ru, unit, better: "up"|"down"|null (хорошее направление; null — нейтрально), formula_ru }

Отчёт:
Report { schema_version: "1.0", report_id, diagnosis_id|null, problem_type, period, baseline_period, baseline_kind|null, currency, generator: { mode: "template"|"llm", version, used_assessment },
  title_ru, summary_ru (до 800), summary_fact_ids, status|null, key_numbers, sections, hypotheses, checks, charts, glossary, disclaimer_ru, profile_card?|null,
  trace: [ { fact_id, source (путь во входе: diagnosis.… или assessment.…), value, kind, displays, used_in } ], verification: { ok, numbers_total, numbers_verified, unverified }, created_at }
  Каждое число текста прослеживается к факту trace. Отчёт не хранится, строится по запросу. Полная схема: /contracts/report.schema.json.

7. ОТВЕТЫ АНКЕТЫ (ключ: допустимые коды). null означает «Затрудняюсь ответить».
  q01_customer_type: b2c | b2b | both   (один код)
  q02_value_drivers: price | quality | speed | uniqueness | custom | service   (массив кодов, до 3)
  q03_channels: offline | site | marketplace | social | partners | direct   (массив кодов, до 6)
  q04_relationship: one_time | repeat | contract   (один код)
  q05_revenue_model: sale | fees | subscription | rent | commission | ads   (массив кодов, до 6)
  q06_key_resources: staff | equipment | stock | brand_tech | capital   (массив кодов, до 3)
  q07_core_activity: production | trade | services | platform   (один код)
  q08_supplier_dependency: none | several | one   (один код)
  q09_top_costs: purchase | payroll | rent | marketing | logistics | taxes_other   (массив кодов, до 3)

8. ПРАВИЛА СТЫКОВКИ
- Имена полей: латиница, snake_case. Тексты для пользователя: русский. Даты ISO 8601, время в UTC. Период «YYYY-MM»; месяц строки определяется по её дате без пересчёта часовых поясов.
- Деньги: число в валюте компании (два знака). Проценты: число 0..100. Валюта в строках не хранится.
- Закрытые реестры (показатели с формулами, классы расходов, факторы разложения, коды проблем импорта и ошибок API, методы прогноза) меняются только через Часть Ч3. Коды гипотез (h_...) ведёт diagnosis в /contracts/registries/hypotheses.json, коды драйверов колеса (d_...) ведёт wheel в /contracts/registries/drivers.json; потребитель по коду не ветвится, а показывает text_ru.
- Формулы показателей одни для мониторинга и диагностики: /contracts/registries/indicator_registry.json, поле formula_ru.
- Данные между частями проверяются валидатором JSON Schema на границе (не только сгенерированными типами). Правила, которые схема не выражает, перечислены в /contracts/RULES.md (R1-R22; в v1.2.4 уточнены R4, R17, R19, R21; в v1.2.5 — R5; в v1.2.6 — R8); модуль-владелец пишет на них тесты.
- Ошибки API: ApiError. Все пути под /api/v1, компания определяется по токену.
- Каждая часть отвечает только за свой вход и выход. Чужие контракты не меняй. Если контракт мешает, не правь его, а выпиши «Запрос на изменение контракта»: поле, зачем, на что повлияет.
- Ничего не выдумывай: допущения помечай словом [допущение], непроверенные факты словом [проверить].
- Работаем блоками: сначала коротко предложи план части и вопросы, потом делай по шагам.
- Названия клиентов, товаров, контрагентов, категорий и каналов никогда не уходят во внешние сервисы, только псевдонимы.
- Над проектом работают разные ИИ, каждый над своей частью. Чужие модули не меняй, соблюдай CONVENTIONS.md, в конце запусти тесты своей части и приложи результат в выходной пакет.

9. ФОРМАТ ОТВЕТА В КОНЦЕ ЧАСТИ: «ВЫХОДНОЙ ПАКЕТ»
1) Что сделано, 2) файлы, код или тексты, 3) допущения, 4) запросы на изменение контрактов, 5) что проверить при склейке, 6) открытые вопросы.

10. СЛОВАРЬ
Мониторинг: слежение за показателями во времени. Колесо баланса: диаграмма оценок 0-10 по девяти блокам модели бизнеса. Псевдоним: условное обозначение клиента, товара, контрагента, категории или канала вместо названия перед отправкой во внешний сервис. Диагностика: поиск, где и насколько ухудшился показатель. Профиль бизнеса: ответы анкеты. Карточка бизнеса: краткий текст по профилю. Отклонение: выход показателя за ожидаемый диапазон. Гипотеза: возможная причина с указанием доводов, не утверждение.

11. API (префикс /api/v1; тела запросов и ошибки описаны схемами в /contracts)
  POST /auth/register                            → 201 User
  POST /auth/login                               → 200 User
  POST /auth/logout                              → 204
  GET /auth/me                                   → 200 User
  DELETE /account                                → 204
  POST /company                                  → 201 Company
  GET /company                                   → 200 Company
  PATCH /company                                 → 200 Company
  GET /profile                                   → 200 BusinessProfile (текущая версия); до первого ответа анкеты → 404 not_found
  PUT /profile/answers                           → 200 BusinessProfile. Незавершённая версия правится на месте, завершённая даёт новую версию
  POST /profile/card/generate                    → 200 CardProposal
  PUT /profile/card                              → 200 BusinessProfile (новая версия, если текущая завершена; иначе правка на месте, R13)
  GET /profile/versions                          → 200 [ProfileVersionSummary]
  GET /profile/versions/{version}                → 200 BusinessProfile
  POST /uploads/preview                          → 200 UploadPreview. multipart/form-data: file (обязательно), kind?, sheet?, header_row?
  POST /uploads                                  → multipart/form-data: file и column_mapping (JSON-строка ColumnMapping); файл отправляется повторно, исходники не хранятся.
                                                   202 UploadReport со status=processing; 200 UploadReport со status=needs_mapping, если сопоставление нужно подтвердить (запись не создаётся)
  GET /uploads                                   → 200 [UploadReport], новые сверху
  GET /uploads/{upload_id}                       → 200 UploadReport (опрос, пока status=processing)
  DELETE /uploads/{upload_id}                    → 204
  GET /data/coverage                             → 200 DataCoverage
  GET /category-map                              → 200 [CategoryMapEntry]
  PUT /category-map                              → 200 [CategoryMapEntry]
  GET /indicators/registry                       → 200 [IndicatorRegistryItem]
  GET /indicators                                → 200 [Indicator]
  GET /forecast                                  → 200 Forecast по одному показателю; параметр запроса key=<indicator_key> (GET /forecast?key=revenue). Хранится в таблице forecast (одна строка на компанию и показатель)
  GET /anomalies                                 → 200 [Anomaly]
  POST /anomalies/{anomaly_id}/seen              → 204
  POST /diagnoses                                → 201 Diagnosis (считается синхронно). Тело DiagnosisRequest; anomaly_id? — диагностика из отклонения: Diagnosis.anomaly_id заполняется, trigger = manual.
                                                   anomaly_id передан, а period не совпадает с месяцем отклонения → 422 validation_error, details.field = "period"
  GET /diagnoses                                 → 200 [DiagnosisSummary], новые сверху; для cash_gap показывать decomposition_target
  GET /diagnoses/{diagnosis_id}                  → 200 Diagnosis
  GET /diagnoses/{diagnosis_id}/report           → 200 Report (строится по запросу; ошибка сверки чисел → 500 internal_error)
  GET /wheel/snapshots                           → 200 [WheelSnapshotSummary]: полные снимки от новых к старым, предварительный последним
  GET /wheel/snapshots/latest                    → 200 WheelSnapshot: последний full, а если его нет, preliminary
  GET /wheel/snapshots/{snapshot_id}             → 200 WheelSnapshot
  GET /wheel/snapshots/{snapshot_id}/triz        → 200 [TrizHypothesis]; снимок без гипотез → 200 [] (не 404)
  GET /health                                    → 200 {"status": "ok"}
  Загрузка файла: сначала POST /uploads/preview, потом POST /uploads с подтверждённым mapping; обработка асинхронная, статус через GET /uploads/{id}.
  Ошибки 422: details.field — путь к полю тела запроса через точку без индексов элементов массива: answers.q03_channels, а не answers.q03_channels.0; mapping.amount; не JSON Pointer.

12. РЕЕСТРЫ
Показатели (29, поле Indicator.key): revenue, cogs, gross_profit, gross_margin_pct, opex, tax, profit, profit_margin_pct, cost_to_revenue_pct, fixed_cost_share_pct, cash_in, cash_out, net_cash_flow, cash_balance, months_of_cash, revenue_volatility_pct, units_sold, sales_count, avg_check, top_product_share_pct, top_channel_share_pct, active_customers, new_customers, churned_customers, repeat_customer_share_pct, top_customer_share_pct, top3_customer_share_pct, top_supplier_share_pct, cogs_share_pct
Единицы показателей: money, pct, count, ratio, months. Модули: finance, sales, customers, operations.
Хорошее направление (better): up — revenue, gross_profit, gross_margin_pct, profit, profit_margin_pct, cash_in, net_cash_flow, cash_balance, months_of_cash, sales_count, active_customers, new_customers, repeat_customer_share_pct; down — cogs, opex, cost_to_revenue_pct, fixed_cost_share_pct, cash_out, revenue_volatility_pct, churned_customers, cogs_share_pct; null — tax, units_sold, avg_check, top_product_share_pct, top_channel_share_pct, top_customer_share_pct, top3_customer_share_pct, top_supplier_share_pct.
Классы расходов и доходов: см. MoneyRow. Категория без сопоставления: приход → revenue, расход → opex.
Коды проблем импорта (42). error, строка отброшена: empty_date, bad_date, date_future, date_out_of_range, empty_product, empty_quantity, bad_quantity, zero_quantity, empty_amount, bad_amount, amount_not_positive, both_directions, unknown_direction, empty_direction, total_row, zero_row, huge_number, no_amount, too_many_dropped (весь файл, status = failed). warning, строка загружена: blank_rows, empty_optional, exact_duplicates, unmapped_categories, outlier_quantity, outlier_amount, outlier_price, ambiguous_date_order, ambiguous_number, amount_computed, bad_unit_cost, category_defaulted, currency_mismatch, direction_from_columns, direction_from_sign, merged_spellings, mixed_date_format, month_gaps, quantity_defaulted, returns, sign_mismatch, zero_amount. info: duplicate_existing.
Коды уровня файла (column = null, R9): too_many_dropped, month_gaps, currency_mismatch, blank_rows, quantity_defaulted, amount_computed, category_defaulted, direction_from_sign, direction_from_columns.
Методы прогноза: naive, seasonal_naive, seasonal_adj, holt_damped, holt_winters, derived:<метод>.
Статусы оценки диагностики: confirmed, expected_change, not_significant, no_deterioration, insufficient_history. Смысл суммы по разрезу (measure): revenue, gross_profit, cost, inflow, unpaid.
Коды ошибок API: validation_error, unauthorized, not_found, conflict, email_taken, company_exists, profile_incomplete, not_enough_data, file_too_large, unsupported_file_type, file_unreadable, mapping_invalid, currency_locked, internal_error
Полные списки: /contracts/registries/indicator_registry.json (с формулами), enums.json, hypotheses.json (36 гипотез; тексты ведёт Ч8), drivers.json (27 драйверов колеса), triz_pairs.json (10 ТРИЗ-пар, ведёт triz).
