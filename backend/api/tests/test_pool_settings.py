"""Пул соединений из окружения (запрос Ч14): DB_POOL_SIZE, DB_MAX_OVERFLOW, DB_POOL_RECYCLE."""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine

from backend.api.db.session import pool_options


def test_defaults_unchanged(monkeypatch):
    for k in ("DB_POOL_SIZE", "DB_MAX_OVERFLOW", "DB_POOL_RECYCLE"):
        monkeypatch.delenv(k, raising=False)
    assert pool_options() == {"pool_pre_ping": True, "pool_size": 5, "max_overflow": 10, "pool_recycle": -1}


def test_cloud_values_reach_engine(monkeypatch, db_url):
    monkeypatch.setenv("DB_POOL_SIZE", "2")
    monkeypatch.setenv("DB_MAX_OVERFLOW", "3")
    monkeypatch.setenv("DB_POOL_RECYCLE", "240")
    e = create_engine(db_url, **pool_options())
    try:
        assert (e.pool.size(), e.pool._max_overflow, e.pool._recycle, e.pool._pre_ping) == (2, 3, 240, True)
        with e.connect() as c:
            assert c.exec_driver_sql("SELECT 1").scalar() == 1
    finally:
        e.dispose()


@pytest.mark.parametrize("name, value", [("DB_POOL_SIZE", "0"), ("DB_POOL_SIZE", "abc"), ("DB_MAX_OVERFLOW", "-1"),
                                         ("DB_POOL_RECYCLE", "-5")])
def test_bad_values_are_rejected(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(RuntimeError, match=name):
        pool_options()
