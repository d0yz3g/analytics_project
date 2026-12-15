import copy
import json

import pytest

from backend.profile import (
    QUESTIONS, RulesError, load_rules, normalize_answers, resolve_impact, validate_rules,
)
from backend.profile.examples import EXAMPLES
from backend.profile.rules import RULES_PATH


def boosts(res, pt):
    return {b["hypothesis_code"]: b["boost"] for b in res["hypothesis_boosts"] if b["problem_type"] == pt}


def test_file_is_plain_json_and_valid():
    data = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    assert validate_rules(data) == []
    assert load_rules()["schema_version"] == "1.0"


def test_every_option_is_covered():
    data = load_rules()
    for q in QUESTIONS:
        assert set(data["questions"][q.key]["options"]) == set(q.codes)


def test_sources_are_marked():
    data = load_rules()
    sources = set()
    for body in data["questions"].values():
        for opt in body["options"].values():
            sources |= {e["source"] for e in opt["effects"]}
    assert sources == {"ТЗ", "допущение"}


def test_corrupted_rules_are_rejected():
    data = load_rules()
    bad = copy.deepcopy(data)
    bad["questions"]["q01_customer_type"]["options"]["b2c"]["effects"][0]["dimension"] = "weather"
    assert any("dimension" in p for p in validate_rules(bad))
    bad = copy.deepcopy(data)
    del bad["questions"]["q09_top_costs"]["options"]["rent"]
    assert any("q09_top_costs" in p for p in validate_rules(bad))
    bad = copy.deepcopy(data)
    bad["cross_rules"][0]["when"]["q02_value_drivers"] = ["nope"]
    assert validate_rules(bad)
    bad = copy.deepcopy(data)
    bad["questions"]["q04_relationship"]["options"]["contract"]["inherits"] = ["contract"]
    assert validate_rules(bad)
    bad = copy.deepcopy(data)
    bad["questions"]["q01_customer_type"]["options"]["b2c"]["effects"][0]["source"] = "?"
    assert validate_rules(bad)
    assert validate_rules([]) and validate_rules({"schema_version": "1.0"})


def test_load_rules_raises_on_bad_file(tmp_path):
    p = tmp_path / "r.json"
    p.write_text("{\"schema_version\": \"2\", \"questions\": {}}", encoding="utf-8")
    with pytest.raises(RulesError):
        load_rules(p)


def test_empty_and_unsure_answers_give_no_effects():
    r = resolve_impact({})
    assert r["enabled_metrics"] == [] and r["hypothesis_boosts"] == [] and r["dependency_flags"] == []
    assert all(v == [] for v in r["enabled_dimensions"].values())
    assert len(r["unanswered_questions"]) == 9
    r = resolve_impact({q.key: None for q in QUESTIONS})
    assert r["hypothesis_boosts"] == [] and len(r["unsure_questions"]) == 9 and r["unanswered_questions"] == []


def test_price_driver_boosts_price_hypothesis_for_sales_drop():       # правило из ТЗ
    r = resolve_impact({"q02_value_drivers": ["price"]})
    assert boosts(r, "sales_drop")["price_increase_before_drop"] == "high"
    assert "price_increase_before_drop" not in boosts(r, "profit_drop")


def test_channels_enable_dimension_and_single_channel_dependency():
    r = resolve_impact({"q03_channels": ["site"]})
    assert "channel" in r["enabled_dimensions"]["sales_drop"]
    assert {"axis": "channels", "flag": "single_channel_dependency", "risk": "high"} in r["dependency_flags"]
    r = resolve_impact({"q03_channels": ["site", "offline"]})
    assert not any(f["flag"] == "single_channel_dependency" for f in r["dependency_flags"])


def test_b2b_adds_customers_and_receivables():
    r = resolve_impact({"q01_customer_type": "b2b"})
    names = {m["metric"] for m in r["enabled_metrics"]}
    assert {"top_customers_share", "receivables"} <= names
    assert "customer" in r["enabled_dimensions"]["cash_gap"]
    b2c = resolve_impact({"q01_customer_type": "b2c"})
    assert "receivables" not in {m["metric"] for m in b2c["enabled_metrics"]}
    both = resolve_impact({"q01_customer_type": "both"})
    assert {m["metric"] for m in both["enabled_metrics"]} >= {"customer_concentration_type", "receivables"}


def test_retention_metrics_for_repeat_and_contract_only():
    for code in ("repeat", "contract"):
        names = {m["metric"] for m in resolve_impact({"q04_relationship": code})["enabled_metrics"]}
        assert {"retention_rate", "churn_rate", "ltv", "lost_customers"} <= names
    names = {m["metric"] for m in resolve_impact({"q04_relationship": "one_time"})["enabled_metrics"]}
    assert not {"retention_rate", "ltv"} & names


def test_revenue_model_metrics_and_factor_union():
    r = resolve_impact({"q05_revenue_model": ["sale", "fees"]})
    by = {m["metric"]: m for m in r["enabled_metrics"]}
    assert by["revenue_decomposition"]["params"]["factors"] == ["volume", "avg_check", "mix"]
    assert {"stock_turnover", "stock_balance", "avg_check", "utilization"} <= set(by)
    only_services = resolve_impact({"q05_revenue_model": ["fees"]})
    assert {m["metric"]: m for m in only_services["enabled_metrics"]}["revenue_decomposition"]["params"]["factors"] == [
        "volume", "avg_check"]


def test_supplier_dependency_levels():
    none = resolve_impact({"q08_supplier_dependency": "none"})
    several = resolve_impact({"q08_supplier_dependency": "several"})
    one = resolve_impact({"q08_supplier_dependency": "one"})
    assert none["hypothesis_boosts"] == [] and none["dependency_flags"] == []
    assert boosts(several, "profit_drop")["supplier_disruption"] == "medium"
    assert boosts(one, "profit_drop")["supplier_disruption"] == "high"
    assert boosts(one, "cost_growth")["purchase_price_growth"] == "high"
    assert one["dependency_flags"][0]["flag"] == "single_supplier"


def test_resources_limit_hypotheses():
    r = resolve_impact({"q06_key_resources": ["staff", "stock", "capital"]})
    assert boosts(r, "sales_drop")["staff_shortage"] == "medium"
    assert boosts(r, "sales_drop")["stock_shortage"] == "medium"
    assert boosts(r, "cash_gap")["working_capital_shortage"] == "high"


def test_top_costs_priority():
    r = resolve_impact({"q09_top_costs": ["marketing", "payroll"]})
    assert r["cost_priority_top"] == ["payroll", "marketing"]   # канонический порядок
    assert resolve_impact({"q09_top_costs": None})["cost_priority_top"] == []


def test_cross_rules():
    r = resolve_impact({"q02_value_drivers": ["price"], "q03_channels": ["marketplace", "site"]})
    assert "marketplace_price_competition" in boosts(r, "sales_drop")
    r = resolve_impact({"q02_value_drivers": ["price"], "q03_channels": ["site"]})
    assert "marketplace_price_competition" not in boosts(r, "sales_drop")
    r = resolve_impact({"q06_key_resources": ["capital"], "q08_supplier_dependency": "one"})
    assert "supplier_prepayment_cash_gap" in boosts(r, "cash_gap")
    r = resolve_impact({"q06_key_resources": ["capital"], "q08_supplier_dependency": "none"})
    assert "supplier_prepayment_cash_gap" not in boosts(r, "cash_gap")


def test_max_boost_wins_and_no_duplicates():
    r = resolve_impact(EXAMPLES["stroysnab"]["answers"])
    keys = [(b["problem_type"], b["hypothesis_code"]) for b in r["hypothesis_boosts"]]
    assert len(keys) == len(set(keys))
    assert boosts(r, "cost_growth")["purchase_price_growth"] == "high"     # one > low из q09
    metric_names = [m["metric"] for m in r["enabled_metrics"]]
    assert len(metric_names) == len(set(metric_names))


def test_resolve_is_deterministic_json_and_order_insensitive():
    for ex in EXAMPLES.values():
        a = ex["answers"]
        r1 = resolve_impact(a)
        r2 = resolve_impact(normalize_answers(a))
        assert r1 == r2
        assert json.loads(json.dumps(r1, ensure_ascii=False)) == r1
    base = {"q03_channels": ["site", "social"], "q09_top_costs": ["rent", "payroll"]}
    swapped = {"q03_channels": ["social", "site"], "q09_top_costs": ["payroll", "rent"]}
    assert resolve_impact(base) == resolve_impact(swapped)


def test_no_data_derived_facts_in_rules():
    text = RULES_PATH.read_text(encoding="utf-8")
    for banned in ("seasonality", "business_age", "team_size", "fixed_cost_share"):
        assert banned not in text


def test_end_to_end_from_questionnaire_to_impact():
    from backend.profile import ProfileHistory, Questionnaire
    q = Questionnaire.new()
    for number, value in enumerate(
        ["b2c", ["quality"], ["offline"], "repeat", ["sale"], ["staff"], "production", "several", ["rent"]], 1
    ):
        q.answer(number, value)
    h = ProfileHistory()
    rec = h.create("99999999-9999-4999-8999-999999999999", "Тест", "пекарня", "KZT", q.result())
    assert "Тест" in rec.card_text
    impact = resolve_impact(rec.answers)
    assert impact["cost_priority_top"] == ["rent"]
