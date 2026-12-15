import pytest

from backend.profile import (
    ANSWER_KEYS, BLOCKS, QUESTIONS, ProfileValidationError, normalize_answers,
    questions_as_dicts, validate_answers,
)
from backend.profile.validation import normalize_company_fields

# Паспорт, раздел 7 (эталон кодов)
PASSPORT = {
    "q01_customer_type": (["b2c", "b2b", "both"], 1),
    "q02_value_drivers": (["price", "quality", "speed", "uniqueness", "custom", "service"], 3),
    "q03_channels": (["offline", "site", "marketplace", "social", "partners", "direct"], 6),
    "q04_relationship": (["one_time", "repeat", "contract"], 1),
    "q05_revenue_model": (["sale", "fees", "subscription", "rent", "commission", "ads"], 6),
    "q06_key_resources": (["staff", "equipment", "stock", "brand_tech", "capital"], 3),
    "q07_core_activity": (["production", "trade", "services", "platform"], 1),
    "q08_supplier_dependency": (["none", "several", "one"], 1),
    "q09_top_costs": (["purchase", "payroll", "rent", "marketing", "logistics", "taxes_other"], 3),
}


def full_answers():
    return {
        "q01_customer_type": "b2c", "q02_value_drivers": ["price"], "q03_channels": ["site"],
        "q04_relationship": "repeat", "q05_revenue_model": ["sale"], "q06_key_resources": ["staff"],
        "q07_core_activity": "trade", "q08_supplier_dependency": "none", "q09_top_costs": ["payroll"],
    }


def test_nine_questions_match_passport():
    assert len(QUESTIONS) == 9
    assert list(ANSWER_KEYS) == list(PASSPORT)
    for q in QUESTIONS:
        codes, mx = PASSPORT[q.key]
        assert list(q.codes) == codes
        assert q.max_select == mx
        assert q.kind == ("single" if mx == 1 else "multi")
    assert tuple(q.block for q in QUESTIONS) == BLOCKS


def test_public_dicts_have_unsure_option_and_hints():
    for d in questions_as_dicts():
        assert d["unsure_label_ru"] == "Затрудняюсь ответить"
        assert d["text_ru"].endswith("?")
    by_key = {d["key"]: d for d in questions_as_dicts()}
    assert by_key["q02_value_drivers"]["hint_ru"] == "Можно выбрать до 3 вариантов"
    assert by_key["q01_customer_type"]["hint_ru"] == "Выберите один вариант"
    assert by_key["q03_channels"]["hint_ru"] == "Можно выбрать несколько вариантов"


def test_valid_and_unsure():
    a = full_answers()
    assert validate_answers(a, require_complete=True) == []
    a["q03_channels"] = None
    assert validate_answers(a, require_complete=True) == []


@pytest.mark.parametrize("patch,code", [
    ({"q99": "x"}, "unknown_key"),
    ({"q01_customer_type": "b2x"}, "unknown_code"),
    ({"q01_customer_type": ["b2c"]}, "bad_type"),
    ({"q02_value_drivers": "price"}, "bad_type"),
    ({"q02_value_drivers": []}, "empty_list"),
    ({"q02_value_drivers": ["price", "price"]}, "duplicate_code"),
    ({"q02_value_drivers": ["price", "quality", "speed", "service"]}, "too_many"),
    ({"q02_value_drivers": ["cheap"]}, "unknown_code"),
    ({"q06_key_resources": ["staff", "equipment", "stock", "capital"]}, "too_many"),
    ({"q09_top_costs": [1]}, "bad_type"),
])
def test_invalid(patch, code):
    a = full_answers()
    a.update(patch)
    codes = [i.code for i in validate_answers(a)]
    assert code in codes
    with pytest.raises(ProfileValidationError):
        normalize_answers(a)


def test_all_six_channels_allowed():
    a = full_answers()
    a["q03_channels"] = ["direct", "partners", "social", "marketplace", "site", "offline"]
    assert normalize_answers(a)["q03_channels"] == ["offline", "site", "marketplace", "social", "partners", "direct"]


def test_normalization_is_canonical_order():
    a, b = full_answers(), full_answers()
    a["q02_value_drivers"] = ["service", "price", "quality"]
    b["q02_value_drivers"] = ["price", "quality", "service"]
    assert normalize_answers(a) == normalize_answers(b)


def test_missing_answers_only_error_when_complete_required():
    a = full_answers()
    del a["q05_revenue_model"]
    assert validate_answers(a) == []
    assert [i.code for i in validate_answers(a, require_complete=True)] == ["missing_answer"]


def test_company_fields():
    uid = "11111111-1111-4111-8111-111111111111"
    assert normalize_company_fields(uid, "  Сладкий   день ", "кондитерская", "KZT") == (
        uid, "Сладкий день", "кондитерская", "KZT")
    # UUID приводится к канонической записи (строчные буквы)
    assert normalize_company_fields(uid.upper().replace("4111", "4AAA"), "n", "i", "KZT")[0] == \
        "11111111-1111-4aaa-8111-111111111111"
    c = uid
    for bad in [("", "n", "i", "KZT"), ("c1", "n", "i", "KZT"), (uid.replace("-", ""), "n", "i", "KZT"),
                ("1111111x-1111-4111-8111-111111111111", "n", "i", "KZT"), (None, "n", "i", "KZT"),
                (c, "", "i", "KZT"), (c, "n" * 81, "i", "KZT"), (c, "n", "i" * 41, "KZT"), (c, "n", "i", "GBP")]:
        with pytest.raises(ProfileValidationError):
            normalize_company_fields(*bad)
