"""Проверка выходов импорта валидатором JSON Schema из /contracts (как на границе частей).

Каталог контрактов: переменная CONTRACTS_DIR или <корень репозитория>/contracts. Без него тесты падают,
а не пропускаются: проверка по схемам обязательна.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]


def contracts_dir() -> Path:
    for c in (os.environ.get("CONTRACTS_DIR"), REPO / "contracts", Path.cwd() / "contracts"):
        if c and (Path(c) / "upload_report.schema.json").exists():
            return Path(c)
    pytest.fail("Каталог контрактов v1.2.2 не найден: положите /contracts в корень репозитория или задайте CONTRACTS_DIR")


@lru_cache(maxsize=None)
def _validators():
    from jsonschema import Draft202012Validator, FormatChecker
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012

    d = contracts_dir()
    reg = Registry()
    schemas = {}
    for p in sorted(d.glob("*.schema.json")):
        s = json.loads(p.read_text(encoding="utf-8"))
        reg = reg.with_resource(s["$id"], Resource.from_contents(s, default_specification=DRAFT202012))
        schemas[p.name.removesuffix(".schema.json")] = s
    return {k: Draft202012Validator(s, registry=reg, format_checker=FormatChecker()) for k, s in schemas.items()}


def errors(name: str, data) -> list[str]:
    v = _validators()[name]
    return [f"{'/'.join(map(str, e.absolute_path)) or '<корень>'}: {e.message}" for e in v.iter_errors(data)]


def check(name: str, data) -> None:
    errs = errors(name, data)
    assert not errs, f"{name} не проходит схему:\n  " + "\n  ".join(errs[:10])


def check_result(res) -> None:
    """UploadReport, ColumnMapping, строки и их общие правила R9."""
    rep = res.report.to_dict()
    check("upload_report", rep)
    if rep["column_mapping"] is not None:
        check("column_mapping", rep["column_mapping"])
    for r in res.sales:
        check("sale_row", r.to_dict())
    for r in res.money:
        check("money_row", r.to_dict())
    enums = enums_json()
    for i in rep["issues"]:
        assert i["code"] in enums["upload_issue_codes"], i["code"]
        assert i["severity"] == enums["upload_issue_default_severity"][i["code"]], i
        if i["code"] in enums["upload_issue_file_level"]:
            assert i["column"] is None, i
    if rep["status"] == "done":  # R9
        assert rep["rows_loaded"] + rep["rows_dropped"] == rep["rows_total"]
        assert rep["period_from"] <= rep["period_to"]
        assert len(res.rows) == rep["rows_loaded"] == len(res.keys)
        assert rep["exact_duplicate_rows"] == sum(1 for k in res.keys if k.dup_idx > 0)
    if rep["status"] == "needs_mapping":
        assert rep["upload_id"] is None and rep["rows_loaded"] == 0 and rep["finished_at"] is None
    if rep["status"] == "failed" and any(i["code"] == "too_many_dropped" for i in rep["issues"]):
        assert rep["rows_loaded"] == 0 and res.rows == []


def check_preview(p) -> None:
    d = p.to_dict()
    check("upload_preview", d)
    if d["suggested_mapping"] is not None:
        check("column_mapping", d["suggested_mapping"])


@lru_cache(maxsize=None)
def enums_json() -> dict:
    return json.loads((contracts_dir() / "registries" / "enums.json").read_text(encoding="utf-8"))
