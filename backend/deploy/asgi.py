"""Боевая точка входа (Часть Ч14): один сервис, один адрес.

Тонкая ASGI-обёртка вокруг готового приложения Ч12 (`backend.api.main:app`), само приложение не меняется:

* `/api` и всё под `/api/…`, а также lifespan и websocket → приложение Ч12 как есть
  (неизвестный `/api/v1/…` по-прежнему даёт 404 ApiError, документации OpenAPI в prod нет);
* GET/HEAD существующего файла сборки фронтенда → файл
  (`/assets/*` с именами по хешу кэшируются на год, остальное — `no-cache`);
* GET/HEAD пути без расширения (маршрут SPA: `/login`, `/diagnosis/…`) → `index.html`;
* если рядом с файлом лежит предсжатый `<файл>.gz` (делает deploy/Dockerfile) и клиент принимает gzip — отдаётся он
  (`Content-Encoding: gzip`, `Vary: Accept-Encoding`): на 0,1 CPU сжатие на лету не тратится;
* путь с расширением, которого нет в сборке, → 404 text/plain (не `index.html`, чтобы не маскировать битые ссылки);
* остальные методы вне `/api` → приложение Ч12 (оно ответит 404 ApiError).

Каталог сборки — FRONTEND_DIST (по умолчанию /app/frontend_dist, его кладёт deploy/Dockerfile).
Запуск: uvicorn backend.deploy.asgi:app  (один процесс, см. deploy/start.sh).
"""
from __future__ import annotations

import mimetypes
import os
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from starlette.responses import FileResponse, PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

API_ROOT = "/api"
ASSETS_PREFIX = "/assets/"
IMMUTABLE = "public, max-age=31536000, immutable"
NO_CACHE = "no-cache"


def _accepts_gzip(scope: Scope) -> bool:
    for k, v in scope.get("headers") or ():
        if k == b"accept-encoding":
            return b"gzip" in v.lower()
    return False


def _is_api(path: str) -> bool:
    return path == API_ROOT or path.startswith(API_ROOT + "/")


class SpaStatic:
    """Отдаёт сборку фронтенда и передаёт всё остальное приложению API."""

    def __init__(self, api: ASGIApp, dist: Path):
        self.api = api
        self.dist = dist.resolve()
        self.index = self.dist / "index.html"

    def _file(self, path: str) -> Path | None:
        rel = PurePosixPath(unquote(path).lstrip("/"))
        if ".." in rel.parts or "\x00" in str(rel):
            return None
        cand = (self.dist / rel).resolve()
        if cand != self.dist and self.dist not in cand.parents:
            return None  # выход за пределы сборки
        return cand if cand.is_file() else None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":                       # lifespan (миграционные проверки, fail_stale), websocket
            await self.api(scope, receive, send)
            return
        path = scope.get("path") or "/"
        if _is_api(path) or scope["method"] not in ("GET", "HEAD"):
            await self.api(scope, receive, send)
            return
        f = self._file(path) if path != "/" else None
        if f is not None:
            cache = IMMUTABLE if path.startswith(ASSETS_PREFIX) else NO_CACHE
            headers = {"Cache-Control": cache, "X-Content-Type-Options": "nosniff", "Vary": "Accept-Encoding"}
            gz = f.with_name(f.name + ".gz")
            if f.suffix != ".gz" and gz.is_file() and _accepts_gzip(scope):
                ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
                if ctype.startswith("text/") or ctype.endswith(("javascript", "json")):
                    ctype += "; charset=utf-8"
                resp = FileResponse(gz, media_type=ctype, headers={**headers, "Content-Encoding": "gzip"})
            else:
                resp = FileResponse(f, headers=headers)
        elif PurePosixPath(path).suffix and path != "/":
            resp = PlainTextResponse("Not found", status_code=404)
        elif self.index.is_file():
            resp = FileResponse(self.index, headers={"Cache-Control": NO_CACHE, "X-Content-Type-Options": "nosniff"})
        else:
            resp = PlainTextResponse("Сборка фронтенда не найдена (FRONTEND_DIST).", status_code=503)
        await resp(scope, receive, send)


def build(api: ASGIApp | None = None, dist: str | Path | None = None) -> SpaStatic:
    if api is None:
        from backend.api.main import app as api
    return SpaStatic(api, Path(dist or os.environ.get("FRONTEND_DIST", "/app/frontend_dist")))


app = build()
