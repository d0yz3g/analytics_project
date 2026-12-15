"""Схема БД контрактов v1.2.5 (Ч3): contracts/schema.sql как есть.

Файл выполняется целиком одной командой (простой протокол psycopg 3 без параметров): разбивать по «;»
нельзя — в formula_ru реестра показателей есть «;». Копия лежит в migrations/sql/schema_v1_2_5.sql
и проверяется тестом на побайтное совпадение с contracts/schema.sql; при выпуске v1.2.6 тест упадёт —
это сигнал добавить миграцию по contracts/migrations/.

Revision ID: 0001_schema_v1_2_5
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from alembic import op

revision = "0001_schema_v1_2_5"
down_revision = None
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parents[1] / "sql" / "schema_v1_2_5.sql"
SHA256 = "3cb65eea089d8d8acb4d1fd9d11a27313d25168c9ac840ee0af12279e9aa2804"

TABLES = ["llm_call_log", "triz_hypothesis", "wheel_axis", "wheel_snapshot", "diagnosis", "anomaly", "indicator",
          "indicator_registry", "money_row", "sale_row", "category_map", "upload", "profile_version", "company",
          "app_user"]


def upgrade() -> None:
    raw = SQL.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise RuntimeError(f"{SQL.name}: содержимое не совпадает с schema.sql v1.2.5")
    # gen_random_uuid() встроена в PostgreSQL 13+; расширений схема не требует (pgcrypto не ставим)
    # Курсор DBAPI без параметров: psycopg 3 не разбирает «%» в тексте (в formula_ru есть «95 %»).
    cur = op.get_bind().connection.dbapi_connection.cursor()
    try:
        cur.execute(raw.decode("utf-8"))
    finally:
        cur.close()


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS v_current_profile")
    for t in TABLES:
        op.execute(f"DROP TABLE IF EXISTS {t} CASCADE")
    for d in ("osterwalder_block", "money_amount", "currency_code", "period_ym"):
        op.execute(f"DROP DOMAIN IF EXISTS {d}")
