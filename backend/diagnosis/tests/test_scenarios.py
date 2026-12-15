import math

import pytest

from backend.diagnosis import diagnose, rule_errors, schema_errors
from backend.diagnosis.tests.helpers import PROFILE_B2B, data

P, B = "2026-03", "2026-02"


def dom(d):
    tot = d["headline"]["change_abs"]
    s = 1 if tot >= 0 else -1
    return max(d["decomposition"], key=lambda x: x["contribution_abs"] * s)["factor"]


@pytest.mark.parametrize("kind,factor", [("channel", "volume"), ("price", "volume"), ("mix", "mix")])
def test_sales_factor(kind, factor):
    dd = data(shock={"period": P, "kind": kind})
    r = diagnose(dd, "sales_drop", P, "prev_period", PROFILE_B2B, 1)
    d = r.diagnosis
    assert not schema_errors(d) and not rule_errors(d)
    assert r.assessment["status"] == "confirmed"
    assert dom(d) == factor


def test_price_effect_positive_on_price_rise():
    dd = data(shock={"period": P, "kind": "price"})
    d = diagnose(dd, "sales_drop", P, "prev_period").diagnosis
    price = next(x for x in d["decomposition"] if x["factor"] == "avg_check")
    assert price["contribution_abs"] > 0     # цены выросли, объём упал
    codes = [h["code"] for h in d["hypotheses"]]
    assert "h_sales_drop_price_increase_before_drop" in codes


def test_channel_hot_spot_and_hypothesis():
    dd = data(shock={"period": P, "kind": "channel"})
    d = diagnose(dd, "sales_drop", P, "prev_period").diagnosis
    assert (d["hot_spots"][0]["dimension"], d["hot_spots"][0]["member"]) == ("channel", "Агрегатор доставки")
    assert d["hypotheses"][0]["code"] == "h_sales_drop_channel_drop"


def test_decomposition_sums_exactly():
    for kind in ("channel", "mix", "price"):
        d = diagnose(data(shock={"period": P, "kind": kind}), "sales_drop", P, "prev_period").diagnosis
        assert math.isclose(sum(x["contribution_abs"] for x in d["decomposition"]), d["headline"]["change_abs"], abs_tol=0.05)


def test_profit_drop_unit_cost():
    dd = data(shock={"period": P, "kind": "unit_cost"})
    r = diagnose(dd, "profit_drop", P, "prev_period", PROFILE_B2B, 1)
    d = r.diagnosis
    assert not schema_errors(d) and not rule_errors(d)
    assert r.assessment["status"] == "confirmed"
    assert dom(d) == "cogs"
    assert d["hypotheses"][0]["code"] == "h_profit_drop_purchase_price_growth"


def test_cost_growth_category():
    dd = data(shock={"period": P, "kind": "cost"})
    r = diagnose(dd, "cost_growth", P, "prev_period", PROFILE_B2B, 1)
    d = r.diagnosis
    assert not schema_errors(d) and not rule_errors(d)
    assert r.assessment["status"] == "confirmed"
    assert dom(d) == "category_growth"
    cat = [h for h in d["hot_spots"] if h["dimension"] == "category"]
    assert cat[0]["member"] == "Логистика и доставка"
    assert d["hypotheses"][0]["code"] == "h_cost_growth_logistics_cost_growth"


def test_cash_gap_nonpayment_with_profile():
    who = "ТОО «Клиент 3»"
    dd = data(shock={"period": "2026-01", "kind": "nonpay", "member": who})
    r = diagnose(dd, "cash_gap", P, "same_period_last_year", PROFILE_B2B, 1)
    d = r.diagnosis
    assert not schema_errors(d) and not rule_errors(d)
    cust = [h for h in d["hot_spots"] if h["dimension"] == "customer"]
    assert cust and cust[0]["member"] == who
    assert "h_cash_gap_receivables_delay" in [h["code"] for h in d["hypotheses"]]
    assert dom({"headline": {"change_abs": sum(x["contribution_abs"] for x in d["decomposition"])},
                "decomposition": d["decomposition"]}) == "inflow"


def test_no_problem_is_not_confirmed():
    dd = data()
    for pt in ("sales_drop", "profit_drop", "cash_gap", "cost_growth"):
        for kind in ("prev_period", "same_period_last_year"):
            r = diagnose(dd, pt, P, kind)
            assert r.assessment["status"] != "confirmed", (pt, kind, r.assessment)
            assert not schema_errors(r.diagnosis)


def test_seasonal_drop_is_expected():
    """Сезонный спад Сентябрь/Август (1,0/1,3) без проблемы: не подтверждается."""
    dd = data()
    r = diagnose(dd, "sales_drop", "2025-09", "prev_period")
    assert r.diagnosis["headline"]["change_pct"] < -15
    assert r.assessment["status"] in ("expected_change", "not_significant")


def test_seasonal_model_is_chosen_by_data():
    """В сезонной синтетике сезонная модель даёт σ меньше, чем модель без сезона."""
    dd = data()
    a = diagnose(dd, "sales_drop", "2025-09", "prev_period").assessment
    assert a["expected"]["method"] == "seasonal"
    assert a["expected"]["sigma"] < a["expected_without_seasonality"]["sigma"]
    flat = diagnose(data(seasonal=False), "sales_drop", "2025-09", "prev_period").assessment
    assert flat["expected"]["method"] == "none"
