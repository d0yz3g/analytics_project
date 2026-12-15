"""Схема контрактов v1.2.6 (Ч3, паспорт v1.2.6 от 2026-12-13) поверх v1.2.5.

Изменения v1.2.6 в БД:
* таблица forecast — уже создана миграцией Ч12 0002 (тот же DDL; при наличии пропускается, как сказано
  в шапке contracts/migrations/v1_2_5_to_v1_2_6.sql);
* triz_hypothesis.llm_used_fallback и llm_numbers_verified — NOT NULL (TrizHypothesis: оба обязательны).

* ограничение triz_hypothesis_check1 ((llm_used_fallback IS NULL) = (llm_numbers_verified IS NULL)) удалено.
Повторяет contracts/migrations/v1_2_5_to_v1_2_6.sql (сверено); снимок — migrations/sql/schema_v1_2_6.sql.
Тест test_db_schema.py сравнивает pg_dump -s базы после миграций с базой из contracts/schema.sql.

Revision ID: 0003_schema_v1_2_6
"""
from __future__ import annotations

from alembic import op

revision = "0003_schema_v1_2_6"
down_revision = "0002_forecast"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE IF NOT EXISTS forecast (
  company_id  uuid NOT NULL REFERENCES company (company_id) ON DELETE CASCADE,
  key         text NOT NULL REFERENCES indicator_registry (key),
  body        jsonb NOT NULL CHECK (jsonb_typeof(body) = 'object' AND body->>'key' = key),
  computed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (company_id, key)
)""")
    # строки без отметки (до v1.2.6 их не было в рабочих базах) считаются шаблоном
    op.execute("UPDATE triz_hypothesis SET llm_used_fallback = true, llm_numbers_verified = true "
               "WHERE llm_used_fallback IS NULL OR llm_numbers_verified IS NULL")
    op.execute("ALTER TABLE triz_hypothesis DROP CONSTRAINT IF EXISTS triz_hypothesis_check1")
    op.execute("ALTER TABLE triz_hypothesis ALTER COLUMN llm_used_fallback SET NOT NULL")
    op.execute("ALTER TABLE triz_hypothesis ALTER COLUMN llm_numbers_verified SET NOT NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE triz_hypothesis ALTER COLUMN llm_used_fallback DROP NOT NULL")
    op.execute("ALTER TABLE triz_hypothesis ALTER COLUMN llm_numbers_verified DROP NOT NULL")
    op.execute("ALTER TABLE triz_hypothesis ADD CONSTRAINT triz_hypothesis_check1 "
               "CHECK ((llm_used_fallback IS NULL) = (llm_numbers_verified IS NULL))")
