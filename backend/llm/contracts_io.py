"""Схемы и реестры из /contracts. Каталог: LLM_CONTRACTS, иначе CONTRACTS_DIR, иначе contracts/ в корне."""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path


def contracts_dir() -> Path:
    for var in ("LLM_CONTRACTS", "CONTRACTS_DIR"):
        if os.environ.get(var):
            return Path(os.environ[var])
    return Path(__file__).resolve().parents[2] / "contracts"


@lru_cache(maxsize=None)
def _load(rel: str) -> dict:
    return json.loads((contracts_dir() / rel).read_text(encoding="utf-8"))


def registry(name: str) -> dict:
    return _load(f"registries/{name}.json")


@lru_cache(maxsize=1)
def _validators() -> dict:
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012

    reg = Registry()
    schemas = {}
    for p in sorted(contracts_dir().glob("*.schema.json")):
        s = json.loads(p.read_text(encoding="utf-8"))
        reg = reg.with_resource(s["$id"], Resource.from_contents(s, default_specification=DRAFT202012))
        schemas[p.name[: -len(".schema.json")]] = s
    return {k: Draft202012Validator(s, registry=reg) for k, s in schemas.items()}


def errors(schema: str, data) -> list[str]:
    """Ошибки проверки по contracts/<schema>.schema.json (пустой список — всё верно)."""
    v = _validators()[schema]
    return [f"{'/'.join(map(str, e.absolute_path)) or '(корень)'}: {e.message}" for e in v.iter_errors(data)]
