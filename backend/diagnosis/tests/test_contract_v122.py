"""Контракт Diagnosis v1.2.2: assessment, decomposition_target, hot_spots.measure, фактор tax,
реестр гипотез Ч3, общие правила с мониторингом (R18), months_of_cash ≥ 0."""
import copy
import json
import math
import os
from pathlib import Path

import pandas as pd
import pytest

from backend.diagnosis import diagnose, library, prepare_data, rule_errors, schema_errors
from backend.diagnosis.contract import contracts_dir
from backend.diagnosis.data import choose_sales_count_source, count_sales, sales_count_by_period
from backend.diagnosis.scenarios import HOT_SPOT_MEASURE
from backend.diagnosis.tests.helpers import PROFILE_B2B, data, make

P = "2026-03"
PT = ("sales_drop", "profit_drop", "cash_gap", "cost_growth")
KINDS = ("prev_period", "same_period_last_year")
CONTRACT_ASSESSMENT = {"status", "severity", "headline_value", "headline_baseline_value", "expected",
                       "profile_dimensions", "hot_spots_detail"}
CONTRACT_EXPECTED = {"expected", "sigma", "z", "method", "scale", "dev_abs", "dev_pct"}
INTERNAL_ONLY = {"status_ru", "dimensions_used", "profile_used", "dimension_scores", "hypotheses_detail",
                 "expected_without_seasonality"}
DATA = Path(os.environ.get("DIAGNOSIS_CH4_DATA", Path(__file__).resolve().parents[3] / "data"))
HAS_CH4 = (DATA / "sets" / "ground_truth.json").exists()


@pytest.fixture(scope="module")
def runs():
    out = []
    for kind in ("channel", "unit_cost", "cost", "nonpay"):
        dd = data(shock={"period": "2026-01" if kind == "nonpay" else P, "kind": kind, "member": "ТОО «Клиент 3»"})
        for pt in PT:
            for bk in KINDS:
                for prof in (None, PROFILE_B2B):
                    out.append(diagnose(dd, pt, P, bk, prof, 1 if prof else None))
    return out


def test_every_diagnosis_passes_schema_and_rules(runs):
    for r in runs:
        d = r.diagnosis
        assert not schema_errors(d), (d["problem_type"], schema_errors(d))
        assert not rule_errors(d), (d["problem_type"], rule_errors(d))


def test_assessment_has_only_contract_fields(runs):
    for r in runs:
        a = r.diagnosis["assessment"]
        assert set(a) == CONTRACT_ASSESSMENT
        assert not INTERNAL_ONLY & set(a)
        if a["expected"] is not None:
            assert set(a["expected"]) == CONTRACT_EXPECTED
            assert a["expected"]["scale"] in ("log", "diff")
            assert math.isclose(a["expected"]["dev_abs"],
                                round(r.assessment["expected"]["actual"] - a["expected"]["expected"], 2), abs_tol=0.011)
        for x in a["hot_spots_detail"]:
            assert set(x) == {"dimension", "member", "value", "baseline_value"}
        if a["status"] == "confirmed":
            assert a["severity"] is not None and a["expected"] is not None
        else:
            assert a["severity"] is None
        # внутренний результат хранит служебные поля
        assert INTERNAL_ONLY <= set(r.assessment)
        assert r.assessment["status"] == a["status"]


def test_hot_spots_detail_matches_hot_spots(runs):
    for r in runs:
        d = r.diagnosis
        assert [(h["dimension"], h["member"]) for h in d["hot_spots"]] == \
               [(h["dimension"], h["member"]) for h in d["assessment"]["hot_spots_detail"]]
        for h, x in zip(d["hot_spots"], d["assessment"]["hot_spots_detail"]):
            assert math.isclose(h["contribution_abs"], x["value"] - x["baseline_value"], abs_tol=0.02)


def test_decomposition_target(runs):
    for r in runs:
        d = r.diagnosis
        s = sum(x["contribution_abs"] for x in d["decomposition"])
        assert abs(s - d["decomposition_target"]) <= 0.01 * len(d["decomposition"])
        if d["problem_type"] == "cash_gap":
            assert math.isclose(d["decomposition_target"], r.facts["dev"], abs_tol=0.01)
        else:
            assert d["decomposition_target"] == d["headline"]["change_abs"]


def test_measure_by_r17(runs):
    enums = json.loads((contracts_dir() / "registries" / "enums.json").read_text(encoding="utf-8"))
    allowed = enums["hot_spot_measures_by_problem"]
    for (pt, _dim), m in HOT_SPOT_MEASURE.items():
        assert m in allowed[pt]
    seen = set()
    for r in runs:
        d = r.diagnosis
        for h in d["hot_spots"]:
            assert h["measure"] == HOT_SPOT_MEASURE[(d["problem_type"], h["dimension"])]
            seen.add((d["problem_type"], h["dimension"], h["measure"]))
    assert ("profit_drop", "product", "gross_profit") in seen
    assert ("cash_gap", "customer", "unpaid") in seen
    assert ("cash_gap", "counterparty", "inflow") in seen
    assert ("cash_gap", "category", "cost") in seen


def test_r4_check_catches_errors(runs):
    d = next(r.diagnosis for r in runs if r.diagnosis["problem_type"] == "sales_drop" and r.diagnosis["hot_spots"])
    bad = copy.deepcopy(d)
    bad["decomposition_target"] += 1000
    assert any(e.startswith("R4") for e in rule_errors(bad))
    bad = copy.deepcopy(d)
    bad["decomposition"][0]["contribution_abs"] += 1000
    assert any(e.startswith("R4") for e in rule_errors(bad))
    bad = copy.deepcopy(d)
    bad["hot_spots"][0]["measure"] = "cost"
    assert any(e.startswith("R17") for e in rule_errors(bad))


def test_profit_drop_tax_factor():
    dd = data(shock={"period": P, "kind": "unit_cost"})
    r = diagnose(dd, "profit_drop", P, "prev_period")
    d, f = r.diagnosis, r.facts
    dec = {x["factor"]: x["contribution_abs"] for x in d["decomposition"]}
    assert set(dec) == {"revenue", "cogs", "opex", "tax"}
    assert math.isclose(dec["opex"], -f["dO"], abs_tol=0.01)
    assert math.isclose(dec["tax"], -f["dT"], abs_tol=0.01)
    assert f["dT"] != 0
    assert not any("Налоги включены" in n for n in d["data_quality"]["notes"])


def test_hypotheses_come_from_contract_registry():
    from backend.diagnosis import hypotheses as hmod
    assert hmod.lib_path() == contracts_dir() / "registries" / "hypotheses.json"
    assert not (Path(hmod.__file__).parent / "hypotheses.json").exists(), "локальная копия реестра не нужна"
    reg = json.loads(hmod.lib_path().read_text(encoding="utf-8"))["hypotheses"]
    assert set(library()) == {h["code"] for h in reg} and len(reg) == 36


def test_r18_functions_are_monitoring_functions():
    """R18: источник cogs и счёт продаж — функции Ч7, своих копий в диагностике нет."""
    import backend.diagnosis.data as dmod
    from backend.monitoring import prepare as mprep
    assert dmod.choose_cogs_source is mprep.choose_cogs_source
    assert dmod.choose_sales_count_source is mprep.choose_sales_count_source
    assert dmod.sales_count_by_period is mprep.sales_count_by_period
    for name in ("UC_COVERAGE", "ORDER_ID_COVERAGE", "attach_order_id", "_ch7_sales_count_source", "_clean_order_id"):
        assert not hasattr(dmod, name), name


def test_sales_count_r18():
    df = pd.DataFrame({"period": ["2026-01"] * 5,
                       "order_id": ["A", "A", "B", None, None]})
    assert count_sales(df, "order_id") == 4.0     # A, B и две строки без номера
    assert count_sales(df, "rows") == 5.0
    assert choose_sales_count_source(pd.DataFrame({"order_id": ["A"] * 95 + [None] * 5})) == "order_id"
    assert choose_sales_count_source(pd.DataFrame({"order_id": ["A"] * 94 + [None] * 6})) == "rows"
    assert list(sales_count_by_period(df, ["2026-01", "2026-02"], "order_id")) == [4.0, 0.0]
    assert count_sales(df.drop(columns="order_id"), "rows") == 5.0 and count_sales(df.iloc[0:0], "order_id") == 0.0
    # order_id из входных строк доходит до диагностики
    s, m, c = make(months=14)
    s["order_id"] = [f"Ч-{i // 3}" for i in range(len(s))]
    dd = prepare_data(s, m, c)
    assert dd.sales_count_source == "order_id"
    assert dd.monthly["sales_count"].iloc[0] == 3.0
    r = diagnose(dd, "sales_drop", "2025-02", "prev_period")
    assert r.facts["N1"] == 3.0 and r.facts["sales_count_source"] == "order_id"


def test_months_of_cash_not_negative():
    s, m, c = make(months=14)
    dd = prepare_data(s, m, {**c, "opening_balance": -1e9})
    assert (dd.monthly["cash_balance"] < 0).all()
    assert (dd.monthly["months_of_cash"] == 0).all()


@pytest.mark.skipif(not HAS_CH4, reason="нет данных Ч4")
def test_monthly_matches_ch4_reference():
    """R18: агрегаты диагностики совпадают с эталоном Ч4 v1.2.1 (формулы реестра), в том числе
    sales_count и avg_check по order_id и months_of_cash = 0 при отрицательном остатке."""
    from experiments.diagnosis.ch4_sets import load_ground_truth, prepared
    cols = ["revenue", "cogs", "gross_profit", "gross_margin_pct", "opex", "tax", "profit", "cash_in",
            "cash_out", "net_cash_flow", "cash_balance", "months_of_cash", "units_sold", "sales_count", "avg_check",
            "active_customers"]
    gt = load_ground_truth(str(DATA))
    for st in gt["sets"]:
        sid = st["set_id"]
        d, _, _ = prepared(str(DATA), sid)
        b = st["bases_r18"]
        assert d.sales_count_source == b["sales_count_basis"], sid
        assert d.cogs_source == {"unit_cost": "unit_cost", "money_cogs": "money"}[b["cogs_basis"]], sid
        ref = pd.read_csv(DATA / "sets" / sid / "reference" / "monthly_actual.csv").set_index("period")
        for col in cols:
            a, e = d.monthly[col].reindex(ref.index), ref[col]
            assert (a.isna() == e.isna()).all(), (sid, col)
            both = a.notna()
            if both.any():
                assert (a[both] - e[both]).abs().max() <= 0.02, (sid, col)
    agency, _, _ = prepared(str(DATA), "agency")
    assert agency.monthly.loc["2026-09", "cash_balance"] < 0 and agency.monthly.loc["2026-09", "months_of_cash"] == 0


@pytest.mark.skipif(not HAS_CH4, reason="нет данных Ч4")
def test_ch4_supporting_metrics_sales_count():
    from experiments.diagnosis.ch4_sets import load_ground_truth, prepared
    for pr in load_ground_truth(str(DATA))["problems"]:
        d, _, _ = prepared(str(DATA), pr["set_id"])
        sm = pr["supporting_metrics"]
        b = pr["primary_baseline"]["baseline_period"]
        for key in ("sales_count", "avg_check"):
            if key in sm:
                assert math.isclose(d.monthly.loc[pr["period"], key], sm[key]["period"], abs_tol=0.01), (pr["problem_id"], key)
                assert math.isclose(d.monthly.loc[b, key], sm[key]["baseline"], abs_tol=0.01), (pr["problem_id"], key)


@pytest.mark.skipif(not HAS_CH4, reason="нет данных Ч4")
def test_ch4_all_checks_pass_schema_and_rules():
    """Каждая проверка Ч4 (обе базы) даёт Diagnosis, который проходит схему v1.2.2 и R3–R5, R17."""
    from experiments.diagnosis.ch4_sets import load_ground_truth, prepared
    for pr in load_ground_truth(str(DATA))["problems"]:
        d, ans, pv = prepared(str(DATA), pr["set_id"])
        for ch in pr["checks"]:
            for use_profile in (True, False):
                r = diagnose(d, pr["problem_type"], pr["period"], ch["baseline_kind"], ans, pv, use_profile=use_profile)
                assert not schema_errors(r.diagnosis), (pr["problem_id"], schema_errors(r.diagnosis))
                assert not rule_errors(r.diagnosis), (pr["problem_id"], rule_errors(r.diagnosis))


CUSTOMER_HYPOTHESES = {"h_sales_drop_key_customer_loss", "h_sales_drop_customer_churn",
                       "h_sales_drop_low_new_customer_flow", "h_cash_gap_receivables_delay"}


def _no_customer_output(r):
    d = r.diagnosis
    assert all(h["dimension"] != "customer" for h in d["hot_spots"])
    assert all(h["measure"] != "unpaid" for h in d["hot_spots"])
    assert "customer" not in d["assessment"]["profile_dimensions"]
    assert "customer" not in r.assessment["dimensions_used"]
    assert not {h["code"] for h in d["hypotheses"]} & CUSTOMER_HYPOTHESES
    assert not r.facts.get("customers", {}).get("available", False)
    assert not r.facts.get("receivables")


def test_no_customers_gives_nan_and_no_customer_analysis():
    """customer пуст во всех строках: active_customers не рассчитывается (NaN, как Ч7 и эталон Ч4),
    разрезы, гипотезы и недоплаты по клиентам не строятся даже при профиле B2B."""
    s, m, c = make(months=26)
    s["customer"] = None
    dd = prepare_data(s, m, c)
    assert dd.monthly["active_customers"].isna().all()
    for pt in PT:
        for bk in KINDS:
            for prof in (None, PROFILE_B2B):
                r = diagnose(dd, pt, "2026-01", bk, prof, 1 if prof else None)
                assert not schema_errors(r.diagnosis) and not rule_errors(r.diagnosis)
                _no_customer_output(r)


@pytest.mark.skipif(not HAS_CH4, reason="нет данных Ч4")
def test_ch4_coffee_customers_not_calculated():
    """coffee (Ч4 v1.2.1): customer пуст во всех строках — active_customers NaN во всех месяцах,
    как reference/monthly_actual.csv и мониторинг Ч7; во всех диагностиках нет клиентского анализа."""
    from experiments.diagnosis.ch4_sets import prepared
    from backend.monitoring import run_monitoring
    from experiments.diagnosis.ch4_sets import load_set
    d, ans, pv = prepared(str(DATA), "coffee")
    ref = pd.read_csv(DATA / "sets" / "coffee" / "reference" / "monthly_actual.csv")
    assert ref["active_customers"].isna().all()
    assert d.monthly["active_customers"].isna().all()
    st = load_set(str(DATA), "coffee")
    mon = run_monitoring(st["sales"], st["money"], st["company"], with_forecast=False)
    assert mon.table["active_customers"].isna().all()
    for p in d.complete[13:]:
        for pt in PT:
            for bk in KINDS:
                _no_customer_output(diagnose(d, pt, p, bk, ans, pv))


def test_cash_gap_year_window_dev_equals_decomposition_target(runs):
    """cash_gap с окном 12 месяцев: ожидание без тренда по пересекающимся окнам,
    поэтому assessment.expected.dev_abs = decomposition_target (одно «отклонение» для Ч9)."""
    n = 0
    for r in runs:
        d = r.diagnosis
        if d["problem_type"] != "cash_gap" or r.facts["L"] != 12:
            continue
        e = d["assessment"]["expected"]
        if e is None:
            continue
        n += 1
        assert e["method"].endswith("none")
        assert math.isclose(e["dev_abs"], d["decomposition_target"], abs_tol=0.011)
    assert n > 0


@pytest.mark.skipif(not HAS_CH4, reason="нет данных Ч4")
def test_ch4_agency_cash_gap_single_deviation():
    from experiments.diagnosis.ch4_sets import prepared
    d, ans, pv = prepared(str(DATA), "agency")
    r = diagnose(d, "cash_gap", "2026-09", "same_period_last_year", ans, pv)
    a = r.diagnosis["assessment"]
    assert a["status"] == "confirmed"
    assert math.isclose(a["expected"]["dev_abs"], r.diagnosis["decomposition_target"], abs_tol=0.011)
    assert math.isclose(r.diagnosis["decomposition_target"], -30923215.4, abs_tol=1)


# ---- тексты гипотез из реестра contracts/registries/hypotheses.json (решение автора v1.2.4) ----
REG_FIELDS = ("title_ru", "text_ru", "check_ru")


def _registry():
    return json.loads((contracts_dir() / "registries" / "hypotheses.json").read_text(encoding="utf-8"))["hypotheses"]


def test_registry_texts_rules():
    """Без цифр; единственная подстановка {member} и только в text_ru; check_ru — одна строка."""
    import re
    reg = _registry()
    assert len(reg) == 36
    for h in reg:
        for f in REG_FIELDS:
            s = h[f]
            assert isinstance(s, str) and s.strip(), (h["code"], f)
            assert not re.search(r"\d", s), (h["code"], f, s)
            ph = re.findall(r"\{[^}]*\}", s)
            assert all(x == "{member}" for x in ph), (h["code"], f)
            if f != "text_ru":
                assert not ph, (h["code"], f)
            assert "\n" not in s
        assert set(h) == {"code", "problem_type", "title_ru", "text_ru", "profile_codes", "check_ru"}


def _check_texts(r):
    from backend.diagnosis.hypotheses import MEMBER_MAX
    reg = {h["code"]: h for h in _registry()}
    members = {x["code"]: x["member"] for x in r.assessment["hypotheses_detail"]}
    for h in r.diagnosis["hypotheses"]:
        tpl = reg[h["code"]]["text_ru"]
        m = members[h["code"]]
        if "{member}" in tpl:
            assert m, h["code"]
            assert h["text_ru"] == tpl.replace("{member}", str(m)[:MEMBER_MAX]), h["code"]
        else:
            assert h["text_ru"] == tpl, h["code"]
    return len(r.diagnosis["hypotheses"])


def test_hypothesis_texts_equal_registry_synthetic(runs):
    assert sum(_check_texts(r) for r in runs) > 0


@pytest.mark.skipif(not HAS_CH4, reason="нет данных Ч4")
def test_hypothesis_texts_equal_registry_ch4():
    """Все гипотезы на проверках Ч4 (обе базы, с профилем и без) и на всех полных месяцах наборов."""
    from experiments.diagnosis.ch4_sets import load_ground_truth, prepared
    gt = load_ground_truth(str(DATA))
    n, codes = 0, set()
    for pr in gt["problems"]:
        d, ans, pv = prepared(str(DATA), pr["set_id"])
        for ch in pr["checks"]:
            for up in (True, False):
                r = diagnose(d, pr["problem_type"], pr["period"], ch["baseline_kind"], ans, pv, use_profile=up)
                n += _check_texts(r)
                codes |= {h["code"] for h in r.diagnosis["hypotheses"]}
    for st in gt["sets"]:
        d, ans, pv = prepared(str(DATA), st["set_id"])
        for p in d.complete[13::3]:
            for pt in PT:
                r = diagnose(d, pt, p, "prev_period", ans, pv)
                n += _check_texts(r)
                codes |= {h["code"] for h in r.diagnosis["hypotheses"]}
    assert n > 0 and any("{member}" in h["text_ru"] for h in _registry() if h["code"] in codes)


def test_render_text_requires_member():
    from backend.diagnosis.hypotheses import render_text
    with pytest.raises(ValueError):
        render_text("h_sales_drop_channel_drop", None)
    assert render_text("h_sales_drop_channel_drop", "Сайт") == \
        next(h for h in _registry() if h["code"] == "h_sales_drop_channel_drop")["text_ru"].replace("{member}", "Сайт")
