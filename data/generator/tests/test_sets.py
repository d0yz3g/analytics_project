"""Тесты Части Ч4: наборы проходят схемы контрактов v1.2.4, эталон согласован с файлами и реестром формул."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from synthgen.businesses import BUSINESSES
from synthgen.generate import build_one
from synthgen.reference import KEYS, CUSTOMER_KEYS, load_metric_definitions, monthly, registry_path
from synthgen.validate import Schemas, default_contracts, read_canonical, validate_sets

ROOT = Path(__file__).resolve().parents[2] / "sets"
TRUTH = json.loads((ROOT / "ground_truth.json").read_text("utf-8"))
SETS = {s["set_id"]: s for s in TRUTH["sets"]}
PROBLEMS = TRUTH["problems"]
ORDER_SETS = [sid for sid in SETS if SETS[sid]["has_order_id"]]


@pytest.fixture(scope="session")
def report():
    return validate_sets(ROOT)


def _cmap(sid):
    return [(c["direction"], c["category"], c["cost_class"])
            for c in json.loads((ROOT / SETS[sid]["files"]["category_map"]).read_text("utf-8"))]


def _monthly(sid):
    st = SETS[sid]
    s = read_canonical(ROOT / st["files"]["canonical_sales"], "sales")
    m = read_canonical(ROOT / st["files"]["canonical_money"], "money")
    cmap = [(c["direction"], c["category"], c["cost_class"])
            for c in json.loads((ROOT / st["files"]["category_map"]).read_text("utf-8"))]
    return monthly(s, m, cmap, st["opening_balance"])


# ---------- готово, когда: все наборы проходят импорт по контракту ----------
@pytest.mark.parametrize("sid", list(SETS))
def test_set_passes_contract(report, sid):
    assert set(report[sid]) == {"rows"}, report[sid]


def test_three_to_five_sets_with_distinct_profiles():
    assert 3 <= len(SETS) <= 5
    profiles = [json.dumps(s["profile_answers"], sort_keys=True) for s in SETS.values()]
    assert len(set(profiles)) == len(profiles)


@pytest.mark.parametrize("sid", list(SETS))
def test_profile_complete(sid):
    p = json.loads((ROOT / SETS[sid]["files"]["profile"]).read_text("utf-8"))
    assert Schemas(default_contracts()).errors("business_profile", p) == []
    assert len(p["answers"]) == 9 and p["is_complete"] is True and len(p["card_text"]) <= 800


def test_contract_version():
    assert TRUTH["contract_version"] == "1.2.4"


# ---------- готово, когда: для каждой проблемы известен правильный ответ ----------
def test_all_problem_types_covered():
    assert {p["problem_type"] for p in PROBLEMS} == {"sales_drop", "profit_drop", "cash_gap", "cost_growth"}


@pytest.mark.parametrize("sid", list(SETS))
def test_reference_matches_files(sid):
    calc = _monthly(sid)
    ref = pd.read_csv(ROOT / SETS[sid]["files"]["monthly_actual"], index_col=0)
    assert list(ref.columns[:len(KEYS)]) == KEYS
    for col in KEYS:
        np.testing.assert_allclose(calc[col].to_numpy(float), ref[col].to_numpy(float), rtol=1e-9, atol=0.01,
                                   err_msg=col)


@pytest.mark.parametrize("p", PROBLEMS, ids=lambda p: p["problem_id"])
def test_problem_truth_consistent(p):
    ma = _monthly(p["set_id"])
    metric = p["checks"][0]["headline"]["metric"]
    for c in p["checks"]:
        h = c["headline"]
        assert h["value"] == pytest.approx(ma.loc[p["period"], metric], abs=0.02)
        assert h["baseline_value"] == pytest.approx(ma.loc[c["baseline_period"], metric], abs=0.02)
        assert c["baseline_period"] < p["period"]
    prim = p["checks"][0]
    assert prim["injected_member_is_top1"], prim["top_hot_spots"]
    eff = p["injected_effect_in_period"]["effect_abs"]
    assert (eff > 0) if p["problem_type"] == "cost_growth" else (eff < 0)
    assert p["signal_to_noise"]["z"] >= 1.5


@pytest.mark.parametrize("p", PROBLEMS, ids=lambda p: p["problem_id"])
def test_no_leak_before_problem_start(p):
    st = SETS[p["set_id"]]
    a = pd.read_csv(ROOT / st["files"]["monthly_actual"], index_col=0)
    c = pd.read_csv(ROOT / st["files"]["monthly_without_problems"], index_col=0)
    start = pd.Timestamp(p["injected"]["start"]).strftime("%Y-%m")
    before = a.index < start
    pd.testing.assert_frame_equal(a[before], c[before])


def test_cash_gap_only_in_agency():
    for sid in SETS:
        a = pd.read_csv(ROOT / SETS[sid]["files"]["monthly_actual"], index_col=0)
        c = pd.read_csv(ROOT / SETS[sid]["files"]["monthly_without_problems"], index_col=0)
        assert c["cash_balance"].min() > 0, sid
        if sid != "agency":
            assert a["cash_balance"].min() > 0, sid


# ---------- нормальные события: не должны выглядеть проблемой ----------
def test_stroymat_winter_is_seasonal_not_problem():
    a = _monthly("stroymat")
    assert a.loc["2026-01", "revenue"] < 0.6 * a.loc["2025-07", "revenue"]  # зима заметно ниже лета
    assert a.loc["2026-01", "revenue"] > a.loc["2025-01", "revenue"]        # к прошлому году падения нет


def test_mebel_capex_not_in_opex():
    a = _monthly("mebel")
    assert a.loc["2026-03", "out_capex"] == pytest.approx(9_500_000)
    # 9,5 млн станка не попали в операционные расходы (рост opex к февралю много меньше суммы станка)
    assert a.loc["2026-03", "opex"] - a.loc["2026-02", "opex"] < 0.5 * 9_500_000


# ---------- воспроизводимость ----------
@pytest.mark.parametrize("sid", ["agency", "mebel"])
def test_deterministic_and_shipped_files_reproducible(sid):
    _, _, _, s, m, opening = build_one(sid, TRUTH["seed"])
    canon_s = read_canonical(ROOT / SETS[sid]["files"]["canonical_sales"], "sales")
    canon_m = read_canonical(ROOT / SETS[sid]["files"]["canonical_money"], "money")
    assert len(s) == len(canon_s) and len(m) == len(canon_m)
    np.testing.assert_allclose(s["amount"].to_numpy(), canon_s["amount"].to_numpy())
    np.testing.assert_allclose(m["amount"].to_numpy(), canon_m["amount"].to_numpy())
    assert s["order_id"].fillna("").tolist() == canon_s["order_id"].fillna("").tolist()
    assert opening == SETS[sid]["opening_balance"]


# ---------- грязный файл для импорта ----------
def test_dirty_case_counts():
    case = TRUTH["importer_cases"][0]
    text = (ROOT / case["file"]).read_text("utf-8-sig").splitlines()
    data = [l for l in text[1:] if l.strip()]
    e = case["expected"]
    assert len(data) == e["rows_total"]
    assert e["rows_loaded"] + e["rows_dropped"] == e["rows_total"]
    assert sum(1 for l in data if l.split(";")[1] == "") == e["dropped_by_reason"]["empty_product"]
    assert sum(1 for l in data if l.startswith("31.09.2026")) == e["dropped_by_reason"]["invalid_date"]
    assert sum(1 for l in data if l.split(";")[2] == "две") == e["dropped_by_reason"]["non_numeric_quantity"]


def test_business_registry_matches_truth():
    assert set(BUSINESSES) == set(SETS)


# ---------- v1.2.1: формулы эталона = реестр контрактов ----------
def test_metric_assumptions_without_formula_duplicates():
    """С v1.2.4 все толкования Ч4 вошли в formula_ru: в metric_assumptions только ссылки на формулу."""
    a = TRUTH["metric_assumptions"]
    assert not any("[допущение]" in v for v in a.values())
    assert all("formula_ru" in v for v in a.values())
    assert all("v1.2.3" not in v for v in a.values())


def test_metric_definitions_from_registry():
    reg = load_metric_definitions()
    assert len(reg) == 29 and TRUTH["metric_definitions"] == reg
    assert list(reg) == KEYS
    assert registry_path().exists()


# ---------- v1.2.1: order_id (R18) ----------
@pytest.mark.parametrize("sid", ORDER_SETS)
def test_order_id_does_not_change_other_values(sid):
    """Номер заказа берётся из своего потока: строки и все показатели, кроме sales_count и avg_check, те же."""
    meta, cs1, cm1, s1, m1, op1 = build_one(sid, TRUTH["seed"], order_ids=True)
    _, cs0, cm0, s0, m0, op0 = build_one(sid, TRUTH["seed"], order_ids=False)
    assert op1 == op0
    assert "order_id" in s1.columns and "order_id" not in s0.columns
    for a, b in ((s1, s0), (cs1, cs0)):
        pd.testing.assert_frame_equal(a.drop(columns="order_id"), b)
    pd.testing.assert_frame_equal(m1, m0)
    pd.testing.assert_frame_equal(cm1, cm0)
    for (sa, ma), (sb, mb) in (((s1, m1), (s0, m0)), ((cs1, cm1), (cs0, cm0))):
        with_id = monthly(sa, ma, meta["category_map"], op1)
        without = monthly(sb, mb, meta["category_map"], op0)
        same = [c for c in with_id.columns if c not in ("sales_count", "avg_check")]
        pd.testing.assert_frame_equal(with_id[same], without[same])


def test_coffee_has_no_order_id_rows_branch():
    st = SETS["coffee"]
    s = read_canonical(ROOT / st["files"]["canonical_sales"], "sales")
    assert "order_id" not in s.columns and st["bases_r18"]["sales_count_basis"] == "rows"
    ref = pd.read_csv(ROOT / st["files"]["monthly_actual"], index_col=0)
    per = s.groupby(s["date"].str[:7]).size()
    np.testing.assert_array_equal(ref["sales_count"].to_numpy(), per.reindex(ref.index).to_numpy())


@pytest.mark.parametrize("sid", ORDER_SETS)
def test_sales_count_by_order_id(sid):
    st = SETS[sid]
    s = read_canonical(ROOT / st["files"]["canonical_sales"], "sales")
    filled = s["order_id"].notna().mean()
    assert filled >= 0.95 and st["bases_r18"]["sales_count_basis"] == "order_id"
    per = s["date"].str[:7]
    expected = (s[s["order_id"].notna()].groupby(per)["order_id"].nunique()
                .add(s[s["order_id"].isna()].groupby(per).size(), fill_value=0))
    ref = pd.read_csv(ROOT / st["files"]["monthly_actual"], index_col=0)
    np.testing.assert_array_equal(ref["sales_count"].to_numpy(), expected.reindex(ref.index).to_numpy())
    np.testing.assert_allclose(ref["avg_check"], (ref["revenue"] / ref["sales_count"]).round(4), atol=1e-4)


def test_mebel_checks_missing_order_id_clause():
    s = read_canonical(ROOT / SETS["mebel"]["files"]["canonical_sales"], "sales")
    share = s["order_id"].isna().mean()
    assert 0 < share <= 0.05


@pytest.mark.parametrize("sid", ORDER_SETS)
def test_order_is_one_date_channel_customer(sid):
    s = read_canonical(ROOT / SETS[sid]["files"]["canonical_sales"], "sales")
    o = s[s["order_id"].notna()].fillna({"customer": "", "channel": ""})
    g = o.groupby("order_id").agg(d=("date", "nunique"), ch=("channel", "nunique"), cu=("customer", "nunique"),
                                  neg=("quantity", lambda q: (q < 0).any()), n=("quantity", "size"))
    assert (g[["d", "ch", "cu"]] == 1).all().all()
    assert (g.loc[g["neg"], "n"] == 1).all()            # возврат — отдельный документ
    assert o["order_id"].str.len().max() <= 100


@pytest.mark.parametrize("p", PROBLEMS, ids=lambda p: p["problem_id"])
def test_supporting_metrics_match_reference(p):
    ref = pd.read_csv(ROOT / SETS[p["set_id"]]["files"]["monthly_actual"], index_col=0)
    base = p["primary_baseline"]["baseline_period"]
    for k, v in p["supporting_metrics"].items():
        assert v["period"] == pytest.approx(ref.loc[p["period"], k], abs=1e-4), k
        assert v["baseline"] == pytest.approx(ref.loc[base, k], abs=1e-4), k


COSM_UP = ROOT / "cosmetics" / "upload"


@pytest.mark.parametrize("kind", ["sales", "money"])
def test_cosmetics_column_mapping_passes_schema(kind):
    cm = json.loads((COSM_UP / f"column_mapping_{kind}.json").read_text("utf-8"))
    assert Schemas(default_contracts()).errors("column_mapping", cm) == []
    assert cm["kind"] == kind and cm["header_row"] == 1
    assert cm["sheet"] == {"sales": "Продажи", "money": "Деньги"}[kind]
    if kind == "sales":
        assert cm["mapping"]["order_id"] == "Номер заказа"
    else:
        assert cm["direction_values"] == {"in": ["Поступление"], "out": ["Списание"]}


@pytest.mark.parametrize("sid", list(SETS))
def test_column_mapping_refs_exist_and_pass_schema(sid):
    """Каждый путь из files.column_mapping существует, проходит column_mapping.schema.json и kind совпадает с ключом."""
    ref = SETS[sid]["files"]["column_mapping"]
    if ref is None:
        assert not list((ROOT / sid / "upload").glob("column_mapping*.json"))
        return
    assert isinstance(ref, dict) and set(ref) <= {"sales", "money"} and ref
    sch = Schemas(default_contracts())
    for kind, path in ref.items():
        p = ROOT / path
        assert p.is_file(), path
        cm = json.loads(p.read_text("utf-8"))
        assert sch.errors("column_mapping", cm) == [], path
        assert cm["kind"] == kind
    kinds_in_upload = {u["kind"] for u in SETS[sid]["files"]["upload"]}
    assert set(ref) == kinds_in_upload


def test_cosmetics_column_mapping_ref():
    assert SETS["cosmetics"]["files"]["column_mapping"] == {
        "sales": "cosmetics/upload/column_mapping_sales.json",
        "money": "cosmetics/upload/column_mapping_money.json"}


def test_cosmetics_old_column_mapping_removed():
    assert not (COSM_UP / "column_mapping.json").exists()
    assert sorted(p.name for p in COSM_UP.glob("column_mapping*.json")) == ["column_mapping_money.json",
                                                                            "column_mapping_sales.json"]


def test_cosmetics_column_mapping_matches_files():
    import openpyxl
    for kind in ("sales", "money"):
        cm = json.loads((COSM_UP / f"column_mapping_{kind}.json").read_text("utf-8"))
        for path in sorted(COSM_UP.glob(f"{kind}_*.xlsx")):
            wb = openpyxl.load_workbook(path, read_only=True)
            assert wb.sheetnames == [cm["sheet"]]
            head = next(wb[cm["sheet"]].iter_rows(min_row=cm["header_row"], max_row=cm["header_row"], values_only=True))
            assert set(cm["mapping"].values()) == set(head), path.name


# ---------- v1.2.1: months_of_cash и клиентские показатели ----------
def test_months_of_cash_zero_when_balance_negative():
    for sid in SETS:
        ref = pd.read_csv(ROOT / SETS[sid]["files"]["monthly_actual"], index_col=0)
        neg = ref["cash_balance"] < 0
        assert (ref.loc[neg, "months_of_cash"] == 0).all()
        assert (ref["months_of_cash"].dropna() >= 0).all()
    ag = pd.read_csv(ROOT / SETS["agency"]["files"]["monthly_actual"], index_col=0)
    assert ag.loc["2026-09", "months_of_cash"] == 0 and ag.loc["2026-10", "months_of_cash"] == 0


def test_customer_metrics_empty_without_customer():
    for name in ("monthly_actual", "monthly_without_problems"):
        text = (ROOT / SETS["coffee"]["files"][name]).read_text("utf-8").splitlines()
        head = text[0].split(",")
        idx = [head.index(k) for k in CUSTOMER_KEYS]
        for line in text[1:]:
            cells = line.split(",")
            assert all(cells[i] == "" for i in idx), line
    for sid in SETS:
        if sid != "coffee":
            ref = pd.read_csv(ROOT / SETS[sid]["files"]["monthly_actual"], index_col=0)
            assert ref["active_customers"].notna().all() and (ref["active_customers"] > 0).all(), sid
