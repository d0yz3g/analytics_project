"""Доступ к контрактам /contracts (v1.2.2): JSON Schema и реестр гипотез.

Ч9 не держит своих копий схем и реестров: Report проверяется по contracts/report.schema.json,
вход — по contracts/diagnosis.schema.json, тексты гипотез берутся из
contracts/registries/hypotheses.json.

Каталог контрактов: переменная окружения REPORTING_CONTRACTS, иначе DIAGNOSIS_CONTRACTS
(та же, что у Ч8), иначе contracts/ в корне репозитория.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


class ContractsNotFound(FileNotFoundError):
    pass


def contracts_dir() -> Path:
    for env in ("REPORTING_CONTRACTS", "DIAGNOSIS_CONTRACTS"):
        v = os.environ.get(env)
        if v:
            return Path(v)
    return ROOT / "contracts"


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=4)
def _registry(base: str):
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012

    d = Path(base)
    files = sorted(d.glob("*.schema.json"))
    if not files:
        raise ContractsNotFound(f"Нет схем в каталоге контрактов: {d}")
    resources = []
    for f in files:
        s = _load(f)
        resources.append((s["$id"], Resource.from_contents(s, default_specification=DRAFT202012)))
    return Registry().with_resources(resources)


@lru_cache(maxsize=16)
def _validator(base: str, name: str):
    from jsonschema import Draft202012Validator, FormatChecker

    schema = _load(Path(base) / f"{name}.schema.json")
    return Draft202012Validator(schema, registry=_registry(base), format_checker=FormatChecker())


def validator(name: str):
    """Валидатор схемы contracts/<name>.schema.json со ссылками на common.schema.json."""
    return _validator(str(contracts_dir()), name)


def errors(name: str, obj: Any, limit: int = 10) -> list[str]:
    out = []
    for e in validator(name).iter_errors(obj):
        path = "/".join(str(p) for p in e.absolute_path) or "(корень)"
        out.append(f"{path}: {e.message}")
        if len(out) >= limit:
            break
    return out


def schema_const(name: str, prop: str) -> Any:
    return _load(contracts_dir() / f"{name}.schema.json")["properties"][prop].get("const")


@lru_cache(maxsize=4)
def _hypotheses(base: str) -> dict[str, dict]:
    p = Path(base) / "registries" / "hypotheses.json"
    if not p.exists():
        raise ContractsNotFound(f"Нет реестра гипотез: {p}")
    return {h["code"]: h for h in _load(p).get("hypotheses", [])}


def hypotheses() -> dict[str, dict]:
    """Реестр гипотез: код → {title_ru, text_ru, check_ru, ...}."""
    return _hypotheses(str(contracts_dir()))
