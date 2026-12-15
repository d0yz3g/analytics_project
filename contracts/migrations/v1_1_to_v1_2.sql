-- Миграция схемы БД: контракты v1.1 → v1.2 (Часть Ч3). PostgreSQL 14+.
BEGIN;

ALTER TABLE indicator_registry ADD COLUMN better text CHECK (better IN ('up', 'down'));
UPDATE indicator_registry SET better = 'up' WHERE key = 'revenue';
UPDATE indicator_registry SET better = 'down' WHERE key = 'cogs';
UPDATE indicator_registry SET better = 'up' WHERE key = 'gross_profit';
UPDATE indicator_registry SET better = 'up' WHERE key = 'gross_margin_pct';
UPDATE indicator_registry SET better = 'down' WHERE key = 'opex';
UPDATE indicator_registry SET better = 'up' WHERE key = 'profit';
UPDATE indicator_registry SET better = 'up' WHERE key = 'profit_margin_pct';
UPDATE indicator_registry SET better = 'down' WHERE key = 'cost_to_revenue_pct';
UPDATE indicator_registry SET better = 'down' WHERE key = 'fixed_cost_share_pct';
UPDATE indicator_registry SET better = 'up' WHERE key = 'cash_in';
UPDATE indicator_registry SET better = 'down' WHERE key = 'cash_out';
UPDATE indicator_registry SET better = 'up' WHERE key = 'net_cash_flow';
UPDATE indicator_registry SET better = 'up' WHERE key = 'cash_balance';
UPDATE indicator_registry SET better = 'up' WHERE key = 'months_of_cash';
UPDATE indicator_registry SET better = 'down' WHERE key = 'revenue_volatility_pct';
UPDATE indicator_registry SET better = 'up' WHERE key = 'sales_count';
UPDATE indicator_registry SET better = 'up' WHERE key = 'active_customers';
UPDATE indicator_registry SET better = 'up' WHERE key = 'new_customers';
UPDATE indicator_registry SET better = 'down' WHERE key = 'churned_customers';
UPDATE indicator_registry SET better = 'up' WHERE key = 'repeat_customer_share_pct';
UPDATE indicator_registry SET better = 'down' WHERE key = 'cogs_share_pct';
-- Остальные ключи: better = NULL (нейтрально).

ALTER TABLE diagnosis ADD COLUMN decomposition_target numeric(20,4);
-- По R4 сумма факторов равна decomposition_target, поэтому для сохранённых диагностик она восстанавливается из decomposition;
-- при пустом разложении берётся headline.change_abs.
UPDATE diagnosis d SET decomposition_target = COALESCE(
  (SELECT sum((x->>'contribution_abs')::numeric) FROM jsonb_array_elements(d.decomposition) x),
  (d.headline->>'change_abs')::numeric);
ALTER TABLE diagnosis ALTER COLUMN decomposition_target SET NOT NULL;
-- assessment.expected.scale (v1.2) хранится внутри JSONB и в БД не проверяется: диагностики v1.1 без scale
-- пересчитать модулем diagnosis, если их нужно отдавать по API v1.2.

COMMIT;
