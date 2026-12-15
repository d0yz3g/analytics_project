"""Блок 2: схема БД = contracts/schema.sql v1.2.5 + дополнения Ч12; миграции туда и обратно."""
from __future__ import annotations

import hashlib

from sqlalchemy import create_engine, inspect, text

from backend.api.db import models as m

from .conftest import ROOT, create_database, drop_database, migrate

SNAPSHOT = ROOT / "backend" / "migrations" / "sql" / "schema_v1_2_5.sql"


def test_snapshot_0001_intact():
    from importlib import import_module
    mig = import_module("backend.migrations.versions.0001_schema_v1_2_5")
    assert hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest() == mig.SHA256


def test_contracts_schema_sql_has_snapshot_and_migration():
    """contracts/schema.sql совпадает с одним из снимков migrations/sql/schema_v*.sql, у которого есть миграция.
    Новый выпуск Ч3 без снимка и миграции Ч12 — тест падает."""
    cur = (ROOT / "contracts" / "schema.sql").read_bytes()
    snaps = {p.stem.replace("schema_", ""): p.read_bytes() for p in SNAPSHOT.parent.glob("schema_v*.sql")}
    match = [v for v, b in snaps.items() if b == cur]
    assert match, "contracts/schema.sql новой версии: добавьте снимок в migrations/sql/ и миграцию"
    versions = {p.name for p in (ROOT / "backend" / "migrations" / "versions").glob("0*.py")}
    assert any(match[0] in v for v in versions), match


def test_models_match_database(engine):
    insp = inspect(engine)
    db_tables = set(insp.get_table_names()) - {"alembic_version"}
    assert db_tables == set(m.metadata.tables)
    for name, t in m.metadata.tables.items():
        cols = {c["name"]: c for c in insp.get_columns(name)}
        assert set(cols) == {c.name for c in t.columns}, name
        for c in t.columns:
            assert cols[c.name]["nullable"] == c.nullable or c.primary_key, (name, c.name)
        pk = set(insp.get_pk_constraint(name)["constrained_columns"])
        assert pk == {c.name for c in t.primary_key.columns}, name


def test_registry_seeded_and_dedup_key(engine):
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM indicator_registry")).scalar_one() == 29
        uq = [u["column_names"] for u in inspect(engine).get_unique_constraints("sale_row")]
        assert ["company_id", "row_hash", "dup_idx"] in uq


def test_migrations_downgrade_and_upgrade_again():
    url = create_database()
    try:
        migrate(url)
        e0 = create_engine(url)
        cols = {c["name"]: c for c in inspect(e0).get_columns("triz_hypothesis")}
        assert cols["llm_used_fallback"]["nullable"] is False                       # 0003: v1.2.6
        e0.dispose()
        migrate(url, "0001_schema_v1_2_5", down=True)
        e = create_engine(url)
        assert "forecast" not in inspect(e).get_table_names()
        migrate(url, "base", down=True)
        assert set(inspect(e).get_table_names()) <= {"alembic_version"}
        migrate(url)
        assert "forecast" in inspect(e).get_table_names()
        e.dispose()
    finally:
        drop_database(url)


# ---------------------------------------------------------------- pg_dump: миграции = contracts/schema.sql

def _pg_dump() -> str | None:
    import os
    import shutil
    for cand in (os.environ.get("PG_DUMP"), shutil.which("pg_dump"), "/usr/lib/postgresql/16/bin/pg_dump"):
        if cand and os.path.exists(cand):
            return cand
    return None


def _dump(url: str) -> str:
    """pg_dump -s без владельцев, прав, комментариев SET и таблицы alembic_version; строки нормализованы."""
    import re
    import subprocess
    from sqlalchemy.engine import make_url
    u = make_url(url)
    env = {"PGPASSWORD": u.password or ""}
    out = subprocess.run([_pg_dump(), "-s", "--no-owner", "--no-privileges", "--no-comments",
                          "-h", u.host or "localhost", "-p", str(u.port or 5432), "-U", u.username or "postgres", u.database],
                         capture_output=True, text=True, check=True, env={**__import__("os").environ, **env}).stdout
    blocks = [b for b in out.split("\n--\n") if "alembic_version" not in b]
    text_ = "\n--\n".join(blocks)
    lines = [ln for ln in text_.splitlines() if ln.strip() and not ln.startswith(("--", "SET ", "SELECT pg_catalog.set_config",
                                                                                  "\\restrict", "\\unrestrict"))]
    return "\n".join(re.sub(r"\s+$", "", ln) for ln in lines)


def test_pg_dump_after_migrations_equals_contracts_schema():
    import os
    import pytest
    if _pg_dump() is None:
        if os.environ.get("PULSE_ALLOW_NO_PG_DUMP") == "1":
            pytest.skip("нет pg_dump 16 (PG_DUMP)")
        raise RuntimeError("нужен pg_dump PostgreSQL 16: задайте PG_DUMP или PULSE_ALLOW_NO_PG_DUMP=1")
    a, b = create_database(), create_database()
    try:
        migrate(a)
        e = create_engine(b)
        with e.begin() as c:
            cur = c.connection.dbapi_connection.cursor()
            cur.execute((ROOT / "contracts" / "schema.sql").read_text(encoding="utf-8"))
            cur.close()
        e.dispose()
        da, db = _dump(a), _dump(b)
        if da != db:
            import difflib
            diff = "\n".join(list(difflib.unified_diff(db.splitlines(), da.splitlines(), "schema.sql", "alembic", lineterm=""))[:60])
            raise AssertionError("схема после миграций отличается от contracts/schema.sql:\n" + diff)
    finally:
        drop_database(a)
        drop_database(b)
