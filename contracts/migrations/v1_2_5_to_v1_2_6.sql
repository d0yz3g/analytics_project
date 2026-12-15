-- Миграция схемы БД: контракты v1.2.5 → v1.2.6 (Часть Ч3). PostgreSQL 14+.
-- Если таблица forecast уже создана миграцией Ч12 (0002_forecast) с тем же определением, пропустите оператор CREATE TABLE.
BEGIN;

-- Прогнозы Ч7 (contracts/forecast.schema.json) — производные данные, заменяются при каждом пересчёте.
CREATE TABLE forecast (
  company_id  uuid NOT NULL REFERENCES company (company_id) ON DELETE CASCADE,
  key         text NOT NULL REFERENCES indicator_registry (key),
  body        jsonb NOT NULL CHECK (jsonb_typeof(body) = 'object' AND body->>'key' = key),
  computed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (company_id, key)
);

-- triz_hypothesis: признаки ИИ обязательны, как в JSON-схеме (данных ещё нет; строки с NULL остановят миграцию).
ALTER TABLE triz_hypothesis DROP CONSTRAINT triz_hypothesis_check1;
ALTER TABLE triz_hypothesis ALTER COLUMN llm_used_fallback SET NOT NULL;
ALTER TABLE triz_hypothesis ALTER COLUMN llm_numbers_verified SET NOT NULL;

COMMIT;
