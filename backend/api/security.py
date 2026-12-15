"""Пароли (Argon2id, argon2-cffi) и сессия (JWT HS256 в httpOnly-cookie pulse_session).

Токен без состояния: sub = user_id, iat, exp (7 дней). Выход удаляет cookie; удаление аккаунта делает
токен бесполезным (пользователя нет → 401).
"""
from __future__ import annotations

import datetime as dt
import uuid

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Response

from .config import Settings

_ph = PasswordHasher()  # параметры RFC 9106 «low memory» по умолчанию библиотеки
ALGO = "HS256"


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(stored_hash: str, password: str) -> tuple[bool, str | None]:
    """(совпал, новый хеш при устаревших параметрах или None)."""
    try:
        _ph.verify(stored_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False, None
    return True, (_ph.hash(password) if _ph.check_needs_rehash(stored_hash) else None)


# Хеш-пустышка: при неизвестной почте время ответа такое же, как при неверном пароле.
_DUMMY = _ph.hash("not-a-real-password-" + uuid.uuid4().hex)


def burn_time(password: str) -> None:
    verify_password(_DUMMY, password)


def make_token(user_id: str, s: Settings, now: dt.datetime | None = None) -> str:
    now = now or dt.datetime.now(dt.timezone.utc)
    payload = {"sub": str(user_id), "iat": int(now.timestamp()),
               "exp": int((now + dt.timedelta(days=s.jwt_ttl_days)).timestamp())}
    return jwt.encode(payload, s.jwt_secret, algorithm=ALGO)


def read_token(token: str, s: Settings) -> str | None:
    """user_id из токена или None (подпись, срок, формат)."""
    try:
        payload = jwt.decode(token, s.jwt_secret, algorithms=[ALGO], options={"require": ["sub", "exp", "iat"]})
        return str(uuid.UUID(str(payload["sub"])))
    except (jwt.PyJWTError, ValueError, KeyError):
        return None


def set_session_cookie(resp: Response, user_id: str, s: Settings) -> None:
    resp.set_cookie(s.cookie_name, make_token(user_id, s), max_age=s.jwt_ttl_days * 86400, httponly=True,
                    secure=s.cookie_secure, samesite="lax", path="/")


def clear_session_cookie(resp: Response, s: Settings) -> None:
    resp.delete_cookie(s.cookie_name, path="/", httponly=True, secure=s.cookie_secure, samesite="lax")
