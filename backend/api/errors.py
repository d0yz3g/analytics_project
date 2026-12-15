"""ApiError (contracts/api_error.schema.json): единый формат ошибок и коды HTTP.

Коды — закрытый реестр enums.json → api_error_codes. Статусы совпадают с моком фронтенда Ч11
(frontend/src/mocks/server.ts), чтобы страницы вели себя одинаково на моках и на сервере.
details.field — путь поля через точку, индексы элементов массива отбрасываются
(answers.q03_channels, а не answers.q03_channels.0).
"""
from __future__ import annotations

from typing import Any, Iterable

STATUS_BY_CODE: dict[str, int] = {
    "validation_error": 422,
    "unauthorized": 401,
    "not_found": 404,
    "conflict": 409,
    "email_taken": 409,
    "company_exists": 409,
    "profile_incomplete": 409,
    "not_enough_data": 422,
    "file_too_large": 413,
    "unsupported_file_type": 422,
    "file_unreadable": 422,
    "mapping_invalid": 422,
    "currency_locked": 409,
    "internal_error": 500,
}


class ApiException(Exception):
    """Ошибка, которая уходит клиенту как ApiError. status по умолчанию — из STATUS_BY_CODE."""

    def __init__(self, code: str, message_ru: str, *, field: str | None = None, status: int | None = None,
                 details: dict[str, Any] | None = None):
        if code not in STATUS_BY_CODE:
            raise ValueError(f"код ошибки не из реестра: {code}")
        super().__init__(message_ru)
        self.code = code
        self.message_ru = message_ru[:500]
        self.status = status or STATUS_BY_CODE[code]
        d = dict(details or {})
        if field:
            d["field"] = field[:100]
        self.details = d or None

    def body(self) -> dict:
        err: dict[str, Any] = {"code": self.code, "message_ru": self.message_ru}
        if self.details:
            err["details"] = self.details
        return {"error": err}


def field_path(parts: Iterable[Any], missing: str | None = None) -> str | None:
    """Путь через точку; целые (индексы массивов) отбрасываются; missing — недостающее свойство."""
    out = [str(p) for p in parts if not isinstance(p, int) and not (isinstance(p, str) and p.isdigit())]
    if missing:
        out.append(missing)
    return ".".join(out)[:100] or None


def not_found(message_ru: str) -> ApiException:
    return ApiException("not_found", message_ru)


def unauthorized(message_ru: str = "Сессия истекла. Войдите снова.") -> ApiException:
    return ApiException("unauthorized", message_ru)
