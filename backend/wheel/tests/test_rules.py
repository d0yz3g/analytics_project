"""Файл правил и реестр драйверов."""
import copy
import json
import re
from pathlib import Path

import pytest

from backend.wheel import BLOCKS, all_driver_codes, load_rules, validate_rules
from backend.wheel.drivers_registry import compare_with_rules, find_contracts_dir, load_contract_registry
from backend.wheel.rules import RulesError, eval_condition

from .helpers import contracts_dir


def test_rules_load_and_cover_nine_axes():
    r = load_rules()
    assert tuple(r["axes"]) == BLOCKS
    for b, ax in r["axes"].items():
        assert ax["metrics"], b
        assert ax.get("title_ru"), b


def test_key_activities_has_no_profile():
    assert load_rules()["axes"]["key_activities"]["profile"] is None


def test_validate_rejects_profile_on_key_activities():
    r = copy.deepcopy(load_rules())
    r["axes"]["key_activities"]["profile"] = {"question": "q07_core_activity", "rules": [], "text_ru": "x"}
    with pytest.raises(RulesError):
        validate_rules(r)


def test_validate_rejects_unknown_metric_and_bad_weight():
    r = copy.deepcopy(load_rules())
    r["axes"]["channels"]["metrics"][0]["id"] = "nonexistent"
    with pytest.raises(RulesError):
        validate_rules(r)
    r = copy.deepcopy(load_rules())
    r["axes"]["channels"]["metrics"][0]["weight"] = 0
    with pytest.raises(RulesError):
        validate_rules(r)


def test_validate_rejects_wrong_axis_order():
    r = copy.deepcopy(load_rules())
    r["axes"] = dict(reversed(list(r["axes"].items())))
    with pytest.raises(RulesError):
        validate_rules(r)


def test_driver_codes_match_contract_pattern_and_unique():
    codes = [i["code"] for i in all_driver_codes(load_rules())]
    assert len(codes) == len(set(codes))
    for c in codes:
        assert re.fullmatch(r"d_[a-z0-9_]{2,60}", c), c
        assert any(c.startswith(f"d_{b}_") for b in BLOCKS), c


def test_drivers_registry_of_contracts_matches_rules():
    """R22: реестр в contracts/registries/drivers.json совпадает с кодами, которые выдаёт rules.yaml."""
    if find_contracts_dir() is None:
        pytest.skip("нет contracts/registries/drivers.json (WHEEL_CONTRACTS)")
    assert compare_with_rules(load_contract_registry()) == []


def test_module_keeps_no_own_registry_copy():
    pkg = Path(__file__).resolve().parents[1]
    assert not list(pkg.rglob("drivers.json")), "реестр живёт только в contracts/registries"


@pytest.mark.parametrize("cond,answer,expected", [
    ({"equals": "b2c"}, "b2c", True), ({"equals": "b2c"}, "b2b", False),
    ({"any_of": ["repeat", "contract"]}, "contract", True),
    ({"only": ["price"]}, ["price"], True), ({"only": ["price"]}, ["price", "quality"], False),
    ({"contains_any": ["price"]}, ["quality", "price"], True),
    ({"contains_all": ["payroll", "rent"]}, ["rent", "payroll", "purchase"], True),
    ({"count_eq": 1}, ["stock"], True), ({"count_gte": 3}, ["a", "b"], False),
    ({"equals": "b2c"}, None, False),
])
def test_conditions(cond, answer, expected):
    assert eval_condition(cond, answer) is expected
