"""Настройки бэкенда из переменных окружения (Часть Ч12).

| Переменная          | По умолчанию                                          | Смысл |
|---------------------|-------------------------------------------------------|-------|
| DATABASE_URL        | postgresql+psycopg://pulse:pulse@localhost:5432/pulse | PostgreSQL 16, драйвер psycopg 3 |
| JWT_SECRET          | ключ разработки (только dev/test)                     | ключ HS256 ≥ 32 байт; в бою обязателен |
| JWT_TTL_DAYS        | 7                                                     | срок токена и cookie |
| COOKIE_NAME         | pulse_session                                         | имя httpOnly-cookie |
| COOKIE_SECURE       | 0                                                     | 1 — только HTTPS (боевой деплой Ч14) |
| CORS_ORIGINS        | http://localhost:5173                                 | через запятую; фронтенд Ч11 в режиме http |
| MAX_UPLOAD_MB       | 20                                                    | больше — 413 file_too_large |
| CONTRACTS_DIR       | <корень репозитория>/contracts                        | схемы и реестры |
| PULSE_ENV           | dev                                                   | dev | test | prod |
| JOB_WORKERS         | 2                                                     | потоков фоновой обработки загрузок (jobs.py) |
| DB_POOL_SIZE, DB_MAX_OVERFLOW, DB_POOL_RECYCLE | 5, 10, -1                  | пул соединений (db/session.py) |
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEV_SECRET = "dev-secret-change-me-pulse-ch12-local-only"  # не короче 32 байт (RFC 7518)


def _bool(v: str | None, default: bool = False) -> bool:
    if v is None or v == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    database_url: str = "postgresql+psycopg://pulse:pulse@localhost:5432/pulse"
    jwt_secret: str = DEV_SECRET
    jwt_ttl_days: int = 7
    cookie_name: str = "pulse_session"
    cookie_secure: bool = False
    cors_origins: tuple[str, ...] = ("http://localhost:5173",)
    max_upload_mb: int = 20
    contracts_dir: Path = field(default_factory=lambda: ROOT / "contracts")
    env: str = "dev"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @classmethod
    def from_env(cls) -> "Settings":
        e = os.environ
        s = cls(
            database_url=e.get("DATABASE_URL", cls.database_url),
            jwt_secret=e.get("JWT_SECRET", DEV_SECRET),
            jwt_ttl_days=int(e.get("JWT_TTL_DAYS", "7")),
            cookie_name=e.get("COOKIE_NAME", "pulse_session"),
            cookie_secure=_bool(e.get("COOKIE_SECURE"), False),
            cors_origins=tuple(o.strip() for o in e.get("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()),
            max_upload_mb=int(e.get("MAX_UPLOAD_MB", "20")),
            contracts_dir=Path(e.get("CONTRACTS_DIR", str(ROOT / "contracts"))),
            env=e.get("PULSE_ENV", "dev"),
        )
        if s.env == "prod" and s.jwt_secret == DEV_SECRET:
            raise RuntimeError("JWT_SECRET не задан: в боевом режиме ключ разработки запрещён")
        if len(s.jwt_secret.encode()) < 32:
            raise RuntimeError("JWT_SECRET короче 32 байт (HS256, RFC 7518 §3.2)")
        return s


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.from_env()
