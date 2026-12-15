"""Схемы /contracts (draft 2020-12) по $id: проверка тел запросов и (в тестах) ответов.

Запросы проверяются JSON Schema из api_requests.schema.json, а не моделями Pydantic: так набор
ошибок и details.field совпадают с моком фронтенда (Ajv по тем же схемам).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import ValidationError, best_match
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from .config import get_settings
from .errors import ApiException, field_path

BASE = "https://mbiz.local/contracts/v1/"
GENERIC_MSG = "Данные запроса не прошли проверку. Проверьте заполнение полей."


@lru_cache(maxsize=4)
def _registry(contracts_dir: str) -> tuple[Registry, tuple[str, ...]]:
    reg = Registry()
    names = []
    for p in sorted(Path(contracts_dir).glob("*.schema.json")):
        s = json.loads(p.read_text(encoding="utf-8"))
        reg = reg.with_resource(s["$id"], Resource.from_contents(s, default_specification=DRAFT202012))
        names.append(p.name)
    if not names:
        raise RuntimeError(f"В {contracts_dir} нет схем *.schema.json (CONTRACTS_DIR)")
    return reg, tuple(names)


def registry() -> Registry:
    return _registry(str(get_settings().contracts_dir))[0]


def schema_files() -> tuple[str, ...]:
    return _registry(str(get_settings().contracts_dir))[1]


@lru_cache(maxsize=256)
def _validator(ref: str, array: bool) -> Draft202012Validator:
    target = {"$ref": BASE + ref}
    schema = {"type": "array", "items": target} if array else target
    return Draft202012Validator(schema, registry=registry(), format_checker=FormatChecker())


def errors(ref: str, data: Any, array: bool = False) -> list[ValidationError]:
    """ref: 'user.schema.json' или 'api_requests.schema.json#/$defs/RegisterRequest'."""
    return list(_validator(ref, array).iter_errors(data))


def describe(e: ValidationError) -> str:
    path = "/" + "/".join(str(p) for p in e.absolute_path)
    return f"{path}: {e.message}"[:300]


def error_field(e: ValidationError) -> str | None:
    missing = None
    if e.validator == "required" and isinstance(e.instance, dict):
        missing = next((k for k in e.validator_value if k not in e.instance), None)
    elif e.validator == "dependentRequired" and isinstance(e.instance, dict):
        for k, deps in e.validator_value.items():
            if k in e.instance:
                missing = next((d for d in deps if d not in e.instance), None)
                if missing:
                    break
    return field_path(e.absolute_path, missing)


def validate_request(def_name: str, body: Any, *, code: str = "validation_error", message_ru: str = GENERIC_MSG,
                     prefix: tuple[str, ...] = ()) -> Any:
    """Проверить тело запроса по api_requests.schema.json#/$defs/<def_name> (или по файлу схемы, если
    def_name оканчивается на .schema.json). Ошибка → ApiException(code) с details.field."""
    ref = def_name if def_name.endswith(".schema.json") else f"api_requests.schema.json#/$defs/{def_name}"
    errs = errors(ref, body)
    if errs:
        top = best_match(errs) or errs[0]
        f = error_field(top)
        if prefix:
            f = ".".join([*prefix, f] if f else prefix)
        raise ApiException(code, message_ru, field=f, details={"errors": [describe(x) for x in errs[:5]]})
    return body
