"""Таблицы БД для SQLAlchemy 2 (Core). Источник схемы — contracts/schema.sql v1.2.5 (миграция 0001)
и дополнения Ч12 (миграция 0002: forecast). Здесь только описание столбцов для запросов:
таблицы создаёт Alembic, не metadata.create_all. Тест test_db_schema.py сверяет описание с базой.
"""
from __future__ import annotations

from sqlalchemy import (BigInteger, text, Boolean, Column, Date, DateTime, ForeignKey, Integer, MetaData, Numeric,
                        String, Table, Text)
from sqlalchemy.dialects.postgresql import BYTEA, JSONB, UUID

metadata = MetaData()

PERIOD = String(7)   # домен period_ym (char(7))
MONEY = Numeric(18, 2)
IND = Numeric(20, 4)
PCT = Numeric(14, 4)
TS = DateTime(timezone=True)
# None в Python = SQL NULL (а не JSON null): проверки jsonb_typeof в schema.sql допускают только NULL.
JSON = JSONB(none_as_null=True)

app_user = Table(
    "app_user", metadata,
    Column("user_id", UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()")),
    Column("email", Text, nullable=False),
    Column("password_hash", Text, nullable=False),
    Column("created_at", TS, nullable=False, server_default=text("now()")),
)

company = Table(
    "company", metadata,
    Column("company_id", UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()")),
    Column("owner_user_id", UUID(as_uuid=False), ForeignKey("app_user.user_id"), nullable=False),
    Column("name", Text, nullable=False),
    Column("industry", Text, nullable=False),
    Column("currency", Text, nullable=False),
    Column("timezone", Text, nullable=False),
    Column("opening_balance", MONEY),
    Column("opening_balance_date", Date),
    Column("created_at", TS, nullable=False, server_default=text("now()")),
)

profile_version = Table(
    "profile_version", metadata,
    Column("company_id", UUID(as_uuid=False), ForeignKey("company.company_id"), primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("answers", JSON, nullable=False),
    Column("card_text", String(800), nullable=False),
    Column("card_source", Text, nullable=False),
    Column("created_at", TS, nullable=False, server_default=text("now()")),
)

upload = Table(
    "upload", metadata,
    Column("upload_id", UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()")),
    Column("company_id", UUID(as_uuid=False), ForeignKey("company.company_id"), nullable=False),
    Column("kind", Text),
    Column("filename", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("column_mapping", JSON),
    Column("rows_total", Integer, nullable=False),
    Column("rows_loaded", Integer, nullable=False),
    Column("rows_dropped", Integer, nullable=False),
    Column("issues", JSON, nullable=False),
    Column("period_from", PERIOD),
    Column("period_to", PERIOD),
    Column("summary_ru", Text),
    Column("exact_duplicate_rows", Integer),
    Column("unmapped_categories", JSON),
    Column("created_at", TS, nullable=False, server_default=text("now()")),
    Column("finished_at", TS),
)

category_map = Table(
    "category_map", metadata,
    Column("company_id", UUID(as_uuid=False), ForeignKey("company.company_id"), primary_key=True),
    Column("direction", Text, primary_key=True),
    Column("category", Text, primary_key=True),
    Column("cost_class", Text, nullable=False),
)

sale_row = Table(
    "sale_row", metadata,
    Column("row_id", BigInteger, primary_key=True),
    Column("company_id", UUID(as_uuid=False), ForeignKey("company.company_id"), nullable=False),
    Column("upload_id", UUID(as_uuid=False), ForeignKey("upload.upload_id"), nullable=False),
    Column("sale_date", Date, nullable=False),
    Column("product", Text, nullable=False),
    Column("quantity", Numeric(18, 3), nullable=False),
    Column("amount", MONEY, nullable=False),
    Column("customer", Text),
    Column("channel", Text),
    Column("unit_cost", MONEY),
    Column("order_id", String(100)),
    Column("row_hash", BYTEA, nullable=False),
    Column("dup_idx", Integer, nullable=False),
)

money_row = Table(
    "money_row", metadata,
    Column("row_id", BigInteger, primary_key=True),
    Column("company_id", UUID(as_uuid=False), ForeignKey("company.company_id"), nullable=False),
    Column("upload_id", UUID(as_uuid=False), ForeignKey("upload.upload_id"), nullable=False),
    Column("money_date", Date, nullable=False),
    Column("amount", MONEY, nullable=False),
    Column("direction", Text, nullable=False),
    Column("category", Text, nullable=False),
    Column("counterparty", Text),
    Column("cost_class", Text, nullable=False),
    Column("row_hash", BYTEA, nullable=False),
    Column("dup_idx", Integer, nullable=False),
)

indicator_registry = Table(
    "indicator_registry", metadata,
    Column("key", Text, primary_key=True),
    Column("module", Text, nullable=False),
    Column("name_ru", Text, nullable=False),
    Column("unit", Text, nullable=False),
    Column("better", Text),
    Column("formula_ru", Text, nullable=False),
)

indicator = Table(
    "indicator", metadata,
    Column("company_id", UUID(as_uuid=False), ForeignKey("company.company_id"), primary_key=True),
    Column("key", Text, ForeignKey("indicator_registry.key"), primary_key=True),
    Column("period", PERIOD, primary_key=True),
    Column("value", IND, nullable=False),
    Column("prev_value", IND),
    Column("change_abs", IND),
    Column("change_pct", PCT),
    Column("yoy_value", IND),
    Column("yoy_change_pct", PCT),
    Column("period_complete", Boolean, nullable=False),
    Column("computed_at", TS, nullable=False, server_default=text("now()")),
)

anomaly = Table(
    "anomaly", metadata,
    Column("anomaly_id", UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()")),
    Column("company_id", UUID(as_uuid=False), ForeignKey("company.company_id"), nullable=False),
    Column("indicator_key", Text, ForeignKey("indicator_registry.key"), nullable=False),
    Column("period", PERIOD, nullable=False),
    Column("direction", Text, nullable=False),
    Column("severity", Text, nullable=False),
    Column("expected_low", IND, nullable=False),
    Column("expected_high", IND, nullable=False),
    Column("actual", IND, nullable=False),
    Column("expected", IND),
    Column("detected_at", TS, nullable=False, server_default=text("now()")),
    Column("seen_at", TS),
)

diagnosis = Table(
    "diagnosis", metadata,
    Column("diagnosis_id", UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()")),
    Column("company_id", UUID(as_uuid=False), ForeignKey("company.company_id"), nullable=False),
    Column("problem_type", Text, nullable=False),
    Column("period", PERIOD, nullable=False),
    Column("baseline_period", PERIOD, nullable=False),
    Column("baseline_kind", Text, nullable=False),
    Column("trigger", Text, nullable=False),
    Column("anomaly_id", UUID(as_uuid=False), ForeignKey("anomaly.anomaly_id")),
    Column("profile_version", Integer),
    Column("headline", JSON, nullable=False),
    Column("decomposition", JSON, nullable=False),
    Column("decomposition_target", IND, nullable=False),
    Column("hot_spots", JSON, nullable=False),
    Column("hypotheses", JSON, nullable=False),
    Column("data_quality", JSON, nullable=False),
    Column("assessment", JSON),
    Column("summary_ru", Text),
    Column("llm_used_fallback", Boolean),
    Column("llm_numbers_verified", Boolean),
    Column("created_at", TS, nullable=False, server_default=text("now()")),
)

wheel_snapshot = Table(
    "wheel_snapshot", metadata,
    Column("snapshot_id", UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()")),
    Column("company_id", UUID(as_uuid=False), ForeignKey("company.company_id"), nullable=False),
    Column("period", PERIOD),
    Column("kind", Text, nullable=False),
    Column("profile_version", Integer, nullable=False),
    Column("created_at", TS, nullable=False, server_default=text("now()")),
)

wheel_axis = Table(
    "wheel_axis", metadata,
    Column("snapshot_id", UUID(as_uuid=False), primary_key=True),
    Column("kind", Text, nullable=False),
    Column("block", Text, primary_key=True),
    Column("score", Numeric(4, 2)),
    Column("source", Text, nullable=False),
    Column("data_score", Numeric(4, 2)),
    Column("profile_score", Numeric(4, 2)),
    Column("drivers", JSON, nullable=False),
    Column("mismatch", JSON),
    Column("none_reason_ru", Text),
)

triz_hypothesis = Table(
    "triz_hypothesis", metadata,
    Column("triz_id", UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()")),
    Column("snapshot_id", UUID(as_uuid=False), ForeignKey("wheel_snapshot.snapshot_id"), nullable=False),
    Column("pair_code", Text, nullable=False),
    Column("axis_a", Text, nullable=False),
    Column("axis_b", Text, nullable=False),
    Column("contradiction_ru", Text, nullable=False),
    Column("principles", JSON, nullable=False),
    Column("idea_ru", Text, nullable=False),
    Column("check_ru", Text, nullable=False),
    Column("confidence", Text, nullable=False),
    Column("llm_used_fallback", Boolean, nullable=False),
    Column("llm_numbers_verified", Boolean, nullable=False),
    Column("created_at", TS, nullable=False, server_default=text("now()")),
)

llm_call_log = Table(
    "llm_call_log", metadata,
    Column("call_id", UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()")),
    Column("company_id", UUID(as_uuid=False), ForeignKey("company.company_id"), nullable=False),
    Column("task", Text, nullable=False),
    Column("provider", Text, nullable=False),
    Column("used_fallback", Boolean, nullable=False),
    Column("numbers_verified", Boolean, nullable=False),
    Column("latency_ms", Integer),
    Column("created_at", TS, nullable=False, server_default=text("now()")),
)

# ---- forecast: миграция Ч12 0002, в контрактах с v1.2.6 ----
forecast = Table(
    "forecast", metadata,
    Column("company_id", UUID(as_uuid=False), ForeignKey("company.company_id"), primary_key=True),
    Column("key", Text, ForeignKey("indicator_registry.key"), primary_key=True),
    Column("body", JSON, nullable=False),
    Column("computed_at", TS, nullable=False, server_default=text("now()")),
)
