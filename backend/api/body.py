"""Чтение JSON-тела и проверка по схеме контракта (зависимость FastAPI)."""
from __future__ import annotations

import json
from typing import Any, Callable

from fastapi import Request

from .contracts import validate_request
from .errors import ApiException


def json_body(def_name: str) -> Callable[..., Any]:
    async def dep(request: Request) -> Any:
        raw = await request.body()
        if not raw.strip():
            raise ApiException("validation_error", "Пустое тело запроса.")
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            raise ApiException("validation_error", "Тело запроса не является JSON.")
        return validate_request(def_name, data)
    dep.__name__ = f"body_{def_name}"
    return dep
