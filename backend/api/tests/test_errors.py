"""details.field: путь через точку, индексы массивов отброшены (паспорт v1.2.5, раздел 11; v1.2.6)."""
from __future__ import annotations

import pytest

from backend.api.contracts import validate_request
from backend.api.errors import STATUS_BY_CODE, ApiException, field_path


def _field(def_name, body, **kw):
    with pytest.raises(ApiException) as ei:
        validate_request(def_name, body, **kw)
    return ei.value


@pytest.mark.usefixtures("db_url")
@pytest.mark.parametrize("def_name, body, field", [
    ("ProfileAnswersUpdate", {"answers": {"q03_channels": ["телепатия"]}}, "answers.q03_channels"),
    ("ProfileAnswersUpdate", {"answers": {"q02_value_drivers": ["price", "price"]}}, "answers.q02_value_drivers"),
    ("ProfileAnswersUpdate", {"answers": {"q01_customer_type": "b2x"}}, "answers.q01_customer_type"),
    ("ProfileAnswersUpdate", {}, "answers"),
    ("CompanyCreate", {"name": "x" * 81, "industry": "Торговля", "currency": "KZT"}, "name"),
    ("CompanyCreate", {"name": "Ф", "industry": "Т", "currency": "KZT", "opening_balance": 1}, "opening_balance_date"),
    ("CompanyCreate", {"name": "Ф", "industry": "Т", "currency": "GBP"}, "currency"),
    ("CategoryMapUpdate", {"entries": [{"direction": "in", "category": "x", "cost_class": "opex"}]}, "entries.cost_class"),
    ("DiagnosisRequest", {"problem_type": "sales_drop", "period": "2026-13"}, "period"),
])
def test_field_paths(def_name, body, field):
    e = _field(def_name, body)
    assert e.code == "validation_error" and e.status == 422
    assert e.details["field"] == field
    assert "/" not in e.details["field"] and not any(p.isdigit() for p in e.details["field"].split("."))


@pytest.mark.usefixtures("db_url")
def test_prefix_and_code_for_column_mapping():
    e = _field("column_mapping.schema.json", {"kind": "money", "mapping": {"date": "Дата"}},
               code="mapping_invalid", message_ru="Сопоставление не по контракту.")
    assert e.code == "mapping_invalid" and e.details["field"].startswith("mapping")


def test_field_path_unit():
    assert field_path(["answers", "q03_channels", 0]) == "answers.q03_channels"
    assert field_path(["entries", 3, "cost_class"]) == "entries.cost_class"
    assert field_path([], "email") == "email"
    assert field_path([]) is None


def test_codes_are_registry_codes():
    import json
    from .conftest import ROOT
    reg = json.loads((ROOT / "contracts" / "registries" / "enums.json").read_text(encoding="utf-8"))["api_error_codes"]
    assert sorted(STATUS_BY_CODE) == sorted(reg)
    with pytest.raises(ValueError):
        ApiException("teapot", "x")
