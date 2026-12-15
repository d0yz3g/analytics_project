-- Миграция схемы БД: контракты v1.0 → v1.1 (Часть Ч3). PostgreSQL 14+.
-- Для новой базы достаточно schema.sql v1.1; этот файл нужен для базы, созданной по v1.0.
BEGIN;

ALTER TABLE sale_row ADD COLUMN order_id varchar(100);
-- row_hash продаж по R11 v1.1 включает order_id (пустая строка, если нет): ключи строк v1.0 надо пересчитать
-- скриптом importer (tests/row_hash_ref.py) до первой загрузки по v1.1, иначе повторная загрузка задвоит продажи.

ALTER TABLE indicator_registry ADD COLUMN formula_ru text;
INSERT INTO indicator_registry (key, module, name_ru, unit) VALUES ('tax', 'finance', 'Налоги', 'money');
UPDATE indicator_registry SET name_ru = 'Число продаж' WHERE key = 'sales_count';
UPDATE indicator_registry SET formula_ru = 'Σ SaleRow.amount за месяц (возвраты с минусом).' WHERE key = 'revenue';
UPDATE indicator_registry SET formula_ru = 'Σ quantity·unit_cost по SaleRow за месяц, если unit_cost заполнен у ≥ 95 % строк продаж компании; иначе Σ MoneyRow out с cost_class = cogs за месяц. Источник выбирается один раз на компанию по всей истории.' WHERE key = 'cogs';
UPDATE indicator_registry SET formula_ru = 'revenue − cogs.' WHERE key = 'gross_profit';
UPDATE indicator_registry SET formula_ru = 'gross_profit / revenue × 100; при revenue ≤ 0 не рассчитывается.' WHERE key = 'gross_margin_pct';
UPDATE indicator_registry SET formula_ru = 'Σ MoneyRow out с cost_class = opex за месяц.' WHERE key = 'opex';
UPDATE indicator_registry SET formula_ru = 'Σ MoneyRow out с cost_class = tax за месяц.' WHERE key = 'tax';
UPDATE indicator_registry SET formula_ru = 'revenue − cogs − opex − tax; capex и financing не входят.' WHERE key = 'profit';
UPDATE indicator_registry SET formula_ru = 'profit / revenue × 100; при revenue ≤ 0 не рассчитывается.' WHERE key = 'profit_margin_pct';
UPDATE indicator_registry SET formula_ru = '(cogs + opex + tax) / revenue × 100; при revenue ≤ 0 не рассчитывается.' WHERE key = 'cost_to_revenue_pct';
UPDATE indicator_registry SET formula_ru = 'Σ за месяц по постоянным статьям / Σ MoneyRow out классов cogs и opex за месяц × 100. Статья (category классов cogs и opex) постоянная, если за 12 месяцев до месяца включительно CV её помесячных сумм ≤ 0,10 или CV ≤ 0,30 и |r| с revenue < 0,5; нужно не меньше 6 месяцев.' WHERE key = 'fixed_cost_share_pct';
UPDATE indicator_registry SET formula_ru = 'Σ MoneyRow in за месяц (все классы).' WHERE key = 'cash_in';
UPDATE indicator_registry SET formula_ru = 'Σ MoneyRow out за месяц (все классы, включая capex и financing).' WHERE key = 'cash_out';
UPDATE indicator_registry SET formula_ru = 'cash_in − cash_out.' WHERE key = 'net_cash_flow';
UPDATE indicator_registry SET formula_ru = 'opening_balance + нарастающий итог (in − out) по MoneyRow с даты opening_balance_date, на конец месяца; без opening_balance не рассчитывается (R12).' WHERE key = 'cash_balance';
UPDATE indicator_registry SET formula_ru = 'cash_balance / среднее за 3 последних месяца (включая текущий) значения cash_out без capex и financing, то есть Σ MoneyRow out классов cogs, opex, tax; при отрицательном остатке = 0; при нулевом среднем не рассчитывается.' WHERE key = 'months_of_cash';
UPDATE indicator_registry SET formula_ru = 'Стандартное отклонение (n − 1) / среднее revenue за 12 последних месяцев включая текущий × 100 (коэффициент вариации); нужно не меньше 6 месяцев.' WHERE key = 'revenue_volatility_pct';
UPDATE indicator_registry SET formula_ru = 'Σ SaleRow.quantity за месяц (возвраты с минусом).' WHERE key = 'units_sold';
UPDATE indicator_registry SET formula_ru = 'Число различных order_id за месяц, если order_id заполнен у ≥ 95 % строк продаж компании (строка без order_id считается отдельной продажей); иначе число строк SaleRow за месяц, включая возвраты.' WHERE key = 'sales_count';
UPDATE indicator_registry SET formula_ru = 'revenue / sales_count; при sales_count = 0 не рассчитывается.' WHERE key = 'avg_check';
UPDATE indicator_registry SET formula_ru = 'Выручка товара с наибольшей выручкой за месяц (не меньше 0) / revenue × 100.' WHERE key = 'top_product_share_pct';
UPDATE indicator_registry SET formula_ru = 'Выручка канала с наибольшей выручкой за месяц (не меньше 0) / revenue × 100; строки без channel в выбор не входят; если channel пуст у всех строк месяца, не рассчитывается.' WHERE key = 'top_channel_share_pct';
UPDATE indicator_registry SET formula_ru = 'Число различных непустых SaleRow.customer за месяц.' WHERE key = 'active_customers';
UPDATE indicator_registry SET formula_ru = 'Число клиентов, чья первая покупка (amount > 0) за всю историю пришлась на этот месяц; в первом месяце данных не рассчитывается.' WHERE key = 'new_customers';
UPDATE indicator_registry SET formula_ru = 'Число клиентов, ушедших в этом месяце: последняя покупка (amount > 0) была 3 месяца назад, а за 3 полных месяца после неё покупок нет; в первые 3 месяца данных не рассчитывается.' WHERE key = 'churned_customers';
UPDATE indicator_registry SET formula_ru = 'Доля активных клиентов месяца, покупавших (amount > 0) в каком-либо более раннем месяце, × 100; в первом месяце данных не рассчитывается.' WHERE key = 'repeat_customer_share_pct';
UPDATE indicator_registry SET formula_ru = 'Выручка крупнейшего клиента за месяц (не меньше 0) / revenue × 100; без customer не рассчитывается.' WHERE key = 'top_customer_share_pct';
UPDATE indicator_registry SET formula_ru = 'Сумма выручки трёх крупнейших клиентов за месяц (каждая не меньше 0) / revenue × 100; без customer не рассчитывается.' WHERE key = 'top3_customer_share_pct';
UPDATE indicator_registry SET formula_ru = 'Σ платежей крупнейшему контрагенту среди MoneyRow out с cost_class = cogs / Σ MoneyRow out с cost_class = cogs × 100 за месяц (от платежей, не от себестоимости продаж); без counterparty не рассчитывается.' WHERE key = 'top_supplier_share_pct';
UPDATE indicator_registry SET formula_ru = 'cogs / revenue × 100; при revenue ≤ 0 не рассчитывается.' WHERE key = 'cogs_share_pct';
ALTER TABLE indicator_registry ALTER COLUMN formula_ru SET NOT NULL;

ALTER TABLE indicator ADD COLUMN period_complete boolean NOT NULL DEFAULT true;
ALTER TABLE anomaly ADD COLUMN expected numeric(20,4);
ALTER TABLE diagnosis ADD COLUMN assessment jsonb CHECK (assessment IS NULL OR jsonb_typeof(assessment) = 'object');

ALTER TABLE upload ADD COLUMN summary_ru text;
ALTER TABLE upload ADD COLUMN exact_duplicate_rows int CHECK (exact_duplicate_rows >= 0);
ALTER TABLE upload ADD COLUMN unmapped_categories jsonb CHECK (unmapped_categories IS NULL OR jsonb_typeof(unmapped_categories) = 'array');
-- Показатели пересчитать после миграции: изменились формулы cogs, profit, cost_to_revenue_pct, months_of_cash,
-- sales_count, avg_check, top_supplier_share_pct и active_customers.

COMMIT;
