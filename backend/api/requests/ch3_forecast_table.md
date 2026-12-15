# Запрос Ч12 → Ч3: таблица forecast в schema.sql v1.2.6

Основание: решение координатора 2026-12-12 (ответ на блок 1 Ч12, п. 2) — прогнозы Ч7 хранить.
Сейчас таблица создаётся миграцией Ч12 `backend/migrations/versions/0002_forecast.py`.

```sql
-- Прогнозы Ч7 (contracts/forecast.schema.json) — производные данные, заменяются при каждом пересчёте.
CREATE TABLE forecast (
  company_id  uuid NOT NULL REFERENCES company (company_id) ON DELETE CASCADE,
  key         text NOT NULL REFERENCES indicator_registry (key),
  body        jsonb NOT NULL CHECK (jsonb_typeof(body) = 'object' AND body->>'key' = key),
  computed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (company_id, key)
);
```

Что просим:
1. Добавить таблицу в `schema.sql` v1.2.6 и в `er.mmd`; миграция `migrations/v1_2_5_to_v1_2_6.sql` — этот же `CREATE TABLE`.
2. В тест сверки схем — проверку, что `body` проходит `forecast.schema.json` (по желанию).

Совместимость: ничего не ломает. После выпуска v1.2.6 Ч12 добавит миграцию 0003 «schema v1.2.6» с проверкой,
что таблица уже есть (0002 её создал), и обновит снимок `migrations/sql/`.

Также в v1.2.6 (по ответу координатора, п. 6): в раздел 11 паспорта — «details.field без индексов массива».
