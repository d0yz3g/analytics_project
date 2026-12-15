"""Приложение FastAPI (Часть Ч12): все пути раздела 11 под /api/v1, ошибки только в формате ApiError.

Запуск из корня репозитория:  uvicorn backend.api.main:app --reload
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import Settings, get_settings
from .errors import ApiException, field_path
from .routers import ROUTERS
from .routes_table import API_PREFIX

log = logging.getLogger("pulse.api")


def _err(status: int, code: str, msg: str, details: dict | None = None) -> JSONResponse:
    body: dict = {"error": {"code": code, "message_ru": msg}}
    if details:
        body["error"]["details"] = details
    return JSONResponse(body, status_code=status)


def create_app(settings: Settings | None = None) -> FastAPI:
    s = settings or get_settings()
    # Документация OpenAPI — только в разработке; в бою (PULSE_ENV=prod) путей вне раздела 11 нет.
    dev = s.env != "prod"

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        from . import jobs
        from .db.session import get_engine
        from .services.upload_svc import fail_stale
        with get_engine().begin() as conn:
            n = fail_stale(conn)
        if n:
            log.warning("после перезапуска помечено failed незавершённых загрузок: %s", n)
        yield
        jobs.shutdown()

    app = FastAPI(lifespan=lifespan, title="Pulse API (Ч12)", version="1.2.5", docs_url=f"{API_PREFIX}/docs" if dev else None,
                  openapi_url=f"{API_PREFIX}/openapi.json" if dev else None, redoc_url=None,
                  swagger_ui_oauth2_redirect_url=None)
    app.add_middleware(CORSMiddleware, allow_origins=list(s.cors_origins), allow_credentials=True,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Content-Type"])

    @app.exception_handler(ApiException)
    async def _api(_: Request, e: ApiException):
        return JSONResponse(e.body(), status_code=e.status)

    @app.exception_handler(StarletteHTTPException)
    async def _http(req: Request, e: StarletteHTTPException):
        if e.status_code in (404, 405):
            return _err(404, "not_found", f"Нет пути {req.method} {req.url.path}")
        if e.status_code == 413:
            return _err(413, "file_too_large", "Файл слишком большой.")
        return _err(500 if e.status_code >= 500 else 422, "internal_error" if e.status_code >= 500 else "validation_error",
                    str(e.detail)[:500] or "Ошибка запроса.")

    @app.exception_handler(RequestValidationError)
    async def _val(_: Request, e: RequestValidationError):
        errs = e.errors()
        loc = [p for p in (errs[0].get("loc", ()) if errs else ()) if p not in ("body", "path", "query", "form")]
        f = field_path(loc)
        return _err(422, "validation_error", "Данные запроса не прошли проверку. Проверьте заполнение полей.",
                    {"field": f} if f else None)

    @app.exception_handler(Exception)
    async def _any(_: Request, e: Exception):
        log.exception("необработанная ошибка: %s", e)
        return _err(500, "internal_error", "Внутренняя ошибка сервера. Повторите попытку.")

    for r in ROUTERS:
        app.include_router(r, prefix=API_PREFIX)
    return app


app = create_app()
