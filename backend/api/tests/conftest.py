"""Общая обвязка тестов Ч12: отдельная база PostgreSQL на прогон, миграции Alembic, клиент,
который сверяет КАЖДЫЙ ответ со схемой раздела 11 (успех — схема кода статуса, ошибка — ApiError).

База: PULSE_TEST_DB_ADMIN (по умолчанию postgresql+psycopg://postgres@localhost:5432/postgres) —
из-под этого адреса создаётся и в конце удаляется база pulse_test_<случайное>. Без PostgreSQL тесты падают
с понятным сообщением; PULSE_ALLOW_NO_DB=1 переводит их в пропуск.
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[3]
ADMIN_URL = os.environ.get("PULSE_TEST_DB_ADMIN", "postgresql+psycopg://postgres@localhost:5432/postgres")
os.environ.setdefault("CONTRACTS_DIR", str(ROOT / "contracts"))
os.environ.setdefault("PULSE_ENV", "test")
# Ч19 без ключа модели и без сети: всегда шаблон (тесты не зависят от провайдера)
for _k in ("GROQ_API_KEY", "GEMINI_API_KEY", "LLM_PROVIDER_FALLBACK"):
    os.environ.pop(_k, None)
os.environ["LLM_PROVIDER"] = "none"
os.environ["LLM_CACHE"] = "off"


def _reset_caches() -> None:
    from backend.api import config, contracts
    from backend.api.db import session
    config.get_settings.cache_clear()
    session.engine_for.cache_clear()
    contracts._registry.cache_clear()
    contracts._validator.cache_clear()


def migrate(url: str, target: str = "head", down: bool = False) -> None:
    from alembic import command
    from alembic.config import Config
    cfg = Config(str(ROOT / "backend" / "alembic.ini"))
    cfg.attributes["url"] = url
    (command.downgrade if down else command.upgrade)(cfg, target)


def create_database() -> str:
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    name = f"pulse_test_{uuid.uuid4().hex[:10]}"
    try:
        with admin.connect() as c:
            c.execute(text(f'CREATE DATABASE "{name}"'))
    except Exception as e:  # noqa: BLE001
        if os.environ.get("PULSE_ALLOW_NO_DB") == "1":
            pytest.skip(f"PostgreSQL недоступен ({ADMIN_URL}): {e.__class__.__name__}")
        raise RuntimeError(f"Тестам Ч12 нужен PostgreSQL 16: {ADMIN_URL} недоступен. Задайте PULSE_TEST_DB_ADMIN "
                           f"или PULSE_ALLOW_NO_DB=1 для пропуска.") from e
    finally:
        admin.dispose()
    return make_url(ADMIN_URL).set(database=name).render_as_string(hide_password=False)


def drop_database(url: str) -> None:
    from backend.api.db import session
    session.engine_for.cache_clear()
    name = make_url(url).database
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="session")
def db_url():
    url = create_database()
    migrate(url)
    os.environ["DATABASE_URL"] = url
    _reset_caches()
    yield url
    drop_database(url)


@pytest.fixture(scope="session")
def app(db_url):
    from backend.api.main import create_app
    return create_app()


class ContractClient:
    """TestClient, который проверяет каждый ответ по разделу 11 и копит нарушения."""

    def __init__(self, app):
        from fastapi.testclient import TestClient
        self.c = TestClient(app, base_url="http://testserver")
        self.violations: list[str] = []
        self.hits: set[str] = set()

    def request(self, method: str, path: str, **kw):
        from backend.api import contracts
        from backend.api.routes_table import API_PREFIX, ERROR_SCHEMA, match
        r = self.c.request(method, API_PREFIX + path, **kw)
        where = f"{method} {path} → {r.status_code}"
        m = match(method, path.split("?")[0])
        body = None if r.status_code == 204 or not r.content else r.json()
        if r.status_code >= 400:
            errs = contracts.errors(ERROR_SCHEMA, body)
            self.violations += [f"{where}: {contracts.describe(e)}" for e in errs]
        elif m is None:
            self.violations.append(f"{where}: путь не из раздела 11")
        else:
            self.hits.add(m[0].id)
            spec = m[0].responses.get(r.status_code)
            if spec is None:
                self.violations.append(f"{where}: статус не описан в разделе 11")
            elif spec.schema is None:
                if r.status_code == 204 and r.content:
                    self.violations.append(f"{where}: у 204 не должно быть тела")
            else:
                errs = contracts.errors(spec.schema, body, spec.array)
                self.violations += [f"{where}: {contracts.describe(e)}" for e in errs[:5]]
        return r

    def get(self, path, **kw): return self.request("GET", path, **kw)
    def post(self, path, **kw): return self.request("POST", path, **kw)
    def put(self, path, **kw): return self.request("PUT", path, **kw)
    def patch(self, path, **kw): return self.request("PATCH", path, **kw)
    def delete(self, path, **kw): return self.request("DELETE", path, **kw)

    @property
    def cookies(self):
        return self.c.cookies


@pytest.fixture
def client(app):
    c = ContractClient(app)
    yield c
    assert c.violations == [], "ответы не проходят схемы раздела 11:\n" + "\n".join(c.violations)


@pytest.fixture
def engine(db_url):
    from backend.api.db.session import get_engine
    return get_engine()


def new_email() -> str:
    return f"u{uuid.uuid4().hex[:12]}@pulse.test"


@pytest.fixture
def user(client):
    """Зарегистрированный и вошедший пользователь (cookie в клиенте)."""
    email, pw = new_email(), "test-pass-123"
    r = client.post("/auth/register", json={"email": email, "password": pw})
    assert r.status_code == 201, r.text
    return {"email": email, "password": pw, **r.json()}
