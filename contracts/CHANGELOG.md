# Контракты: журнал изменений

## Паспорт v1.2.7 (контракты остаются v1.2.6)

Выпуск Части Ч3 от 2026-12-15, только текст паспорта. JSON-схемы, реестры, примеры, тесты, schema.sql и миграции не менялись; номер контрактов остаётся v1.2.6.

| № | Изменение | Файлы | Ломает v1.2.6 |
|---|---|---|---|
| 1 | Раздел 4, развёртывание (запрос Ч14): один бесплатный Web Service Render (Frankfurt) из deploy/Dockerfile, фронтенд и бэкенд в одном образе; статику и маршруты SPA отдаёт обёртка backend.deploy.asgi; база Neon Free, PostgreSQL 16 (Frankfurt), sslmode=require; миграции Alembic при старте. Caddy и docker-compose на сервере не используются, docker-compose.yml — только для разработки | PASSPORT_v1.2.7.md | нет: пути раздела 11 не менялись |
| 2 | Раздел 5: добавлены /deploy (Dockerfile, start.sh, demo_seed.py, README_DEPLOY.md) и модуль backend/deploy | PASSPORT_v1.2.7.md | нет |
| 3 | Раздел 3, решение 2026-12-15: бесплатное облако; сервис засыпает через 15 минут без запросов, первый заход после этого — около 1–2 минут | PASSPORT_v1.2.7.md | нет |

## v1.2.5 → v1.2.6

Выпуск Части Ч3 от 2026-12-13. JSON-схемы не менялись, поэтому все документы, валидные по v1.2.5, валидны и по v1.2.6.

| № | Изменение | Файлы | Ломает v1.2.5 |
|---|---|---|---|
| 1 | Реестр ТРИЗ-пар registries/triz_pairs.json (v1.1, владелец triz): 10 пар, 4 источника, defaults; файл Ч18 без изменений | registries/triz_pairs.json, README.md | нет (добавление) |
| 2 | R8: pair_code есть в triz_pairs.json; axes совпадают с парой в том же порядке (сильная, слабая); приёмы не повторяются и входят в items[].principles; condition — рост показателя драйвера к тому же месяцу прошлого года не меньше min_increase | RULES.md | нет: пример TrizHypothesis (p_value_vs_cost, приёмы 2 и 10) согласован с реестром |
| 3 | Тест реестра ТРИЗ-пар и примеров TrizHypothesis (код из запроса Ч18 и проверка приёмов по R8, плейсхолдеры {strong_score} и {weak_score}, defaults) | tests | нет |
| 4 | schema.sql: triz_hypothesis.llm_used_fallback и llm_numbers_verified — NOT NULL, как в JSON-схеме; лишнее ограничение «оба NULL или оба заданы» (triz_hypothesis_check1) удалено. Тест сверяет NOT NULL | schema.sql, migrations/v1_2_5_to_v1_2_6.sql, tests | нет: данных ТРИЗ ещё нет; строки с NULL остановят миграцию |
| 5 | Таблица forecast (запрос Ч12): (company_id, key) — ключ, key ссылается на реестр, body — объект Forecast с тем же key. Тест проверяет определение таблицы и что тела Forecast из примеров проходят forecast.schema.json | schema.sql, er.mmd, migrations/v1_2_5_to_v1_2_6.sql, tests | нет (добавление) |
| 6 | Паспорт, раздел 11: details.field — путь через точку без индексов элементов массива (answers.q03_channels, а не answers.q03_channels.0) | PASSPORT_v1.2.6.md | нет |

Тесты: 68 допустимых примеров, отвергнуто 136 из 136, 34 сверки со schema.sql, 135 операторов SQL без лишнего текста. Проверки ТРИЗ-пар, таблицы forecast и NOT NULL ловят искажённые данные.

Миграция `migrations/v1_2_5_to_v1_2_6.sql` проверена на PostgreSQL 16.15:
- база «v1.2.5 + миграция» совпадает с «v1.2.6 с нуля», включая имена ограничений и порядок колонок; цепочка «v1.0 + 5 миграций» даёт ту же базу;
- forecast принимает тело из examples/forecast.example.json и отвергает тело с другим key, key вне реестра и тело-массив;
- triz_hypothesis принимает строку с обоими признаками и отвергает NULL в любом из них.

Если таблицу forecast уже создала миграция Ч12 (0002_forecast) с тем же определением, оператор CREATE TABLE в миграции нужно пропустить (написано в её шапке).

## v1.2.4 → v1.2.5

Выпуск Части Ч3 от 2026-12-12. Совместимость с v1.2.4 не ломается: все 103 документа, валидных по v1.2.4 (примеры и тестовые наборы), проходят схемы v1.2.5. База данных не меняется, миграции нет.

| № | Изменение | Файлы | Ломает v1.2.4 |
|---|---|---|---|
| 1 | registries/hypotheses.json заменён файлом Ч8: тексты по запросу Ч9. Коды (36), problem_type и profile_codes не менялись; изменены title_ru у 18 гипотез, text_ru у 20, check_ru у всех 36 | registries/hypotheses.json | нет: коды те же, склейка с Ч5 проходит |
| 1 | Пять примеров diagnosis.*.example.json заменены выходом Ч8 v1.2.5 (Ch8_diagnosis_v1.2.5.zip → experiments/diagnosis/results/examples/). Изменились только 7 текстов гипотез: агентство — receivables_delay, inflow_lag, large_payments; кофейня — demand_volume; косметика — premium_shift; мебель — marketing_cost_growth; стройматериалы — purchase_price_growth. Числа не менялись | examples/ | нет |
| 1 | R5: Diagnosis.hypotheses[].text_ru = text_ru реестра после подстановки {member}; тест проверяет это на всех примерах Diagnosis (на примерах v1.2.4 находит ровно 7 расхождений, на v1.2.5 — 0) | RULES.md, tests | нет (схема не меняется) |
| 2 | DiagnosisSummary.decomposition_target: число, необязательное. Для cash_gap в списке отчётов показывается та же величина, что в отчёте | api_summaries.schema.json | нет |
| 3 | Паспорт, раздел 11: ТРИЗ по снимку без гипотез → 200 []; anomaly_id при другом месяце → 422 validation_error, details.field = "period"; details.field — путь через точку. Пути раздела 11 не менялись | PASSPORT_v1.2.5.md | нет |
| 4 | Отклонено: anomaly_id в выгрузке Ч7 (id даёт слой БД). Отложено: checks_ru массивом (запрос Ч9) | — | — |

Тесты: 68 допустимых примеров, отвергнуто 136 из 136, 31 сверка со schema.sql, 128 операторов SQL без лишнего текста. Пример diagnosis.example.json, собранный тестом, получил text_ru гипотезы из нового реестра.

## v1.2.3 → v1.2.4

Выпуск Части Ч3 от 2026-12-09. В пакете 9 пунктов, все выполнены; запрос 3 Ч9 (структурные доводы гипотез) отложен по решению автора. Совместимость с v1.2.3 не ломается: все 89 документов, валидных по v1.2.3 (примеры и тестовые наборы), проходят схемы v1.2.4.

| № | Изменение | Файлы | Ломает v1.2.3 |
|---|---|---|---|
| 1 | R21, направление по знаку суммы: сумма 0 — строка отбрасывается, код amount_not_positive (error), вместо zero_amount. Схемы и enums не менялись | RULES.md | нет |
| 2 | DiagnosisRequest.anomaly_id: uuid, необязательное. Если передано, Diagnosis.anomaly_id заполняется им, trigger остаётся manual | api_requests.schema.json | нет |
| 3 | Паспорт, раздел 11: GET /forecast?key, поля multipart двух путей загрузки, GET /profile до первого ответа → 404 not_found | PASSPORT_v1.2.4.md | нет |
| 4 | ApiError.details.field: строка до 100 знаков, необязательное; остальные ключи details по-прежнему свободные | api_error.schema.json | нет |
| 5 | Паспорт, раздел 11: порядок GET /wheel/snapshots — полные снимки от новых к старым, предварительный последним | PASSPORT_v1.2.4.md | нет |
| 6 | formula_ru: fixed_cost_share_pct (нет платежей cogs и opex), top_customer_share_pct и top3 (строки без customer), repeat_customer_share_pct (0 активных клиентов) | registries/indicator_registry.json, schema.sql, migrations/v1_2_3_to_v1_2_4.sql | нет (уточнение) |
| 7 | R4 и R19: для cash_gap владельцу показывается decomposition_target; при окне 12 месяцев dev_abs = decomposition_target, при окне 1 месяц dev_abs как главная величина не показывается. Тест проверяет равенство на примере агентства | RULES.md, tests | нет |
| 8 | Описание hot_spots_detail.value и baseline_value по measure; для unpaid — фактическая и ожидаемая оплата. R17: contribution_abs = value − baseline_value, проверяется тестом | diagnosis.schema.json (только description), RULES.md, tests | нет |
| 9 | 4 из 5 примеров diagnosis.*.example.json заменены выходом Ч8 v1.2.4 (косметика совпала байт в байт). Агентство: expected −13 723 205,95 → 5 874 987,89, sigma 14 519 539,70 → 18 217 039,89, z −0,78 → −1,6975, method activity:drift → activity:none, dev_abs −11 325 021,56 → −30 923 215,40 (= decomposition_target), новая заметка в data_quality. Кофейня, мебель, стройматериалы: изменилось только округление expected, sigma и dev_abs | examples/ | нет |

Тесты: 66 допустимых примеров, отвергнуто 135 из 135, 31 сверка со schema.sql, 128 операторов SQL без лишнего текста. Новые проверки R17 и R19 ловят искажённые данные.

Миграция `migrations/v1_2_3_to_v1_2_4.sql` (только UPDATE формул) проверена на PostgreSQL 16.15. База «v1.2.3 + миграция» совпадает с «v1.2.4 с нуля», включая имена ограничений и порядок колонок; цепочка «v1.0 + 4 миграции» даёт ту же базу.

## v1.2.2 → v1.2.3

Выпуск Части Ч3 от 2026-12-04. В пакете 13 пунктов, все выполнены. Пункт 5 касается только паспорта (и правила R13).

| № | Изменение | Файлы | Ломает v1.2.2 |
|---|---|---|---|
| 1 | WheelSnapshot.axes[].drivers[]: metric (строка или null) и value (число или null), оба необязательные | wheel_snapshot.schema.json, RULES.md (R22) | нет |
| 2 | WheelSnapshot.axes[].none_reason_ru: строка до 500 знаков или null, поле необязательное; не null только при source = none | wheel_snapshot.schema.json, schema.sql (wheel_axis.none_reason_ru) | нет |
| 3 | Реестр драйверов registries/drivers.json (27 кодов, ведёт wheel); тест: коды примеров есть в реестре, ось и metric совпадают | registries/drivers.json, tests | да: код драйвера вне реестра не проходит тест (схема по-прежнему проверяет только шаблон кода) |
| 4 | name до 80 знаков, industry до 40 в Company, BusinessProfile, CompanyCreate, CompanyUpdate и в таблице company | company.schema.json, business_profile.schema.json, api_requests.schema.json, schema.sql | да: было до 200 |
| 5 | Паспорт: PUT /profile/card — новая версия, если текущая завершена; иначе правка на месте | PASSPORT, RULES.md (R13) | нет |
| 6 | months_of_cash: в первые 2 месяца данных — среднее по имеющимся месяцам | registries/indicator_registry.json, schema.sql | нет (уточнение) |
| 7 | fixed_cost_share_pct, revenue_volatility_pct: окно, нули, CV, статья со средним ≤ 0, неопределённый r, среднее выручки ≤ 0 | то же | нет (уточнение) |
| 8 | top_*_share_pct при revenue ≤ 0; клиентские показатели без customer во всей компании; top_supplier_share_pct: платежи без counterparty в знаменателе | то же | нет (уточнение) |
| 9 | ColumnMapping.mapping: money — amount_in, amount_out, category необязательная, currency; sales — quantity необязательное, unit_price, currency. Обязательность — через oneOf и anyOf в схеме и R21 | column_mapping.schema.json, enums.json (column_mapping_fields), RULES.md (R21) | нет: всё, что проходило v1.2.2, проходит и v1.2.3 |
| 10 | ColumnMapping.direction_from_sign: boolean, только money | column_mapping.schema.json | нет |
| 11 | UploadReport.kind = null при status = needs_mapping или failed; в БД upload.kind допускает NULL только у failed | upload_report.schema.json, schema.sql | нет |
| 12 | upload_issue_file_level: + quantity_defaulted, amount_computed, category_defaulted, direction_from_sign, direction_from_columns (всего 9) | enums.json, RULES.md (R9) | нет |
| 13 | examples/diagnosis.cosmetics_sales_drop_premium_mix.example.json заменён файлом Ч8 (база числа продаж 3 597 по R18) | examples/ | нет |

Изменённые формулы реестра (12): active_customers, churned_customers, fixed_cost_share_pct, months_of_cash, new_customers, repeat_customer_share_pct, revenue_volatility_pct, top3_customer_share_pct, top_channel_share_pct, top_customer_share_pct, top_product_share_pct, top_supplier_share_pct.

Тесты: 63 допустимых примера, отвергнуто 131 из 131, 31 сверка со schema.sql. Добавлены две проверки:
- реестр драйверов (27 кодов, в примерах колеса 15);
- границы операторов в schema.sql и миграциях: ловит обрывки текста между операторами, как в ошибке v1.2.

Миграция `migrations/v1_2_2_to_v1_2_3.sql` проверена на PostgreSQL 16.15:
- выполняется без ошибок;
- база «v1.2.2 + миграция» совпадает с «v1.2.3 с нуля» по колонкам, типам, умолчаниям, ограничениям (с именами), индексам, представлениям, доменам, перечислениям и строкам indicator_registry; порядок колонок не сравнивался;
- проверено поведение: название 80 знаков принимается, 81 отвергается; отрасль 41 отвергается; upload failed без kind принимается, done без kind отвергается;
- перед миграцией в company не должно быть name длиннее 80 и industry длиннее 40, иначе она остановится на ADD CONSTRAINT (запрос для проверки — в шапке миграции).

## v1.2.1 → v1.2.2

Исправление от 2026-12-04: коды валют в LlmTextRequest.facts.

- llm_text_request.schema.json, $defs/fact_value: добавлена альтернатива — код валюты KZT, RUB, USD или EUR (ссылка на common.schema.json#/$defs/currency, тот же список, что enums.json → currencies). Раньше строка-значение допускала только коды вида [a-z][a-z0-9_]*, периоды и псевдонимы, поэтому facts.currency = "KZT" не проходил схему (запрос карточки Ч5, отчёты Ч19). Другие строки по-прежнему не допускаются: символ «₸», «Kzt», «KZT » и валюты вне списка отвергаются.
- examples/llm_text_request.example.json: в facts добавлено currency = "KZT".
- tests/test_contracts.py: 4 допустимых запроса карточки (по одному на каждую валюту), 4 заведомо неверных («GBP», «Kzt», «KZT », «₸») и сверка списка валют enums.json с common.schema.json. Итог: 51 допустимый пример, отвергнуто 108 из 108, 30 сверок без расхождений.
- schema.sql, миграции и остальные схемы не менялись.

## v1.2 → v1.2.1

Исправление ошибки в schema.sql от 2026-12-04. Схемы, реестры, примеры, тесты и миграции не менялись.

- schema.sql, конец оператора INSERT INTO indicator_registry: после закрывающей «);» был повторён хвост формулы cogs_share_pct («при revenue ≤ 0 не рассчитывается.');»). Из-за этого создание базы с нуля падало на PostgreSQL 16 с ошибкой syntax error at or near "при". Хвост удалён.
- Причина: при пересборке INSERT в v1.2 конец оператора искался по первой «;» после строки cogs_share_pct, а «;» есть внутри текста формулы.
- Проверено: файл разбит на 31 оператор (строки в кавычках и комментарии исключены), после последнего оператора ничего нет. tests/test_contracts.py проходит. От v1.2 отличаются только номер версии в первой строке и удалённый хвост.
- migrations/v1_1_to_v1_2.sql не менялась: ошибка была только в schema.sql.

## v1.1 → v1.2

Выпуск Части Ч3 от 2026-12-04. В пакете 6 пунктов, все выполнены. Пункт 5 касается только паспорта.

| № | Изменение | Файлы | Ломает v1.1 |
|---|---|---|---|
| 1 | Diagnosis.assessment.expected.scale: "log" или "diff", поле обязательное | diagnosis.schema.json, common.schema.json | да: expected без scale не проходит |
| 2 | Diagnosis.decomposition_target: число, поле обязательное; R4 проверяется по одному Diagnosis | diagnosis.schema.json, schema.sql, RULES.md (R4), tests | да |
| 3 | 16 новых кодов проблем импорта: 15 warning и too_many_dropped (error, уровень файла); коды без приставки drop_ | enums.json, upload_report.schema.json, RULES.md (R9) | нет (добавление) |
| 4 | ColumnMapping.header_row: целое ≥ 1, поле необязательное. Поля Ч6 encoding, delimiter, sheet в UploadReport и value_map, date_order, direction_from_sign, confirmed в ColumnMapping не добавлены | column_mapping.schema.json | нет |
| 5 | Паспорт, раздел 3а: недополученная оплата по клиентам в cash_gap допускается | PASSPORT_v1.2.md | — |
| 6 | IndicatorRegistryItem.better: "up", "down" или null, поле обязательное; заполнено для 29 ключей | indicator_registry_item.schema.json, registries/indicator_registry.json, schema.sql, RULES.md (R20) | да: строка реестра без better не проходит |

Значения better:
- up (13): revenue, gross_profit, gross_margin_pct, profit, profit_margin_pct, cash_in, net_cash_flow, cash_balance, months_of_cash, sales_count, active_customers, new_customers, repeat_customer_share_pct
- down (8): cogs, opex, cost_to_revenue_pct, fixed_cost_share_pct, cash_out, revenue_volatility_pct, churned_customers, cogs_share_pct
- null (8): tax, units_sold, avg_check, top_product_share_pct, top_channel_share_pct, top_customer_share_pct, top3_customer_share_pct, top_supplier_share_pct

Новые коды проблем импорта (всего кодов 42): ambiguous_date_order, ambiguous_number, amount_computed, bad_unit_cost, category_defaulted, currency_mismatch, direction_from_columns, direction_from_sign, merged_spellings, mixed_date_format, month_gaps, quantity_defaulted, returns, sign_mismatch, zero_amount (warning); too_many_dropped (error).

Миграция БД: `migrations/v1_1_to_v1_2.sql`. Колонка diagnosis.decomposition_target для сохранённых диагностик восстанавливается из суммы decomposition (по R4 они равны). Поле scale лежит внутри JSONB assessment, поэтому диагностики v1.1 без него нужно пересчитать.

## v1.0 → v1.1

Выпуск Части Ч3 от 2026-12-04. В пакете изменений 14 пунктов; 13 выполнены, пункт 13 (валюты GBP и BRL) отложен по решению автора. Базовый адрес `$id` остаётся `https://mbiz.local/contracts/v1/`: это старшая версия 1, совместимость ломается только там, где ниже стоит пометка «ломает v1.0».

## Что изменилось

| № | Изменение | Файлы | Ломает v1.0 |
|---|---|---|---|
| 1 | IndicatorRegistryItem.formula_ru, поле обязательное; формулы для всех ключей реестра | indicator_registry_item.schema.json, registries/indicator_registry.json, schema.sql | да: строка реестра без формулы не проходит |
| 2 | Diagnosis.assessment — объект или null, поле обязательное: status, severity, headline_value, headline_baseline_value, expected {expected, sigma, z, method, dev_abs, dev_pct}, profile_dimensions[], hot_spots_detail[{dimension, member, value, baseline_value}] | diagnosis.schema.json, common.schema.json, api_summaries.schema.json (DiagnosisSummary.status, необязательное), schema.sql | да |
| 3 | Фактор tax в разложении profit_drop | diagnosis.schema.json, enums.json | нет |
| 4 | Правило R4: на что опирается сумма разложения и что означают факторы sales_drop | RULES.md | нет (уточнение) |
| 5 | Реестр гипотез registries/hypotheses.json (36 кодов Ч8) и тест склейки с impact_rules.json Ч5 | registries/hypotheses.json, tests/test_contracts.py | нет |
| 6 | hot_spots[].measure: revenue, gross_profit, cost, inflow или unpaid; поле обязательное, допустимые значения зависят от типа проблемы (R17) | diagnosis.schema.json, enums.json | да |
| 7 | Новый контракт Report v1 (schema_version "1.0") | report.schema.json, examples/report.example.json | новый |
| 8 | SaleRow.order_id (до 100 знаков); sales_count по order_id при заполнении ≥ 95 % строк; order_id в row_hash после unit_cost | sale_row.schema.json, column_mapping.schema.json, schema.sql, RULES.md (R11, R18), tests/row_hash_* | row_hash продаж меняется для всех строк |
| 9 | Indicator.period_complete, поле обязательное | indicator.schema.json, schema.sql | да |
| 10 | Anomaly.expected, поле необязательное | anomaly.schema.json, schema.sql | нет |
| 11 | Forecast: backtest {method, mae, mae_naive, smape} и beats_naive, оба необязательные; методы naive, seasonal_naive, seasonal_adj, holt_damped, holt_winters и derived:<метод> | forecast.schema.json, common.schema.json, enums.json | да: методы ets, arima, naive_seasonal, naive_last сняты |
| 12 | UploadReport: summary_ru, unmapped_categories[], exact_duplicate_rows; severity info; 26 кодов проблем; статус needs_mapping только в API | upload_report.schema.json, enums.json, schema.sql | да: коды v1.0 заменены |
| 13 | Валюты GBP и BRL | — | отложено |
| 14 | Показатель tax (finance, «Налоги», money) — 29-й ключ реестра | common.schema.json, registries/indicator_registry.json, schema.sql | нет |

## Коды проблем импорта: v1.0 → v1.1 (пункт 12)

Решение: оставить три кода v1.0, у которых нет точной замены, а шесть остальных заменить кодами Ч6. Таблица также лежит в enums.json, ключ upload_issue_codes_v10_map.

| Код v1.0 | В v1.1 |
|---|---|
| missing_value | empty_date, empty_product, empty_quantity, empty_amount, empty_direction (строка отброшена); empty_optional (строка загружена) |
| bad_date | bad_date, без изменений |
| bad_number | bad_quantity, bad_amount, huge_number |
| bad_direction | unknown_direction, both_directions |
| non_positive_amount | amount_not_positive |
| zero_quantity | оставлен: количество 0 при ненулевой сумме (SaleRow не допускает quantity = 0) [допущение] |
| duplicate_existing | оставлен, severity info: строка уже есть в базе, её отбрасывает слой БД через ON CONFLICT |
| unknown_category | unmapped_categories |
| future_date | date_future |

Строки отбрасываются (error) по 18 кодам: empty_date, bad_date, date_future, date_out_of_range, empty_product, empty_quantity, bad_quantity, zero_quantity, empty_amount, bad_amount, amount_not_positive, both_directions, unknown_direction, empty_direction, total_row, zero_row, huge_number, no_amount. Предупреждений (warning) 7: blank_rows, empty_optional, exact_duplicates, unmapped_categories, outlier_quantity, outlier_amount, outlier_price. Информационный код (info) один: duplicate_existing. Серьёзность по умолчанию для каждого кода — enums.json, upload_issue_default_severity. Схема сочетание кода и серьёзности не проверяет.

## Миграция БД

Для существующей базы применить `migrations/v1_0_to_v1_1.sql`. После миграции пересчитать row_hash строк продаж по R11 v1.1 и показатели всех компаний.
