"""Дополнение Ч12: таблица forecast — прогнозы Ч7 считаются при пересчёте и хранятся
(решение координатора 2026-12-12; запрос к Ч3 — войдёт в schema.sql v1.2.6).

body — документ Forecast (contracts/forecast.schema.json) как есть; данные производные,
заменяются целиком при каждом пересчёте компании.

Revision ID: 0002_forecast
"""
from __future__ import annotations

from alembic import op

revision = "0002_forecast"
down_revision = "0001_schema_v1_2_5"
branch_labels = None
depends_on = None

DDL = """
CREATE TABLE forecast (
  company_id  uuid NOT NULL REFERENCES company (company_id) ON DELETE CASCADE,
  key         text NOT NULL REFERENCES indicator_registry (key),
  body        jsonb NOT NULL CHECK (jsonb_typeof(body) = 'object' AND body->>'key' = key),
  computed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (company_id, key)
);
"""


def upgrade() -> None:
    op.execute(DDL)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS forecast")
