"""Зависимости FastAPI: соединение с БД (транзакция на запрос), текущий пользователь и компания.

company_id берётся только из токена: в путях раздела 11 его нет, чужие данные недоступны по построению.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Annotated, Iterator

from fastapi import Depends, Request
from sqlalchemy import Connection, select

from .config import Settings, get_settings
from .db import models as m
from .db.session import get_engine
from .errors import ApiException, unauthorized
from .security import read_token


def get_db() -> Iterator[Connection]:
    """Транзакция на запрос: commit после обработчика, rollback при любой ошибке."""
    with get_engine().begin() as conn:
        yield conn


# scope="function": код после yield (commit или rollback) выполняется сразу после обработчика, ДО отправки ответа.
# По умолчанию (scope="request") FastAPI выполняет его после отправки, и следующий запрос клиента может не увидеть
# только что записанное (запрос Ч14 от 2026-12-15: register → 201 → /auth/me → 401 на 0,1 CPU).
# Все обработчики и зависимости берут соединение только через Db. Параметр scope есть с FastAPI 0.121.0;
# для зависимостей без параметров (как get_db) исправлен в 0.121.1 — отсюда fastapi>=0.121.1 в requirements.txt.
Db = Annotated[Connection, Depends(get_db, scope="function")]


def settings_dep() -> Settings:
    return get_settings()


@dataclass(frozen=True)
class CurrentUser:
    user_id: str
    email: str
    created_at: dt.datetime


def current_user(*, request: Request, conn: Db,
                 s: Settings = Depends(settings_dep)) -> CurrentUser:
    token = request.cookies.get(s.cookie_name)
    uid = read_token(token, s) if token else None
    if not uid:
        raise unauthorized()
    row = conn.execute(select(m.app_user.c.user_id, m.app_user.c.email, m.app_user.c.created_at)
                       .where(m.app_user.c.user_id == uid)).first()
    if row is None:
        raise unauthorized()
    return CurrentUser(str(row.user_id), row.email, row.created_at)


@dataclass(frozen=True)
class CurrentCompany:
    user: CurrentUser
    company_id: str
    row: dict


def current_company(*, user: CurrentUser = Depends(current_user), conn: Db) -> CurrentCompany:
    row = conn.execute(select(m.company).where(m.company.c.owner_user_id == user.user_id)).mappings().first()
    if row is None:
        raise ApiException("not_found", "Компания ещё не создана.")
    return CurrentCompany(user, str(row["company_id"]), dict(row))


def iso(t: dt.datetime | None) -> str | None:
    """date-time контрактов: UTC с «Z», миллисекунды (порядок записей сохраняется)."""
    if t is None:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
