-- schema.sql: Часть Ч3, контракты v1.2.6, PostgreSQL 14+
-- v1.2.6: таблица forecast; triz_hypothesis.llm_used_fallback и llm_numbers_verified NOT NULL. Миграция с v1.2.5: contracts/migrations/v1_2_5_to_v1_2_6.sql
-- v1.2.4: уточнены формулы реестра (4 ключа). Миграция с v1.2.3: contracts/migrations/v1_2_3_to_v1_2_4.sql
-- v1.2: indicator_registry.better; diagnosis.decomposition_target. Миграция с v1.1: contracts/migrations/v1_1_to_v1_2.sql
-- v1.2.3: длины company.name и industry; upload.kind может быть NULL у failed; wheel_axis.none_reason_ru;
--         формулы реестра. Миграция с v1.2.2: contracts/migrations/v1_2_2_to_v1_2_3.sql
-- v1.1: sale_row.order_id; indicator_registry.formula_ru; indicator.period_complete; anomaly.expected;
--       diagnosis.assessment; upload.summary_ru, exact_duplicate_rows, unmapped_categories.
--       Миграция с v1.0: contracts/migrations/v1_0_to_v1_1.sql
-- Исходные файлы загрузок не хранятся: только очищенные строки (решение 2026-11-03).
-- Деньги: NUMERIC(18,2), валюта хранится на уровне компании.
-- Изоляция данных: каждый запрос фильтруется по company_id из токена (RLS по желанию, [допущение]).

-- ============ Домены ============

CREATE DOMAIN period_ym AS char(7)
  CHECK (VALUE ~ '^[0-9]{4}-(0[1-9]|1[0-2])$');

CREATE DOMAIN currency_code AS text
  CHECK (VALUE IN ('KZT', 'RUB', 'USD', 'EUR'));

CREATE DOMAIN money_amount AS numeric(18,2);

CREATE DOMAIN osterwalder_block AS text
  CHECK (VALUE IN (
    'customer_segments', 'value_propositions', 'channels',
    'customer_relationships', 'revenue_streams', 'key_resources',
    'key_activities', 'key_partners', 'cost_structure'));

-- ============ Пользователь и компания ============

CREATE TABLE app_user (
  user_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email         text NOT NULL,
  password_hash text NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX app_user_email_uq ON app_user (lower(email));

CREATE TABLE company (
  company_id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  -- UNIQUE: одна компания на пользователя в MVP; ограничение снимается при добавлении ролей
  owner_user_id        uuid NOT NULL UNIQUE REFERENCES app_user (user_id) ON DELETE CASCADE,
  name                 text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),      -- v1.2.3: было 200
  industry             text NOT NULL CHECK (length(industry) BETWEEN 1 AND 40),  -- v1.2.3: было 200
  currency             currency_code NOT NULL,
  timezone             text NOT NULL DEFAULT 'Asia/Almaty',
  opening_balance      money_amount,
  opening_balance_date date,
  created_at           timestamptz NOT NULL DEFAULT now(),
  CHECK ((opening_balance IS NULL) = (opening_balance_date IS NULL))
);

-- ============ Профиль бизнеса (версии неизменяемы) ============
-- answers: ключ отсутствует = «ещё не отвечал»; значение null = «Затрудняюсь ответить».

CREATE TABLE profile_version (
  company_id  uuid NOT NULL REFERENCES company (company_id) ON DELETE CASCADE,
  version     int  NOT NULL CHECK (version >= 1),
  answers     jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(answers) = 'object'),
  card_text   varchar(800) NOT NULL DEFAULT '',
  card_source text NOT NULL DEFAULT 'template' CHECK (card_source IN ('template', 'llm', 'user')),
  created_at  timestamptz NOT NULL DEFAULT now(),  -- это updated_at контракта BusinessProfile
  PRIMARY KEY (company_id, version)
);

CREATE VIEW v_current_profile AS
SELECT DISTINCT ON (company_id)
  company_id, version, answers, card_text, card_source, created_at,
  answers ?& ARRAY['q01_customer_type', 'q02_value_drivers', 'q03_channels',
                   'q04_relationship', 'q05_revenue_model', 'q06_key_resources',
                   'q07_core_activity', 'q08_supplier_dependency', 'q09_top_costs'] AS is_complete
FROM profile_version
ORDER BY company_id, version DESC;

-- ============ Загрузки и строки данных ============

CREATE TABLE upload (
  upload_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  company_id     uuid NOT NULL REFERENCES company (company_id) ON DELETE CASCADE,
  kind           text CHECK (kind IN ('sales', 'money')),  -- v1.2.3: NULL только у failed (тип файла не определён)
  filename       text NOT NULL,
  status         text NOT NULL CHECK (status IN ('processing', 'done', 'failed')),  -- needs_mapping только в API, не хранится
  column_mapping jsonb,
  rows_total     int NOT NULL DEFAULT 0 CHECK (rows_total >= 0),
  rows_loaded    int NOT NULL DEFAULT 0 CHECK (rows_loaded >= 0),
  rows_dropped   int NOT NULL DEFAULT 0 CHECK (rows_dropped >= 0),
  issues         jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(issues) = 'array'),
  period_from    period_ym,
  period_to      period_ym,
  summary_ru           text,
  exact_duplicate_rows int CHECK (exact_duplicate_rows >= 0),
  unmapped_categories  jsonb CHECK (unmapped_categories IS NULL OR jsonb_typeof(unmapped_categories) = 'array'),
  created_at     timestamptz NOT NULL DEFAULT now(),
  finished_at    timestamptz,
  CHECK (rows_loaded + rows_dropped <= rows_total),
  CHECK (kind IS NOT NULL OR status = 'failed')  -- v1.2.3
);
CREATE INDEX upload_company_idx ON upload (company_id, created_at DESC);

-- Соответствие категорий денежных строк классам (нужно для прибыли и расходов)
CREATE TABLE category_map (
  company_id uuid NOT NULL REFERENCES company (company_id) ON DELETE CASCADE,
  direction  text NOT NULL CHECK (direction IN ('in', 'out')),
  category   text NOT NULL,
  cost_class text NOT NULL,
  PRIMARY KEY (company_id, direction, category),
  CHECK (
    (direction = 'in'  AND cost_class IN ('revenue', 'other_income', 'financing')) OR
    (direction = 'out' AND cost_class IN ('cogs', 'opex', 'tax', 'capex', 'financing'))
  )
);

-- row_hash + dup_idx: ключ дедупликации при повторной загрузке.
-- row_hash = sha256 нормализованных полей строки (правило R11, v1.1: order_id после unit_cost); dup_idx = номер совпадения внутри файла
-- (две одинаковые продажи в одном файле допустимы, повторная загрузка того же файла их не удваивает).
CREATE TABLE sale_row (
  row_id     bigserial PRIMARY KEY,
  company_id uuid NOT NULL REFERENCES company (company_id) ON DELETE CASCADE,
  upload_id  uuid NOT NULL REFERENCES upload (upload_id) ON DELETE CASCADE,
  sale_date  date NOT NULL,
  product    text NOT NULL,
  quantity   numeric(18,3) NOT NULL,
  amount     money_amount NOT NULL,
  customer   text,
  channel    text,
  unit_cost  money_amount,
  order_id   varchar(100),  -- номер чека или заказа (v1.1)
  row_hash   bytea NOT NULL,
  dup_idx    int NOT NULL DEFAULT 0 CHECK (dup_idx >= 0),
  UNIQUE (company_id, row_hash, dup_idx)
);
CREATE INDEX sale_row_date_idx ON sale_row (company_id, sale_date);

CREATE TABLE money_row (
  row_id       bigserial PRIMARY KEY,
  company_id   uuid NOT NULL REFERENCES company (company_id) ON DELETE CASCADE,
  upload_id    uuid NOT NULL REFERENCES upload (upload_id) ON DELETE CASCADE,
  money_date   date NOT NULL,
  amount       money_amount NOT NULL CHECK (amount > 0),
  direction    text NOT NULL CHECK (direction IN ('in', 'out')),
  category     text NOT NULL,
  counterparty text,
  cost_class   text NOT NULL,
  row_hash     bytea NOT NULL,
  dup_idx      int NOT NULL DEFAULT 0 CHECK (dup_idx >= 0),
  UNIQUE (company_id, row_hash, dup_idx),
  CHECK (
    (direction = 'in'  AND cost_class IN ('revenue', 'other_income', 'financing')) OR
    (direction = 'out' AND cost_class IN ('cogs', 'opex', 'tax', 'capex', 'financing'))
  )
);
CREATE INDEX money_row_date_idx ON money_row (company_id, money_date);

-- ============ Показатели и аномалии ============

CREATE TABLE indicator_registry (
  key    text PRIMARY KEY CHECK (key ~ '^[a-z][a-z0-9_]{1,40}$'),
  module text NOT NULL CHECK (module IN ('finance', 'sales', 'customers', 'operations')),
  name_ru text NOT NULL,
  unit    text NOT NULL CHECK (unit IN ('money', 'pct', 'count', 'ratio', 'months')),
  better  text CHECK (better IN ('up', 'down')),  -- v1.2: хорошее направление; NULL = нейтрально
  formula_ru text NOT NULL
);

-- Показатели пересчитываются после каждой загрузки (производные данные)
CREATE TABLE indicator (
  company_id      uuid NOT NULL REFERENCES company (company_id) ON DELETE CASCADE,
  key             text NOT NULL REFERENCES indicator_registry (key),
  period          period_ym NOT NULL,
  value           numeric(20,4) NOT NULL,
  prev_value      numeric(20,4),
  change_abs      numeric(20,4),
  change_pct      numeric(14,4),
  yoy_value       numeric(20,4),
  yoy_change_pct  numeric(14,4),
  period_complete boolean NOT NULL DEFAULT true,  -- v1.1: false = неполный месяц
  computed_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (company_id, key, period)
);

CREATE TABLE anomaly (
  anomaly_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  company_id    uuid NOT NULL REFERENCES company (company_id) ON DELETE CASCADE,
  indicator_key text NOT NULL REFERENCES indicator_registry (key),
  period        period_ym NOT NULL,
  direction     text NOT NULL CHECK (direction IN ('up', 'down')),
  severity      text NOT NULL CHECK (severity IN ('low', 'medium', 'high')),
  expected_low  numeric(20,4) NOT NULL,
  expected_high numeric(20,4) NOT NULL,
  actual        numeric(20,4) NOT NULL,
  expected      numeric(20,4),  -- v1.1: центр ожидания
  detected_at   timestamptz NOT NULL DEFAULT now(),
  seen_at       timestamptz,
  UNIQUE (company_id, indicator_key, period),
  CHECK (expected_low <= expected_high)
);
CREATE INDEX anomaly_unseen_idx ON anomaly (company_id, detected_at DESC) WHERE seen_at IS NULL;

-- Прогнозы Ч7 (contracts/forecast.schema.json) — производные данные, заменяются при каждом пересчёте (v1.2.6).
CREATE TABLE forecast (
  company_id  uuid NOT NULL REFERENCES company (company_id) ON DELETE CASCADE,
  key         text NOT NULL REFERENCES indicator_registry (key),
  body        jsonb NOT NULL CHECK (jsonb_typeof(body) = 'object' AND body->>'key' = key),
  computed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (company_id, key)
);

-- ============ Диагностика ============
-- Крупные вложенные части контракта Diagnosis хранятся как JSONB и читаются целиком.

CREATE TABLE diagnosis (
  diagnosis_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  company_id           uuid NOT NULL REFERENCES company (company_id) ON DELETE CASCADE,
  problem_type         text NOT NULL CHECK (problem_type IN ('sales_drop', 'profit_drop', 'cash_gap', 'cost_growth')),
  period               period_ym NOT NULL,
  baseline_period      period_ym NOT NULL,
  baseline_kind        text NOT NULL CHECK (baseline_kind IN ('prev_period', 'same_period_last_year')),
  trigger              text NOT NULL CHECK (trigger IN ('auto', 'manual')),
  anomaly_id           uuid REFERENCES anomaly (anomaly_id) ON DELETE SET NULL,
  profile_version      int,  -- NULL: диагностика без профиля (для сравнения «с профилем и без»)
  headline             jsonb NOT NULL CHECK (jsonb_typeof(headline) = 'object'),
  decomposition        jsonb NOT NULL CHECK (jsonb_typeof(decomposition) = 'array'),
  decomposition_target numeric(20,4) NOT NULL,  -- v1.2: сумма факторов разложения (R4)
  hot_spots            jsonb NOT NULL CHECK (jsonb_typeof(hot_spots) = 'array'),
  hypotheses           jsonb NOT NULL CHECK (jsonb_typeof(hypotheses) = 'array'),
  data_quality         jsonb NOT NULL CHECK (jsonb_typeof(data_quality) = 'object'),
  assessment           jsonb CHECK (assessment IS NULL OR jsonb_typeof(assessment) = 'object'),  -- v1.1
  summary_ru           text,
  llm_used_fallback    boolean,
  llm_numbers_verified boolean,
  created_at           timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (company_id, profile_version) REFERENCES profile_version (company_id, version),
  CHECK (baseline_period < period),
  CHECK ((llm_used_fallback IS NULL) = (llm_numbers_verified IS NULL))
);
CREATE INDEX diagnosis_company_idx ON diagnosis (company_id, created_at DESC);

-- ============ Колесо баланса ============
-- preliminary: период NULL, строится только по анкете; full: период YYYY-MM.

CREATE TABLE wheel_snapshot (
  snapshot_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  company_id      uuid NOT NULL REFERENCES company (company_id) ON DELETE CASCADE,
  period          period_ym,
  kind            text NOT NULL CHECK (kind IN ('preliminary', 'full')),
  profile_version int NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (snapshot_id, kind),
  FOREIGN KEY (company_id, profile_version) REFERENCES profile_version (company_id, version),
  CHECK ((kind = 'preliminary') = (period IS NULL))
);
CREATE UNIQUE INDEX wheel_full_uq ON wheel_snapshot (company_id, period) WHERE kind = 'full';
CREATE UNIQUE INDEX wheel_prelim_uq ON wheel_snapshot (company_id) WHERE kind = 'preliminary';

-- Ровно девять осей на снимок проверяется в приложении и тестом склейки.
CREATE TABLE wheel_axis (
  snapshot_id   uuid NOT NULL,
  kind          text NOT NULL,
  block         osterwalder_block NOT NULL,
  score         numeric(4,2) CHECK (score BETWEEN 0 AND 10),
  source        text NOT NULL CHECK (source IN ('data', 'profile', 'both', 'none')),
  data_score    numeric(4,2) CHECK (data_score BETWEEN 0 AND 10),
  profile_score numeric(4,2) CHECK (profile_score BETWEEN 0 AND 10),
  drivers       jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(drivers) = 'array'),
  mismatch      jsonb CHECK (mismatch IS NULL OR jsonb_typeof(mismatch) = 'object'),
  none_reason_ru text CHECK (length(none_reason_ru) BETWEEN 1 AND 500),  -- v1.2.3: почему ось не оценена
  PRIMARY KEY (snapshot_id, block),
  FOREIGN KEY (snapshot_id, kind) REFERENCES wheel_snapshot (snapshot_id, kind) ON DELETE CASCADE,
  -- «недостаточно данных» вместо условного балла (FR-20); ось 7 по анкете не оценивается
  CHECK (
    (source = 'none'    AND score IS NULL AND data_score IS NULL AND profile_score IS NULL) OR
    (source = 'data'    AND score IS NOT NULL AND score = data_score AND profile_score IS NULL) OR
    (source = 'profile' AND score IS NOT NULL AND score = profile_score AND data_score IS NULL) OR
    (source = 'both'    AND score IS NOT NULL AND data_score IS NOT NULL AND profile_score IS NOT NULL)
  ),
  CHECK (block <> 'key_activities' OR (profile_score IS NULL AND source IN ('data', 'none'))),
  -- предварительное колесо: только по анкете (FR-21)
  CHECK (kind = 'full' OR source IN ('profile', 'none')),
  -- расхождение анкеты и данных возможно только когда есть оба источника (FR-19)
  CHECK (mismatch IS NULL OR source = 'both'),
  CHECK (none_reason_ru IS NULL OR source = 'none')  -- v1.2.3
);

CREATE TABLE triz_hypothesis (
  triz_id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  snapshot_id          uuid NOT NULL REFERENCES wheel_snapshot (snapshot_id) ON DELETE CASCADE,
  pair_code            text NOT NULL CHECK (pair_code ~ '^p_[a-z0-9_]+$'),
  axis_a               osterwalder_block NOT NULL,
  axis_b               osterwalder_block NOT NULL,
  contradiction_ru     text NOT NULL,
  principles           jsonb NOT NULL CHECK (jsonb_typeof(principles) = 'array'
                                             AND jsonb_array_length(principles) BETWEEN 1 AND 5),
  idea_ru              text NOT NULL,
  check_ru             text NOT NULL,
  confidence           text NOT NULL CHECK (confidence IN ('low', 'medium')),
  llm_used_fallback    boolean NOT NULL,  -- v1.2.6: NOT NULL, как в JSON-схеме
  llm_numbers_verified boolean NOT NULL,
  created_at           timestamptz NOT NULL DEFAULT now(),
  CHECK (axis_a <> axis_b)
);
CREATE INDEX triz_snapshot_idx ON triz_hypothesis (snapshot_id);

-- ============ Журнал обращений к языковой модели (без содержимого запросов) ============

CREATE TABLE llm_call_log (
  call_id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  company_id           uuid NOT NULL REFERENCES company (company_id) ON DELETE CASCADE,
  task                 text NOT NULL CHECK (task IN ('card', 'report', 'triz')),
  provider             text NOT NULL,
  used_fallback        boolean NOT NULL,
  numbers_verified     boolean NOT NULL,
  latency_ms           int CHECK (latency_ms >= 0),
  created_at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX llm_call_company_idx ON llm_call_log (company_id, created_at DESC);

-- ============ Реестр показателей (начальное наполнение) ============

INSERT INTO indicator_registry (key, module, name_ru, unit, better, formula_ru) VALUES
  ('revenue', 'finance', 'Выручка', 'money', 'up',
   'Σ SaleRow.amount за месяц (возвраты с минусом).'),
  ('cogs', 'finance', 'Себестоимость', 'money', 'down',
   'Σ quantity·unit_cost по SaleRow за месяц, если unit_cost заполнен у ≥ 95 % строк продаж компании; иначе Σ MoneyRow out с cost_class = cogs за месяц. Источник выбирается один раз на компанию по всей истории.'),
  ('gross_profit', 'finance', 'Валовая прибыль', 'money', 'up',
   'revenue − cogs.'),
  ('gross_margin_pct', 'finance', 'Валовая маржа', 'pct', 'up',
   'gross_profit / revenue × 100; при revenue ≤ 0 не рассчитывается.'),
  ('opex', 'finance', 'Операционные расходы', 'money', 'down',
   'Σ MoneyRow out с cost_class = opex за месяц.'),
  ('tax', 'finance', 'Налоги', 'money', NULL,
   'Σ MoneyRow out с cost_class = tax за месяц.'),
  ('profit', 'finance', 'Прибыль', 'money', 'up',
   'revenue − cogs − opex − tax; capex и financing не входят.'),
  ('profit_margin_pct', 'finance', 'Маржинальность прибыли', 'pct', 'up',
   'profit / revenue × 100; при revenue ≤ 0 не рассчитывается.'),
  ('cost_to_revenue_pct', 'finance', 'Расходы к выручке', 'pct', 'down',
   '(cogs + opex + tax) / revenue × 100; при revenue ≤ 0 не рассчитывается.'),
  ('fixed_cost_share_pct', 'finance', 'Доля постоянных расходов', 'pct', 'down',
   'Σ за месяц по постоянным статьям / Σ MoneyRow out классов cogs и opex за месяц × 100. Окно — 12 месяцев до месяца включительно, но не раньше первого месяца данных; нужно не меньше 6 месяцев; если в месяце нет платежей cogs и opex, не рассчитывается. Месяц без платежей по статье считается нулём. Статья (category классов cogs и opex) постоянная, если CV ≤ 0,10 или CV ≤ 0,30 и |r| с revenue < 0,5, где CV = σ (n − 1) / среднее; статья со средним ≤ 0 не постоянная; если r не определён, условие |r| < 0,5 считается выполненным.'),
  ('cash_in', 'finance', 'Поступления денег', 'money', 'up',
   'Σ MoneyRow in за месяц (все классы).'),
  ('cash_out', 'finance', 'Платежи', 'money', 'down',
   'Σ MoneyRow out за месяц (все классы, включая capex и financing).'),
  ('net_cash_flow', 'finance', 'Чистый денежный поток', 'money', 'up',
   'cash_in − cash_out.'),
  ('cash_balance', 'finance', 'Остаток денег на конец периода', 'money', 'up',
   'opening_balance + нарастающий итог (in − out) по MoneyRow с даты opening_balance_date, на конец месяца; без opening_balance не рассчитывается (R12).'),
  ('months_of_cash', 'finance', 'Запас денег в месяцах расходов', 'months', 'up',
   'cash_balance / среднее за 3 последних месяца (включая текущий; в первые 2 месяца данных — по имеющимся месяцам) значения cash_out без capex и financing, то есть Σ MoneyRow out классов cogs, opex, tax; при отрицательном остатке = 0; при нулевом среднем не рассчитывается.'),
  ('revenue_volatility_pct', 'finance', 'Волатильность выручки', 'pct', 'down',
   'σ (n − 1) / среднее revenue × 100 (коэффициент вариации) за 12 последних месяцев включая текущий, но не раньше первого месяца данных; нужно не меньше 6 месяцев; при среднем ≤ 0 не рассчитывается.'),
  ('units_sold', 'sales', 'Продано единиц', 'count', NULL,
   'Σ SaleRow.quantity за месяц (возвраты с минусом).'),
  ('sales_count', 'sales', 'Число продаж', 'count', 'up',
   'Число различных order_id за месяц, если order_id заполнен у ≥ 95 % строк продаж компании (строка без order_id считается отдельной продажей); иначе число строк SaleRow за месяц, включая возвраты.'),
  ('avg_check', 'sales', 'Средний чек', 'money', NULL,
   'revenue / sales_count; при sales_count = 0 не рассчитывается.'),
  ('top_product_share_pct', 'sales', 'Доля главного продукта в выручке', 'pct', NULL,
   'Выручка товара с наибольшей выручкой за месяц (не меньше 0) / revenue × 100; при revenue ≤ 0 не рассчитывается.'),
  ('top_channel_share_pct', 'sales', 'Доля главного канала в выручке', 'pct', NULL,
   'Выручка канала с наибольшей выручкой за месяц (не меньше 0) / revenue × 100; строки без channel в выбор не входят; если channel пуст у всех строк месяца или revenue ≤ 0, не рассчитывается.'),
  ('active_customers', 'customers', 'Активные клиенты', 'count', 'up',
   'Число различных непустых SaleRow.customer за месяц; не рассчитывается, если customer пуст во всех строках продаж компании.'),
  ('new_customers', 'customers', 'Новые клиенты', 'count', 'up',
   'Число клиентов, чья первая покупка (amount > 0) за всю историю пришлась на этот месяц; в первом месяце данных не рассчитывается; не рассчитывается, если customer пуст во всех строках продаж компании.'),
  ('churned_customers', 'customers', 'Ушедшие клиенты', 'count', 'down',
   'Число клиентов, ушедших в этом месяце: последняя покупка (amount > 0) была 3 месяца назад, а за 3 полных месяца после неё покупок нет; в первые 3 месяца данных не рассчитывается; не рассчитывается, если customer пуст во всех строках продаж компании.'),
  ('repeat_customer_share_pct', 'customers', 'Доля повторных клиентов', 'pct', 'up',
   'Доля активных клиентов месяца, покупавших (amount > 0) в каком-либо более раннем месяце, × 100; в первом месяце данных и при 0 активных клиентов не рассчитывается; не рассчитывается, если customer пуст во всех строках продаж компании.'),
  ('top_customer_share_pct', 'customers', 'Доля крупнейшего клиента в выручке', 'pct', NULL,
   'Выручка крупнейшего клиента за месяц (не меньше 0) / revenue × 100; строки без customer в выбор не входят, их выручка остаётся в revenue; при revenue ≤ 0 не рассчитывается; не рассчитывается, если customer пуст во всех строках продаж компании.'),
  ('top3_customer_share_pct', 'customers', 'Доля трёх крупнейших клиентов в выручке', 'pct', NULL,
   'Сумма выручки трёх крупнейших клиентов за месяц (каждая не меньше 0) / revenue × 100; строки без customer в выбор не входят, их выручка остаётся в revenue; при revenue ≤ 0 не рассчитывается; не рассчитывается, если customer пуст во всех строках продаж компании.'),
  ('top_supplier_share_pct', 'operations', 'Доля крупнейшего поставщика в закупках', 'pct', NULL,
   'Σ платежей крупнейшему контрагенту среди MoneyRow out с cost_class = cogs (платежи без counterparty в выбор не входят) / Σ всех MoneyRow out с cost_class = cogs за месяц, включая платежи без counterparty, × 100 (от платежей, не от себестоимости продаж); если counterparty пуст у всех таких платежей месяца, не рассчитывается.'),
  ('cogs_share_pct', 'operations', 'Доля себестоимости в выручке', 'pct', 'down',
   'cogs / revenue × 100; при revenue ≤ 0 не рассчитывается.');
