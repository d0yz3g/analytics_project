"""Псевдонимы, сборка фактов, словарь кодов. Без сети."""
from __future__ import annotations

import pytest

from backend.llm import contracts_io, prompts
from backend.llm.builders import card_request, factsheet, report_request, triz_request
from backend.llm.pseudonyms import PseudonymTable, letters

from .helpers import NAMES, cards, diagnosis, load


def test_letters_sequence():
    assert [letters(i) for i in (0, 25, 26, 27, 701, 702)] == ["A", "Z", "AA", "AB", "ZZ", "AAA"]


def test_alias_per_dimension_and_restore_forms():
    t = PseudonymTable()
    assert t.alias("customer", "ТОО «Альфа»") == "Клиент A"
    assert t.alias("customer", "ТОО «Альфа»") == "Клиент A"          # повторно — тот же
    assert t.alias("counterparty", "ТОО «Альфа»") == "Контрагент A"   # другой разрез — свой псевдоним
    assert t.alias("customer", "ИП Бета") == "Клиент B"
    assert t.alias("category", "Зарплата") == "Категория A"
    text, unknown = t.restore("У клиента «Клиент A», у Клиента B и по Категории A; Контрагент А (кириллица).")
    assert unknown == []
    assert text == "У клиента «ТОО «Альфа»», у «ИП Бета» и по «Зарплата»; «ТОО «Альфа»» (кириллица)."
    _, unknown = t.restore("А ещё Товар C.")
    assert unknown == ["Товар C"]


def test_no_false_alias_matches():
    t = PseudonymTable()
    t.alias("channel", "Сайт")
    text, unknown = t.restore("Канал B2B и клиент A-класса не псевдонимы. Канал A — да.")
    assert unknown == [] and text.endswith("«Сайт» — да.")


@pytest.mark.parametrize("name", NAMES)
def test_report_request_valid_and_without_names(name):
    d = diagnosis(name)
    req, t = report_request(d)
    assert contracts_io.errors("llm_text_request", req) == []
    assert all(s["member"] in t.by_alias for s in req["facts"]["hot_spots"])
    assert req["facts"]["change_abs"] == d["headline"]["change_abs"]            # значения копируются как есть


@pytest.mark.parametrize("card", cards(), ids=lambda c: c["id"])
def test_card_request_valid(card):
    req = card_request(card["answers"], card["industry"], card["currency"])
    assert contracts_io.errors("llm_text_request", req) == []
    assert card["name"] not in str(req)
    assert "q08_supplier_dependency" not in req["facts"] or card["answers"]["q08_supplier_dependency"]


def test_triz_request_valid():
    req, extra = triz_request(load("triz_hypothesis.json"), load("wheel_snapshot.json"))
    assert contracts_io.errors("llm_text_request", req) == []
    assert req["facts"]["principles"] == [2, 10]
    assert {a["block"] for a in req["facts"]["axes_detail"]} == set(req["facts"]["axes"])


def test_factsheet_contains_numbers_and_years():
    fs = factsheet({"period": "2026-09", "baseline_period": "2025-09", "x": [1.5, {"y": -3}], "flag": True})
    vals = sorted(f.value for f in fs.facts.values())
    assert vals == [-3, 1.5, 2025, 2026]


def test_glossary_only_codes_from_facts_and_unambiguous():
    g = prompts.glossary({"problem_type": "sales_drop", "severity": "high", "hypothesis": {"code": "h_sales_drop_channel_drop", "confidence": "high"}})
    assert "severity=high — серьёзность высокая" in g and "confidence=high — уверенность высокая" in g
    assert "Просел один канал продаж" in g
    assert "cash_gap" not in g


def test_static_prompt_texts_have_no_digits_except_rules():
    """В постоянных текстах промптов нет чисел, которые модель могла бы повторить как факт
    (кроме примеров форматирования в правилах и диапазонов длины)."""
    import re
    for name, d in (("PROBLEM", prompts.PROBLEM), ("MEASURE", prompts.MEASURE), ("STATUS", prompts.STATUS),
                    ("ANSWER", prompts.ANSWER), ("BLOCK", prompts.BLOCK)):
        assert not any(re.search(r"\d", v) for v in d.values()), name
