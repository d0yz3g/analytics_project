"""Вход: POST /auth/register, /auth/login, /auth/logout, GET /auth/me, DELETE /account (раздел 11)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from sqlalchemy import Connection, delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from ..body import json_body
from ..config import Settings
from ..db import models as m
from ..deps import CurrentUser, current_user, Db, iso, settings_dep
from ..errors import ApiException
from ..security import (burn_time, clear_session_cookie, hash_password, set_session_cookie, verify_password)

router = APIRouter()


def _norm_email(e: str) -> str:
    return e.strip().lower()


def user_body(conn: Connection, user_id: str, email: str, created_at) -> dict:
    has = conn.execute(select(func.count()).select_from(m.company)
                       .where(m.company.c.owner_user_id == user_id)).scalar_one() > 0
    return {"user_id": str(user_id), "email": email, "created_at": iso(created_at), "has_company": has}


@router.post("/auth/register", status_code=201)
def register(*, b: dict = Depends(json_body("RegisterRequest")), conn: Db,
             s: Settings = Depends(settings_dep)):
    email = _norm_email(b["email"])
    exists = conn.execute(select(m.app_user.c.user_id).where(func.lower(m.app_user.c.email) == email)).first()
    if exists:
        raise ApiException("email_taken", "Эта почта уже зарегистрирована. Войдите.", field="email")
    try:
        with conn.begin_nested():
            row = conn.execute(insert(m.app_user).values(email=email, password_hash=hash_password(b["password"]))
                               .returning(m.app_user.c.user_id, m.app_user.c.created_at)).one()
    except IntegrityError:  # гонка двух регистраций одной почты
        raise ApiException("email_taken", "Эта почта уже зарегистрирована. Войдите.", field="email")
    resp = JSONResponse(user_body(conn, row.user_id, email, row.created_at), status_code=201)
    set_session_cookie(resp, str(row.user_id), s)
    return resp


@router.post("/auth/login")
def login(*, b: dict = Depends(json_body("LoginRequest")), conn: Db,
          s: Settings = Depends(settings_dep)):
    email = _norm_email(b["email"])
    row = conn.execute(select(m.app_user).where(func.lower(m.app_user.c.email) == email)).first()
    if row is None:
        burn_time(b["password"])
        raise ApiException("unauthorized", "Неверная почта или пароль.")
    ok, new_hash = verify_password(row.password_hash, b["password"])
    if not ok:
        raise ApiException("unauthorized", "Неверная почта или пароль.")
    if new_hash:
        conn.execute(update(m.app_user).where(m.app_user.c.user_id == row.user_id).values(password_hash=new_hash))
    resp = JSONResponse(user_body(conn, row.user_id, row.email, row.created_at))
    set_session_cookie(resp, str(row.user_id), s)
    return resp


@router.post("/auth/logout", status_code=204)
def logout(s: Settings = Depends(settings_dep)):
    resp = Response(status_code=204)
    clear_session_cookie(resp, s)
    return resp


@router.get("/auth/me")
def me(*, user: CurrentUser = Depends(current_user), conn: Db):
    return user_body(conn, user.user_id, user.email, user.created_at)


@router.delete("/account", status_code=204)
def delete_account(*, user: CurrentUser = Depends(current_user), conn: Db,
                   s: Settings = Depends(settings_dep)):
    """Удаляет пользователя; компания, профиль, загрузки, строки, показатели, диагностики и снимки
    удаляются каскадом по FK schema.sql (ON DELETE CASCADE)."""
    conn.execute(delete(m.app_user).where(m.app_user.c.user_id == user.user_id))
    resp = Response(status_code=204)
    clear_session_cookie(resp, s)
    return resp
