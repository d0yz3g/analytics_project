"""Транзакция запроса фиксируется ДО отправки ответа (запрос Ч14 от 2026-12-15).

Проверка через ASGI напрямую, без TestClient: TestClient отдаёт ответ только после завершения всего ASGI-вызова
и разницы не видит. Шпион оборачивает настоящий deps.get_db и пишет в журнал «commit» или «rollback» после того,
как транзакция закрыта; обёртка send пишет «http.response.start». Контроль: та же зависимость со scope по умолчанию
(«request») даёт commit после начала ответа — значит, тест различает оба случая.
"""
from __future__ import annotations

import asyncio
import json
from fastapi import Depends, FastAPI
from sqlalchemy import text

from backend.api import deps

from .conftest import new_email


def _spy(log: list[str]):
    def spy_get_db():
        gen = deps.get_db()
        conn = next(gen)
        try:
            yield conn
        except BaseException as e:
            try:
                gen.throw(e)
            except (StopIteration, type(e)):
                pass
            log.append("rollback")
            raise
        else:
            try:
                next(gen)
            except StopIteration:
                pass
            log.append("commit")
    return spy_get_db


def asgi(app, method: str, path: str, body: dict | None, log: list[str], cookie: str | None = None) -> dict:
    raw = json.dumps(body).encode() if body is not None else b""
    headers = [(b"host", b"testserver"), (b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode())]
    if cookie:
        headers.append((b"cookie", cookie.encode()))
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": b"", "headers": headers,
             "client": ("127.0.0.1", 1), "server": ("testserver", 80), "root_path": ""}
    sent = {"body": b""}
    got = {"done": False}

    async def receive():
        if not got["done"]:
            got["done"] = True
            return {"type": "http.request", "body": raw, "more_body": False}
        await asyncio.sleep(3600)
        return {"type": "http.disconnect"}

    async def send(msg):
        if msg["type"] == "http.response.start":
            log.append("http.response.start")
            sent["status"] = msg["status"]
            sent["headers"] = msg["headers"]
        elif msg["type"] == "http.response.body":
            sent["body"] += msg.get("body", b"")

    asyncio.run(app(scope, receive, send))
    return sent


def test_commit_and_rollback_happen_before_response_start(db_url):
    from backend.api.main import create_app
    app = create_app()
    log: list[str] = []
    app.dependency_overrides[deps.get_db] = _spy(log)
    email = new_email()
    r = asgi(app, "POST", "/api/v1/auth/register", {"email": email, "password": "test-pass-123"}, log)
    assert r["status"] == 201
    assert log == ["commit", "http.response.start"], log
    # сразу после ответа пользователь виден (то, что ломалось на 0,1 CPU: register → 201 → /auth/me → 401)
    cookie = next(v.decode().split(";")[0] for k, v in r["headers"] if k == b"set-cookie")
    log.clear()
    me = asgi(app, "GET", "/api/v1/auth/me", None, log, cookie=cookie)
    assert me["status"] == 200 and json.loads(me["body"])["email"] == email
    assert log == ["commit", "http.response.start"], log
    # ошибка обработчика: rollback тоже до ответа
    log.clear()
    dup = asgi(app, "POST", "/api/v1/auth/register", {"email": email, "password": "test-pass-123"}, log)
    assert dup["status"] == 409
    assert log == ["rollback", "http.response.start"], log


def test_every_db_dependency_uses_function_scope(app):
    """Все обработчики берут соединение через Db (scope="function"); Depends(get_db) без scope нигде нет."""
    from pathlib import Path
    root = Path(deps.__file__).parent
    bad = [f"{p.name}:{i + 1}" for p in [root / "deps.py", *sorted((root / "routers").glob("*.py"))]
           for i, line in enumerate(p.read_text(encoding="utf-8").splitlines())
           if "Depends(get_db" in line and 'scope="function"' not in line]
    assert bad == []
    assert deps.Db.__metadata__[0].scope == "function"


def test_control_default_scope_commits_after_response(db_url):
    """Контроль измерения: со scope по умолчанию FastAPI закрывает зависимость после http.response.start."""
    log: list[str] = []
    app = FastAPI()
    spy = _spy(log)

    @app.get("/x")
    def x(conn=Depends(spy)):  # без аннотации: в модуле включены отложенные аннотации, spy — локальная функция
        conn.execute(text("SELECT 1"))
        return {"ok": True}

    r = asgi(app, "GET", "/x", None, log)
    assert r["status"] == 200
    assert log == ["http.response.start", "commit"], log
