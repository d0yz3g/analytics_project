-- Миграция схемы БД: контракты v1.2.2 → v1.2.3 (Часть Ч3). PostgreSQL 14+.
-- Перед запуском: в company не должно быть name длиннее 80 и industry длиннее 40 знаков,
-- иначе ADD CONSTRAINT остановит миграцию (проверка: SELECT company_id FROM company WHERE length(name) > 80 OR length(industry) > 40).
BEGIN;

ALTER TABLE company DROP CONSTRAINT company_name_check;
ALTER TABLE company DROP CONSTRAINT company_industry_check;
ALTER TABLE company ADD CONSTRAINT company_name_check CHECK (length(name) BETWEEN 1 AND 80);
ALTER TABLE company ADD CONSTRAINT company_industry_check CHECK (length(industry) BETWEEN 1 AND 40);

ALTER TABLE upload ALTER COLUMN kind DROP NOT NULL;
ALTER TABLE upload ADD CONSTRAINT upload_check1 CHECK (kind IS NOT NULL OR status = 'failed');

ALTER TABLE wheel_axis ADD COLUMN none_reason_ru text CHECK (length(none_reason_ru) BETWEEN 1 AND 500);
ALTER TABLE wheel_axis ADD CONSTRAINT wheel_axis_check4 CHECK (none_reason_ru IS NULL OR source = 'none');

-- Формулы реестра (уточнения Ч4).
UPDATE indicator_registry SET formula_ru = 'Σ за месяц по постоянным статьям / Σ MoneyRow out классов cogs и opex за месяц × 100. Окно — 12 месяцев до месяца включительно, но не раньше первого месяца данных; нужно не меньше 6 месяцев. Месяц без платежей по статье считается нулём. Статья (category классов cogs и opex) постоянная, если CV ≤ 0,10 или CV ≤ 0,30 и |r| с revenue < 0,5, где CV = σ (n − 1) / среднее; статья со средним ≤ 0 не постоянная; если r не определён, условие |r| < 0,5 считается выполненным.' WHERE key = 'fixed_cost_share_pct';
UPDATE indicator_registry SET formula_ru = 'cash_balance / среднее за 3 последних месяца (включая текущий; в первые 2 месяца данных — по имеющимся месяцам) значения cash_out без capex и financing, то есть Σ MoneyRow out классов cogs, opex, tax; при отрицательном остатке = 0; при нулевом среднем не рассчитывается.' WHERE key = 'months_of_cash';
UPDATE indicator_registry SET formula_ru = 'σ (n − 1) / среднее revenue × 100 (коэффициент вариации) за 12 последних месяцев включая текущий, но не раньше первого месяца данных; нужно не меньше 6 месяцев; при среднем ≤ 0 не рассчитывается.' WHERE key = 'revenue_volatility_pct';
UPDATE indicator_registry SET formula_ru = 'Выручка товара с наибольшей выручкой за месяц (не меньше 0) / revenue × 100; при revenue ≤ 0 не рассчитывается.' WHERE key = 'top_product_share_pct';
UPDATE indicator_registry SET formula_ru = 'Выручка канала с наибольшей выручкой за месяц (не меньше 0) / revenue × 100; строки без channel в выбор не входят; если channel пуст у всех строк месяца или revenue ≤ 0, не рассчитывается.' WHERE key = 'top_channel_share_pct';
UPDATE indicator_registry SET formula_ru = 'Число различных непустых SaleRow.customer за месяц; не рассчитывается, если customer пуст во всех строках продаж компании.' WHERE key = 'active_customers';
UPDATE indicator_registry SET formula_ru = 'Число клиентов, чья первая покупка (amount > 0) за всю историю пришлась на этот месяц; в первом месяце данных не рассчитывается; не рассчитывается, если customer пуст во всех строках продаж компании.' WHERE key = 'new_customers';
UPDATE indicator_registry SET formula_ru = 'Число клиентов, ушедших в этом месяце: последняя покупка (amount > 0) была 3 месяца назад, а за 3 полных месяца после неё покупок нет; в первые 3 месяца данных не рассчитывается; не рассчитывается, если customer пуст во всех строках продаж компании.' WHERE key = 'churned_customers';
UPDATE indicator_registry SET formula_ru = 'Доля активных клиентов месяца, покупавших (amount > 0) в каком-либо более раннем месяце, × 100; в первом месяце данных не рассчитывается; не рассчитывается, если customer пуст во всех строках продаж компании.' WHERE key = 'repeat_customer_share_pct';
UPDATE indicator_registry SET formula_ru = 'Выручка крупнейшего клиента за месяц (не меньше 0) / revenue × 100; при revenue ≤ 0 не рассчитывается; не рассчитывается, если customer пуст во всех строках продаж компании.' WHERE key = 'top_customer_share_pct';
UPDATE indicator_registry SET formula_ru = 'Сумма выручки трёх крупнейших клиентов за месяц (каждая не меньше 0) / revenue × 100; при revenue ≤ 0 не рассчитывается; не рассчитывается, если customer пуст во всех строках продаж компании.' WHERE key = 'top3_customer_share_pct';
UPDATE indicator_registry SET formula_ru = 'Σ платежей крупнейшему контрагенту среди MoneyRow out с cost_class = cogs (платежи без counterparty в выбор не входят) / Σ всех MoneyRow out с cost_class = cogs за месяц, включая платежи без counterparty, × 100 (от платежей, не от себестоимости продаж); если counterparty пуст у всех таких платежей месяца, не рассчитывается.' WHERE key = 'top_supplier_share_pct';

COMMIT;
