"""Движок SQLAlchemy 2 + psycopg 3. Один движок на процесс; соединение на запрос (deps.Db).

Пул из окружения (запрос Ч14 от 2026-12-15; по умолчанию — как раньше, recycle выключен):
| DB_POOL_SIZE     | 5  | постоянных соединений                                        |
| DB_MAX_OVERFLOW  | 10 | сверх пула при пиках                                         |
| DB_POOL_RECYCLE  | -1 | пересоздавать соединение старше N секунд; -1 — выкл.         |
В облаке Ч14 (Neon Free засыпает через 5 мин простоя): 2 / 3 / 240. pool_pre_ping остаётся включённым всегда:
мёртвое соединение после сна базы пересоздаётся до выдачи, пользователь ошибки не видит.
"""
from __future__ import annotations

import os
from functools import lru_cache

from sqlalchemy import Engine, create_engine

from ..config import get_settings


def _int_env(name: str, default: int, minimum: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        v = int(raw)
    except ValueError:
        raise RuntimeError(f"{name}={raw!r}: нужно целое число")
    if v < minimum:
        raise RuntimeError(f"{name}={v}: минимум {minimum}")
    return v


def pool_options() -> dict:
    return {"pool_pre_ping": True,
            "pool_size": _int_env("DB_POOL_SIZE", 5, 1),
            "max_overflow": _int_env("DB_MAX_OVERFLOW", 10, 0),
            "pool_recycle": _int_env("DB_POOL_RECYCLE", -1, -1)}


@lru_cache(maxsize=4)
def engine_for(url: str) -> Engine:
    return create_engine(url, future=True, **pool_options())


def get_engine() -> Engine:
    return engine_for(get_settings().database_url)
